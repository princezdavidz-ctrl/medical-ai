"""Add durable, hospital-scoped notification provider callback receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0060_notification_provider_receipts"
down_revision = "0059_hospital_integration_registry"
branch_labels = None
depends_on = None

TABLE = "notification_provider_receipts"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("hospital_id", sa.Uuid(), sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("integration_id", sa.Uuid(), nullable=False),
        sa.Column("provider_event_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(16), nullable=False),
        sa.Column("provider_reference", sa.String(160)),
        sa.Column("body_sha256", sa.String(64), nullable=False),
        sa.Column("signed_timestamp", sa.Integer(), nullable=False),
        sa.Column("processing_state", sa.String(16), nullable=False, server_default="received"),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["hospital_id", "integration_id"],
            ["hospital_integrations.hospital_id", "hospital_integrations.id"],
            name="fk_notification_provider_receipt_integration",
        ),
        sa.UniqueConstraint(
            "hospital_id", "integration_id", "provider_event_id",
            name="uq_notification_provider_receipt_event",
        ),
        sa.CheckConstraint(
            "event_type IN ('accepted', 'sent', 'delivered', 'failed', 'bounced')",
            name="ck_notification_provider_receipt_event_type",
        ),
        sa.CheckConstraint(
            "processing_state IN ('received', 'applied', 'ignored')",
            name="ck_notification_provider_receipt_processing_state",
        ),
        sa.CheckConstraint(
            "provider_event_id ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'",
            name="ck_notification_provider_receipt_event_id",
        ),
        sa.CheckConstraint("body_sha256 ~ '^[0-9a-f]{64}$'", name="ck_notification_provider_receipt_digest"),
        sa.CheckConstraint("signed_timestamp >= 0", name="ck_notification_provider_receipt_timestamp"),
    )
    op.create_index(
        "ix_notification_provider_receipt_pending",
        TABLE, ["hospital_id", "processing_state", "received_at"],
    )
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
