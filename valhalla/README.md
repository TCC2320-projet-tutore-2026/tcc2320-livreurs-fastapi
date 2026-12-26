# Valhalla

Calcule les temps et les chemins, à partir de la carte OpenStreetMap du Togo.

Prérequis : Docker Desktop lancé.

Première fois, depuis la racine du projet, télécharger la carte (60 Mo) **avant** de démarrer :

```powershell
mkdir valhalla\donnees
curl.exe -L -o valhalla\donnees\togo-latest.osm.pbf https://download.geofabrik.de/africa/togo-latest.osm.pbf
```

Démarrer :

```powershell
docker compose up -d
```

La première fois, la construction de la carte prend environ une minute ; ensuite, une seconde. Valhalla est prêt quand http://localhost:8002/status répond.

Arrêter :

```powershell
docker compose down
```

`reglages.json` contient nos réglages ; Valhalla complète le reste avec ses valeurs par défaut.
