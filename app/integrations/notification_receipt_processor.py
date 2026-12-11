"""Apply authenticated provider receipts to one integration-scoped delivery attempt.

Callers must establish hospital RLS context and commit the returned transaction.
This service never accepts raw webhook bytes and never trusts unsigned status fields.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.integrations import HospitalIntegration
from app.models.notifications import (
    NotificationDeliveryAttempt,
    NotificationEvent,
    NotificationIntent,
    NotificationProviderReceipt,
)


_EVENT_STATUS = {
    "accepted": "accepted",
    "sent": "sent",
    "delivered": "delivered",
    "failed": "failed",
    "bounced": "bounced",
}
_CHANNEL_CAPABILITY = {"sms": "sms", "email": "email", "push": "push"}
_PROGRESS = {"accepted": 0, "sent": 1, "delivered": 2}
_TERMINAL = {"delivered", "failed", "bounced"}


@dataclass(frozen=True, slots=True)
class ProviderReceiptProcessingResult:
    status: str
    code: str
    receipt_id: UUID
    attempt_id: UUID | None = None


def _ignore(
    receipt: NotificationProviderReceipt, code: str
) -> ProviderReceiptProcessingResult:
    receipt.processing_state = "ignored"
    receipt.processing_note = code
    return ProviderReceiptProcessingResult("ignored", code, receipt.id)


def process_provider_receipt(
    db: Session, *, hospital_id: UUID, receipt_id: UUID
) -> ProviderReceiptProcessingResult:
    """Process one pending receipt under a caller-established tenant RLS context.

    Row locks serialize receipt retries and competing provider events. The database's
    partial unique index guarantees at most one attempt for a hospital/integration/ref.
    """
    receipt = db.scalar(
        select(NotificationProviderReceipt)
        .where(
            NotificationProviderReceipt.hospital_id == hospital_id,
            NotificationProviderReceipt.id == receipt_id,
        )
        .with_for_update()
    )
    if receipt is None:
        return ProviderReceiptProcessingResult(
            "not_found", "provider_receipt_not_found", receipt_id
        )
    if receipt.processing_state != "received":
        return ProviderReceiptProcessingResult(
            receipt.processing_state, "provider_receipt_already_processed", receipt.id
        )

    integration = db.scalar(
        select(HospitalIntegration)
        .where(
            HospitalIntegration.hospital_id == hospital_id,
            HospitalIntegration.id == receipt.integration_id,
        )
        .with_for_update()
    )
    if integration is None or integration.status != "enabled":
        return _ignore(receipt, "integration_not_enabled")
    if integration.capability not in _CHANNEL_CAPABILITY.values():
        return _ignore(receipt, "integration_capability_unsupported")
    if not receipt.provider_reference:
        return _ignore(receipt, "provider_reference_missing")

    attempt = db.scalar(
        select(NotificationDeliveryAttempt)
        .where(
            NotificationDeliveryAttempt.hospital_id == hospital_id,
            NotificationDeliveryAttempt.integration_id == integration.id,
            NotificationDeliveryAttempt.provider_reference == receipt.provider_reference,
        )
        .with_for_update()
    )
    if attempt is None:
        return _ignore(receipt, "provider_reference_unmatched")

    intent = db.scalar(
        select(NotificationIntent)
        .where(
            NotificationIntent.hospital_id == hospital_id,
            NotificationIntent.id == attempt.intent_id,
        )
        .with_for_update()
    )
    if intent is None:
        return _ignore(receipt, "notification_intent_unmatched")
    if _CHANNEL_CAPABILITY.get(intent.channel) != integration.capability:
        return _ignore(receipt, "delivery_channel_mismatch")
    if attempt.provider_name != integration.integration_key:
        return _ignore(receipt, "provider_identity_mismatch")

    target = _EVENT_STATUS.get(receipt.event_type)
    current = attempt.provider_status
    if target is None or current not in _EVENT_STATUS.values():
        return _ignore(receipt, "provider_status_unrecognized")

    # Delivered and failure outcomes are terminal. Late or contradictory callbacks
    # are retained as ignored receipts and cannot regress a terminal state.
    if current in _TERMINAL and target != current:
        return _ignore(receipt, "terminal_delivery_state_immutable")
    if current in _PROGRESS and target in _PROGRESS and _PROGRESS[target] < _PROGRESS[current]:
        return _ignore(receipt, "stale_provider_event")
    if current == target:
        receipt.processing_state = "applied"
        receipt.processing_note = "state_already_current"
        return ProviderReceiptProcessingResult(
            "applied", "state_already_current", receipt.id, attempt.id
        )

    attempt.provider_status = target
    if target == "delivered":
        intent.status = "delivered"
    elif target in {"failed", "bounced"} and attempt.attempt_number == intent.attempt_count:
        intent.status = "failed"
    receipt.processing_state = "applied"
    receipt.processing_note = None
    db.add(NotificationEvent(
        hospital_id=hospital_id,
        intent_id=intent.id,
        event_type="provider_delivery_updated",
        event_metadata={
            "channel": intent.channel,
            "integration_id": str(integration.id),
            "provider_event_id": receipt.provider_event_id,
            "provider_event_type": receipt.event_type,
            "provider_reference": receipt.provider_reference,
            "body_sha256": receipt.body_sha256,
            "provider_status": target,
        },
    ))
    return ProviderReceiptProcessingResult(
        "applied", "provider_delivery_state_updated", receipt.id, attempt.id
    )
