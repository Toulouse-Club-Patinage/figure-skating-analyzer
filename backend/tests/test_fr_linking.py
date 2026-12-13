# backend/tests/test_fr_linking.py
"""Rapprochement générique patineur ↔ French Ranking (données fictives)."""

import json
from datetime import date, datetime, timezone

import httpx
import pytest
from sqlalchemy import func, select

from app.models.app_settings import AppSettings
from app.models.french_ranking_entry import FrenchRankingEntry
from app.models.french_ranking_link_candidate import FrenchRankingLinkCandidate
from app.models.skater import Skater
from app.services.french_ranking.linking import (
    LinkReport,
    accept_candidate,
    french_ranking_profile,
    ignore_candidate,
    link_club_skaters,
)
from app.services.french_ranking.types import FrenchRankingEntryRow

NOW = datetime(2026, 9, 15, 12, 0, 0, tzinfo=timezone.utc)


def _entry(**kw) -> FrenchRankingEntryRow:
    base = dict(
        licence_number="900001",
        last_name="FICTIF",
        first_name="Zoé",
        sex="F",
        birth_date="2012-03-04",
        club_name_raw="CLUB EXEMPLE PATINAGE",
        has_competition_licence=True,
        filiere="Fédérale",
        ligue_code="OCC",
    )
    base.update(kw)
    return FrenchRankingEntryRow(**base)


def _settings() -> AppSettings:
    return AppSettings(club_name="Club Exemple Patinage", club_short="CEP", current_season="2026-2027")


async def _count_candidates(session, status: str | None = None) -> int:
    stmt = select(func.count()).select_from(FrenchRankingLinkCandidate)
    if status:
        stmt = stmt.where(FrenchRankingLinkCandidate.status == status)
    return (await session.execute(stmt)).scalar_one()


async def test_lien_exact(db_session):
    skater = Skater(first_name="Zoe", last_name="Fictif")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report == LinkReport(linked=1, pending=0)
    await db_session.refresh(skater)
    assert skater.licence_number == "900001"
    # 2e passage : déjà lié, rien de neuf
    assert await link_club_skaters(db_session, [_entry()], _settings()) == LinkReport(0, 0)


async def test_lien_exact_ne_remplace_pas_une_autre_licence(db_session):
    skater = Skater(first_name="Zoé", last_name="FICTIF", licence_number="111111")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.linked == 0
    await db_session.refresh(skater)
    assert skater.licence_number == "111111"


async def test_autre_club_ignore(db_session):
    skater = Skater(first_name="Zoé", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(
        db_session, [_entry(club_name_raw="AUTRE CLUB")], _settings()
    )

    assert report == LinkReport(0, 0)
    await db_session.refresh(skater)
    assert skater.licence_number is None


async def test_ambigu_cree_candidat(db_session):
    skater = Skater(first_name="Zoélie", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())
    assert report.pending == 1
    assert await _count_candidates(db_session, "pending") == 1

    report = await link_club_skaters(db_session, [_entry()], _settings())
    assert report.pending == 1
    assert await _count_candidates(db_session) == 1
    await db_session.refresh(skater)
    assert skater.licence_number is None


async def test_ambigu_sur_patineur_deja_licencie_ignore(db_session):
    db_session.add(Skater(first_name="Paul", last_name="FICTIF", licence_number="222222"))
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.pending == 0
    assert await _count_candidates(db_session) == 0


async def test_ignore_non_recree(db_session):
    db_session.add(Skater(first_name="Zoélie", last_name="FICTIF"))
    await db_session.flush()
    await link_club_skaters(db_session, [_entry()], _settings())
    cand = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalar_one()

    await ignore_candidate(db_session, cand.id)
    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.pending == 0
    assert await _count_candidates(db_session) == 1
    assert await _count_candidates(db_session, "ignored") == 1


async def test_accept(db_session):
    skater = Skater(first_name="Zoélie", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()
    await link_club_skaters(db_session, [_entry()], _settings())
    cand = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalar_one()

    result = await accept_candidate(db_session, cand.id)

    assert result.id == skater.id
    assert result.licence_number == "900001"
    assert await _count_candidates(db_session) == 0


async def test_accept_licence_deja_prise(db_session):
    target = Skater(first_name="Zoélie", last_name="FICTIF")
    db_session.add(target)
    await db_session.flush()
    await link_club_skaters(db_session, [_entry()], _settings())
    cand = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalar_one()
    db_session.add(Skater(first_name="Autre", last_name="PERSONNE", licence_number="900001"))
    await db_session.flush()

    with pytest.raises(ValueError):
        await accept_candidate(db_session, cand.id)


async def test_accept_inconnu(db_session):
    with pytest.raises(LookupError):
        await accept_candidate(db_session, 999)


async def test_profil_sans_licence_ou_sans_entree(db_session):
    skater = Skater(first_name="Sans", last_name="LICENCE")
    db_session.add(skater)
    await db_session.flush()
    assert await french_ranking_profile(db_session, skater, "2026-2027") is None
    skater.licence_number = "404404"
    assert await french_ranking_profile(db_session, skater, "2026-2027") is None


def _cache_row(**kw) -> FrenchRankingEntry:
    base = dict(
        licence_number="900001",
        last_name="FICTIF",
        first_name="Zoé",
        sex="F",
        birth_date=date(2012, 3, 4),
        club_name_raw="CLUB EXEMPLE PATINAGE",
        has_competition_licence=True,
        filiere="Fédérale",
        ligue_code="OCC",
        fetched_at=NOW.replace(tzinfo=None),
    )
    base.update(kw)
    return FrenchRankingEntry(**base)


async def test_profil_sans_date_de_naissance(client, admin_token, db_session):
    db_session.add(_settings())
    skater = Skater(first_name="Zoé", last_name="FICTIF", licence_number="900001")
    db_session.add_all([skater, _cache_row()])
    await db_session.commit()

    resp = await client.get(
        f"/api/skaters/{skater.id}", headers={"Authorization": f"Bearer {admin_token}"}
    )

    assert resp.status_code == 200
    body = resp.json()
    # Né le 04/03/2012, saison 2026-2027 : 14 ans au 1er juillet 2026 -> Novice
    assert body["french_ranking"] == {
        "licence_number": "900001",
        "filiere": "Fédérale",
        "age_category": "Novice",
    }
    dumped = json.dumps(body)
    assert "2012-03-04" not in dumped
    assert "birth_date" not in dumped


async def test_profil_absent_si_non_rapproche(client, admin_token, db_session):
    skater = Skater(first_name="Non", last_name="RAPPROCHE")
    db_session.add(skater)
    await db_session.commit()

    resp = await client.get(
        f"/api/skaters/{skater.id}", headers={"Authorization": f"Bearer {admin_token}"}
    )

    assert resp.status_code == 200
    assert resp.json()["french_ranking"] is None


async def test_routes_admin_seulement(client, coach_token):
    headers = {"Authorization": f"Bearer {coach_token}"}
    assert (await client.post("/api/admin/french-ranking/link", headers=headers)).status_code == 403
    assert (
        await client.get("/api/admin/french-ranking/link-candidates", headers=headers)
    ).status_code == 403
    for action in ("accept", "ignore"):
        resp = await client.post(
            f"/api/admin/french-ranking/link-candidates/1/{action}", headers=headers
        )
        assert resp.status_code == 403


async def test_routes_admin(client, admin_token, db_session):
    headers = {"Authorization": f"Bearer {admin_token}"}
    db_session.add(_settings())
    exact = Skater(first_name="Zoé", last_name="FICTIF")
    approchant = Skater(first_name="Jean", last_name="AUTRE")
    db_session.add_all(
        [
            exact,
            approchant,
            _cache_row(),
            _cache_row(licence_number="900002", first_name="Jeanne", last_name="AUTRE"),
        ]
    )
    await db_session.commit()

    resp = await client.post("/api/admin/french-ranking/link", headers=headers)
    assert resp.status_code in (200, 201)
    assert resp.json() == {"linked": 1, "pending": 1}

    resp = await client.get("/api/admin/french-ranking/link-candidates", headers=headers)
    assert resp.status_code == 200
    rows = resp.json()
    assert rows == [
        {
            "id": rows[0]["id"],
            "licence_number": "900002",
            "ranking_name": "Jeanne AUTRE",
            "ranking_club": "CLUB EXEMPLE PATINAGE",
            "skater_id": approchant.id,
            "skater_name": "Jean AUTRE",
        }
    ]
    assert "2012" not in json.dumps(rows)

    resp = await client.post(
        f"/api/admin/french-ranking/link-candidates/{rows[0]['id']}/ignore", headers=headers
    )
    assert resp.status_code in (200, 201)
    resp = await client.get("/api/admin/french-ranking/link-candidates", headers=headers)
    assert resp.json() == []

    resp = await client.post(
        "/api/admin/french-ranking/link-candidates/999/accept", headers=headers
    )
    assert resp.status_code == 404


async def test_route_accept(client, admin_token, db_session):
    headers = {"Authorization": f"Bearer {admin_token}"}
    skater = Skater(first_name="Jean", last_name="AUTRE")
    db_session.add(skater)
    await db_session.flush()
    cand = FrenchRankingLinkCandidate(licence_number="900002", skater_id=skater.id, status="pending")
    db_session.add(cand)
    await db_session.commit()

    resp = await client.post(
        f"/api/admin/french-ranking/link-candidates/{cand.id}/accept", headers=headers
    )

    assert resp.status_code in (200, 201)
    assert resp.json()["licence_number"] == "900002"
    await db_session.refresh(skater)
    assert skater.licence_number == "900002"


async def test_fusion_repointe_candidats(client, admin_token, db_session):
    a = Skater(first_name="Zoé", last_name="CIBLE")
    b = Skater(first_name="Zoé", last_name="SOURCE")
    db_session.add_all([a, b])
    await db_session.flush()
    db_session.add_all(
        [
            FrenchRankingLinkCandidate(licence_number="900001", skater_id=b.id, status="pending"),
            FrenchRankingLinkCandidate(licence_number="900002", skater_id=b.id, status="pending"),
            FrenchRankingLinkCandidate(licence_number="900002", skater_id=a.id, status="ignored"),
        ]
    )
    await db_session.commit()
    a_id, b_id = a.id, b.id

    resp = await client.post(
        "/api/skaters/merge",
        json={"target_id": a_id, "source_ids": [b_id]},
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert resp.status_code == 200
    db_session.expire_all()
    rows = (
        await db_session.execute(
            select(FrenchRankingLinkCandidate).order_by(FrenchRankingLinkCandidate.licence_number)
        )
    ).scalars().all()
    assert [(r.licence_number, r.skater_id, r.status) for r in rows] == [
        ("900001", a_id, "pending"),
        ("900002", a_id, "ignored"),
    ]


CSV = (
    "Nom,Prénom,Licence,Club,Sexe,Naissance\n"
    "FICTIF,Zoé,900001,CLUB EXEMPLE PATINAGE,F,4/3/2012"
)


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_rafraichissement_lie_les_patineurs(db_session):
    from app.services.french_ranking.cache import ensure_fresh_cache

    db_session.add(_settings())
    skater = Skater(first_name="Zoé", last_name="FICTIF")
    db_session.add(skater)
    await db_session.commit()
    skater_id = skater.id

    entries = await ensure_fresh_cache(
        db_session, "https://exemple.fr/a.csv", NOW, client=_client(lambda r: httpx.Response(200, text=CSV))
    )

    assert len(entries) == 1
    db_session.expire_all()
    assert (await db_session.get(Skater, skater_id)).licence_number == "900001"


async def test_echec_liaison_n_empoisonne_pas_la_session(db_session, monkeypatch):
    import app.services.french_ranking.linking as linking
    from app.services.french_ranking.cache import ensure_fresh_cache

    db_session.add(_settings())
    skater = Skater(first_name="Zoé", last_name="FICTIF")
    db_session.add(skater)
    await db_session.commit()
    skater_id = skater.id

    async def boom(session, entries, settings):
        s = await session.get(Skater, skater_id)
        s.licence_number = "900001"
        await session.flush()  # une écriture a eu lieu avant l'échec
        raise RuntimeError("panne de rapprochement")

    monkeypatch.setattr(linking, "link_club_skaters", boom)

    entries = await ensure_fresh_cache(
        db_session, "https://exemple.fr/a.csv", NOW, client=_client(lambda r: httpx.Response(200, text=CSV))
    )

    assert [e.licence_number for e in entries] == ["900001"]
    db_session.expire_all()
    assert (await db_session.get(Skater, skater_id)).licence_number is None
    count = (await db_session.execute(select(func.count()).select_from(FrenchRankingEntry))).scalar_one()
    assert count == 1


async def test_resolveur_identique_a_resolve_skater(db_session):
    """Le résolveur préchargé doit donner le même résultat que resolve_skater."""
    from app.models.skater_alias import SkaterAlias
    from app.services.account_request import resolve_skater
    from app.services.french_ranking.linking import _Resolver

    licencie = Skater(first_name="Lou", last_name="LICENCE", licence_number="900010")
    db_session.add_all(
        [
            licencie,
            Skater(first_name="Zoé", last_name="FICTIF"),
            Skater(first_name="Jean", last_name="EXEMPLE"),
            Skater(first_name="Marie", last_name="EXEMPLE"),
            Skater(first_name="Marie", last_name="TEST"),
            Skater(first_name="Ancien", last_name="NOM"),
        ]
    )
    await db_session.flush()
    db_session.add(SkaterAlias(first_name="Alias", last_name="NOM", skater_id=licencie.id))
    await db_session.flush()

    cases = [
        _entry(licence_number="900010", first_name="X", last_name="Y"),  # licence
        _entry(first_name="zoe", last_name="Fictif"),  # nom foldé
        _entry(first_name="Alias", last_name="Nom"),  # alias
        _entry(first_name="Paul", last_name="EXEMPLE"),  # même nom
        _entry(first_name="Marie", last_name="AUTRE"),  # même prénom
        _entry(first_name="Personne", last_name="INCONNUE"),  # absent
    ]
    resolver = await _Resolver.load(db_session)
    for entry in cases:
        expected_skater, expected_mode = await resolve_skater(db_session, entry)
        skater, mode = resolver.resolve(entry)
        assert mode == expected_mode, entry
        assert (skater.id if skater else None) == (
            expected_skater.id if expected_skater else None
        ), entry
