from datetime import date

import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.models.competition import Competition
from app.models.skater import Skater
from app.models.score import Score
from app.services.france_clubs_reference import (
    compute_reference_scores,
    default_until,
    division_for,
)

SEASON = "2026-2027"
UNTIL = date(2026, 12, 31)


@pytest_asyncio.fixture
async def seed(db_session):
    def comp(name, ctype, day):
        c = Competition(name=name, url=f"http://t/{name}", date=day, season=SEASON, competition_type=ctype)
        db_session.add(c)
        return c

    tdf = comp("TDF", "tdf", date(2026, 11, 15))
    tf = comp("TF", "tf", date(2026, 12, 31))
    tf_late = comp("TF2", "tf", date(2027, 1, 20))
    cr = comp("CR", "cr", date(2026, 10, 1))
    skater = Skater(first_name="A", last_name="B", club="TC")
    db_session.add(skater)
    await db_session.flush()

    n = 0

    def score(c, category, level, age, gender, total, segment="FS"):
        nonlocal n
        n += 1
        db_session.add(Score(
            competition_id=c.id, skater_id=skater.id, segment=segment,
            category=f"{category}-{n}", total_score=total,
            skating_level=level, age_group=age, gender=gender,
        ))

    for t in (40.0, 50.0, 60.0):
        score(tdf, "NatMF", "National", "Minime", "Femme", t)
    score(tdf, "NatMF", "National", "Minime", "Femme", 30.0, segment="SP")
    score(tf, "FedNH", "Fédéral", "Novice", "Homme", 30.0)
    score(tf_late, "FedNH", "Fédéral", "Novice", "Homme", 99.0)
    score(cr, "R1B", "R1", "Benjamin", "Femme", 20.0)
    score(cr, "R2B", "R2", "Benjamin", "Femme", 24.0)
    score(cr, "R3AB", "R3 A", "Benjamin", "Femme", 28.0)
    score(cr, "R1M", "R1", "Minime", "Femme", 35.0)
    score(tf, "R1S", "R1", "Senior", "Femme", 70.0)
    score(cr, "R2 Femme", "R2", None, "Femme", 10.0)
    score(cr, "Adulte Bronze Femme", "Adulte Bronze", None, "Femme", 12.0)
    await db_session.commit()


def _case(result, key, division):
    found = [c for c in result["categories"] if c["key"] == key and c["division"] == division]
    return found[0] if found else None


def test_default_until():
    assert default_until("2026-2027") == date(2026, 12, 31)
    with pytest.raises(ValueError):
        default_until("2026")


@pytest.mark.asyncio
async def test_d1_mean_median(db_session, seed):
    r = await compute_reference_scores(db_session, SEASON, UNTIL)
    c = _case(r, "Minimes dames", "D1")
    assert (c["count"], c["mean"], c["median"], c["current_value"]) == (3, 50.0, 50.0, 40.03)


@pytest.mark.asyncio
async def test_until_inclusive(db_session, seed):
    r = await compute_reference_scores(db_session, SEASON, UNTIL)
    c = _case(r, "Novices messieurs", "D2")
    assert (c["count"], c["mean"]) == (1, 30.0)


@pytest.mark.asyncio
async def test_d3_levels(db_session, seed):
    r = await compute_reference_scores(db_session, SEASON, UNTIL)
    c = _case(r, "Benjamins dames", "D3")
    assert (c["count"], c["mean"], c["median"]) == (3, 24.0, 24.0)


@pytest.mark.asyncio
async def test_r1_minime_counts_in_d2(db_session, seed):
    r = await compute_reference_scores(db_session, SEASON, UNTIL)
    c = _case(r, "Minimes dames", "D2")
    assert (c["count"], c["mean"]) == (1, 35.0)
    assert _case(r, "Minimes dames", "D3") is None


def test_division_for():
    assert division_for("cr", "R1", "Minime") == "D2"
    assert division_for("cr", "R1", "Novice") == "D3"
    assert division_for("cr", "R3 B", "Poussin") == "D3"
    assert division_for("tf", "R1", "Senior") is None
    assert division_for("tdf", "Fédéral", "Minime") is None


@pytest.mark.asyncio
async def test_excluded_without_key(db_session, seed):
    r = await compute_reference_scores(db_session, SEASON, UNTIL)
    cats = [e["category"] for e in r["excluded"]]
    assert any(c.startswith("R2 Femme") for c in cats)
    assert not any(c.startswith("Adulte Bronze") for c in cats)
    assert all(e["reason"] == "catégorie sans clé France Clubs" for e in r["excluded"])


@pytest.mark.asyncio
async def test_empty_season(db_session):
    r = await compute_reference_scores(db_session, "2030-2031", date(2030, 12, 31))
    assert r["categories"] == []


@pytest.mark.asyncio
async def test_route_rejects_skater(client: AsyncClient, skater_token, reader_token, seed):
    url = f"/api/stats/france-clubs-reference?season={SEASON}"
    r = await client.get(url, headers={"Authorization": f"Bearer {skater_token}"})
    assert r.status_code == 403
    r = await client.get(url, headers={"Authorization": f"Bearer {reader_token}"})
    assert r.status_code == 200
    assert r.json()["until"] == "2026-12-31"
    bad = await client.get("/api/stats/france-clubs-reference?season=2026",
                           headers={"Authorization": f"Bearer {reader_token}"})
    assert bad.status_code == 400


async def _skater(db_session):
    skater = Skater(first_name="A", last_name="B", club="TC")
    db_session.add(skater)
    await db_session.flush()
    return skater


@pytest.mark.asyncio
async def test_undated_score_excluded(db_session):
    c = Competition(name="TF nodate", url="http://t/nodate", date=None, season=SEASON, competition_type="tf")
    other = Competition(name="TF dated", url="http://t/dated", date=date(2026, 11, 1), season=SEASON,
                        competition_type="tf")
    db_session.add_all([c, other])
    skater = await _skater(db_session)
    await db_session.flush()
    common = dict(skater_id=skater.id, segment="FS", category="Fed Novice Homme", total_score=30.0,
                  skating_level="Fédéral", age_group="Novice", gender="Homme")
    db_session.add(Score(competition_id=c.id, **common))
    db_session.add(Score(competition_id=other.id, **common))
    # hors division reconnue : ne doit pas apparaître dans excluded
    db_session.add(Score(competition_id=c.id, skater_id=skater.id, segment="FS", category="Adulte X",
                         total_score=5.0, skating_level="Adulte Bronze", gender="Femme"))
    await db_session.commit()
    r = await compute_reference_scores(db_session, SEASON, UNTIL)
    assert _case(r, "Novices messieurs", "D2")["count"] == 1
    undated = [e for e in r["excluded"] if e["reason"] == "sans date"]
    assert len(undated) == 1 and undated[0]["competition_id"] == c.id and undated[0]["count"] == 1
    assert not any("Adulte" in (e["category"] or "") for e in r["excluded"])


@pytest.mark.asyncio
async def test_unrecognised_level_and_untyped_competitions(db_session):
    tf = Competition(name="TF", url="http://t/tf", date=date(2026, 11, 1), season=SEASON, competition_type="tf")
    untyped = Competition(name="Mystère", url="http://t/untyped", date=date(2026, 11, 2), season=SEASON,
                          competition_type=None)
    untyped_sp = Competition(name="Sans FS", url="http://t/untyped2", date=date(2026, 11, 3), season=SEASON,
                             competition_type=None)
    db_session.add_all([tf, untyped, untyped_sp])
    skater = await _skater(db_session)
    await db_session.flush()
    db_session.add(Score(competition_id=tf.id, skater_id=skater.id, segment="FS", category="Inconnu",
                         total_score=20.0, skating_level=None))
    db_session.add(Score(competition_id=tf.id, skater_id=skater.id, segment="FS", category="Adulte",
                         total_score=20.0, skating_level="Adulte Bronze"))
    for i in range(2):
        db_session.add(Score(competition_id=untyped.id, skater_id=skater.id, segment="FS", category=f"X{i}",
                             total_score=20.0, skating_level="Fédéral"))
    db_session.add(Score(competition_id=untyped_sp.id, skater_id=skater.id, segment="SP", category="X",
                         total_score=20.0))
    await db_session.commit()
    r = await compute_reference_scores(db_session, SEASON, UNTIL)
    lvl = [e for e in r["excluded"] if e["reason"] == "niveau non reconnu"]
    assert len(lvl) == 1 and lvl[0]["competition_id"] == tf.id and lvl[0]["count"] == 1
    assert not any(e["category"] == "Adulte" for e in r["excluded"])
    assert r["untyped_competitions"] == [
        {"id": untyped.id, "name": "Mystère", "date": "2026-11-02", "fs_count": 2}
    ]


@pytest.mark.asyncio
async def test_route_invalid_until(client: AsyncClient, reader_token):
    r = await client.get(f"/api/stats/france-clubs-reference?season={SEASON}&until=pas-une-date",
                         headers={"Authorization": f"Bearer {reader_token}"})
    assert r.status_code == 400
    assert "Date limite invalide" in r.text


async def test_junior_senior_counts_in_both(db_session):
    """Une catégorie régionale Junior-Senior compte à la fois en Juniors et en Seniors."""
    cr = Competition(name="CR JS", url="http://t/crjs", date=date(2026, 10, 1), season=SEASON, competition_type="cr")
    skater = Skater(first_name="J", last_name="S", club="TC")
    db_session.add_all([cr, skater])
    await db_session.flush()
    for i, total in enumerate((30.0, 40.0)):
        other = Skater(first_name=f"J{i}", last_name="S", club="TC")
        db_session.add(other)
        await db_session.flush()
        db_session.add(Score(competition_id=cr.id, skater_id=other.id, segment="FS",
                             category="R1 Junior-Senior Femme", total_score=total,
                             skating_level="R1", age_group="Junior-Senior", gender="Femme"))
    await db_session.commit()

    result = await compute_reference_scores(db_session, SEASON, UNTIL)

    for key in ("Juniors dames", "Seniors dames"):
        case = _case(result, key, "D3")
        assert case["count"] == 2
        assert case["mean"] == 35.0
        assert case["competitions"][0]["count"] == 2
    assert not [e for e in result["excluded"] if e["category"] == "R1 Junior-Senior Femme"]
