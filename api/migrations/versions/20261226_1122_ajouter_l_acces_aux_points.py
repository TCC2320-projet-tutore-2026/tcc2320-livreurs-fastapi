"""Ajouter l'accès aux points de livraison

Révision : 000a0caa4f80
Précédente : 80fedd54200e
Date : 2026-12-26 11:22:44.111158
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '000a0caa4f80'
down_revision: str | Sequence[str] | None = '80fedd54200e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('point_livraison', sa.Column('acces', sa.Enum('NORMAL', 'ROUTE_DEGRADEE', 'INACCESSIBLE', name='acces', native_enum=False, create_constraint=True, length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('point_livraison', 'acces')
