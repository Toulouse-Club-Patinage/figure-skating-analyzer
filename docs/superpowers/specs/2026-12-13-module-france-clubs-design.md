# Module France Clubs — équipe idéale, remplaçants, scénarios

Maquettes (données fictives) : [`2026-12-13-france-clubs-maquettes/`](2026-12-13-france-clubs-maquettes/)
— `references.html` et `patineurs.html` font foi ; pour Équipe, Scénarios et la fiche
patineur, voir `ensemble-v1.html` (sections 3 à 5 ; ses sections 1 et 2 sont remplacées).

## Pourquoi

Préparer les Championnats de France des Clubs (Book CSNPA 2026-2027, chap. 4) :
savoir quelle équipe aligner pour maximiser les points du club, qui mettre en
remplaçant, et tester des variantes en sachant tout de suite si elles respectent le
règlement. Aujourd'hui cela se fait à la main ou avec un script ponctuel (prototype
du fil `thr_xntk9tyrkm`, total ≈ 187,7 pts pour le TCP 2026-27). Utilisateurs :
entraîneurs et bureau.

## Objectifs

1. Références par division × catégorie : par défaut la valeur **CSNPA** ; une
   bascule par case la remplace par le calcul de la saison (service existant).
2. Score estimé (libre) de chaque patineur du club, ajustable par l'entraîneur.
3. Équipe idéale (optimum exact) sous les contraintes du Book.
4. Remplaçants (6 max par division) avec coulissage.
5. Bac à sable : modifier l'équipe, validation et points recalculés à chaque geste ;
   scénarios nommés, enregistrés et comparés.
6. Rapprochement **générique** patineur ↔ French Ranking, réutilisable ailleurs
   (fiche patineur en premier).

## Non-objectifs (v1)

- Couples (catégories Couples D1) : ignorés par l'optimiseur et le validateur.
- Gestion des inscriptions réelles (envoi à la CSNPA, PDF d'engagement).
- Classement des autres clubs / projection du challenge.
- Saisie libre d'une valeur de référence : seulement CSNPA ou calcul.

## Anti-objectifs

- Exposer une date de naissance (mineurs) dans l'UI, l'API, le MCP ou les tests.
  Seule la catégorie d'âge déduite sort du backend.
- Réimplémenter le calcul des références : on appelle `compute_reference_scores`.
- Coder les règles du Book deux fois (pas de validateur TypeScript).

## Approches envisagées

- **A. Calcul côté serveur, sans brouillon persistant — retenue.** Noyau Python pur
  (estimer, optimiser, remplaçants, valider) + route `evaluate` appelée à chaque
  geste ; on ne persiste que les réglages partagés (bascules, curseurs, règles) et
  les scénarios nommés.
- B. Brouillon d'équipe persistant à chaque geste : survit au rechargement, mais plus
  de tables, concurrence entre entraîneurs, doublon avec les scénarios.
- C. Validation/optimisation en TypeScript : instantané, mais règles en double et
  inutilisables par le MCP.

Choix de Julien : A. Une alerte « modifications non enregistrées » protège la
composition en cours (perdue au rechargement sinon) : fenêtre de confirmation modale
avant de changer de saison, de proposer l'équipe idéale, d'ouvrir un scénario, de
suivre un lien interne (barre latérale comprise) ou de se déconnecter ;
`beforeunload` pour le rechargement et la fermeture de l'onglet. Le bouton Précédent
du navigateur n'est pas couvert.

## Règles métier

### Catégories d'âge France Clubs

Saison `Y-(Y+1)`, référence au 1er juillet (Book chap. 4-D-1, mêmes bornes que le
prototype) :

| Catégorie | Né(e) |
|---|---|
| Senior | avant le 01/07/(Y−19) |
| Junior | du 01/07/(Y−19) au 30/06/(Y−16) |
| Novice | du 01/07/(Y−16) au 30/06/(Y−13) |
| Minime | du 01/07/(Y−13) au 30/06/(Y−10) |
| Benjamin | du 01/07/(Y−10) au 30/06/(Y−8) |
| Poussin | à partir du 01/07/(Y−8) |

Attention : ce ne sont pas les bornes des catégories nationales individuelles
(National Junior = 13-19 ans). Date de naissance : cache French Ranking via le
rapprochement ; à défaut, catégorie saisie à la main par patineur.

Surclassement : autorisé (Book), **une catégorie au-dessus au plus** (décision du
club, ce n'est pas un réglage). Le validateur : catégorie inférieure → erreur ;
surclassement de plus d'une catégorie → erreur.

### Niveau et divisions possibles

| Niveau (filière) | Divisions |
|---|---|
| National | D1 |
| Fédéral | D1, D2 |
| Régional (R1, R2, R3 A/B/C ; **R1 Minime compris**) | D1, D2, D3 (toujours possible, ni règle ni exception) |

Un seul niveau régional : R1, R2 et R3 sont confondus (décision du club, 2026-12-13).
Niveau de la saison : filière du French Ranking (Nationale/Fédérale/Régionale, y compris
« Régional 1/2/3 »), sinon déduit du `skating_level` du score le plus récent de la saison
en cours (sinon de la précédente). Surchargeable à la main (N, F ou R ; une ancienne
surcharge « R3 » est lue comme R).

Attention : pour l'**éligibilité**, les R1 Minimes sont régionaux ; pour le **calcul
des références** (service existant), leurs scores comptent en D2. Les deux ne se
contredisent pas.

### Composition (validateur)

Chaque violation : `{rule, severity: error|warning, division, category, skater_id, message, book_ref}`.
Messages en français, explicites. Règles :

| Règle | Gravité |
|---|---|
| Division hors filière (N hors D1, F en D3) | erreur |
| Catégorie inférieure à la catégorie d'âge | erreur |
| Surclassement de plus d'une catégorie | erreur |
| Plus de 6 titulaires dans une division | erreur |
| Moins de 2 titulaires dans une division engagée (≥ 1 titulaire = engagée) | erreur |
| Titulaire dans une division hors `engaged_divisions` (points comptés quand même) | avertissement |
| Plus de 2 titulaires par catégorie (âge × sexe) dans une division | erreur |
| Plus de 18 titulaires au total | erreur |
| Plus de 6 remplaçants dans une division | erreur |
| Patineur titulaire dans plus d'une division | erreur |
| Patineur deux fois dans la même division (titulaire + remplaçant, ou 2 catégories) | erreur |
| Sexe de la case différent de celui du patineur | erreur |
| Catégorie d'âge du patineur inconnue | erreur |
| Pas de référence pour la case | erreur |
| Patineur sans score estimé (compte 0 pt) | avertissement |

Un remplaçant est engagé dans une catégorie (âge × sexe) d'une division et doit y être
éligible (mêmes règles de niveau et d'âge). Un même patineur peut être remplaçant dans
plusieurs divisions, et remplaçant dans une division où il n'est pas titulaire
(coulissage).

Rappel affiché sous les remplaçants (pas une règle vérifiée) : changement de division
ou de catégorie jusqu'à la parution des horaires prévisionnels, puis seulement dans la
même catégorie jusqu'à 48 h avant le premier jour (Book 4-D-1).

### Points

`points = 10 × score estimé / référence de la case (division, âge, sexe)`, arrondi à
2 décimales. Total division = somme des titulaires ; total club = somme des divisions.

### Références

Pour chaque case : `csnpa` = `AppSettings.default_team_medians` (à défaut
`DEFAULT_MEDIANS`) ; `auto` = `mean` et `count` de `compute_reference_scores(season,
default_until(season))`. Mode par case `csnpa` (défaut) ou `auto`. `auto` impossible
si `count = 0` (bascule inactive) ; ⚠ sur une case **en mode auto** si `count < reliability_threshold` (défaut 8),
info-bulle « Calcul peu fiable : seulement n scores… ». Libellé UI : **CSNPA**, jamais
« Paramètres ».

### Score estimé d'un patineur

Scores pris en compte : programmes libres (`segment = FS`, `total_score` non nul) du
patineur, hors catégories adultes, toutes compétitions (France Clubs incluses).

- Saison précédente : moyenne pondérée, poids = mois écoulés depuis septembre
  (septembre = 1 … juin = 10, minimum 1), date = `event_date` sinon date de compétition.
- Saison en cours : moyenne simple.
- Mélange : 50/50 si même niveau (N / F / R) **et** même catégorie d'âge France
  Clubs que la saison précédente ; sinon saison en cours seule ; saison précédente
  seule s'il n'a pas encore patiné cette saison ; aucun score → pas d'estimation.
- Niveau et catégorie de la saison précédente : déduits de ses scores (`skating_level`)
  et de la date de naissance appliquée à la saison précédente.

L'UI ne détaille pas le calcul : un curseur se place sur la valeur auto (repère gris,
info-bulle d'une ligne), l'entraîneur le déplace (valeur « ajustée »), ↺ revient au
calcul. Bornes : 0 à 1,5 × la plus haute référence des divisions possibles.

## Algorithmes

### Équipe idéale (exact)

Flot de coût maximal (plus courts chemins successifs, Python pur, aucune dépendance) :
source → patineur (cap 1) → case (division, âge, sexe) (cap 1, gain = points) → division
(cap 2 par case) → puits (cap 6 par division). Options d'un patineur : divisions
possibles × sa catégorie d'âge et celle au-dessus, références effectives.

Divisions engagées : réglage `engaged_divisions` (défaut D1/D2/D3, nécessaire pour
le challenge). Les divisions non engagées n'ont pas d'arc vers le puits. Minimum 2 par
division engagée : l'arc division → puits est dédoublé (2 unités avec un bonus M très
grand, 4 unités sans bonus). Chaque sous-ensemble non vide des divisions engagées
(7 au plus) est résolu ; on garde la solution qui remplit le plus de divisions (≥ 2
titulaires chacune), puis le plus de points ; les divisions engagées non remplies sont
signalées (`shortfalls`). 18 max = 3 × 6, automatique.

Priorité de division (réglage `priority_division`, défaut aucune ; décision du club,
2026-12-13) : avec une priorité, on maximise d'abord les points de cette division, puis
le total (gain de la division prioritaire multiplié par 10⁶ dans le flot ; coûts entiers
en centièmes de point). Le remplissage des divisions reste le premier critère. Le
classement face aux autres clubs (points challenge du chap. 4-E) n'est pas optimisé :
les totaux adverses sont trop incertains ; la priorité laisse le coach choisir la
stratégie.

### Remplaçants

Heuristique gloutonne du prototype (`scripts/subs.py`), par division : pour chaque
titulaire, valeur de recours d'un candidat = points qu'il ferait dans la catégorie
libérée (catégorie choisie sous la contrainte des 2 par catégorie). Si le candidat est
titulaire d'une division inférieure (coulissage vers le haut seulement : un titulaire de
D1 n'est jamais remplaçant en D2 ou D3, un titulaire de D2 jamais en D3) : gain − ses points actuels + meilleur
recomblement de sa place par un non-titulaire (cascade d'un niveau). On ajoute jusqu'à
6 remplaçants maximisant Σ (meilleur recours + 0,5 × deuxième recours) par titulaire.
Sortie : catégorie d'engagement, titulaires couverts, cascade éventuelle.

## Données

Nouvelles tables (création auto via `Base.metadata`, colonnes ajoutées via le mécanisme
existant de `database.py`) :

- `france_clubs_seasons` : `season` (unique), `reference_modes` JSON
  (`{"Novices dames": {"D2": "auto"}}`), `rules` JSON (`engaged_divisions`=[D1,D2,D3], `reliability_threshold`=8, `priority_division`=null ; les
  anciennes clés `allow_r3_in_d1` et `max_upgrade` sont ignorées).
- `france_clubs_skater_settings` : `season`, `skater_id`, `included` (null = défaut),
  `score_override`, `age_category_override`, `gender_override`, `level_override`,
  `d1_exception` (obsolète, plus utilisée) ; unique (`season`, `skater_id`).
- `france_clubs_scenarios` : `season`, `name`, `created_by`, timestamps, `payload` JSON
  = instantané `{composition, reference_modes, score_overrides, rules}`.
  `composition` = liste `{skater_id, division, age_category, gender, role: titular|substitute}`.
- `french_ranking_link_candidates` : `licence_number`, `skater_id`, `status`
  (`pending`/`ignored`), timestamps — file de validation admin.

Les bascules et curseurs du moment sont **partagés** (persistés par saison) ;
charger un scénario les remplace dans l'écran Équipe sans écraser les réglages
partagés, sauf action explicite « Appliquer aux réglages ».

### Patineurs considérés

Patineurs ayant au moins un score sous le sigle du club (`Score.club` ou
`Skater.club` = `club_short`) sur la saison en cours ou précédente, plus les patineurs
rapprochés d'une entrée French Ranking du club (`is_club_member`). `included` par
défaut : licence compétition au French Ranking ou score cette saison. Le Book exige un
classement au French Ranking : badge sur la ligne si non rapproché.

## Rapprochement French Ranking (générique)

Service `services/french_ranking/linking.py`, réutilisant `resolve_skater` :
pour chaque entrée du cache appartenant au club, `exact` → `Skater.licence_number`
renseigné s'il est vide ; `ambiguous` → candidat `pending` ; `absent` → rien (pas de
création de patineur). Déclenché par le bouton admin « Retélécharger et rapprocher »
(Administration › Général › Classement national), qui retélécharge d'abord le classement
depuis l'URL configurée (502 et classement précédent conservé si le téléchargement
échoue), et après chaque rafraîchissement du cache. La même section affiche l'URL
utilisée, la date du dernier téléchargement et le nombre de licences
(`GET /api/admin/french-ranking/status`). Fiche patineur : badge French Ranking (licence,
filière, catégorie France Clubs de la saison), jamais la date de naissance.

## API

Toutes sous `/api/france-clubs` ; lecture : admin, coach, reader ; écriture : admin,
coach ; `skater` refusé. `season` par défaut = `AppSettings.current_season`.

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/{season}/references` | cases : `csnpa`, `auto {mean, count}`, `mode`, `effective`, `reliable` |
| PUT | `/{season}/references/modes` | bascules |
| GET/PUT | `/{season}/rules` | règles de la saison |
| GET | `/{season}/skaters` | patineurs : catégorie FC, sexe, niveau, divisions possibles, `auto_score` + explication courte, `score_override`, `effective_score`, `linked` |
| PUT | `/{season}/skaters/{skater_id}` | surcharges (null = retour auto) |
| POST | `/{season}/optimize` | équipe idéale (+ remplaçants) ; accepte en option `reference_modes`, `score_overrides`, `rules` |
| POST | `/{season}/substitutes` | remplaçants pour une composition donnée |
| POST | `/{season}/evaluate` | `{composition, reference_modes?, score_overrides?, rules?}` → points par entrée/division/total, violations, écart à l'optimum |
| GET/POST | `/{season}/scenarios` | liste (avec totaux et nb d'erreurs) / création |
| GET/PUT/DELETE | `/{season}/scenarios/{id}` | détail / renommer-remplacer / supprimer |

Rapprochement : `POST /api/admin/french-ranking/link`, `GET
/api/admin/french-ranking/link-candidates`, `POST …/{id}/accept|ignore` (admin).
Fiche patineur : champ `french_ranking` ajouté à la réponse existante.

## Écrans

Nouvel onglet **France Clubs** dans `ClubTabBar` (`/club/france-clubs`), visible
admin/coach/reader, trois sous-onglets (l'ancien onglet Patineurs est fusionné dans
Équipe) :

1. **Références** — maquette `references.html`.
2. **Équipe** — trois colonnes D1/D2/D3, titulaires puis remplaçants ; « Proposer
   l'équipe idéale », « Proposer les remplaçants », glisser-déposer entre divisions,
   clic sur une carte → mini-carte : curseur du score de référence (réglage partagé du
   patineur, inactif quand un scénario est ouvert), interrupteur « Surclasser », rôle,
   déplacement ; un crayon déplie la fiche (catégorie d'âge, sexe, niveau). Patineur
   surclassé marqué ↑. « Hors équipe » : inclus non placés (même mini-carte + Exclure),
   puis « Exclus (n) » repliés avec Inclure ; badge « non rapproché » French Ranking ; total, totaux par division, écart à
   l'optimum, panneau des non-conformités ; rappel du Book ; « Enregistrer le
   scénario… » ; alerte avant de quitter avec des modifications.
3. **Scénarios** — liste (total, D1/D2/D3, état), sélection de deux → différences
   (entrées/sorties, références et scores qui diffèrent).

Kinetic Lens, Tailwind seul, texte en français, scores en `font-mono`. Glisser-déposer :
HTML5 natif (pas de nouvelle bibliothèque).

## MCP

Un outil en lecture `france_clubs_ideal_team(season)` (saison obligatoire, format
`AAAA-AAAA`) → `GET /api/france-clubs/{season}/ideal-team` avec les réglages partagés
(composition, remplaçants, évaluation, noms des patineurs) ; ajout à la liste blanche de
lecture de `loopback.py` (`^/api/france-clubs/\d{4}-\d{4}/ideal-team$`) ; refusé au rôle
`skater`. Mise à jour du glossaire.

## Tests

- TDD, pytest (`backend/.venv/bin/pytest -p no:cacheprovider` dans le sandbox bb).
- Noyau pur testé sans base : catégories d'âge (bornes du 1er juillet), éligibilité,
  estimation (pondération, 50/50, bascules), flot (optimum vérifié par force brute sur
  de petits effectifs, minimum 2), remplaçants, chaque règle du validateur.
- Routes : droits par rôle, persistance, scénarios.
- Données **fictives** uniquement ; aucune donnée de `roster_2026_27.json`/`team.py`
  dans le dépôt.
- Contrôle de parité **hors dépôt** (thread storage) : un script donne au noyau les
  estimations et références du prototype et compare à `equipe_ideale.json`
  (≈ 187,7) et `remplacants.json`. Avec les références recalculées par le service, le
  total différera : le prototype calculait D2 Poussins/Benjamins sur les R2 et
  regroupait les R2 Junior/Junior-Senior en D3, ce que le service ne fait pas.
- Frontend : vitest pour la logique pure éventuelle (diff de scénarios).

## Laissé au constructeur

- Découpage exact des modules (`services/france_clubs/…`), noms internes.
- Valeur de M, tolérances numériques.
- Programme unique (Poussins/Benjamins) : vérifier qu'il est bien stocké en `FS` ;
  sinon l'inclure explicitement.
- Mise en forme fine des cartes et des messages.

## Appels faits par Claude (à vérifier par Julien)

- Rôles : admin/coach écrivent, reader lit, skater refusé.
- Couples hors périmètre v1.
- Titulaire dans une seule division ; remplaçant possible dans plusieurs.
- Surclassement d'une catégorie au plus ; au-delà, erreur.
- Bascules et curseurs partagés entre utilisateurs ; scénarios = instantanés.
- Curseur 0 → 1,5 × référence max ; pas de commentaire sur l'ajustement.
- Pas de création automatique de patineur lors du rapprochement French Ranking.
- Valeurs CSNPA = `default_team_medians` actuel (sans dimension saison).
