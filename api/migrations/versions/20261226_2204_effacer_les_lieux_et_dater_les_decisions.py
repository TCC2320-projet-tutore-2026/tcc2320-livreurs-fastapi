"""Effacer les lieux et dater les décisions

Révision : 571a4eb92add
Précédente : 2853fc5dbe56
Date : 2026-12-26 22:04:00.874779
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '571a4eb92add'
down_revision: str | Sequence[str] | None = '2853fc5dbe56'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('decision_compte',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('livreur_id', sa.Uuid(), nullable=False),
    sa.Column('administrateur_id', sa.Uuid(), nullable=True),
    sa.Column('nom_administrateur', sa.String(length=100), nullable=False),
    sa.Column('type', sa.Enum('SUSPENSION', 'REACTIVATION', name='type', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('motif', sa.String(length=500), nullable=True),
    sa.Column('prise_le', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['administrateur_id'], ['administrateur.id'], name=op.f('fk_decision_compte_administrateur_id_administrateur'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['livreur_id'], ['livreur.id'], name=op.f('fk_decision_compte_livreur_id_livreur')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_decision_compte'))
    )
    op.create_index(op.f('ix_decision_compte_livreur_id'), 'decision_compte', ['livreur_id'], unique=False)
    op.alter_column('point_livraison', 'libelle_repere',
               existing_type=sa.VARCHAR(length=200),
               nullable=True)
    op.alter_column('point_livraison', 'latitude',
               existing_type=sa.DOUBLE_PRECISION(precision=53),
               nullable=True)
    op.alter_column('point_livraison', 'longitude',
               existing_type=sa.DOUBLE_PRECISION(precision=53),
               nullable=True)
    op.create_check_constraint(
        op.f('ck_point_livraison_lieu'), 'point_livraison',
        'num_nulls(libelle_repere, latitude, longitude) IN (0, 3)'
    )


def downgrade() -> None:
    op.drop_constraint(op.f('ck_point_livraison_lieu'), 'point_livraison', type_='check')
    # Un lieu effacé ne revient pas, mais son colis compte toujours.
    op.execute(
        "UPDATE point_livraison SET libelle_repere = 'Lieu effacé', latitude = 0, longitude = 0"
        " WHERE libelle_repere IS NULL"
    )
    op.alter_column('point_livraison', 'longitude',
               existing_type=sa.DOUBLE_PRECISION(precision=53),
               nullable=False)
    op.alter_column('point_livraison', 'latitude',
               existing_type=sa.DOUBLE_PRECISION(precision=53),
               nullable=False)
    op.alter_column('point_livraison', 'libelle_repere',
               existing_type=sa.VARCHAR(length=200),
               nullable=False)
    op.drop_index(op.f('ix_decision_compte_livreur_id'), table_name='decision_compte')
    op.drop_table('decision_compte')
