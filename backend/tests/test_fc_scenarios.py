"""Scénarios France Clubs enregistrés (données fictives)."""

from sqlalchemy import select

from app.models.france_clubs import FranceClubsScenario
from app.models.skater import Skater
from app.services.france_clubs import settings_store
from tests.fc_helpers import PREV, SEASON, auth
from tests.test_fc_routes import _e, _seed

BASE = f"/api/france-clubs/{SEASON}"


def _payload(ids, **extra):
    p = {"composition": [_e(ids["Ana"], "D3"), _e(ids["Bea"], "D3"),
                         _e(ids["Hana"], "D2", "Junior"), _e(ids["Ines"], "D2", "Junior")],
         "reference_modes": {}, "score_overrides": {}, "rules": {}}
    p.update(extra)
    return p


async def _create(client, token, ids, name="Variante A", **extra):
    return await client.post(BASE + "/scenarios", json={"name": name, "payload": _payload(ids, **extra)},
                             headers=auth(token))


async def test_creation_liste_detail(client, db_session, coach_token, coach_user):
    ids = await _seed(db_session)
    r = await _create(client, coach_token, ids)
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["name"] == "Variante A" and "evaluation" in created
    sid = created["id"]

    r = await client.get(BASE + "/scenarios", headers=auth(coach_token))
    assert r.status_code == 200
    [item] = r.json()
    assert item["id"] == sid and item["name"] == "Variante A"
    assert item["created_by_name"] == coach_user[0].display_name
    assert item["updated_at"]
    assert set(item["divisions"]) == {"D1", "D2", "D3"}
    assert item["divisions"]["D3"] > 0 and item["divisions"]["D1"] == 0
    assert item["total"] == round(sum(item["divisions"].values()), 2)
    assert item["errors"] == 0

    r = await client.get(f"{BASE}/scenarios/{sid}", headers=auth(coach_token))
    assert r.status_code == 200
    body = r.json()
    assert body["payload"]["composition"][0]["skater_id"] == ids["Ana"]
    assert body["evaluation"]["total"] == item["total"]
    assert "optimum_total" in body["evaluation"]


async def test_evaluation_instantane(client, db_session, coach_token):
    """Le scénario est évalué avec SES réglages, pas avec les réglages partagés du moment."""
    ids = await _seed(db_session)
    sid = (await _create(client, coach_token, ids,
                         score_overrides={str(ids["Ana"]): 80.0})).json()["id"]
    # réglages partagés modifiés ensuite : sans effet sur le scénario
    await settings_store.upsert_skater_setting(db_session, SEASON, ids["Ana"],
                                               {"score_override": 5.0})
    await settings_store.set_reference_modes(db_session, SEASON,
                                             {"Novices dames": {"D3": "auto"}})
    await db_session.commit()
    ev = (await client.get(f"{BASE}/scenarios/{sid}", headers=auth(coach_token))).json()
    ana = next(e for e in ev["evaluation"]["entries"] if e["entry"]["skater_id"] == ids["Ana"])
    from app.services.team_scoring import DEFAULT_MEDIANS
    ref = DEFAULT_MEDIANS["Novices dames"]["D3"]
    assert ana["reference"] == ref
    assert ana["points"] == round(10 * 80.0 / ref, 2)


async def test_erreurs_comptees(client, db_session, coach_token):
    ids = await _seed(db_session)
    payload = _payload(ids)
    payload["composition"] = [_e(ids[n], "D3") for n in ("Ana", "Bea", "Cora")]
    await client.post(BASE + "/scenarios", json={"name": "Trop", "payload": payload},
                      headers=auth(coach_token))
    [item] = (await client.get(BASE + "/scenarios", headers=auth(coach_token))).json()
    assert item["errors"] >= 1


async def test_renommer_remplacer_supprimer(client, db_session, coach_token):
    ids = await _seed(db_session)
    sid = (await _create(client, coach_token, ids)).json()["id"]
    r = await client.put(f"{BASE}/scenarios/{sid}", json={"name": "  Variante B  "},
                         headers=auth(coach_token))
    assert r.status_code == 200 and r.json()["name"] == "Variante B"
    new_payload = _payload(ids)
    new_payload["composition"] = new_payload["composition"][:2]
    r = await client.put(f"{BASE}/scenarios/{sid}", json={"payload": new_payload},
                         headers=auth(coach_token))
    assert r.status_code == 200 and len(r.json()["payload"]["composition"]) == 2
    assert r.json()["name"] == "Variante B"
    r = await client.delete(f"{BASE}/scenarios/{sid}", headers=auth(coach_token))
    assert r.status_code == 204
    assert (await client.get(f"{BASE}/scenarios/{sid}",
                             headers=auth(coach_token))).status_code == 404


async def test_nom_vide_et_payload_invalide_400(client, db_session, coach_token):
    ids = await _seed(db_session)
    assert (await _create(client, coach_token, ids, name="   ")).status_code == 400
    assert (await client.post(BASE + "/scenarios", json={"payload": _payload(ids)},
                              headers=auth(coach_token))).status_code == 400
    bad = _payload(ids)
    bad["composition"] = [_e(ids["Ana"], "D9")]
    assert (await client.post(BASE + "/scenarios", json={"name": "x", "payload": bad},
                              headers=auth(coach_token))).status_code == 400
    sid = (await _create(client, coach_token, ids)).json()["id"]
    assert (await client.put(f"{BASE}/scenarios/{sid}", json={"name": ""},
                             headers=auth(coach_token))).status_code == 400


async def test_autre_saison_404(client, db_session, coach_token):
    ids = await _seed(db_session)
    sid = (await _create(client, coach_token, ids)).json()["id"]
    other = f"/api/france-clubs/{PREV}/scenarios/{sid}"
    assert (await client.get(other, headers=auth(coach_token))).status_code == 404
    assert (await client.put(other, json={"name": "x"},
                             headers=auth(coach_token))).status_code == 404
    assert (await client.delete(other, headers=auth(coach_token))).status_code == 404
    assert (await client.post(other + "/apply", headers=auth(coach_token))).status_code == 404
    assert (await client.get(f"/api/france-clubs/{PREV}/scenarios",
                             headers=auth(coach_token))).json() == []


async def test_droits(client, db_session, coach_token, reader_token, skater_token):
    ids = await _seed(db_session)
    sid = (await _create(client, coach_token, ids)).json()["id"]
    assert (await client.get(BASE + "/scenarios", headers=auth(reader_token))).status_code == 200
    assert (await client.get(f"{BASE}/scenarios/{sid}",
                             headers=auth(reader_token))).status_code == 200
    assert (await _create(client, reader_token, ids)).status_code == 403
    assert (await client.put(f"{BASE}/scenarios/{sid}", json={"name": "x"},
                             headers=auth(reader_token))).status_code == 403
    assert (await client.delete(f"{BASE}/scenarios/{sid}",
                                headers=auth(reader_token))).status_code == 403
    assert (await client.post(f"{BASE}/scenarios/{sid}/apply",
                              headers=auth(reader_token))).status_code == 403
    assert (await client.get(BASE + "/scenarios", headers=auth(skater_token))).status_code == 403


async def test_apply(client, db_session, coach_token):
    ids = await _seed(db_session)
    # réglages partagés avant : Bea ajustée, une bascule auto hors instantané
    await settings_store.upsert_skater_setting(db_session, SEASON, ids["Bea"],
                                               {"score_override": 12.0, "included": False})
    await settings_store.set_reference_modes(db_session, SEASON,
                                             {"Juniors dames": {"D3": "auto"}})
    await db_session.commit()
    sid = (await _create(client, coach_token, ids,
                         score_overrides={str(ids["Ana"]): 50.0},
                         reference_modes={"Novices dames": {"D3": "auto"}})).json()["id"]
    r = await client.post(f"{BASE}/scenarios/{sid}/apply", headers=auth(coach_token))
    assert r.status_code == 200

    skaters = {s["skater_id"]: s for s in
               (await client.get(BASE + "/skaters", headers=auth(coach_token))).json()}
    assert skaters[ids["Ana"]]["score_override"] == 50.0
    assert skaters[ids["Bea"]]["score_override"] is None   # absente de l'instantané
    assert skaters[ids["Bea"]]["included"] is False        # autres réglages conservés
    cells = (await client.get(BASE + "/references", headers=auth(coach_token))).json()["cells"]
    mode = {(c["key"], c["division"]): c["mode"] for c in cells}
    assert mode[("Novices dames", "D3")] == "auto"
    assert mode[("Juniors dames", "D3")] == "csnpa"


async def test_fusion_patineurs_reecrit_les_scenarios(client, db_session, admin_token,
                                                      coach_token):
    ids = await _seed(db_session)
    doublon = Skater(first_name="Ana", last_name="FICTIF-DOUBLON")
    db_session.add(doublon)
    await db_session.commit()
    payload = _payload(ids, score_overrides={str(doublon.id): 44.0, str(ids["Bea"]): 33.0})
    payload["composition"][0]["skater_id"] = doublon.id
    r = await client.post(BASE + "/scenarios", json={"name": "Avec doublon", "payload": payload},
                          headers=auth(coach_token))
    assert r.status_code == 201
    r = await client.post("/api/skaters/merge",
                          json={"target_id": ids["Ana"], "source_ids": [doublon.id]},
                          headers=auth(admin_token))
    assert r.status_code == 200, r.text
    db_session.expire_all()
    sc = (await db_session.execute(select(FranceClubsScenario))).scalar_one()
    assert sc.payload["composition"][0]["skater_id"] == ids["Ana"]
    assert sc.payload["score_overrides"] == {str(ids["Ana"]): 44.0, str(ids["Bea"]): 33.0}


async def test_fusion_conflit_surcharge_cible_gagne(client, db_session, admin_token, coach_token):
    ids = await _seed(db_session)
    doublon = Skater(first_name="Ana", last_name="FICTIF-DOUBLON")
    db_session.add(doublon)
    await db_session.commit()
    payload = _payload(ids, score_overrides={str(doublon.id): 44.0, str(ids["Ana"]): 41.0})
    await client.post(BASE + "/scenarios", json={"name": "Conflit", "payload": payload},
                      headers=auth(coach_token))
    await client.post("/api/skaters/merge",
                      json={"target_id": ids["Ana"], "source_ids": [doublon.id]},
                      headers=auth(admin_token))
    db_session.expire_all()
    sc = (await db_session.execute(select(FranceClubsScenario))).scalar_one()
    assert sc.payload["score_overrides"] == {str(ids["Ana"]): 41.0}


async def test_payload_partiel_complete_par_les_reglages_partages(client, db_session, coach_token):
    """evaluate {composition} et POST scenarios {payload: {composition}} donnent le même total."""
    ids = await _seed(db_session)
    await settings_store.upsert_skater_setting(db_session, SEASON, ids["Ana"],
                                               {"score_override": 52.0})
    await settings_store.set_reference_modes(db_session, SEASON,
                                             {"Novices dames": {"D3": "auto"}})
    await settings_store.set_rules(db_session, SEASON, {"reliability_threshold": 5})
    await db_session.commit()
    composition = _payload(ids)["composition"]
    ev = (await client.post(BASE + "/evaluate", json={"composition": composition},
                            headers=auth(coach_token))).json()
    r = await client.post(BASE + "/scenarios",
                          json={"name": "Partiel", "payload": {"composition": composition}},
                          headers=auth(coach_token))
    assert r.status_code == 201
    created = r.json()
    assert created["evaluation"]["total"] == ev["total"]
    assert created["payload"]["score_overrides"] == {str(ids["Ana"]): 52.0}
    assert created["payload"]["reference_modes"] == {"Novices dames": {"D3": "auto"}}
    assert created["payload"]["rules"] == {"engaged_divisions": ["D1", "D2", "D3"],
                                          "reliability_threshold": 5, "priority_division": None}
    [item] = (await client.get(BASE + "/scenarios", headers=auth(coach_token))).json()
    assert item["total"] == ev["total"]

    # mise à jour partielle du payload : mêmes compléments ; clé fournie vide = respectée
    r = await client.put(f"{BASE}/scenarios/{created['id']}",
                         json={"payload": {"composition": composition, "score_overrides": {}}},
                         headers=auth(coach_token))
    assert r.json()["payload"]["score_overrides"] == {}
    assert r.json()["payload"]["reference_modes"] == {"Novices dames": {"D3": "auto"}}


async def test_liste_plusieurs_scenarios_reglages_differents(client, db_session, coach_token):
    ids = await _seed(db_session)
    await _create(client, coach_token, ids, name="CSNPA")
    await _create(client, coach_token, ids, name="Auto",
                  reference_modes={"Novices dames": {"D3": "auto"}})
    items = {i["name"]: i for i in
             (await client.get(BASE + "/scenarios", headers=auth(coach_token))).json()}
    for name, item in items.items():
        detail = (await client.get(f"{BASE}/scenarios/{item['id']}",
                                   headers=auth(coach_token))).json()
        assert item["total"] == detail["evaluation"]["total"], name
    assert items["CSNPA"]["total"] != items["Auto"]["total"]


async def _merge_case(client, db_session, admin_token, coach_token, target_role, source_role):
    ids = await _seed(db_session)
    doublon = Skater(first_name="Ana", last_name="FICTIF-DOUBLON")
    db_session.add(doublon)
    await db_session.commit()
    payload = _payload(ids)
    payload["composition"] = [
        _e(ids["Ana"], "D3", role=target_role), _e(doublon.id, "D3", role=source_role),
        _e(doublon.id, "D2", role="substitute"), _e(ids["Bea"], "D3"),
    ]
    r = await client.post(BASE + "/scenarios", json={"name": "Doublon", "payload": payload},
                          headers=auth(coach_token))
    assert r.status_code == 201
    r = await client.post("/api/skaters/merge",
                          json={"target_id": ids["Ana"], "source_ids": [doublon.id]},
                          headers=auth(admin_token))
    assert r.status_code == 200, r.text
    db_session.expire_all()
    sc = (await db_session.execute(select(FranceClubsScenario))).scalar_one()
    return ids, [(e["skater_id"], e["division"], e["role"]) for e in sc.payload["composition"]]


async def test_fusion_sans_doublon_cible_titulaire(client, db_session, admin_token, coach_token):
    ids, got = await _merge_case(client, db_session, admin_token, coach_token,
                                 "titular", "substitute")
    ana = ids["Ana"]
    assert got == [(ana, "D3", "titular"), (ana, "D2", "substitute"), (ids["Bea"], "D3", "titular")]


async def test_fusion_sans_doublon_garde_le_titulaire(client, db_session, admin_token, coach_token):
    ids, got = await _merge_case(client, db_session, admin_token, coach_token,
                                 "substitute", "titular")
    ana = ids["Ana"]
    assert got == [(ana, "D3", "titular"), (ana, "D2", "substitute"), (ids["Bea"], "D3", "titular")]
