"""Score estimé (programme libre) d'un patineur pour France Clubs.

Saison précédente : moyenne pondérée par l'avancement de la saison (septembre = 1 …
juin = 10, minimum 1). Saison en cours : moyenne simple. Les deux sont mélangées à
50/50 si le profil (niveau et catégorie d'âge France Clubs) n'a pas changé.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.services.france_clubs.rules import season_start_year


@dataclass(frozen=True)
class ScorePoint:
    on: date
    total: float


@dataclass(frozen=True)
class Estimate:
    value: float | None
    basis: Literal["blend", "current", "previous", "none"]
    label: str


def _weight(on: date, start_year: int) -> int:
    return max(1, (on.year - start_year) * 12 + on.month - 8)


def weighted_mean(points: list[ScorePoint], start_year: int) -> float | None:
    if not points:
        return None
    weights = [_weight(p.on, start_year) for p in points]
    return sum(w * p.total for w, p in zip(weights, points)) / sum(weights)


def _short(start_year: int) -> str:
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def estimate(
    previous: list[ScorePoint], current: list[ScorePoint], same_profile: bool, season: str
) -> Estimate:
    start = season_start_year(season)
    current_label = f"Moyenne {_short(start)}"
    previous_label = f"Fin de saison {_short(start - 1)}"

    cur = sum(p.total for p in current) / len(current) if current else None
    prev = weighted_mean(previous, start - 1)

    if cur is not None and prev is not None and same_profile:
        return Estimate((cur + prev) / 2, "blend", f"{current_label} et {previous_label.lower()}")
    if cur is not None:
        return Estimate(cur, "current", current_label)
    if prev is not None:
        return Estimate(prev, "previous", previous_label)
    return Estimate(None, "none", "Aucun programme libre")
