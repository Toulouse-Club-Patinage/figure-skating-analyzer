"""Types partagés du noyau France Clubs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

AGES: tuple[str, ...] = ("Poussin", "Benjamin", "Minime", "Novice", "Junior", "Senior")
DIVISIONS: tuple[str, ...] = ("D1", "D2", "D3")

Level = Literal["N", "F", "R", "R3"]
Gender = Literal["F", "H"]
Role = Literal["titular", "substitute"]


@dataclass(frozen=True)
class Rules:
    allow_r3_in_d1: bool = False
    max_upgrade: int = 1
    engaged_divisions: tuple[str, ...] = DIVISIONS
    reliability_threshold: int = 8


@dataclass(frozen=True)
class Candidate:
    skater_id: int
    name: str
    age_category: str | None
    gender: Gender | None
    level: Level | None
    score: float | None
    d1_exception: bool = False


@dataclass(frozen=True)
class Entry:
    skater_id: int
    division: str
    age_category: str
    gender: Gender
    role: Role


# (division, âge, sexe) -> score de référence
References = dict[tuple[str, str, str], float]
