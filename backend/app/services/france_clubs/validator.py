"""Validateur de composition France Clubs : points et non-conformités (Book chap. 4)."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Literal

from app.services.france_clubs.rules import allowed_divisions
from app.services.france_clubs.types import AGES, DIVISIONS, Candidate, Entry, References, Rules

MAX_TITULARS_PER_DIVISION = 6
MIN_TITULARS_PER_DIVISION = 2
MAX_TITULARS_PER_CATEGORY = 2
MAX_TITULARS_CLUB = 18
MAX_SUBSTITUTES_PER_DIVISION = 6

BOOK_COMPOSITION = "Book 4-D-1"
BOOK_POINTS = "Book 4-E-1"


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


def entry_points(score: float | None, entry: Entry, refs: References) -> float | None:
    """`round(10 × score / référence, 2)` ; None sans référence ; 0 sans score."""
    ref = refs.get((entry.division, entry.age_category, entry.gender))
    if not ref or ref <= 0:
        return None
    if score is None:
        return 0.0
    return round(10 * score / ref, 2)


def _category(entry: Entry) -> str:
    return f"{entry.age_category} {entry.gender}"


def _slot(entry: Entry) -> str:
    return f"{entry.division} · {_category(entry)}"


def _role_word(entry: Entry) -> str:
    return "titulaire" if entry.role == "titular" else "remplaçant(e)"


def _check_entry(c: Candidate, e: Entry, rules: Rules) -> list[Violation]:
    """Éligibilité d'un patineur (titulaire ou remplaçant) à sa case."""
    out: list[Violation] = []
    where = _slot(e)
    common = {"division": e.division, "category": _category(e), "skater_id": c.skater_id}

    # Sexe
    if c.gender is None or c.gender != e.gender:
        detail = "sexe inconnu" if c.gender is None else f"patineur de sexe {c.gender}"
        out.append(Violation(
            "sexe_incoherent", "error",
            f"{where} : {c.name} ne peut pas être placé(e) dans cette catégorie ({detail}).",
            book_ref=BOOK_COMPOSITION, **common))

    # Catégorie d'âge
    if c.age_category not in AGES:
        out.append(Violation(
            "categorie_inconnue", "error",
            f"{where} : catégorie d'âge France Clubs de {c.name} inconnue, à saisir.",
            book_ref=BOOK_COMPOSITION, **common))
    elif e.age_category in AGES:
        gap = AGES.index(e.age_category) - AGES.index(c.age_category)
        if gap < 0:
            out.append(Violation(
                "sous_classement", "error",
                f"{where} : {c.name} est {c.age_category} et ne peut pas patiner dans une "
                f"catégorie inférieure.",
                book_ref=BOOK_COMPOSITION, **common))
        elif gap > rules.max_upgrade:
            out.append(Violation(
                "surclassement", "warning",
                f"{where} : {c.name} ({c.age_category}) est surclassé(e) de {gap} catégories, "
                f"au-delà de la limite de {rules.max_upgrade} retenue.",
                book_ref=BOOK_COMPOSITION, **common))

    # Division selon la filière
    if e.division not in DIVISIONS:
        out.append(Violation(
            "division_hors_filiere", "error",
            f"{where} : division inconnue (D1, D2 ou D3 attendue).",
            book_ref=BOOK_COMPOSITION, **common))
    elif e.division not in allowed_divisions(c, rules):
        if c.level == "R3" and e.division == "D1":
            out.append(Violation(
                "r3_en_d1", "error",
                f"{where} : {c.name} est de niveau R3 et ne peut pas patiner en D1 sans "
                f"exception ni règle « R3 en D1 ».",
                book_ref=BOOK_COMPOSITION, **common))
        else:
            level = {"N": "national", "F": "fédéral"}.get(c.level or "", None)
            reason = f"de niveau {level}" if level else "de niveau inconnu"
            out.append(Violation(
                "division_hors_filiere", "error",
                f"{where} : {c.name} est {reason} et ne peut pas patiner en {e.division}.",
                book_ref=BOOK_COMPOSITION, **common))
    return out


def evaluate(candidates: dict[int, Candidate], composition: list[Entry],
             refs: References, rules: Rules) -> Evaluation:
    violations: list[Violation] = []
    entries: list[EntryResult] = []

    for e in composition:
        reference = refs.get((e.division, e.age_category, e.gender))
        if reference is not None and reference <= 0:
            reference = None
        c = candidates.get(e.skater_id)
        if c is None:
            violations.append(Violation(
                "patineur_inconnu", "error",
                f"{_slot(e)} : patineur n° {e.skater_id} absent de l'effectif retenu "
                f"(exclu ou inconnu).",
                division=e.division, category=_category(e), skater_id=e.skater_id))
            entries.append(EntryResult(e, reference, None))
            continue

        violations.extend(_check_entry(c, e, rules))
        if reference is None:
            violations.append(Violation(
                "reference_manquante", "error",
                f"{_slot(e)} : pas de score de référence pour cette case, {c.name} ne peut "
                f"pas y marquer de points.",
                division=e.division, category=_category(e), skater_id=c.skater_id,
                book_ref=BOOK_POINTS))
        elif c.score is None:
            violations.append(Violation(
                "score_manquant", "warning",
                f"{_slot(e)} : {c.name} n'a pas de score estimé, compté 0 point.",
                division=e.division, category=_category(e), skater_id=c.skater_id))
        entries.append(EntryResult(e, reference, entry_points(c.score, e, refs)))

    violations.extend(_structure_violations(candidates, composition, rules))

    divisions: dict[str, dict] = {
        d: {"points": 0.0, "titulars": 0, "substitutes": 0} for d in DIVISIONS}
    for r in entries:
        d = divisions.setdefault(
            r.entry.division, {"points": 0.0, "titulars": 0, "substitutes": 0})
        if r.entry.role == "titular":
            d["titulars"] += 1
            d["points"] = round(d["points"] + (r.points or 0.0), 2)
        else:
            d["substitutes"] += 1
    total = round(sum(d["points"] for d in divisions.values()), 2)
    return Evaluation(entries=entries, divisions=divisions, total=total, violations=violations)


def _name(candidates: dict[int, Candidate], skater_id: int) -> str:
    c = candidates.get(skater_id)
    return c.name if c else f"Patineur n° {skater_id}"


def _structure_violations(candidates: dict[int, Candidate], composition: list[Entry],
                          rules: Rules) -> list[Violation]:
    out: list[Violation] = []
    titulars = [e for e in composition if e.role == "titular"]
    subs = [e for e in composition if e.role == "substitute"]

    tit_per_div = Counter(e.division for e in titulars)
    for division, n in sorted(tit_per_div.items()):
        if n > MAX_TITULARS_PER_DIVISION:
            out.append(Violation(
                "max_titulaires_division", "error",
                f"{division} : {n} titulaires, {MAX_TITULARS_PER_DIVISION} maximum par division.",
                division=division, book_ref=BOOK_COMPOSITION))
        elif n < MIN_TITULARS_PER_DIVISION:
            out.append(Violation(
                "min_titulaires_division", "error",
                f"{division} : {n} titulaire, {MIN_TITULARS_PER_DIVISION} minimum pour engager "
                f"la division.",
                division=division, book_ref=BOOK_COMPOSITION))

    engaged = [d for d in DIVISIONS if d in rules.engaged_divisions]
    for division in sorted(tit_per_div):
        if division in DIVISIONS and division not in engaged:
            out.append(Violation(
                "division_non_engagee", "warning",
                f"{division} n'est pas engagée (équipe engagée sur "
                f"{', '.join(engaged) or 'aucune division'}) : ses points sont comptés ici "
                f"mais ne le seraient pas en compétition.",
                division=division, book_ref=BOOK_COMPOSITION))

    per_cat = Counter((e.division, _category(e)) for e in titulars)
    for (division, category), n in sorted(per_cat.items()):
        if n > MAX_TITULARS_PER_CATEGORY:
            out.append(Violation(
                "max_par_categorie", "error",
                f"{division} · {category} : {n} titulaires, {MAX_TITULARS_PER_CATEGORY} maximum "
                f"par catégorie.",
                division=division, category=category, book_ref=BOOK_COMPOSITION))

    if len(titulars) > MAX_TITULARS_CLUB:
        out.append(Violation(
            "max_titulaires_club", "error",
            f"{len(titulars)} titulaires au total, {MAX_TITULARS_CLUB} maximum par club.",
            book_ref=BOOK_COMPOSITION))

    for division, n in sorted(Counter(e.division for e in subs).items()):
        if n > MAX_SUBSTITUTES_PER_DIVISION:
            out.append(Violation(
                "max_remplacants_division", "error",
                f"{division} : {n} remplaçants, {MAX_SUBSTITUTES_PER_DIVISION} maximum par "
                f"division.",
                division=division, book_ref=BOOK_COMPOSITION))

    tit_divisions: dict[int, list[str]] = defaultdict(list)
    for e in titulars:
        if e.division not in tit_divisions[e.skater_id]:
            tit_divisions[e.skater_id].append(e.division)
    for skater_id, divs in tit_divisions.items():
        if len(divs) > 1:
            out.append(Violation(
                "titulaire_plusieurs_divisions", "error",
                f"{_name(candidates, skater_id)} est titulaire dans plusieurs divisions "
                f"({', '.join(divs)}) : une seule autorisée.",
                skater_id=skater_id, book_ref=BOOK_COMPOSITION))

    per_div_skater = Counter((e.division, e.skater_id) for e in composition)
    for (division, skater_id), n in per_div_skater.items():
        if n > 1:
            out.append(Violation(
                "doublon_division", "error",
                f"{division} : {_name(candidates, skater_id)} apparaît {n} fois dans la "
                f"division (titulaire, remplaçant ou plusieurs catégories).",
                division=division, skater_id=skater_id, book_ref=BOOK_COMPOSITION))
    return out
