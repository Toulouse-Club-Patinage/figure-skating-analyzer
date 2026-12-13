# Module France Clubs — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Onglet Club › France Clubs : références CSNPA/calcul, scores estimés ajustables, équipe idéale exacte, remplaçants avec coulissage, bac à sable validé règle par règle, scénarios comparables ; plus le rapprochement générique patineur ↔ French Ranking.

**Architecture:** Noyau Python pur et sans base (`services/france_clubs/`) : règles, estimation, optimiseur (flot de coût max), remplaçants, validateur. Une couche async charge les données (références via `compute_reference_scores`, effectif du club, réglages persistés) et les routes `/api/france-clubs/...` exposent `optimize` / `evaluate` sans état. Le frontend garde la composition en mémoire et appelle `evaluate` à chaque geste.

**Tech Stack:** Litestar, SQLAlchemy async, SQLite, pytest-asyncio ; React, TypeScript, TanStack Query, Tailwind, vitest.

**Spec:** `docs/superpowers/specs/2026-12-13-module-france-clubs-design.md` (maquettes dans `docs/superpowers/specs/2026-12-13-france-clubs-maquettes/`).

## Global Constraints

- Tests backend : `backend/.venv/bin/pytest -p no:cacheprovider` (depuis `backend/`). Si `.venv` manque : `cd backend && UV_CACHE_DIR=$TMPDIR/uv /opt/homebrew/bin/uv sync`.
- Frontend : `PATH="/opt/homebrew/bin:$PATH" npm --prefix frontend run test` et `... run build`.
- Aucune dépendance nouvelle (ni scipy, ni networkx, ni ortools, ni lib de drag & drop).
- Aucune date de naissance dans une réponse d'API, l'UI, le MCP, un log ou une fixture réelle. Seule la catégorie d'âge sort.
- Données de test fictives uniquement ; rien de `roster_2026_27.json` / `team.py` dans le dépôt.
- Tout texte UI et tout message d'erreur en français ; libellé de la valeur par défaut des références : **CSNPA**.
- Droits : lecture admin/coach/reader (`reject_skater_role`) ; écriture admin/coach (`require_coach_or_admin`).
- `points = round(10 × score / référence, 2)`.
- Défauts des règles : `allow_r3_in_d1=False`, `max_upgrade=1`, `engaged_divisions=("D1","D2","D3")`, `reliability_threshold=8`.
- Kinetic Lens : Tailwind seul, pas de bordures de sectionnement, scores en `font-mono`.
- Pas de push ni de déploiement sans accord explicite de Julien.

## Review Focus

1. Patineur sans catégorie d'âge (non rapproché, sans saisie) → exclu de l'optimiseur, « à saisir » dans l'UI ; s'il est placé à la main, erreur `categorie_inconnue` (test en Task 2).
2. Case sans référence (ex. absente du dict CSNPA, couples) → option ignorée par l'optimiseur, erreur `reference_manquante` au validateur, pas de division par zéro (tests en Tasks 2 et 3).
3. Effectif insuffisant pour 2 titulaires dans une division engagée → `shortfalls` renseigné, pas d'exception ni d'équipe à 1 (test en Task 3).
4. Composition contenant un `skater_id` absent de l'effectif (exclu ou inconnu) → violation `patineur_inconnu`, pas de 500 (test en Task 2 et route Task 9).
5. Saison invalide ou sans saison précédente en base → 400 français pour le format, estimation « saison en cours seule » sans erreur pour l'absence de données (tests en Tasks 5 et 8).

---

## Fichiers

Backend — créer :
- `backend/app/services/france_clubs/__init__.py`
- `.../france_clubs/types.py` — dataclasses partagées
- `.../france_clubs/rules.py` — catégories d'âge, niveaux, éligibilité, clés de référence
- `.../france_clubs/validator.py` — points + violations
- `.../france_clubs/optimizer.py` — équipe idéale
- `.../france_clubs/substitutes.py` — remplaçants
- `.../france_clubs/estimation.py` — score estimé
- `.../france_clubs/references.py` — références effectives (async)
- `.../france_clubs/roster.py` — effectif du club (async)
- `.../france_clubs/settings_store.py` — lecture/écriture des réglages persistés (async)
- `backend/app/services/french_ranking/linking.py`
- `backend/app/models/france_clubs.py` — `FranceClubsSeason`, `FranceClubsSkaterSetting`, `FranceClubsScenario`
- `backend/app/models/french_ranking_link_candidate.py`
- `backend/app/routes/france_clubs.py`
- Tests : `backend/tests/test_fc_rules.py`, `test_fc_validator.py`, `test_fc_optimizer.py`, `test_fc_substitutes.py`, `test_fc_estimation.py`, `test_fc_references.py`, `test_fr_linking.py`, `test_fc_roster.py`, `test_fc_routes.py`, `test_fc_scenarios.py`

Backend — modifier : `app/models/__init__.py`, `app/main.py`, `app/routes/admin.py`, `app/routes/skaters.py`, `app/services/french_ranking/cache.py`, `app/mcp/tools.py`, `app/mcp/loopback.py`, `app/mcp/glossary.md`, `tests/test_mcp_tools.py`, `CLAUDE.md`.

Frontend — créer : `src/pages/FranceClubsPage.tsx`, `src/components/france-clubs/{ReferencesTab,SkatersTab,TeamTab,ScenariosTab,ScoreSlider}.tsx`, `src/components/france-clubs/{scenarioDiff,sliderBounds}.ts` + `__tests__/`.
Frontend — modifier : `src/api/client.ts`, `src/components/ClubTabBar.tsx`, `src/App.tsx`, `src/pages/SkaterAnalyticsPage.tsx`, `src/pages/SettingsPage.tsx`.

---

### Task 0: Environnement et suite de référence

Le worktree n'a ni `backend/.venv` ni `frontend/node_modules`.

- [ ] **Step 1:** `cd backend && UV_CACHE_DIR=$TMPDIR/uv /opt/homebrew/bin/uv sync` (hôtes réseau : `pypi.org`, `files.pythonhosted.org`).
- [ ] **Step 2:** `PATH="/opt/homebrew/bin:$PATH" npm --prefix frontend install` (hôte : `registry.npmjs.org`).
- [ ] **Step 3:** Suite de référence : `backend/.venv/bin/pytest -p no:cacheprovider` (depuis `backend/`), `npm --prefix frontend run test`, `npm --prefix frontend run build`. Noter le résultat (nombre de tests, échecs préexistants éventuels) avant Task 1. Rien à commiter.

---

### Task 1: Types et règles de base

**Files:** Create `services/france_clubs/{__init__,types,rules}.py` ; Test `tests/test_fc_rules.py`

**Interfaces — Produces:**
```python
# types.py
AGES = ("Poussin", "Benjamin", "Minime", "Novice", "Junior", "Senior")
DIVISIONS = ("D1", "D2", "D3")
Level = Literal["N", "F", "R", "R3"]
Gender = Literal["F", "H"]
Role = Literal["titular", "substitute"]

@dataclass(frozen=True)
class Rules:
    allow_r3_in_d1: bool = False
    max_upgrade: int = 1
    engaged_divisions: tuple[str, ...] = DIVISIONS
    reliability_threshold: int = 8

@dataclass(frozen=True)
class Candidate:
    skater_id: int
    name: str
    age_category: str | None
    gender: Gender | None
    level: Level | None
    score: float | None
    d1_exception: bool = False

@dataclass(frozen=True)
class Entry:
    skater_id: int
    division: str
    age_category: str
    gender: Gender
    role: Role

References = dict[tuple[str, str, str], float]   # (division, age, gender) -> référence

# rules.py
def season_start_year(season: str) -> int                    # ValueError si pas AAAA-AAAA
def previous_season(season: str) -> str                      # "2026-2027" -> "2025-2026"
def age_category(birth: date, season: str) -> str
def level_from(skating_level: str | None, filiere: str | None) -> Level | None
def allowed_divisions(c: Candidate, rules: Rules) -> tuple[str, ...]
def allowed_ages(c: Candidate, rules: Rules) -> tuple[str, ...]   # de son âge à âge+max_upgrade
def reference_key(age: str, gender: Gender) -> str            # ("Novice","F") -> "Novices dames"
def parse_reference_key(key: str) -> tuple[str, Gender] | None  # inverse ; None pour "Couples …"
```

- [ ] **Step 1: Écrire les tests**
```python
@pytest.mark.parametrize("birth,expected", [
    (date(2007, 6, 30), "Senior"), (date(2007, 7, 1), "Junior"),
    (date(2010, 6, 30), "Junior"), (date(2010, 7, 1), "Novice"),
    (date(2013, 6, 30), "Novice"), (date(2013, 7, 1), "Minime"),
    (date(2016, 7, 1), "Benjamin"), (date(2018, 6, 30), "Benjamin"),
    (date(2018, 7, 1), "Poussin"),
])
def test_age_category_2026_2027(birth, expected):
    assert age_category(birth, "2026-2027") == expected

def test_age_category_depend_de_la_saison():
    assert age_category(date(2010, 7, 1), "2025-2026") == "Junior"

@pytest.mark.parametrize("lvl,fil,expected", [
    (None, "Nationale", "N"), ("R2", "Fédérale", "F"), ("R1", "Régionale", "R"),
    ("R3 B", "Régionale", "R3"), ("R3 A", None, "R3"), ("National", None, "N"),
    ("Fédéral", None, "F"), (None, None, None), ("R2", None, "R"),
])
def test_level_from(lvl, fil, expected): ...
# filière N/F prioritaire ; filière régionale ou absente -> précisée par skating_level

def test_allowed_divisions():
    # N -> ("D1",) ; F -> ("D1","D2") ; R -> DIVISIONS ; R3 -> ("D2","D3")
    # R3 + d1_exception -> DIVISIONS ; R3 + Rules(allow_r3_in_d1=True) -> DIVISIONS ; level None -> ()

def test_allowed_ages():
    # Minime, max_upgrade=1 -> ("Minime","Novice") ; Senior -> ("Senior",) ; age None -> ()
    # max_upgrade=0 -> ("Minime",)

def test_reference_key_roundtrip():
    assert reference_key("Novice", "F") == "Novices dames"
    assert reference_key("Senior", "H") == "Seniors messieurs"
    assert parse_reference_key("Juniors messieurs") == ("Junior", "H")
    assert parse_reference_key("Couples novices") is None

def test_season_invalide():
    with pytest.raises(ValueError): season_start_year("2026")
```
- [ ] **Step 2:** Lancer `pytest tests/test_fc_rules.py -v` → FAIL (module absent).
- [ ] **Step 3:** Implémenter `types.py` et `rules.py`. Bornes d'âge : Senior si né avant 01/07/(Y−19), puis Junior Y−16, Novice Y−13, Minime Y−10, Benjamin Y−8, sinon Poussin. Filière comparée après repli des accents (`fold` de `services/account_request.py`) par préfixe `nation`/`fede`/`region`.
- [ ] **Step 4:** Relancer → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): règles d'âge, de niveau et d'éligibilité`.

---

### Task 2: Points et validateur

**Files:** Create `services/france_clubs/validator.py` ; Test `tests/test_fc_validator.py`

**Interfaces — Consumes:** Task 1. **Produces:**
```python
@dataclass(frozen=True)
class Violation:
    rule: str
    severity: Literal["error", "warning"]
    message: str
    division: str | None = None
    category: str | None = None      # ex. "Novice F"
    skater_id: int | None = None
    book_ref: str | None = None      # ex. "Book 4-D-1"

@dataclass
class EntryResult:
    entry: Entry
    reference: float | None
    points: float | None

@dataclass
class Evaluation:
    entries: list[EntryResult]
    divisions: dict[str, dict]       # {"D1": {"points": float, "titulars": int, "substitutes": int}}
    total: float
    violations: list[Violation]

def entry_points(score: float | None, entry: Entry, refs: References) -> float | None
def evaluate(candidates: dict[int, Candidate], composition: list[Entry],
             refs: References, rules: Rules) -> Evaluation
```
Identifiants de règles (exacts) : `patineur_inconnu`, `categorie_inconnue`, `sexe_incoherent`, `division_hors_filiere`, `r3_en_d1`, `sous_classement`, `surclassement`, `max_titulaires_division`, `min_titulaires_division`, `division_non_engagee`, `max_par_categorie`, `max_titulaires_club`, `max_remplacants_division`, `titulaire_plusieurs_divisions`, `doublon_division`, `reference_manquante`, `score_manquant`. Gravités : `surclassement`, `score_manquant` et `division_non_engagee` = warning, le reste error. Seuls les titulaires comptent dans les points et les totaux.

- [ ] **Step 1: Écrire les tests** (fabrique `cand(id, age="Novice", gender="F", level="R", score=30.0, **kw)` et références fictives `{("D1","Novice","F"): 40.0, ("D2","Novice","F"): 30.0, ("D3","Novice","F"): 20.0, ("D2","Junior","F"): 35.0, …}`)
```python
def test_points():  # score 30, ref D3 Novice F 20 -> 15.0 ; ref absente -> None
def test_equipe_conforme_sans_violation():  # 2 titulaires par division, totaux par division et total
def test_division_hors_filiere():  # level "N" en D2 -> rule "division_hors_filiere", division "D2"
def test_r3_en_d1_et_exception():  # R3 en D1 -> "r3_en_d1" ; avec d1_exception -> rien
def test_sous_classement():  # Novice placé en Minime -> error "sous_classement"
def test_surclassement_au_dela():  # Minime en Junior (max_upgrade=1) -> warning "surclassement"
def test_max_6_titulaires_division():  # 7 en D3 -> "max_titulaires_division"
def test_min_2_titulaires_division():  # 1 seul en D2 -> "min_titulaires_division" ; 0 en D2 -> rien
def test_max_2_par_categorie():  # 3 Novice F titulaires en D3 -> "max_par_categorie", category "Novice F"
def test_max_18_titulaires():  # 19 titulaires (règles ignorant les autres limites) -> "max_titulaires_club"
def test_max_6_remplacants():  # 7 remplaçants en D1 -> "max_remplacants_division"
def test_titulaire_plusieurs_divisions():  # même skater titulaire D2 et D3
def test_doublon_division():  # titulaire + remplaçant en D3 -> "doublon_division"
def test_remplacant_ailleurs_autorise():  # titulaire D3, remplaçant D2 -> aucune violation de doublon
def test_reference_manquante():  # case sans ref -> error, points None, total non affecté
def test_score_manquant():  # score None -> warning, points 0 dans le total
def test_patineur_inconnu():  # skater_id absent de candidates -> error, pas d'exception
def test_categorie_inconnue():  # candidate.age_category None -> error "categorie_inconnue"
def test_sexe_incoherent():  # candidate F placée en entry.gender "H" -> error "sexe_incoherent"
def test_messages_en_francais():  # ex. max_par_categorie : message contient "2 maximum"
```
- [ ] **Step 2:** `pytest tests/test_fc_validator.py -v` → FAIL.
- [ ] **Step 3:** Implémenter. Un remplaçant passe les mêmes contrôles d'éligibilité qu'un titulaire. Messages : une phrase par violation, nom du patineur inclus quand il y en a un, ex. « D2 · Novice F : 3 titulaires, 2 maximum par catégorie ».
- [ ] **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): validateur de composition et calcul des points`.

---

### Task 3: Optimiseur (équipe idéale)

**Files:** Create `services/france_clubs/optimizer.py` ; Test `tests/test_fc_optimizer.py`

**Interfaces — Consumes:** Tasks 1-2. **Produces:**
```python
@dataclass
class OptimizeResult:
    composition: list[Entry]         # titulaires uniquement
    total: float
    shortfalls: list[str]            # divisions engagées avec < 2 titulaires

def options(c: Candidate, refs: References, rules: Rules) -> list[tuple[str, str, float]]
    # (division, age, points) ; vide si score/âge/sexe/niveau manquant ; ignore les cases sans ref
def optimize(candidates: list[Candidate], refs: References, rules: Rules) -> OptimizeResult
```
Algorithme (non déterminé par les tests, donc fixé ici) : plus courts chemins successifs avec Bellman-Ford sur les coûts négatés, comme `scripts/team.py` du prototype. Graphe : S → patineur (cap 1, 0) ; patineur → case (div, âge, sexe) (cap 1, −points) ; case → division (cap 2, 0) ; division → T : pour chaque division engagée, un arc (cap 2, −M) puis un arc (cap 4, 0), M = 10 000 ; divisions non engagées : aucun arc. Arrêt dès que le plus court chemin S→T est ≥ 0. Total = somme des points des arcs patineur→case saturés (sans M). Si une division engagée a moins de 2 titulaires, l'ajouter à `shortfalls`, la retirer de `engaged_divisions` et relancer la résolution (boucle, au plus 3 fois) : ne jamais se contenter de supprimer le titulaire isolé, car le bonus M l'a éloigné d'une meilleure division.

- [ ] **Step 1: Écrire les tests**
```python
def test_optimum_egal_force_brute():
    # 6 candidats fictifs aléatoires (seed fixe), niveaux variés, max_upgrade=0 pour limiter les options ;
    # force brute = product(options + [None]) filtrée par : evaluate(...) sans erreur ET
    # ≥ 2 titulaires dans chaque division engagée ; Rules(engaged_divisions=("D2","D3")) pour rester
    # faisable ; égalité des totaux à 0,01 près, sur 10 graines
def test_respecte_2_par_categorie_et_6_par_division():
    # 10 Novice F régionaux -> au plus 2 par division dans la même catégorie
def test_surclassement_utilise_si_utile():
    # 3 Minime F forts, 2 places Minime par division -> le 3e surclassé Novice ou dans une autre division
def test_min_2_par_division():
    # cas où le glouton mettrait 1 seul patineur en D2 -> D2 a 2 titulaires ou 0 (non engagée)
def test_shortfall_si_effectif_insuffisant():
    # 3 nationaux seulement, D1/D2/D3 engagées -> shortfalls == ["D2","D3"], composition D1 seule
def test_shortfall_relance_optimale():
    # 1 seul régional + 4 fédéraux : D3 impossible à 2 -> résultat identique à optimize avec
    # engaged_divisions=("D1","D2") (même total)
def test_division_non_engagee_vide():
    # Rules(engaged_divisions=("D1","D3")) -> aucun titulaire en D2
def test_case_sans_reference_ignoree():
    # seule option d'un patineur sans ref -> il n'est pas placé, pas d'exception
def test_composition_sortie_conforme():
    # evaluate(optimize(...).composition) ne contient aucune violation "error"
```
- [ ] **Step 2:** → FAIL.
- [ ] **Step 3:** Implémenter `options` et `optimize`.
- [ ] **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): optimiseur exact de l'équipe idéale`.

---

### Task 4: Remplaçants avec coulissage

**Files:** Create `services/france_clubs/substitutes.py` ; Test `tests/test_fc_substitutes.py`

**Interfaces — Consumes:** Tasks 1-3. **Produces:**
```python
@dataclass
class Cover:
    titular_id: int
    points: float                                # points conservés (net du coulissage)
    cascade: tuple[str, int | None, float] | None  # (division d'origine, remplaçant de sa place, points)

@dataclass
class SubstituteProposal:
    skater_id: int
    age_category: str                            # catégorie d'engagement
    gender: Gender
    titular_elsewhere: str | None                # ex. "D2 Novice F"
    covers: list[Cover]

@dataclass
class SlotCoverage:
    titular_id: int
    best_id: int | None
    best_points: float
    second_id: int | None
    second_points: float

def propose_substitutes(candidates: list[Candidate], titulars: list[Entry],
                        refs: References, rules: Rules, max_per_division: int = 6
                        ) -> dict[str, tuple[list[SubstituteProposal], list[SlotCoverage]]]
def as_entries(proposals: dict[str, tuple[list[SubstituteProposal], list[SlotCoverage]]]) -> list[Entry]
    # rôle "substitute", division = clé, catégorie d'engagement
```
Algorithme : reprendre `scripts/subs.py` (lecture seule dans `thr_xntk9tyrkm`). Par division, recours d'un candidat pour un titulaire = meilleurs points dans une catégorie éligible où le compteur (après départ du titulaire) reste < 2. Candidat titulaire d'une autre division : gain − ses points actuels + meilleur recomblement de sa place par un non-titulaire (un niveau de cascade). Choix glouton de jusqu'à 6 candidats maximisant Σ par titulaire (max(0, meilleur) + 0,5 × max(0, deuxième)) ; arrêt si le gain marginal ≤ 0,01. Catégorie d'engagement = catégorie du recours principal (meilleur `points`).

- [ ] **Step 1: Écrire les tests**
```python
def test_remplacant_couvre_titulaire_meme_categorie():
    # D3 : 2 titulaires Novice F ; 1 non-titulaire Novice F -> proposé, engagé "Novice", covers les 2
def test_coulissage_avec_cascade():
    # le meilleur recours pour un titulaire D1 est titulaire en D2 ; un non-titulaire peut reprendre sa place D2
    # -> titular_elsewhere == "D2 …", cover.cascade == ("D2", id_non_titulaire, pts)
def test_au_plus_6_par_division():  # 12 candidats -> len <= 6
def test_aucun_remplacant_si_aucun_recours():  # candidats inéligibles -> liste vide, SlotCoverage best_id None
def test_as_entries_conforme():
    # evaluate(titulaires + as_entries(...)) : aucune violation "error"
```
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): proposition de remplaçants avec coulissage`.

---

### Task 5: Estimation du score d'un patineur

**Files:** Create `services/france_clubs/estimation.py` ; Test `tests/test_fc_estimation.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True)
class ScorePoint:
    on: date
    total: float

@dataclass(frozen=True)
class Estimate:
    value: float | None
    basis: Literal["blend", "current", "previous", "none"]
    label: str     # une ligne FR, ex. "Moyenne 2026-27 et fin de saison 2025-26"

def weighted_mean(points: list[ScorePoint], start_year: int) -> float | None
    # poids = max(1, (année − start_year) × 12 + mois − 8)
def estimate(previous: list[ScorePoint], current: list[ScorePoint],
             same_profile: bool, season: str) -> Estimate
```
- [ ] **Step 1: Écrire les tests**
```python
def test_weighted_mean():
    pts = [ScorePoint(date(2025, 10, 15), 20.0), ScorePoint(date(2026, 3, 10), 30.0)]
    assert round(weighted_mean(pts, 2025), 2) == 27.78   # poids 2 et 7
def test_poids_minimum_1():  # score d'août (mois 8) -> poids 1
def test_blend():
    e = estimate(prev, [ScorePoint(date(2026, 11, 20), 32.0)], True, "2026-2027")
    assert e.basis == "blend" and round(e.value, 2) == 29.89
def test_changement_de_profil_saison_en_cours_seule():  # same_profile False -> "current", 32.0
def test_pas_encore_patine():  # current vide -> "previous", 27.78
def test_aucun_score():  # -> value None, basis "none"
def test_saison_invalide():  # estimate(..., "2026") -> ValueError
```
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter (la saison précédente utilise `season_start_year(season) − 1` comme `start_year`). **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): estimation du score de référence d'un patineur`.

---

### Task 6: Modèles, réglages persistés et références effectives

**Files:** Create `models/france_clubs.py`, `services/france_clubs/settings_store.py`, `services/france_clubs/references.py` ; Modify `models/__init__.py` ; Test `tests/test_fc_references.py`

**Interfaces — Produces:**
```python
# models/france_clubs.py
class FranceClubsSeason(Base):          # __tablename__ = "france_clubs_seasons"
    id; season: str (unique); reference_modes: dict (JSON, défaut {}); rules: dict (JSON, défaut {})
class FranceClubsSkaterSetting(Base):   # "france_clubs_skater_settings", unique (season, skater_id)
    id; season; skater_id (FK skaters.id, ondelete CASCADE); included: bool | None
    score_override: float | None; age_category_override: str | None
    gender_override: str | None; level_override: str | None; d1_exception: bool (défaut False)
class FranceClubsScenario(Base):        # "france_clubs_scenarios"
    id; season; name: str; created_by: str (FK users.id); created_at; updated_at; payload: dict (JSON)

# settings_store.py
async def get_season(session, season: str) -> FranceClubsSeason          # get-or-create, flush
def rules_from(row: FranceClubsSeason) -> Rules
async def set_reference_modes(session, season: str, modes: dict[str, dict[str, str]]) -> None
async def set_rules(session, season: str, data: dict) -> Rules           # ValueError si invalide
async def skater_settings(session, season: str) -> dict[int, FranceClubsSkaterSetting]
async def upsert_skater_setting(session, season: str, skater_id: int, data: dict) -> FranceClubsSkaterSetting

# references.py
@dataclass
class ReferenceCell:
    key: str; division: str; csnpa: float | None; auto_mean: float | None
    auto_count: int; mode: Literal["csnpa", "auto"]; effective: float | None; reliable: bool

async def reference_cells(session, season: str, modes: dict[str, dict[str, str]],
                          threshold: int) -> list[ReferenceCell]
def to_references(cells: list[ReferenceCell]) -> References   # ignore couples et effective None
```
Règles : `csnpa` = `AppSettings.default_team_medians` sinon `DEFAULT_MEDIANS` ; `auto_*` = `mean`/`count` de `compute_reference_scores(session, season, default_until(season))` ; mode `auto` demandé avec `auto_count == 0` → traité comme `csnpa` ; `reliable = auto_count >= threshold`. Une ligne par clé de `DEFAULT_MEDIANS` × division présente dans le CSNPA ou le calcul.

- [ ] **Step 1: Écrire les tests** (fixtures existantes `db_session` ; compétitions/scores fictifs comme dans `tests/test_france_clubs_reference.py`)
```python
async def test_par_defaut_csnpa(db_session):  # aucune donnée -> mode "csnpa", effective == DEFAULT_MEDIANS value
async def test_bascule_auto(db_session):      # 9 scores TDF National Novice F -> mode auto, effective == moyenne, reliable True
async def test_auto_peu_fiable(db_session):   # 3 scores -> reliable False, effective == moyenne si mode auto
async def test_auto_sans_donnee_reste_csnpa(db_session)
async def test_valeurs_csnpa_des_reglages(db_session):  # AppSettings.default_team_medians prioritaire
async def test_set_rules_invalide(db_session):  # max_upgrade -1 ou division "D4" -> ValueError
async def test_upsert_skater_setting(db_session):  # crée puis met à jour ; score_override None = retour auto
async def test_fusion_patineurs(client, admin_token, db_session):
    # réglages saison pour A et B, POST /api/skaters/merge (B dans A) -> pas d'erreur d'unicité,
    # réglages de A conservés, ceux de B repointés s'ils n'entrent pas en conflit, sinon supprimés
```
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter (importer les modèles dans `models/__init__.py` pour la création des tables ; dans `merge_skaters` de `routes/skaters.py`, repointer `france_clubs_skater_settings` en supprimant ceux en conflit sur `(season, skater_id)`). La sauvegarde/restauration liste les tables dynamiquement (`backup/restore.py`) : rien à y changer, mais lancer `pytest tests/ -k backup` après cette tâche. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): réglages de saison et références CSNPA/calcul`.

---

### Task 7: Rapprochement French Ranking générique

**Files:** Create `services/french_ranking/linking.py`, `models/french_ranking_link_candidate.py` ; Modify `models/__init__.py`, `services/french_ranking/cache.py` (après `replace_entries`), `routes/admin.py`, `routes/skaters.py` (`get_skater`) ; Test `tests/test_fr_linking.py`

**Interfaces — Produces:**
```python
class FrenchRankingLinkCandidate(Base):  # "french_ranking_link_candidates", unique (licence_number, skater_id)
    id; licence_number: str; skater_id (FK skaters, CASCADE); status: str ("pending"|"ignored"); created_at

@dataclass
class LinkReport:
    linked: int
    pending: int

async def link_club_skaters(session, entries: list[FrenchRankingEntryRow], settings: AppSettings) -> LinkReport
async def accept_candidate(session, candidate_id: int) -> Skater     # renseigne licence_number, supprime le candidat
async def ignore_candidate(session, candidate_id: int) -> None
async def french_ranking_profile(session, skater: Skater, season: str) -> dict | None
    # {"licence_number", "filiere", "age_category"} ; jamais la date de naissance
```
Logique : pour chaque entrée `is_club_member`, `resolve_skater` (`services/account_request.py`) ; `exact` + `licence_number` vide et licence non prise → lier ; `ambiguous` → candidat `pending` s'il n'existe pas déjà (un candidat `ignored` n'est jamais recréé) ; `absent` → rien. Routes admin : `POST /api/admin/french-ranking/link` → `LinkReport`, `GET /api/admin/french-ranking/link-candidates` → `[{id, licence_number, ranking_name, ranking_club, skater_id, skater_name}]`, `POST /api/admin/french-ranking/link-candidates/{id}/accept|ignore`. `get_skater` ajoute `"french_ranking": french_ranking_profile(...)` (saison = `current_season`).

- [ ] **Step 1: Écrire les tests**
```python
async def test_lien_exact(db_session)            # nom identique, club du club -> licence renseignée, linked 1
async def test_autre_club_ignore(db_session)     # entrée d'un autre club -> rien
async def test_ambigu_cree_candidat(db_session)  # nom approchant -> pending 1 ; 2e passage -> toujours 1
async def test_ignore_non_recree(db_session)
async def test_accept(db_session)                # licence renseignée, candidat supprimé
async def test_profil_sans_date_de_naissance(client, admin_token, db_session)
    # GET /api/skaters/{id} -> french_ranking == {"licence_number","filiere","age_category"} ;
    # la date fictive (ex. "2012-03-04") et la clé "birth_date" absentes de json.dumps(réponse)
    # (birth_year existe déjà dans la réponse : ne pas tester la sous-chaîne "birth")
async def test_routes_admin_seulement(client, coach_token)  # 403
async def test_fusion_repointe_candidats(client, admin_token, db_session)
    # candidat pending sur B, fusion B dans A -> candidat repointé sur A (ou supprimé si doublon)
async def test_echec_liaison_n_empoisonne_pas_la_session(db_session, monkeypatch)
    # link_club_skaters lève -> ensure_fresh_cache renvoie quand même les entrées, session utilisable
```
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter ; dans `ensure_fresh_cache`, après `replace_entries`, appeler `link_club_skaters` (import local, settings chargés par `select(AppSettings)`) dans un `async with session.begin_nested():` entouré d'un try/log warning, pour qu'un échec n'invalide pas la session partagée avec la demande de compte. Dans `merge_skaters`, repointer les `french_ranking_link_candidates` (supprimer les doublons). **Step 4:** → PASS (et `tests/test_french_ranking_cache.py`, `tests/test_account_request*.py` toujours verts).
- [ ] **Step 5:** Commit `feat(french-ranking): rapprochement générique patineur ↔ French Ranking`.

---

### Task 8: Effectif du club et routes patineurs/références/règles

**Files:** Create `services/france_clubs/roster.py`, `routes/france_clubs.py` ; Modify `main.py` ; Test `tests/test_fc_roster.py`

**Interfaces — Consumes:** Tasks 1, 5, 6, 7. **Produces:**
```python
@dataclass
class RosterRow:
    candidate: Candidate               # score = effective_score
    included: bool
    linked: bool
    filiere: str | None
    allowed_divisions: tuple[str, ...]
    auto_score: float | None
    auto_label: str
    score_override: float | None
    overrides: dict                    # age/gender/level/d1_exception saisis

async def build_roster(session, season: str) -> list[RosterRow]
async def load_context(session, season: str) -> tuple[list[RosterRow], References, Rules]
```
Effectif : patineurs avec un score FS sous le sigle du club (`Score.club == club_short`, ou `Score.club` nul et `Skater.club == club_short`) sur la saison ou la précédente, plus les patineurs liés à une entrée French Ranking du club. Âge : surcharge > date de naissance French Ranking (via `licence_number`) > None. Sexe : surcharge > `sex` French Ranking (M→H) > `gender` du dernier score (Femme→F, Homme→H). Niveau : surcharge > `level_from(dernier skating_level, filière)`. `same_profile` : niveau et catégorie d'âge de la saison précédente (dernier score de N-1 ; âge via la date de naissance appliquée à N-1, sinon inconnu → False) égaux à ceux de la saison. Scores : FS, `total_score` non nul, `skating_level` non adulte. `included` par défaut : licence compétition French Ranking ou au moins un score cette saison. `candidate.score` = `score_override` sinon `auto_score`.

Routes (`Router(path="/api/france-clubs")`, `Provide(get_session)`) — `season` validé par `season_start_year`, sinon 400 « Saison invalide : format attendu AAAA-AAAA. » :
- `GET /{season}/references` → `{"cells": [asdict(ReferenceCell)], "threshold": int}`
- `PUT /{season}/references/modes` body `{"modes": {...}}` (écriture) → cellules
- `GET /{season}/rules`, `PUT /{season}/rules` (écriture ; ValueError → 400)
- `GET /{season}/skaters` → liste `{skater_id, name, age_category, gender, level, filiere, allowed_divisions, included, linked, auto_score, auto_label, score_override, effective_score, overrides, slider_max}` ; `slider_max = round(1.5 × max des références effectives des divisions/âges possibles, 1)` (repli 100)
- `PUT /{season}/skaters/{skater_id}` (écriture) body partiel `{included?, score_override?, age_category_override?, gender_override?, level_override?, d1_exception?}` ; `score_override < 0` ou âge hors `AGES` → 400

- [ ] **Step 1: Écrire les tests**
```python
async def test_effectif_club_seulement(db_session)    # patineur d'un autre club absent
async def test_age_depuis_french_ranking(db_session)   # date fictive dans FrenchRankingEntry -> catégorie ; pas de date dans RosterRow
async def test_same_profile_blend(db_session)          # même niveau + âge -> auto_label "Moyenne…" (basis blend)
async def test_changement_niveau_saison_en_cours(db_session)
async def test_sans_saison_precedente(db_session)      # aucune donnée N-1 -> basis current, pas d'erreur
async def test_override_score(db_session)              # effective_score == override
async def test_routes_droits(client, reader_token, coach_token, skater_token)
    # GET reader 200 ; PUT reader 403 ; PUT coach 200 ; GET skater 403
async def test_saison_invalide_400(client, admin_token)  # /api/france-clubs/2026/skaters -> 400
async def test_override_negatif_400(client, coach_token)
async def test_reponse_sans_date_de_naissance(client, admin_token)  # date fictive et "birth_date" absentes du JSON
```
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter ; enregistrer le router dans `main.py`. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): effectif du club et routes de réglage`.

---

### Task 9: Routes optimize / substitutes / evaluate / ideal-team

**Files:** Modify `routes/france_clubs.py` ; Test `tests/test_fc_routes.py`

**Interfaces — Consumes:** Tasks 2-4, 8. Corps commun optionnel : `{"reference_modes"?: {...}, "score_overrides"?: {"<skater_id>": float | null}, "rules"?: {...}}` appliqué par-dessus les réglages persistés, sans les écrire. `composition` : `[{"skater_id", "division", "age_category", "gender": "F"|"H", "role"}]`.
- `POST /{season}/optimize` → `{"composition": [...titulaires + remplaçants...], "total", "shortfalls", "substitutes": {div: {"proposals": [...], "coverage": [...]}}, "evaluation": {...}}`
- `POST /{season}/substitutes` body `{composition, ...}` → `{div: {...}}` pour les titulaires fournis
- `POST /{season}/evaluate` body `{composition, ...}` → `asdict(Evaluation)` + `"optimum_total"` (optimisation avec les mêmes réglages) + `"names": {skater_id: name}`
- `GET /{season}/ideal-team` → comme `optimize` avec les seuls réglages persistés (pour le MCP)
Lecture pour les 4 (reader autorisé). Seuls les patineurs `included` sont candidats à l'optimisation ; `evaluate` reçoit tout l'effectif (un non-inclus placé à la main reste évalué). Composition mal formée (champ manquant, rôle/division inconnus) → 400 avec message français.

- [ ] **Step 1: Écrire les tests** (effectif fictif de ~10 patineurs créé en base)
```python
async def test_optimize_conforme(client, coach_token)   # evaluation.violations sans "error", total == optimum_total
async def test_evaluate_detecte_erreur(client, coach_token)  # 3 Novice F en D3 -> "max_par_categorie"
async def test_evaluate_patineur_inconnu(client, coach_token)  # skater_id 9999 -> violation, 200
async def test_overrides_non_persistes(client, coach_token, db_session)
    # score_overrides dans le corps change le total ; GET skaters inchangé
async def test_composition_invalide_400(client, coach_token)
async def test_reader_peut_evaluer(client, reader_token)
async def test_skater_refuse(client, skater_token)       # 403
```
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): routes d'optimisation et d'évaluation`.

---

### Task 10: Scénarios

**Files:** Modify `routes/france_clubs.py` ; Test `tests/test_fc_scenarios.py`

`payload` = `{"composition": [...], "reference_modes": {...}, "score_overrides": {...}, "rules": {...}}`.
- `GET /{season}/scenarios` → `[{id, name, created_by_name, updated_at, total, divisions: {D1,D2,D3 points}, errors: int}]` (évaluation à la volée)
- `POST /{season}/scenarios` body `{name, payload}` (écriture, `created_by` = utilisateur courant) → 201
- `GET /{season}/scenarios/{id}` → `{id, name, payload, evaluation}`
- `PUT /{season}/scenarios/{id}` body `{name?, payload?}` ; `DELETE /{season}/scenarios/{id}` (écriture)
- `POST /{season}/scenarios/{id}/apply` (écriture) : copie `reference_modes` et `score_overrides` du scénario dans les réglages partagés.
Nom vide → 400 ; scénario d'une autre saison → 404.

- [ ] **Step 1: Écrire les tests** : création/liste avec totaux, détail, renommage, suppression, `apply` met à jour `GET skaters` et `GET references`, droits (reader lit, ne crée pas), 404 hors saison.
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(france-clubs): scénarios enregistrés`.

---

### Task 11: Outil MCP

**Files:** Modify `mcp/tools.py`, `mcp/loopback.py`, `mcp/glossary.md` ; Test `tests/test_mcp_tools.py`

- Ajouter `r"^/api/france-clubs/\d{4}-\d{4}/ideal-team$"` à `ALLOWED_PATHS`.
- Outil `france_clubs_ideal_team(season: str) -> dict` : refuse le rôle `skater` comme `france_clubs_reference_scores` ; `api_get(f"/api/france-clubs/{season}/ideal-team")` ; docstring FR expliquant points, contraintes et que le résultat dépend des réglages partagés de l'onglet France Clubs.
- Glossaire : une ligne sur l'équipe idéale.

- [ ] **Step 1:** Tests sur le modèle de ceux de `france_clubs_reference_scores` : outil listé, appel admin OK, rôle skater refusé.
- [ ] **Step 2:** → FAIL. **Step 3:** Implémenter. **Step 4:** → PASS (suite MCP complète verte).
- [ ] **Step 5:** Commit `feat(mcp): outil france_clubs_ideal_team`.

---

### Task 12: Frontend — client, page et onglet Références

**Files:** Modify `src/api/client.ts`, `src/components/ClubTabBar.tsx`, `src/App.tsx` ; Create `src/pages/FranceClubsPage.tsx`, `src/components/france-clubs/ReferencesTab.tsx`

- `client.ts` : types `FcReferenceCell`, `FcSkater`, `FcEntry`, `FcViolation`, `FcEvaluation`, `FcOptimizeResult`, `FcScenarioSummary`, `FcScenario`, `FcRules` (miroir des réponses des Tasks 8-10) et `api.franceClubs = { references, setReferenceModes, rules, setRules, skaters, updateSkater, optimize, substitutes, evaluate, scenarios: { list, create, get, update, remove, apply } }`.
- `ClubTabBar` : onglet `{ to: "/club/france-clubs", label: "France Clubs" }` ; routes `/club/france-clubs` dans les blocs coach et admin/reader d'`App.tsx`.
- `FranceClubsPage` : sélecteur de saison (défaut `config.current_season`), sous-onglets Références / Patineurs / Équipe / Scénarios (pastilles comme la maquette), état de la composition en cours remonté ici (partagé entre Équipe et Scénarios).
- `ReferencesTab` : maquette `references.html`. Valeur CSNPA en gris (« CSNPA ») / calcul en couleur primaire (« auto · n=… ») ; bascule par case → `setReferenceModes` ; ⚠ avec `title` « Calcul peu fiable : seulement n scores de libre dans cette catégorie (seuil : 8). » quand `!reliable && auto_count > 0` ; bascule désactivée si `auto_count === 0` ; boutons « Tout en auto (cases fiables) » et « Tout en CSNPA ». Lecture seule (bascules désactivées) pour le rôle reader.

- [ ] **Step 1:** `npm run build` → OK. **Step 2:** Vérification manuelle (uvicorn + Vite locaux sur base de dev avec données fictives) : bascules persistées après rechargement. **Step 3:** Commit `feat(france-clubs): onglet France Clubs et références`.

---

### Task 13: Frontend — onglet Patineurs (curseur)

**Files:** Create `src/components/france-clubs/{SkatersTab,ScoreSlider}.tsx`, `sliderBounds.ts`, `__tests__/sliderBounds.test.ts`

- `sliderBounds.ts` : `export function clampScore(v: number, max: number): number` (arrondi 0,1, borné [0, max]) et `export function isAdjusted(override: number | null): boolean`.
- `ScoreSlider` : maquette `patineurs.html` — repère gris à `auto_score` (`title` = `auto_label`), valeur `font-mono`, « auto » / « ajusté » / « à saisir », bouton ↺ (« Revenir au calcul automatique ») visible si ajusté et `auto_score` non nul ; enregistrement `updateSkater({score_override})` au relâchement (`onPointerUp`/`onKeyUp`), ↺ envoie `score_override: null`.
- `SkatersTab` : colonnes Inclus, Patineur, Cat. FC (liste déroulante si inconnue ou pour surcharger), Niveau, Divisions (case « +D1 » pour l'exception R3), Score estimé ; filtre niveau ; badge « non rapproché du French Ranking ».

- [ ] **Step 1:** Test vitest : `clampScore(-3, 60) === 0`, `clampScore(61.26, 60) === 60`, `clampScore(31.04, 60) === 31`. **Step 2:** `npm run test` → FAIL puis implémenter → PASS. **Step 3:** `npm run build` ; vérification manuelle (ajuster, recharger, ↺). **Step 4:** Commit `feat(france-clubs): onglet patineurs avec curseur de score`.

---

### Task 14: Frontend — onglet Équipe (bac à sable)

**Files:** Create `src/components/france-clubs/TeamTab.tsx`, `src/components/france-clubs/composition.ts`, `__tests__/composition.test.ts`

**Interfaces — Produces (`composition.ts`, fonctions pures sur `FcEntry[]`) :**
```ts
export function moveToDivision(c: FcEntry[], skaterId: number, from: string, to: string): FcEntry[]
export function setRole(c: FcEntry[], skaterId: number, division: string, role: "titular" | "substitute"): FcEntry[]
export function setAgeCategory(c: FcEntry[], skaterId: number, division: string, age: string): FcEntry[]
export function removeEntry(c: FcEntry[], skaterId: number, division: string): FcEntry[]
export function addEntry(c: FcEntry[], e: FcEntry): FcEntry[]
export function isDirty(c: FcEntry[], saved: FcEntry[]): boolean   // indépendant de l'ordre
```
Tests vitest d'abord (FAIL → PASS) : déplacement conserve rôle, catégorie et sexe ; aucune fonction ne mute l'entrée ; `removeEntry` d'une entrée absente renvoie une copie identique ; `isDirty` faux pour la même composition dans un autre ordre.

- Trois colonnes D1/D2/D3 (titulaires puis « Remplaçants (n/6) »), carte = nom, catégorie, niveau, points `font-mono` ; carte en rouge pâle si une violation la cite.
- Boutons « Proposer l'équipe idéale » (`optimize`, remplace la composition), « Proposer les remplaçants » (`substitutes` sur les titulaires), « Enregistrer le scénario… » (nom demandé, `scenarios.create`).
- Glisser-déposer HTML5 natif d'une carte vers une colonne (rôle conservé ; catégorie conservée) ; clic sur une carte → menu : catégorie d'âge (âges `allowed_ages` ; le sexe n'est pas modifiable, il vient du patineur), titulaire ↔ remplaçant, retirer ; liste « Hors équipe » (inclus non placés) pour ajouter.
- Chaque changement → `evaluate` (TanStack `useMutation`, dernier appel gagnant) ; en-tête : total, `optimum_total` et écart, points et effectif par division ; panneau des violations (erreurs puis avertissements, message tel quel).
- Remplaçants : sous-titre « engagé·e <catégorie> · couvre <titulaire> (<pts>) », ↔ pour un coulissage.
- Rappel fixe sous les remplaçants : « Changement de division ou de catégorie possible jusqu'à la parution des horaires prévisionnels, puis uniquement dans la même catégorie jusqu'à 48 h avant le premier jour (Book 4-D-1). »
- Si `isDirty` : `beforeunload`, et confirmation maison au changement de saison et sur les liens de `ClubTabBar` (l'app utilise `BrowserRouter` : `useBlocker` n'est pas disponible). Pas de confirmation au changement de sous-onglet : la composition reste dans la page, rien n'est perdu (décision après revue). Les liens de la barre latérale ne sont pas protégés (seul `beforeunload` agit).
- Reader : tout est consultable, glisser et enregistrer désactivés.

- [ ] **Step 1:** Tests `composition.test.ts` → FAIL, implémenter `composition.ts` → PASS, puis `TeamTab` et `npm run build`. **Step 2:** Vérification manuelle : proposer, déplacer un patineur vers une division interdite → message d'erreur, revenir → conforme ; quitter avec modifications → alerte. **Step 3:** Commit `feat(france-clubs): bac à sable de l'équipe`.

---

### Task 15: Frontend — onglet Scénarios

**Files:** Create `src/components/france-clubs/{ScenariosTab.tsx,scenarioDiff.ts}`, `__tests__/scenarioDiff.test.ts`

- `scenarioDiff.ts` : `export function diffScenarios(a: FcScenario["payload"], b: FcScenario["payload"], names: Record<number, string>): string[]` — lignes FR : entrées/sorties par division (« D1 : Léa entre », « D1 : Margot sort »), changements de catégorie, références dont le mode diffère (« D2 Novices dames : CSNPA → calcul »), scores ajustés différents (« Chloé : 45,00 → auto »).
- `ScenariosTab` : tableau (case à cocher, nom, auteur, total, D1/D2/D3, état « conforme » / « n erreurs ») ; deux cochés → carte des différences ; actions Ouvrir (charge dans Équipe), Renommer, Supprimer, « Appliquer aux réglages » (confirmation).

- [ ] **Step 1:** Tests vitest de `diffScenarios` (entrée, sortie, changement de catégorie, mode de référence, score). **Step 2:** FAIL → implémenter → PASS. **Step 3:** `npm run build` ; vérification manuelle. **Step 4:** Commit `feat(france-clubs): comparaison de scénarios`.

---

### Task 16: Frontend — fiche patineur et validation des rapprochements

**Files:** Modify `src/pages/SkaterAnalyticsPage.tsx`, `src/pages/SettingsPage.tsx`, `src/api/client.ts`

- Fiche : badges « French Ranking ✓ licence … », « Filière … », « <catégorie> (FC <saison>) » si `french_ranking` présent ; sinon rien.
- Réglages › section French Ranking existante : bouton « Rapprocher les patineurs » (`POST /admin/french-ranking/link`, affiche le `LinkReport`) et liste des candidats avec « Lier » / « Ignorer ».

- [ ] **Step 1:** `npm run build`. **Step 2:** Vérification manuelle. **Step 3:** Commit `feat(french-ranking): badges fiche patineur et validation des rapprochements`.

---

### Task 17: Contrôle de parité, documentation, suite complète

**Files:** Create (hors dépôt) `/Users/julien/.bb-tcp/thread-storage/thr_js7vew96a2/parity/check.py` ; Modify `CLAUDE.md`

- [ ] **Step 1:** Script hors dépôt : lit (lecture seule) `thr_xntk9tyrkm/roster_2026_27.json` et `medianes_2026_27.json`, construit des `Candidate` (niveau N/F/R/R3, exception D1 du prototype, `Rules(max_upgrade=1)`) et des `References`, lance `optimize` puis `propose_substitutes`, compare à `equipe_ideale.json` (total attendu ≈ 187,7 à 0,05 près, mêmes affectations ou ex-æquo de points) et à `remplacants.json`. Lancer avec `PYTHONPATH=backend backend/.venv/bin/python -I <script>`. Ne rien copier dans le dépôt. Si écart : `superpowers:systematic-debugging`.
- [ ] **Step 2:** `CLAUDE.md` : puce « France Clubs » dans l'architecture backend (noyau `services/france_clubs/`, routes `/api/france-clubs`, rapprochement `services/french_ranking/linking.py`), modèles ajoutés à la liste, `france_clubs` dans les routes, outil MCP.
- [ ] **Step 3:** Suite complète : `backend/.venv/bin/pytest -p no:cacheprovider` → tout vert ; `npm run test` et `npm run build` → OK.
- [ ] **Step 4:** Commit `docs: module France Clubs dans CLAUDE.md`. Ne pas pousser.
