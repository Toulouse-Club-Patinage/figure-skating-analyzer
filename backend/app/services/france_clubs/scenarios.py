"""Scénarios France Clubs : instantané {composition, reference_modes, score_overrides, rules}.

Un scénario s'évalue avec SES réglages (bascules absentes = CSNPA, scores absents =
calcul automatique, règles absentes = défauts), indépendamment des réglages partagés.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.france_clubs import FranceClubsScenario
from app.models.skater import Skater
from app.services.france_clubs import payload as payload_mod
from app.services.france_clubs import settings_store
from app.services.france_clubs.roster import RosterRow, load_context
from app.services.france_clubs.types import References, Rules

NAME_MAX = 200


def normalize_name(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Le nom du scénario est obligatoire.")
    name = raw.strip()
    if len(name) > NAME_MAX:
        raise ValueError(f"Le nom du scénario ne doit pas dépasser {NAME_MAX} caractères.")
    return name


def normalize_payload(raw: Any) -> dict:
    """Valide et normalise un instantané ; ValueError en français."""
    if not isinstance(raw, dict):
        raise ValueError("Le contenu du scénario (payload) doit être un objet.")
    composition = payload_mod.parse_composition(raw.get("composition", []))
    modes = raw.get("reference_modes") or {}
    settings_store.validate_reference_modes(modes)
    scores = payload_mod.parse_score_overrides(raw.get("score_overrides"))
    rules = settings_store.validate_rules(raw.get("rules") or {})
    return {
        "composition": [asdict(e) for e in composition],
        "reference_modes": settings_store.merge_reference_modes({}, modes),
        "score_overrides": {str(k): v for k, v in scores.items() if v is not None},
        "rules": rules,
    }


def snapshot_scores(data: dict) -> dict[int, float]:
    out: dict[int, float] = {}
    for key, value in (data.get("score_overrides") or {}).items():
        try:
            if value is not None:
                out[int(key)] = float(value)
        except (TypeError, ValueError):
            continue
    return out


async def snapshot_context(
    session: AsyncSession, season: str, data: dict
) -> tuple[list[RosterRow], References, Rules]:
    """Effectif et références évalués avec les réglages de l'instantané (remplacement)."""
    rules = settings_store.rules_from_data(data.get("rules") or {})
    modes = data.get("reference_modes") or {}
    rows, refs, rules = await load_context(session, season, reference_modes=modes, rules=rules)
    scores = snapshot_scores(data)
    for r in rows:
        value = scores.get(r.candidate.skater_id)
        r.candidate = replace(r.candidate, score=value if value is not None else r.auto_score)
    return rows, refs, rules


async def apply_to_settings(session: AsyncSession, season: str, data: dict) -> None:
    """Remplace les bascules et les scores ajustés partagés par ceux de l'instantané.

    Les bascules absentes de l'instantané reviennent à CSNPA et les scores ajustés absents
    au calcul ; les autres réglages des patineurs (inclus, catégorie…) et les règles sont
    conservés. Un patineur supprimé depuis est ignoré. ``flush`` seulement.
    """
    row = await settings_store.get_season(session, season)
    row.reference_modes = settings_store.merge_reference_modes(
        {}, data.get("reference_modes") or {})
    scores = snapshot_scores(data)
    existing = await settings_store.skater_settings(session, season)
    for skater_id, setting in existing.items():
        setting.score_override = scores.get(skater_id)
    for skater_id, value in scores.items():
        if skater_id in existing or await session.get(Skater, skater_id) is None:
            continue
        await settings_store.upsert_skater_setting(
            session, season, skater_id, {"score_override": value})
    await session.flush()


def _rewrite(data: dict, source_id: int, target_id: int) -> dict | None:
    """Instantané avec ``source_id`` remplacé par ``target_id`` ; None si inchangé."""
    changed = False
    composition = []
    for item in data.get("composition") or []:
        if isinstance(item, dict) and item.get("skater_id") == source_id:
            item = {**item, "skater_id": target_id}
            changed = True
        composition.append(item)
    scores = dict(data.get("score_overrides") or {})
    src, tgt = str(source_id), str(target_id)
    if src in scores:
        value = scores.pop(src)
        scores.setdefault(tgt, value)  # la surcharge de la cible l'emporte
        changed = True
    if not changed:
        return None
    return {**data, "composition": composition, "score_overrides": scores}


async def rewrite_skater_ids(session: AsyncSession, source_id: int, target_id: int) -> None:
    """Fusion de patineurs : réécrit les ``skater_id`` de la source vers la cible dans les
    scénarios (composition et scores ajustés). ``flush`` à la charge de l'appelant."""
    scenarios = (await session.execute(select(FranceClubsScenario))).scalars().all()
    for scenario in scenarios:
        new = _rewrite(scenario.payload or {}, source_id, target_id)
        if new is not None:
            scenario.payload = new  # nouvel objet : détection du changement JSON

