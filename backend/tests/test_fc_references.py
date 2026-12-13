"""Réglages persistés France Clubs et références effectives (CSNPA ou calcul)."""

from datetime import date

import pytest
from sqlalchemy import select

from app.models.app_settings import AppSettings
from app.models.competition import Competition
from app.models.france_clubs import FranceClubsSeason, FranceClubsSkaterSetting
from app.models.score import Score
from app.models.skater import Skater
from app.services.france_clubs import settings_store
from app.services.france_clubs.references import reference_cells, to_references
from app.services.france_clubs.types import Rules
from app.services.team_scoring import DEFAULT_MEDIANS

SEASON = "2026-2027"
KEY = "Novices dames"


async def _seed_scores(db_session, totals: list[float]) -> None:
    comp = Competition(
        name="TDF fictif", url="http://t/tdf", date=date(2026, 11, 15),
        season=SEASON, competition_type="tdf",
    )
    db_session.add(comp)
    await db_session.flush()
    for i, total in enumerate(totals):
        sk = Skater(first_name=f"P{i}", last_name="FICTIF", club="AUTRE")
        db_session.add(sk)
        await db_session.flush()
        db_session.add(Score(
            competition_id=comp.id, skater_id=sk.id, segment="FS",
            category="National Novice Femme", total_score=total,
            skating_level="National", age_group="Novice", gender="Femme",
        ))
    await db_session.commit()


def _cell(cells, key, division):
    found = [c for c in cells if c.key == key and c.division == division]
    assert len(found) == 1, found
    return found[0]


async def test_par_defaut_csnpa(db_session):
    cells = await reference_cells(db_session, SEASON, {}, 8)
    c = _cell(cells, KEY, "D1")
    assert c.mode == "csnpa" and c.csnpa == DEFAULT_MEDIANS[KEY]["D1"]
    assert c.effective == DEFAULT_MEDIANS[KEY]["D1"]
    assert c.auto_mean is None and c.auto_count == 0 and c.reliable is False
    # une ligne par clé × division du CSNPA, couples compris
    assert len(cells) == sum(len(v) for v in DEFAULT_MEDIANS.values())
    assert _cell(cells, "Couples novices", "D1").effective == 41.54


async def test_bascule_auto(db_session):
    totals = [40.0, 42.0, 44.0, 46.0, 48.0, 50.0, 52.0, 54.0, 56.0]
    await _seed_scores(db_session, totals)
    cells = await reference_cells(db_session, SEASON, {KEY: {"D1": "auto"}}, 8)
    c = _cell(cells, KEY, "D1")
    assert c.mode == "auto" and c.auto_count == 9 and c.reliable is True
    assert c.auto_mean == 48.0 and c.effective == 48.0
    # une autre case reste CSNPA
    assert _cell(cells, KEY, "D2").mode == "csnpa"


async def test_auto_calcule_mais_mode_csnpa(db_session):
    await _seed_scores(db_session, [40.0, 50.0])
    c = _cell(await reference_cells(db_session, SEASON, {}, 8), KEY, "D1")
    assert c.auto_mean == 45.0 and c.auto_count == 2
    assert c.mode == "csnpa" and c.effective == DEFAULT_MEDIANS[KEY]["D1"]


async def test_auto_peu_fiable(db_session):
    await _seed_scores(db_session, [30.0, 33.0, 36.0])
    c = _cell(await reference_cells(db_session, SEASON, {KEY: {"D1": "auto"}}, 8), KEY, "D1")
    assert c.reliable is False and c.mode == "auto" and c.effective == 33.0


async def test_auto_sans_donnee_reste_csnpa(db_session):
    c = _cell(await reference_cells(db_session, SEASON, {KEY: {"D1": "auto"}}, 8), KEY, "D1")
    assert c.mode == "csnpa" and c.effective == DEFAULT_MEDIANS[KEY]["D1"]


async def test_valeurs_csnpa_des_reglages(db_session):
    db_session.add(AppSettings(
        club_name="Club fictif", club_short="CF",
        default_team_medians={KEY: {"D1": 50.0}},
    ))
    await db_session.commit()
    cells = await reference_cells(db_session, SEASON, {}, 8)
    assert _cell(cells, KEY, "D1").effective == 50.0
    # case absente des réglages : pas de valeur CSNPA, pas de ligne sans calcul
    assert not [c for c in cells if c.key == KEY and c.division == "D2"]


def test_to_references_ignore_couples_et_vides():
    from app.services.france_clubs.references import ReferenceCell

    cells = [
        ReferenceCell(KEY, "D1", 44.0, None, 0, "csnpa", 44.0, False),
        ReferenceCell("Couples novices", "D1", 41.5, None, 0, "csnpa", 41.5, False),
        ReferenceCell("Minimes messieurs", "D2", None, None, 0, "csnpa", None, False),
    ]
    assert to_references(cells) == {("D1", "Novice", "F"): 44.0}


async def test_get_season_et_regles_par_defaut(db_session):
    row = await settings_store.get_season(db_session, SEASON)
    assert row.id is not None and row.reference_modes == {} and row.rules == {}
    assert settings_store.rules_from(row) == Rules()
    again = await settings_store.get_season(db_session, SEASON)
    assert again.id == row.id


async def test_set_rules(db_session):
    rules = await settings_store.set_rules(
        db_session, SEASON, {"reliability_threshold": 5, "engaged_divisions": ["D3", "D1"]}
    )
    assert rules == Rules(reliability_threshold=5, engaged_divisions=("D1", "D3"))
    # mise à jour partielle : les autres règles sont conservées
    rules = await settings_store.set_rules(db_session, SEASON, {"reliability_threshold": 6})
    assert rules == Rules(reliability_threshold=6, engaged_divisions=("D1", "D3"))
    row = await settings_store.get_season(db_session, SEASON)
    assert settings_store.rules_from(row) == rules


@pytest.mark.parametrize("data", [
    {"engaged_divisions": ["D4"]},
    {"engaged_divisions": "D1"},
    {"engaged_divisions": []},
    {"reliability_threshold": 0},
    {"inconnue": 1},
])
async def test_set_rules_invalide(db_session, data):
    with pytest.raises(ValueError):
        await settings_store.set_rules(db_session, SEASON, data)


async def test_set_reference_modes(db_session):
    await settings_store.set_reference_modes(db_session, SEASON, {KEY: {"D1": "auto", "D2": "auto"}})
    await settings_store.set_reference_modes(db_session, SEASON, {KEY: {"D2": "csnpa"}})
    row = await settings_store.get_season(db_session, SEASON)
    assert row.reference_modes == {KEY: {"D1": "auto"}}


@pytest.mark.parametrize("modes", [
    {KEY: {"D1": "manuel"}}, {KEY: {"D4": "auto"}}, {"Inconnue dames": {"D1": "auto"}},
])
async def test_set_reference_modes_invalide(db_session, modes):
    with pytest.raises(ValueError):
        await settings_store.set_reference_modes(db_session, SEASON, modes)


async def test_upsert_skater_setting(db_session):
    sk = Skater(first_name="Alice", last_name="FICTIVE")
    db_session.add(sk)
    await db_session.flush()
    row = await settings_store.upsert_skater_setting(
        db_session, SEASON, sk.id, {"score_override": 31.5, "age_category_override": "Novice"}
    )
    assert row.score_override == 31.5 and row.included is None
    row2 = await settings_store.upsert_skater_setting(
        db_session, SEASON, sk.id, {"score_override": None, "included": False}
    )
    assert row2.id == row.id
    assert row2.score_override is None and row2.age_category_override == "Novice"
    assert row2.included is False
    assert (await settings_store.skater_settings(db_session, SEASON)) == {sk.id: row2}
    assert (await settings_store.skater_settings(db_session, "2025-2026")) == {}


@pytest.mark.parametrize("data", [
    {"age_category_override": "Adulte"}, {"gender_override": "X"},
    {"level_override": "R2"}, {"level_override": "R3"}, {"score_override": -3}, {"score_override": "abc"},
    {"d1_exception": True}, {"inconnu": 1},
])
async def test_upsert_skater_setting_invalide(db_session, data):
    sk = Skater(first_name="Bob", last_name="FICTIF")
    db_session.add(sk)
    await db_session.flush()
    with pytest.raises(ValueError):
        await settings_store.upsert_skater_setting(db_session, SEASON, sk.id, data)


async def test_fusion_patineurs(client, admin_token, db_session):
    a = Skater(first_name="Alice", last_name="FICTIVE")
    b = Skater(first_name="Alice", last_name="FICTIVE-DOUBLON")
    db_session.add_all([a, b])
    await db_session.flush()
    a_id, b_id = a.id, b.id
    db_session.add_all([
        FranceClubsSkaterSetting(season=SEASON, skater_id=a_id, score_override=30.0),
        FranceClubsSkaterSetting(season=SEASON, skater_id=b_id, score_override=99.0),
        FranceClubsSkaterSetting(season="2025-2026", skater_id=b_id, score_override=25.0),
    ])
    await db_session.commit()

    resp = await client.post(
        "/api/skaters/merge",
        json={"target_id": a_id, "source_ids": [b_id]},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200, resp.text

    db_session.expire_all()
    rows = (await db_session.execute(select(FranceClubsSkaterSetting))).scalars().all()
    got = sorted((r.season, r.skater_id, r.score_override) for r in rows)
    assert got == [("2025-2026", a_id, 25.0), (SEASON, a_id, 30.0)]


async def test_anciennes_regles_ignorees(db_session):
    """« R3 en D1 » et « surclassement maximum » ne sont plus des réglages : ignorés."""
    rules = await settings_store.set_rules(
        db_session, SEASON, {"allow_r3_in_d1": True, "max_upgrade": 3, "reliability_threshold": 4}
    )
    assert rules == Rules(reliability_threshold=4)
    row = await settings_store.get_season(db_session, SEASON)
    assert row.rules == {"reliability_threshold": 4}
    stored = FranceClubsSeason(season="2030-2031", reference_modes={},
                               rules={"allow_r3_in_d1": True, "max_upgrade": 3})
    assert settings_store.rules_from(stored) == Rules()
    assert settings_store.rules_dict(Rules()) == {
        "engaged_divisions": ["D1", "D2", "D3"], "reliability_threshold": 8,
        "priority_division": None}


async def test_regle_priorite_division(db_session):
    rules = await settings_store.set_rules(db_session, SEASON, {"priority_division": "D2"})
    assert rules.priority_division == "D2"
    assert settings_store.rules_dict(rules)["priority_division"] == "D2"
    rules = await settings_store.set_rules(db_session, SEASON, {"priority_division": None})
    assert rules.priority_division is None
    with pytest.raises(ValueError):
        settings_store.validate_rules({"priority_division": "D4"})
