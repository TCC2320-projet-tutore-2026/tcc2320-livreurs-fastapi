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
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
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
