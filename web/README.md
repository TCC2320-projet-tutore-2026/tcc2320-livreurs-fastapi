# Web

Prérequis : Node.js 24 et pnpm.

Première fois :

```powershell
pnpm install
```

Démarrer :

```powershell
pnpm dev
```

La page est sur http://localhost:5173. L'API doit tourner sur http://127.0.0.1:8000 (voir `api/README.md`), avec un premier compte administrateur.

Pour une API à une autre adresse, créer `web/.env.local` avec `VITE_API_URL=...`.

Vérifier :

```powershell
pnpm lint
pnpm test
pnpm build
```
