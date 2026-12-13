"""Nettoyage des patineurs orphelins après import : aucune ligne dépendante orpheline."""

from sqlalchemy import select, text

from app.models.france_clubs import FranceClubsSkaterSetting
from app.models.french_ranking_link_candidate import FrenchRankingLinkCandidate
from app.models.skater import Skater
from app.services.import_service import delete_orphan_skaters


async def test_orphelin_supprime_avec_ses_reglages_et_candidats(db_session):
    skater = Skater(first_name="Zoé", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()
    db_session.add(FranceClubsSkaterSetting(season="2026-2027", skater_id=skater.id, score_override=30.0))
    db_session.add(FrenchRankingLinkCandidate(licence_number="900001", skater_id=skater.id, status="pending"))
    await db_session.commit()

    assert await delete_orphan_skaters(db_session) == 1
    await db_session.commit()

    assert (await db_session.execute(select(Skater))).scalars().all() == []
    assert (await db_session.execute(select(FranceClubsSkaterSetting))).scalars().all() == []
    assert (await db_session.execute(select(FrenchRankingLinkCandidate))).scalars().all() == []
    assert (await db_session.execute(text("PRAGMA foreign_key_check"))).all() == []


async def test_orphelin_retire_des_scenarios(db_session):
    from app.models.france_clubs import FranceClubsScenario

    orphan = Skater(first_name="Zoé", last_name="FICTIF")
    kept = Skater(first_name="Léa", last_name="FICTIF")
    db_session.add_all([orphan, kept])
    await db_session.flush()
    from app.models.competition import Competition
    from app.models.score import Score
    c = Competition(name="Fictive", url="http://fictif/orphans", season="2026-2027")
    db_session.add(c)
    await db_session.flush()
    db_session.add(Score(competition_id=c.id, skater_id=kept.id, segment="FS", total_score=30.0))
    entry = {"division": "D3", "age_category": "Novice", "gender": "F", "role": "titular"}
    db_session.add(FranceClubsScenario(season="2026-2027", name="S", payload={
        "composition": [{**entry, "skater_id": orphan.id}, {**entry, "skater_id": kept.id}],
        "reference_modes": {}, "rules": {},
        "score_overrides": {str(orphan.id): 40.0, str(kept.id): 30.0},
    }))
    await db_session.commit()
    kept_id = kept.id

    assert await delete_orphan_skaters(db_session) == 1
    await db_session.commit()
    db_session.expire_all()
    sc = (await db_session.execute(select(FranceClubsScenario))).scalar_one()
    assert [e["skater_id"] for e in sc.payload["composition"]] == [kept_id]
    assert sc.payload["score_overrides"] == {str(kept_id): 30.0}
