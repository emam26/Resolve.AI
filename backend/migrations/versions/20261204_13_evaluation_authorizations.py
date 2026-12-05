"""Add one-time, bounded synthetic-evaluation authorizations."""

from alembic import op
import sqlalchemy as sa


revision = "20261204_13"
down_revision = "20261202_12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_evaluation_authorizations",
        sa.Column("authorization_hash", sa.String(length=64), nullable=False),
        sa.Column("experiment_scope_key", sa.String(length=255), nullable=False),
        sa.Column("candidate_model_keys_json", sa.Text(), nullable=False),
        sa.Column("request_limit", sa.Integer(), nullable=False),
        sa.Column("token_limit", sa.Integer(), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "state IN ('ISSUED', 'CONSUMED', 'REVOKED', 'EXPIRED')",
            name="ck_ai_evaluation_authorization_state",
        ),
        sa.CheckConstraint(
            "request_limit BETWEEN 1 AND 48",
            name="ck_ai_evaluation_authorization_request_limit",
        ),
        sa.CheckConstraint(
            "token_limit BETWEEN 1 AND 50000",
            name="ck_ai_evaluation_authorization_token_limit",
        ),
        sa.CheckConstraint(
            "max_output_tokens BETWEEN 1 AND 256",
            name="ck_ai_evaluation_authorization_output_limit",
        ),
        sa.PrimaryKeyConstraint("authorization_hash"),
        sa.UniqueConstraint(
            "experiment_scope_key",
            name="uq_ai_evaluation_authorization_experiment",
        ),
    )


def downgrade() -> None:
    op.drop_table("ai_evaluation_authorizations")
