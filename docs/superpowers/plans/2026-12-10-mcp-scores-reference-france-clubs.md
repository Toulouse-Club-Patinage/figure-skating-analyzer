# MCP — scores de référence France Clubs — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permettre à Claude, via le MCP SkateLab, de parcourir compétitions → catégories → scores et de calculer les scores de référence France Clubs (moyenne et médiane par catégorie × division).

**Architecture:** Deux routes nouvelles (`GET /api/competitions/{id}/categories`, `GET /api/stats/france-clubs-reference`) et un filtre `category` sur `GET /api/scores/`. Le calcul vit dans un service pur `services/france_clubs_reference.py`. Trois outils MCP nouveaux appellent ces routes en in-process (`loopback.api_get`), avec les droits des routes.

**Tech Stack:** Python 3, Litestar, SQLAlchemy async, SDK `mcp` 2.x, pytest-asyncio.

**Spec:** `docs/superpowers/specs/2026-12-10-mcp-scores-reference-france-clubs-design.md`

## Global Constraints

- Tous les textes visibles (docstrings d'outils, messages d'erreur) en français.
- Les outils MCP n'appellent que des routes listées dans `ALLOWED_PATHS` (`app/mcp/loopback.py`) ; ils sont `READ_ONLY`.
- Le calcul de référence est refusé au rôle `skater` (`reject_skater_role`), comme `/api/stats/benchmarks`.
- Segment retenu : `"FS"` (programme libre) uniquement ; `total_score` non nul.
- Divisions (décision de Julien, 2026-12-10) : D1 = compétitions `"tdf"`, niveau `"National"` ; D2 = compétitions `"tf"`, niveau `"Fédéral"`, **plus** les `R1` d'âge `"Minime"` des compétitions `"cr"` ; D3 = compétitions `"cr"`, niveaux `R1` (sauf Minime), `R2`, `R3 A`, `R3 B`, `R3 C`. Toute autre combinaison est ignorée.
- Date limite `until` par défaut : 31 décembre de la première année de la saison (`"2026-2027"` → `2026-12-31`), appliquée aux trois divisions ; date d'un score = `Score.event_date`, sinon `Competition.date`.
- Clé de catégorie : `_build_median_key(category, age_group, gender)` de `services/team_scoring.py` (« Minimes dames », « Couples juniors »…).
- Tests backend : `backend/.venv/bin/pytest -p no:cacheprovider` (le sandbox bb ne permet pas `uv run`).

## Review Focus

- Saison sans aucune donnée correspondante → réponse vide (`categories: []`), pas d'erreur 500. Test en tâche 2.
- Score à la date limite exacte (`event_date == until`) → inclus. Test en tâche 2.
- Catégorie d'une division reconnue mais sans clé (âge manquant) → listée dans `excluded`, pas dans une case. Test en tâche 2.
- Compte skater qui appelle `list_category_scores` sur une compétition où il n'a pas de patineur → seulement ses lignes (donc vide), comme la route. Test en tâche 3.
- Nom de catégorie passé avec une casse ou des espaces différents → correspondance exacte attendue ; la doc de l'outil dit de copier le nom renvoyé par `list_competition_categories`. Test en tâche 1 (catégorie inconnue → liste vide).

---

### Task 1: Routes de données brutes (catégories d'une compétition, filtre `category` sur les scores)

**Files:**
- Modify: `backend/app/routes/competitions.py` (nouveau handler + enregistrement dans le Router)
- Modify: `backend/app/routes/scores.py` (`list_scores` : paramètre `category`)
- Test: `backend/tests/test_competition_categories.py` (nouveau)

**Interfaces:**
- Produces: `GET /api/competitions/{competition_id}/categories` → `list[dict]` triée par `category`, chaque élément `{"category": str, "skating_level": str|None, "age_group": str|None, "gender": str|None, "segments": list[str] (triés), "skater_count": int}` ; 403 si compétition non visible (`visible_competition_ids`), 404 si absente.
- Produces: `GET /api/scores/?competition_id=&category=&segment=` — `category` en égalité exacte sur `Score.category`.

- [ ] **Step 1: Tests qui échouent**

`test_categories_grouped` : compétition avec 3 scores — (A, cat « R1 Minime Femme », FS), (A, même cat, SP), (B, même cat, FS) et 1 score « Fédéral Novice Homme » FS. Admin → 2 éléments ; le premier (tri alphabétique) a `segments == ["FS", "SP"]`, `skater_count == 2`, `skating_level == "R1"`.
`test_categories_unknown_competition` : id 9999 → 404.
`test_categories_skater_forbidden` : compte skater sans patineur dans la compétition → 403.
`test_scores_category_filter` : `/api/scores/?competition_id=X&category=R1 Minime Femme&segment=FS` → 2 lignes ; `category=Inconnue` → `[]`.

- [ ] **Step 2:** `backend/.venv/bin/pytest -p no:cacheprovider tests/test_competition_categories.py -v` → FAIL (404 sur la route).
- [ ] **Step 3:** Implémenter le handler `list_competition_categories(competition_id: int, request: Request, session: AsyncSession) -> list[dict]` (une requête sur `Score` filtrée par compétition, regroupement en Python) et le filtre `category: Optional[str] = None` dans `list_scores`.
- [ ] **Step 4:** Relancer → PASS, plus `tests/test_scores_scoping.py` → PASS.
- [ ] **Step 5:** Commit `feat(api): catégories d'une compétition et filtre category sur les scores`.

### Task 2: Calcul des scores de référence France Clubs

**Files:**
- Create: `backend/app/services/france_clubs_reference.py`
- Modify: `backend/app/routes/stats.py` (handler + Router)
- Test: `backend/tests/test_france_clubs_reference.py` (nouveau)

**Interfaces:**
- Produces: `division_for(competition_type: str | None, skating_level: str | None, age_group: str | None) -> str | None` appliquant la règle des Global Constraints ; `REGIONAL_LEVELS = ("R1", "R2", "R3 A", "R3 B", "R3 C")`.
- Produces: `RULES_DESCRIPTION: dict[str, str]` (texte français par division, renvoyé dans `rules`).
- Produces: `default_until(season: str) -> date` (`"2026-2027"` → `date(2026, 12, 31)` ; `ValueError` si format invalide).
- Produces: `async def compute_reference_scores(session: AsyncSession, season: str, until: date) -> dict` renvoyant :
  ```
  {"season", "until", "rules": RULES_DESCRIPTION,
   "categories": [{"key", "division", "count", "mean", "median", "min", "max",
                   "current_value", "competitions": [{"id", "name", "date", "count"}]}],
   "excluded": [{"category", "competition_id", "count", "reason"}]}
  ```
  `categories` triée par ordre de `DEFAULT_MEDIANS` puis division ; `mean`/`median` arrondis à 2 décimales ; `current_value` = valeur dans `AppSettings.default_team_medians` sinon `DEFAULT_MEDIANS` (None si absente).
- Produces: `GET /api/stats/france-clubs-reference?season=…&until=YYYY-MM-DD` (`until` facultatif ; 400 si `season` mal formée).

- [ ] **Step 1: Tests qui échouent** (service appelé directement avec `db_session`, plus un test de route)

Jeu : saison `2026-2027`. Compétition TDF (`competition_type="tdf"`, date 2026-11-15) : FS National Minime Femme 40.0, 50.0, 60.0, plus un SP National Minime Femme 30.0 (ignoré). Compétition TF 2026-12-31 : FS Fédéral Novice Homme 30.0. Compétition TF 2027-01-20 : FS Fédéral Novice Homme 99.0 (hors date). Compétition CR 2026-10-01 : FS R1 Benjamin Femme 20.0, FS R2 Benjamin Femme 24.0, FS R3 A Benjamin Femme 28.0 ; FS R1 Minime Femme 35.0 ; FS R1 Senior Femme dans la compétition TF 2026-12-31, 70.0 (ignoré : régional hors compétition `cr`) ; FS « R2 Femme » (`skating_level="R2"`, `age_group=None`) 10.0 ; FS « Adulte Bronze Femme » (`skating_level="Adulte Bronze"`) 12.0 (ignoré sans trace : hors règle).

- `test_default_until` : `default_until("2026-2027") == date(2026, 12, 31)` ; `"2026"` → `ValueError`.
- `test_d1_mean_median` : case `("Minimes dames", "D1")` → `count == 3`, `mean == 50.0`, `median == 50.0`, `current_value == 40.03`.
- `test_until_inclusive` : case `("Novices messieurs", "D2")` → `count == 1`, `mean == 30.0`.
- `test_d3_levels` : case `("Benjamins dames", "D3")` → `count == 3`, `mean == 24.0`, `median == 24.0`.
- `test_r1_minime_counts_in_d2` : case `("Minimes dames", "D2")` → `count == 1`, `mean == 35.0` ; aucune case `("Minimes dames", "D3")`.
- `test_division_for` : `("cr", "R1", "Minime") → "D2"`, `("cr", "R1", "Novice") → "D3"`, `("cr", "R3 B", "Poussin") → "D3"`, `("tf", "R1", "Senior") → None`, `("tdf", "Fédéral", "Minime") → None`.
- `test_excluded_without_key` : `excluded` contient une entrée de catégorie « R2 Femme », `reason == "catégorie sans clé France Clubs"`, et aucune pour « Adulte Bronze Femme ».
- `test_empty_season` : saison `2030-2031` → `categories == []`.
- `test_route_rejects_skater` : `skater_token` → 403 ; `reader_token` → 200.

- [ ] **Step 2:** `backend/.venv/bin/pytest -p no:cacheprovider tests/test_france_clubs_reference.py -v` → FAIL (module introuvable).
- [ ] **Step 3:** Implémenter le service (une requête `Score` join `Competition` filtrée sur saison, segment `FS`, `total_score` non nul, `competition_type in ("tdf", "tf", "cr")` ; division déterminée par `division_for` ; ignorer silencieusement les niveaux hors règle, n'ajouter à `excluded` que les scores d'une division reconnue sans clé), puis le handler dans `stats.py`.
- [ ] **Step 4:** Relancer → PASS ; `tests/test_stats_routes.py tests/test_team_scoring.py` → PASS.
- [ ] **Step 5:** Commit `feat(stats): calcul des scores de référence France Clubs`.

### Task 3: Outils MCP

**Files:**
- Modify: `backend/app/mcp/loopback.py` (`ALLOWED_PATHS` : `^/api/competitions/\d+/categories$`, `^/api/scores/$`, `^/api/stats/france-clubs-reference$` — ajouter ce dernier à l'alternance existante)
- Modify: `backend/app/mcp/tools.py`
- Modify: `backend/app/mcp/glossary.md` (section « France Clubs : score de référence » : formule `10 × score / référence`, divisions et règle du Book chap. 4-E-1, moyenne vs médiane)
- Modify: `backend/tests/test_mcp_tools.py` (`EXPECTED_TOOLS` + tests)
- Modify: `CLAUDE.md` (ligne MCP : mention des nouveaux outils, une phrase)

**Interfaces:**
- Consumes: routes des tâches 1 et 2.
- Produces outils :
  - `list_competitions(..., competition_type: str | None = None)` — filtre appliqué sur les lignes renvoyées, avant `_page`.
  - `list_competition_categories(competition_id: int) -> list[dict]` — « Catégories d'une compétition (niveau, âge, sexe, segments, nombre de patineurs). Copier le nom exact pour list_category_scores. »
  - `list_category_scores(competition_id: int, category: str, segment: str | None = None, limit: int = DEFAULT_LIMIT) -> dict` — `_page` avec `drop = _UI_ONLY_KEYS | {"elements", "components"}`.
  - `france_clubs_reference_scores(season: str, until: str | None = None) -> dict` — docstring rappelant la règle, que le Book parle de score moyen, et que les blocs A/B des TDF ne sont pas distingués.
- `get_competition` : docstring corrigée en « Détail d'une compétition (dates, lieu, type). Pour ses catégories : list_competition_categories. »

- [ ] **Step 1: Tests qui échouent**

`EXPECTED_TOOLS` complété des trois noms. Avec la fixture `scored` (ajouter `category="R1 Minime Femme"` aux deux scores) :
- `test_list_competition_categories_tool` : admin → 1 élément, `skater_count == 2`.
- `test_list_category_scores_tool` : admin → `total == 2`, aucune ligne ne contient `elements` ni `pdf_url`.
- `test_list_category_scores_skater_scope` : compte skater sur une 2ᵉ compétition sans son patineur → `total == 0` (la route renvoie ses seules lignes).
- `test_france_clubs_reference_tool` : reader, saison `"2025-2026"` → résultat contient `categories` et `rules`.
- `test_france_clubs_reference_tool_skater` : compte skater → résultat `isError` avec message « Accès refusé ».
- `test_list_competitions_type_filter` : compétition `competition_type="tdf"` + une sans type → `competition_type="tdf"` renvoie `total == 1`.

- [ ] **Step 2:** `backend/.venv/bin/pytest -p no:cacheprovider tests/test_mcp_tools.py tests/test_mcp_loopback.py -v` → FAIL.
- [ ] **Step 3:** Implémenter allowlist, outils, glossaire, ligne CLAUDE.md.
- [ ] **Step 4:** Relancer → PASS, puis la suite complète `backend/.venv/bin/pytest -p no:cacheprovider` → PASS.
- [ ] **Step 5:** Commit `feat(mcp): outils catégories, scores par catégorie et scores de référence France Clubs`.

### Task 4: Contrôle sur données réelles (après déploiement, avec Julien)

- [ ] Via le MCP de prod : `france_clubs_reference_scores(season="2025-2026")` ; comparer `mean` et `median` à `current_value` (valeurs 2025-2026 codées) case par case, et au tableau publié par la CSNPA s'il est récupéré.
- [ ] Conclure : moyenne ou médiane, et si la règle `division_for` / les types de compétition doivent être ajustés. Reporter la conclusion dans le glossaire MCP (commit séparé).
