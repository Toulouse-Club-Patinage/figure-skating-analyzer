"""Lecture/écriture des réglages France Clubs persistés (par saison et par patineur).

Les fonctions valident leurs entrées (ValueError, message en français) et font un
``flush`` : le commit reste à la charge de l'appelant (route).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.france_clubs import FranceClubsSeason, FranceClubsSkaterSetting
from app.models.skater import Skater
from app.services.france_clubs.rules import season_start_year
from app.services.france_clubs.types import AGES, DIVISIONS, Rules
from app.services.team_scoring import DEFAULT_MEDIANS

REFERENCE_MODES = ("csnpa", "auto")
LEVELS = ("N", "F", "R")
GENDERS = ("F", "H")
# Anciennes règles devenues fixes (R3 toujours permis en D1, surclassement d'une
# catégorie au plus) : ignorées en lecture comme en écriture, y compris dans les
# scénarios enregistrés avant ce changement.
LEGACY_RULES = ("allow_r3_in_d1", "max_upgrade")


async def get_season(session: AsyncSession, season: str) -> FranceClubsSeason:
    """Réglages de la saison, créés (vides = défauts) au premier accès."""
    season_start_year(season)
    stmt = select(FranceClubsSeason).where(FranceClubsSeason.season == season)
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is not None:
        return row
    row = FranceClubsSeason(season=season, reference_modes={}, rules={})
    try:
        async with session.begin_nested():
            session.add(row)
    except IntegrityError:
        # Création concurrente : le savepoint est annulé, on relit la ligne gagnante.
        row = (await session.execute(stmt)).scalar_one()
    return row


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validated_rules(data: dict) -> dict:
    """Valide un dictionnaire (partiel) de règles et le renvoie normalisé."""
    if not isinstance(data, dict):
        raise ValueError("Les règles doivent être un objet.")
    out: dict = {}
    for name, value in data.items():
        if name in LEGACY_RULES:
            continue
        if name == "engaged_divisions":
            if not isinstance(value, (list, tuple)) or any(d not in DIVISIONS for d in value):
                raise ValueError("Divisions engagées : seules D1, D2 et D3 sont possibles.")
            if not value:
                raise ValueError("Au moins une division doit être engagée.")
            out[name] = [d for d in DIVISIONS if d in value]
        elif name == "reliability_threshold":
            if not _is_int(value) or value < 1:
                raise ValueError("Le seuil de fiabilité doit être un entier supérieur ou égal à 1.")
            out[name] = value
        elif name == "priority_division":
            if value is not None and value not in DIVISIONS:
                raise ValueError("Division prioritaire : D1, D2, D3 ou aucune.")
            out[name] = value
        else:
            raise ValueError(f"Règle inconnue : {name!r}.")
    return out


def rules_from_data(stored: dict | None) -> Rules:
    """Règles depuis un dictionnaire partiel ; une valeur inconnue ou invalide revient au défaut."""
    data: dict = {}
    for name, value in (stored or {}).items():
        try:
            data.update(_validated_rules({name: value}))
        except ValueError:
            continue
    defaults = Rules()
    return Rules(
        engaged_divisions=tuple(data.get("engaged_divisions", defaults.engaged_divisions)),
        reliability_threshold=data.get("reliability_threshold", defaults.reliability_threshold),
        priority_division=data.get("priority_division", defaults.priority_division),
    )


def rules_dict(rules: Rules) -> dict:
    """Règles de saison exposées par l'API et figées dans les scénarios."""
    return {
        "engaged_divisions": list(rules.engaged_divisions),
        "reliability_threshold": rules.reliability_threshold,
        "priority_division": rules.priority_division,
    }


def validate_rules(data: dict) -> dict:
    """Valide (sans écrire) un dictionnaire partiel de règles ; ValueError en français."""
    return _validated_rules(data)


def rules_from(row: FranceClubsSeason) -> Rules:
    """Règles de la saison ; une valeur stockée inconnue ou invalide revient au défaut."""
    return rules_from_data(row.rules)


async def set_rules(session: AsyncSession, season: str, data: dict) -> Rules:
    """Met à jour les règles fournies (les autres sont conservées)."""
    validated = _validated_rules(data)
    row = await get_season(session, season)
    row.rules = {**(row.rules or {}), **validated}  # nouvel objet : détection du changement JSON
    await session.flush()
    return rules_from(row)


def validate_reference_modes(modes: dict) -> None:
    """Valide (sans écrire) des bascules par case ; ValueError en français."""
    if not isinstance(modes, dict):
        raise ValueError("Les bascules doivent être un objet.")
    for key, by_division in modes.items():
        if key not in DEFAULT_MEDIANS:
            raise ValueError(f"Catégorie de référence inconnue : {key!r}.")
        if not isinstance(by_division, dict):
            raise ValueError(f"Bascules de {key} : objet attendu.")
        for division, mode in by_division.items():
            if division not in DIVISIONS:
                raise ValueError(f"Division inconnue : {division!r}.")
            if mode not in REFERENCE_MODES:
                raise ValueError(f"Mode de référence inconnu : {mode!r} (csnpa ou auto).")


def merge_reference_modes(
    base: dict[str, dict[str, str]], modes: dict[str, dict[str, str]]
) -> dict[str, dict[str, str]]:
    """Fusion (nouvel objet) : « csnpa » efface la bascule, sinon elle remplace."""
    merged = {k: dict(v) for k, v in base.items()}
    for key, by_division in modes.items():
        cell = merged.setdefault(key, {})
        for division, mode in by_division.items():
            if mode == "csnpa":
                cell.pop(division, None)
            else:
                cell[division] = mode
        if not cell:
            del merged[key]
    return merged


async def set_reference_modes(
    session: AsyncSession, season: str, modes: dict[str, dict[str, str]]
) -> None:
    """Applique des bascules par case ; « csnpa » (le défaut) efface la bascule stockée."""
    validate_reference_modes(modes)

    row = await get_season(session, season)
    row.reference_modes = merge_reference_modes(row.reference_modes or {}, modes)
    await session.flush()


async def skater_settings(
    session: AsyncSession, season: str
) -> dict[int, FranceClubsSkaterSetting]:
    rows = (
        await session.execute(
            select(FranceClubsSkaterSetting).where(FranceClubsSkaterSetting.season == season)
        )
    ).scalars().all()
    return {r.skater_id: r for r in rows}


def _validated_skater_setting(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Les réglages du patineur doivent être un objet.")
    out: dict = {}
    for name, value in data.items():
        if name == "included":
            if value is not None and not isinstance(value, bool):
                raise ValueError("« Inclus » doit valoir vrai, faux ou null.")
        elif name == "score_override":
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                    raise ValueError("Le score ajusté doit être un nombre positif ou null.")
                value = float(value)
        elif name == "age_category_override":
            if value is not None and value not in AGES:
                raise ValueError(f"Catégorie d'âge inconnue : {value!r}.")
        elif name == "gender_override":
            if value is not None and value not in GENDERS:
                raise ValueError(f"Sexe inconnu : {value!r} (F ou H).")
        elif name == "level_override":
            if value is not None and value not in LEVELS:
                raise ValueError(f"Niveau inconnu : {value!r} (N, F ou R).")
        else:
            raise ValueError(f"Réglage inconnu : {name!r}.")
        out[name] = value
    return out


async def upsert_skater_setting(
    session: AsyncSession, season: str, skater_id: int, data: dict
) -> FranceClubsSkaterSetting:
    """Crée ou met à jour les surcharges fournies (null = retour à la valeur calculée)."""
    season_start_year(season)
    validated = _validated_skater_setting(data)
    if await session.get(Skater, skater_id) is None:
        raise ValueError(f"Patineur introuvable : {skater_id}.")
    row = (
        await session.execute(
            select(FranceClubsSkaterSetting).where(
                FranceClubsSkaterSetting.season == season,
                FranceClubsSkaterSetting.skater_id == skater_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = FranceClubsSkaterSetting(season=season, skater_id=skater_id, d1_exception=False)
        session.add(row)
    for name, value in validated.items():
        setattr(row, name, value)
    await session.flush()
    return row
