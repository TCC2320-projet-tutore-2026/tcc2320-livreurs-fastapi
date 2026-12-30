import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.configuration import obtenir_configuration
from app.conservation import entretien
from app.erreurs import ReponseErreur, installer_gestion_erreurs
from app.routes import (
    administrateurs,
    administration,
    comptes,
    lieux,
    mot_de_passe,
    rues,
    sante,
    signalements,
    tournees,
)
from app.v1 import routeur as routeur_v1



class SansParametres(logging.Filter):
    """L'application Flutter met une position dans l'adresse (/v1/lieux, /v1/rues/proches).

    Le journal d'uvicorn garde donc le chemin sans ce qui suit le « ? ».
    """

    def filter(self, ligne: logging.LogRecord) -> bool:
        if isinstance(ligne.args, tuple):
            ligne.args = tuple(
                a.partition("?")[0] if isinstance(a, str) else a for a in ligne.args
            )
        return True


logging.getLogger("uvicorn.access").addFilter(SansParametres())

app = FastAPI(
    title="API d'optimisation des livraisons",
    version="1.0.0",
    lifespan=entretien,
    responses={422: {"model": ReponseErreur, "description": "Données invalides"}},
)
installer_gestion_erreurs(app)
configuration = obtenir_configuration()
# Les livreurs paient leurs données mobiles : un tracé se compresse très bien.
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        adresse.rstrip("/")
        for adresse in (configuration.web_url, configuration.mobile_web_url)
        if adresse
    ],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-App-Version",
    ],
    max_age=3600,
)
app.include_router(sante.routeur)
app.include_router(comptes.routeur)
app.include_router(mot_de_passe.routeur)
app.include_router(tournees.routeur)
app.include_router(lieux.routeur)
app.include_router(rues.routeur)
app.include_router(signalements.routeur)
app.include_router(administrateurs.routeur)
app.include_router(administration.routeur)
app.include_router(routeur_v1)
