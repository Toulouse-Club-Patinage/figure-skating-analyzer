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
