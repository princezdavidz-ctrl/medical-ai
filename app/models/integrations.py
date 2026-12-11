import uuid
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class HospitalIntegration(Base):
    """Hospital-scoped connector registration; stores only an opaque secret reference."""

    __tablename__ = "hospital_integrations"
    __table_args__ = (
        UniqueConstraint("hospital_id", "integration_key", name="uq_hospital_integration_key"),
        UniqueConstraint("hospital_id", "id", name="uq_hospital_integration_hospital_id"),
        CheckConstraint("length(trim(integration_key)) BETWEEN 2 AND 80", name="ck_hospital_integration_key"),
        CheckConstraint("integration_key ~ '^[a-z][a-z0-9_.-]+$'", name="ck_hospital_integration_key_format"),
        CheckConstraint(
            "capability IN ('fhir_r4', 'hl7_v2', 'dicomweb', 'sms', 'email', 'push', 'payment', 'insurance_claims', 'object_storage')",
            name="ck_hospital_integration_capability",
        ),
        CheckConstraint("length(trim(display_name)) BETWEEN 2 AND 120", name="ck_hospital_integration_name"),
        CheckConstraint("status IN ('disabled', 'enabled')", name="ck_hospital_integration_status"),
        CheckConstraint(
            "secret_ref IS NULL OR secret_ref ~ '^vault://[0-9a-fA-F-]{36}$'",
            name="ck_hospital_integration_secret_ref",
        ),
        CheckConstraint("version >= 1", name="ck_hospital_integration_version"),
        CheckConstraint("status <> 'enabled' OR secret_ref IS NOT NULL", name="ck_hospital_integration_enabled_secret"),
        Index("ix_hospital_integrations_hospital_status", "hospital_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), nullable=False)
    integration_key: Mapped[str] = mapped_column(String(80), nullable=False)
    capability: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="disabled", server_default="disabled")
    secret_ref: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    updated_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
