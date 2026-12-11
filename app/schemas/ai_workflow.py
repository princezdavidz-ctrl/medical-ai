from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


WorkflowCategory = Literal[
    "staffing_review",
    "supply_review",
    "facility_maintenance_review",
    "appointment_capacity_review",
    "administrative_process_review",
]


class WorkflowProposalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: WorkflowCategory
    module: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=5, max_length=180)
    rationale: str = Field(min_length=10, max_length=2000)
    proposed_steps: list[str] = Field(min_length=1, max_length=8)


class WorkflowProposalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=5, max_length=1000)


class WorkflowProposalRead(BaseModel):
    id: UUID
    category: str
    module: str
    title: str
    rationale: str
    proposed_steps: list[str]
    status: Literal["pending", "approved", "rejected", "withdrawn"]
    submitted_by_user_id: UUID
    submitted_at: datetime
    decided_by_user_id: UUID | None = None
    decided_at: datetime | None = None
    decision_reason: str | None = None
    execution_status: Literal["not_executed"] = "not_executed"
