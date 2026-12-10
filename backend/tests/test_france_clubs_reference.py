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
