"""Store the public Cloudinary delivery URL for site logos."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "q0c1d2e3f4a5"
down_revision: Union[str, Sequence[str], None] = "p9b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sites", sa.Column("logo_url", sa.String(length=2048), nullable=True))


def downgrade() -> None:
    op.drop_column("sites", "logo_url")
