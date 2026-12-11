from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Capability = Literal[
    "fhir_r4", "hl7_v2", "dicomweb", "sms", "email", "push",
    "payment", "insurance_claims", "object_storage",
]


class HospitalIntegrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    integration_key: str = Field(min_length=2, max_length=80, pattern=r"^[a-z][a-z0-9_.-]+$")
    capability: Capability
    display_name: str = Field(min_length=2, max_length=120)
    secret_ref: str | None = Field(default=None, pattern=r"^vault://[0-9a-fA-F-]{36}$")

    @field_validator("display_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("display_name_too_short")
        return value


class HospitalIntegrationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    secret_ref: str | None = Field(default=None, pattern=r"^vault://[0-9a-fA-F-]{36}$")
    status: Literal["disabled", "enabled"] | None = None

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("integration_update_required")
        if "display_name" in self.model_fields_set and self.display_name is None:
            raise ValueError("display_name_cannot_be_null")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status_cannot_be_null")
        if self.display_name is not None:
            self.display_name = self.display_name.strip()
            if len(self.display_name) < 2:
                raise ValueError("display_name_too_short")
        return self


class HospitalIntegrationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    integration_key: str
    capability: str
    display_name: str
    status: str
    secret_configured: bool
    version: int
    created_at: datetime
    updated_at: datetime
