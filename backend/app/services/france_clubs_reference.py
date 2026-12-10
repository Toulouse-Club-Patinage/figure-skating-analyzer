"""Scores de référence France Clubs : moyenne et médiane par catégorie et division.

Les points d'équipe valent 10 × score / score de référence. Ce service calcule
les références observées à partir des programmes libres importés.
"""

from __future__ import annotations

import re
import statistics
from collections import defaultdict
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_settings import AppSettings
from app.models.competition import Competition
from app.models.score import Score
from app.services.team_scoring import DEFAULT_MEDIANS, _build_median_key

REGIONAL_LEVELS = ("R1", "R2", "R3 A", "R3 B", "R3 C")

RULES_DESCRIPTION: dict[str, str] = {
    "D1": "Compétitions Tournoi de France (TDF, code tdf), niveau National, programme libre.",
    "D2": (
        "Compétitions Tournoi fédéral (TF, code tf), niveau Fédéral, programme libre, "
        "plus les R1 de catégorie Minime des compétitions régionales (cr)."
    ),
    "D3": (
        "Compétitions régionales (cr), niveaux R1 (sauf Minime), R2, R3 A, R3 B et R3 C, "
        "programme libre. Une catégorie Junior-Senior compte à la fois en Juniors et en Seniors."
    ),
}

_SEASON_PATTERN = re.compile(r"^(\d{4})-(\d{4})$")
_NO_KEY_REASON = "catégorie sans clé France Clubs"
_NO_DATE_REASON = "sans date"
_NO_LEVEL_REASON = "niveau non reconnu"


def division_for(
    competition_type: str | None, skating_level: str | None, age_group: str | None
) -> str | None:
    """Division France Clubs d'un score, ou None si la combinaison est hors règle."""
    if competition_type == "tdf" and skating_level == "National":
        return "D1"
    if competition_type == "tf" and skating_level == "Fédéral":
        return "D2"
    if competition_type == "cr" and skating_level in REGIONAL_LEVELS:
        if skating_level == "R1" and age_group == "Minime":
            return "D2"
        return "D3"
    return None


def reference_keys(category: str | None, age_group: str | None, gender: str | None) -> list[str]:
    """Clés de référence d'un score : une catégorie Junior-Senior compte en Juniors et en Seniors."""
    if age_group == "Junior-Senior":
        ages = ("Junior", "Senior")
    else:
        ages = (age_group,)
    return [k for k in (_build_median_key(category, a, gender) for a in ages) if k is not None]


def default_until(season: str) -> date:
    """31 décembre de la première année de la saison (« 2026-2027 » → 2026-12-31)."""
    match = _SEASON_PATTERN.match(season or "")
    if not match:
        raise ValueError(f"Saison invalide : {season!r} (format attendu : AAAA-AAAA)")
    return date(int(match.group(1)), 12, 31)


async def compute_reference_scores(session: AsyncSession, season: str, until: date) -> dict:
    stmt = (
        select(Score, Competition)
        .join(Competition, Score.competition_id == Competition.id)
        .where(
            Competition.season == season,
            Score.segment == "FS",
            Score.total_score.isnot(None),
            Competition.competition_type.in_(("tdf", "tf", "cr")),
        )
    )
    rows = (await session.execute(stmt)).all()

    settings = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
    current = (settings.default_team_medians if settings else None) or DEFAULT_MEDIANS

    totals: dict[tuple[str, str], list[float]] = defaultdict(list)
    per_competition: dict[tuple[str, str], dict[int, dict]] = defaultdict(dict)
    excluded: dict[tuple[str, int, str], dict] = {}

    def exclude(score: Score, competition: Competition, reason: str) -> None:
        entry = excluded.setdefault(
            (score.category or "", competition.id, reason),
            {
                "category": score.category,
                "competition_id": competition.id,
                "count": 0,
                "reason": reason,
            },
        )
        entry["count"] += 1

    for score, competition in rows:
        score_date = score.event_date or competition.date
        if score_date is not None and score_date > until:
            continue
        division = division_for(competition.competition_type, score.skating_level, score.age_group)
        if division is None:
            if score.skating_level is None:
                exclude(score, competition, _NO_LEVEL_REASON)
            continue
        if score_date is None:
            exclude(score, competition, _NO_DATE_REASON)
            continue
        keys = reference_keys(score.category, score.age_group, score.gender)
        if not keys:
            exclude(score, competition, _NO_KEY_REASON)
            continue
        for key in keys:
            totals[(key, division)].append(score.total_score)
            comp_entry = per_competition[(key, division)].setdefault(
                competition.id,
                {
                    "id": competition.id,
                    "name": competition.name,
                    "date": competition.date.isoformat() if competition.date else None,
                    "count": 0,
                },
            )
            comp_entry["count"] += 1

    order = {key: i for i, key in enumerate(DEFAULT_MEDIANS)}
    categories = []
    for (key, division), values in sorted(
        totals.items(), key=lambda item: (order.get(item[0][0], len(order)), item[0][1])
    ):
        categories.append({
            "key": key,
            "division": division,
            "count": len(values),
            "mean": round(statistics.mean(values), 2),
            "median": round(statistics.median(values), 2),
            "min": min(values),
            "max": max(values),
            "current_value": (current.get(key) or {}).get(division),
            "competitions": list(per_competition[(key, division)].values()),
        })

    untyped_stmt = (
        select(Competition, func.count(Score.id))
        .join(Score, Score.competition_id == Competition.id)
        .where(
            Competition.season == season,
            Competition.competition_type.is_(None),
            Score.segment == "FS",
            Score.total_score.isnot(None),
        )
        .group_by(Competition.id)
        .order_by(Competition.id)
    )
    untyped_competitions = [
        {
            "id": comp.id,
            "name": comp.name,
            "date": comp.date.isoformat() if comp.date else None,
            "fs_count": fs_count,
        }
        for comp, fs_count in (await session.execute(untyped_stmt)).all()
    ]

    return {
        "season": season,
        "until": until.isoformat(),
        "rules": RULES_DESCRIPTION,
        "categories": categories,
        "excluded": list(excluded.values()),
        "untyped_competitions": untyped_competitions,
    }
