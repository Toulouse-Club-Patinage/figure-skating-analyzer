"""Routes optimize / substitutes / evaluate / ideal-team (effectif fictif)."""

from datetime import date

from app.services.france_clubs import settings_store
from tests.fc_helpers import SEASON, auth, comp, fr_entry, fs, seed_club, skater

BASE = f"/api/france-clubs/{SEASON}"
# Dates FICTIVES (catégories 2026-2027)
BIRTH = {"Novice": date(2012, 1, 1), "Minime": date(2014, 1, 1), "Junior": date(2009, 1, 1)}

# (prénom, catégorie, sexe, score)
ROSTER = [
    ("Ana", "Novice", "F", 40.0), ("Bea", "Novice", "F", 38.0), ("Cora", "Novice", "F", 36.0),
    ("Dina", "Novice", "F", 30.0), ("Ema", "Minime", "F", 33.0), ("Fey", "Minime", "F", 31.0),
    ("Gia", "Minime", "F", 25.0), ("Hana", "Junior", "F", 45.0), ("Ines", "Junior", "F", 42.0),
    ("Jules", "Novice", "H", 35.0),
]


async def _seed(db_session) -> dict[str, int]:
    await seed_club(db_session)
    c = await comp(db_session)
    ids = {}
    for i, (first, age, gender, total) in enumerate(ROSTER):
        lic = f"FIC-{i}"
        s = await skater(db_session, first, licence=lic)
        await fr_entry(db_session, lic, BIRTH[age], sex="M" if gender == "H" else "F")
        await fs(db_session, s, c, total, level="R1", age=age, gender=gender)
        ids[first] = s.id
    await db_session.commit()
    return ids


def _e(sid, division, age="Novice", gender="F", role="titular"):
    return {"skater_id": sid, "division": division, "age_category": age, "gender": gender,
            "role": role}


def _errors(evaluation):
    return [v for v in evaluation["violations"] if v["severity"] == "error"]


async def test_optimize_conforme(client, db_session, coach_token):
    await _seed(db_session)
    r = await client.post(BASE + "/optimize", json={}, headers=auth(coach_token))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"composition", "total", "shortfalls", "substitutes", "evaluation"}
    assert _errors(body["evaluation"]) == []
    assert body["shortfalls"] == []
    titulars = [e for e in body["composition"] if e["role"] == "titular"]
    assert len(titulars) == 10
    assert set(body["substitutes"]) == {"D1", "D2", "D3"}
    assert set(body["substitutes"]["D1"]) == {"proposals", "coverage"}

    ev = await client.post(BASE + "/evaluate", json={"composition": body["composition"]},
                           headers=auth(coach_token))
    assert ev.status_code == 200
    ev = ev.json()
    assert ev["total"] == body["total"] == ev["optimum_total"]
    assert ev["names"][str(titulars[0]["skater_id"])].endswith("FICTIF")


async def test_optimize_ignore_non_inclus(client, db_session, coach_token):
    ids = await _seed(db_session)
    await settings_store.upsert_skater_setting(db_session, SEASON, ids["Hana"], {"included": False})
    await db_session.commit()
    body = (await client.post(BASE + "/optimize", json={}, headers=auth(coach_token))).json()
    assert ids["Hana"] not in {e["skater_id"] for e in body["composition"]}
    # placée à la main, elle reste évaluée (pas de patineur_inconnu)
    comp_ = [_e(ids["Hana"], "D3", "Junior"), _e(ids["Ines"], "D3", "Junior")]
    ev = (await client.post(BASE + "/evaluate", json={"composition": comp_},
                            headers=auth(coach_token))).json()
    assert not [v for v in ev["violations"] if v["rule"] == "patineur_inconnu"]
    assert ev["divisions"]["D3"]["points"] > 0


async def test_evaluate_detecte_erreur(client, db_session, coach_token):
    ids = await _seed(db_session)
    comp_ = [_e(ids[n], "D3") for n in ("Ana", "Bea", "Cora")]
    r = await client.post(BASE + "/evaluate", json={"composition": comp_},
                          headers=auth(coach_token))
    assert r.status_code == 200
    rules = {v["rule"] for v in _errors(r.json())}
    assert "max_par_categorie" in rules


async def test_evaluate_patineur_inconnu(client, db_session, coach_token):
    await _seed(db_session)
    r = await client.post(BASE + "/evaluate", json={"composition": [_e(9999, "D3")]},
                          headers=auth(coach_token))
    assert r.status_code == 200
    assert "patineur_inconnu" in {v["rule"] for v in r.json()["violations"]}


async def test_overrides_non_persistes(client, db_session, coach_token):
    ids = await _seed(db_session)
    comp_ = [_e(ids["Ana"], "D3"), _e(ids["Bea"], "D3")]
    base = (await client.post(BASE + "/evaluate", json={"composition": comp_},
                              headers=auth(coach_token))).json()
    over = (await client.post(BASE + "/evaluate", json={
        "composition": comp_,
        "score_overrides": {str(ids["Ana"]): 80.0},
        "rules": {"reliability_threshold": 3},
    }, headers=auth(coach_token))).json()
    assert over["total"] > base["total"]
    auto = (await client.post(BASE + "/evaluate", json={
        "composition": comp_, "reference_modes": {"Novices dames": {"D3": "auto"}},
    }, headers=auth(coach_token))).json()
    assert auto["entries"][0]["reference"] == 36.0  # moyenne fictive des Novices dames R1
    refs = (await client.get(BASE + "/references", headers=auth(coach_token))).json()
    cell = next(c for c in refs["cells"] if c["key"] == "Novices dames" and c["division"] == "D3")
    assert cell["mode"] == "csnpa"
    skaters = (await client.get(BASE + "/skaters", headers=auth(coach_token))).json()
    ana = next(s for s in skaters if s["skater_id"] == ids["Ana"])
    assert ana["score_override"] is None and ana["effective_score"] == 40.0
    rules = (await client.get(BASE + "/rules", headers=auth(coach_token))).json()
    assert rules["reliability_threshold"] == 8


async def test_score_override_null_revient_a_l_auto(client, db_session, coach_token):
    ids = await _seed(db_session)
    await settings_store.upsert_skater_setting(db_session, SEASON, ids["Ana"],
                                               {"score_override": 10.0})
    await db_session.commit()
    comp_ = [_e(ids["Ana"], "D3"), _e(ids["Bea"], "D3")]
    persisted = (await client.post(BASE + "/evaluate", json={"composition": comp_},
                                   headers=auth(coach_token))).json()
    auto = (await client.post(BASE + "/evaluate", json={
        "composition": comp_, "score_overrides": {str(ids["Ana"]): None}},
        headers=auth(coach_token))).json()
    assert auto["total"] > persisted["total"]


async def test_composition_invalide_400(client, db_session, coach_token):
    ids = await _seed(db_session)
    sid = ids["Ana"]
    bad = [
        {"composition": "x"},
        {"composition": [{"skater_id": sid, "division": "D3"}]},
        {"composition": [_e(sid, "D3", role="capitaine")]},
        {"composition": [_e(sid, "D4")]},
        {"composition": [_e(sid, "D3", age="Vétéran")]},
        {"composition": [_e(sid, "D3", gender="X")]},
        {"composition": [_e("abc", "D3")]},
        {"composition": [_e(True, "D3")]},
        {"composition": [], "score_overrides": {"abc": 3}},
        {"composition": [], "score_overrides": {str(sid): -3}},
        {"composition": [], "reference_modes": {"Inconnue": {"D1": "auto"}}},
        {"composition": [], "rules": {"reliability_threshold": "x"}},
    ]
    for body in bad:
        r = await client.post(BASE + "/evaluate", json=body, headers=auth(coach_token))
        assert r.status_code == 400, body
        assert r.json()["detail"]
    r = await client.post(BASE + "/evaluate", json={}, headers=auth(coach_token))
    assert r.status_code == 400  # composition obligatoire pour evaluate


async def test_substitutes(client, db_session, coach_token):
    ids = await _seed(db_session)
    comp_ = [_e(ids["Ana"], "D3"), _e(ids["Bea"], "D3")]
    r = await client.post(BASE + "/substitutes", json={"composition": comp_},
                          headers=auth(coach_token))
    assert r.status_code == 200
    d3 = r.json()["D3"]
    assert d3["proposals"] and len(d3["proposals"]) <= 6
    assert {c["titular_id"] for c in d3["coverage"]} == {ids["Ana"], ids["Bea"]}


async def test_ideal_team(client, db_session, reader_token):
    await _seed(db_session)
    r = await client.get(BASE + "/ideal-team", headers=auth(reader_token))
    assert r.status_code == 200
    assert set(r.json()) >= {"composition", "total", "shortfalls", "substitutes", "evaluation"}


async def test_reader_peut_evaluer(client, db_session, reader_token):
    ids = await _seed(db_session)
    r = await client.post(BASE + "/evaluate", json={"composition": [_e(ids["Ana"], "D3")]},
                          headers=auth(reader_token))
    assert r.status_code == 200
    assert (await client.post(BASE + "/optimize", json={},
                              headers=auth(reader_token))).status_code == 200


async def test_skater_refuse(client, db_session, skater_token):
    await _seed(db_session)
    for path, body in (("/optimize", {}), ("/evaluate", {"composition": []}),
                       ("/substitutes", {"composition": []})):
        r = await client.post(BASE + path, json=body, headers=auth(skater_token))
        assert r.status_code == 403
    assert (await client.get(BASE + "/ideal-team",
                             headers=auth(skater_token))).status_code == 403


async def test_saison_invalide(client, admin_token):
    r = await client.post("/api/france-clubs/2026-2028/optimize", json={},
                          headers=auth(admin_token))
    assert r.status_code == 400


async def test_substitutes_ignore_titulaire_inconnu(client, db_session, coach_token):
    ids = await _seed(db_session)
    comp_ = [_e(ids["Ana"], "D3"), _e(ids["Bea"], "D3"), _e(9999, "D3")]
    r = await client.post(BASE + "/substitutes", json={"composition": comp_},
                          headers=auth(coach_token))
    assert r.status_code == 200
    assert {c["titular_id"] for c in r.json()["D3"]["coverage"]} == {ids["Ana"], ids["Bea"]}


async def test_ideal_team_avec_noms(client, db_session, reader_token):
    ids = await _seed(db_session)
    body = (await client.get(BASE + "/ideal-team", headers=auth(reader_token))).json()
    names = body["names"]
    assert {str(e["skater_id"]) for e in body["composition"]} <= set(names)
    assert names[str(ids["Ana"])] == "Ana FICTIF"
