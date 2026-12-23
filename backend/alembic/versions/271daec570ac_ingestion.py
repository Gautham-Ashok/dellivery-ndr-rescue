"""Protected tenant and shipment identities, bounded operation recovery."""
import sqlalchemy as sa
from alembic import op

revision = "271daec570ac"
down_revision = "ad50850ad985"


def upgrade():
    op.add_column("tenants", sa.Column("credential_ciphertext", sa.LargeBinary()))
    op.add_column("tenants", sa.Column("credential_expires_at", sa.DateTime(timezone=True)))
    op.create_index("ix_tenants_credential_expires_at", "tenants", ["credential_expires_at"])
    op.add_column("shipments", sa.Column("customer_fingerprint", sa.LargeBinary()))
    op.add_column("operations", sa.Column("review_required", sa.Boolean(),
                                          nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("operations", "review_required")
    op.drop_column("shipments", "customer_fingerprint")
    op.drop_index("ix_tenants_credential_expires_at", table_name="tenants")
    op.drop_column("tenants", "credential_expires_at")
    op.drop_column("tenants", "credential_ciphertext")
