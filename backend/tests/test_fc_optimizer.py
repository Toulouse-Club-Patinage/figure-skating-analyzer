"""Optimiseur de l'équipe idéale France Clubs (données fictives)."""

import random
from collections import Counter
from itertools import product

import pytest

from app.services.france_clubs.optimizer import optimize, options
from app.services.france_clubs.types import Candidate, Entry, Rules
from app.services.france_clubs.validator import evaluate

ALL_DIVS = ("D1", "D2", "D3")


def cand(id, age="Novice", gender="F", level="R", score=30.0, **kw):
    return Candidate(skater_id=id, name=f"Patineur {id}", age_category=age,
                     gender=gender, level=level, score=score, **kw)


def per_division(result):
    return Counter(e.division for e in result.composition)


def errors(cands, comp, refs, rules):
    ev = evaluate({c.skater_id: c for c in cands}, comp, refs, rules)
    return [v for v in ev.violations if v.severity == "error"]


def test_options():
    refs = {("D2", "Novice", "F"): 30.0, ("D3", "Novice", "F"): 20.0, ("D3", "Junior", "F"): 25.0}
    assert sorted(options(cand(1), refs, Rules())) == [
        ("D2", "Novice", 10.0), ("D3", "Junior", 12.0), ("D3", "Novice", 15.0)]
    assert sorted(options(cand(1), refs, Rules(max_upgrade=0))) == [
        ("D2", "Novice", 10.0), ("D3", "Novice", 15.0)]
    for missing in ({"score": None}, {"age": None}, {"gender": None}, {"level": None}):
        assert options(cand(1, **missing), refs, Rules()) == []


def _random_case(seed):
    rng = random.Random(seed)
    refs = {(d, a, g): float(rng.randint(20, 50)) for d in ALL_DIVS
            for a in ("Minime", "Novice", "Junior") for g in ("F", "H")}
    cands = [cand(i, age=rng.choice(["Minime", "Novice", "Junior"]), gender=rng.choice("FH"),
                  level=rng.choice(["R", "R", "R", "F", "N"]), score=float(rng.randint(10, 60)))
             for i in range(1, 7)]
    return cands, refs


def _brute_force(cands, refs, rules):
    per_cand = []
    for c in cands:
        opts = [o for o in options(c, refs, rules) if o[0] in rules.engaged_divisions]
        per_cand.append([None] + [Entry(c.skater_id, d, a, c.gender, "titular") for d, a, _ in opts])
    best = None
    for combo in product(*per_cand):
        comp = [e for e in combo if e is not None]
        counts = Counter(e.division for e in comp)
        if any(counts[d] < 2 for d in rules.engaged_divisions):
            continue
        if errors(cands, comp, refs, rules):
            continue
        ev = evaluate({c.skater_id: c for c in cands}, comp, refs, rules)
        if best is None or ev.total > best:
            best = ev.total
    return best


def test_optimum_egal_force_brute():
    rules = Rules(max_upgrade=0, engaged_divisions=("D2", "D3"))
    feasible = 0
    for seed in range(10):
        cands, refs = _random_case(seed)
        expected = _brute_force(cands, refs, rules)
        result = optimize(cands, refs, rules)
        if expected is None:
            assert result.shortfalls
            continue
        feasible += 1
        assert result.shortfalls == []
        assert result.total == pytest.approx(expected, abs=0.01), seed
    assert feasible >= 5


def test_respecte_2_par_categorie_et_6_par_division():
    refs = {(d, "Novice", "F"): 30.0 for d in ALL_DIVS}
    cands = [cand(i, score=30.0 + i) for i in range(1, 11)]
    result = optimize(cands, refs, Rules(max_upgrade=0))
    per_cat = Counter((e.division, e.age_category, e.gender) for e in result.composition)
    assert max(per_cat.values()) <= 2
    assert max(per_division(result).values()) <= 6
    assert len(result.composition) == 6
    # les 6 meilleurs sont retenus
    assert {e.skater_id for e in result.composition} == set(range(5, 11))


def test_surclassement_utilise_si_utile():
    refs = {("D3", "Minime", "F"): 20.0, ("D3", "Novice", "F"): 40.0}
    cands = [cand(i, age="Minime", score=40.0) for i in (1, 2, 3)]
    result = optimize(cands, refs, Rules(engaged_divisions=("D3",)))
    assert len(result.composition) == 3
    assert sorted(e.age_category for e in result.composition) == ["Minime", "Minime", "Novice"]
    assert result.total == 50.0


def test_min_2_par_division():
    refs = {("D2", "Novice", "F"): 30.0, ("D3", "Novice", "F"): 20.0, ("D3", "Junior", "F"): 25.0}
    cands = [cand(1, level="F"), cand(2), cand(3),
             cand(4, age="Junior", score=50.0), cand(5, age="Junior", score=50.0)]
    rules = Rules(max_upgrade=0, engaged_divisions=("D2", "D3"))
    result = optimize(cands, refs, rules)
    assert per_division(result)["D2"] == 2
    assert result.total == 75.0
    assert result.shortfalls == []


def test_shortfall_si_effectif_insuffisant():
    refs = {(d, a, "F"): 30.0 for d in ALL_DIVS for a in ("Novice", "Junior")}
    cands = [cand(1, level="N"), cand(2, level="N"), cand(3, age="Junior", level="N")]
    result = optimize(cands, refs, Rules())
    assert result.shortfalls == ["D2", "D3"]
    assert {e.division for e in result.composition} == {"D1"}
    assert len(result.composition) == 3


def test_shortfall_relance_optimale():
    refs = {(d, a, g): 30.0 for d in ALL_DIVS for a in ("Novice", "Junior") for g in ("F", "H")}
    refs[("D3", "Novice", "F")] = 10.0  # D3 très rentable : attire le régional isolé
    cands = [cand(1, score=40.0), cand(2, level="F", score=20.0), cand(3, level="F", score=25.0),
             cand(4, level="F", gender="H"), cand(5, level="F", age="Junior", gender="H")]
    result = optimize(cands, refs, Rules())
    reference = optimize(cands, refs, Rules(engaged_divisions=("D1", "D2")))
    assert result.shortfalls == ["D3"]
    assert "D3" not in per_division(result)
    assert result.total == pytest.approx(reference.total, abs=0.001)
    assert all(per_division(result)[d] >= 2 for d in ("D1", "D2"))


def test_division_non_engagee_vide():
    refs = {(d, "Novice", g): 30.0 for d in ALL_DIVS for g in ("F", "H")}
    cands = [cand(i, gender="FH"[i % 2]) for i in range(1, 13)]
    result = optimize(cands, refs, Rules(engaged_divisions=("D1", "D3")))
    assert "D2" not in per_division(result)
    assert result.shortfalls == []


def test_case_sans_reference_ignoree():
    refs = {("D3", "Novice", "F"): 20.0}
    cands = [cand(1), cand(2), cand(3, age="Senior", score=80.0)]
    result = optimize(cands, refs, Rules(engaged_divisions=("D3",)))
    assert {e.skater_id for e in result.composition} == {1, 2}
    assert result.total == 30.0


def test_aucun_candidat():
    result = optimize([], {}, Rules())
    assert result.composition == [] and result.total == 0.0
    assert result.shortfalls == ["D1", "D2", "D3"]


def test_composition_sortie_conforme():
    rng = random.Random(42)
    refs = {(d, a, g): float(rng.randint(20, 50)) for d in ALL_DIVS
            for a in ("Poussin", "Benjamin", "Minime", "Novice", "Junior", "Senior") for g in ("F", "H")}
    cands = [cand(i, age=rng.choice(["Poussin", "Benjamin", "Minime", "Novice", "Junior", "Senior"]),
                  gender=rng.choice("FFH"), level=rng.choice(["N", "F", "R", "R", "R"]),
                  score=float(rng.randint(10, 90)))
             for i in range(1, 41)]
    rules = Rules()
    result = optimize(cands, refs, rules)
    assert result.shortfalls == []
    assert errors(cands, result.composition, refs, rules) == []
    assert len(result.composition) == 18
    ev = evaluate({c.skater_id: c for c in cands}, result.composition, refs, rules)
    assert ev.total == pytest.approx(result.total, abs=0.01)
    assert all(e.role == "titular" for e in result.composition)


def test_manque_choisit_la_bonne_division():
    # A ne vaut cher qu'en D3, B qu'en D2 : aucune division ne peut en avoir 2 en restant
    # « au bon endroit », mais D2 = {A, B} est valide (et D3 = {A, B} aussi).
    refs = {("D2", "Novice", "F"): 10.0, ("D3", "Novice", "F"): 40.0,
            ("D2", "Junior", "F"): 40.0, ("D3", "Junior", "F"): 10.0}
    cands = [cand(1, score=30.0), cand(2, age="Junior", score=30.0)]
    result = optimize(cands, refs, Rules(max_upgrade=0))
    assert len(result.composition) == 2
    assert len({e.division for e in result.composition}) == 1
    assert result.total == 37.5
    assert len(result.shortfalls) == 2


def _brute_force_divisions(cands, refs, rules):
    per_cand = []
    for c in cands:
        opts = [o for o in options(c, refs, rules) if o[0] in rules.engaged_divisions]
        per_cand.append([None] + [Entry(c.skater_id, d, a, c.gender, "titular") for d, a, _ in opts])
    best = (0, 0.0)
    for combo in product(*per_cand):
        comp = [e for e in combo if e is not None]
        if errors(cands, comp, refs, rules):
            continue
        ev = evaluate({c.skater_id: c for c in cands}, comp, refs, rules)
        filled = sum(1 for d in rules.engaged_divisions if ev.divisions[d]["titulars"] >= 2)
        key = (filled, round(ev.total, 2))
        if key > best:
            best = key
    return best


def test_force_brute_trois_divisions_avec_manques():
    rules = Rules(max_upgrade=0)
    with_shortfall = 0
    for seed in range(12):
        rng = random.Random(1000 + seed)
        refs = {(d, a, g): float(rng.randint(10, 50)) for d in ALL_DIVS
                for a in ("Novice", "Junior") for g in ("F", "H")}
        cands = [cand(i, age=rng.choice(["Novice", "Junior"]), gender=rng.choice("FH"),
                      level=rng.choice(["R", "R", "R", "F", "N"]), score=float(rng.randint(10, 60)))
                 for i in range(1, 6)]
        filled, total = _brute_force_divisions(cands, refs, rules)
        result = optimize(cands, refs, rules)
        assert 3 - len(result.shortfalls) == filled, seed
        assert result.total == pytest.approx(total, abs=0.01), seed
        assert errors(cands, result.composition, refs, rules) == []
        with_shortfall += bool(result.shortfalls)
    assert with_shortfall >= 5


def test_total_est_un_float():
    result = optimize([], {}, Rules())
    assert isinstance(result.total, float)
    assert isinstance(optimize([cand(1)], {("D3", "Novice", "F"): 20.0}, Rules()).total, float)


# --- Priorité de division (réglage de saison) ---

def _cas_priorite():
    """Les Novices valent 10 en D1 et 20 en D2 ; les Juniors 5 partout."""
    refs = {("D1", "Novice", "F"): 40.0, ("D2", "Novice", "F"): 20.0,
            ("D1", "Junior", "F"): 40.0, ("D2", "Junior", "F"): 40.0}
    cands = [cand(1, score=40.0), cand(2, score=40.0),
             cand(3, age="Junior", score=20.0), cand(4, age="Junior", score=20.0)]
    return cands, refs


def test_sans_priorite_total_maximal():
    cands, refs = _cas_priorite()
    res = optimize(cands, refs, Rules(max_upgrade=0, engaged_divisions=("D1", "D2")))
    assert {e.skater_id for e in res.composition if e.division == "D2"} == {1, 2}
    assert res.total == 50.0


def test_priorite_d1_maximise_d_abord_la_d1():
    cands, refs = _cas_priorite()
    rules = Rules(max_upgrade=0, engaged_divisions=("D1", "D2"), priority_division="D1")
    res = optimize(cands, refs, rules)
    assert {e.skater_id for e in res.composition if e.division == "D1"} == {1, 2}
    assert res.total == 30.0  # total réel, non pondéré
    assert errors(cands, res.composition, refs, rules) == []


def test_priorite_division_non_engagee_ignoree():
    cands, refs = _cas_priorite()
    rules = Rules(max_upgrade=0, engaged_divisions=("D1", "D2"), priority_division="D3")
    assert optimize(cands, refs, rules).total == 50.0


def test_priorite_ne_sacrifie_pas_une_division():
    """Remplir les divisions engagées reste prioritaire sur la division choisie."""
    refs = {(d, "Novice", "F"): 20.0 for d in ALL_DIVS}
    cands = [cand(i, score=float(20 + i)) for i in range(1, 5)]
    rules = Rules(max_upgrade=0, engaged_divisions=("D1", "D2"), priority_division="D1")
    assert per_division(optimize(cands, refs, rules)) == {"D1": 2, "D2": 2}


def _brute_force_priorite(cands, refs, rules):
    per_cand = []
    for c in cands:
        opts = [o for o in options(c, refs, rules) if o[0] in rules.engaged_divisions]
        per_cand.append([None] + [Entry(c.skater_id, d, a, c.gender, "titular") for d, a, _ in opts])
    best = None
    for combo in product(*per_cand):
        comp = [e for e in combo if e is not None]
        counts = Counter(e.division for e in comp)
        if any(counts[d] < 2 for d in rules.engaged_divisions):
            continue
        if errors(cands, comp, refs, rules):
            continue
        ev = evaluate({c.skater_id: c for c in cands}, comp, refs, rules)
        key = (round(ev.divisions[rules.priority_division]["points"], 2), round(ev.total, 2))
        if best is None or key > best:
            best = key
    return best


@pytest.mark.parametrize("seed", range(15))
def test_priorite_egale_force_brute(seed):
    cands, refs = _random_case(seed)
    rules = Rules(max_upgrade=0, engaged_divisions=("D2", "D3"), priority_division="D3")
    res = optimize(cands, refs, rules)
    expected = _brute_force_priorite(cands, refs, rules)
    if expected is None:
        return
    ev = evaluate({c.skater_id: c for c in cands}, res.composition, refs, rules)
    assert (round(ev.divisions["D3"]["points"], 2), res.total) == expected
