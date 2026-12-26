from collections import Counter
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demonstration import (
    DEGRADEES,
    EMBOUTEILLEES,
    PRESQUE_VALIDEE,
    REPAREES,
    RUES,
    remplir,
)
from app.enumerations import EtatRoute, StatutSignalement, StatutTournee
from app.modeles import LieuRepere, Livreur, Route, Signalement, Tournee
from app.statistiques import Periode, calculer_statistiques
from app.validation import compter_les_contredits


@pytest.mark.parametrize(
    "maintenant",
    [
        # Un samedi à minuit passé, puis un lundi à l'heure de pointe.
        datetime(2026, 12, 26, 0, 5, tzinfo=UTC),
        datetime(2026, 12, 28, 7, 30, tzinfo=UTC),
    ],
)
def test_donnees_de_demonstration(session: Session, maintenant: datetime) -> None:
    for i, rue in enumerate(RUES):
        longitude, latitude = rue.longitude, rue.latitude
        trace = [[[longitude, latitude], [longitude + 0.001, latitude]]]
        session.add(
            Route(
                identifiant_externe=f"{i}/1",
                nom_voie=rue.nom,
                trace_geo_json={"type": "MultiLineString", "coordinates": trace},
            )
        )
    session.add_all(
        LieuRepere(
            identifiant_externe=str(i),
            nom=f"Lieu {i}",
            nom_recherche=f"lieu {i}",
            categorie="Commerce",
            latitude=6.13 + i / 1000,
            longitude=1.22,
        )
        for i in range(20)
    )
    session.flush()
    remplir(session, maintenant)

    routes = session.scalars(select(Route).order_by(Route.identifiant_externe)).all()
    par_rue = {RUES[int(r.identifiant_externe.split("/")[0])]: r for r in routes}
    degradees = {rue for rue, r in par_rue.items() if r.etat == EtatRoute.DEGRADEE}
    assert degradees == set(DEGRADEES)
    assert {rue for rue, route in par_rue.items() if route.plages} == set(EMBOUTEILLEES)
    assert sum(r.interdite_moto for r in routes) == 1
    assert sum(r.interdite_voiture for r in routes) == 1

    def statuts(rue: object) -> Counter[StatutSignalement]:
        route = par_rue[rue]  # type: ignore[index]
        return Counter(
            session.scalars(
                select(Signalement.statut).where(Signalement.route_id == route.id)
            )
        )

    assert statuts(PRESQUE_VALIDEE) == {StatutSignalement.EN_ATTENTE: 2}
    assert statuts(REPAREES[0])[StatutSignalement.LEVE] == 3
    contredit, *autres = compter_les_contredits(session)
    assert (contredit[0].nom, contredit[1]) == ("Edem Adjavon", 3)
    assert [livreur.nom for livreur, _, _ in autres] == ["Selom Tetteh"]

    kossi = session.scalars(select(Livreur).where(Livreur.nom == "Kossi Mensah")).one()
    siennes = session.scalars(select(Tournee).where(Tournee.livreur_id == kossi.id)).all()
    ouvertes = [t for t in siennes if t.statut != StatutTournee.ARCHIVEE]
    assert len(ouvertes) == 1 and len(ouvertes[0].points) == 7
    assert len(siennes) > 5
    # Le téléphone lit chaque étape comme celle d'un vrai calcul.
    for passee in siennes:
        if passee.itineraire is not None:
            etapes = passee.itineraire.trace_geo_json["features"]
            assert [e["properties"]["pointId"] for e in etapes] == [
                str(p.id) for p in sorted(passee.points, key=lambda p: p.rang_passage or 0)
            ]
            assert all(
                {"distanceKm", "dureeMin", "embouteillage"} < e["properties"].keys()
                for e in etapes
            )

    statistiques = calculer_statistiques(session, Periode.TOUT)
    assert statistiques.livreurs_suspendus == 1
    assert statistiques.ecart_fin.tournees_comparees == statistiques.tournees_terminees
