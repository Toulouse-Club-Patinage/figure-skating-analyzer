# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Development Environment

Local dev runs on **Docker Compose** with a **Colima VM**. The SQLite database lives inside the backend container — direct DB queries must go through `docker compose exec`.

`npm` and `uv` are NOT on the default shell PATH. Use full paths (`/opt/homebrew/bin/npm`, `/opt/homebrew/bin/uv`) or prepend PATH:
```bash
PATH="/opt/homebrew/bin:$PATH" uv run ...
PATH="/opt/homebrew/bin:$PATH" npm ...
```

## Build & Run Commands

```bash
# Backend
make dev-backend                              # Litestar on :8000
cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Frontend
make dev-frontend                             # Vite on :5173
cd frontend && npm run dev

# Docker
docker compose up --build                     # Full stack (backend :8000, frontend :80)

# Tests (all backend, in-memory SQLite)
make test
cd backend && uv run pytest -v

# Single test file / specific test
cd backend && uv run pytest tests/test_parser.py -v
cd backend && uv run pytest tests/test_parser.py::test_name -v

# Install deps
cd backend && uv pip install -r requirements.txt
cd frontend && npm install

# IMPORTANT: After changing requirements.txt, regenerate the lock file:
cd backend && uv lock
# The Dockerfile uses uv.lock, NOT requirements.txt directly.
```

## Architecture

### Backend (Python — Litestar + SQLAlchemy async + SQLite)

- **Entry point**: `backend/app/main.py` — registers all routers, CORS, static files, lifespan (DB init + job queue)
- **Database**: `backend/app/database.py` — async SQLAlchemy engine, auto-migration via `ALTER TABLE` for new columns, bootstrap seeds admin user + app settings from env vars on first run
- **Config**: `backend/app/config.py` — all env vars (`DATABASE_URL`, `SECRET_KEY`, `GOOGLE_CLIENT_ID`, `ADMIN_EMAIL`, etc.)
- **Auth**: JWT access tokens + HTTP-only refresh cookies. `auth/guards.py` has `auth_guard` (before_request hook), `require_admin`, `reject_skater_role`, `require_skater_access`
- **Roles**: `admin` (full access), `reader` (browse, no manage), `skater` (sees only linked skaters via `UserSkater` join table), `coach` (training/program builder routes, via `require_coach_or_admin`)
- **Job queue**: `services/job_queue.py` — in-process async queue for import/reimport/enrich/poll jobs (`poll` = import + enrich, submitted hourly by the polling loop). Jobs run through `services/job_handlers.py`, which also sends result notifications (admins + `skater` accounts of the skaters concerned, `notify_competition_changes`) for followed competitions (`polling_enabled`)
- **Import pipeline**: URL → `scraper_factory.py` selects scraper → scraper fetches HTML + PDFs → `parser.py` extracts scores → stored in DB. Scrapers in `services/scrapers/` extend `BaseScraper` (ABC)
- **Demande de compte**: formulaire public (`/request-account`) → `services/account_request.py` vérifie la licence contre le cache French Ranking (`services/french_ranking/`, TTL 1h, portage depuis `ligue-app-competitions`) → compte `skater` créé automatiquement + mot de passe temporaire (7 j) par email. Réponse HTTP toujours neutre (pas d'oracle d'énumération). Cas ambigus routés vers validation admin.
- **Sauvegardes** : `services/backup/` — archives `tar.gz` (base SQLite via l'API backup + logos + manifest) dans `BACKUP_DIR`, tick de 60 s lancé par le lifespan (heure/rétention/activation dans `AppSettings.auto_backup_*`, désactivé par défaut), routes `/api/admin/backups`. Restauration in-place par nom de colonne (une archive antérieure à un ajout de colonne reste restaurable ; n'incrémenter `manifest.SCHEMA_VERSION` que pour un changement incompatible). Sauvegarde de sécurité automatique avant réinitialisation et restauration.
- **France Clubs** : `services/france_clubs/` — cœur pur (`rules`, `validator` : 16 règles du Book chap. 4 — un seul niveau régional (R1/R2/R3 confondus) toujours permis en D1, surclassement d'une catégorie au plus, en dur, `optimizer` : flot max-coût en coûts entiers, division prioritaire optionnelle (`priority_division`), `substitutes` : coulissage vers le haut seulement, `estimation`) + couches async (`references` CSNPA/calcul auto via `france_clubs_reference`, `roster`, `settings_store`, `scenarios`). Calcul sans état côté serveur ; seuls les réglages partagés de la saison (`FranceClubsSeason`, `FranceClubsSkaterSetting`) et les scénarios (`FranceClubsScenario`) sont stockés. Routes `/api/france-clubs/{saison}/…` : lecture pour admin/reader/coach (skater refusé), écriture coach/admin. Supprimer un patineur : effacer d'abord ses `FranceClubsSkaterSetting` et `FrenchRankingLinkCandidate` (clés étrangères non appliquées par SQLite, voir `delete_orphan_skaters`).
- **Rapprochement French Ranking** : `services/french_ranking/linking.py` — associe les patineurs du club aux licences French Ranking (au rafraîchissement du cache, dans un `begin_nested`) ; les cas approximatifs deviennent des `FrenchRankingLinkCandidate` validés par un admin (`/api/admin/french-ranking/link-candidates`). `POST /api/admin/french-ranking/link` retélécharge d'abord le classement (`cache.refresh_cache`, 502 si échec) ; `GET /api/admin/french-ranking/status` donne URL, date et nombre de licences (section « Classement national » des paramètres). Le champ `french_ranking` de `GET /api/skaters/{id}` expose le résultat.
- **PDF reports**: `services/report_data.py` + `templates/reports/` (Jinja2 + WeasyPrint)
- **MCP** : `app/mcp/` — serveur MCP OAuth (SDK `mcp` 2.x). `app.main:app` est un dispatcher ASGI (`McpDispatcher`) : `/mcp`, `/authorize`, `/token`, `/register`, `/revoke`, `/.well-known/oauth-*` → app Starlette du SDK ; le reste → `litestar_app`. Les outils appellent les routes en in-process (`loopback.api_get` / `api_post`, listes blanches distinctes) avec un JWT de 60 s : les droits sont ceux des routes. Écriture : seul `import_competitions` (→ `POST /api/competitions/bulk-import`, admin), qui exige en plus le scope `skatelab:import` — retiré au consentement pour tout rôle non admin. `PUBLIC_BASE_URL` = issuer. Outils de scores de référence France Clubs : `list_competition_categories`, `list_category_scores` (segment FS/SP, alias libre/court) et `france_clubs_reference_scores` (refusé au rôle skater). `france_clubs_ideal_team` (→ `GET /api/france-clubs/{saison}/ideal-team`) renvoie l'équipe idéale avec ses remplaçants.

**Models**: Competition, Skater, Score, CategoryResult, User, UserSkater, AllowedDomain, AppSettings, AccountRequest, FrenchRankingEntry, FrenchRankingLinkCandidate, FranceClubsSeason, FranceClubsSkaterSetting, FranceClubsScenario, OAuthClient, OAuthAuthRequest, OAuthToken

**Routes** (all under `/api`): auth, competitions, skaters, scores, dashboard, stats, reports, users, admin, backups, domains, club_config, jobs, me, oauth, france_clubs

### Frontend (React + TypeScript + Vite + Tailwind CSS)

- **API layer**: `src/api/client.ts` — all API calls + types, auto token refresh on 401
- **Auth**: `src/auth/AuthContext.tsx` + `ProtectedRoute.tsx` — React context with JWT flow
- **Routing**: React Router in `App.tsx` — role-based: `skater` role sees limited nav (only their linked skaters), `admin`/`reader` get full nav
- **State**: TanStack Query (react-query) for server state
- **Charts**: Recharts (`ScoreChart`, `PCSRadarChart`, `ElementGOEChart`, `ElementDifficultyChart`)
- **Vite proxy**: `/api` → `http://localhost:8000` in dev

### Design System (Kinetic Lens)

- Tailwind CSS only — no component libraries
- **All UI text in French**
- No borders for sectioning — use surface color layering
- Fonts: Manrope (headlines), Inter (body), Material Symbols Outlined (icons)
- Numeric scores use `font-mono`
- Key colors: `on-surface` (#191c1e), `primary` (#2e6385), `error` (#ba1a1a)

## Testing

Tests use pytest-asyncio with in-memory SQLite. Key fixtures in `conftest.py`: `db_session`, `client` (ASGI test client with monkeypatched DB), `admin_user`/`reader_user`/`skater_user_with_skater`, and corresponding `*_token` fixtures. All tests are async by default (`asyncio_mode = "auto"`).
`mcp_http` : client vers le dispatcher complet ; `oauth_provider` ; helpers dans `tests/mcp_helpers.py`.
