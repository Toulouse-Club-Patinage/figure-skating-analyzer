"""Effectif du club pour France Clubs : candidats, estimations et réglages appliqués.

Aucune date de naissance ne sort de ce module : seule la catégorie d'âge déduite est
exposée. Le lien patineur ↔ French Ranking se lit par ``Skater.licence_number``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_settings import AppSettings
from app.models.competition import Competition
from app.models.france_clubs import FranceClubsSkaterSetting
from app.models.french_ranking_entry import FrenchRankingEntry
from app.models.score import Score
from app.models.skater import Skater
from app.services.account_request import fold, is_club_member
from app.services.france_clubs import settings_store
from app.services.france_clubs.estimation import ScorePoint, estimate
from app.services.france_clubs.references import reference_cells, to_references
from app.services.france_clubs.rules import (
    age_category,
    allowed_divisions,
    level_from,
    previous_season,
    season_start_year,
)
from app.services.france_clubs.types import Candidate, References, Rules
from app.services.french_ranking.linking import club_names

_SCORE_GENDER = {"Femme": "F", "Homme": "H"}
_FR_SEX = {"F": "F", "M": "H", "H": "H"}
OVERRIDE_FIELDS = ("age_category_override", "gender_override", "level_override", "d1_exception")


@dataclass
class RosterRow:
    candidate: Candidate               # score = effective_score
    included: bool
    linked: bool
    filiere: str | None
    allowed_divisions: tuple[str, ...]
    auto_score: float | None
    auto_label: str
    score_override: float | None
    overrides: dict = field(default_factory=dict)  # age/gender/level/d1_exception saisis


@dataclass(frozen=True)
class _Fs:
    on: date | None
    total: float
    skating_level: str | None
    gender: str | None
    score_id: int
    club_ok: bool = True       # libre sous une graphie du club
    france_clubs: bool = False  # compétition France Clubs (niveau traduit de la division)


def _is_adult(score: Score) -> bool:
    return bool(
        (score.skating_level and score.skating_level.startswith("Adulte"))
        or score.age_group == "Adulte"
    )


def _latest(scores: list[_Fs]) -> _Fs | None:
    if not scores:
        return None
    return max(scores, key=lambda s: (s.on or date.min, s.score_id))


@dataclass(frozen=True)
class _ClubRaw:
    club_name_raw: str


def _licence(value: str | None) -> str:
    return (value or "").strip()


def _under_club(score_club: str | None, skater_club: str | None, names: set[str]) -> bool:
    """Score sous le sigle du club : ``Score.club``, ou ``Skater.club`` si le score n'en a pas."""
    club = score_club if score_club is not None else skater_club
    return bool(club) and fold(club) in names


async def _club_score_skater_ids(
    session: AsyncSession, names: set[str], seasons: tuple[str, str]
) -> set[int]:
    stmt = (
        select(Score.skater_id, Score.club, Skater.club, Score.skating_level, Score.age_group)
        .join(Competition, Score.competition_id == Competition.id)
        .join(Skater, Skater.id == Score.skater_id)
        .where(
            Competition.season.in_(seasons),
            Score.segment == "FS",
            Score.total_score.isnot(None),
        )
    )
    out: set[int] = set()
    for sid, score_club, skater_club, level, age_group in (await session.execute(stmt)).tuples():
        adult = (level or "").startswith("Adulte") or age_group == "Adulte"
        if not adult and _under_club(score_club, skater_club, names):
            out.add(sid)
    return out


async def _build(session: AsyncSession, season: str, rules: Rules) -> list[RosterRow]:
    season_start_year(season)
    settings = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
    if settings is None or not settings.club_short:
        return []
    prev = previous_season(season)

    # Appartenance au club : seules la licence et la graphie du club sont lues (cache national).
    club_licences: set[str] = set()
    light = await session.execute(
        select(FrenchRankingEntry.licence_number, FrenchRankingEntry.club_name_raw))
    for licence, club_raw in light.all():
        lic = _licence(licence)
        if lic and is_club_member(_ClubRaw(club_raw or ""), settings):
            club_licences.add(lic)

    names = club_names(settings)
    ids = await _club_score_skater_ids(session, names, (season, prev))
    conditions = [Skater.id.in_(ids)] if ids else []
    if club_licences:
        conditions.append(Skater.licence_number.in_(club_licences))
    if not conditions:
        return []
    skaters = (await session.execute(select(Skater).where(or_(*conditions)))).scalars().all()
    skater_ids = [s.id for s in skaters]
    skaters_by_id = {s.id: s for s in skaters}

    wanted = {_licence(s.licence_number) for s in skaters} - {""}
    by_licence: dict[str, FrenchRankingEntry] = {}
    if wanted:
        for e in (await session.execute(
            select(FrenchRankingEntry).where(FrenchRankingEntry.licence_number.in_(wanted))
        )).scalars():
            lic = _licence(e.licence_number)
            # l'entrée du club prime en cas de doublon de licence
            if lic not in by_licence or lic in club_licences and is_club_member(e, settings):
                by_licence[lic] = e

    current_scores: dict[int, list[_Fs]] = {i: [] for i in skater_ids}
    previous_scores: dict[int, list[_Fs]] = {i: [] for i in skater_ids}
    score_rows = (
        await session.execute(
            select(Score, Competition)
            .join(Competition, Score.competition_id == Competition.id)
            .where(
                Score.skater_id.in_(skater_ids),
                Competition.season.in_((season, prev)),
                Score.segment == "FS",
                Score.total_score.isnot(None),
            )
        )
    ).all()
    for score, competition in score_rows:
        if _is_adult(score):
            continue
        item = _Fs(score.event_date or competition.date, score.total_score,
                   score.skating_level, score.gender, score.id,
                   club_ok=_under_club(score.club, skaters_by_id[score.skater_id].club, names),
                   france_clubs=competition.competition_type == "france_clubs")
        target = current_scores if competition.season == season else previous_scores
        target[score.skater_id].append(item)

    overrides_by_skater = await settings_store.skater_settings(session, season)
    start = season_start_year(season)

    rows: list[RosterRow] = []
    for sk in skaters:
        setting: FranceClubsSkaterSetting | None = overrides_by_skater.get(sk.id)
        entry = by_licence.get(_licence(sk.licence_number))
        member = entry is not None and is_club_member(entry, settings)
        cur, pre = current_scores[sk.id], previous_scores[sk.id]
        last_any = _latest(cur) or _latest(pre)
        # Niveau : les compétitions France Clubs sont ignorées (le parseur y traduit la
        # division D1/D2/D3 en National/Fédéral/R1) ; leurs libres comptent dans les moyennes.
        last_cur = _latest([x for x in cur if not x.france_clubs])
        last_pre = _latest([x for x in pre if not x.france_clubs])

        birth = entry.birth_date if entry else None
        computed_age = age_category(birth, season) if birth else None
        age = (setting.age_category_override if setting else None) or computed_age

        fr_gender = _FR_SEX.get((entry.sex or "").upper()) if entry else None
        score_gender = _SCORE_GENDER.get(last_any.gender or "") if last_any else None
        gender = (setting.gender_override if setting else None) or fr_gender or score_gender

        filiere = entry.filiere if entry else None
        level_source = last_cur or last_pre
        computed_level = level_from(level_source.skating_level if level_source else None,
                                    filiere)
        level = (setting.level_override if setting else None) or computed_level

        # Profil N-1 : niveau déduit des seuls scores N-1 (la filière n'a pas de saison),
        # catégorie via la date de naissance appliquée à N-1.
        prev_level = level_from(last_pre.skating_level, None) if last_pre else None
        prev_age = age_category(birth, prev) if birth else None
        same_profile = (prev_level is not None and prev_level == level
                        and prev_age is not None and prev_age == age)

        def points(scores: list[_Fs], fallback_year: int) -> list[ScorePoint]:
            return [ScorePoint(s.on or date(fallback_year, 9, 1), s.total) for s in scores]

        est = estimate(points(pre, start - 1), points(cur, start), same_profile, season)
        auto_score = round(est.value, 2) if est.value is not None else None
        score_override = setting.score_override if setting else None
        effective = score_override if score_override is not None else auto_score

        if setting is not None and setting.included is not None:
            included = setting.included
        else:
            included = (member and bool(entry.has_competition_licence)) or any(
                x.club_ok for x in cur)

        candidate = Candidate(
            skater_id=sk.id,
            name=f"{sk.first_name} {sk.last_name}".strip(),
            age_category=age,
            gender=gender,
            level=level,
            score=effective,
            d1_exception=bool(setting.d1_exception) if setting else False,
        )
        overrides = {name: (getattr(setting, name) if setting else None)
                     for name in OVERRIDE_FIELDS}
        overrides["d1_exception"] = bool(overrides["d1_exception"])
        rows.append(RosterRow(
            candidate=candidate,
            included=included,
            linked=member,
            filiere=filiere,
            allowed_divisions=allowed_divisions(candidate, rules),
            auto_score=auto_score,
            auto_label=est.label,
            score_override=score_override,
            overrides=overrides,
        ))
    rows.sort(key=lambda r: (r.candidate.name.lower(), r.candidate.skater_id))
    return rows


async def build_roster(
    session: AsyncSession, season: str, rules: Rules | None = None
) -> list[RosterRow]:
    """Effectif de la saison ; ``rules`` par défaut = règles persistées de la saison."""
    if rules is None:
        rules = await persisted_rules(session, season)
    return await _build(session, season, rules)


async def persisted_rules(session: AsyncSession, season: str) -> Rules:
    return settings_store.rules_from(await settings_store.get_season(session, season))


async def load_context(
    session: AsyncSession,
    season: str,
    *,
    reference_modes: dict[str, dict[str, str]] | None = None,
    rules: Rules | None = None,
) -> tuple[list[RosterRow], References, Rules]:
    """Effectif, références effectives et règles ; les arguments optionnels remplacent
    les réglages persistés (sans les écrire)."""
    row = await settings_store.get_season(session, season)
    if rules is None:
        rules = settings_store.rules_from(row)
    modes = reference_modes if reference_modes is not None else (row.reference_modes or {})
    cells = await reference_cells(session, season, modes, rules.reliability_threshold)
    roster = await _build(session, season, rules)
    return roster, to_references(cells), rules
