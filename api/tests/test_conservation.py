"""Les lieux et les trajets s'effacent, les chiffres restent."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import conservation
from app.conservation import effacer_les_anciens_lieux
from app.modeles import Itineraire, Livreur, PointLivraison, Tournee
from app.statistiques import Periode, calculer_statistiques
from main import app

Inscrire = Callable[..., dict[str, str]]
MAINTENANT = datetime.now(UTC)


def terminer(session: Session, livreur_id: object, jours: int) -> Tournee:
    """Une tournée de deux colis, finie il y a tant de jours."""
    fin = MAINTENANT - timedelta(days=jours)
    tournee = Tournee(
        livreur_id=livreur_id,
        engin="MOTO",
        statut="ARCHIVEE",
        date_creation=fin - timedelta(hours=1),
        date_fin=fin,
        distance_parcourue_km=7.5,
        points=[
            PointLivraison(
                libelle_repere="Dékon",
                latitude=6.13,
                longitude=1.22,
                rang_passage=rang,
                statut=statut,
            )
            for rang, statut in ((1, "LIVRE"), (2, "CLIENT_ABSENT"))
        ],
        itineraire=Itineraire(
            calcule_le=fin - timedelta(minutes=50),
            distance_km=7,
            duree_min=40,
            trace_geo_json={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[1.22, 6.13], [1.23, 6.14]],
                        },
                        "properties": {"pointId": "x", "dureeMin": 4},
                    }
                ]
                * 2,
            },
        ),
    )
    session.add(tournee)
    session.commit()
    return tournee


def lieux(session: Session, tournee: Tournee) -> set[tuple[object, ...]]:
    session.expire_all()
    return {(p.libelle_repere, p.latitude, p.longitude) for p in tournee.points}


@pytest.fixture
def livreur(session: Session, inscrire: Inscrire) -> tuple[Livreur, dict[str, str]]:
    acces = inscrire()
    return session.scalars(select(Livreur)).one(), acces


def test_les_lieux_s_effacent_apres_douze_mois(
    client: TestClient, session: Session, livreur: tuple[Livreur, dict[str, str]]
) -> None:
    compte, acces = livreur
    ancienne = terminer(session, compte.id, 366)
    recente = terminer(session, compte.id, 364)
    historique = client.get("/tournees", headers=acces).json()
    chiffres = calculer_statistiques(session, Periode.TOUT)

    assert effacer_les_anciens_lieux(session) == 1
    session.commit()

    assert lieux(session, ancienne) == {(None, None, None)}
    assert ancienne.itineraire is not None
    vide = {"type": "Feature", "geometry": None, "properties": {}}
    assert ancienne.itineraire.trace_geo_json == {
        "type": "FeatureCollection",
        "features": [vide, vide],
    }
    assert lieux(session, recente) == {("Dékon", 6.13, 1.22)}
    assert effacer_les_anciens_lieux(session) == 0

    # Ni l'historique ni les statistiques ne bougent.
    assert client.get("/tournees", headers=acces).json() == historique
    assert calculer_statistiques(session, Periode.TOUT) == chiffres
    detail = client.get(f"/tournees/{ancienne.id}", headers=acces).json()
    assert (detail["points"], detail["itineraire"]) == ([], None)
    assert detail["distanceParcourueKm"] == 7.5
    detail = client.get(f"/tournees/{recente.id}", headers=acces).json()
    assert len(detail["points"]) == 2


def test_une_tournee_ouverte_garde_ses_lieux(
    session: Session, livreur: tuple[Livreur, dict[str, str]]
) -> None:
    tournee = Tournee(
        livreur_id=livreur[0].id,
        engin="MOTO",
        date_creation=MAINTENANT - timedelta(days=500),
        points=[PointLivraison(libelle_repere="Dékon", latitude=6.13, longitude=1.22)],
    )
    session.add(tournee)
    session.commit()
    assert effacer_les_anciens_lieux(session) == 0
    assert lieux(session, tournee) == {("Dékon", 6.13, 1.22)}


def test_fermer_un_compte_efface_ses_lieux_et_eux_seuls(
    client: TestClient,
    session: Session,
    inscrire: Inscrire,
    livreur: tuple[Livreur, dict[str, str]],
) -> None:
    compte, acces = livreur
    inscrire()
    autre = session.scalars(select(Livreur.id).where(Livreur.id != compte.id)).one()
    passee = terminer(session, compte.id, 10)
    voisine = terminer(session, autre, 10)
    ouverte = client.post("/tournees", headers=acces).json()["id"]
    point = {"libelleRepere": "Assigamé", "latitude": 6.13, "longitude": 1.22}
    client.post(f"/tournees/{ouverte}/points", headers=acces, json=point)
    chiffres = calculer_statistiques(session, Periode.TOUT)

    corps = {"motDePasse": "mot-de-passe"}
    assert client.post("/moi/fermeture", headers=acces, json=corps).status_code == 204

    assert lieux(session, passee) == {(None, None, None)}
    en_cours = session.scalars(select(Tournee).where(Tournee.id == ouverte)).one()
    assert lieux(session, en_cours) == {(None, None, None)}
    assert lieux(session, voisine) == {("Dékon", 6.13, 1.22)}
    apres = calculer_statistiques(session, Periode.TOUT)
    assert apres.tournees_terminees == chiffres.tournees_terminees == 2
    assert (apres.colis_livres, apres.ecart_fin) == (chiffres.colis_livres, chiffres.ecart_fin)


def test_un_compte_ferme_avant_cette_regle_est_rattrape(
    session: Session, livreur: tuple[Livreur, dict[str, str]]
) -> None:
    compte, _ = livreur
    tournee = terminer(session, compte.id, 10)
    compte.nom = compte.email = compte.mot_de_passe_hache = None
    compte.date_fermeture = MAINTENANT
    session.commit()
    assert effacer_les_anciens_lieux(session) == 1
    assert lieux(session, tournee) == {(None, None, None)}


def test_l_api_fait_le_menage_en_demarrant(monkeypatch: pytest.MonkeyPatch) -> None:
    passages: list[int] = []
    monkeypatch.setattr(conservation, "_passer", lambda: passages.append(1))
    with TestClient(app) as client:
        assert client.get("/sante").status_code in (200, 503)
    assert passages == [1]


def test_une_panne_de_la_base_n_arrete_pas_l_api(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def panne(_: Session) -> int:
        raise OperationalError("UPDATE", {}, Exception("(6.13, 1.22)"))

    monkeypatch.setattr(conservation, "effacer_les_anciens_lieux", panne)
    monkeypatch.setattr(logging.getLogger("uvicorn.error"), "propagate", True)
    conservation._passer()
    assert "OperationalError" in caplog.text
    assert "6.13" not in caplog.text
