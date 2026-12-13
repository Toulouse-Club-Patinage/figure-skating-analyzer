from datetime import date

import pytest

from app.services.france_clubs.rules import (
    age_category,
    allowed_ages,
    allowed_divisions,
    level_from,
    parse_reference_key,
    previous_season,
    reference_key,
    season_start_year,
)
from app.services.france_clubs.types import DIVISIONS, Candidate, Rules


def cand(**kw) -> Candidate:
    base = dict(skater_id=1, name="Test", age_category="Minime", gender="F", level="R", score=30.0)
    base.update(kw)
    return Candidate(**base)


@pytest.mark.parametrize("birth,expected", [
    (date(2007, 6, 30), "Senior"), (date(2007, 7, 1), "Junior"),
    (date(2010, 6, 30), "Junior"), (date(2010, 7, 1), "Novice"),
    (date(2013, 6, 30), "Novice"), (date(2013, 7, 1), "Minime"),
    (date(2016, 6, 30), "Minime"), (date(2016, 7, 1), "Benjamin"),
    (date(2018, 6, 30), "Benjamin"), (date(2018, 7, 1), "Poussin"),
])
def test_age_category_2026_2027(birth, expected):
    assert age_category(birth, "2026-2027") == expected


def test_age_category_depend_de_la_saison():
    assert age_category(date(2010, 3, 1), "2026-2027") == "Junior"
    assert age_category(date(2010, 3, 1), "2025-2026") == "Novice"


@pytest.mark.parametrize("lvl,fil,expected", [
    (None, "Nationale", "N"), ("R2", "Fédérale", "F"), ("R1", "Régionale", "R"),
    ("R3 B", "Régionale", "R3"), ("R3 A", None, "R3"), ("National", None, "N"),
    ("Fédéral", None, "F"), (None, None, None), ("R2", None, "R"),
    ("R1", "REGIONALE", "R"), (None, "Régionale", "R"),
])
def test_level_from(lvl, fil, expected):
    assert level_from(lvl, fil) == expected


def test_allowed_divisions():
    assert allowed_divisions(cand(level="N"), Rules()) == ("D1",)
    assert allowed_divisions(cand(level="F"), Rules()) == ("D1", "D2")
    assert allowed_divisions(cand(level="R"), Rules()) == DIVISIONS
    assert allowed_divisions(cand(level="R3"), Rules()) == ("D2", "D3")
    assert allowed_divisions(cand(level="R3", d1_exception=True), Rules()) == DIVISIONS
    assert allowed_divisions(cand(level="R3"), Rules(allow_r3_in_d1=True)) == DIVISIONS
    assert allowed_divisions(cand(level=None), Rules()) == ()


def test_allowed_ages():
    assert allowed_ages(cand(age_category="Minime"), Rules()) == ("Minime", "Novice")
    assert allowed_ages(cand(age_category="Senior"), Rules()) == ("Senior",)
    assert allowed_ages(cand(age_category=None), Rules()) == ()
    assert allowed_ages(cand(age_category="Minime"), Rules(max_upgrade=0)) == ("Minime",)
    assert allowed_ages(cand(age_category="Novice"), Rules(max_upgrade=5)) == ("Novice", "Junior", "Senior")


def test_reference_key_roundtrip():
    assert reference_key("Novice", "F") == "Novices dames"
    assert reference_key("Senior", "H") == "Seniors messieurs"
    assert parse_reference_key("Juniors messieurs") == ("Junior", "H")
    assert parse_reference_key("Poussins dames") == ("Poussin", "F")
    assert parse_reference_key("Couples novices") is None
    assert parse_reference_key("n'importe quoi") is None


def test_saisons():
    assert season_start_year("2026-2027") == 2026
    assert previous_season("2026-2027") == "2025-2026"
    with pytest.raises(ValueError):
        season_start_year("2026")
    with pytest.raises(ValueError):
        season_start_year("2026-2028")
