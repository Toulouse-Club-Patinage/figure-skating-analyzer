"""Types partagés du noyau France Clubs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

AGES: tuple[str, ...] = ("Poussin", "Benjamin", "Minime", "Novice", "Junior", "Senior")
DIVISIONS: tuple[str, ...] = ("D1", "D2", "D3")

Level = Literal["N", "F", "R"]  # R : régional (R1, R2 et R3 confondus)
Gender = Literal["F", "H"]
Role = Literal["titular", "substitute"]


@dataclass(frozen=True)
class Rules:
    # Surclassement : une catégorie au-dessus au plus. Fixé par le club, ce n'est pas un
    # réglage de saison (jamais lu ni écrit par l'API) ; seuls les tests le mettent à 0.
    max_upgrade: int = 1
    engaged_divisions: tuple[str, ...] = DIVISIONS
    reliability_threshold: int = 8
    # Division dont on maximise d'abord les points (puis le total) ; None = total maximal.
    priority_division: str | None = None


@dataclass(frozen=True)
class Candidate:
    skater_id: int
    name: str
    age_category: str | None
    gender: Gender | None
    level: Level | None
    score: float | None


@dataclass(frozen=True)
class Entry:
    skater_id: int
    division: str
    age_category: str
    gender: Gender
    role: Role


# (division, âge, sexe) -> score de référence
References = dict[tuple[str, str, str], float]
