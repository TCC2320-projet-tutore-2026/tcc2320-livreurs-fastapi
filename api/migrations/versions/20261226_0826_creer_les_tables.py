"""Créer les tables

Révision : b89e2d3d04fb
Précédente : 
Date : 2026-12-26 08:26:24.311558
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'b89e2d3d04fb'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('administrateur',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('nom', sa.String(length=100), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('mot_de_passe_hache', sa.String(length=255), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_administrateur'))
    )
    op.create_index('uq_administrateur_email', 'administrateur', [sa.literal_column('lower(email)')], unique=True)
    op.create_table('lieu_repere',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('identifiant_externe', sa.String(length=50), nullable=False),
    sa.Column('nom', sa.String(length=200), nullable=False),
    sa.Column('nom_recherche', sa.String(length=200), nullable=False),
    sa.Column('categorie', sa.String(length=50), nullable=False),
    sa.Column('latitude', sa.Double(), nullable=False),
    sa.Column('longitude', sa.Double(), nullable=False),
    sa.CheckConstraint('latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180', name=op.f('ck_lieu_repere_position')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_lieu_repere')),
    sa.UniqueConstraint('identifiant_externe', name=op.f('uq_lieu_repere_identifiant_externe'))
    )
    op.create_table('livreur',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('nom', sa.String(length=100), nullable=True),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('mot_de_passe_hache', sa.String(length=255), nullable=True),
    sa.Column('engin', sa.Enum('MOTO', 'VOITURE', name='engin', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('statut_compte', sa.Enum('ACTIF', 'SUSPENDU', name='statut_compte', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('motif_suspension', sa.String(length=500), nullable=True),
    sa.Column('consentement_gps', sa.Boolean(), nullable=False),
    sa.Column('date_consentement', sa.DateTime(timezone=True), nullable=True),
    sa.Column('date_fermeture', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("statut_compte <> 'SUSPENDU' OR motif_suspension IS NOT NULL", name=op.f('ck_livreur_motif_suspension')),
    sa.CheckConstraint('CASE WHEN date_fermeture IS NULL THEN num_nulls(nom, email, mot_de_passe_hache) = 0 ELSE num_nonnulls(nom, email, mot_de_passe_hache) = 0 END', name=op.f('ck_livreur_identite')),
    sa.CheckConstraint('NOT consentement_gps OR date_consentement IS NOT NULL', name=op.f('ck_livreur_date_consentement')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_livreur'))
    )
    op.create_index('uq_livreur_email', 'livreur', [sa.literal_column('lower(email)')], unique=True)
    op.create_table('parametres',
    sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('seuil_validation', sa.Integer(), nullable=False),
    sa.Column('seuil_reintegration', sa.Integer(), nullable=False),
    sa.Column('facteur_penalite', sa.Double(), nullable=False),
    sa.Column('duree_arret_min', sa.Integer(), nullable=False),
    sa.Column('ecart_max_metres', sa.Integer(), nullable=False),
    sa.CheckConstraint('duree_arret_min >= 0', name=op.f('ck_parametres_duree_arret_min')),
    sa.CheckConstraint('ecart_max_metres > 0', name=op.f('ck_parametres_ecart_max_metres')),
    sa.CheckConstraint('facteur_penalite >= 1', name=op.f('ck_parametres_facteur_penalite')),
    sa.CheckConstraint('id = 1', name=op.f('ck_parametres_ligne_unique')),
    sa.CheckConstraint('seuil_reintegration BETWEEN 1 AND 3', name=op.f('ck_parametres_seuil_reintegration')),
    sa.CheckConstraint('seuil_validation >= 1', name=op.f('ck_parametres_seuil_validation')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_parametres'))
    )
    op.create_table('route',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('identifiant_externe', sa.String(length=50), nullable=False),
    sa.Column('nom_voie', sa.String(length=200), nullable=True),
    sa.Column('trace_geo_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('etat', sa.Enum('PRATICABLE', 'DEGRADEE', name='etat', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('interdite_moto', sa.Boolean(), nullable=False),
    sa.Column('interdite_voiture', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_route')),
    sa.UniqueConstraint('identifiant_externe', name=op.f('uq_route_identifiant_externe'))
    )
    op.create_table('code_otp',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('livreur_id', sa.Uuid(), nullable=False),
    sa.Column('code_hache', sa.String(length=255), nullable=False),
    sa.Column('cree_le', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expire_le', sa.DateTime(timezone=True), nullable=False),
    sa.Column('utilise_le', sa.DateTime(timezone=True), nullable=True),
    sa.Column('essais', sa.Integer(), nullable=False),
    sa.CheckConstraint('essais >= 0', name=op.f('ck_code_otp_essais')),
    sa.ForeignKeyConstraint(['livreur_id'], ['livreur.id'], name=op.f('fk_code_otp_livreur_id_livreur'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_code_otp'))
    )
    op.create_index(op.f('ix_code_otp_livreur_id'), 'code_otp', ['livreur_id'], unique=False)
    op.create_table('plage_embouteillage',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('route_id', sa.Uuid(), nullable=False),
    sa.Column('jour', sa.Enum('LUNDI', 'MARDI', 'MERCREDI', 'JEUDI', 'VENDREDI', 'SAMEDI', 'DIMANCHE', name='jour', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('heure_debut', sa.Time(), nullable=False),
    sa.Column('heure_fin', sa.Time(), nullable=False),
    sa.CheckConstraint("heure_fin > heure_debut OR heure_fin = '00:00'", name=op.f('ck_plage_embouteillage_heures')),
    sa.ForeignKeyConstraint(['route_id'], ['route.id'], name=op.f('fk_plage_embouteillage_route_id_route'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_plage_embouteillage')),
    sa.UniqueConstraint('route_id', 'jour', 'heure_debut', name=op.f('uq_plage_embouteillage_route_id'))
    )
    op.create_table('signalement',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('livreur_id', sa.Uuid(), nullable=False),
    sa.Column('route_id', sa.Uuid(), nullable=False),
    sa.Column('type', sa.Enum('ROUTE_DEGRADEE', 'EMBOUTEILLAGE', 'VOIE_INTERDITE', 'ROUTE_PRATICABLE', name='type', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('engin_concerne', sa.Enum('MOTO', 'VOITURE', name='engin_concerne', native_enum=False, create_constraint=True, length=20), nullable=True),
    sa.Column('latitude', sa.Double(), nullable=False),
    sa.Column('longitude', sa.Double(), nullable=False),
    sa.Column('horodatage', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('statut', sa.Enum('EN_ATTENTE', 'VALIDE', 'LEVE', 'CONTREDIT', name='statut', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.CheckConstraint("type NOT IN ('VOIE_INTERDITE', 'ROUTE_PRATICABLE') OR engin_concerne IS NOT NULL", name=op.f('ck_signalement_engin_obligatoire')),
    sa.CheckConstraint('latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180', name=op.f('ck_signalement_position')),
    sa.ForeignKeyConstraint(['livreur_id'], ['livreur.id'], name=op.f('fk_signalement_livreur_id_livreur')),
    sa.ForeignKeyConstraint(['route_id'], ['route.id'], name=op.f('fk_signalement_route_id_route')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_signalement'))
    )
    op.create_index('ix_signalement_decompte', 'signalement', ['route_id', 'type', 'statut'], unique=False)
    op.create_index(op.f('ix_signalement_livreur_id'), 'signalement', ['livreur_id'], unique=False)
    op.create_table('tournee',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('livreur_id', sa.Uuid(), nullable=False),
    sa.Column('date_creation', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('date_fin', sa.DateTime(timezone=True), nullable=True),
    sa.Column('statut', sa.Enum('EN_PREPARATION', 'EN_COURS', 'ARCHIVEE', name='statut', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('engin', sa.Enum('MOTO', 'VOITURE', name='engin', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('distance_parcourue_km', sa.Double(), nullable=True),
    sa.CheckConstraint("(statut = 'ARCHIVEE') = (date_fin IS NOT NULL)", name=op.f('ck_tournee_date_fin')),
    sa.CheckConstraint('distance_parcourue_km >= 0', name=op.f('ck_tournee_distance')),
    sa.ForeignKeyConstraint(['livreur_id'], ['livreur.id'], name=op.f('fk_tournee_livreur_id_livreur')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tournee'))
    )
    op.create_index(op.f('ix_tournee_livreur_id'), 'tournee', ['livreur_id'], unique=False)
    op.create_index('uq_tournee_non_archivee', 'tournee', ['livreur_id'], unique=True, postgresql_where=sa.text("statut <> 'ARCHIVEE'"))
    op.create_table('itineraire',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tournee_id', sa.Uuid(), nullable=False),
    sa.Column('calcule_le', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('trace_geo_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('distance_km', sa.Double(), nullable=False),
    sa.Column('duree_min', sa.Integer(), nullable=False),
    sa.CheckConstraint('distance_km >= 0 AND duree_min >= 0', name=op.f('ck_itineraire_mesures')),
    sa.ForeignKeyConstraint(['tournee_id'], ['tournee.id'], name=op.f('fk_itineraire_tournee_id_tournee'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_itineraire')),
    sa.UniqueConstraint('tournee_id', name=op.f('uq_itineraire_tournee_id'))
    )
    op.create_table('point_livraison',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tournee_id', sa.Uuid(), nullable=False),
    sa.Column('libelle_repere', sa.String(length=200), nullable=False),
    sa.Column('latitude', sa.Double(), nullable=False),
    sa.Column('longitude', sa.Double(), nullable=False),
    sa.Column('priorite', sa.Enum('URGENT', 'NON_URGENT', name='priorite', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.Column('rang_passage', sa.Integer(), nullable=True),
    sa.Column('statut', sa.Enum('A_LIVRER', 'LIVRE', 'CLIENT_ABSENT', name='statut', native_enum=False, create_constraint=True, length=20), nullable=False),
    sa.CheckConstraint('latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180', name=op.f('ck_point_livraison_position')),
    sa.CheckConstraint('rang_passage >= 1', name=op.f('ck_point_livraison_rang_passage')),
    sa.ForeignKeyConstraint(['tournee_id'], ['tournee.id'], name=op.f('fk_point_livraison_tournee_id_tournee'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_point_livraison'))
    )
    op.create_index(op.f('ix_point_livraison_tournee_id'), 'point_livraison', ['tournee_id'], unique=False)

    op.execute(
        "INSERT INTO parametres (id, seuil_validation, seuil_reintegration,"
        " facteur_penalite, duree_arret_min, ecart_max_metres)"
        " VALUES (1, 3, 2, 1.5, 5, 50)"
    )

    # RG5 : aucun signalement ne se supprime, même par une requête faite à la main.
    op.execute(
        """
        CREATE FUNCTION refuser_suppression_signalement() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Un signalement ne se supprime pas (RG5)'
                USING ERRCODE = 'restrict_violation';
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER signalement_sans_suppression"
        " BEFORE DELETE OR TRUNCATE ON signalement"
        " FOR EACH STATEMENT EXECUTE FUNCTION refuser_suppression_signalement()"
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_point_livraison_tournee_id'), table_name='point_livraison')
    op.drop_table('point_livraison')
    op.drop_table('itineraire')
    op.drop_index('uq_tournee_non_archivee', table_name='tournee', postgresql_where=sa.text("statut <> 'ARCHIVEE'"))
    op.drop_index(op.f('ix_tournee_livreur_id'), table_name='tournee')
    op.drop_table('tournee')
    op.drop_index(op.f('ix_signalement_livreur_id'), table_name='signalement')
    op.drop_index('ix_signalement_decompte', table_name='signalement')
    op.drop_table('signalement')
    op.drop_table('plage_embouteillage')
    op.drop_index(op.f('ix_code_otp_livreur_id'), table_name='code_otp')
    op.drop_table('code_otp')
    op.drop_table('route')
    op.drop_table('parametres')
    op.drop_index('uq_livreur_email', table_name='livreur')
    op.drop_table('livreur')
    op.drop_table('lieu_repere')
    op.drop_index('uq_administrateur_email', table_name='administrateur')
    op.drop_table('administrateur')
    op.execute("DROP FUNCTION refuser_suppression_signalement()")
