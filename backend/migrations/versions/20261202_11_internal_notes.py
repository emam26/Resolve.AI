"""Add separately persisted staff-only conversation notes."""

from alembic import op
import sqlalchemy as sa


revision = "20261202_11"
down_revision = "20261124_10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "internal_notes",
        sa.Column("note_id", sa.String(length=128), nullable=False),
        sa.Column("conversation_id", sa.String(length=128), nullable=False),
        sa.Column("author_staff_id", sa.String(length=128), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "length(content) BETWEEN 1 AND 2000 AND length(trim(content)) >= 1",
            name="ck_internal_notes_content_length",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.conversation_id"],
            name="fk_internal_notes_conversation",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("note_id"),
    )
    op.create_index(
        "ix_internal_notes_conversation_created",
        "internal_notes",
        ["conversation_id", "created_at", "note_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_internal_notes_conversation_created", table_name="internal_notes"
    )
    op.drop_table("internal_notes")
