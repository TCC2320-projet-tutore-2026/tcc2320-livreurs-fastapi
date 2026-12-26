"""Ajouter les sessions des administrateurs

Révision : 46a8b9831ed0
Précédente : c3dbfbf57ba4
Date : 2026-12-26 13:04:20.754210
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '46a8b9831ed0'
down_revision: str | Sequence[str] | None = 'c3dbfbf57ba4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('session_administrateur',
    sa.Column('jeton_hache', sa.String(length=64), nullable=False),
    sa.Column('administrateur_id', sa.Uuid(), nullable=False),
    sa.Column('expire_le', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['administrateur_id'], ['administrateur.id'], name=op.f('fk_session_administrateur_administrateur_id_administrateur'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('jeton_hache', name=op.f('pk_session_administrateur'))
    )
    op.create_index(op.f('ix_session_administrateur_administrateur_id'), 'session_administrateur', ['administrateur_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_session_administrateur_administrateur_id'), table_name='session_administrateur')
    op.drop_table('session_administrateur')
