"""Browser grants are independent of legacy developer pairing."""

from alembic import op
from backend.app.core.storage import grants, refreshes

revision = "0005_extension_grants"
down_revision = "0004_owned_accounts"
branch_labels = None
depends_on = None


def upgrade():
    grants.create(op.get_bind(), checkfirst=True)
    refreshes.create(op.get_bind(), checkfirst=True)


def downgrade():
    refreshes.drop(op.get_bind())
    grants.drop(op.get_bind())
