"""Hospital-scoped resolver for the Africa's Talking SMS adapter."""
from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.integrations.providers.africastalking_sms import (
    AfricaTalkingSmsAdapter,
    AfricaTalkingSmsConfig,
)
from app.integrations.secure_vault import LocalEncryptedNotificationVault


class AfricaTalkingSmsAdapterResolver:
    """Resolve SMS credentials only from the encrypted tenant vault."""

    def __init__(
        self,
        *,
        vault: LocalEncryptedNotificationVault,
        resolve_phone: Callable[[UUID, UUID], str],
        timeout_seconds: float = 8.0,
    ) -> None:
        self.vault = vault
        self.resolve_phone = resolve_phone
        self.timeout_seconds = timeout_seconds

    def resolve(
        self, *, hospital_id: UUID, integration_id: UUID, secret_ref: str
    ) -> AfricaTalkingSmsAdapter:
        secret = self.vault.resolve_integration_secret(
            hospital_id=hospital_id,
            integration_id=integration_id,
            secret_ref=secret_ref,
        )
        config = AfricaTalkingSmsConfig.from_secret(secret)

        def load_payload(
            tenant_id: UUID, payload_ref: str, digest: str
        ) -> dict[str, str]:
            return self.vault.load_notification(
                hospital_id=tenant_id,
                encrypted_payload_ref=payload_ref,
                expected_sha256=digest,
            )

        return AfricaTalkingSmsAdapter(
            config=config,
            load_payload=load_payload,
            resolve_phone=self.resolve_phone,
            timeout_seconds=self.timeout_seconds,
        )
