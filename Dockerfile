# Un seul service pour l'hébergement : l'API et la carte (Valhalla) dans le même conteneur.
# Sur un PC, rien ne change : docker-compose.yml pour Valhalla, fastapi dev pour l'API.

FROM ghcr.io/valhalla/valhalla-scripted:3.9.3 AS carte
ENV serve_tiles=False build_time_zones=False server_threads=1
COPY valhalla/reglages.json /custom_files/valhalla.json
ADD https://download.geofabrik.de/africa/togo-latest.osm.pbf /custom_files/togo-latest.osm.pbf
# Valhalla n'écoute que dans le conteneur : seule l'API est visible d'internet.
RUN /valhalla/scripts/docker-entrypoint.sh build_tiles \
    && mkdir /carte \
    && mv /custom_files/valhalla_tiles.tar /carte/ \
    && sed -e 's#/custom_files/#/carte/#g' -e 's#tcp://\*:8002#tcp://127.0.0.1:8002#' \
        /custom_files/valhalla.json > /carte/valhalla.json \
    && grep -q 'tcp://127.0.0.1:8002' /carte/valhalla.json

FROM ghcr.io/valhalla/valhalla-scripted:3.9.3
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3-venv \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /venv
ENV PATH="/venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /api
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=carte /carte /carte
COPY api/ .
COPY demarrer.sh /demarrer.sh
RUN python -m compileall -q .
USER nobody
ENTRYPOINT ["bash", "/demarrer.sh"]
CMD []
