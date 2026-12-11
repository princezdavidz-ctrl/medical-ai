"""Africa's Talking SMS adapter with strict configuration and response handling.

The resolver must decrypt provider configuration from the hospital-scoped vault and
inject an approved phone-number resolver. No raw phone number, message, API key or
provider response body is logged or persisted by this adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
import ssl
from collections.abc import Callable
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from app.integrations.contracts import (
    AdapterHealth,
    AdapterState,
    DeliveryRequest,
    IntegrationCapability,
    PartnerAcknowledgement,
)
from app.integrations.notification_delivery import NotificationProviderFailure


_PHONE = re.compile(r"^\+[1-9][0-9]{7,14}$")
_MAX_RESPONSE_BYTES = 64_000


@dataclass(frozen=True, slots=True)
class AfricaTalkingSmsConfig:
    username: str
    api_key: str
    sender_id: str | None = None
    sandbox: bool = False

    @classmethod
    def from_secret(cls, secret: bytes) -> AfricaTalkingSmsConfig:
        try:
            data = json.loads(secret.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ValueError("africastalking_secret_invalid") from None
        if not isinstance(data, dict) or set(data) - {"username", "api_key", "sender_id", "sandbox"}:
            raise ValueError("africastalking_secret_invalid")
        username, api_key = data.get("username"), data.get("api_key")
        sender_id, sandbox = data.get("sender_id"), data.get("sandbox", False)
        if not isinstance(username, str) or not username.strip() or len(username) > 80:
            raise ValueError("africastalking_username_invalid")
        if not isinstance(api_key, str) or len(api_key) < 16 or len(api_key) > 512:
            raise ValueError("africastalking_api_key_invalid")
        if sender_id is not None and (
            not isinstance(sender_id, str) or not re.fullmatch(r"[A-Za-z0-9]{1,11}", sender_id)
        ):
            raise ValueError("africastalking_sender_id_invalid")
        if not isinstance(sandbox, bool):
            raise TypeError("africastalking_sandbox_flag_invalid")
        if sandbox and username != "sandbox":
            raise ValueError("africastalking_sandbox_username_required")
        return cls(username=username, api_key=api_key, sender_id=sender_id, sandbox=sandbox)

    @property
    def endpoint(self) -> str:
        host = "api.sandbox.africastalking.com" if self.sandbox else "api.africastalking.com"
        return f"https://{host}/version1/messaging"


class AfricaTalkingSmsAdapter:
    capability = IntegrationCapability.SMS
    # The current Messaging endpoint exposes no request idempotency key.
    supports_idempotency = False

    def __init__(
        self,
        *,
        config: AfricaTalkingSmsConfig,
        load_payload: Callable[[UUID, str, str], dict[str, str]],
        resolve_phone: Callable[[UUID, UUID], str],
        timeout_seconds: float = 8.0,
        opener: Callable[..., object] | None = None,
    ) -> None:
        if not 1 <= timeout_seconds <= 20:
            raise ValueError("provider_timeout_out_of_range")
        self.config = config
        self.load_payload = load_payload
        self.resolve_phone = resolve_phone
        self.timeout_seconds = timeout_seconds
        self.opener = opener or urlopen

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            state=AdapterState.CONFIGURED,
            checked_at=datetime.now(timezone.utc),
            code="credentials_loaded_transport_not_probed",
        )

    def deliver(self, request: DeliveryRequest) -> PartnerAcknowledgement:
        try:
            hospital_id = UUID(request.hospital_id)
            recipient_id = UUID(request.destination_id)
            payload = self.load_payload(
                hospital_id, request.encrypted_payload_ref, request.payload_sha256
            )
            phone = self.resolve_phone(hospital_id, recipient_id)
        except Exception:  # noqa: BLE001 - destination/vault resolvers are fail-closed at the provider boundary.
            raise NotificationProviderFailure(
                "sms_destination_or_payload_unavailable", retryable=False
            ) from None

        if not isinstance(phone, str) or not _PHONE.fullmatch(phone):
            raise NotificationProviderFailure("sms_destination_invalid", retryable=False)
        if (
            not isinstance(payload, dict)
            or set(payload) != {"title", "body"}
            or not isinstance(payload.get("body"), str)
            or not payload["body"].strip()
        ):
            raise NotificationProviderFailure("sms_payload_invalid", retryable=False)

        message = payload["body"]
        if len(message) > 1600:
            raise NotificationProviderFailure("sms_message_too_long", retryable=False)

        body = {
            "username": self.config.username,
            "to": phone,
            "message": message,
        }
        if self.config.sender_id:
            body["from"] = self.config.sender_id
        encoded = urlencode(body).encode("utf-8")
        req = Request(
            self.config.endpoint,
            data=encoded,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
                "apiKey": self.config.api_key,
            },
            method="POST",
        )
        try:
            with self.opener(
                req, timeout=self.timeout_seconds, context=ssl.create_default_context()
            ) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
                status = response.status
        except HTTPError as exc:
            # Do not include provider body or headers in the exception or logs.
            retryable = exc.code in {408, 425, 429, 500, 502, 503, 504}
            raise NotificationProviderFailure(
                "sms_provider_http_error", retryable=retryable
            ) from None
        except (TimeoutError, URLError, OSError):
            # A timeout may occur after remote acceptance. Do not blindly retry.
            raise NotificationProviderFailure(
                "sms_provider_outcome_unknown", retryable=False
            ) from None
        except Exception:  # noqa: BLE001 - unknown transport errors may follow remote acceptance; do not retry.
            raise NotificationProviderFailure(
                "sms_provider_transport_error", retryable=False
            ) from None

        if status < 200 or status >= 300 or len(raw) > _MAX_RESPONSE_BYTES:
            raise NotificationProviderFailure(
                "sms_provider_response_invalid", retryable=False
            )
        try:
            decoded = json.loads(raw.decode("utf-8"))
            recipients = decoded["SMSMessageData"]["Recipients"]
            matches = [
                item for item in recipients
                if isinstance(item, dict) and item.get("number") == phone
            ]
            if len(matches) != 1:
                raise ValueError
            item = matches[0]
            code = int(item["statusCode"])
            reference = item["messageId"]
            if code not in {100, 101, 102} or not isinstance(reference, str):
                raise ValueError
            if (
                not reference.strip()
                or reference.strip().lower() == "none"
                or reference != reference.strip()
                or len(reference) > 160
            ):
                raise ValueError
        except (UnicodeDecodeError, ValueError, TypeError, KeyError):
            raise NotificationProviderFailure(
                "sms_provider_rejected_or_unrecognized_response", retryable=False
            ) from None

        return PartnerAcknowledgement(
            reference=reference,
            verified_at=datetime.now(timezone.utc),
            verification_key_id="africastalking_https_server_authenticated",
        )
