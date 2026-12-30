"""Prépare une base de démonstration, puis démarre l'API dessus.

    python -m app.demonstration            # garde ce qui a été fait la fois d'avant
    python -m app.demonstration --neuve    # repart de données neuves

Tout est dans une base à part, `tcc2320_demo` : celle de développement n'est pas touchée.
Les personnes sont inventées ; les rues et les lieux sont ceux de Lomé.
"""

import os
import random
import socket
import sys
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

from app.base import obtenir_moteur
from app.chargement import charger
from app.configuration import FICHIER_ENV, Configuration, obtenir_configuration
from app.enumerations import (
    PrioriteColis,
    StatutCompte,
    StatutLivraison,
    StatutTournee,
    TypeDecision,
    TypeEngin,
    TypeSignalement,
)
from app.geographie import Position, distance_au_trace_m, distance_m
from app.modeles import (
    Administrateur,
    DecisionCompte,
    Itineraire,
    LieuRepere,
    Livreur,
    PointLivraison,
    Route,
    Tournee,
)
from app.securite import hacher_mot_de_passe
from app.v1.comptes import VERSION_CONSENTEMENT
from app.validation import enregistrer_signalement

SUFFIXE = "_demo"
PORT = 8000
MOT_DE_PASSE = "demo-livraisons"
ADMINISTRATEUR = "admin@example.com"
# Dans l'application Flutter, chacun se connecte avec son numéro : 01, 02, 03...
TELEPHONE = "+228900000{:02d}"

# Le premier est celui de la démonstration : sa tournée attend d'être calculée.
LIVREURS = (
    ("Kossi Mensah", TypeEngin.MOTO),
    ("Afi Lawson", TypeEngin.MOTO),
    ("Yao Agbeko", TypeEngin.MOTO),
    ("Akouvi Amegan", TypeEngin.VOITURE),
    ("Komlan Dossou", TypeEngin.MOTO),
    ("Ama Kpodar", TypeEngin.VOITURE),
    # Ses signalements ont été contredits : à suspendre depuis la page d'administration.
    ("Edem Adjavon", TypeEngin.MOTO),
    ("Selom Tetteh", TypeEngin.MOTO),
)
FAUX_SIGNALEUR = 6
SUSPENDU = 7
MOTIF = "Compte utilisé par plusieurs personnes"

DEPART: Position = (6.1375, 1.2123)
COLIS = (
    ("CHU Tokoin", 6.1451, 1.2078, PrioriteColis.URGENT),
    ("Assigamé", 6.1257, 1.2215, PrioriteColis.URGENT),
    ("Dékon", 6.1351, 1.2276, PrioriteColis.NON_URGENT),
    ("Cathédrale du Sacré Cœur", 6.1249, 1.2264, PrioriteColis.NON_URGENT),
    ("Hôtel 2 Février", 6.1286, 1.2150, PrioriteColis.NON_URGENT),
    ("Lycée de Tokoin", 6.1511, 1.2281, PrioriteColis.NON_URGENT),
    ("Ecole la Ruche", 6.1410, 1.2470, PrioriteColis.NON_URGENT),
)


class Rue(NamedTuple):
    """La rue de ce nom la plus proche de ce point."""

    nom: str
    latitude: float
    longitude: float


# Deux livreurs l'ont signalée : le signalement de Kossi la fera écarter.
PRESQUE_VALIDEE = Rue("Avenue de Calais", 6.1392, 1.2107)
DEGRADEES = (
    Rue("Rue du Moyen-Mono", 6.1290, 1.2170),
    Rue("Rue Pic d'Agou", 6.1290, 1.2150),
    Rue("Rue Tokmaké", 6.1255, 1.2255),
    Rue("Rue de Tone", 6.1410, 1.2470),
)
INTERDITES = (
    (Rue("Avenue de la Victoire", 6.1440, 1.2070), TypeEngin.MOTO),
    (Rue("Boulevard du Mono", 6.1270, 1.2370), TypeEngin.VOITURE),
)
EMBOUTEILLEES = (
    Rue("Boulevard du 13 Janvier", 6.1340, 1.2260),
    Rue("Boulevard du 13 Janvier", 6.1300, 1.2330),
    Rue("Avenue de la Libération", 6.1330, 1.2240),
)
REPAREES = (Rue("Rue Kokéti", 6.1270, 1.2250), Rue("Rue Boccovi", 6.1330, 1.2330))
# Signalées dégradées par une seule personne, alors que trois autres y passent sans mal.
CONTREDITES = (
    Rue("Rue de France", 6.1360, 1.2280),
    Rue("Rue de l'Espérance", 6.1340, 1.2250),
    Rue("Boulevard de l'Oti", 6.1600, 1.2650),
)
RUES = (
    PRESQUE_VALIDEE,
    *DEGRADEES,
    *(rue for rue, _ in INTERDITES),
    *EMBOUTEILLEES,
    *REPAREES,
    *CONTREDITES,
)


class Envoi(NamedTuple):
    instant: datetime
    livreur: int
    rue: Rue
    type: TypeSignalement
    engin: TypeEngin | None = None


def _envois(maintenant: datetime) -> list[Envoi]:
    """Ce que les livreurs ont signalé, dans l'ordre où l'API l'aurait reçu."""

    def il_y_a(jours: float) -> datetime:
        return maintenant - timedelta(days=jours)

    degradee = TypeSignalement.ROUTE_DEGRADEE
    praticable = TypeSignalement.ROUTE_PRATICABLE
    envois = []
    for i, rue in enumerate(DEGRADEES):
        envois += [Envoi(il_y_a(30 - 3 * i - n), n + 1, rue, degradee) for n in range(3)]
    for rue, engin in INTERDITES:
        envois += [
            Envoi(il_y_a(25 - n), n + 1, rue, TypeSignalement.VOIE_INTERDITE, engin)
            for n in range(3)
        ]
    for i, rue in enumerate(REPAREES):
        envois += [Envoi(il_y_a(50 - i - n), n + 1, rue, degradee) for n in range(3)]
        envois += [
            Envoi(il_y_a(12 - i - n), n + 3, rue, praticable, LIVREURS[n + 3][1])
            for n in range(2)
        ]
    for i, rue in enumerate(CONTREDITES):
        envois.append(Envoi(il_y_a(20 - i), FAUX_SIGNALEUR, rue, degradee))
        envois += [
            Envoi(il_y_a(19 - i - n), n + 1, rue, praticable, LIVREURS[n + 1][1])
            for n in range(3)
        ]
    envois += [Envoi(il_y_a(3 - n), n + 1, PRESQUE_VALIDEE, degradee) for n in range(2)]
    for rue in EMBOUTEILLEES:
        # À l'heure de la démonstration, puis aux heures de pointe de la semaine.
        instants = [il_y_a(0)]
        minuit = maintenant.replace(hour=0, minute=20, second=0, microsecond=0)
        for jours in range(1, 8):
            jour = minuit - timedelta(days=jours)
            if jour.weekday() < 5:
                instants += [jour + timedelta(hours=heure) for heure in (7, 17)]
        for instant in instants:
            envois += [
                Envoi(
                    instant - timedelta(weeks=3 - n),
                    n + 1,
                    rue,
                    TypeSignalement.EMBOUTEILLAGE,
                )
                for n in range(3)
            ]
    return sorted(envois, key=lambda envoi: envoi.instant)


def _trouver(session: Session, rues: Iterable[Rue]) -> dict[Rue, Route]:
    rues = tuple(rues)
    par_nom: dict[str | None, list[Route]] = {}
    noms = {rue.nom for rue in rues}
    for route in session.scalars(select(Route).where(Route.nom_voie.in_(noms))):
        par_nom.setdefault(route.nom_voie, []).append(route)
    if manquantes := noms - par_nom.keys():
        sys.exit(f"Rues absentes de la carte : {', '.join(sorted(manquantes))}.")
    return {
        rue: min(
            par_nom[rue.nom],
            key=lambda route: distance_au_trace_m(
                (rue.latitude, rue.longitude), route.trace_geo_json
            ),
        )
        for rue in rues
    }


def _tournee_passee(
    livreur: Livreur, lieux: list[LieuRepere], jour: datetime, hasard: random.Random
) -> Tournee:
    ici, km = DEPART, 0.0
    restants = hasard.sample(lieux, hasard.randint(5, 12))
    points, etapes = [], []
    while restants:
        lieu = min(restants, key=lambda x: distance_m(ici, (x.latitude, x.longitude)))
        restants.remove(lieu)
        # Une rue ne va jamais tout droit.
        etape_km = 1.35 * distance_m(ici, (lieu.latitude, lieu.longitude)) / 1000
        km += etape_km
        point_id = uuid.uuid4()
        etapes.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[ici[1], ici[0]], [lieu.longitude, lieu.latitude]],
                },
                "properties": {
                    "pointId": str(point_id),
                    "distanceKm": round(etape_km, 2),
                    "dureeMin": round(etape_km / 25 * 60, 1),
                    "embouteillage": False,
                },
            }
        )
        ici = (lieu.latitude, lieu.longitude)
        points.append(
            PointLivraison(
                id=point_id,
                libelle_repere=lieu.nom,
                latitude=lieu.latitude,
                longitude=lieu.longitude,
                rang_passage=len(points) + 1,
                distance_km=round(etape_km, 2),
                statut=StatutLivraison.LIVRE
                if hasard.random() < 0.88
                else StatutLivraison.CLIENT_ABSENT,
            )
        )
    debut = jour + timedelta(hours=8, minutes=hasard.randint(0, 90))
    prevue = round(km / 25 * 60 + 5 * len(points))
    return Tournee(
        livreur_id=livreur.id,
        engin=livreur.engin,
        statut=StatutTournee.ARCHIVEE,
        date_creation=debut - timedelta(minutes=10),
        date_fin=debut + timedelta(minutes=prevue * hasard.uniform(0.95, 1.3)),
        distance_parcourue_km=round(km * hasard.uniform(1, 1.1), 2),
        points=points,
        itineraire=Itineraire(
            calcule_le=debut,
            distance_km=round(km, 2),
            duree_min=prevue,
            # Des lignes droites : le chemin d'une tournée finie n'est montré nulle part.
            trace_geo_json={"type": "FeatureCollection", "features": etapes},
        ),
    )


def remplir(session: Session, maintenant: datetime) -> None:
    """À lancer sur une base qui contient déjà les rues et les lieux de Lomé."""
    # Toujours les mêmes données, d'une fois à l'autre.
    hasard = random.Random(2320)
    rues = _trouver(session, RUES)
    hachage = hacher_mot_de_passe(MOT_DE_PASSE)
    administrateur = Administrateur(
        nom="Groupe TCC2320", email=ADMINISTRATEUR, mot_de_passe_hache=hachage
    )
    session.add(administrateur)
    livreurs = [
        Livreur(
            nom=nom,
            email=f"{nom.split()[0].lower()}@example.com",
            telephone=TELEPHONE.format(numero),
            date_inscription=maintenant - timedelta(days=60),
            mot_de_passe_hache=hachage,
            engin=engin,
            consentement_gps=True,
            date_consentement=maintenant - timedelta(days=60),
            version_consentement=VERSION_CONSENTEMENT,
        )
        for numero, (nom, engin) in enumerate(LIVREURS, start=1)
    ]
    session.add_all(livreurs)
    session.flush()

    for envoi in _envois(maintenant):
        rue = envoi.rue
        enregistrer_signalement(
            session,
            livreurs[envoi.livreur],
            rues[rue],
            envoi.type,
            envoi.engin,
            (rue.latitude, rue.longitude),
            envoi.instant,
        )
    livreurs[SUSPENDU].statut_compte = StatutCompte.SUSPENDU
    livreurs[SUSPENDU].motif_suspension = MOTIF
    session.add(
        DecisionCompte(
            livreur_id=livreurs[SUSPENDU].id,
            administrateur_id=administrateur.id,
            nom_administrateur=administrateur.nom,
            type=TypeDecision.SUSPENSION,
            motif=MOTIF,
            prise_le=maintenant - timedelta(days=3),
        )
    )

    # Le centre de Lomé, pour des tournées vraisemblables.
    lieux = [
        lieu
        for lieu in session.scalars(select(LieuRepere).order_by(LieuRepere.nom_recherche))
        if distance_m(DEPART, (lieu.latitude, lieu.longitude)) < 5000
    ]
    minuit = maintenant.replace(hour=0, minute=0, second=0, microsecond=0)
    for livreur in livreurs[:SUSPENDU]:
        for jours in range(1, 60):
            if hasard.random() < 0.4:
                jour = minuit - timedelta(days=jours)
                session.add(_tournee_passee(livreur, lieux, jour, hasard))
    session.add(
        Tournee(
            livreur_id=livreurs[0].id,
            engin=livreurs[0].engin,
            points=[
                PointLivraison(
                    libelle_repere=nom,
                    latitude=latitude,
                    longitude=longitude,
                    priorite=priorite,
                    ajoute_le=maintenant + timedelta(milliseconds=i),
                )
                for i, (nom, latitude, longitude, priorite) in enumerate(COLIS)
            ],
        )
    )
    session.flush()


def _creer_la_base(adresse: URL, *, neuve: bool) -> None:
    nom = adresse.database or ""
    # Cette base est effacée : jamais une autre.
    assert nom.endswith(SUFFIXE) and nom.replace("_", "").isalnum()
    serveur = create_engine(adresse.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with serveur.connect() as connexion:
        existe = connexion.scalar(
            text("SELECT count(*) FROM pg_database WHERE datname = :nom"), {"nom": nom}
        )
        if existe and not neuve:
            return
        connexion.execute(text(f'DROP DATABASE IF EXISTS "{nom}" WITH (FORCE)'))
        connexion.execute(text(f'CREATE DATABASE "{nom}"'))
    serveur.dispose()


def main() -> None:
    with socket.socket() as prise:
        if prise.connect_ex(("127.0.0.1", PORT)) == 0:
            sys.exit(f"Le port {PORT} est pris : arrêtez d'abord l'API déjà lancée.")
    normale = make_url(Configuration().database_url)
    adresse = normale.set(database=f"{normale.database}{SUFFIXE}")
    os.environ["DATABASE_URL"] = adresse.render_as_string(hide_password=False)
    obtenir_configuration.cache_clear()
    obtenir_moteur.cache_clear()
    _creer_la_base(adresse, neuve="--neuve" in sys.argv[1:])

    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(FICHIER_ENV.with_name("alembic.ini")), "head")
    with Session(obtenir_moteur()) as session:
        if session.scalar(select(Administrateur.id).limit(1)) is None:
            charger()
            print("Livreurs, tournées et signalements...")
            remplir(session, datetime.now(UTC))
            session.commit()
    print(
        f"\nBase de démonstration prête : {adresse.database}\n"
        f"  Livreur        : kossi@example.com, ou {TELEPHONE.format(1)} dans l'application"
        " Flutter\n"
        f"  Administrateur : {ADMINISTRATEUR}\n"
        f"  Mot de passe   : {MOT_DE_PASSE} (le même pour tous)\n"
    )

    import uvicorn

    from main import app

    uvicorn.run(app, port=PORT)


if __name__ == "__main__":
    main()
