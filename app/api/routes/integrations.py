from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.audit import write_audit_event
from app.api.deps import get_current_context
from app.db.session import get_db
from app.models import HospitalIntegration, HospitalMembership, Role
from app.schemas.integrations import (
    HospitalIntegrationCreate,
    HospitalIntegrationRead,
    HospitalIntegrationUpdate,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])
_ADMIN_ROLES = {
    "hospital_admin", "hospital_director", "medical_director",
    "operations_manager", "it_admin", "system_administrator",
}


def _require_integration_admin(db: Session, user_id: UUID, hospital_id: UUID) -> None:
    membership = db.scalar(select(HospitalMembership).where(
        HospitalMembership.hospital_id == hospital_id,
        HospitalMembership.user_id == user_id,
        HospitalMembership.status == "active",
    ))
    role = db.get(Role, membership.role_id) if membership else None
    role_name = role.name.strip().casefold().replace(" ", "_") if role else ""
    if role_name not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail={"code": "integration_administrator_required"})


def _restore_context(db: Session, user_id: UUID, hospital_id: UUID) -> None:
    db.execute(text("SELECT set_config('app.current_hospital_id', :v, true)"), {"v": str(hospital_id)})
    db.execute(text("SELECT set_config('app.current_user_id', :v, true)"), {"v": str(user_id)})


def _read(row: HospitalIntegration) -> HospitalIntegrationRead:
    return HospitalIntegrationRead(
        id=row.id,
        integration_key=row.integration_key,
        capability=row.capability,
        display_name=row.display_name,
        status=row.status,
        secret_configured=row.secret_ref is not None,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("", response_model=list[HospitalIntegrationRead])
def list_integrations(context: tuple = Depends(get_current_context), db: Session = Depends(get_db)):
    user, hospital_id = context
    _require_integration_admin(db, user.id, hospital_id)
    rows = db.scalars(select(HospitalIntegration).where(
        HospitalIntegration.hospital_id == hospital_id,
    ).order_by(HospitalIntegration.integration_key)).all()
    return [_read(row) for row in rows]


@router.post("", response_model=HospitalIntegrationRead, status_code=status.HTTP_201_CREATED)
def register_integration(payload: HospitalIntegrationCreate, context: tuple = Depends(get_current_context), db: Session = Depends(get_db)):
    user, hospital_id = context
    _require_integration_admin(db, user.id, hospital_id)
    row = HospitalIntegration(
        hospital_id=hospital_id,
        integration_key=payload.integration_key,
        capability=payload.capability,
        display_name=payload.display_name,
        secret_ref=payload.secret_ref,
        status="disabled",
        created_by_user_id=user.id,
        updated_by_user_id=user.id,
    )
    db.add(row)
    try:
        db.flush()
        write_audit_event(
            db, hospital_id=hospital_id, actor_user_id=user.id,
            action="integrations.registered", resource_type="hospital_integration",
            resource_id=str(row.id),
            metadata={"integration_key": row.integration_key, "capability": row.capability, "status": "disabled"},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "integration_key_already_registered"}) from None
    _restore_context(db, user.id, hospital_id)
    db.refresh(row)
    return _read(row)


@router.patch("/{integration_id}", response_model=HospitalIntegrationRead)
def update_integration(integration_id: UUID, payload: HospitalIntegrationUpdate, context: tuple = Depends(get_current_context), db: Session = Depends(get_db)):
    user, hospital_id = context
    _require_integration_admin(db, user.id, hospital_id)
    row = db.scalar(select(HospitalIntegration).where(
        HospitalIntegration.hospital_id == hospital_id,
        HospitalIntegration.id == integration_id,
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "integration_not_found"})
    changes = payload.model_dump(exclude_unset=True)
    next_secret = changes.get("secret_ref", row.secret_ref)
    next_status = changes.get("status", row.status)
    if next_status == "enabled" and next_secret is None:
        raise HTTPException(status_code=409, detail={"code": "opaque_secret_reference_required_before_enable"})
    for field in ("display_name", "secret_ref", "status"):
        if field in changes:
            setattr(row, field, changes[field])
    row.version += 1
    row.updated_by_user_id = user.id
    write_audit_event(
        db, hospital_id=hospital_id, actor_user_id=user.id,
        action="integrations.configuration_updated", resource_type="hospital_integration",
        resource_id=str(row.id),
        metadata={
            "integration_key": row.integration_key,
            "capability": row.capability,
            "status": row.status,
            "version": row.version,
            "secret_configured": row.secret_ref is not None,
        },
    )
    db.commit()
    _restore_context(db, user.id, hospital_id)
    db.refresh(row)
    return _read(row)
