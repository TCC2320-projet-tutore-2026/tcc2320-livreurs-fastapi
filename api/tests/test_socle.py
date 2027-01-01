from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.base import SessionBase, creer_moteur, obtenir_moteur, obtenir_session
from app.configuration import Configuration
from app.erreurs import ErreurApi
from main import app


class Exemple(BaseModel):
    nom: str = Field(min_length=2)
    secret: str = Field(max_length=5)
    pair: int = 0

    @field_validator("pair")
    @classmethod
    def verifier_pair(cls, valeur: int) -> int:
        if valeur % 2:
            raise ValueError("Le nombre doit être pair.")
        return valeur


@pytest.fixture
def routes_exemple() -> Iterator[None]:
    """Ajoute à l'API des routes qui échouent, le temps d'un test."""
    routeur = APIRouter()

    @routeur.post("/exemple")
    def exemple(donnees: Exemple) -> None: ...

    @routeur.get("/exemple/prevue")
    def prevue() -> None:
        raise ErreurApi(409, "deja_pris", "Déjà pris.")

    @routeur.get("/exemple/imprevue")
    def imprevue() -> None:
        raise RuntimeError("détail secret")

    @routeur.get("/exemple/base")
    def base(session: SessionBase) -> None:
        livreur = {"nom": "Kossi", "email": "kossi@exemple.tg", "hachage": "x"}
        requete = text(
            "INSERT INTO livreur (id, nom, email, mot_de_passe_hache, engin,"
            " statut_compte, consentement_gps)"
            " VALUES (:id, :nom, :email, :hachage, 'MOTO', 'ACTIF', false)"
        )
        for _ in range(2):
            session.execute(requete, {"id": uuid4(), **livreur})

    routes = list(app.router.routes)
    app.include_router(routeur)
    yield
    app.router.routes[:] = routes


def test_les_tests_utilisent_la_base_de_test(session: Session) -> None:
    nom = session.scalar(text("SELECT current_database()"))
    assert nom is not None and nom.endswith("_test")


def test_sante(client: TestClient) -> None:
    reponse = client.get("/sante")
    assert reponse.status_code == 200
    assert reponse.json() == {"api": "ok", "base": "ok"}


def test_sante_base_eteinte(client: TestClient) -> None:
    def session_sans_base() -> Iterator[Session]:
        adresse = "postgresql+psycopg://x:mdp-secret@127.0.0.1:1/absente"
        with Session(creer_moteur(adresse)) as session:
            yield session

    app.dependency_overrides[obtenir_session] = session_sans_base
    reponse = client.get("/sante")
    assert reponse.status_code == 503
    assert reponse.json()["code"] == "base_indisponible"
    assert "mdp-secret" not in reponse.text


def test_route_inconnue(client: TestClient) -> None:
    reponse = client.get("/nulle-part")
    assert reponse.status_code == 404
    assert reponse.json() == {
        "code": "introuvable",
        "message": "Cette ressource n'existe pas.",
        "champs": {},
    }


def test_methode_refusee(client: TestClient) -> None:
    reponse = client.post("/sante")
    assert reponse.status_code == 405
    assert reponse.json()["code"] == "methode_refusee"
    assert reponse.headers["allow"] == "GET"


def test_donnees_invalides(client: TestClient, routes_exemple: None) -> None:
    corps = {"nom": "a", "secret": "mot-de-passe", "pair": 3}
    reponse = client.post("/exemple", json=corps)
    assert reponse.status_code == 422
    assert reponse.json()["code"] == "donnees_invalides"
    assert reponse.json()["champs"] == {
        "nom": "Ce champ doit contenir au moins 2 caractère(s).",
        "secret": "Ce champ doit contenir au plus 5 caractère(s).",
        "pair": "Le nombre doit être pair.",
    }
    assert "mot-de-passe" not in reponse.text


def test_champ_manquant_et_json_invalide(
    client: TestClient, routes_exemple: None
) -> None:
    reponse = client.post("/exemple", json={"nom": "abc"})
    assert reponse.json()["champs"] == {"secret": "Ce champ est obligatoire."}
    reponse = client.post("/exemple", content="{", headers={"content-type": "application/json"})
    assert reponse.status_code == 422
    assert reponse.json()["champs"] == {
        "corps": "Le contenu envoyé n'est pas du JSON valide."
    }


def test_erreurs_prevue_et_imprevue(client: TestClient, routes_exemple: None) -> None:
    reponse = client.get("/exemple/prevue")
    assert reponse.status_code == 409
    assert reponse.json() == {"code": "deja_pris", "message": "Déjà pris.", "champs": {}}
    reponse = client.get("/exemple/imprevue")
    assert reponse.status_code == 500
    assert reponse.json()["code"] == "erreur_interne"
    assert "secret" not in reponse.text


def test_une_erreur_de_la_base_ne_montre_pas_les_valeurs(
    client: TestClient, routes_exemple: None, caplog: pytest.LogCaptureFixture
) -> None:
    reponse = client.get("/exemple/base")
    assert reponse.status_code == 500
    assert reponse.json()["code"] == "erreur_interne"
    assert "UniqueViolation" in caplog.text
    assert "test_socle.py" in caplog.text
    assert "kossi@exemple.tg" not in caplog.text


def test_configuration_absente_ne_montre_rien(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.setenv("TEST_DATABASE_URL", "mdp-secret")
    with pytest.raises(ValidationError) as erreur:
        Configuration(_env_file=None)
    assert "database_url" in str(erreur.value)
    assert "mdp-secret" not in str(erreur.value)


@pytest.fixture
def table_temporaire(base_migree: None) -> Iterator[str]:
    yield "essai_annulation"
    with obtenir_moteur().begin() as connexion:
        connexion.execute(text("DROP TABLE IF EXISTS essai_annulation"))


def test_un_commit_ne_sort_pas_du_test(session: Session, table_temporaire: str) -> None:
    session.execute(text(f"CREATE TABLE {table_temporaire} (id int)"))
    session.commit()
    with obtenir_moteur().connect() as autre:
        assert autre.scalar(text(f"SELECT to_regclass('{table_temporaire}')")) is None


def test_migrations_dans_les_deux_sens(base_migree: None, alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    # Échoue si un modèle a changé sans sa migration.
    command.check(alembic_config)


# Une base de la toute première version, avec de quoi vérifier que rien ne se perd.
PREMIERE_VERSION = "b89e2d3d04fb"
BASE_REMPLIE = """
INSERT INTO livreur (id, nom, email, mot_de_passe_hache, engin, statut_compte,
                     consentement_gps)
SELECT md5('l' || i)::uuid, 'Livreur ' || i, i || '@exemple.tg', 'x', 'MOTO', 'ACTIF', false
FROM generate_series(1, 5) i;
INSERT INTO route (id, identifiant_externe, trace_geo_json, etat, interdite_moto,
                   interdite_voiture)
SELECT md5('r' || i)::uuid, i || '/1', '{}', 'DEGRADEE', false, false
FROM generate_series(1, 5) i;
INSERT INTO plage_embouteillage (id, route_id, jour, heure_debut, heure_fin)
SELECT md5('e' || i)::uuid, md5('r' || i)::uuid, 'LUNDI', '08:00', '09:00'
FROM generate_series(1, 5) i;
INSERT INTO signalement (id, livreur_id, route_id, type, engin_concerne, latitude,
                         longitude, horodatage, statut)
SELECT md5(l || 's' || r || s)::uuid, md5('l' || l)::uuid, md5('r' || r)::uuid,
       'ROUTE_PRATICABLE', 'MOTO', 6.13, 1.22, timestamptz '2026-01-01' + r * interval '1 day',
       s
FROM generate_series(1, 5) l, generate_series(1, 5) r,
     unnest(ARRAY['EN_ATTENTE', 'VALIDE', 'LEVE', 'CONTREDIT']) s;
INSERT INTO tournee (id, livreur_id, date_creation, date_fin, statut, engin,
                     distance_parcourue_km)
SELECT md5(l || 't' || t)::uuid, md5('l' || l)::uuid, timestamptz '2026-01-01',
       timestamptz '2026-01-02', 'ARCHIVEE', 'MOTO', t
FROM generate_series(1, 5) l, generate_series(1, 4) t;
INSERT INTO point_livraison (id, tournee_id, libelle_repere, latitude, longitude, priorite,
                             rang_passage, statut)
SELECT md5(t.id::text || i)::uuid, t.id, 'Lieu ' || i, 6.13, 1.22, 'URGENT', i, 'LIVRE'
FROM tournee t, generate_series(1, 3) i;
INSERT INTO itineraire (id, tournee_id, trace_geo_json, distance_km, duree_min)
SELECT id, id, '{}', 3, 20 FROM tournee;
UPDATE parametres SET seuil_validation = 4;
"""


def _contenu(tables: dict[str, list[str]] | None = None) -> dict[str, list[dict]]:
    """Toutes les lignes, avec les seules colonnes de `tables` si elles sont données."""
    noms = (
        "livreur route plage_embouteillage signalement tournee point_livraison"
        " itineraire parametres"
    ).split()
    with obtenir_moteur().connect() as connexion:
        return {
            nom: [
                dict(ligne)
                for ligne in connexion.execute(
                    text(
                        f"SELECT {', '.join(tables[nom]) if tables else '*'}"
                        f" FROM {nom} ORDER BY id"
                    )
                ).mappings()
            ]
            for nom in noms
        }


def test_une_mise_a_jour_ne_perd_rien(base_migree: None, alembic_config: Config) -> None:
    """Exigence du cahier des charges : aucune évolution n'efface la mémoire."""
    try:
        command.downgrade(alembic_config, "base")
        command.upgrade(alembic_config, PREMIERE_VERSION)
        with obtenir_moteur().begin() as connexion:
            connexion.execute(text(BASE_REMPLIE))
        avant = _contenu()
        assert {nom: len(lignes) for nom, lignes in avant.items()} == {
            "livreur": 5,
            "route": 5,
            "plage_embouteillage": 5,
            "signalement": 100,
            "tournee": 20,
            "point_livraison": 60,
            "itineraire": 20,
            "parametres": 1,
        }
        command.upgrade(alembic_config, "head")
        assert _contenu({nom: list(lignes[0]) for nom, lignes in avant.items()}) == avant
    finally:
        command.downgrade(alembic_config, "base")
        command.upgrade(alembic_config, "head")


@pytest.mark.parametrize("debut", ["postgres", "postgresql", "postgresql+psycopg"])
def test_adresse_de_la_base_chez_un_hebergeur(debut: str) -> None:
    """Render donne une adresse sans le nom du pilote."""
    lue = Configuration(database_url=f"{debut}://u:m%40p@hote/base").database_url
    assert lue == "postgresql+psycopg://u:m%40p@hote/base"
