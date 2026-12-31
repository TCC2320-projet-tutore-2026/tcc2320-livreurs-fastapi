"""Chaque règle garantie par la base a ici le cas qu'elle doit refuser."""

from collections.abc import Callable
from datetime import UTC, datetime, time
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.base import Base
from app.enumerations import (
    JourSemaine,
    PrioriteColis,
    StatutCompte,
    StatutTournee,
    TypeEngin,
    TypeSignalement,
)
from app.modeles import (
    Administrateur,
    CodeOtp,
    DecisionCompte,
    Itineraire,
    LieuRepere,
    Livreur,
    Parametres,
    PlageEmbouteillage,
    PointLivraison,
    Route,
    SessionLivreur,
    Signalement,
    Tournee,
)

LUNDI_8H = datetime(2026, 12, 28, 8, tzinfo=UTC)
LIGNE: dict[str, Any] = {
    "type": "LineString",
    "coordinates": [[1.2198, 6.1304], [1.2218, 6.1255]],
}


def livreur(**champs: Any) -> Livreur:
    valeurs = {
        "nom": "Kossi",
        "email": "kossi@exemple.tg",
        "mot_de_passe_hache": "x",
        "engin": TypeEngin.MOTO,
    }
    return Livreur(**valeurs | champs)


def route(**champs: Any) -> Route:
    return Route(**{"identifiant_externe": "447094014", "trace_geo_json": LIGNE} | champs)


@pytest.fixture
def base(session: Session) -> dict[str, Any]:
    """Un livreur, sa tournée en cours et une route."""
    lignes = {"livreur": livreur(), "route": route()}
    session.add_all(lignes.values())
    session.flush()
    lignes["tournee"] = Tournee(livreur_id=lignes["livreur"].id, engin=TypeEngin.MOTO)
    session.add(lignes["tournee"])
    session.flush()
    return lignes


def tournee(b: dict[str, Any], **champs: Any) -> Tournee:
    return Tournee(**{"livreur_id": b["livreur"].id, "engin": TypeEngin.MOTO} | champs)


def point(b: dict[str, Any], **champs: Any) -> PointLivraison:
    valeurs = {
        "tournee_id": b["tournee"].id,
        "libelle_repere": "Dékon",
        "latitude": 6.13,
        "longitude": 1.22,
    }
    return PointLivraison(**valeurs | champs)


def itineraire(b: dict[str, Any], **champs: Any) -> Itineraire:
    valeurs = {
        "tournee_id": b["tournee"].id,
        "trace_geo_json": LIGNE,
        "distance_km": 7.7,
        "duree_min": 18,
    }
    return Itineraire(**valeurs | champs)


def plage(b: dict[str, Any], **champs: Any) -> PlageEmbouteillage:
    valeurs = {
        "route_id": b["route"].id,
        "jour": JourSemaine.LUNDI,
        "heure_debut": time(7),
        "heure_fin": time(8),
    }
    return PlageEmbouteillage(**valeurs | champs)


def signalement(b: dict[str, Any], **champs: Any) -> Signalement:
    valeurs = {
        "livreur_id": b["livreur"].id,
        "route_id": b["route"].id,
        "type": TypeSignalement.ROUTE_DEGRADEE,
        "latitude": 6.13,
        "longitude": 1.22,
    }
    return Signalement(**valeurs | champs)


def lieu(**champs: Any) -> LieuRepere:
    valeurs = {
        "identifiant_externe": "n1",
        "nom": "Dékon",
        "nom_recherche": "dekon",
        "categorie": "place",
        "latitude": 6.13,
        "longitude": 1.22,
    }
    return LieuRepere(**valeurs | champs)


Creation = Callable[[dict[str, Any]], list[Base]]

REFUS: dict[str, tuple[str, Creation]] = {
    "email déjà pris, même en majuscules": (
        "uq_livreur_email",
        lambda b: [livreur(email="KOSSI@exemple.tg")],
    ),
    "téléphone déjà pris": (
        "uq_livreur_telephone",
        lambda b: [
            livreur(email=None, telephone="+22890000001"),
            livreur(email=None, telephone="+22890000001"),
        ],
    ),
    "compte ouvert sans email ni téléphone": (
        "ck_livreur_identite",
        lambda b: [livreur(email=None)],
    ),
    "compte fermé qui garde un téléphone": (
        "ck_livreur_identite",
        lambda b: [
            livreur(
                nom=None,
                email=None,
                telephone="+22890000001",
                mot_de_passe_hache=None,
                date_fermeture=LUNDI_8H,
            )
        ],
    ),
    "jeton de renouvellement sans date": (
        "ck_session_livreur_renouvellement",
        lambda b: [
            SessionLivreur(
                jeton_hache="a",
                livreur_id=b["livreur"].id,
                expire_le=LUNDI_8H,
                renouvellement_hache="b",
            )
        ],
    ),
    "compte fermé qui garde un nom": (
        "ck_livreur_identite",
        lambda b: [livreur(email=None, mot_de_passe_hache=None, date_fermeture=LUNDI_8H)],
    ),
    "suspension sans motif": (
        "ck_livreur_motif_suspension",
        lambda b: [livreur(email="a@b.tg", statut_compte=StatutCompte.SUSPENDU)],
    ),
    "consentement sans date": (
        "ck_livreur_date_consentement",
        lambda b: [livreur(email="a@b.tg", consentement_gps=True)],
    ),
    "email d'administrateur déjà pris": (
        "uq_administrateur_email",
        lambda b: [
            Administrateur(nom="A", email="a@b.tg", mot_de_passe_hache="x"),
            Administrateur(nom="B", email="A@B.tg", mot_de_passe_hache="x"),
        ],
    ),
    "nombre d'essais négatif": (
        "ck_code_otp_essais",
        lambda b: [
            CodeOtp(
                livreur_id=b["livreur"].id, code_hache="x", expire_le=LUNDI_8H, essais=-1
            )
        ],
    ),
    "code sans compte": (
        "ck_code_otp_un_seul_compte",
        lambda b: [CodeOtp(code_hache="x", expire_le=LUNDI_8H)],
    ),
    "deux tournées non archivées": ("uq_tournee_non_archivee", lambda b: [tournee(b)]),
    "tournée archivée sans date de fin": (
        "ck_tournee_date_fin",
        lambda b: [tournee(b, statut=StatutTournee.ARCHIVEE)],
    ),
    "distance négative": (
        "ck_tournee_distance",
        lambda b: [
            tournee(
                b,
                statut=StatutTournee.ARCHIVEE,
                date_fin=LUNDI_8H,
                distance_parcourue_km=-1,
            )
        ],
    ),
    "point hors du globe": (
        "ck_point_livraison_position",
        lambda b: [point(b, latitude=91)],
    ),
    "lieu à moitié effacé": (
        "ck_point_livraison_lieu",
        lambda b: [point(b, libelle_repere=None)],
    ),
    "quartier gardé après l'effacement du lieu": (
        "ck_point_livraison_lieu",
        lambda b: [
            point(b, libelle_repere=None, latitude=None, longitude=None, quartier="Bè")
        ],
    ),
    "description gardée après l'effacement du lieu": (
        "ck_point_livraison_lieu",
        lambda b: [
            point(
                b,
                libelle_repere=None,
                latitude=None,
                longitude=None,
                description="Carton",
            )
        ],
    ),
    "urgence hors de l'échelle": (
        "ck_point_livraison_urgence",
        lambda b: [point(b, priorite=PrioriteColis.URGENT, urgence=6)],
    ),
    "urgence qui contredit la priorité": (
        "ck_point_livraison_priorite_urgence",
        lambda b: [point(b, urgence=4)],
    ),
    "distance d'un point négative": (
        "ck_point_livraison_distance_km",
        lambda b: [point(b, distance_km=-1)],
    ),
    "rang nul": ("ck_point_livraison_rang_passage", lambda b: [point(b, rang_passage=0)]),
    "deux itinéraires pour une tournée": (
        "uq_itineraire_tournee_id",
        lambda b: [itineraire(b), itineraire(b)],
    ),
    "itinéraire de durée négative": (
        "ck_itineraire_mesures",
        lambda b: [itineraire(b, duree_min=-1)],
    ),
    "route en double": ("uq_route_identifiant_externe", lambda b: [route()]),
    "plage en double": (
        "uq_plage_embouteillage_route_id",
        lambda b: [plage(b), plage(b)],
    ),
    "plage à l'envers": (
        "ck_plage_embouteillage_heures",
        lambda b: [plage(b, heure_fin=time(6))],
    ),
    "voie interdite sans engin": (
        "ck_signalement_engin_obligatoire",
        lambda b: [signalement(b, type=TypeSignalement.VOIE_INTERDITE)],
    ),
    "route praticable sans l'engin de l'auteur": (
        "ck_signalement_engin_obligatoire",
        lambda b: [signalement(b, type=TypeSignalement.ROUTE_PRATICABLE)],
    ),
    "signalement hors du globe": (
        "ck_signalement_position",
        lambda b: [signalement(b, longitude=181)],
    ),
    "lieu repère en double": (
        "uq_lieu_repere_identifiant_externe",
        lambda b: [lieu(), lieu()],
    ),
    "lieu repère hors du globe": (
        "ck_lieu_repere_position",
        lambda b: [lieu(latitude=-91)],
    ),
    "deuxième ligne de paramètres": (
        "ck_parametres_ligne_unique",
        lambda b: [Parametres(id=2)],
    ),
}


@pytest.mark.parametrize("contrainte, creer", REFUS.values(), ids=REFUS.keys())
def test_la_base_refuse(
    session: Session, base: dict[str, Any], contrainte: str, creer: Creation
) -> None:
    session.add_all(creer(base))
    with pytest.raises(IntegrityError) as erreur:
        session.flush()
    assert erreur.value.orig.diag.constraint_name == contrainte


@pytest.mark.parametrize(
    "champ, valeur",
    [
        ("seuil_validation", 0),
        ("seuil_reintegration", 0),
        ("seuil_reintegration", 4),
        ("facteur_penalite", 0.9),
        ("duree_arret_min", -1),
        ("ecart_max_metres", 0),
        ("penalite_min", -1),
        ("tranche_horaire_min", 45),
        ("temps_calcul_max_s", 0),
    ],
)
def test_la_base_refuse_un_parametre_absurde(
    session: Session, champ: str, valeur: float
) -> None:
    with pytest.raises(IntegrityError) as erreur:
        session.execute(text(f"UPDATE parametres SET {champ} = {valeur}"))
    assert erreur.value.orig.diag.constraint_name == f"ck_parametres_{champ}"


# Colonne limitée à une liste de valeurs, pour chaque table qui en a une.
COLONNES_A_CHOIX = [
    (table.name, colonne.name)
    for table in Base.metadata.sorted_tables
    for colonne in table.columns
    if hasattr(colonne.type, "enums")
]


@pytest.mark.parametrize("table, colonne", COLONNES_A_CHOIX)
def test_la_base_refuse_une_valeur_inconnue(
    session: Session, base: dict[str, Any], table: str, colonne: str
) -> None:
    decision = DecisionCompte(
        livreur_id=base["livreur"].id, nom_administrateur="Ama", type="SUSPENSION"
    )
    session.add_all([point(base), plage(base), signalement(base), decision])
    session.flush()
    with pytest.raises(IntegrityError) as erreur:
        session.execute(text(f"UPDATE {table} SET {colonne} = 'INCONNU'"))
    assert erreur.value.orig.diag.constraint_name.startswith(f"ck_{table}_")


def test_toutes_les_colonnes_a_choix_sont_trouvees() -> None:
    assert len(COLONNES_A_CHOIX) == 13


@pytest.mark.parametrize("requete", ["DELETE FROM {}", "TRUNCATE {}"])
def test_un_signalement_ne_se_supprime_pas(
    session: Session, base: dict[str, Any], requete: str
) -> None:
    session.add(signalement(base))
    session.flush()
    with pytest.raises(IntegrityError, match="RG5"):
        with session.begin_nested():
            session.execute(text(requete.format("signalement")))
    assert session.scalar(select(func.count()).select_from(Signalement)) == 1


@pytest.mark.parametrize("cible", ["livreur", "route"])
def test_supprimer_un_livreur_ou_une_route_signalee_est_refuse(
    session: Session, base: dict[str, Any], cible: str
) -> None:
    session.add(signalement(base))
    session.delete(base["tournee"])
    session.flush()
    with pytest.raises(IntegrityError):
        session.execute(text(f"DELETE FROM {cible}"))


def test_parametres_de_depart(session: Session) -> None:
    parametres = session.scalars(select(Parametres)).one()
    assert parametres.seuil_validation == 3
    assert parametres.seuil_reintegration == 2
    assert parametres.facteur_penalite == 1.5
    assert parametres.duree_arret_min == 5
    assert parametres.ecart_max_metres == 50
    # Les calculs et la validation restent ce qu'ils étaient avant /v1.
    assert parametres.penalite_min == 0
    assert parametres.tranche_horaire_min == 60


def test_cas_permis(session: Session, base: dict[str, Any]) -> None:
    # Une nouvelle tournée devient possible une fois la précédente archivée.
    base["tournee"].statut = StatutTournee.ARCHIVEE
    base["tournee"].date_fin = LUNDI_8H
    session.flush()
    session.add(tournee(base))
    # La dernière plage de la journée finit à minuit.
    session.add(plage(base, heure_debut=time(23), heure_fin=time(0)))
    session.add(signalement(base))
    session.flush()

    # Un compte fermé perd son identité et garde ses signalements.
    ancien = base["livreur"]
    ancien.nom = ancien.email = ancien.mot_de_passe_hache = None
    ancien.date_fermeture = LUNDI_8H
    session.flush()
    assert session.scalars(select(Signalement.livreur_id)).one() == ancien.id

    # Son adresse redevient libre, et deux comptes fermés peuvent coexister.
    session.add(livreur())
    session.add(
        livreur(nom=None, email=None, mot_de_passe_hache=None, date_fermeture=LUNDI_8H)
    )
    session.flush()


def test_recalcul_remplace_l_itineraire(session: Session, base: dict[str, Any]) -> None:
    essai = base["tournee"]
    essai.itineraire = itineraire(base)
    essai.points = [point(base, rang_passage=2), point(base, rang_passage=1)]
    session.commit()
    session.refresh(essai)
    assert [p.rang_passage for p in essai.points] == [1, 2]
    assert essai.itineraire is not None
    assert essai.itineraire.trace_geo_json == LIGNE
