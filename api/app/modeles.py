"""Tables de la base (diagramme de classes et annexe B du dossier de conception).

Les règles importantes sont garanties par la base elle-même, pas seulement par le code.
"""

import uuid
from datetime import datetime, time
from enum import StrEnum
from typing import Annotated, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.base import Base
from app.enumerations import (
    URGENCES,
    AccesPoint,
    EtatRoute,
    JourSemaine,
    PrioriteColis,
    StatutCompte,
    StatutLivraison,
    StatutSignalement,
    StatutTournee,
    TypeDecision,
    TypeEngin,
    TypeSignalement,
)

Identifiant = Annotated[uuid.UUID, mapped_column(primary_key=True, default=uuid.uuid4)]
Instant = Annotated[datetime, mapped_column(DateTime(timezone=True))]
Maintenant = Annotated[
    datetime, mapped_column(DateTime(timezone=True), server_default=func.now())
]
GeoJson = Annotated[dict[str, Any], mapped_column(JSONB)]


def _choix(enumeration: type[StrEnum], nom: str) -> Enum:
    """Texte limité aux valeurs permises, plus simple à faire évoluer qu'un type PostgreSQL."""
    return Enum(
        enumeration, name=nom, native_enum=False, create_constraint=True, length=20
    )


def _position_valide() -> CheckConstraint:
    return CheckConstraint(
        "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180",
        name="position",
    )


class Livreur(Base):
    """Un compte fermé garde sa ligne, vidée de l'identité, pour conserver ses signalements."""

    __tablename__ = "livreur"

    id: Mapped[Identifiant]
    nom: Mapped[str | None] = mapped_column(String(100))
    # Un compte a un email ou un téléphone (« +22890123456 »), selon l'application.
    email: Mapped[str | None] = mapped_column(String(254))
    telephone: Mapped[str | None] = mapped_column(String(16))
    mot_de_passe_hache: Mapped[str | None] = mapped_column(String(255))
    # Désigne le livreur dans l'administration, sans montrer son nom.
    numero: Mapped[int] = mapped_column(Identity(start=1001))
    date_inscription: Mapped[Maintenant]
    engin: Mapped[TypeEngin] = mapped_column(_choix(TypeEngin, "engin"))
    statut_compte: Mapped[StatutCompte] = mapped_column(
        _choix(StatutCompte, "statut_compte"), default=StatutCompte.ACTIF
    )
    motif_suspension: Mapped[str | None] = mapped_column(String(500))
    consentement_gps: Mapped[bool] = mapped_column(default=False)
    date_consentement: Mapped[Instant | None]
    # Version du texte accepté, si l'application la précise.
    version_consentement: Mapped[str | None] = mapped_column(String(20))
    date_fermeture: Mapped[Instant | None]

    __table_args__ = (
        Index("uq_livreur_email", func.lower(email), unique=True),
        Index("uq_livreur_telephone", telephone, unique=True),
        Index("uq_livreur_numero", numero, unique=True),
        CheckConstraint(
            "CASE WHEN date_fermeture IS NULL"
            " THEN num_nulls(nom, mot_de_passe_hache) = 0"
            " AND num_nonnulls(email, telephone) > 0"
            " ELSE num_nonnulls(nom, email, telephone, mot_de_passe_hache) = 0 END",
            name="identite",
        ),
        CheckConstraint(
            "statut_compte <> 'SUSPENDU' OR motif_suspension IS NOT NULL",
            name="motif_suspension",
        ),
        CheckConstraint(
            "NOT consentement_gps OR date_consentement IS NOT NULL",
            name="date_consentement",
        ),
    )


class SessionLivreur(Base):
    """Connexion ouverte sur un téléphone. Supprimer la ligne déconnecte aussitôt."""

    __tablename__ = "session_livreur"

    # Seule l'empreinte est gardée : lire la base ne permet pas de se connecter.
    jeton_hache: Mapped[str] = mapped_column(String(64), primary_key=True)
    livreur_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("livreur.id", ondelete="CASCADE"), index=True
    )
    expire_le: Mapped[Instant]
    # Seulement pour /v1 : le jeton d'accès y est court, celui-ci en redonne un autre.
    renouvellement_hache: Mapped[str | None] = mapped_column(String(64), unique=True)
    renouvellement_expire_le: Mapped[Instant | None]

    __table_args__ = (
        CheckConstraint(
            "num_nulls(renouvellement_hache, renouvellement_expire_le) IN (0, 2)",
            name="renouvellement",
        ),
    )


class SessionAdministrateur(Base):
    """Connexion ouverte sur la page d'administration, à part de celles des livreurs."""

    __tablename__ = "session_administrateur"

    jeton_hache: Mapped[str] = mapped_column(String(64), primary_key=True)
    administrateur_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("administrateur.id", ondelete="CASCADE"), index=True
    )
    expire_le: Mapped[Instant]


class EchecConnexion(Base):
    """Mot de passe refusé, gardé quelques minutes pour limiter les essais."""

    __tablename__ = "echec_connexion"

    id: Mapped[Identifiant]
    # Empreinte de l'email saisi, qu'un compte existe ou non.
    email_hache: Mapped[str] = mapped_column(String(64), index=True)
    horodatage: Mapped[Maintenant]


class CodeOtp(Base):
    """Code envoyé par email à un livreur ou à un administrateur."""

    __tablename__ = "code_otp"

    id: Mapped[Identifiant]
    livreur_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("livreur.id", ondelete="CASCADE"), index=True
    )
    administrateur_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("administrateur.id", ondelete="CASCADE"), index=True
    )
    code_hache: Mapped[str] = mapped_column(String(255))
    cree_le: Mapped[Maintenant]
    expire_le: Mapped[Instant]
    utilise_le: Mapped[Instant | None]
    essais: Mapped[int] = mapped_column(default=0)

    __table_args__ = (
        CheckConstraint("essais >= 0", name="essais"),
        CheckConstraint(
            "num_nonnulls(livreur_id, administrateur_id) = 1", name="un_seul_compte"
        ),
    )


class Administrateur(Base):
    __tablename__ = "administrateur"

    id: Mapped[Identifiant]
    nom: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254))
    # Vide tant que la personne invitée n'a pas choisi son mot de passe.
    mot_de_passe_hache: Mapped[str | None] = mapped_column(String(255))

    __table_args__ = (Index("uq_administrateur_email", func.lower(email), unique=True),)


class DecisionCompte(Base):
    """Qui a suspendu ou réactivé un compte, et quand."""

    __tablename__ = "decision_compte"

    id: Mapped[Identifiant]
    livreur_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("livreur.id"), index=True)
    # Vide si l'administrateur a été retiré depuis : son nom reste.
    administrateur_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("administrateur.id", ondelete="SET NULL")
    )
    nom_administrateur: Mapped[str] = mapped_column(String(100))
    type: Mapped[TypeDecision] = mapped_column(_choix(TypeDecision, "type"))
    # Effacé à la fermeture du compte.
    motif: Mapped[str | None] = mapped_column(String(500))
    prise_le: Mapped[Maintenant]


class Tournee(Base):
    __tablename__ = "tournee"

    id: Mapped[Identifiant]
    livreur_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("livreur.id"), index=True)
    date_creation: Mapped[Maintenant]
    date_fin: Mapped[Instant | None]
    statut: Mapped[StatutTournee] = mapped_column(
        _choix(StatutTournee, "statut"), default=StatutTournee.EN_PREPARATION
    )
    # Engin au moment de la tournée : le livreur peut en changer ensuite.
    engin: Mapped[TypeEngin] = mapped_column(_choix(TypeEngin, "engin"))
    distance_parcourue_km: Mapped[float | None]

    points: Mapped[list["PointLivraison"]] = relationship(
        cascade="all, delete-orphan",
        # Les points pas encore calculés viennent à la fin, dans l'ordre de saisie.
        order_by="PointLivraison.rang_passage, PointLivraison.ajoute_le",
    )
    itineraire: Mapped["Itineraire | None"] = relationship(cascade="all, delete-orphan")

    __table_args__ = (
        Index(
            "uq_tournee_non_archivee",
            "livreur_id",
            unique=True,
            postgresql_where=text("statut <> 'ARCHIVEE'"),
        ),
        CheckConstraint(
            "(statut = 'ARCHIVEE') = (date_fin IS NOT NULL)", name="date_fin"
        ),
        CheckConstraint("distance_parcourue_km >= 0", name="distance"),
    )


class PointLivraison(Base):
    __tablename__ = "point_livraison"

    id: Mapped[Identifiant]
    tournee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tournee.id", ondelete="CASCADE"), index=True
    )
    # Le lieu s'efface douze mois après la tournée, ou à la fermeture du compte.
    libelle_repere: Mapped[str | None] = mapped_column(String(200))
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    quartier: Mapped[str | None] = mapped_column(String(100))
    # De quoi reconnaître le colis ; s'efface avec le lieu.
    description: Mapped[str | None] = mapped_column(String(200))
    priorite: Mapped[PrioriteColis] = mapped_column(
        _choix(PrioriteColis, "priorite"), default=PrioriteColis.NON_URGENT
    )
    # De 1 (peut attendre) à 5 (au plus vite) ; c'est elle que suit le moteur.
    urgence: Mapped[int] = mapped_column(
        default=lambda contexte: URGENCES[contexte.get_current_parameters()["priorite"]]
    )
    # Vide tant que la tournée n'a pas été calculée.
    rang_passage: Mapped[int | None]
    acces: Mapped[AccesPoint | None] = mapped_column(_choix(AccesPoint, "acces"))
    statut: Mapped[StatutLivraison] = mapped_column(
        _choix(StatutLivraison, "statut"), default=StatutLivraison.A_LIVRER
    )
    ajoute_le: Mapped[Instant] = mapped_column(
        server_default=func.clock_timestamp()
    )
    # Trajet depuis l'arrêt précédent, d'après le dernier calcul qui le contenait.
    distance_km: Mapped[float | None]

    __table_args__ = (
        _position_valide(),
        CheckConstraint(
            "num_nulls(libelle_repere, latitude, longitude) IN (0, 3)"
            " AND (libelle_repere IS NOT NULL"
            " OR num_nonnulls(quartier, description) = 0)",
            name="lieu",
        ),
        CheckConstraint("urgence BETWEEN 1 AND 5", name="urgence"),
        CheckConstraint(
            "(priorite = 'URGENT') = (urgence >= 4)", name="priorite_urgence"
        ),
        CheckConstraint("distance_km >= 0", name="distance_km"),
        CheckConstraint("rang_passage >= 1", name="rang_passage"),
    )


class Itineraire(Base):
    __tablename__ = "itineraire"

    id: Mapped[Identifiant]
    # Unique : un recalcul remplace l'itinéraire précédent.
    tournee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tournee.id", ondelete="CASCADE"), unique=True
    )
    calcule_le: Mapped[Maintenant]
    # Une étape par point, dans l'ordre de passage. Vidées en même temps que les lieux.
    trace_geo_json: Mapped[GeoJson]
    distance_km: Mapped[float]
    duree_min: Mapped[int]
    # Temps mis par le serveur pour ce calcul.
    calcul_s: Mapped[float | None]

    __table_args__ = (
        CheckConstraint("distance_km >= 0 AND duree_min >= 0", name="mesures"),
    )


class Route(Base):
    """Une rue d'OpenStreetMap, ou un morceau de rue si elle est longue."""

    __tablename__ = "route"

    id: Mapped[Identifiant]
    identifiant_externe: Mapped[str] = mapped_column(String(50), unique=True)
    # La plupart des rues de Lomé n'ont pas de nom sur la carte.
    nom_voie: Mapped[str | None] = mapped_column(String(200))
    trace_geo_json: Mapped[GeoJson]
    etat: Mapped[EtatRoute] = mapped_column(
        _choix(EtatRoute, "etat"), default=EtatRoute.PRATICABLE
    )
    interdite_moto: Mapped[bool] = mapped_column(default=False)
    interdite_voiture: Mapped[bool] = mapped_column(default=False)

    plages: Mapped[list["PlageEmbouteillage"]] = relationship(
        cascade="all, delete-orphan"
    )


class PlageEmbouteillage(Base):
    __tablename__ = "plage_embouteillage"

    id: Mapped[Identifiant]
    route_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("route.id", ondelete="CASCADE")
    )
    jour: Mapped[JourSemaine] = mapped_column(_choix(JourSemaine, "jour"))
    heure_debut: Mapped[time]
    # Minuit (00:00) marque la fin de la dernière plage de la journée.
    heure_fin: Mapped[time]

    __table_args__ = (
        UniqueConstraint("route_id", "jour", "heure_debut"),
        CheckConstraint(
            "heure_fin > heure_debut OR heure_fin = '00:00'", name="heures"
        ),
    )


class Signalement(Base):
    """Jamais supprimé : un déclencheur de la base refuse tout DELETE (RG5)."""

    __tablename__ = "signalement"

    id: Mapped[Identifiant]
    livreur_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("livreur.id"), index=True)
    route_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("route.id"))
    type: Mapped[TypeSignalement] = mapped_column(_choix(TypeSignalement, "type"))
    # Voie interdite : engin visé. Route praticable : engin de l'auteur à ce moment-là.
    engin_concerne: Mapped[TypeEngin | None] = mapped_column(
        _choix(TypeEngin, "engin_concerne")
    )
    latitude: Mapped[float]
    longitude: Mapped[float]
    horodatage: Mapped[Maintenant]
    statut: Mapped[StatutSignalement] = mapped_column(
        _choix(StatutSignalement, "statut"), default=StatutSignalement.EN_ATTENTE
    )
    # Reste rempli quand le signalement est ensuite levé.
    valide_le: Mapped[Instant | None]

    __table_args__ = (
        Index("ix_signalement_decompte", "route_id", "type", "statut"),
        _position_valide(),
        CheckConstraint(
            "type NOT IN ('VOIE_INTERDITE', 'ROUTE_PRATICABLE')"
            " OR engin_concerne IS NOT NULL",
            name="engin_obligatoire",
        ),
        CheckConstraint(
            "statut <> 'VALIDE' OR valide_le IS NOT NULL", name="valide_le"
        ),
    )


class Parametres(Base):
    """Une seule ligne, créée par la migration et modifiée par les administrateurs."""

    __tablename__ = "parametres"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    seuil_validation: Mapped[int] = mapped_column(default=3)
    seuil_reintegration: Mapped[int] = mapped_column(default=2)
    facteur_penalite: Mapped[float] = mapped_column(default=1.5)
    duree_arret_min: Mapped[int] = mapped_column(default=5)
    ecart_max_metres: Mapped[int] = mapped_column(default=50)
    # S'ajoute au facteur : un trajet engorgé dure « durée x facteur + minutes ».
    penalite_min: Mapped[int] = mapped_column(default=0)
    tranche_horaire_min: Mapped[int] = mapped_column(default=60)
    # Le téléphone cesse d'attendre un calcul peu après ce temps.
    temps_calcul_max_s: Mapped[int] = mapped_column(default=15)
    # Gardé pour la page de réglages, sans effet : le moteur n'a qu'une méthode (RG2).
    seuil_methode_approchee: Mapped[int] = mapped_column(default=10)
    modifie_par: Mapped[str | None] = mapped_column(String(100))
    modifie_le: Mapped[Instant | None]

    __table_args__ = (
        CheckConstraint("id = 1", name="ligne_unique"),
        CheckConstraint("seuil_validation >= 1", name="seuil_validation"),
        CheckConstraint(
            "seuil_reintegration BETWEEN 1 AND 3", name="seuil_reintegration"
        ),
        CheckConstraint("facteur_penalite >= 1", name="facteur_penalite"),
        CheckConstraint("duree_arret_min >= 0", name="duree_arret_min"),
        CheckConstraint("ecart_max_metres > 0", name="ecart_max_metres"),
        CheckConstraint("penalite_min >= 0", name="penalite_min"),
        # Des tranches qui se partagent exactement une journée.
        CheckConstraint(
            "tranche_horaire_min IN (30, 60, 120)", name="tranche_horaire_min"
        ),
        CheckConstraint("temps_calcul_max_s > 0", name="temps_calcul_max_s"),
    )


class LieuRepere(Base):
    """Lieu connu de Lomé, chargé depuis OpenStreetMap pour la recherche."""

    __tablename__ = "lieu_repere"

    id: Mapped[Identifiant]
    identifiant_externe: Mapped[str] = mapped_column(String(50), unique=True)
    nom: Mapped[str] = mapped_column(String(200))
    # Nom en minuscules et sans accents.
    nom_recherche: Mapped[str] = mapped_column(String(200))
    categorie: Mapped[str] = mapped_column(String(50))
    latitude: Mapped[float]
    longitude: Mapped[float]

    __table_args__ = (_position_valide(),)
