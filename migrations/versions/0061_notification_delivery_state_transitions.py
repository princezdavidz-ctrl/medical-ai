"""Associate notification attempts with integrations and track provider delivery state."""
from alembic import op
import sqlalchemy as sa

revision = "0061_notification_delivery_state_transitions"
down_revision = "0060_notification_provider_receipts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notification_provider_receipts", sa.Column("processing_note", sa.String(64), nullable=True))
    op.add_column("notification_delivery_attempts", sa.Column("integration_id", sa.Uuid(), nullable=True))
    op.add_column("notification_delivery_attempts", sa.Column("provider_status", sa.String(16), nullable=True))
    op.create_foreign_key(
        "fk_notification_attempt_integration",
        "notification_delivery_attempts", "hospital_integrations",
        ["hospital_id", "integration_id"], ["hospital_id", "id"],
    )
    op.execute(sa.text(
        "UPDATE notification_delivery_attempts AS attempt "
        "SET integration_id = integration.id, provider_status = 'accepted' "
        "FROM hospital_integrations AS integration "
        "WHERE attempt.hospital_id = integration.hospital_id "
        "AND attempt.provider_name = integration.integration_key "
        "AND attempt.provider_reference IS NOT NULL "
        "AND attempt.outcome = 'accepted'"
    ))
    op.create_check_constraint(
        "ck_notification_attempt_provider_status",
        "notification_delivery_attempts",
        "provider_status IS NULL OR provider_status IN ('accepted', 'sent', 'delivered', 'failed', 'bounced')",
    )
    op.create_index(
        "uq_notification_attempt_provider_reference",
        "notification_delivery_attempts",
        ["hospital_id", "integration_id", "provider_reference"],
        unique=True,
        postgresql_where=sa.text("provider_reference IS NOT NULL AND integration_id IS NOT NULL"),
    )
    op.drop_constraint("ck_notification_event_type", "notification_events", type_="check")
    op.create_check_constraint(
        "ck_notification_event_type",
        "notification_events",
        "event_type IN ('enqueued', 'dispatch_started', 'delivery_accepted', 'retry_scheduled', 'delivery_failed', 'cancelled', 'provider_delivery_updated')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_notification_event_type", "notification_events", type_="check")
    op.create_check_constraint(
        "ck_notification_event_type",
        "notification_events",
        "event_type IN ('enqueued', 'dispatch_started', 'delivery_accepted', 'retry_scheduled', 'delivery_failed', 'cancelled')",
    )
    op.drop_index("uq_notification_attempt_provider_reference", table_name="notification_delivery_attempts")
    op.drop_constraint("ck_notification_attempt_provider_status", "notification_delivery_attempts", type_="check")
    op.drop_constraint("fk_notification_attempt_integration", "notification_delivery_attempts", type_="foreignkey")
    op.drop_column("notification_delivery_attempts", "provider_status")
    op.drop_column("notification_provider_receipts", "processing_note")
    op.drop_column("notification_delivery_attempts", "integration_id")
