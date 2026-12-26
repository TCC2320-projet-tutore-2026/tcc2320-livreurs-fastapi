# API

Prérequis : Python 3.14.

Première fois :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Démarrer :

```powershell
.venv\Scripts\Activate.ps1
fastapi dev main.py
```

L'API tourne sur http://127.0.0.1:8000 et sa documentation sur http://127.0.0.1:8000/docs.
