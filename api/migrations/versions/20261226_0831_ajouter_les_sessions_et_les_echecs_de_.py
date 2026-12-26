"""Ajouter les sessions et les échecs de connexion

Révision : f9e38a806f07
Précédente : b89e2d3d04fb
Date : 2026-12-26 08:31:22.807696
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'f9e38a806f07'
down_revision: str | Sequence[str] | None = 'b89e2d3d04fb'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('echec_connexion',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email_hache', sa.String(length=64), nullable=False),
    sa.Column('horodatage', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_echec_connexion'))
    )
    op.create_index(op.f('ix_echec_connexion_email_hache'), 'echec_connexion', ['email_hache'], unique=False)
    op.create_table('session_livreur',
    sa.Column('jeton_hache', sa.String(length=64), nullable=False),
    sa.Column('livreur_id', sa.Uuid(), nullable=False),
    sa.Column('expire_le', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['livreur_id'], ['livreur.id'], name=op.f('fk_session_livreur_livreur_id_livreur'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('jeton_hache', name=op.f('pk_session_livreur'))
    )
    op.create_index(op.f('ix_session_livreur_livreur_id'), 'session_livreur', ['livreur_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_session_livreur_livreur_id'), table_name='session_livreur')
    op.drop_table('session_livreur')
    op.drop_index(op.f('ix_echec_connexion_email_hache'), table_name='echec_connexion')
    op.drop_table('echec_connexion')
