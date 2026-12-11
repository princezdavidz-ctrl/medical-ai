from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.ai.data_safety import contains_obvious_personal_identifiers
from app.api.deps import get_current_context
from app.db.session import get_db
from app.models import AuditEvent, HospitalMembership, Role
from app.schemas.ai_workflow import (
    WorkflowProposalCreate,
    WorkflowProposalDecision,
    WorkflowProposalRead,
)

router = APIRouter(prefix="/ai/workflows", tags=["AI workflow automation"])

_REVIEW_ROLES = {
    "hospital_admin", "hospital_director", "medical_director",
    "department_head", "operations_manager",
}
_RESOURCE = "ai_workflow_proposal"


def _role(db: Session, user_id: UUID, hospital_id: UUID) -> str:
    membership = db.scalar(select(HospitalMembership).where(
        HospitalMembership.hospital_id == hospital_id,
        HospitalMembership.user_id == user_id,
        HospitalMembership.status == "active",
    ))
    role = db.get(Role, membership.role_id) if membership else None
    return role.name.strip().casefold().replace(" ", "_") if role else ""


def _events(db: Session, hospital_id: UUID, proposal_id: UUID, lock: bool = False):
    statement = select(AuditEvent).where(
        AuditEvent.hospital_id == hospital_id,
        AuditEvent.resource_type == _RESOURCE,
        AuditEvent.resource_id == str(proposal_id),
    ).order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
    if lock:
        statement = statement.with_for_update()
    return db.scalars(statement).all()


def _read(events: list[AuditEvent]) -> WorkflowProposalRead:
    created = next((event for event in events if event.action == "ai.workflow.proposal.created"), None)
    if created is None:
        raise HTTPException(status_code=404, detail={"code": "workflow_proposal_not_found"})
    data = created.metadata_json or {}
    decision = next((event for event in reversed(events) if event.action in {
        "ai.workflow.proposal.approved", "ai.workflow.proposal.rejected",
        "ai.workflow.proposal.withdrawn",
    }), None)
    state = "pending"
    decided_by = None
    decided_at = None
    decision_reason = None
    if decision:
        state = decision.action.rsplit(".", 1)[-1]
        decided_by = decision.actor_user_id
        decided_at = decision.occurred_at
        decision_reason = decision.reason
    return WorkflowProposalRead(
        id=UUID(created.resource_id),
        category=data["category"],
        module=data["module"],
        title=data["title"],
        rationale=data["rationale"],
        proposed_steps=data["proposed_steps"],
        status=state,
        submitted_by_user_id=created.actor_user_id,
        submitted_at=created.occurred_at,
        decided_by_user_id=decided_by,
        decided_at=decided_at,
        decision_reason=decision_reason,
    )


def _audit(db: Session, hospital_id: UUID, user_id: UUID, action: str,
           proposal_id: UUID, reason: str | None, metadata: dict) -> None:
    db.add(AuditEvent(
        hospital_id=hospital_id,
        actor_user_id=user_id,
        action=action,
        resource_type=_RESOURCE,
        resource_id=str(proposal_id),
        outcome="success",
        reason=reason,
        metadata_json=metadata,
    ))


@router.post("/proposals", response_model=WorkflowProposalRead, status_code=status.HTTP_201_CREATED)
def create_workflow_proposal(
    payload: WorkflowProposalCreate,
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    fields = [payload.module, payload.title, payload.rationale, *payload.proposed_steps]
    if any(contains_obvious_personal_identifiers(value) for value in fields):
        raise HTTPException(status_code=422, detail={"code": "personal_identifiers_not_allowed"})
    if any(len(step.strip()) < 3 for step in payload.proposed_steps):
        raise HTTPException(status_code=422, detail={"code": "workflow_step_too_short"})
    proposal_id = uuid4()
    metadata = {
        "schema_version": 1,
        "category": payload.category,
        "module": payload.module.strip(),
        "title": payload.title.strip(),
        "rationale": payload.rationale.strip(),
        "proposed_steps": [step.strip() for step in payload.proposed_steps],
        "execution_status": "not_executed",
    }
    _audit(db, hospital_id, user.id, "ai.workflow.proposal.created",
           proposal_id, None, metadata)
    db.commit()
    return _read(_events(db, hospital_id, proposal_id))


@router.get("/proposals", response_model=list[WorkflowProposalRead])
def list_workflow_proposals(
    proposal_status: str | None = Query(default=None, pattern="^(pending|approved|rejected|withdrawn)$"),
    limit: int = Query(default=50, ge=1, le=100),
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    created = db.scalars(select(AuditEvent).where(
        AuditEvent.hospital_id == hospital_id,
        AuditEvent.resource_type == _RESOURCE,
        AuditEvent.action == "ai.workflow.proposal.created",
    ).order_by(AuditEvent.occurred_at.desc()).limit(limit)).all()
    items = [_read(_events(db, hospital_id, UUID(item.resource_id))) for item in created]
    if proposal_status:
        items = [item for item in items if item.status == proposal_status]
    return items


@router.get("/proposals/{proposal_id}", response_model=WorkflowProposalRead)
def get_workflow_proposal(
    proposal_id: UUID,
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    _, hospital_id = context
    return _read(_events(db, hospital_id, proposal_id))


@router.post("/proposals/{proposal_id}/decision", response_model=WorkflowProposalRead)
def decide_workflow_proposal(
    proposal_id: UUID,
    payload: WorkflowProposalDecision,
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    role = _role(db, user.id, hospital_id)
    if role not in _REVIEW_ROLES:
        raise HTTPException(status_code=403, detail={"code": "workflow_reviewer_role_required"})
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
               {"lock_key": f"{hospital_id}:{proposal_id}"})
    events = _events(db, hospital_id, proposal_id, lock=True)
    current = _read(events)
    if current.status != "pending":
        raise HTTPException(status_code=409, detail={"code": "workflow_proposal_already_decided"})
    if current.submitted_by_user_id == user.id:
        raise HTTPException(status_code=403, detail={"code": "independent_reviewer_required"})
    action = "ai.workflow.proposal.approved" if payload.decision == "approve" else "ai.workflow.proposal.rejected"
    _audit(db, hospital_id, user.id, action, proposal_id, payload.reason.strip(),
           {"decision": payload.decision, "execution_status": "not_executed"})
    db.commit()
    return _read(_events(db, hospital_id, proposal_id))


@router.post("/proposals/{proposal_id}/withdraw", response_model=WorkflowProposalRead)
def withdraw_workflow_proposal(
    proposal_id: UUID,
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
               {"lock_key": f"{hospital_id}:{proposal_id}"})
    events = _events(db, hospital_id, proposal_id, lock=True)
    current = _read(events)
    if current.submitted_by_user_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "proposal_owner_required"})
    if current.status != "pending":
        raise HTTPException(status_code=409, detail={"code": "only_pending_proposals_can_be_withdrawn"})
    _audit(db, hospital_id, user.id, "ai.workflow.proposal.withdrawn",
           proposal_id, "withdrawn_by_submitter", {"execution_status": "not_executed"})
    db.commit()
    return _read(_events(db, hospital_id, proposal_id))
