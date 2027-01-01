#!/usr/bin/env bash
# Démarrage du conteneur en ligne (voir Dockerfile).
set -o errexit

# Un seul fil de calcul : l'offre gratuite a peu de puissance et de mémoire.
# Son journal est coupé, car il pourrait citer des positions.
(
  while true; do
    valhalla_service /carte/valhalla.json 1 > /dev/null 2>&1 || true
    echo "Valhalla s'est arrêté, nouveau démarrage"
    sleep 2
  done
) &

alembic upgrade head
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-10000}"
