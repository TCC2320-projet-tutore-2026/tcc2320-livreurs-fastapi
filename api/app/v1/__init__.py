"""L'API de l'application Flutter (livreur et administration), sous /v1.

Elle a son propre format, mais le même moteur, la même validation et la même base que les
autres routes.
"""

from fastapi import APIRouter

from app.v1 import administration, comptes, rues, tournees

routeur = APIRouter(prefix="/v1")
routeur.include_router(comptes.routeur)
routeur.include_router(rues.routeur)
routeur.include_router(tournees.routeur)
routeur.include_router(administration.routeur)
