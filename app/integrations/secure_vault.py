"""Offline-capable, tenant-scoped encrypted vault for notification payloads and secrets.

The storage volume contains AES-256-GCM ciphertext only. The dedicated keyring is supplied
through deployment secrets, never stored on the same volume. Production must mount a
durable encrypted volume and protect key backups/rotation operationally.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings, get_settings


_MAGIC = b"MNV1"
_NONCE_BYTES = 12
_MAX_ENVELOPE_BYTES = 2_100_000
_MAX_PAYLOAD_BYTES = 1_000_000


class VaultUnavailable(RuntimeError):
    """Vault is not configured or cannot safely access its backing volume."""


class VaultIntegrityError(RuntimeError):
    """Encrypted object failed authentication, format or digest validation."""


class LocalEncryptedNotificationVault:
    """AES-GCM encrypted filesystem vault with hospital-bound authenticated data.

    This is a single-node/offline implementation. Do not share a filesystem volume
    between tenants without retaining the hospital namespace and OS isolation controls.
    """

    def __init__(
        self,
        *,
        root: str | Path,
        keyring: dict[str, bytes],
        active_key_version: str,
    ) -> None:
        if not keyring or active_key_version not in keyring:
            raise VaultUnavailable("notification_vault_keyring_invalid")
        if any(not isinstance(k, bytes) or len(k) != 32 for k in keyring.values()):
            raise VaultUnavailable("notification_vault_key_length_invalid")
        if any(not version or len(version) > 64 for version in keyring):
            raise VaultUnavailable("notification_vault_key_version_invalid")
        self.root = Path(root).expanduser()
        self.keyring = dict(keyring)
        self.active_key_version = active_key_version
        self._ensure_root()

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> LocalEncryptedNotificationVault:
        configured = settings or get_settings()
        if not configured.notification_vault_enabled or configured.notification_vault_encryption_keys is None:
            raise VaultUnavailable("notification_vault_disabled")
        raw = json.loads(configured.notification_vault_encryption_keys.get_secret_value())
        keys = {version: base64.b64decode(value, validate=True) for version, value in raw.items()}
        return cls(
            root=configured.notification_vault_path,
            keyring=keys,
            active_key_version=configured.notification_vault_active_key_version,
        )

    def store_notification(
        self, *, hospital_id: UUID, intent_id: UUID, title: str, body: str
    ) -> tuple[str, str]:
        if not title.strip() or not body.strip() or len(title) > 160 or len(body) > 2000:
            raise ValueError("invalid_notification_payload")
        payload = json.dumps(
            {"title": title, "body": body},
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
        object_id = uuid5(NAMESPACE_URL, f"medical-ai-notification:{hospital_id}:{intent_id}")
        digest = hashlib.sha256(payload).hexdigest()
        reference = self._store(
            hospital_id=hospital_id,
            object_id=object_id,
            purpose="notification_payload",
            plaintext=payload,
            stable=True,
        )
        return reference, digest

    def load_notification(
        self, *, hospital_id: UUID, encrypted_payload_ref: str, expected_sha256: str
    ) -> dict[str, str]:
        payload = self._read(
            hospital_id=hospital_id,
            reference=encrypted_payload_ref,
            purpose="notification_payload",
        )
        if not hashlib.sha256(payload).hexdigest() == expected_sha256:
            raise VaultIntegrityError("notification_payload_digest_mismatch")
        try:
            decoded: Any = json.loads(payload)
        except (UnicodeDecodeError, ValueError):
            raise VaultIntegrityError("notification_payload_invalid") from None
        if not isinstance(decoded, dict) or set(decoded) != {"title", "body"}:
            raise VaultIntegrityError("notification_payload_invalid")
        if not all(isinstance(decoded[key], str) for key in ("title", "body")):
            raise VaultIntegrityError("notification_payload_invalid")
        return decoded

    def store_integration_secret(
        self, *, hospital_id: UUID, integration_id: UUID, secret: bytes
    ) -> str:
        if not isinstance(secret, bytes) or not secret or len(secret) > 64_000:
            raise ValueError("invalid_integration_secret")
        return self._store(
            hospital_id=hospital_id,
            object_id=uuid4(),
            purpose=f"integration_secret:{integration_id}",
            plaintext=secret,
            stable=False,
        )

    def resolve_integration_secret(
        self, *, hospital_id: UUID, integration_id: UUID, secret_ref: str
    ) -> bytes:
        return self._read(
            hospital_id=hospital_id,
            reference=secret_ref,
            purpose=f"integration_secret:{integration_id}",
        )

    def _ensure_root(self) -> None:
        if self.root.exists() and self.root.is_symlink():
            raise VaultUnavailable("notification_vault_root_symlink_rejected")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.root.is_dir():
            raise VaultUnavailable("notification_vault_root_not_directory")
        os.chmod(self.root, 0o700)
        self.root = self.root.resolve(strict=True)

    def _tenant_dir(self, hospital_id: UUID) -> Path:
        tenant = self.root / str(hospital_id)
        if tenant.exists() and tenant.is_symlink():
            raise VaultUnavailable("notification_vault_tenant_symlink_rejected")
        tenant.mkdir(mode=0o700, exist_ok=True)
        if not tenant.is_dir() or tenant.resolve().parent != self.root:
            raise VaultUnavailable("notification_vault_tenant_path_invalid")
        os.chmod(tenant, 0o700)
        return tenant

    def _store(
        self,
        *,
        hospital_id: UUID,
        object_id: UUID,
        purpose: str,
        plaintext: bytes,
        stable: bool,
    ) -> str:
        if len(plaintext) > _MAX_PAYLOAD_BYTES:
            raise ValueError("notification_vault_payload_too_large")
        reference = f"vault://{object_id}"
        target = self._tenant_dir(hospital_id) / f"{object_id}.enc"
        aad = self._aad(hospital_id, object_id, purpose)
        nonce = os.urandom(_NONCE_BYTES)
        version = self.active_key_version.encode("utf-8")
        envelope = _MAGIC + bytes([len(version)]) + version + nonce + AESGCM(
            self.keyring[self.active_key_version]
        ).encrypt(nonce, plaintext, aad)
        if len(envelope) > _MAX_ENVELOPE_BYTES:
            raise ValueError("notification_vault_envelope_too_large")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        temporary = self._tenant_dir(hospital_id) / f".{object_id}.{uuid4()}.tmp"
        try:
            fd = os.open(temporary, flags, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(envelope)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            try:
                # Hard-link publication is atomic and never overwrites an existing object.
                os.link(temporary, target, follow_symlinks=False)
            except FileExistsError:
                if not stable:
                    raise VaultUnavailable("notification_vault_reference_collision") from None
                existing = self._read(
                    hospital_id=hospital_id, reference=reference, purpose=purpose
                )
                if existing != plaintext:
                    raise VaultIntegrityError(
                        "notification_vault_idempotency_payload_conflict"
                    )
            temporary.unlink(missing_ok=True)
            directory_fd = os.open(self._tenant_dir(hospital_id), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        return reference

    def _read(self, *, hospital_id: UUID, reference: str, purpose: str) -> bytes:
        if not isinstance(reference, str) or not reference.startswith("vault://"):
            raise VaultIntegrityError("invalid_vault_reference")
        try:
            object_id = UUID(reference.removeprefix("vault://"))
        except ValueError:
            raise VaultIntegrityError("invalid_vault_reference") from None
        target = self._tenant_dir(hospital_id) / f"{object_id}.enc"
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(target, flags)
        except OSError:
            raise VaultUnavailable("notification_vault_object_unavailable") from None
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_ENVELOPE_BYTES:
                raise VaultIntegrityError("notification_vault_object_invalid")
            envelope = stream.read(_MAX_ENVELOPE_BYTES + 1)
        if len(envelope) < len(_MAGIC) + 1 + _NONCE_BYTES + 16 or envelope[:4] != _MAGIC:
            raise VaultIntegrityError("notification_vault_envelope_invalid")
        version_length = envelope[4]
        offset = 5
        if not 1 <= version_length <= 64 or len(envelope) < offset + version_length + _NONCE_BYTES + 16:
            raise VaultIntegrityError("notification_vault_envelope_invalid")
        try:
            version = envelope[offset:offset + version_length].decode("utf-8")
        except UnicodeDecodeError:
            raise VaultIntegrityError("notification_vault_key_version_invalid") from None
        key = self.keyring.get(version)
        if key is None:
            raise VaultUnavailable("notification_vault_decryption_key_unavailable")
        offset += version_length
        nonce = envelope[offset:offset + _NONCE_BYTES]
        ciphertext = envelope[offset + _NONCE_BYTES:]
        try:
            return AESGCM(key).decrypt(
                nonce, ciphertext, self._aad(hospital_id, object_id, purpose)
            )
        except InvalidTag:
            raise VaultIntegrityError("notification_vault_authentication_failed") from None

    @staticmethod
    def _aad(hospital_id: UUID, object_id: UUID, purpose: str) -> bytes:
        return f"medical-ai-vault:v1:{hospital_id}:{object_id}:{purpose}".encode("utf-8")
