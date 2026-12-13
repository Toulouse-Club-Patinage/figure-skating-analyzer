"""Effectif du club France Clubs et routes de réglage (données fictives)."""

from dataclasses import asdict
from datetime import date

from app.models.france_clubs import FranceClubsSkaterSetting
from app.services.france_clubs import settings_store
from app.services.france_clubs.roster import build_roster, load_context
from app.services.team_scoring import DEFAULT_MEDIANS
from tests.fc_helpers import PREV, SEASON, auth, comp, fr_entry, fs, seed_club, skater

BASE = f"/api/france-clubs/{SEASON}"
FAKE_BIRTH = date(2012, 3, 1)  # fictive : Novice en 2026-2027


def _by_name(rows):
    return {r.candidate.name: r for r in rows}


async def test_effectif_club_seulement(db_session):
    await seed_club(db_session)
    c = await comp(db_session)
    a = await skater(db_session, "Alma")
    b = await skater(db_session, "Berthe", club="AUTRE")
    nul = await skater(db_session, "Nulle")  # Score.club nul, Skater.club = sigle
    await fs(db_session, a, c, 30.0)
    await fs(db_session, b, c, 31.0, club="AUTRE")
    await fs(db_session, nul, c, 32.0, club=None)
    # rattaché au French Ranking du club, sans score
    await skater(db_session, "Lina", club=None, licence="L-1")
    await fr_entry(db_session, "L-1", FAKE_BIRTH)
    # licence d'un autre club : absent
    await skater(db_session, "Oda", club=None, licence="L-2")
    await fr_entry(db_session, "L-2", FAKE_BIRTH, club_raw="Autre Club")
    # score adulte seulement : absent
    adu = await skater(db_session, "Adèle")
    await fs(db_session, adu, c, 20.0, level="Adulte Bronze", age="Adulte")
    await db_session.commit()

    names = set(_by_name(await build_roster(db_session, SEASON)))
    assert names == {"Alma FICTIF", "Nulle FICTIF", "Lina FICTIF"}


async def test_sans_app_settings_effectif_vide(db_session):
    assert await build_roster(db_session, SEASON) == []


async def test_age_depuis_french_ranking(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Lina", licence="L-1")
    await fs(db_session, s, await comp(db_session), 30.0)
    await fr_entry(db_session, "L-1", FAKE_BIRTH, sex="M")
    await db_session.commit()

    row = _by_name(await build_roster(db_session, SEASON))["Lina FICTIF"]
    assert row.candidate.age_category == "Novice"
    assert row.candidate.gender == "H"          # sexe French Ranking prioritaire (M -> H)
    assert row.linked is True and row.filiere == "Régionale"
    dumped = repr(asdict(row))
    assert "2012" not in dumped and "birth" not in dumped


async def test_sexe_et_niveau_depuis_le_score(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Iris")
    await fs(db_session, s, await comp(db_session), 30.0, level="R3 B", gender="F")
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.candidate.gender == "F" and row.candidate.level == "R"  # R3 = régional
    assert row.candidate.age_category is None and row.linked is False
    assert row.allowed_divisions == ("D1", "D2", "D3")  # régional : D1 toujours possible
    assert row.included is True  # score cette saison


async def test_same_profile_blend(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Mila", licence="L-3")
    await fr_entry(db_session, "L-3", date(2011, 1, 1))  # Novice en 2025-26 et 2026-27
    await fs(db_session, s, await comp(db_session, PREV), 20.0, level="R1")
    await fs(db_session, s, await comp(db_session), 30.0, level="R1")
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.auto_label == "Moyenne 2026-27 et fin de saison 2025-26"
    assert row.auto_score == 25.0 and row.candidate.score == 25.0


async def test_changement_niveau_saison_en_cours(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Nora", licence="L-4")
    await fr_entry(db_session, "L-4", date(2011, 1, 1), filiere="Fédérale")
    await fs(db_session, s, await comp(db_session, PREV), 20.0, level="R2")
    await fs(db_session, s, await comp(db_session, ctype="tf"), 32.0, level="Fédéral")
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.candidate.level == "F"
    assert row.auto_label == "Moyenne 2026-27" and row.auto_score == 32.0


async def test_sans_saison_precedente(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Olga")
    await fs(db_session, s, await comp(db_session), 28.0)
    await fs(db_session, s, await comp(db_session), 30.0)
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.auto_label == "Moyenne 2026-27" and row.auto_score == 29.0


async def test_saison_precedente_seule(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Pia")
    await fs(db_session, s, await comp(db_session, PREV), 26.0)
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.auto_label == "Fin de saison 2025-26" and row.auto_score == 26.0
    assert row.included is False  # pas de licence French Ranking ni de score cette saison


async def test_scores_tous_clubs_pour_estimation(db_session):
    """Changement de club : les libres sous l'ancien sigle comptent dans l'estimation."""
    await seed_club(db_session)
    s = await skater(db_session, "Rita")
    await fs(db_session, s, await comp(db_session), 30.0)
    await fs(db_session, s, await comp(db_session), 40.0, club="ANCIEN")
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.auto_score == 35.0


async def test_override_score(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Sara")
    await fs(db_session, s, await comp(db_session), 30.0)
    await settings_store.upsert_skater_setting(db_session, SEASON, s.id, {
        "score_override": 55.0, "age_category_override": "Minime", "included": False})
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.candidate.score == 55.0 and row.auto_score == 30.0
    assert row.score_override == 55.0
    assert row.candidate.age_category == "Minime"
    assert row.included is False
    assert row.overrides["age_category_override"] == "Minime"


async def test_ancienne_surcharge_r3_lue_comme_regional(db_session):
    """Un niveau « R3 » enregistré avant la fusion des niveaux régionaux vaut « R »."""
    await seed_club(db_session)
    s = await skater(db_session, "Lou")
    await fs(db_session, s, await comp(db_session), 30.0, level="National")
    db_session.add(FranceClubsSkaterSetting(season=SEASON, skater_id=s.id, level_override="R3"))
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.candidate.level == "R"


async def test_load_context(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Tess")
    await fs(db_session, s, await comp(db_session), 30.0)
    await db_session.commit()
    rows, refs, rules = await load_context(db_session, SEASON)
    assert len(rows) == 1
    assert refs[("D1", "Novice", "F")] == DEFAULT_MEDIANS["Novices dames"]["D1"]
    assert rules.max_upgrade == 1


# ── Routes ──────────────────────────────────────────────────────────────────


async def _one_skater(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Lina", licence="L-1")
    await fs(db_session, s, await comp(db_session), 30.0)
    await fr_entry(db_session, "L-1", FAKE_BIRTH)
    await db_session.commit()
    return s


async def test_routes_droits(client, db_session, reader_token, coach_token, skater_token):
    s = await _one_skater(db_session)
    for path in ("/skaters", "/references", "/rules"):
        assert (await client.get(BASE + path, headers=auth(reader_token))).status_code == 200
        assert (await client.get(BASE + path, headers=auth(skater_token))).status_code == 403
    body = {"reliability_threshold": 5}
    assert (await client.put(BASE + "/rules", json=body,
                             headers=auth(reader_token))).status_code == 403
    r = await client.put(BASE + "/rules", json=body, headers=auth(coach_token))
    assert r.status_code == 200 and r.json()["reliability_threshold"] == 5
    put = f"{BASE}/skaters/{s.id}"
    assert (await client.put(put, json={"included": False},
                             headers=auth(reader_token))).status_code == 403
    assert (await client.put(put, json={"included": False},
                             headers=auth(coach_token))).status_code == 200


async def test_saison_invalide_400(client, admin_token):
    r = await client.get("/api/france-clubs/2026/skaters", headers=auth(admin_token))
    assert r.status_code == 400
    assert r.json()["detail"] == "Saison invalide : format attendu AAAA-AAAA."


async def test_override_negatif_400(client, db_session, coach_token):
    s = await _one_skater(db_session)
    r = await client.put(f"{BASE}/skaters/{s.id}", json={"score_override": -1},
                         headers=auth(coach_token))
    assert r.status_code == 400
    r = await client.put(f"{BASE}/skaters/{s.id}", json={"age_category_override": "Vétéran"},
                         headers=auth(coach_token))
    assert r.status_code == 400


async def test_put_skater_inconnu_404(client, db_session, coach_token):
    await seed_club(db_session)
    await db_session.commit()
    r = await client.put(f"{BASE}/skaters/9999", json={"included": True},
                         headers=auth(coach_token))
    assert r.status_code == 404


async def test_get_et_put_skaters(client, db_session, coach_token):
    s = await _one_skater(db_session)
    r = await client.get(BASE + "/skaters", headers=auth(coach_token))
    assert r.status_code == 200
    [item] = r.json()
    assert set(item) >= {
        "skater_id", "name", "age_category", "gender", "level", "filiere", "allowed_divisions",
        "included", "linked", "auto_score", "auto_label", "score_override", "effective_score",
        "overrides", "slider_max"}
    assert item["skater_id"] == s.id and item["age_category"] == "Novice"
    assert item["allowed_divisions"] == ["D1", "D2", "D3"]
    # plus haute référence des cases possibles : Novice ou Junior (surclassement 1), dames
    refs = [DEFAULT_MEDIANS[k][d] for k in ("Novices dames", "Juniors dames")
            for d in ("D1", "D2", "D3") if d in DEFAULT_MEDIANS[k]]
    assert item["slider_max"] == round(1.5 * max(refs), 1)

    r = await client.put(f"{BASE}/skaters/{s.id}", json={"score_override": 44.5},
                         headers=auth(coach_token))
    assert r.status_code == 200
    assert r.json()["effective_score"] == 44.5 and r.json()["auto_score"] == 30.0
    r = await client.put(f"{BASE}/skaters/{s.id}", json={"score_override": None},
                         headers=auth(coach_token))
    assert r.json()["effective_score"] == 30.0 and r.json()["score_override"] is None


async def test_reponse_sans_date_de_naissance(client, db_session, admin_token):
    await _one_skater(db_session)
    r = await client.get(BASE + "/skaters", headers=auth(admin_token))
    assert "2012-03-01" not in r.text and "birth" not in r.text


async def test_references_et_bascules(client, db_session, coach_token, reader_token):
    await seed_club(db_session)
    await db_session.commit()
    r = await client.get(BASE + "/references", headers=auth(reader_token))
    assert r.status_code == 200 and r.json()["threshold"] == 8
    cell = next(c for c in r.json()["cells"]
                if c["key"] == "Novices dames" and c["division"] == "D1")
    assert cell["mode"] == "csnpa" and cell["effective"] == DEFAULT_MEDIANS["Novices dames"]["D1"]
    r = await client.put(BASE + "/references/modes",
                         json={"modes": {"Novices dames": {"D1": "auto"}}},
                         headers=auth(coach_token))
    assert r.status_code == 200 and "cells" in r.json()
    r = await client.put(BASE + "/references/modes", json={"modes": {"Inconnue": {"D1": "auto"}}},
                         headers=auth(coach_token))
    assert r.status_code == 400
    assert (await client.put(BASE + "/references/modes", json={"modes": {}},
                             headers=auth(reader_token))).status_code == 403


async def test_rules_invalides_400(client, db_session, coach_token):
    r = await client.put(BASE + "/rules", json={"reliability_threshold": "beaucoup"},
                         headers=auth(coach_token))
    assert r.status_code == 400
    r = await client.get(BASE + "/rules", headers=auth(coach_token))
    assert r.json() == {"engaged_divisions": ["D1", "D2", "D3"], "reliability_threshold": 8,
                        "priority_division": None}


# ── Relecture : niveau hors France Clubs, appartenance au club, casse ──────────


async def test_finale_france_clubs_ignoree_pour_le_niveau(db_session):
    """Régionale qualifiée en finale FC (D1 → « National ») : profil inchangé, 50/50 gardé."""
    await seed_club(db_session)
    s = await skater(db_session, "Uma", licence="L-5")
    await fr_entry(db_session, "L-5", date(2011, 1, 1))
    await fs(db_session, s, await comp(db_session, PREV, day=date(2025, 11, 15)), 20.0, level="R1")
    await fs(db_session, s, await comp(db_session, PREV, ctype="france_clubs",
                                       day=date(2026, 3, 20)), 22.0, level="National")
    await fs(db_session, s, await comp(db_session), 30.0, level="R1")
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.candidate.level == "R"
    assert row.auto_label == "Moyenne 2026-27 et fin de saison 2025-26"
    # le libre FC compte dans la moyenne N-1 (pondérée) : (3×20 + 7×22) / 10
    assert row.auto_score == round((30.0 + (3 * 20.0 + 7 * 22.0) / 10) / 2, 2)


async def test_selection_france_clubs_ignoree_non_rapproche(db_session):
    """Régionale non rapprochée, sélection FC en D2 (« Fédéral ») : reste R, D3 autorisée."""
    await seed_club(db_session)
    s = await skater(db_session, "Vera")
    await fs(db_session, s, await comp(db_session, day=date(2026, 10, 10)), 30.0, level="R1")
    await fs(db_session, s, await comp(db_session, ctype="france_clubs", day=date(2026, 12, 5)),
             34.0, level="Fédéral")
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.candidate.level == "R" and "D3" in row.allowed_divisions
    assert row.auto_score == 32.0


async def test_patineur_parti_ni_rapproche_ni_inclus(db_session):
    await seed_club(db_session)
    s = await skater(db_session, "Wanda", club=None, licence="L-9")
    await fr_entry(db_session, "L-9", FAKE_BIRTH, club_raw="Autre Club")
    await fs(db_session, s, await comp(db_session, PREV), 25.0)            # N-1 sous le sigle
    await fs(db_session, s, await comp(db_session), 28.0, club="AUTRE")    # N ailleurs
    await db_session.commit()
    row = (await build_roster(db_session, SEASON))[0]
    assert row.linked is False and row.included is False


async def test_club_compare_sans_casse(db_session):
    await seed_club(db_session)
    a = await skater(db_session, "Xena", club=None)
    await fs(db_session, a, await comp(db_session), 30.0, club="clf")
    b = await skater(db_session, "Yael", club="club fictif de glace")
    await fs(db_session, b, await comp(db_session), 31.0, club=None)
    await db_session.commit()
    rows = await build_roster(db_session, SEASON)
    assert {r.candidate.name for r in rows} == {"Xena FICTIF", "Yael FICTIF"}
    assert all(r.included for r in rows)
