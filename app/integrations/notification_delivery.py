"""Safe notification delivery boundary for provider adapters.

This module deliberately does not implement network transport or secret resolution.
A worker may use it only after obtaining an enabled, hospital-scoped integration,
an encrypted payload reference from the approved vault, and a configured adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from typing import Protocol


class NotificationProviderFailure(Exception):
    """Safe provider failure classification; never carry raw provider response text."""

    def __init__(self, code: str, *, retryable: bool) -> None:
        if not code or len(code) > 80:
            raise ValueError("invalid_notification_provider_error_code")
        self.code = code
        self.retryable = retryable
        super().__init__(code)


from uuid import UUID

from app.integrations.contracts import (
    DeliveryRequest,
    IntegrationAdapter,
    IntegrationCapability,
    PartnerAcknowledgement,
)


_CHANNEL_CAPABILITY = {
    "sms": IntegrationCapability.SMS,
    "email": IntegrationCapability.EMAIL,
    "push": IntegrationCapability.PUSH,
}
_MAX_RETRY_SECONDS = 60 * 60
_BASE_RETRY_SECONDS = 30
_VAULT_REF = re.compile(r"^vault://[0-9a-fA-F-]{36}$")


class EncryptedNotificationPayloadStore(Protocol):
    """Vault boundary. Implementations encrypt before persistence and return opaque refs."""

    def store_notification(
        self, *, hospital_id: UUID, intent_id: UUID, title: str, body: str
    ) -> tuple[str, str]:
        """Return (vault:// reference, lowercase SHA-256 digest); never log content."""
        ...


class NotificationAdapterResolver(Protocol):
    """Resolve an adapter only after hospital-scoped secret and connector validation."""

    def resolve(
        self, *, hospital_id: UUID, integration_id: UUID, secret_ref: str
    ) -> IntegrationAdapter:
        ...


class CallbackAcknowledgementVerifier(Protocol):
    """Verify provider callback authenticity, destination, event and replay identity."""

    def verify(
        self, *, hospital_id: UUID, integration_id: UUID, headers: dict[str, str], body: bytes
    ) -> PartnerAcknowledgement:
        ...


@dataclass(frozen=True, slots=True)
class NotificationDeliveryPlan:
    request: DeliveryRequest
    capability: IntegrationCapability


def capability_for_channel(channel: str) -> IntegrationCapability:
    """Return the only supported external capability for a notification channel."""
    try:
        return _CHANNEL_CAPABILITY[channel]
    except KeyError:
        raise ValueError("external_notification_channel_required") from None


def validate_notification_integration(*, channel: str, integration: object) -> IntegrationCapability:
    """Fail closed unless the selected connector is enabled for this exact channel."""
    capability = capability_for_channel(channel)
    if getattr(integration, "status", None) != "enabled":
        raise ValueError("notification_integration_disabled")
    if getattr(integration, "capability", None) != capability.value:
        raise ValueError("notification_integration_capability_mismatch")
    secret_ref = getattr(integration, "secret_ref", None)
    if not isinstance(secret_ref, str) or not secret_ref.startswith("vault://"):
        raise ValueError("notification_integration_secret_unconfigured")
    return capability


def build_notification_delivery_plan(
    *,
    hospital_id: UUID,
    recipient_user_id: UUID,
    idempotency_key: str,
    channel: str,
    integration: object,
    encrypted_payload_ref: str,
    payload_sha256: str,
) -> NotificationDeliveryPlan:
    """Build a reference-only request; recipient UUID is resolved by the provider adapter."""
    capability = validate_notification_integration(channel=channel, integration=integration)
    if not _VAULT_REF.fullmatch(encrypted_payload_ref):
        raise ValueError("encrypted_notification_payload_reference_required")
    request = DeliveryRequest(
        hospital_id=str(hospital_id),
        destination_id=str(recipient_user_id),
        idempotency_key=idempotency_key,
        event_type=f"notification.{channel}",
        payload_sha256=payload_sha256,
        encrypted_payload_ref=encrypted_payload_ref,
    )
    return NotificationDeliveryPlan(request=request, capability=capability)


def retry_at(*, attempt_number: int, now: datetime | None = None) -> datetime:
    """Bounded exponential backoff for retryable provider failures."""
    if attempt_number < 1 or attempt_number > 8:
        raise ValueError("invalid_notification_attempt_number")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("timezone_required")
    delay = min(_BASE_RETRY_SECONDS * (2 ** (attempt_number - 1)), _MAX_RETRY_SECONDS)
    return current + timedelta(seconds=delay)


def verified_acknowledgement_reference(ack: PartnerAcknowledgement) -> str:
    """Return only the opaque verified receipt reference for persistence."""
    if not isinstance(ack, PartnerAcknowledgement):
        raise ValueError("verified_partner_acknowledgement_required")
    if ack.verified_at > datetime.now(timezone.utc):
        raise ValueError("acknowledgement_timestamp_in_future")
    if len(ack.reference) > 160:
        raise ValueError("acknowledgement_reference_too_long")
    return ack.reference
