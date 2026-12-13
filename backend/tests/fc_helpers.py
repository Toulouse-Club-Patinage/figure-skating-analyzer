"""Fabriques de données FICTIVES pour les tests du module France Clubs (routes, effectif)."""

from __future__ import annotations

from datetime import date, datetime

from app.models.app_settings import AppSettings
from app.models.competition import Competition
from app.models.french_ranking_entry import FrenchRankingEntry
from app.models.score import Score
from app.models.skater import Skater

SEASON = "2026-2027"
PREV = "2025-2026"
CLUB = "CLF"
CLUB_NAME = "Club Fictif de Glace"

_GENDER_WORD = {"F": "Femme", "H": "Homme"}


async def seed_club(db) -> AppSettings:
    settings = AppSettings(club_name=CLUB_NAME, club_short=CLUB, current_season=SEASON)
    db.add(settings)
    await db.flush()
    return settings


_comp_seq = [0]


async def comp(db, season: str = SEASON, ctype: str = "cr", day: date | None = None) -> Competition:
    _comp_seq[0] += 1
    n = _comp_seq[0]
    if day is None:
        y = int(season[:4])
        day = date(y, 11, 15) if season == SEASON else date(y + 1, 3, 15)
    c = Competition(name=f"Compétition fictive {n}", url=f"http://fictif/{n}", date=day,
                    season=season, competition_type=ctype)
    db.add(c)
    await db.flush()
    return c


async def skater(db, first: str, last: str = "FICTIF", club: str | None = CLUB,
                 licence: str | None = None) -> Skater:
    s = Skater(first_name=first, last_name=last, club=club, licence_number=licence)
    db.add(s)
    await db.flush()
    return s


async def fs(db, sk: Skater, c: Competition, total: float, level: str = "R1",
             age: str = "Novice", gender: str = "F", club: str | None = CLUB,
             event_date: date | None = None) -> Score:
    sc = Score(competition_id=c.id, skater_id=sk.id, segment="FS",
               category=f"{level} {age} {_GENDER_WORD[gender]}", total_score=total,
               skating_level=level, age_group=age, gender=_GENDER_WORD[gender], club=club,
               event_date=event_date)
    db.add(sc)
    await db.flush()
    return sc


async def fr_entry(db, licence: str, birth: date | None, sex: str = "F",
                   club_raw: str = CLUB_NAME, competition: bool = True,
                   filiere: str | None = "Régionale") -> FrenchRankingEntry:
    e = FrenchRankingEntry(licence_number=licence, last_name="FICTIF", first_name="X", sex=sex,
                           birth_date=birth, club_name_raw=club_raw,
                           has_competition_licence=competition, filiere=filiere,
                           ligue_code=None, fetched_at=datetime(2026, 12, 1))
    db.add(e)
    await db.flush()
    return e


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
