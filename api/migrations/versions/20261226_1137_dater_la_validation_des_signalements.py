"""Dater la validation des signalements

Révision : c3dbfbf57ba4
Précédente : 000a0caa4f80
Date : 2026-12-26 11:37:17.871680
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c3dbfbf57ba4'
down_revision: str | Sequence[str] | None = '000a0caa4f80'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('signalement', sa.Column('valide_le', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE signalement SET valide_le = horodatage WHERE statut = 'VALIDE'")
    op.create_check_constraint(
        op.f('ck_signalement_valide_le'), 'signalement', "statut <> 'VALIDE' OR valide_le IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_constraint(op.f('ck_signalement_valide_le'), 'signalement', type_='check')
    op.drop_column('signalement', 'valide_le')
