"""Préparer la recherche de lieux et l'ordre de saisie

Révision : 80fedd54200e
Précédente : f9e38a806f07
Date : 2026-12-26 10:57:25.964046
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '80fedd54200e'
down_revision: str | Sequence[str] | None = 'f9e38a806f07'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Recherche tolérante aux fautes, par comparaison de groupes de trois lettres.
    op.execute('CREATE EXTENSION IF NOT EXISTS pg_trgm')
    op.add_column('point_livraison', sa.Column('ajoute_le', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False))


def downgrade() -> None:
    op.drop_column('point_livraison', 'ajoute_le')
    op.execute('DROP EXTENSION IF EXISTS pg_trgm')
