from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.base import SessionBase
from app.erreurs import ReponseErreur

routeur = APIRouter(tags=["Santé"])


class Sante(BaseModel):
    api: str = "ok"
    base: str = "ok"


@routeur.get("/sante", responses={503: {"model": ReponseErreur}})
def verifier_sante(session: SessionBase) -> Sante:
    """Vérifie que l'API répond et qu'elle joint la base de données."""
    session.execute(text("SELECT 1"))
    return Sante()
