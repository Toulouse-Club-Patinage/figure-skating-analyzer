# MCP — scores de référence France Clubs

## Pourquoi

Les points France Clubs valent `10 × score / score de référence` (`services/team_scoring.py`).
Ces références sont aujourd'hui saisies à la main (valeurs 2025-2026 codées dans
`DEFAULT_MEDIANS`, surcharge admin par compétition). On veut que Claude, via le MCP
SkateLab, puisse les recalculer à partir des données importées, les expliquer et les
vérifier.

## Règle (CSNPA Book 2026-2027, chap. 4-E-1)

Par division et par catégorie (âge × sexe, couples compris), score **moyen** du
**programme libre** sur les compétitions de la saison en cours, publié en décembre :

| Division | Compétitions | Niveau de catégorie |
|---|---|---|
| D1 | TDF (blocs A et B) | National |
| D2 | Tournois fédéraux, jusqu'en décembre | Fédéral |
| D3 | Compétitions régionales, jusqu'en décembre | Régional |

Précision de Julien : en D3 comptent R1 (sauf Minimes), R2 et R3 ; les R1 Minimes comptent en D2.

Le Book dit « moyen » ; l'appli parle de « médianes ». On renvoie les deux.

## Objectifs

- Parcourir les données brutes : compétitions d'une saison → catégories d'une
  compétition → scores d'une catégorie.
- Un outil de calcul côté serveur, exact et reproductible, qui détaille ce qu'il a retenu.

## Non-objectifs

- Écrire les valeurs calculées dans les médianes de l'appli (`default_team_medians`) :
  suite possible, pas dans ce lot.
- Distinguer les blocs A et B des TDF : SkateLab ne les connaît pas, tous les TDF comptent.
- Modifier l'interface web.

## Approches

- **A. Données brutes seulement** — Claude calcule. Écartée : moyenne sur des centaines
  de scores, nombreuses pages, résultat non reproductible.
- **B. Données brutes + outil de calcul** — **retenue** par Julien.

## Conception

Les outils restent des appels in-process aux routes (`loopback.api_get`), les droits sont
ceux des routes ; les nouvelles routes sont ajoutées à `ALLOWED_PATHS`.

1. **`list_competitions`** (existe) : saison + `competition_type` (`tdf`, `tf`, `cr`…)
   déjà renvoyés. On ajoute un filtre facultatif `competition_type`.
2. **`list_competition_categories(competition_id)`** — nouvelle route
   `GET /api/competitions/{id}/categories` : pour chaque catégorie, nom brut, niveau,
   âge, sexe, segments présents, nombre de patineurs. Visibilité = `visible_competition_ids`.
   Corrige au passage la description de `get_competition`, qui promet des catégories absentes.
3. **`list_category_scores(competition_id, category, segment=None, limit)`** — route
   existante `GET /api/scores/` avec un nouveau filtre `category`. Rang, patineur, club,
   TSS/TES/PCS/déductions ; éléments et PDF retirés. Droits inchangés (un compte skater
   ne voit que les compétitions de ses patineurs, composantes en total pour les autres).
4. **`france_clubs_reference_scores(season, until=None)`** — nouvelle route
   `GET /api/stats/france-clubs-reference`, refusée au rôle skater (comme `benchmarks`).
   - Scores du segment libre (FS), `total_score` non nul, de la saison.
   - D1 : compétitions `tdf`, niveau National ; D2 : `tf`, Fédéral, plus R1 Minimes des `cr` ;
     D3 : `cr`, R1 (sauf Minimes), R2, R3 A/B/C.
   - `until` : date limite (défaut : 31 décembre de la première année de la saison),
     appliquée aux trois divisions.
   - Regroupement par clé « Minimes dames » / division via `_build_median_key` de
     `team_scoring.py`, pour coller au tableau du Book et aux médianes de l'appli.
   - Par case : moyenne, médiane, nombre de scores, compétitions retenues, et la valeur
     actuellement utilisée par l'appli (défauts) pour comparaison.
   - Liste à part des scores écartés faute de clé ou de division reconnue.

Glossaire MCP (`glossary.md`) complété : score de référence, divisions, règle du Book.

## Vérification

- Tests backend : filtres et droits des routes, regroupement et calcul (jeu de scores
  connu), outils MCP via `mcp_http`.
- Contrôle réel : recalcul 2025-2026 comparé aux valeurs `DEFAULT_MEDIANS` (et au
  tableau publié par la CSNPA si on le récupère) pour savoir si c'est la moyenne ou la
  médiane qui correspond.

## Laissé au constructeur

- Valeur exacte du segment libre en base (`FS`) et des niveaux (`National`, `Fédéral`,
  `Régional`) : à confirmer sur les données.
- Pagination de `list_category_scores` (`_page`, limite 200).
- Mise à jour du skill `tcp-skatelab:skatelab-usage` (dépôt du plugin, hors de ce dépôt).
