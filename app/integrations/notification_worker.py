"""Transactional dispatch worker for externally delivered notifications.

The worker is intentionally dependency-injected: production wiring must supply a
hospital-scoped vault and secret-aware adapter resolver. No provider SDK or credentials
are loaded by this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.notification_delivery import (
    EncryptedNotificationPayloadStore,
    NotificationAdapterResolver,
    NotificationProviderFailure,
    build_notification_delivery_plan,
    capability_for_channel,
    retry_at,
    verified_acknowledgement_reference,
)
from app.models import HospitalIntegration, HospitalMembership, PatientConsent, User
from app.models.patient_portal import PatientPortalLink
from app.models.notifications import (
    NotificationDeliveryAttempt,
    NotificationEvent,
    NotificationIntent,
    NotificationPreference,
    NotificationTemplate,
)


@dataclass(frozen=True, slots=True)
class NotificationDispatchResult:
    status: str
    code: str
    intent_id: UUID


def _quiet_hours_active(preference: NotificationPreference, now: datetime) -> bool:
    if not preference.quiet_start or not preference.quiet_end:
        return False
    try:
        local_now = now.astimezone(ZoneInfo(preference.timezone_name))
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("invalid_notification_timezone") from None
    current = local_now.hour * 60 + local_now.minute
    start_hour, start_minute = map(int, preference.quiet_start.split(":"))
    end_hour, end_minute = map(int, preference.quiet_end.split(":"))
    start = start_hour * 60 + start_minute
    end = end_hour * 60 + end_minute
    if start <= end:
        return start <= current < end
    return current >= start or current < end


def _record_failure(
    db: Session,
    intent: NotificationIntent,
    *,
    provider_name: str,
    attempt_number: int,
    error_code: str,
    retryable: bool,
    now: datetime,
) -> NotificationDispatchResult:
    should_retry = retryable and attempt_number < intent.max_attempts
    intent.attempt_count = attempt_number
    intent.status = "retry_scheduled" if should_retry else "failed"
    if should_retry:
        intent.next_attempt_at = retry_at(attempt_number=attempt_number, now=now)
        event_type = "retry_scheduled"
        outcome = "retryable_failure"
    else:
        event_type = "delivery_failed"
        outcome = "terminal_failure"
    db.add(NotificationDeliveryAttempt(
        hospital_id=intent.hospital_id,
        intent_id=intent.id,
        attempt_number=attempt_number,
        provider_name=provider_name,
        outcome=outcome,
        error_code=error_code,
    ))
    db.add(NotificationEvent(
        hospital_id=intent.hospital_id,
        intent_id=intent.id,
        event_type=event_type,
        event_metadata={"channel": intent.channel, "error_code": error_code},
    ))
    db.commit()
    return NotificationDispatchResult(
        status=intent.status, code=error_code, intent_id=intent.id
    )


def dispatch_notification_intent(
    db: Session,
    *,
    hospital_id: UUID,
    intent_id: UUID,
    payload_store: EncryptedNotificationPayloadStore,
    adapter_resolver: NotificationAdapterResolver,
    now: datetime | None = None,
) -> NotificationDispatchResult:
    """Dispatch one due intent; caller must establish the hospital RLS context.

    The intent row is locked while a durable attempt reservation is committed before
    the adapter call. The lock is released before network activity; processing state
    prevents another worker from claiming the same intent. Ambiguous outcomes are
    retained for reconciliation and are never automatically resent.
    """
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("timezone_required")
    intent = db.scalar(select(NotificationIntent).where(
        NotificationIntent.hospital_id == hospital_id,
        NotificationIntent.id == intent_id,
    ).with_for_update())
    if intent is None:
        return NotificationDispatchResult("not_found", "notification_intent_not_found", intent_id)
    if intent.status not in {"queued", "retry_scheduled"}:
        return NotificationDispatchResult("unchanged", "notification_not_dispatchable", intent.id)
    if intent.next_attempt_at > current:
        return NotificationDispatchResult("deferred", "notification_not_due", intent.id)
    if intent.attempt_count >= intent.max_attempts:
        intent.status = "failed"
        db.add(NotificationEvent(
            hospital_id=hospital_id, intent_id=intent.id, event_type="delivery_failed",
            event_metadata={"reason": "notification_attempt_limit_exhausted"},
        ))
        db.commit()
        return NotificationDispatchResult("failed", "notification_attempt_limit_exhausted", intent.id)
    if intent.channel not in {"sms", "email", "push"}:
        return NotificationDispatchResult("blocked", "external_channel_required", intent.id)

    template = db.scalar(select(NotificationTemplate).where(
        NotificationTemplate.hospital_id == hospital_id,
        NotificationTemplate.id == intent.template_id,
        NotificationTemplate.status == "published",
        NotificationTemplate.channel == intent.channel,
    ))
    if (
        template is None
        or template.content_classification != "operational"
        or bool(template.allowed_placeholders)
    ):
        return NotificationDispatchResult("blocked", "external_template_not_approved", intent.id)

    recipient = db.scalar(select(User).where(User.id == intent.recipient_user_id, User.is_active.is_(True)))
    if recipient is None:
        intent.status = "cancelled"
        db.add(NotificationEvent(
            hospital_id=hospital_id, intent_id=intent.id, event_type="cancelled",
            event_metadata={"reason": "recipient_inactive"},
        ))
        db.commit()
        return NotificationDispatchResult("cancelled", "recipient_inactive", intent.id)

    membership = db.scalar(select(HospitalMembership).where(
        HospitalMembership.hospital_id == hospital_id,
        HospitalMembership.user_id == intent.recipient_user_id,
        HospitalMembership.status == "active",
    ))
    portal_link = None
    if intent.patient_id is not None:
        portal_link = db.scalar(select(PatientPortalLink).where(
            PatientPortalLink.hospital_id == hospital_id,
            PatientPortalLink.patient_id == intent.patient_id,
            PatientPortalLink.portal_user_id == intent.recipient_user_id,
            PatientPortalLink.status == "active",
            (PatientPortalLink.expires_at.is_(None) | (PatientPortalLink.expires_at > current)),
        ))
    if membership is None and portal_link is None:
        intent.status = "cancelled"
        db.add(NotificationEvent(
            hospital_id=hospital_id, intent_id=intent.id, event_type="cancelled",
            event_metadata={"reason": "recipient_hospital_access_revoked"},
        ))
        db.commit()
        return NotificationDispatchResult("cancelled", "recipient_hospital_access_revoked", intent.id)

    preference = db.scalar(select(NotificationPreference).where(
        NotificationPreference.hospital_id == hospital_id,
        NotificationPreference.user_id == intent.recipient_user_id,
    ))
    preference_field = {"sms": "sms_enabled", "email": "email_enabled", "push": "push_enabled"}[intent.channel]
    if preference is None or not getattr(preference, preference_field):
        intent.status = "cancelled"
        db.add(NotificationEvent(
            hospital_id=hospital_id, intent_id=intent.id, event_type="cancelled",
            event_metadata={"reason": "recipient_channel_opt_out"},
        ))
        db.commit()
        return NotificationDispatchResult("cancelled", "recipient_channel_opt_out", intent.id)

    try:
        quiet = _quiet_hours_active(preference, current)
    except ValueError:
        return NotificationDispatchResult("blocked", "invalid_notification_timezone", intent.id)
    if quiet:
        intent.status = "retry_scheduled"
        intent.next_attempt_at = current + timedelta(minutes=15)
        db.add(NotificationEvent(
            hospital_id=hospital_id, intent_id=intent.id, event_type="retry_scheduled",
            event_metadata={"reason": "recipient_quiet_hours"},
        ))
        db.commit()
        return NotificationDispatchResult("deferred", "recipient_quiet_hours", intent.id)

    if intent.patient_id is not None:
        consent = db.scalar(select(PatientConsent).where(
            PatientConsent.hospital_id == hospital_id,
            PatientConsent.id == intent.consent_id,
            PatientConsent.patient_id == intent.patient_id,
            PatientConsent.status == "granted",
            PatientConsent.purpose == intent.purpose,
        ))
        if consent is None or (consent.expires_at is not None and consent.expires_at <= current):
            intent.status = "cancelled"
            db.add(NotificationEvent(
                hospital_id=hospital_id, intent_id=intent.id, event_type="cancelled",
                event_metadata={"reason": "patient_consent_inactive"},
            ))
            db.commit()
            return NotificationDispatchResult("cancelled", "patient_consent_inactive", intent.id)
        allowed_channels = consent.scope.get("channels", []) if isinstance(consent.scope, dict) else []
        if intent.channel not in allowed_channels:
            intent.status = "cancelled"
            db.add(NotificationEvent(
                hospital_id=hospital_id, intent_id=intent.id, event_type="cancelled",
                event_metadata={"reason": "patient_consent_channel_not_allowed"},
            ))
            db.commit()
            return NotificationDispatchResult("cancelled", "patient_consent_channel_not_allowed", intent.id)

    capability = capability_for_channel(intent.channel)
    integrations = db.scalars(select(HospitalIntegration).where(
        HospitalIntegration.hospital_id == hospital_id,
        HospitalIntegration.status == "enabled",
        HospitalIntegration.capability == capability.value,
    ).order_by(HospitalIntegration.integration_key.asc()).limit(2)).all()
    if len(integrations) != 1:
        return NotificationDispatchResult("blocked", "unique_enabled_notification_integration_required", intent.id)
    integration = integrations[0]

    # Vault and secret resolution failures leave the intent queued for operator recovery.
    payload_ref, payload_digest = payload_store.store_notification(
        hospital_id=hospital_id,
        intent_id=intent.id,
        title=intent.rendered_title,
        body=intent.rendered_body,
    )
    plan = build_notification_delivery_plan(
        hospital_id=hospital_id,
        recipient_user_id=intent.recipient_user_id,
        idempotency_key=intent.idempotency_key,
        channel=intent.channel,
        integration=integration,
        encrypted_payload_ref=payload_ref,
        payload_sha256=payload_digest,
    )
    adapter = adapter_resolver.resolve(
        hospital_id=hospital_id,
        integration_id=integration.id,
        secret_ref=integration.secret_ref,
    )
    if adapter.capability != plan.capability:
        return NotificationDispatchResult("blocked", "resolved_adapter_capability_mismatch", intent.id)
    # Commit a durable reservation before crossing the provider boundary.
    attempt_number = intent.attempt_count + 1
    intent.attempt_count = attempt_number
    intent.status = "processing"
    reservation = NotificationDeliveryAttempt(
        hospital_id=hospital_id,
        intent_id=intent.id,
        attempt_number=attempt_number,
        provider_name=integration.integration_key,
        integration_id=integration.id,
        outcome="submitting",
    )
    db.add(reservation)
    db.add(NotificationEvent(
        hospital_id=hospital_id,
        intent_id=intent.id,
        event_type="dispatch_started",
        event_metadata={"channel": intent.channel, "integration_key": integration.integration_key},
    ))
    db.commit()

    try:
        acknowledgement = adapter.deliver(plan.request)
        provider_reference = verified_acknowledgement_reference(acknowledgement)
    except NotificationProviderFailure as exc:
        reservation.outcome = "outcome_unknown"
        reservation.error_code = exc.code
        db.commit()
        return NotificationDispatchResult("processing", "provider_outcome_requires_reconciliation", intent.id)
    except Exception:  # noqa: BLE001 - provider SDKs may raise untyped errors after remote acceptance.
        reservation.outcome = "outcome_unknown"
        reservation.error_code = "provider_internal_error"
        db.commit()
        return NotificationDispatchResult("processing", "provider_outcome_requires_reconciliation", intent.id)

    reservation.provider_reference = provider_reference
    reservation.provider_status = "accepted"
    reservation.outcome = "accepted"
    db.add(NotificationEvent(
        hospital_id=hospital_id,
        intent_id=intent.id,
        event_type="delivery_accepted",
        event_metadata={
            "channel": intent.channel,
            "integration_key": integration.integration_key,
            "provider_reference": provider_reference,
        },
    ))
    db.commit()
    return NotificationDispatchResult("processing", "provider_accepted_pending_delivery", intent.id)
