from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import administrateur as commande
from app.administrateur import NouvelAdministrateur, enregistrer_administrateur
from app.enumerations import (
    StatutLivraison,
    StatutSignalement,
    StatutTournee,
    TypeEngin,
    TypeSignalement,
)
from app.modeles import (
    Administrateur,
    DecisionCompte,
    Itineraire,
    Livreur,
    PointLivraison,
    Route,
    SessionAdministrateur,
    Signalement,
    Tournee,
)
from main import app

COMPTE = {"email": "admin@exemple.tg", "motDePasse": "mot-de-passe-admin"}
REGLAGES = {
    "seuilValidation": 3,
    "seuilReintegration": 2,
    "facteurPenalite": 1.5,
    "dureeArretMin": 5,
    "ecartMaxMetres": 50,
}
MAINTENANT = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
Inscrire = Callable[..., dict[str, str]]


def creer(session: Session, **valeurs: str) -> bool:
    donnees = {"nom": "Ama", **COMPTE} | valeurs
    return enregistrer_administrateur(session, NouvelAdministrateur(**donnees))


@pytest.fixture
def admin(client: TestClient, session: Session) -> dict[str, str]:
    creer(session)
    jeton = client.post("/administration/connexion", json=COMPTE).json()["jeton"]
    return {"Authorization": f"Bearer {jeton}"}


@pytest.fixture
def route(session: Session) -> Route:
    route = Route(
        identifiant_externe="1/1",
        nom_voie="Rue des Hydrocarbures",
        trace_geo_json={
            "type": "MultiLineString",
            "coordinates": [[[1.2228, 6.1319], [1.2238, 6.1319]]],
        },
    )
    session.add(route)
    session.commit()
    return route


def identifiant(client: TestClient, acces: dict[str, str]) -> str:
    return client.get("/moi", headers=acces).json()["id"]


def signaler(
    session: Session,
    livreur_id: str,
    route: Route,
    statut: str = "EN_ATTENTE",
    il_y_a: int = 0,
    type_signalement: str = "ROUTE_DEGRADEE",
) -> None:
    instant = MAINTENANT - timedelta(days=il_y_a)
    session.add(
        Signalement(
            livreur_id=UUID(livreur_id),
            route_id=route.id,
            type=TypeSignalement(type_signalement),
            latitude=6.13,
            longitude=1.22,
            horodatage=instant,
            statut=StatutSignalement(statut),
            valide_le=instant if statut in ("VALIDE", "LEVE") else None,
        )
    )
    session.commit()


def test_connexion_et_deconnexion(client: TestClient, session: Session) -> None:
    creer(session)
    reponse = client.post(
        "/administration/connexion", json=COMPTE | {"email": "Admin@Exemple.TG"}
    )
    assert reponse.status_code == 200
    assert reponse.json()["administrateur"]["nom"] == "Ama"
    assert reponse.json()["administrateur"]["email"] == COMPTE["email"]
    acces = {"Authorization": f"Bearer {reponse.json()['jeton']}"}
    assert client.get("/administration/moi", headers=acces).json()["nom"] == "Ama"
    ouverte = session.scalars(select(SessionAdministrateur)).one()
    assert ouverte.jeton_hache != reponse.json()["jeton"]

    assert client.post("/administration/deconnexion", headers=acces).status_code == 204
    assert client.get("/administration/moi", headers=acces).status_code == 401


def test_session_expiree(
    client: TestClient, session: Session, admin: dict[str, str]
) -> None:
    ouverte = session.scalars(select(SessionAdministrateur)).one()
    assert ouverte.expire_le < datetime.now(UTC) + timedelta(hours=13)
    ouverte.expire_le = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    assert client.get("/administration/moi", headers=admin).status_code == 401


def test_essais_limites_sans_bloquer_le_livreur(
    client: TestClient, session: Session
) -> None:
    creer(session)
    profil = {"nom": "Ama", "engin": "MOTO", "consentementGps": True}
    client.post("/inscription", json=COMPTE | profil)
    faux = COMPTE | {"motDePasse": "faux"}
    inconnu = faux | {"email": "inconnu@exemple.tg"}
    for corps in [faux] * 5 + [inconnu]:
        reponse = client.post("/administration/connexion", json=corps)
        assert reponse.status_code == 401
        assert reponse.json()["code"] == "identifiants_invalides"
    assert client.post("/administration/connexion", json=COMPTE).status_code == 429
    assert client.post("/connexion", json=COMPTE).status_code == 200


def test_les_deux_sortes_de_comptes_sont_separees(
    client: TestClient, admin: dict[str, str], inscrire: Inscrire
) -> None:
    livreur = inscrire()
    routes = [
        (methode, chemin)
        for chemin, methodes in app.openapi()["paths"].items()
        for methode, detail in methodes.items()
        if "security" in detail
    ]
    fermees = [
        r for r in routes if r[1].startswith(("/administration/", "/v1/admin/"))
    ]
    assert len(fermees) >= 9
    for methode, chemin in routes:
        acces = livreur if (methode, chemin) in fermees else admin
        reponse = client.request(methode, chemin, headers=acces, json={})
        assert reponse.status_code == 401, (methode, chemin)
    # Un compte de livreur n'ouvre pas la page d'administration, ni l'inverse.
    corps = {"email": "livreur1@exemple.tg", "motDePasse": "mot-de-passe"}
    assert client.post("/administration/connexion", json=corps).status_code == 401
    assert client.post("/connexion", json=COMPTE).status_code == 401


def test_comptes_reperes(
    client: TestClient,
    session: Session,
    admin: dict[str, str],
    inscrire: Inscrire,
    route: Route,
) -> None:
    un, deux, honnete = (identifiant(client, inscrire()) for _ in range(3))
    signaler(session, un, route, "CONTREDIT")
    signaler(session, deux, route, "CONTREDIT", il_y_a=2)
    signaler(session, deux, route, "CONTREDIT", il_y_a=1, type_signalement="EMBOUTEILLAGE")
    signaler(session, deux, route, "VALIDE")
    signaler(session, honnete, route, "LEVE")

    reperes = client.get("/administration/comptes-reperes", headers=admin).json()
    assert [
        (c["id"], c["nombreContredits"], c["nombreSignalements"]) for c in reperes
    ] == [(deux, 2, 3), (un, 1, 1)]
    assert reperes[0]["nom"] == "Livreur 2"
    assert reperes[0]["statutCompte"] == "ACTIF"

    chemin = f"/administration/livreurs/{deux}/signalements-contredits"
    detail = client.get(chemin, headers=admin).json()
    assert [s["type"] for s in detail] == ["EMBOUTEILLAGE", "ROUTE_DEGRADEE"]
    assert detail[0]["route"]["nomVoie"] == "Rue des Hydrocarbures"
    # La position du livreur n'est pas montrée.
    assert "latitude" not in detail[0]


def test_suspendre_puis_reactiver(
    client: TestClient, admin: dict[str, str], inscrire: Inscrire
) -> None:
    livreur = inscrire()
    chemin = f"/administration/livreurs/{identifiant(client, livreur)}/suspension"
    corps = {"motif": "  Faux signalements répétés "}
    reponse = client.put(chemin, headers=admin, json=corps)
    assert reponse.json()["statutCompte"] == "SUSPENDU"

    # Un double envoi ne compte qu'une fois.
    client.put(chemin, headers=admin, json=corps)

    refus = client.get("/moi", headers=livreur)
    assert (refus.status_code, refus.json()["code"]) == (403, "compte_suspendu")
    assert "Faux signalements répétés" in refus.json()["message"]
    # Il reste dans la liste, même sans signalement contredit.
    reperes = client.get("/administration/comptes-reperes", headers=admin).json()
    assert [(c["motifSuspension"], c["nombreContredits"]) for c in reperes] == [
        ("Faux signalements répétés", 0)
    ]

    reponse = client.delete(chemin, headers=admin)
    assert reponse.json()["statutCompte"] == "ACTIF"
    assert reponse.json()["motifSuspension"] is None
    assert client.get("/moi", headers=livreur).status_code == 200
    assert client.get("/administration/comptes-reperes", headers=admin).json() == []


def test_chaque_decision_garde_son_auteur(
    client: TestClient, session: Session, admin: dict[str, str], inscrire: Inscrire
) -> None:
    livreur = inscrire()
    compte = f"/administration/livreurs/{identifiant(client, livreur)}"

    def decisions() -> list[tuple[str, str | None, str]]:
        reponse = client.get(f"{compte}/decisions", headers=admin)
        return [
            (d["type"], d["motif"], d["nomAdministrateur"]) for d in reponse.json()
        ]

    assert decisions() == []
    # Rien à noter : le compte n'était pas suspendu.
    client.delete(f"{compte}/suspension", headers=admin)
    corps = {"motif": "Faux signalements"}
    for _ in range(2):
        client.put(f"{compte}/suspension", headers=admin, json=corps)
    client.delete(f"{compte}/suspension", headers=admin)
    # Dans un test, tout se passe dans la même transaction, donc à la même heure.
    assert sorted(decisions()) == [
        ("REACTIVATION", None, "Ama"),
        ("SUSPENSION", "Faux signalements", "Ama"),
    ]

    # Le nom reste quand l'administrateur est retiré.
    session.delete(session.scalars(select(Administrateur)).one())
    session.commit()
    session.expire_all()
    traces = session.scalars(select(DecisionCompte)).all()
    assert {(t.administrateur_id, t.nom_administrateur) for t in traces} == {(None, "Ama")}

    # Fermer le compte efface le motif, qui peut parler de la personne.
    corps = {"motDePasse": "mot-de-passe"}
    assert client.post("/moi/fermeture", headers=livreur, json=corps).status_code == 204
    session.expire_all()
    assert [t.motif for t in traces] == [None, None]


def test_suspension_refusee(
    client: TestClient, admin: dict[str, str], inscrire: Inscrire
) -> None:
    livreur = inscrire()
    livreur_id = identifiant(client, livreur)
    chemin = f"/administration/livreurs/{livreur_id}/suspension"
    for motif in ("", "   ", "x" * 501, None):
        reponse = client.put(chemin, headers=admin, json={"motif": motif})
        assert reponse.status_code == 422
        assert "motif" in reponse.json()["champs"]
    corps = {"motDePasse": "mot-de-passe"}
    client.post("/moi/fermeture", headers=livreur, json=corps)
    for absent in (livreur_id, uuid4()):
        chemin = f"/administration/livreurs/{absent}/suspension"
        for reponse in (
            client.put(chemin, headers=admin, json={"motif": "Faux"}),
            client.delete(chemin, headers=admin),
        ):
            assert reponse.status_code == 404
            assert reponse.json()["code"] == "livreur_introuvable"


def test_changer_un_seuil_change_la_validation(
    client: TestClient, admin: dict[str, str], inscrire: Inscrire, route: Route
) -> None:
    def signaler_par_l_api() -> str:
        corps = {
            "routeId": str(route.id),
            "type": "ROUTE_DEGRADEE",
            "latitude": 6.1319,
            "longitude": 1.2228,
        }
        reponse = client.post("/signalements", headers=inscrire(), json=corps)
        return reponse.json()["statut"]

    chemin = "/administration/parametres"
    assert client.get(chemin, headers=admin).json() == REGLAGES
    signaler_par_l_api()
    nouveaux = REGLAGES | {"seuilValidation": 2, "ecartMaxMetres": 80}
    reponse = client.put(chemin, headers=admin, json=nouveaux)
    assert reponse.json() == nouveaux
    assert client.get(chemin, headers=admin).json() == nouveaux
    assert signaler_par_l_api() == "VALIDE"

    # L'écart toléré parvient au téléphone.
    livreur = inscrire()
    client.post("/tournees", headers=livreur)
    en_cours = client.get("/tournees/en-cours", headers=livreur).json()
    assert en_cours["ecartMaxMetres"] == 80


@pytest.mark.parametrize(
    ("champ", "valeur"),
    [
        # RG3 : plusieurs livreurs, jamais un seul.
        ("seuilValidation", 1),
        ("seuilValidation", 21),
        ("seuilValidation", 2.5),
        ("seuilReintegration", 0),
        ("seuilReintegration", 4),
        ("facteurPenalite", 0.9),
        ("facteurPenalite", 6),
        ("dureeArretMin", -1),
        ("dureeArretMin", 61),
        ("ecartMaxMetres", 19),
        ("ecartMaxMetres", 1001),
        ("ecartMaxMetres", None),
    ],
)
def test_parametres_refuses(
    client: TestClient, admin: dict[str, str], champ: str, valeur: Any
) -> None:
    chemin = "/administration/parametres"
    reponse = client.put(chemin, headers=admin, json=REGLAGES | {champ: valeur})
    assert reponse.status_code == 422
    assert champ in reponse.json()["champs"]
    assert client.get(chemin, headers=admin).json() == REGLAGES


def ajouter_tournee(
    session: Session,
    livreur_id: str,
    statuts: list[str],
    il_y_a: int = 1,
    ecart: float | None = None,
    archivee: bool = True,
) -> None:
    """Calculée pour durer 60 minutes et finie `ecart` minutes plus tard que prévu."""
    debut = MAINTENANT - timedelta(days=il_y_a)
    tournee = Tournee(
        livreur_id=UUID(livreur_id),
        date_creation=debut,
        statut=StatutTournee.ARCHIVEE if archivee else StatutTournee.EN_COURS,
        date_fin=debut + timedelta(minutes=60 + (ecart or 0)) if archivee else None,
        engin=TypeEngin.MOTO,
        points=[
            PointLivraison(
                libelle_repere="Dékon",
                latitude=6.13,
                longitude=1.22,
                statut=StatutLivraison(statut),
            )
            for statut in statuts
        ],
    )
    if ecart is not None:
        tournee.itineraire = Itineraire(
            calcule_le=debut,
            trace_geo_json={"type": "FeatureCollection", "features": [{} for _ in statuts]},
            distance_km=5,
            duree_min=60,
        )
    session.add(tournee)
    session.commit()


def test_statistiques(
    client: TestClient,
    session: Session,
    admin: dict[str, str],
    inscrire: Inscrire,
    route: Route,
) -> None:
    def lire(periode: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        chemin = f"/administration/statistiques?periode={periode}"
        reponse = client.get(chemin, headers=admin)
        assert reponse.status_code == 200
        contenu = reponse.json()
        return contenu, contenu.pop("evolution")

    assert lire("TOUT")[1] == []
    vide, jours = lire("TRENTE_JOURS")
    assert len(jours) == 30
    assert vide == {
        "parMois": False,
        "livreursInscrits": 0,
        "livreursSuspendus": 0,
        "livreursActifs": 0,
        "tourneesTerminees": 0,
        "colisLivres": 0,
        "clientsAbsents": 0,
        "signalementsRecus": 0,
        "signalementsValides": 0,
        "signalementsContredits": 0,
        "ecartFin": {
            "tourneesComparees": 0,
            "medianMin": None,
            "medianParArretMin": None,
        },
    }

    comptes = [inscrire() for _ in range(4)]
    a, b, c, _ = (identifiant(client, compte) for compte in comptes)
    ajouter_tournee(session, a, ["LIVRE", "LIVRE"], ecart=10)
    ajouter_tournee(session, a, ["LIVRE", "CLIENT_ABSENT"], il_y_a=2, ecart=20)
    # Oubliée jusqu'au lendemain.
    ajouter_tournee(session, b, ["LIVRE"], il_y_a=3, ecart=900)
    # Jamais calculée, téléphone mal à l'heure : comptées, mais pas comparées.
    ajouter_tournee(session, b, ["LIVRE"], il_y_a=4)
    ajouter_tournee(session, b, ["LIVRE"], il_y_a=5, ecart=-70)
    # Pas terminées : compte fermé en pleine tournée, ou encore en cours.
    ajouter_tournee(session, b, ["LIVRE", "A_LIVRER"], il_y_a=6, ecart=10)
    ajouter_tournee(session, b, ["LIVRE", "A_LIVRER"], archivee=False)
    ajouter_tournee(session, c, ["LIVRE"] * 4, il_y_a=60, ecart=0)
    signaler(session, c, route, "LEVE", il_y_a=50)
    signaler(session, a, route, "VALIDE", il_y_a=1)
    signaler(session, a, route, "CONTREDIT", il_y_a=1)
    signaler(session, a, route, il_y_a=1)
    chemin = f"/administration/livreurs/{c}/suspension"
    client.put(chemin, headers=admin, json={"motif": "Faux"})
    client.post("/moi/fermeture", headers=comptes[3], json={"motDePasse": "mot-de-passe"})

    attendu = {
        "parMois": False,
        "livreursInscrits": 3,
        "livreursSuspendus": 1,
        "livreursActifs": 2,
        "tourneesTerminees": 5,
        "colisLivres": 6,
        "clientsAbsents": 1,
        "signalementsRecus": 3,
        "signalementsValides": 1,
        "signalementsContredits": 1,
        "ecartFin": {
            "tourneesComparees": 3,
            "medianMin": 20,
            "medianParArretMin": 10,
        },
    }
    trente, jours = lire("TRENTE_JOURS")
    assert trente == attendu
    assert jours[-1]["debut"] == f"{MAINTENANT:%Y-%m-%d}"
    # Un point par jour, sans trou, dont la somme redonne les totaux.
    assert [jour["colisLivres"] for jour in jours[-7:]] == [1, 0, 1, 1, 1, 2, 0]
    assert sum(jour["colisLivres"] for jour in jours) == trente["colisLivres"]
    assert sum(jour["tourneesTerminees"] for jour in jours) == 5
    assert jours[-2]["signalementsRecus"] == 3
    assert len(lire("SEPT_JOURS")[1]) == 7

    tout, mois = lire("TOUT")
    assert (tout["livreursActifs"], tout["tourneesTerminees"]) == (3, 6)
    assert (tout["signalementsRecus"], tout["signalementsValides"]) == (4, 2)
    assert tout["ecartFin"]["medianMin"] == 15
    assert tout["parMois"] is True
    assert mois[0]["debut"] == f"{MAINTENANT - timedelta(days=60):%Y-%m-01}"
    assert mois[0]["colisLivres"] == 4
    assert sum(m["signalementsRecus"] for m in mois) == 4
    annee = lire("DOUZE_MOIS")[1]
    assert (len(annee), annee[-1]) == (12, mois[-1])
    chemin = "/administration/statistiques?periode=HIER"
    assert client.get(chemin, headers=admin).status_code == 422


def test_changer_le_mot_de_passe_deconnecte(
    client: TestClient, session: Session, admin: dict[str, str]
) -> None:
    assert creer(session, motDePasse="un-autre-mot", email="ADMIN@exemple.tg") is False
    assert session.scalars(select(Administrateur)).one().nom == "Ama"
    assert client.get("/administration/moi", headers=admin).status_code == 401
    assert client.post("/administration/connexion", json=COMPTE).status_code == 401
    corps = COMPTE | {"motDePasse": "un-autre-mot"}
    assert client.post("/administration/connexion", json=corps).status_code == 200


@pytest.mark.parametrize(
    ("email", "mots_de_passe", "message"),
    [
        ("ama@exemple.tg", ["mot-de-passe", "different"], "sont différents"),
        ("ama@exemple.tg", ["court", "court"], "au moins 8 caractère"),
        ("ama", ["mot-de-passe"] * 2, "adresse email n'est pas valide"),
    ],
)
def test_commande_refusee(
    monkeypatch: pytest.MonkeyPatch, email: str, mots_de_passe: list[str], message: str
) -> None:
    saisies = iter(["Ama", email])
    secrets = iter(mots_de_passe)
    monkeypatch.setattr("builtins.input", lambda _: next(saisies))
    monkeypatch.setattr(commande, "getpass", lambda _: next(secrets))
    # La base ne doit pas être touchée.
    monkeypatch.setattr(commande, "obtenir_moteur", lambda: pytest.fail("base ouverte"))
    with pytest.raises(SystemExit) as arret:
        commande.main()
    assert message in str(arret.value)
    assert mots_de_passe[0] not in str(arret.value)
