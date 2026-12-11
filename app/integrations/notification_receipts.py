"""Durable idempotency storage for already-authenticated provider callbacks.

This layer never accepts raw callback bodies and never mutates notification intents.
The caller must authenticate the exact request bytes first and establish hospital RLS.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.integrations.notification_callbacks import VerifiedNotificationCallback
from app.models.integrations import HospitalIntegration
from app.models.notifications import NotificationProviderReceipt


_ALLOWED_EVENT_TYPES = {"accepted", "sent", "delivered", "failed", "bounced"}
_PROVIDER_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$")


class ProviderReceiptRejected(ValueError):
    """Receipt failed integration, event or metadata policy."""


@dataclass(frozen=True, slots=True)
class ProviderReceiptResult:
    receipt: NotificationProviderReceipt
    created: bool


def record_authenticated_provider_receipt(
    db: Session,
    *,
    hospital_id: UUID,
    integration_id: UUID,
    verified: VerifiedNotificationCallback,
    event_type: str,
    provider_reference: str | None,
) -> ProviderReceiptResult:
    """Persist one safe receipt; concurrent duplicate events resolve to one row.

    The unique key is hospital + integration + provider event ID. PostgreSQL
    ON CONFLICT DO NOTHING makes the insert race-safe. The existing receipt is
    returned for retries, without replacing its original authenticated metadata.
    """
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", verified.provider_event_id):
        raise ProviderReceiptRejected("invalid_provider_event_id")
    if event_type not in _ALLOWED_EVENT_TYPES:
        raise ProviderReceiptRejected("unsupported_provider_event_type")
    if provider_reference is not None and not _PROVIDER_REFERENCE.fullmatch(provider_reference):
        raise ProviderReceiptRejected("invalid_provider_reference")
    if not re.fullmatch(r"[0-9a-f]{64}", verified.body_sha256):
        raise ProviderReceiptRejected("invalid_callback_digest")
    if verified.received_at.tzinfo is None or verified.timestamp < 0:
        raise ProviderReceiptRejected("invalid_verified_callback_metadata")

    integration = db.scalar(select(HospitalIntegration).where(
        HospitalIntegration.hospital_id == hospital_id,
        HospitalIntegration.id == integration_id,
    ))
    if integration is None or integration.status != "enabled":
        raise ProviderReceiptRejected("notification_integration_not_enabled")
    if integration.capability not in {"sms", "email", "push"}:
        raise ProviderReceiptRejected("integration_capability_not_supported_for_callbacks")

    values = {
        "hospital_id": hospital_id,
        "integration_id": integration_id,
        "provider_event_id": verified.provider_event_id,
        "event_type": event_type,
        "provider_reference": provider_reference,
        "body_sha256": verified.body_sha256,
        "signed_timestamp": verified.timestamp,
        "processing_state": "received",
        "received_at": verified.received_at,
    }
    statement = (
        insert(NotificationProviderReceipt)
        .values(**values)
        .on_conflict_do_nothing(
            constraint="uq_notification_provider_receipt_event"
        )
        .returning(NotificationProviderReceipt.id)
    )
    inserted_id = db.scalar(statement)
    db.flush()
    receipt = db.scalar(select(NotificationProviderReceipt).where(
        NotificationProviderReceipt.hospital_id == hospital_id,
        NotificationProviderReceipt.integration_id == integration_id,
        NotificationProviderReceipt.provider_event_id == verified.provider_event_id,
    ).with_for_update())
    if receipt is None:
        raise ProviderReceiptRejected("provider_receipt_persistence_failed")
    if not inserted_id and (
        receipt.body_sha256 != verified.body_sha256
        or receipt.signed_timestamp != verified.timestamp
    ):
        raise ProviderReceiptRejected("provider_event_id_reused_with_different_payload")
    return ProviderReceiptResult(receipt=receipt, created=inserted_id is not None)
