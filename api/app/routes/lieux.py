from typing import Annotated

from fastapi import APIRouter, Query

from app.base import SessionBase
from app.erreurs import reponses_erreur
from app.lieux import chercher_lieux
from app.schemas import Schema
from app.securite import LivreurConnecte

routeur = APIRouter(tags=["Lieux repères"])


class Lieu(Schema):
    nom: str
    categorie: str
    latitude: float
    longitude: float


@routeur.get("/lieux", responses=reponses_erreur(401, 403))
def chercher_un_lieu(
    _: LivreurConnecte,
    session: SessionBase,
    recherche: Annotated[str, Query(min_length=2, max_length=100)],
) -> list[Lieu]:
    """Dix lieux au plus, du plus au moins ressemblant : « Deckon » trouve « Dékon »."""
    return [Lieu.model_validate(lieu) for lieu in chercher_lieux(session, recherche)]
