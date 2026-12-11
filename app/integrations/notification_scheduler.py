"""Bounded, tenant-scoped notification scheduling and stale-work detection.

The host scheduler (cron, systemd, Kubernetes, or an offline node supervisor) calls
run_notification_scheduler_tick for one hospital at a time after establishing the
PostgreSQL RLS tenant context. This module intentionally owns no global tenant scan,
thread, timer, network client, or provider credentials.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.notifications import (
    NotificationDeliveryAttempt,
    NotificationIntent,
    NotificationProviderReceipt,
)


@dataclass(frozen=True, slots=True)
class NotificationSchedulerResult:
    due_intents_seen: int
    intents_dispatched: int
    dispatch_errors: int
    pending_receipts_seen: int
    receipts_processed: int
    receipt_errors: int
    stale_provider_attempt_ids: tuple[UUID, ...]


def run_notification_scheduler_tick(
    db: Session,
    *,
    hospital_id: UUID,
    dispatch_one: Callable[[UUID], object],
    process_receipt: Callable[[UUID], object],
    now: datetime | None = None,
    batch_size: int = 50,
    stale_after: timedelta = timedelta(minutes=15),
) -> NotificationSchedulerResult:
    """Run one bounded tick for exactly one hospital.

    The caller must set app.current_hospital_id on this same DB connection before
    calling. The callbacks must use the same tenant context and their own row locks.
    Callback functions own their transaction boundaries. Failures are counted but
    never logged here because provider exceptions may contain sensitive data.
    """
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("timezone_required")
    if not 1 <= batch_size <= 250:
        raise ValueError("notification_scheduler_batch_size_out_of_range")
    if stale_after < timedelta(minutes=1) or stale_after > timedelta(hours=24):
        raise ValueError("notification_scheduler_stale_window_out_of_range")

    due_ids = tuple(db.scalars(
        select(NotificationIntent.id)
        .where(
            NotificationIntent.hospital_id == hospital_id,
            NotificationIntent.status.in_(("queued", "retry_scheduled")),
            NotificationIntent.next_attempt_at <= current,
        )
        .order_by(NotificationIntent.next_attempt_at, NotificationIntent.created_at)
        .limit(batch_size)
    ).all())

    dispatched = 0
    dispatch_errors = 0
    for intent_id in due_ids:
        try:
            dispatch_one(intent_id)
            dispatched += 1
        except Exception:  # noqa: BLE001 - isolate one tenant-scoped work item and continue bounded batch.
            dispatch_errors += 1

    receipt_ids = tuple(db.scalars(
        select(NotificationProviderReceipt.id)
        .where(
            NotificationProviderReceipt.hospital_id == hospital_id,
            NotificationProviderReceipt.processing_state == "received",
        )
        .order_by(NotificationProviderReceipt.received_at, NotificationProviderReceipt.id)
        .limit(batch_size)
    ).all())

    processed = 0
    receipt_errors = 0
    for receipt_id in receipt_ids:
        try:
            process_receipt(receipt_id)
            processed += 1
        except Exception:  # noqa: BLE001 - isolate one receipt and continue bounded batch.
            receipt_errors += 1

    # Accepted attempts and ambiguous pre-send reservations are NOT requeued.
    # Operator/provider reconciliation must establish the true remote outcome.
    stale_cutoff = current - stale_after
    stale_ids = tuple(db.scalars(
        select(NotificationDeliveryAttempt.id)
        .join(
            NotificationIntent,
            (NotificationIntent.hospital_id == NotificationDeliveryAttempt.hospital_id)
            & (NotificationIntent.id == NotificationDeliveryAttempt.intent_id),
        )
        .where(
            NotificationDeliveryAttempt.hospital_id == hospital_id,
            or_(
                (
                    (NotificationDeliveryAttempt.outcome == "accepted")
                    & NotificationDeliveryAttempt.provider_reference.is_not(None)
                    & NotificationDeliveryAttempt.provider_status.in_(("accepted", "sent"))
                ),
                NotificationDeliveryAttempt.outcome.in_(("submitting", "outcome_unknown")),
            ),
            NotificationDeliveryAttempt.attempted_at <= stale_cutoff,
            NotificationIntent.status == "processing",
        )
        .order_by(NotificationDeliveryAttempt.attempted_at)
        .limit(batch_size)
    ).all())

    return NotificationSchedulerResult(
        due_intents_seen=len(due_ids),
        intents_dispatched=dispatched,
        dispatch_errors=dispatch_errors,
        pending_receipts_seen=len(receipt_ids),
        receipts_processed=processed,
        receipt_errors=receipt_errors,
        stale_provider_attempt_ids=stale_ids,
    )
