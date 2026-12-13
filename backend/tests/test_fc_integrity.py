"""Intégrité référentielle des tables France Clubs (la restauration fait foreign_key_check)."""

import pytest
from sqlalchemy import select, text

from app.models.france_clubs import FranceClubsScenario, FranceClubsSeason, FranceClubsSkaterSetting
from app.models.skater import Skater
from app.services.france_clubs import settings_store
from app.services.france_clubs.types import Rules

SEASON = "2026-2027"


async def _fk_violations(db_session) -> list:
    return (await db_session.execute(text("PRAGMA foreign_key_check"))).all()


async def test_nettoyage_patineurs_sans_score_supprime_les_reglages(db_session, monkeypatch):
    import app.database as db_mod
    from tests.conftest import _test_session_factory

    sk = Skater(first_name="Orphelin", last_name="FICTIF")
    db_session.add(sk)
    await db_session.flush()
    db_session.add(FranceClubsSkaterSetting(season=SEASON, skater_id=sk.id, score_override=20.0))
    await db_session.commit()

    monkeypatch.setattr(db_mod, "async_session_factory", _test_session_factory)
    await db_mod._merge_pair_skaters()

    db_session.expire_all()
    assert (await db_session.execute(select(Skater))).scalars().all() == []
    assert (await db_session.execute(select(FranceClubsSkaterSetting))).scalars().all() == []
    assert await _fk_violations(db_session) == []


async def test_suppression_auteur_scenario(client, admin_token, coach_user, db_session):
    coach, _ = coach_user
    db_session.add(FranceClubsScenario(season=SEASON, name="Essai", created_by=coach.id, payload={}))
    await db_session.commit()

    resp = await client.delete(
        f"/api/users/{coach.id}", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 204, resp.text

    db_session.expire_all()
    scenario = (await db_session.execute(select(FranceClubsScenario))).scalar_one()
    assert scenario.name == "Essai" and scenario.created_by is None
    assert await _fk_violations(db_session) == []


async def test_upsert_patineur_introuvable(db_session):
    with pytest.raises(ValueError, match="Patineur introuvable"):
        await settings_store.upsert_skater_setting(db_session, SEASON, 9999, {"included": True})


async def test_rules_from_ignore_les_valeurs_invalides():
    row = FranceClubsSeason(
        season=SEASON,
        reference_modes={},
        rules={"reliability_threshold": 5, "inconnue": 1,
               "engaged_divisions": ["D4"], "allow_r3_in_d1": "oui"},
    )
    assert settings_store.rules_from(row) == Rules(reliability_threshold=5)


async def test_get_season_creation_concurrente(db_session, monkeypatch):
    """Une autre requête crée la ligne entre la lecture et l'insertion : on relit."""
    from tests.conftest import _test_session_factory

    async with _test_session_factory() as other:
        other.add(FranceClubsSeason(season=SEASON, reference_modes={}, rules={"reliability_threshold": 5}))
        await other.commit()

    real_execute = db_session.execute
    calls = {"n": 0}

    async def first_read_misses(stmt, *args, **kwargs):
        result = await real_execute(stmt, *args, **kwargs)
        calls["n"] += 1
        if calls["n"] == 1:
            class _Empty:
                def scalar_one_or_none(self):
                    return None
            return _Empty()
        return result

    monkeypatch.setattr(db_session, "execute", first_read_misses)
    row = await settings_store.get_season(db_session, SEASON)
    assert row.rules == {"reliability_threshold": 5}
    # la session reste utilisable
    monkeypatch.undo()
    assert (await db_session.execute(select(FranceClubsSeason))).scalars().all() == [row]
