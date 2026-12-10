import pytest_asyncio

from app.models.competition import Competition
from app.models.score import Score
from app.models.skater import Skater


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def comp_with_categories(db_session):
    comp = Competition(name="Comp catégories", url="http://example.com/categories")
    a = Skater(first_name="Alice", last_name="Un", club="X")
    b = Skater(first_name="Bea", last_name="Deux", club="X")
    c = Skater(first_name="Cleo", last_name="Trois", club="X")
    db_session.add_all([comp, a, b, c])
    await db_session.flush()
    r1 = dict(category="R1 Minime Femme", skating_level="R1", age_group="Minime", gender="F")
    fed = dict(category="Fédéral Novice Homme", skating_level="Fédéral", age_group="Novice", gender="M")
    db_session.add_all([
        Score(competition_id=comp.id, skater_id=a.id, segment="FS", **r1),
        Score(competition_id=comp.id, skater_id=a.id, segment="SP", **r1),
        Score(competition_id=comp.id, skater_id=b.id, segment="FS", **r1),
        Score(competition_id=comp.id, skater_id=c.id, segment="FS", **fed),
    ])
    await db_session.commit()
    return comp


async def test_categories_grouped(client, admin_token, comp_with_categories):
    r = await client.get(f"/api/competitions/{comp_with_categories.id}/categories", headers=_auth(admin_token))
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 2
    first = data[0]
    assert first["category"] == "Fédéral Novice Homme"
    second = data[1]
    assert second["category"] == "R1 Minime Femme"
    assert second["segments"] == ["FS", "SP"]
    assert second["skater_count"] == 2
    assert second["skating_level"] == "R1"
    assert second["age_group"] == "Minime"
    assert second["gender"] == "F"


async def test_categories_unknown_competition(client, admin_token):
    r = await client.get("/api/competitions/9999/categories", headers=_auth(admin_token))
    assert r.status_code == 404


async def test_categories_skater_forbidden(client, skater_token, comp_with_categories):
    r = await client.get(f"/api/competitions/{comp_with_categories.id}/categories", headers=_auth(skater_token))
    assert r.status_code == 403


async def test_scores_category_filter(client, admin_token, comp_with_categories):
    base = f"/api/scores/?competition_id={comp_with_categories.id}"
    r = await client.get(f"{base}&category=R1 Minime Femme&segment=FS", headers=_auth(admin_token))
    assert r.status_code == 200
    assert len(r.json()) == 2
    r = await client.get(f"{base}&category=Inconnue", headers=_auth(admin_token))
    assert r.json() == []
