"""Inviter des administrateurs

Révision : 2853fc5dbe56
Précédente : 46a8b9831ed0
Date : 2026-12-26 13:32:40.196888
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '2853fc5dbe56'
down_revision: str | Sequence[str] | None = '46a8b9831ed0'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column('administrateur', 'mot_de_passe_hache',
               existing_type=sa.VARCHAR(length=255),
               nullable=True)
    op.add_column('code_otp', sa.Column('administrateur_id', sa.Uuid(), nullable=True))
    op.alter_column('code_otp', 'livreur_id',
               existing_type=sa.UUID(),
               nullable=True)
    op.create_index(op.f('ix_code_otp_administrateur_id'), 'code_otp', ['administrateur_id'], unique=False)
    op.create_foreign_key(op.f('fk_code_otp_administrateur_id_administrateur'), 'code_otp', 'administrateur', ['administrateur_id'], ['id'], ondelete='CASCADE')
    op.create_check_constraint(
        op.f('ck_code_otp_un_seul_compte'), 'code_otp', 'num_nonnulls(livreur_id, administrateur_id) = 1'
    )


def downgrade() -> None:
    # Les invitations en attente n'ont pas de place dans l'ancien schéma.
    op.execute('DELETE FROM code_otp WHERE livreur_id IS NULL')
    op.execute('DELETE FROM administrateur WHERE mot_de_passe_hache IS NULL')
    op.drop_constraint(op.f('ck_code_otp_un_seul_compte'), 'code_otp', type_='check')
    op.drop_constraint(op.f('fk_code_otp_administrateur_id_administrateur'), 'code_otp', type_='foreignkey')
    op.drop_index(op.f('ix_code_otp_administrateur_id'), table_name='code_otp')
    op.alter_column('code_otp', 'livreur_id',
               existing_type=sa.UUID(),
               nullable=False)
    op.drop_column('code_otp', 'administrateur_id')
    op.alter_column('administrateur', 'mot_de_passe_hache',
               existing_type=sa.VARCHAR(length=255),
               nullable=False)
