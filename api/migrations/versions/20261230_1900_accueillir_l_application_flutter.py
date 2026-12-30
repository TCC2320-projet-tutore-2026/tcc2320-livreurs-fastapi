"""Accueillir l'application Flutter

Téléphone, urgence de 1 à 5, jetons renouvelables et réglages de son administration.

Révision : 9c41d7e05b2a
Précédente : 571a4eb92add
Date : 2026-12-30 19:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '9c41d7e05b2a'
down_revision: str | Sequence[str] | None = '571a4eb92add'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REGLAGES = {
    'penalite_min': 0,
    'tranche_horaire_min': 60,
    'temps_calcul_max_s': 15,
    'seuil_methode_approchee': 10,
}


def upgrade() -> None:
    op.add_column('livreur', sa.Column('telephone', sa.String(length=16), nullable=True))
    op.add_column('livreur', sa.Column('numero', sa.Integer(), sa.Identity(start=1001), nullable=False))
    op.add_column('livreur', sa.Column('version_consentement', sa.String(length=20), nullable=True))
    op.add_column('livreur', sa.Column('date_inscription', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    # La date n'était pas gardée : la première trace du livreur en est la plus proche.
    op.execute(
        "UPDATE livreur SET date_inscription = LEAST(date_inscription, date_consentement,"
        " (SELECT min(date_creation) FROM tournee WHERE livreur_id = livreur.id),"
        " (SELECT min(horodatage) FROM signalement WHERE livreur_id = livreur.id))"
    )
    op.create_index('uq_livreur_telephone', 'livreur', ['telephone'], unique=True)
    op.create_index('uq_livreur_numero', 'livreur', ['numero'], unique=True)
    op.drop_constraint(op.f('ck_livreur_identite'), 'livreur', type_='check')
    op.create_check_constraint(
        op.f('ck_livreur_identite'), 'livreur',
        'CASE WHEN date_fermeture IS NULL'
        ' THEN num_nulls(nom, mot_de_passe_hache) = 0'
        ' AND num_nonnulls(email, telephone) > 0'
        ' ELSE num_nonnulls(nom, email, telephone, mot_de_passe_hache) = 0 END'
    )

    op.add_column('session_livreur', sa.Column('renouvellement_hache', sa.String(length=64), nullable=True))
    op.add_column('session_livreur', sa.Column('renouvellement_expire_le', sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(op.f('uq_session_livreur_renouvellement_hache'), 'session_livreur', ['renouvellement_hache'])
    op.create_check_constraint(
        op.f('ck_session_livreur_renouvellement'), 'session_livreur',
        'num_nulls(renouvellement_hache, renouvellement_expire_le) IN (0, 2)'
    )

    op.add_column('point_livraison', sa.Column('quartier', sa.String(length=100), nullable=True))
    op.add_column('point_livraison', sa.Column('distance_km', sa.Double(), nullable=True))
    op.add_column('point_livraison', sa.Column('urgence', sa.Integer(), server_default='1', nullable=False))
    op.alter_column('point_livraison', 'urgence', server_default=None)
    op.execute("UPDATE point_livraison SET urgence = 5 WHERE priorite = 'URGENT'")
    op.drop_constraint(op.f('ck_point_livraison_lieu'), 'point_livraison', type_='check')
    op.create_check_constraint(
        op.f('ck_point_livraison_lieu'), 'point_livraison',
        'num_nulls(libelle_repere, latitude, longitude) IN (0, 3)'
        ' AND (libelle_repere IS NOT NULL OR quartier IS NULL)'
    )
    op.create_check_constraint(op.f('ck_point_livraison_urgence'), 'point_livraison', 'urgence BETWEEN 1 AND 5')
    op.create_check_constraint(
        op.f('ck_point_livraison_priorite_urgence'), 'point_livraison',
        "(priorite = 'URGENT') = (urgence >= 4)"
    )
    op.create_check_constraint(op.f('ck_point_livraison_distance_km'), 'point_livraison', 'distance_km >= 0')

    op.add_column('itineraire', sa.Column('calcul_s', sa.Double(), nullable=True))

    for nom, valeur in REGLAGES.items():
        op.add_column('parametres', sa.Column(nom, sa.Integer(), server_default=str(valeur), nullable=False))
        op.alter_column('parametres', nom, server_default=None)
    op.add_column('parametres', sa.Column('modifie_par', sa.String(length=100), nullable=True))
    op.add_column('parametres', sa.Column('modifie_le', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f('ck_parametres_penalite_min'), 'parametres', 'penalite_min >= 0')
    op.create_check_constraint(op.f('ck_parametres_tranche_horaire_min'), 'parametres', 'tranche_horaire_min IN (30, 60, 120)')
    op.create_check_constraint(op.f('ck_parametres_temps_calcul_max_s'), 'parametres', 'temps_calcul_max_s > 0')


def downgrade() -> None:
    for nom in ('modifie_le', 'modifie_par', *REGLAGES):
        op.drop_column('parametres', nom)
    op.drop_column('itineraire', 'calcul_s')

    op.drop_constraint(op.f('ck_point_livraison_lieu'), 'point_livraison', type_='check')
    for nom in ('urgence', 'distance_km', 'quartier'):
        op.drop_column('point_livraison', nom)
    op.create_check_constraint(
        op.f('ck_point_livraison_lieu'), 'point_livraison',
        'num_nulls(libelle_repere, latitude, longitude) IN (0, 3)'
    )

    # L'ancienne application ne saurait pas les renouveler.
    op.execute('DELETE FROM session_livreur WHERE renouvellement_hache IS NOT NULL')
    op.drop_column('session_livreur', 'renouvellement_expire_le')
    op.drop_column('session_livreur', 'renouvellement_hache')

    op.drop_constraint(op.f('ck_livreur_identite'), 'livreur', type_='check')
    # Sans email, l'ancien schéma refuserait le compte : une adresse qui n'existe pas.
    op.execute(
        "UPDATE livreur SET email = 'livreur' || numero || '@telephone.invalid'"
        " WHERE email IS NULL AND date_fermeture IS NULL"
    )
    op.create_check_constraint(
        op.f('ck_livreur_identite'), 'livreur',
        'CASE WHEN date_fermeture IS NULL'
        ' THEN num_nulls(nom, email, mot_de_passe_hache) = 0'
        ' ELSE num_nonnulls(nom, email, mot_de_passe_hache) = 0 END'
    )
    for nom in ('date_inscription', 'version_consentement', 'numero', 'telephone'):
        op.drop_column('livreur', nom)
