"""Add anonymous pilot cost reservations."""
from alembic import op
import sqlalchemy as sa

revision = "6b2f103acf81"
down_revision = "271daec570ac"


def upgrade():
    op.create_table(
        "ai_usage",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(24), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("usd", sa.Numeric(16, 12), nullable=False),
        sa.Column("inr", sa.Numeric(20, 12), nullable=False),
    )


def downgrade():
    op.drop_table("ai_usage")
