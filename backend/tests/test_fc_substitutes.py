"""Remplaçants France Clubs avec coulissage (données fictives)."""

import random

from app.services.france_clubs.optimizer import optimize
from app.services.france_clubs.substitutes import as_entries, propose_substitutes
from app.services.france_clubs.types import AGES, Candidate, Entry, Rules
from app.services.france_clubs.validator import evaluate


def cand(id, age="Novice", gender="F", level="R", score=30.0, **kw):
    return Candidate(skater_id=id, name=f"Patineur {id}", age_category=age,
                     gender=gender, level=level, score=score, **kw)


def tit(id, division, age="Novice", gender="F"):
    return Entry(id, division, age, gender, "titular")


def test_remplacant_couvre_titulaire_meme_categorie():
    refs = {("D3", "Novice", "F"): 20.0}
    cands = [cand(1), cand(2), cand(3, score=24.0)]
    result = propose_substitutes(cands, [tit(1, "D3"), tit(2, "D3")], refs, Rules())
    assert set(result) == {"D1", "D2", "D3"}
    assert result["D1"] == ([], []) and result["D2"] == ([], [])
    proposals, coverage = result["D3"]
    [p] = proposals
    assert (p.skater_id, p.age_category, p.gender, p.titular_elsewhere) == (3, "Novice", "F", None)
    assert sorted(c.titular_id for c in p.covers) == [1, 2]
    assert all(c.points == 12.0 and c.cascade is None for c in p.covers)
    assert [(s.titular_id, s.best_id, s.best_points, s.second_id) for s in coverage] == [
        (1, 3, 12.0, None), (2, 3, 12.0, None)]


def test_coulissage_avec_cascade():
    refs = {("D1", "Novice", "F"): 40.0, ("D2", "Novice", "F"): 30.0}
    cands = [cand(1, score=40.0), cand(2, score=40.0), cand(3, score=60.0), cand(4, score=20.0),
             cand(5, level="R", score=30.0)]
    titulars = [tit(1, "D1"), tit(2, "D1"), tit(3, "D2"), tit(4, "D2")]
    result = propose_substitutes(cands, titulars, refs, Rules())
    proposals, coverage = result["D1"]
    by_id = {p.skater_id: p for p in proposals}
    assert by_id[5].titular_elsewhere is None  # régionale : la D1 est possible, remplaçant direct
    p4 = by_id[4]
    assert p4.titular_elsewhere == "D2 Novice F"
    # 5,0 en D1 − 6,67 perdus en D2 + 10,0 de la régionale qui reprend sa place
    cover = next(c for c in p4.covers if c.titular_id == 1)
    assert cover.points == 8.33
    assert cover.cascade == ("D2", 5, 10.0)
    slot1 = next(s for s in coverage if s.titular_id == 1)
    assert (slot1.best_id, slot1.best_points) == (4, 8.33)
    # La régionale non titulaire couvre directement les titulaires de D1.
    assert {c.titular_id for c in by_id[5].covers} == {1, 2}


def test_cascade_sans_recomblement():
    refs = {("D1", "Novice", "F"): 20.0, ("D2", "Novice", "F"): 40.0}
    cands = [cand(1), cand(2), cand(3, score=40.0), cand(4)]
    result = propose_substitutes(cands, [tit(1, "D1"), tit(2, "D1"), tit(3, "D2"), tit(4, "D2")],
                                 refs, Rules())
    # pour 3 : 20 en D1 − 10 en D2 + personne pour la remplacer
    p3 = next(p for p in result["D1"][0] if p.skater_id == 3)
    assert next(c for c in p3.covers if c.titular_id == 1).cascade == ("D2", None, 0.0)


def test_au_plus_6_par_division():
    cats = [(a, g) for a in ("Minime", "Novice", "Junior") for g in ("F", "H")]
    refs = {("D3", a, g): 20.0 for a, g in cats}
    titulars = [tit(i, "D3", a, g) for i, (a, g) in enumerate(cats, start=1)]
    cands = [cand(i, age=a, gender=g) for i, (a, g) in enumerate(cats, start=1)]
    cands += [cand(100 + i, age=a, gender=g, score=20.0 + i)
              for i, (a, g) in enumerate(cats + cats)]
    proposals, coverage = propose_substitutes(cands, titulars, refs, Rules(max_upgrade=0))["D3"]
    assert 1 <= len(proposals) <= 6
    assert len({p.skater_id for p in proposals}) == len(proposals)
    assert all(s.best_id is not None for s in coverage)
    assert len(propose_substitutes(cands, titulars, refs, Rules(max_upgrade=0),
                                   max_per_division=2)["D3"][0]) == 2


def test_aucun_remplacant_si_aucun_recours():
    refs = {("D3", "Novice", "F"): 20.0}
    cands = [cand(1), cand(2), cand(3, level="N"), cand(4, score=None), cand(5, gender="H")]
    proposals, coverage = propose_substitutes(
        cands, [tit(1, "D3"), tit(2, "D3")], refs, Rules())["D3"]
    assert proposals == []
    assert [(s.best_id, s.best_points, s.second_id, s.second_points) for s in coverage] == [
        (None, 0.0, None, 0.0)] * 2


def test_respecte_2_par_categorie():
    # 2 Novice F et 2 Junior F titulaires : une Junior F non titulaire ne peut remplacer une
    # Novice F (il y aurait 3 Junior F) ; elle couvre seulement les Junior F
    refs = {("D3", "Novice", "F"): 20.0, ("D3", "Junior", "F"): 20.0}
    cands = [cand(1), cand(2), cand(3, age="Junior"), cand(6, age="Junior"),
             cand(4, age="Junior", score=40.0)]
    titulars = [tit(1, "D3"), tit(2, "D3"), tit(3, "D3", "Junior"), tit(6, "D3", "Junior")]
    [p] = propose_substitutes(cands, titulars, refs, Rules())["D3"][0]
    assert (p.skater_id, p.age_category) == (4, "Junior")
    assert {c.titular_id for c in p.covers} == {3, 6}


def test_ignore_les_remplacants_deja_dans_la_composition():
    refs = {("D3", "Novice", "F"): 20.0}
    cands = [cand(1), cand(2), cand(3, score=24.0)]
    comp = [tit(1, "D3"), tit(2, "D3"), Entry(9, "D3", "Novice", "F", "substitute")]
    proposals, _ = propose_substitutes(cands, comp, refs, Rules())["D3"]
    assert [p.skater_id for p in proposals] == [3]


def test_as_entries_conforme():
    rng = random.Random(7)
    refs = {(d, a, g): float(rng.randint(20, 50)) for d in ("D1", "D2", "D3")
            for a in AGES for g in ("F", "H")}
    cands = [cand(i, age=rng.choice(AGES), gender=rng.choice("FFH"),
                  level=rng.choice(["N", "F", "R", "R", "R"]), score=float(rng.randint(10, 90)))
             for i in range(1, 41)]
    rules = Rules()
    titulars = optimize(cands, refs, rules).composition
    proposals = propose_substitutes(cands, titulars, refs, rules)
    subs = as_entries(proposals)
    assert subs and all(e.role == "substitute" for e in subs)
    assert {e.division for e in subs} <= {"D1", "D2", "D3"}
    ev = evaluate({c.skater_id: c for c in cands}, titulars + subs, refs, rules)
    assert [v for v in ev.violations if v.severity == "error"] == []
    for division, (props, _) in proposals.items():
        assert [e.skater_id for e in subs if e.division == division] == [p.skater_id for p in props]


def test_pas_de_coulissage_vers_une_division_inferieure():
    """Un titulaire de D1 ne descend pas en D2 ; un titulaire de D2 peut monter en D1."""
    refs = {("D1", "Novice", "F"): 40.0, ("D2", "Novice", "F"): 20.0}
    cands = [cand(1, score=40.0), cand(2, score=40.0), cand(3, score=30.0), cand(4, score=30.0)]
    titulars = [tit(1, "D1"), tit(2, "D1"), tit(3, "D2"), tit(4, "D2")]
    result = propose_substitutes(cands, titulars, refs, Rules())
    d2_props, _ = result["D2"]
    assert all(not (p.titular_elsewhere or "").startswith("D1") for p in d2_props)
    d1_props, _ = result["D1"]
    assert {p.titular_elsewhere for p in d1_props} <= {"D2 Novice F", None}
