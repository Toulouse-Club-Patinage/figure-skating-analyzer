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
    skater = Skater(club="CEP", first_name="Zoe", last_name="Fictif")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report == LinkReport(linked=1, pending=0)
    await db_session.refresh(skater)
    assert skater.licence_number == "900001"
    # 2e passage : déjà lié, rien de neuf
    assert await link_club_skaters(db_session, [_entry()], _settings()) == LinkReport(0, 0)


async def test_lien_exact_ne_remplace_pas_une_autre_licence(db_session):
    skater = Skater(club="CEP", first_name="Zoé", last_name="FICTIF", licence_number="111111")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.linked == 0
    await db_session.refresh(skater)
    assert skater.licence_number == "111111"


async def test_autre_club_ignore(db_session):
    skater = Skater(club="CEP", first_name="Zoé", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(
        db_session, [_entry(club_name_raw="AUTRE CLUB")], _settings()
    )

    assert report == LinkReport(0, 0)
    await db_session.refresh(skater)
    assert skater.licence_number is None


async def test_ambigu_cree_candidat(db_session):
    skater = Skater(club="CEP", first_name="Zoélie", last_name="FICTIF")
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
    db_session.add(Skater(club="CEP", first_name="Paul", last_name="FICTIF", licence_number="222222"))
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.pending == 0
    assert await _count_candidates(db_session) == 0


async def test_ignore_non_recree(db_session):
    db_session.add(Skater(club="CEP", first_name="Zoélie", last_name="FICTIF"))
    await db_session.flush()
    await link_club_skaters(db_session, [_entry()], _settings())
    cand = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalar_one()

    await ignore_candidate(db_session, cand.id)
    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.pending == 0
    assert await _count_candidates(db_session) == 1
    assert await _count_candidates(db_session, "ignored") == 1


async def test_accept(db_session):
    skater = Skater(club="CEP", first_name="Zoélie", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()
    await link_club_skaters(db_session, [_entry()], _settings())
    cand = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalar_one()

    result = await accept_candidate(db_session, cand.id)

    assert result.id == skater.id
    assert result.licence_number == "900001"
    assert await _count_candidates(db_session) == 0


async def test_accept_licence_deja_prise(db_session):
    target = Skater(club="CEP", first_name="Zoélie", last_name="FICTIF")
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
    exact = Skater(club="CEP", first_name="Zoé", last_name="FICTIF")
    approchant = Skater(club="CEP", first_name="Jean", last_name="AUTRE")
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
    body = resp.json()
    # Pas d'URL configurée : le cache existant est utilisé tel quel.
    assert (body["linked"], body["pending"], body["refreshed"], body["entries"]) == (1, 1, False, 2)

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
    skater = Skater(club="CEP", first_name="Zoé", last_name="FICTIF")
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
    skater = Skater(club="CEP", first_name="Zoé", last_name="FICTIF")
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



# --- Revue : périmètre du club, candidats périmés, fratries, fusion, orphelins -----


async def _score_club(db_session, skater: Skater, club: str) -> None:
    from app.models.competition import Competition
    from app.models.score import Score

    comp = Competition(name=f"Compétition fictive {skater.id}", url=f"http://exemple.fr/{skater.id}")
    db_session.add(comp)
    await db_session.flush()
    db_session.add(
        Score(competition_id=comp.id, skater_id=skater.id, segment="FS",
              category="Novice Dames", total_score=40.0, club=club)
    )
    await db_session.flush()


async def test_exact_hors_club_jamais_lie(db_session):
    skater = Skater(club="AUTRE CLUB", first_name="Zoé", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report == LinkReport(0, 0)
    await db_session.refresh(skater)
    assert skater.licence_number is None
    assert await _count_candidates(db_session) == 0


async def test_exact_sans_club_ni_score_jamais_lie(db_session):
    skater = Skater(first_name="Zoé", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()

    assert await link_club_skaters(db_session, [_entry()], _settings()) == LinkReport(0, 0)
    await db_session.refresh(skater)
    assert skater.licence_number is None


async def test_club_par_score_ou_graphie(db_session):
    par_score = Skater(club="AUTRE CLUB", first_name="Zoé", last_name="FICTIF")
    par_graphie = Skater(club="C.E. Patinage", first_name="Lina", last_name="FICTIVE")
    db_session.add_all([par_score, par_graphie])
    await db_session.flush()
    await _score_club(db_session, par_score, "cep")
    settings = _settings()
    settings.french_ranking_club_names = ["C.E. PATINAGE"]

    report = await link_club_skaters(
        db_session,
        [_entry(), _entry(licence_number="900003", first_name="Lina", last_name="FICTIVE")],
        settings,
    )

    assert report.linked == 2
    await db_session.refresh(par_score)
    await db_session.refresh(par_graphie)
    assert (par_score.licence_number, par_graphie.licence_number) == ("900001", "900003")


async def test_pas_d_inondation_hors_club(db_session):
    db_session.add(Skater(club="AUTRE CLUB", first_name="Zoé", last_name="DURAND"))
    db_session.add(Skater(club="AUTRE CLUB", first_name="Lucas", last_name="FICTIF"))
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.pending == 0
    assert await _count_candidates(db_session) == 0


async def test_prenom_seul_ne_rapproche_plus(db_session):
    db_session.add(Skater(club="CEP", first_name="Zoé", last_name="DURAND"))
    await db_session.flush()

    report = await link_club_skaters(db_session, [_entry()], _settings())

    assert report.pending == 0


async def test_fratrie_premier_patineur_sans_licence(db_session):
    paul = Skater(club="CEP", first_name="Paul", last_name="FICTIF", licence_number="222222")
    jean = Skater(club="CEP", first_name="Jean", last_name="FICTIF")
    db_session.add_all([paul, jean])
    await db_session.flush()

    report = await link_club_skaters(
        db_session, [_entry(first_name="Jeanne")], _settings()
    )

    assert report.pending == 1
    cand = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalar_one()
    assert cand.skater_id == jean.id


async def test_accept_supprime_les_autres_candidats_du_patineur(db_session):
    skater = Skater(club="CEP", first_name="Jean", last_name="FICTIF")
    db_session.add(skater)
    await db_session.flush()
    db_session.add_all(
        [
            FrenchRankingLinkCandidate(licence_number="900001", skater_id=skater.id, status="pending"),
            FrenchRankingLinkCandidate(licence_number="900005", skater_id=skater.id, status="pending"),
        ]
    )
    await db_session.flush()
    first = (
        await db_session.execute(
            select(FrenchRankingLinkCandidate).where(FrenchRankingLinkCandidate.licence_number == "900001")
        )
    ).scalar_one()

    await accept_candidate(db_session, first.id)

    assert await _count_candidates(db_session) == 0


async def test_passage_purge_les_candidats_perimes(db_session):
    lie = Skater(club="CEP", first_name="Lou", last_name="LIE", licence_number="900009")
    libre = Skater(club="CEP", first_name="Jean", last_name="LIBRE")
    db_session.add_all([lie, libre])
    await db_session.flush()
    db_session.add_all(
        [
            # le patineur a désormais une licence
            FrenchRankingLinkCandidate(licence_number="900001", skater_id=lie.id, status="pending"),
            # la licence appartient désormais à un autre patineur
            FrenchRankingLinkCandidate(licence_number="900009", skater_id=libre.id, status="pending"),
            # toujours valable
            FrenchRankingLinkCandidate(licence_number="900007", skater_id=libre.id, status="pending"),
        ]
    )
    await db_session.flush()

    report = await link_club_skaters(db_session, [], _settings())

    assert report.pending == 1
    rows = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalars().all()
    assert [(r.licence_number, r.skater_id) for r in rows] == [("900007", libre.id)]


async def test_resolveur_prenom_et_nom_vers_deux_patineurs(db_session):
    from app.services.french_ranking.linking import _Resolver

    meme_prenom = Skater(club="CEP", first_name="Zoé", last_name="DURAND")
    meme_nom = Skater(club="CEP", first_name="Paul", last_name="FICTIF")
    db_session.add_all([meme_prenom, meme_nom])
    await db_session.flush()

    resolver = await _Resolver.load(db_session, _settings())
    skater, mode = resolver.resolve(_entry())

    assert (skater.id, mode) == (meme_nom.id, "ambiguous")


async def test_resolveur_accents_et_casse(db_session):
    from app.services.french_ranking.linking import _Resolver

    skater = Skater(club="cep", first_name="ZOE", last_name="fictif")
    db_session.add(skater)
    await db_session.flush()

    resolver = await _Resolver.load(db_session, _settings())
    found, mode = resolver.resolve(_entry(first_name="Zoé", last_name="Fictif"))

    assert (found.id, mode) == (skater.id, "exact")


async def test_resolveur_alias(db_session):
    from app.models.skater_alias import SkaterAlias
    from app.services.french_ranking.linking import _Resolver

    skater = Skater(club="CEP", first_name="Zoé", last_name="NOUVEAU")
    db_session.add(skater)
    await db_session.flush()
    db_session.add(SkaterAlias(first_name="Zoé", last_name="FICTIF", skater_id=skater.id))
    await db_session.flush()

    resolver = await _Resolver.load(db_session, _settings())
    found, mode = resolver.resolve(_entry())

    assert (found.id, mode) == (skater.id, "exact")


async def test_fusion_reporte_la_licence_et_garde_ignored(client, admin_token, db_session):
    a = Skater(first_name="Zoé", last_name="CIBLE")
    b = Skater(first_name="Zoé", last_name="SOURCE", licence_number="900001")
    db_session.add_all([a, b])
    await db_session.flush()
    db_session.add_all(
        [
            FrenchRankingLinkCandidate(licence_number="900002", skater_id=b.id, status="ignored"),
            FrenchRankingLinkCandidate(licence_number="900002", skater_id=a.id, status="pending"),
        ]
    )
    await db_session.commit()
    a_id, b_id = a.id, b.id

    resp = await client.post(
        "/api/skaters/merge",
        json={"target_id": a_id, "source_ids": [b_id]},
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    assert (await db_session.get(Skater, a_id)).licence_number == "900001"
    rows = (await db_session.execute(select(FrenchRankingLinkCandidate))).scalars().all()
    assert [(r.licence_number, r.skater_id, r.status) for r in rows] == [("900002", a_id, "ignored")]


async def test_fusion_ne_remplace_pas_la_licence_de_la_cible(client, admin_token, db_session):
    a = Skater(first_name="Zoé", last_name="CIBLE", licence_number="900008")
    b = Skater(first_name="Zoé", last_name="SOURCE", licence_number="900001")
    db_session.add_all([a, b])
    await db_session.commit()
    a_id, b_id = a.id, b.id

    resp = await client.post(
        "/api/skaters/merge",
        json={"target_id": a_id, "source_ids": [b_id]},
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert resp.status_code == 200
    db_session.expire_all()
    assert (await db_session.get(Skater, a_id)).licence_number == "900008"


async def test_approbation_licence_deja_prise(client, admin_token, db_session):
    from app.models.account_request import AccountRequest
    from app.models.user import User

    db_session.add(_settings())
    autre = Skater(first_name="Autre", last_name="PERSONNE", licence_number="900001")
    choisi = Skater(first_name="Zoé", last_name="FICTIF")
    db_session.add_all([autre, choisi])
    await db_session.flush()
    req = AccountRequest(
        email="parent@exemple.fr", display_name="Parent FICTIF",
        licence_numbers=["900001"], status="pending_admin",
    )
    db_session.add(req)
    await db_session.commit()
    choisi_id = choisi.id

    resp = await client.post(
        f"/api/admin/account-requests/{req.id}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"skater_ids": [choisi_id]},
    )

    assert resp.status_code == 400
    assert "déjà rattachée" in resp.json()["detail"]
    db_session.expire_all()
    assert (await db_session.get(Skater, choisi_id)).licence_number is None
    assert (
        await db_session.execute(select(User).where(User.email == "parent@exemple.fr"))
    ).scalar_one_or_none() is None


async def test_approbation_licence_au_patineur_correspondant(client, admin_token, db_session):
    from app.models.account_request import AccountRequest

    db_session.add(_settings())
    frere = Skater(first_name="Paul", last_name="FICTIF")
    soeur = Skater(first_name="Zoé", last_name="FICTIF")
    db_session.add_all([frere, soeur, _cache_row()])  # licence 900001 = Zoé FICTIF
    await db_session.flush()
    req = AccountRequest(
        email="parent@exemple.fr", display_name="Parent FICTIF",
        licence_numbers=["900001"], status="pending_admin",
    )
    db_session.add(req)
    await db_session.commit()
    frere_id, soeur_id = frere.id, soeur.id

    resp = await client.post(
        f"/api/admin/account-requests/{req.id}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"skater_ids": [frere_id, soeur_id]},
    )

    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    assert (await db_session.get(Skater, frere_id)).licence_number is None
    assert (await db_session.get(Skater, soeur_id)).licence_number == "900001"


async def test_nettoyage_patineurs_sans_score_supprime_les_candidats(db_session, monkeypatch):
    from sqlalchemy import text

    import app.database as db_mod
    from tests.conftest import _test_session_factory

    sk = Skater(first_name="Orphelin", last_name="FICTIF")
    db_session.add(sk)
    await db_session.flush()
    db_session.add(FrenchRankingLinkCandidate(licence_number="900001", skater_id=sk.id, status="pending"))
    await db_session.commit()

    monkeypatch.setattr(db_mod, "async_session_factory", _test_session_factory)
    await db_mod._merge_pair_skaters()

    db_session.expire_all()
    assert (await db_session.execute(select(Skater))).scalars().all() == []
    assert await _count_candidates(db_session) == 0
    assert (await db_session.execute(text("PRAGMA foreign_key_check"))).all() == []


async def test_fusion_purge_les_candidats_perimes_de_la_cible(client, admin_token, db_session):
    a = Skater(first_name="Zoé", last_name="CIBLE")
    b = Skater(first_name="Zoé", last_name="SOURCE", licence_number="900001")
    db_session.add_all([a, b])
    await db_session.flush()
    db_session.add(FrenchRankingLinkCandidate(licence_number="900003", skater_id=a.id,
                                              status="pending"))
    await db_session.commit()
    a_id, b_id = a.id, b.id

    resp = await client.post(
        "/api/skaters/merge",
        json={"target_id": a_id, "source_ids": [b_id]},
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    assert (await db_session.get(Skater, a_id)).licence_number == "900001"
    assert (await db_session.execute(select(FrenchRankingLinkCandidate))).scalars().all() == []


async def test_routes_admin_retelecharge_avant_de_rapprocher(client, admin_token, db_session, monkeypatch):
    """Avec une URL configurée, le bouton retélécharge le classement avant de rapprocher."""
    import app.services.french_ranking.cache as cache

    headers = {"Authorization": f"Bearer {admin_token}"}
    settings = _settings()
    settings.french_ranking_url = "https://exemple.fr/a.csv"
    db_session.add(settings)
    db_session.add(Skater(club="CEP", first_name="Zoé", last_name="FICTIF"))
    db_session.add(_cache_row(licence_number="111111", first_name="Ancien", last_name="CACHE"))
    await db_session.commit()

    real = cache._fetch_and_parse
    seen = []

    async def fake(url, *, client=None):
        seen.append(url)
        return await real(url, client=_client(lambda r: httpx.Response(200, text=CSV)))

    monkeypatch.setattr(cache, "_fetch_and_parse", fake)
    resp = await client.post("/api/admin/french-ranking/link", headers=headers)
    assert resp.status_code in (200, 201)
    body = resp.json()
    assert seen == ["https://exemple.fr/a.csv"]
    assert (body["linked"], body["refreshed"], body["entries"]) == (1, True, 1)
    assert body["url"] == "https://exemple.fr/a.csv" and body["fetched_at"]

    status = (await client.get("/api/admin/french-ranking/status", headers=headers)).json()
    assert status == {"url": "https://exemple.fr/a.csv", "fetched_at": body["fetched_at"], "entries": 1}


async def test_routes_admin_echec_telechargement(client, admin_token, db_session, monkeypatch):
    """Téléchargement impossible : erreur explicite, cache et patineurs inchangés."""
    import app.services.french_ranking.cache as cache

    headers = {"Authorization": f"Bearer {admin_token}"}
    settings = _settings()
    settings.french_ranking_url = "https://exemple.fr/a.csv"
    db_session.add(settings)
    skater = Skater(club="CEP", first_name="Zoé", last_name="FICTIF")
    db_session.add_all([skater, _cache_row()])
    await db_session.commit()
    skater_id = skater.id

    async def fail(url, *, client=None):
        return None

    monkeypatch.setattr(cache, "_fetch_and_parse", fail)
    resp = await client.post("/api/admin/french-ranking/link", headers=headers)
    assert resp.status_code == 502
    assert "Téléchargement du classement impossible" in resp.json()["detail"]
    db_session.expire_all()
    assert (await db_session.get(Skater, skater_id)).licence_number is None
    status = (await client.get("/api/admin/french-ranking/status", headers=headers)).json()
    assert status["entries"] == 1


async def test_route_status_admin_seulement(client, coach_token):
    headers = {"Authorization": f"Bearer {coach_token}"}
    assert (await client.get("/api/admin/french-ranking/status", headers=headers)).status_code == 403
