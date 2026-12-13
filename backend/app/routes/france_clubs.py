"""Routes du module France Clubs : réglages, effectif, optimisation, scénarios.

Lecture : admin, coach, reader (``reject_skater_role``) ; écriture : admin, coach
(``require_coach_or_admin``). Les services ne font que ``flush`` : les routes commitent.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from litestar import Request, Router, get, put
from litestar.di import Provide
from litestar.exceptions import ClientException, NotFoundException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.guards import reject_skater_role, require_coach_or_admin
from app.database import get_session
from app.models.skater import Skater
from app.services.france_clubs import settings_store
from app.services.france_clubs.references import reference_cells
from app.services.france_clubs.roster import RosterRow, build_roster, load_context
from app.services.france_clubs.rules import allowed_ages, season_start_year
from app.services.france_clubs.types import References, Rules

SEASON_ERROR = "Saison invalide : format attendu AAAA-AAAA."
SLIDER_FALLBACK = 100.0


def _bad(message: str) -> ClientException:
    return ClientException(status_code=400, detail=message)


def _check_season(season: str) -> None:
    try:
        season_start_year(season)
    except ValueError:
        raise _bad(SEASON_ERROR) from None


def _object(data: Any, what: str = "Le corps de la requête") -> dict:
    if not isinstance(data, dict):
        raise _bad(f"{what} doit être un objet JSON.")
    return data


def rules_dict(rules: Rules) -> dict:
    out = asdict(rules)
    out["engaged_divisions"] = list(rules.engaged_divisions)
    return out


def slider_max(row: RosterRow, refs: References, rules: Rules) -> float:
    c = row.candidate
    values = [refs[(d, a, c.gender)]
              for d in row.allowed_divisions for a in allowed_ages(c, rules)
              if c.gender and (d, a, c.gender) in refs]
    return round(1.5 * max(values), 1) if values else SLIDER_FALLBACK


def skater_item(row: RosterRow, refs: References, rules: Rules) -> dict:
    c = row.candidate
    return {
        "skater_id": c.skater_id,
        "name": c.name,
        "age_category": c.age_category,
        "gender": c.gender,
        "level": c.level,
        "filiere": row.filiere,
        "allowed_divisions": list(row.allowed_divisions),
        "included": row.included,
        "linked": row.linked,
        "auto_score": row.auto_score,
        "auto_label": row.auto_label,
        "score_override": row.score_override,
        "effective_score": c.score,
        "overrides": dict(row.overrides),
        "slider_max": slider_max(row, refs, rules),
    }


async def _references_payload(session: AsyncSession, season: str) -> dict:
    row = await settings_store.get_season(session, season)
    threshold = settings_store.rules_from(row).reliability_threshold
    cells = await reference_cells(session, season, row.reference_modes or {}, threshold)
    return {"cells": [asdict(c) for c in cells], "threshold": threshold}


# ── Références et règles ──────────────────────────────────────────────────────


@get("/{season:str}/references")
async def get_references(request: Request, session: AsyncSession, season: str) -> dict:
    reject_skater_role(request)
    _check_season(season)
    return await _references_payload(session, season)


@put("/{season:str}/references/modes")
async def put_reference_modes(
    request: Request, session: AsyncSession, season: str, data: Any
) -> dict:
    require_coach_or_admin(request)
    _check_season(season)
    body = _object(data)
    try:
        await settings_store.set_reference_modes(session, season, body.get("modes"))
    except ValueError as exc:
        raise _bad(str(exc)) from None
    await session.commit()
    return await _references_payload(session, season)


@get("/{season:str}/rules")
async def get_rules(request: Request, session: AsyncSession, season: str) -> dict:
    reject_skater_role(request)
    _check_season(season)
    row = await settings_store.get_season(session, season)
    return rules_dict(settings_store.rules_from(row))


@put("/{season:str}/rules")
async def put_rules(request: Request, session: AsyncSession, season: str, data: Any) -> dict:
    require_coach_or_admin(request)
    _check_season(season)
    try:
        rules = await settings_store.set_rules(session, season, _object(data))
    except ValueError as exc:
        raise _bad(str(exc)) from None
    await session.commit()
    return rules_dict(rules)


# ── Patineurs ─────────────────────────────────────────────────────────────────


@get("/{season:str}/skaters")
async def get_skaters(request: Request, session: AsyncSession, season: str) -> list[dict]:
    reject_skater_role(request)
    _check_season(season)
    rows, refs, rules = await load_context(session, season)
    return [skater_item(r, refs, rules) for r in rows]


@put("/{season:str}/skaters/{skater_id:int}")
async def put_skater(
    request: Request, session: AsyncSession, season: str, skater_id: int, data: Any
) -> dict:
    require_coach_or_admin(request)
    _check_season(season)
    body = _object(data)
    if await session.get(Skater, skater_id) is None:
        raise NotFoundException(detail=f"Patineur introuvable : {skater_id}.")
    if not any(r.candidate.skater_id == skater_id for r in await build_roster(session, season)):
        raise NotFoundException(
            detail="Ce patineur ne fait pas partie de l'effectif France Clubs de la saison.")
    try:
        await settings_store.upsert_skater_setting(session, season, skater_id, body)
    except ValueError as exc:
        raise _bad(str(exc)) from None
    await session.commit()
    rows, refs, rules = await load_context(session, season)
    row = next(r for r in rows if r.candidate.skater_id == skater_id)
    return skater_item(row, refs, rules)


ROUTE_HANDLERS = [
    get_references, put_reference_modes, get_rules, put_rules, get_skaters, put_skater,
]

router = Router(
    path="/api/france-clubs",
    route_handlers=ROUTE_HANDLERS,
    dependencies={"session": Provide(get_session)},
)
