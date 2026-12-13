"""Références effectives France Clubs : valeur CSNPA ou calcul de la saison, par case."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_settings import AppSettings
from app.services.france_clubs.rules import parse_reference_key
from app.services.france_clubs.types import DIVISIONS, References
from app.services.france_clubs_reference import compute_reference_scores, default_until
from app.services.team_scoring import DEFAULT_MEDIANS


@dataclass
class ReferenceCell:
    key: str
    division: str
    csnpa: float | None
    auto_mean: float | None
    auto_count: int
    mode: Literal["csnpa", "auto"]
    effective: float | None
    reliable: bool


async def reference_cells(
    session: AsyncSession, season: str, modes: dict[str, dict[str, str]], threshold: int
) -> list[ReferenceCell]:
    """Une case par clé de DEFAULT_MEDIANS × division présente dans le CSNPA ou le calcul.

    Le mode « auto » n'est retenu que si le calcul a au moins un score ; sinon la case
    reste en CSNPA.
    """
    settings = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
    csnpa_values = (settings.default_team_medians if settings else None) or DEFAULT_MEDIANS

    computed = await compute_reference_scores(session, season, default_until(season))
    auto = {(c["key"], c["division"]): c for c in computed["categories"]}

    cells: list[ReferenceCell] = []
    for key in DEFAULT_MEDIANS:
        csnpa_row = csnpa_values.get(key) or {}
        for division in DIVISIONS:
            csnpa = csnpa_row.get(division)
            calc = auto.get((key, division))
            if csnpa is None and calc is None:
                continue
            auto_mean = calc["mean"] if calc else None
            auto_count = calc["count"] if calc else 0
            wanted = (modes.get(key) or {}).get(division, "csnpa")
            mode: Literal["csnpa", "auto"] = (
                "auto" if wanted == "auto" and auto_count > 0 else "csnpa"
            )
            cells.append(ReferenceCell(
                key=key,
                division=division,
                csnpa=csnpa,
                auto_mean=auto_mean,
                auto_count=auto_count,
                mode=mode,
                effective=auto_mean if mode == "auto" else csnpa,
                reliable=auto_count >= threshold,
            ))
    return cells


def to_references(cells: list[ReferenceCell]) -> References:
    """Références du noyau ; ignore les couples et les cases sans valeur exploitable."""
    refs: References = {}
    for cell in cells:
        parsed = parse_reference_key(cell.key)
        if parsed is None or cell.effective is None or cell.effective <= 0:
            continue
        age, gender = parsed
        refs[(cell.division, age, gender)] = cell.effective
    return refs
