"""Add durable pre-send reservation and ambiguous outcome states."""
from alembic import op

revision = "0062_notification_send_reservations"
down_revision = "0061_notification_delivery_state_transitions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_notification_attempt_outcome",
        "notification_delivery_attempts",
        type_="check",
    )
    op.create_check_constraint(
        "ck_notification_attempt_outcome",
        "notification_delivery_attempts",
        "outcome IN ('submitting', 'outcome_unknown', 'accepted', 'retryable_failure', 'terminal_failure')",
    )


def downgrade() -> None:
    # Refuse to erase unresolved reservation state during rollback.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM notification_delivery_attempts
                WHERE outcome IN ('submitting', 'outcome_unknown')
            ) THEN
                RAISE EXCEPTION 'cannot downgrade with unresolved notification reservations';
            END IF;
        END $$;
    """)
    op.drop_constraint(
        "ck_notification_attempt_outcome",
        "notification_delivery_attempts",
        type_="check",
    )
    op.create_check_constraint(
        "ck_notification_attempt_outcome",
        "notification_delivery_attempts",
        "outcome IN ('accepted', 'retryable_failure', 'terminal_failure')",
    )
