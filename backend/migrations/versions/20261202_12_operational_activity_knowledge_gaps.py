"""Add append-only operational activity and reviewable knowledge gaps."""

from alembic import op
import sqlalchemy as sa


revision = "20261202_12"
down_revision = "20261202_11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operational_activity_log",
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=48), nullable=False),
        sa.Column("subject_id", sa.String(length=128), nullable=False),
        sa.Column("conversation_id", sa.String(length=128), nullable=True),
        sa.Column("order_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "actor_role IN ('customer', 'support_agent', 'refund_approver', 'merchant_admin', 'system')",
            name="ck_activity_actor_role",
        ),
        sa.CheckConstraint("length(action) BETWEEN 1 AND 64", name="ck_activity_action_length"),
        sa.CheckConstraint("length(subject_type) BETWEEN 1 AND 48", name="ck_activity_subject_type_length"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_operational_activity_created",
        "operational_activity_log",
        ["created_at", "event_id"],
    )
    op.create_index(
        "ix_operational_activity_conversation",
        "operational_activity_log",
        ["conversation_id", "created_at"],
    )
    op.create_table(
        "knowledge_gaps",
        sa.Column("gap_id", sa.String(length=64), nullable=False),
        sa.Column("conversation_id", sa.String(length=128), nullable=False),
        sa.Column("message_id", sa.String(length=128), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("reviewed_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "reason_code IN ('insufficient_published_policy')",
            name="ck_knowledge_gap_reason",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'REVIEWING', 'RESOLVED', 'DISMISSED')",
            name="ck_knowledge_gap_status",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_knowledge_gap_revision"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.conversation_id"],
            name="fk_knowledge_gap_conversation", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"], ["conversation_messages.message_id"],
            name="fk_knowledge_gap_message", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("gap_id"),
        sa.UniqueConstraint("message_id", name="uq_knowledge_gap_message"),
    )
    op.create_index(
        "ix_knowledge_gaps_status_created",
        "knowledge_gaps",
        ["status", "created_at", "gap_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_knowledge_gaps_status_created", table_name="knowledge_gaps")
    op.drop_table("knowledge_gaps")
    op.drop_index("ix_operational_activity_conversation", table_name="operational_activity_log")
    op.drop_index("ix_operational_activity_created", table_name="operational_activity_log")
    op.drop_table("operational_activity_log")
