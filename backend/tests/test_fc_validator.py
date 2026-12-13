"""Validateur de composition France Clubs (données fictives)."""

from app.services.france_clubs.types import Candidate, Entry, Rules
from app.services.france_clubs.validator import entry_points, evaluate

REFS = {
    ("D1", "Novice", "F"): 40.0,
    ("D2", "Novice", "F"): 30.0,
    ("D3", "Novice", "F"): 20.0,
    ("D1", "Junior", "F"): 50.0,
    ("D2", "Junior", "F"): 35.0,
    ("D3", "Junior", "F"): 25.0,
    ("D1", "Minime", "F"): 30.0,
    ("D2", "Minime", "F"): 25.0,
    ("D3", "Minime", "F"): 15.0,
    ("D1", "Novice", "H"): 38.0,
    ("D2", "Novice", "H"): 28.0,
    ("D3", "Novice", "H"): 18.0,
}


def cand(id, age="Novice", gender="F", level="R", score=30.0, **kw):
    return Candidate(skater_id=id, name=f"Patineur {id}", age_category=age,
                     gender=gender, level=level, score=score, **kw)


def tit(id, division, age="Novice", gender="F"):
    return Entry(id, division, age, gender, "titular")


def sub(id, division, age="Novice", gender="F"):
    return Entry(id, division, age, gender, "substitute")


def rules_of(ev):
    return [v.rule for v in ev.violations]


def by_rule(ev, rule):
    return [v for v in ev.violations if v.rule == rule]


def run(cands, comp, rules=Rules(), refs=REFS):
    return evaluate({c.skater_id: c for c in cands}, comp, refs, rules)


def test_points():
    assert entry_points(30.0, tit(1, "D3"), REFS) == 15.0
    assert entry_points(30.0, tit(1, "D3", "Senior"), REFS) is None
    assert entry_points(10.0, tit(1, "D1"), REFS) == 2.5
    assert entry_points(13.0, tit(1, "D2"), REFS) == 4.33


def test_equipe_conforme_sans_violation():
    cands = [cand(i) for i in range(1, 7)]
    comp = [tit(1, "D1"), tit(2, "D1"), tit(3, "D2"), tit(4, "D2"), tit(5, "D3"), tit(6, "D3")]
    ev = run(cands, comp)
    assert ev.violations == []
    assert ev.divisions["D1"] == {"points": 15.0, "titulars": 2, "substitutes": 0}
    assert ev.divisions["D2"]["points"] == 20.0
    assert ev.divisions["D3"]["points"] == 30.0
    assert ev.total == 65.0
    assert [r.points for r in ev.entries] == [7.5, 7.5, 10.0, 10.0, 15.0, 15.0]


def test_division_hors_filiere():
    ev = run([cand(1, level="N"), cand(2)], [tit(1, "D2"), tit(2, "D2")])
    [v] = by_rule(ev, "division_hors_filiere")
    assert v.severity == "error" and v.division == "D2" and v.skater_id == 1
    assert "Patineur 1" in v.message
    ev = run([cand(1, level="F"), cand(2)], [tit(1, "D3"), tit(2, "D3")])
    assert rules_of(ev) == ["division_hors_filiere"]


def test_r3_en_d1_et_exception():
    ev = run([cand(1, level="R3"), cand(2)], [tit(1, "D1"), tit(2, "D1")])
    assert rules_of(ev) == ["r3_en_d1"]
    ev = run([cand(1, level="R3", d1_exception=True), cand(2)], [tit(1, "D1"), tit(2, "D1")])
    assert ev.violations == []
    ev = run([cand(1, level="R3"), cand(2)], [tit(1, "D1"), tit(2, "D1")],
             rules=Rules(allow_r3_in_d1=True))
    assert ev.violations == []


def test_sous_classement():
    ev = run([cand(1), cand(2, age="Minime")], [tit(1, "D3", "Minime"), tit(2, "D3", "Minime")])
    [v] = ev.violations
    assert (v.rule, v.severity, v.skater_id) == ("sous_classement", "error", 1)


def test_surclassement_au_dela():
    ev = run([cand(1, age="Minime"), cand(2, age="Junior")],
             [tit(1, "D3", "Junior"), tit(2, "D3", "Junior")])
    [v] = ev.violations
    assert (v.rule, v.severity) == ("surclassement", "warning")
    # un cran de surclassement : permis
    ev = run([cand(1, age="Minime"), cand(2)], [tit(1, "D3"), tit(2, "D3")])
    assert ev.violations == []


def test_max_6_titulaires_division():
    cands = [cand(i, age=a, gender=g) for i, (a, g) in enumerate(
        [("Novice", "F"), ("Novice", "F"), ("Junior", "F"), ("Junior", "F"),
         ("Minime", "F"), ("Minime", "F"), ("Novice", "H")], start=1)]
    comp = [tit(c.skater_id, "D3", c.age_category, c.gender) for c in cands]
    ev = run(cands, comp)
    assert rules_of(ev) == ["max_titulaires_division"]
    assert ev.violations[0].division == "D3"


def test_min_2_titulaires_division():
    ev = run([cand(1), cand(2), cand(3)], [tit(1, "D3"), tit(2, "D3"), tit(3, "D2")])
    [v] = ev.violations
    assert (v.rule, v.division) == ("min_titulaires_division", "D2")
    ev = run([cand(1), cand(2)], [tit(1, "D3"), tit(2, "D3")])
    assert ev.violations == []


def test_max_2_par_categorie():
    ev = run([cand(1), cand(2), cand(3)], [tit(1, "D3"), tit(2, "D3"), tit(3, "D3")])
    [v] = ev.violations
    assert (v.rule, v.division, v.category) == ("max_par_categorie", "D3", "Novice F")


def test_max_18_titulaires():
    refs = {(d, a, g): 30.0 for d in ("D1", "D2", "D3") for a in ("Novice", "Junior", "Minime", "Senior")
            for g in ("F", "H")}
    cands, comp = [], []
    i = 0
    for d in ("D1", "D2", "D3"):
        for a, g in [("Novice", "F"), ("Novice", "H"), ("Junior", "F"), ("Junior", "H"),
                     ("Senior", "F"), ("Senior", "H")]:
            i += 1
            cands.append(cand(i, age=a, gender=g))
            comp.append(tit(i, d, a, g))
    i += 1
    cands.append(cand(i, age="Minime"))
    comp.append(tit(i, "D3", "Minime"))
    ev = run(cands, comp, refs=refs)
    assert "max_titulaires_club" in rules_of(ev)
    assert len(by_rule(ev, "max_titulaires_club")) == 1


def test_max_6_remplacants():
    cands = [cand(i, age=a, gender=g) for i, (a, g) in enumerate(
        [("Novice", "F"), ("Novice", "F"), ("Novice", "F"), ("Novice", "F"), ("Junior", "F"),
         ("Junior", "F"), ("Minime", "F"), ("Minime", "F"), ("Novice", "H")], start=1)]
    comp = [tit(1, "D1"), tit(2, "D1")] + [
        sub(c.skater_id, "D1", c.age_category, c.gender) for c in cands[2:]]
    ev = run(cands, comp)
    assert rules_of(ev) == ["max_remplacants_division"]
    assert ev.divisions["D1"]["substitutes"] == 7


def test_titulaire_plusieurs_divisions():
    ev = run([cand(1), cand(2), cand(3)], [tit(1, "D2"), tit(2, "D2"), tit(1, "D3"), tit(3, "D3")])
    [v] = ev.violations
    assert (v.rule, v.skater_id) == ("titulaire_plusieurs_divisions", 1)


def test_doublon_division():
    ev = run([cand(1), cand(2)], [tit(1, "D3"), tit(2, "D3"), sub(1, "D3")])
    [v] = ev.violations
    assert (v.rule, v.division, v.skater_id) == ("doublon_division", "D3", 1)


def test_remplacant_ailleurs_autorise():
    ev = run([cand(1), cand(2), cand(3), cand(4)],
             [tit(1, "D3"), tit(2, "D3"), tit(3, "D2"), tit(4, "D2"), sub(1, "D2"), sub(1, "D1")])
    assert ev.violations == []
    assert ev.divisions["D2"]["substitutes"] == 1
    assert ev.divisions["D1"]["titulars"] == 0


def test_remplacant_ineligible():
    ev = run([cand(1), cand(2), cand(3, level="N")], [tit(1, "D3"), tit(2, "D3"), sub(3, "D3")])
    assert rules_of(ev) == ["division_hors_filiere"]


def test_reference_manquante():
    ev = run([cand(1, age="Senior"), cand(2)], [tit(1, "D3", "Senior"), tit(2, "D3")])
    [v] = ev.violations
    assert (v.rule, v.severity) == ("reference_manquante", "error")
    assert ev.entries[0].points is None and ev.entries[0].reference is None
    assert ev.total == 15.0


def test_score_manquant():
    ev = run([cand(1, score=None), cand(2)], [tit(1, "D3"), tit(2, "D3")])
    [v] = ev.violations
    assert (v.rule, v.severity) == ("score_manquant", "warning")
    assert ev.entries[0].points == 0.0
    assert ev.total == 15.0


def test_patineur_inconnu():
    ev = run([cand(2)], [tit(99, "D3"), tit(2, "D3")])
    [v] = ev.violations
    assert (v.rule, v.severity, v.skater_id) == ("patineur_inconnu", "error", 99)
    assert ev.entries[0].points is None
    assert ev.total == 15.0


def test_categorie_inconnue():
    ev = run([cand(1, age=None), cand(2)], [tit(1, "D3"), tit(2, "D3")])
    [v] = ev.violations
    assert (v.rule, v.severity) == ("categorie_inconnue", "error")


def test_sexe_incoherent():
    ev = run([cand(1), cand(2, gender="H")], [tit(1, "D3", gender="H"), tit(2, "D3", gender="H")])
    [v] = ev.violations
    assert (v.rule, v.skater_id) == ("sexe_incoherent", 1)


def test_entree_invalide_sans_exception():
    ev = run([cand(1), cand(2)], [tit(1, "D4"), tit(2, "D3", "Vétéran")])
    assert "division_hors_filiere" in rules_of(ev)
    assert "reference_manquante" in rules_of(ev)


def test_messages_en_francais():
    ev = run([cand(1), cand(2), cand(3)], [tit(1, "D2"), tit(2, "D2"), tit(3, "D2")])
    [v] = ev.violations
    assert "2 maximum" in v.message
    assert v.message.startswith("D2 · Novice F")
    assert v.book_ref


def test_division_non_engagee():
    rules = Rules(engaged_divisions=("D1", "D3"))
    ev = run([cand(1), cand(2), cand(3), cand(4)],
             [tit(1, "D2"), tit(2, "D2"), tit(3, "D3"), tit(4, "D3")], rules=rules)
    [v] = ev.violations
    assert (v.rule, v.severity, v.division) == ("division_non_engagee", "warning", "D2")
    assert "D2 n'est pas engagée" in v.message and "D1, D3" in v.message
    assert "ses points sont comptés ici mais ne le seraient pas en compétition" in v.message
    assert ev.total == 50.0  # les points restent comptés
    # un remplaçant dans une division non engagée ne déclenche rien
    ev = run([cand(1), cand(2), cand(3)], [tit(1, "D3"), tit(2, "D3"), sub(3, "D2")], rules=rules)
    assert ev.violations == []
