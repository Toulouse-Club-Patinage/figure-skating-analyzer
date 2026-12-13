"""Routes du module France Clubs : réglages, effectif, optimisation, scénarios.

Lecture : admin, coach, reader (``reject_skater_role``) ; écriture : admin, coach
(``require_coach_or_admin``). Les services ne font que ``flush`` : les routes commitent.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any

from litestar import Request, Router, delete, get, post, put
from litestar.di import Provide
from litestar.exceptions import ClientException, NotFoundException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.guards import reject_skater_role, require_coach_or_admin
from app.database import get_session
from app.models.france_clubs import FranceClubsScenario
from app.models.skater import Skater
from app.models.user import User
from app.services.france_clubs import payload, scenarios, settings_store
from app.services.france_clubs.references import reference_cells
from app.services.france_clubs.roster import RosterRow, build_roster, load_context
from app.services.france_clubs.optimizer import optimize
from app.services.france_clubs.rules import allowed_ages, season_start_year
from app.services.france_clubs.substitutes import Proposals, as_entries, propose_substitutes
from app.services.france_clubs.types import Entry, References, Rules
from app.services.france_clubs.validator import evaluate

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


# ── Optimisation et évaluation (sans état) ────────────────────────────────────

def parse_composition(raw: Any) -> list[Entry]:
    try:
        return payload.parse_composition(raw)
    except ValueError as exc:
        raise _bad(str(exc)) from None


def parse_score_overrides(raw: Any) -> dict[int, float | None]:
    try:
        return payload.parse_score_overrides(raw)
    except ValueError as exc:
        raise _bad(str(exc)) from None


async def settings_with_overrides(
    session: AsyncSession, season: str, body: dict
) -> tuple[dict[str, dict[str, str]], Rules, dict[int, float | None]]:
    """Réglages persistés + surcharges du corps (``reference_modes``, ``rules``,
    ``score_overrides``), validés, sans rien écrire."""
    modes_in = body.get("reference_modes")
    rules_in = body.get("rules")
    scores = parse_score_overrides(body.get("score_overrides"))
    try:
        if modes_in is not None:
            settings_store.validate_reference_modes(modes_in)
        rules_data = settings_store.validate_rules(rules_in) if rules_in is not None else {}
    except ValueError as exc:
        raise _bad(str(exc)) from None
    row = await settings_store.get_season(session, season)
    modes = dict(row.reference_modes or {})
    if modes_in is not None:
        modes = settings_store.merge_reference_modes(modes, modes_in)
    rules = settings_store.rules_from_data({**(row.rules or {}), **rules_data})
    return modes, rules, scores


async def context_with_overrides(
    session: AsyncSession, season: str, body: dict
) -> tuple[list[RosterRow], References, Rules]:
    modes, rules, scores = await settings_with_overrides(session, season, body)
    rows, refs, rules = await load_context(session, season, reference_modes=modes, rules=rules)
    for r in rows:
        sid = r.candidate.skater_id
        if sid in scores:
            value = scores[sid]
            r.candidate = replace(r.candidate, score=value if value is not None else r.auto_score)
    return rows, refs, rules


def substitutes_json(proposals: Proposals) -> dict:
    return {div: {"proposals": [asdict(p) for p in props],
                  "coverage": [asdict(c) for c in coverage]}
            for div, (props, coverage) in proposals.items()}


def optimize_payload(rows: list[RosterRow], refs: References, rules: Rules) -> dict:
    included = [r.candidate for r in rows if r.included]
    result = optimize(included, refs, rules)
    proposals = propose_substitutes(included, result.composition, refs, rules)
    composition = result.composition + as_entries(proposals)
    evaluation = evaluate({r.candidate.skater_id: r.candidate for r in rows}, composition,
                          refs, rules)
    placed = {e.skater_id for e in composition}
    return {
        "composition": [asdict(e) for e in composition],
        "total": result.total,
        "shortfalls": list(result.shortfalls),
        "substitutes": substitutes_json(proposals),
        "evaluation": asdict(evaluation),
        "names": {str(r.candidate.skater_id): r.candidate.name for r in rows
                  if r.candidate.skater_id in placed},
    }


async def evaluation_payload(
    session: AsyncSession, rows: list[RosterRow], refs: References, rules: Rules,
    composition: list[Entry],
) -> dict:
    """``asdict(Evaluation)`` + ``optimum_total`` (mêmes réglages) + ``names``."""
    by_id = {r.candidate.skater_id: r.candidate for r in rows}
    evaluation = evaluate(by_id, composition, refs, rules)
    optimum = optimize([r.candidate for r in rows if r.included], refs, rules).total
    names = {sid: by_id[sid].name for sid in {e.skater_id for e in composition} if sid in by_id}
    unknown = {e.skater_id for e in composition} - set(names)
    if unknown:
        for sk in (await session.execute(select(Skater).where(Skater.id.in_(unknown)))).scalars():
            names[sk.id] = f"{sk.first_name} {sk.last_name}".strip()
    out = asdict(evaluation)
    out["optimum_total"] = optimum
    out["names"] = {str(k): v for k, v in names.items()}
    return out


@post("/{season:str}/optimize", status_code=200)
async def post_optimize(request: Request, session: AsyncSession, season: str,
                        data: Any = None) -> dict:
    reject_skater_role(request)
    _check_season(season)
    body = _object(data if data is not None else {})
    rows, refs, rules = await context_with_overrides(session, season, body)
    return optimize_payload(rows, refs, rules)


@get("/{season:str}/ideal-team")
async def get_ideal_team(request: Request, session: AsyncSession, season: str) -> dict:
    reject_skater_role(request)
    _check_season(season)
    rows, refs, rules = await load_context(session, season)
    return optimize_payload(rows, refs, rules)


@post("/{season:str}/substitutes", status_code=200)
async def post_substitutes(request: Request, session: AsyncSession, season: str,
                           data: Any = None) -> dict:
    reject_skater_role(request)
    _check_season(season)
    body = _object(data)
    composition = parse_composition(body.get("composition"))
    rows, refs, rules = await context_with_overrides(session, season, body)
    roster_ids = {r.candidate.skater_id for r in rows}
    titulars = [e for e in composition if e.role == "titular" and e.skater_id in roster_ids]
    titular_ids = {e.skater_id for e in titulars}
    candidates = [r.candidate for r in rows if r.included or r.candidate.skater_id in titular_ids]
    return substitutes_json(propose_substitutes(candidates, titulars, refs, rules))


@post("/{season:str}/evaluate", status_code=200)
async def post_evaluate(request: Request, session: AsyncSession, season: str,
                        data: Any = None) -> dict:
    reject_skater_role(request)
    _check_season(season)
    body = _object(data)
    composition = parse_composition(body.get("composition"))
    rows, refs, rules = await context_with_overrides(session, season, body)
    return await evaluation_payload(session, rows, refs, rules, composition)


# ── Scénarios ─────────────────────────────────────────────────────────────────


async def _scenario(session: AsyncSession, season: str, scenario_id: int) -> FranceClubsScenario:
    sc = await session.get(FranceClubsScenario, scenario_id)
    if sc is None or sc.season != season:
        raise NotFoundException(detail="Scénario introuvable pour cette saison.")
    return sc


async def _author_names(session: AsyncSession, user_ids: set[str]) -> dict[str, str]:
    if not user_ids:
        return {}
    users = (await session.execute(select(User).where(User.id.in_(user_ids)))).scalars()
    return {u.id: u.display_name for u in users}


async def _scenario_detail(session: AsyncSession, sc: FranceClubsScenario) -> dict:
    data = sc.payload or {}
    rows, refs, rules = await scenarios.snapshot_context(session, sc.season, data)
    composition = payload.parse_composition(data.get("composition") or [])
    names = await _author_names(session, {sc.created_by} if sc.created_by else set())
    return {
        "id": sc.id,
        "name": sc.name,
        "created_by_name": names.get(sc.created_by) if sc.created_by else None,
        "updated_at": sc.updated_at.isoformat() if sc.updated_at else None,
        "payload": data,
        "evaluation": await evaluation_payload(session, rows, refs, rules, composition),
    }


def _validated(fn, raw: Any):
    try:
        return fn(raw)
    except ValueError as exc:
        raise _bad(str(exc)) from None


@get("/{season:str}/scenarios")
async def list_scenarios(request: Request, session: AsyncSession, season: str) -> list[dict]:
    reject_skater_role(request)
    _check_season(season)
    items = (await session.execute(
        select(FranceClubsScenario).where(FranceClubsScenario.season == season)
        .order_by(FranceClubsScenario.updated_at.desc(), FranceClubsScenario.id.desc())
    )).scalars().all()
    names = await _author_names(session, {sc.created_by for sc in items if sc.created_by})
    out = []
    if not items:
        return out
    # Effectif et cases de référence chargés une fois ; chaque scénario y applique ses réglages.
    base_rows = await build_roster(session, season)
    cells = await reference_cells(session, season, {}, Rules().reliability_threshold)
    for sc in items:
        data = sc.payload or {}
        rules = settings_store.rules_from_data(data.get("rules") or {})
        refs = scenarios.references_for_modes(cells, data.get("reference_modes") or {})
        rows = scenarios.with_snapshot_scores(base_rows, data)
        by_id = {r.candidate.skater_id: r.candidate for r in rows}
        ev = evaluate(by_id, payload.parse_composition(data.get("composition") or []),
                      refs, rules)
        out.append({
            "id": sc.id,
            "name": sc.name,
            "created_by_name": names.get(sc.created_by) if sc.created_by else None,
            "updated_at": sc.updated_at.isoformat() if sc.updated_at else None,
            "total": ev.total,
            "divisions": {d: ev.divisions.get(d, {}).get("points", 0.0)
                          for d in ("D1", "D2", "D3")},
            "errors": sum(1 for v in ev.violations if v.severity == "error"),
        })
    return out


@post("/{season:str}/scenarios", status_code=201)
async def create_scenario(request: Request, session: AsyncSession, season: str,
                          data: Any = None) -> dict:
    require_coach_or_admin(request)
    _check_season(season)
    body = _object(data)
    name = _validated(scenarios.normalize_name, body.get("name"))
    shared = await scenarios.shared_snapshot(session, season)
    snapshot = _validated(lambda raw: scenarios.normalize_payload(raw, shared),
                          body.get("payload"))
    user_id = request.scope.get("state", {}).get("user_id")
    sc = FranceClubsScenario(season=season, name=name, payload=snapshot, created_by=user_id)
    session.add(sc)
    await session.commit()
    await session.refresh(sc)
    return await _scenario_detail(session, sc)


@get("/{season:str}/scenarios/{scenario_id:int}")
async def get_scenario(request: Request, session: AsyncSession, season: str,
                       scenario_id: int) -> dict:
    reject_skater_role(request)
    _check_season(season)
    return await _scenario_detail(session, await _scenario(session, season, scenario_id))


@put("/{season:str}/scenarios/{scenario_id:int}")
async def update_scenario(request: Request, session: AsyncSession, season: str,
                          scenario_id: int, data: Any = None) -> dict:
    require_coach_or_admin(request)
    _check_season(season)
    body = _object(data)
    sc = await _scenario(session, season, scenario_id)
    if "name" in body:
        sc.name = _validated(scenarios.normalize_name, body["name"])
    if "payload" in body:
        shared = await scenarios.shared_snapshot(session, season)
        sc.payload = _validated(lambda raw: scenarios.normalize_payload(raw, shared),
                                body["payload"])
    await session.commit()
    await session.refresh(sc)
    return await _scenario_detail(session, sc)


@delete("/{season:str}/scenarios/{scenario_id:int}")
async def delete_scenario(request: Request, session: AsyncSession, season: str,
                          scenario_id: int) -> None:
    require_coach_or_admin(request)
    _check_season(season)
    await session.delete(await _scenario(session, season, scenario_id))
    await session.commit()


@post("/{season:str}/scenarios/{scenario_id:int}/apply", status_code=200)
async def apply_scenario(request: Request, session: AsyncSession, season: str,
                         scenario_id: int) -> dict:
    require_coach_or_admin(request)
    _check_season(season)
    sc = await _scenario(session, season, scenario_id)
    await scenarios.apply_to_settings(session, season, sc.payload or {})
    await session.commit()
    return {"applied": True, "scenario_id": sc.id}


ROUTE_HANDLERS = [
    get_references, put_reference_modes, get_rules, put_rules, get_skaters, put_skater,
    post_optimize, get_ideal_team, post_substitutes, post_evaluate,
    list_scenarios, create_scenario, get_scenario, update_scenario, delete_scenario,
    apply_scenario,
]

router = Router(
    path="/api/france-clubs",
    route_handlers=ROUTE_HANDLERS,
    dependencies={"session": Provide(get_session)},
)
