"""Règles France Clubs : catégories d'âge, niveaux, éligibilité, clés de référence."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from app.services.france_clubs.types import AGES, DIVISIONS, Candidate, Gender, Level, Rules

_SEASON = re.compile(r"^(\d{4})-(\d{4})$")

# Âge minimal (en années au 1er juillet de la saison) de chaque catégorie, de la plus âgée
# à la plus jeune (Book chap. 4-D-1). Poussin = en dessous de Benjamin.
_AGE_FLOORS: tuple[tuple[int, str], ...] = (
    (19, "Senior"), (16, "Junior"), (13, "Novice"), (10, "Minime"), (8, "Benjamin"),
)

_AGE_PLURAL = {
    "Poussin": "Poussins", "Benjamin": "Benjamins", "Minime": "Minimes",
    "Novice": "Novices", "Junior": "Juniors", "Senior": "Seniors",
}
_PLURAL_AGE = {v: k for k, v in _AGE_PLURAL.items()}
_GENDER_WORD = {"F": "dames", "H": "messieurs"}
_WORD_GENDER = {v: k for k, v in _GENDER_WORD.items()}


def season_start_year(season: str) -> int:
    match = _SEASON.match(season or "")
    if not match or int(match.group(2)) != int(match.group(1)) + 1:
        raise ValueError(f"Saison invalide : {season!r} (format attendu : AAAA-AAAA)")
    return int(match.group(1))


def previous_season(season: str) -> str:
    y = season_start_year(season)
    return f"{y - 1}-{y}"


def age_category(birth: date, season: str) -> str:
    y = season_start_year(season)
    for years, category in _AGE_FLOORS:
        if birth < date(y - years, 7, 1):
            return category
    return "Poussin"


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower().strip()


def _level_from_skating(skating_level: str | None) -> Level | None:
    if not skating_level:
        return None
    s = skating_level.strip()
    if s == "National":
        return "N"
    if s == "Fédéral":
        return "F"
    if s.startswith("R3"):
        return "R3"
    if s in ("R1", "R2"):
        return "R"
    return None


def level_from(skating_level: str | None, filiere: str | None) -> Level | None:
    """Niveau de la saison : filière nationale/fédérale prioritaire, sinon précisée par le score."""
    fil = _fold(filiere) if filiere else ""
    if fil.startswith("nation"):
        return "N"
    if fil.startswith("fede"):
        return "F"
    from_score = _level_from_skating(skating_level)
    if fil.startswith("region"):
        return from_score if from_score in ("R", "R3") else "R"
    return from_score


def allowed_divisions(c: Candidate, rules: Rules) -> tuple[str, ...]:
    if c.level == "N":
        return ("D1",)
    if c.level == "F":
        return ("D1", "D2")
    if c.level == "R":
        return DIVISIONS
    if c.level == "R3":
        return DIVISIONS if (rules.allow_r3_in_d1 or c.d1_exception) else ("D2", "D3")
    return ()


def allowed_ages(c: Candidate, rules: Rules) -> tuple[str, ...]:
    if c.age_category not in AGES:
        return ()
    i = AGES.index(c.age_category)
    return AGES[i : i + max(0, rules.max_upgrade) + 1]


def reference_key(age: str, gender: Gender) -> str:
    return f"{_AGE_PLURAL[age]} {_GENDER_WORD[gender]}"


def parse_reference_key(key: str) -> tuple[str, Gender] | None:
    parts = (key or "").split()
    if len(parts) != 2 or parts[0] not in _PLURAL_AGE or parts[1] not in _WORD_GENDER:
        return None
    return _PLURAL_AGE[parts[0]], _WORD_GENDER[parts[1]]  # type: ignore[return-value]
