"""Record demo origin and reserve each creation before calling the sandbox."""
from alembic import op
import sqlalchemy as sa

revision = "8a0c430ae121"
down_revision = "6b2f103acf81"


def upgrade():
    op.create_table(
        "customer_demos",
        sa.Column("request_id", sa.Uuid, primary_key=True),
        sa.Column("browser", sa.LargeBinary, nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid, sa.ForeignKey("conversations.id", ondelete="RESTRICT"),
                  unique=True),
    )
    op.create_index("ix_demo_browser", "customer_demos", ["browser", "created"])
    op.create_index("ix_demo_created", "customer_demos", ["created"])


def downgrade():
    op.drop_table("customer_demos")
