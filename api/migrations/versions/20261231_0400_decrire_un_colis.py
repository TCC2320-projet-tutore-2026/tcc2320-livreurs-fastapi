"""Décrire un colis

Texte facultatif saisi par le livreur, effacé en même temps que le lieu.

Révision : 4e2b8f6a91d3
Précédente : 9c41d7e05b2a
Date : 2026-12-31 04:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '4e2b8f6a91d3'
down_revision: str | Sequence[str] | None = '9c41d7e05b2a'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('point_livraison', sa.Column('description', sa.String(length=200), nullable=True))
    op.drop_constraint(op.f('ck_point_livraison_lieu'), 'point_livraison', type_='check')
    op.create_check_constraint(
        op.f('ck_point_livraison_lieu'), 'point_livraison',
        'num_nulls(libelle_repere, latitude, longitude) IN (0, 3)'
        ' AND (libelle_repere IS NOT NULL OR num_nonnulls(quartier, description) = 0)'
    )


def downgrade() -> None:
    op.drop_constraint(op.f('ck_point_livraison_lieu'), 'point_livraison', type_='check')
    op.drop_column('point_livraison', 'description')
    op.create_check_constraint(
        op.f('ck_point_livraison_lieu'), 'point_livraison',
        'num_nulls(libelle_repere, latitude, longitude) IN (0, 3)'
        ' AND (libelle_repere IS NOT NULL OR quartier IS NULL)'
    )
