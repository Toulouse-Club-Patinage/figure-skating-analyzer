"""Estimation du score (programme libre) d'un patineur pour France Clubs."""

from datetime import date

import pytest

from app.services.france_clubs.estimation import Estimate, ScorePoint, estimate, weighted_mean

SEASON = "2026-2027"
PREV = [ScorePoint(date(2025, 10, 15), 20.0), ScorePoint(date(2026, 3, 10), 30.0)]


def test_weighted_mean():
    # octobre 2025 -> poids 2, mars 2026 -> poids 7
    assert round(weighted_mean(PREV, 2025), 2) == 27.78


def test_poids_minimum_1():
    # août (mois 8) -> poids 0 ramené à 1 ; avril 2026 -> poids 8
    pts = [ScorePoint(date(2025, 8, 20), 10.0), ScorePoint(date(2026, 4, 1), 19.0)]
    assert weighted_mean(pts, 2025) == pytest.approx((10.0 * 1 + 19.0 * 8) / 9)


def test_poids_juin():
    # juin de la 2e année -> poids 10 ; septembre -> 1
    pts = [ScorePoint(date(2025, 9, 1), 10.0), ScorePoint(date(2026, 6, 30), 21.0)]
    assert weighted_mean(pts, 2025) == pytest.approx((10.0 + 210.0) / 11)


def test_weighted_mean_vide():
    assert weighted_mean([], 2025) is None


def test_blend():
    e = estimate(PREV, [ScorePoint(date(2026, 11, 20), 32.0)], True, SEASON)
    assert e.basis == "blend" and round(e.value, 2) == 29.89
    assert e.label == "Moyenne 2026-27 et fin de saison 2025-26"


def test_saison_en_cours_moyenne_simple():
    cur = [ScorePoint(date(2026, 9, 20), 30.0), ScorePoint(date(2027, 3, 1), 40.0)]
    e = estimate([], cur, True, SEASON)
    assert e.basis == "current" and e.value == pytest.approx(35.0)


def test_changement_de_profil_saison_en_cours_seule():
    e = estimate(PREV, [ScorePoint(date(2026, 11, 20), 32.0)], False, SEASON)
    assert e.basis == "current" and e.value == pytest.approx(32.0)
    assert e.label == "Moyenne 2026-27"


def test_pas_encore_patine():
    e = estimate(PREV, [], False, SEASON)
    assert e.basis == "previous" and round(e.value, 2) == 27.78
    assert e.label == "Fin de saison 2025-26"


def test_aucun_score():
    e = estimate([], [], True, SEASON)
    assert e == Estimate(value=None, basis="none", label="Aucun programme libre")


def test_saison_invalide():
    with pytest.raises(ValueError):
        estimate(PREV, [], True, "2026")
