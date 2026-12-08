"""Retired escrow revision; intentionally a no-op.

The original revision created escrow tables. It remains in the Alembic chain
so databases that recorded it stay valid, but new databases must not recreate
the permanently deprecated escrow schema.
"""

from typing import Sequence, Union

revision: str = "k6a8b0c2d4e6"
down_revision: Union[str, Sequence[str], None] = "j5f7a9b1c3d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # DO NOT RESTORE THE RETIRED ESCROW TABLES.
    pass


def downgrade() -> None:
    # Historical databases may still contain these tables; data removal is
    # intentionally not performed as part of this deprecation.
    pass
