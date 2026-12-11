"""Signed, tenant-scoped provider callback ingress.

The endpoint accepts a deliberately small provider-neutral JSON envelope. Provider-specific
webhook formats must be normalized by a reviewed adapter before they call this boundary.
"""
from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.integrations.notification_callbacks import (
    CallbackAuthenticationError,
    verify_notification_callback,
)
from app.integrations.notification_receipts import (
    ProviderReceiptRejected,
    record_authenticated_provider_receipt,
)
from app.integrations.secure_vault import LocalEncryptedNotificationVault
from app.models import Hospital
from app.models.integrations import HospitalIntegration


router = APIRouter(prefix="/notification-callbacks", tags=["provider callbacks"])
_MAX_CALLBACK_BYTES = 256 * 1024


async def _read_bounded_body(request: Request) -> bytes:
    declared_length = request.headers.get("content-length")
    if declared_length is not None and (
        not declared_length.isdecimal() or int(declared_length) > _MAX_CALLBACK_BYTES
    ):
        raise HTTPException(status_code=413, detail={"code": "callback_payload_rejected"})
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > _MAX_CALLBACK_BYTES:
            raise HTTPException(status_code=413, detail={"code": "callback_payload_rejected"})
    return bytes(body)


@router.post("/{hospital_id}/{integration_id}", status_code=status.HTTP_202_ACCEPTED)
async def receive_provider_callback(
    hospital_id: UUID,
    integration_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
):
    """Authenticate and durably record one provider event; never updates a delivery."""
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail={"code": "callback_content_type_required"})

    raw_body = await _read_bounded_body(request)

    # Establish the requested tenant before touching any hospital-scoped row.
    db.execute(
        text("SELECT set_config('app.current_hospital_id', :hospital_id, true)"),
        {"hospital_id": str(hospital_id)},
    )
    hospital = db.get(Hospital, hospital_id)
    integration = db.scalar(select(HospitalIntegration).where(
        HospitalIntegration.hospital_id == hospital_id,
        HospitalIntegration.id == integration_id,
    ).with_for_update())
    if hospital is None or hospital.status != "active" or integration is None or integration.status != "enabled":
        db.rollback()
        raise HTTPException(status_code=401, detail={"code": "callback_authentication_failed"})
    if integration.capability not in {"sms", "email", "push"} or not integration.secret_ref:
        db.rollback()
        raise HTTPException(status_code=401, detail={"code": "callback_authentication_failed"})

    try:
        vault = LocalEncryptedNotificationVault.from_settings(get_settings())
        secret = vault.resolve_integration_secret(
            hospital_id=hospital_id,
            integration_id=integration_id,
            secret_ref=integration.secret_ref,
        )
    except Exception:  # noqa: BLE001 - fail closed if vault/config resolution raises an unexpected error.
        db.rollback()
        raise HTTPException(status_code=503, detail={"code": "callback_authentication_unavailable"}) from None

    try:
        verified = verify_notification_callback(
            secret=secret,
            timestamp_header=request.headers.get("x-provider-timestamp", ""),
            event_id_header=request.headers.get("x-provider-event-id", ""),
            signature_header=request.headers.get("x-provider-signature", ""),
            raw_body=raw_body,
        )
    except CallbackAuthenticationError:
        db.rollback()
        raise HTTPException(status_code=401, detail={"code": "callback_authentication_failed"}) from None

    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        db.rollback()
        raise HTTPException(status_code=400, detail={"code": "callback_envelope_invalid"}) from None
    if (
        not isinstance(payload, dict)
        or set(payload) - {"event_type", "provider_reference"}
        or not isinstance(payload.get("event_type"), str)
        or (
            "provider_reference" in payload
            and payload["provider_reference"] is not None
            and not isinstance(payload["provider_reference"], str)
        )
    ):
        db.rollback()
        raise HTTPException(status_code=400, detail={"code": "callback_envelope_invalid"})

    try:
        result = record_authenticated_provider_receipt(
            db,
            hospital_id=hospital_id,
            integration_id=integration_id,
            verified=verified,
            event_type=payload["event_type"],
            provider_reference=payload.get("provider_reference"),
        )
        db.commit()
    except ProviderReceiptRejected as exc:
        db.rollback()
        code = str(exc)
        status_code = 409 if code == "provider_event_id_reused_with_different_payload" else 400
        raise HTTPException(status_code=status_code, detail={"code": code}) from None
    except Exception:  # noqa: BLE001 - fail closed on unexpected persistence errors; never acknowledge unrecorded receipts.
        db.rollback()
        raise HTTPException(status_code=503, detail={"code": "callback_receipt_persistence_failed"}) from None

    return {
        "status": "accepted",
        "duplicate": not result.created,
        "receipt_id": str(result.receipt.id),
        "processing_state": result.receipt.processing_state,
    }
