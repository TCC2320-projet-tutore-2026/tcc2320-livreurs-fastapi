from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.lieux import RESULTATS_MAX, normaliser
from app.modeles import LieuRepere

# Vrais noms de la carte de Lomé.
NOMS = [
    "Agence de déplacement et de gestion de déchets",
    "Arrêt Dékon",
    "Arrêt Fin pavé Adidoadin",
    "Dékon",
    "Adidogomé",
    "Bè-Kpota",
    "Ecobank",
    "GT Bank",
    "Hédzranawoé",
    "Hôpital de Bè",
    "Kodjoviakopé",
    "Marché Hédzranawoé",
    "Tokoin-Hôpital",
]


@pytest.fixture
def chercher(
    client: TestClient, session: Session, inscrire: Callable[..., dict[str, str]]
) -> Callable[[str], list[str]]:
    for numero, nom in enumerate(NOMS):
        session.add(
            LieuRepere(
                identifiant_externe=f"node/{numero}",
                nom=nom,
                nom_recherche=normaliser(nom),
                categorie="lieu",
                latitude=6.13,
                longitude=1.22,
            )
        )
    session.commit()
    acces = inscrire()

    def _chercher(texte: str) -> list[str]:
        reponse = client.get("/lieux", params={"recherche": texte}, headers=acces)
        assert reponse.status_code == 200
        return [lieu["nom"] for lieu in reponse.json()]

    return _chercher


@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("Bè-Kpota", "be kpota"),
        ("  CHU   Sylvanus ", "chu sylvanus"),
        ("Marché d’Akodésséwa", "marche d akodessewa"),
        ("Œuvres", "oeuvres"),
        ("Agɔɛ", "agoe"),
        ("100%_!", "100"),
        ("--", ""),
    ],
)
def test_normaliser(texte: str, attendu: str) -> None:
    assert normaliser(texte) == attendu


@pytest.mark.parametrize(
    "texte, premier",
    [
        ("Dékon", "Dékon"),
        ("Deckon", "Dékon"),
        ("deko", "Dékon"),
        ("adido", "Adidogomé"),
        ("hedranawoe", "Hédzranawoé"),
        ("hopital tokoin", "Tokoin-Hôpital"),
        ("tokouin hopital", "Tokoin-Hôpital"),
        ("eco bank", "Ecobank"),
        ("be kpota", "Bè-Kpota"),
        ("kodjoviacope", "Kodjoviakopé"),
        ("marche hedzranawoe", "Marché Hédzranawoé"),
    ],
)
def test_recherche(
    chercher: Callable[[str], list[str]], texte: str, premier: str
) -> None:
    assert chercher(texte)[0] == premier


@pytest.mark.parametrize("texte", ["xyzqwv", "--", "%%", "'; DROP TABLE lieu_repere"])
def test_recherche_sans_resultat(
    chercher: Callable[[str], list[str]], texte: str
) -> None:
    assert chercher(texte) == []


def test_resultats_limites(
    client: TestClient, session: Session, inscrire: Callable[..., dict[str, str]]
) -> None:
    session.add_all(
        LieuRepere(
            identifiant_externe=f"node/{numero}",
            nom="Ecobank",
            nom_recherche="ecobank",
            categorie="banque",
            latitude=6.13,
            longitude=1.22,
        )
        for numero in range(RESULTATS_MAX + 5)
    )
    session.commit()
    reponse = client.get("/lieux", params={"recherche": "ecobank"}, headers=inscrire())
    assert len(reponse.json()) == RESULTATS_MAX
    assert reponse.json()[0] == {
        "nom": "Ecobank",
        "categorie": "banque",
        "latitude": 6.13,
        "longitude": 1.22,
    }


@pytest.mark.parametrize("params", [{}, {"recherche": "a"}, {"recherche": "a" * 101}])
def test_recherche_invalide(
    client: TestClient,
    inscrire: Callable[..., dict[str, str]],
    params: dict[str, str],
) -> None:
    reponse = client.get("/lieux", params=params, headers=inscrire())
    assert reponse.status_code == 422
    assert list(reponse.json()["champs"]) == ["recherche"]
