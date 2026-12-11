"""Add hospital-scoped integration registry with opaque secret references."""
from alembic import op
import sqlalchemy as sa

revision = "0059_hospital_integration_registry"
down_revision = "0058_ai_pharmacy_assistant"
branch_labels = None
depends_on = None

TABLE = "hospital_integrations"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("hospital_id", sa.Uuid(), sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("integration_key", sa.String(80), nullable=False),
        sa.Column("capability", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="disabled"),
        sa.Column("secret_ref", sa.String(64)),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("hospital_id", "integration_key", name="uq_hospital_integration_key"),
        sa.UniqueConstraint("hospital_id", "id", name="uq_hospital_integration_hospital_id"),
        sa.CheckConstraint("length(trim(integration_key)) BETWEEN 2 AND 80", name="ck_hospital_integration_key"),
        sa.CheckConstraint("integration_key ~ '^[a-z][a-z0-9_.-]+$'", name="ck_hospital_integration_key_format"),
        sa.CheckConstraint(
            "capability IN ('fhir_r4', 'hl7_v2', 'dicomweb', 'sms', 'email', 'push', 'payment', 'insurance_claims', 'object_storage')",
            name="ck_hospital_integration_capability",
        ),
        sa.CheckConstraint("length(trim(display_name)) BETWEEN 2 AND 120", name="ck_hospital_integration_name"),
        sa.CheckConstraint("status IN ('disabled', 'enabled')", name="ck_hospital_integration_status"),
        sa.CheckConstraint("secret_ref IS NULL OR secret_ref ~ '^vault://[0-9a-fA-F-]{36}$'", name="ck_hospital_integration_secret_ref"),
        sa.CheckConstraint("version >= 1", name="ck_hospital_integration_version"),
        sa.CheckConstraint("status <> 'enabled' OR secret_ref IS NOT NULL", name="ck_hospital_integration_enabled_secret"),
    )
    op.create_index("ix_hospital_integrations_hospital_status", TABLE, ["hospital_id", "status"])
    op.execute(sa.text(f'ALTER TABLE "{TABLE}" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(f'ALTER TABLE "{TABLE}" FORCE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY "{TABLE}_hospital_isolation" ON "{TABLE}" '
        "USING (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::uuid) "
        "WITH CHECK (hospital_id = NULLIF(current_setting('app.current_hospital_id', true), '')::uuid)"
    ))


def downgrade() -> None:
    op.execute(sa.text(f'DROP POLICY IF EXISTS "{TABLE}_hospital_isolation" ON "{TABLE}"'))
    op.execute(sa.text(f'ALTER TABLE "{TABLE}" DISABLE ROW LEVEL SECURITY'))
    op.drop_table(TABLE)
