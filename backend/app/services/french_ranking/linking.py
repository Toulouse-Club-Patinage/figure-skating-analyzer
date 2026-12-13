# backend/app/services/french_ranking/linking.py
"""Rapprochement générique patineur local ↔ entrée French Ranking du club.

- `exact` (licence, nom foldé ou alias) : renseigne `Skater.licence_number` s'il est vide ;
- `ambiguous` (nom approchant) : candidat `pending` à valider par un admin ;
- `absent` : rien (aucune création de patineur).

Aucune fonction ne committe : l'appelant décide (route admin, rafraîchissement du cache).
La date de naissance ne sort jamais d'ici : seule la catégorie d'âge France Clubs est exposée.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_settings import AppSettings
from app.models.french_ranking_entry import FrenchRankingEntry
from app.models.french_ranking_link_candidate import FrenchRankingLinkCandidate
from app.models.skater import Skater
from app.models.skater_alias import SkaterAlias
from app.services.account_request import fold, is_club_member
from app.services.france_clubs.rules import age_category

from .types import FrenchRankingEntryRow


@dataclass
class LinkReport:
    linked: int  # patineurs dont la licence vient d'être renseignée
    pending: int  # candidats en attente de validation après le passage


def club_names(settings: AppSettings) -> set[str]:
    """Graphies foldées du club : nom, sigle et `french_ranking_club_names`."""
    names = [settings.club_name, settings.club_short, *(settings.french_ranking_club_names or [])]
    return {fold(n) for n in names if n}


async def club_skater_ids(session: AsyncSession, settings: AppSettings) -> set[int]:
    """Patineurs du club : `Skater.club` ou au moins un `Score.club` égal (foldé) à une graphie."""
    from app.models.score import Score

    names = club_names(settings)
    ids = {
        sid
        for sid, club in (await session.execute(select(Skater.id, Skater.club))).tuples()
        if club and fold(club) in names
    }
    rows = await session.execute(
        select(Score.skater_id, Score.club).where(Score.club.is_not(None)).distinct()
    )
    ids.update(sid for sid, club in rows.tuples() if fold(club) in names)
    return ids


class _Resolver:
    """Résolution d'une entrée French Ranking parmi les patineurs DU CLUB.

    Inspirée de `account_request.resolve_skater`, mais restreinte au club et plus stricte :
    - `exact` : licence (tous patineurs : une licence prise n'est jamais réattribuée),
      sinon nom foldé ou alias d'un patineur du club ;
    - `ambiguous` : premier patineur du club SANS licence portant le même nom de famille
      (le prénom seul ne rapproche pas : il inonderait la file) ;
    - `absent` sinon.
    Patineurs et alias sont chargés une seule fois par passage (la boucle naïve coûtait
    ~13 s pour 400 entrées et 3000 patineurs, dans la requête publique de demande de compte).
    """

    def __init__(self, skaters: list[Skater], aliases: list[SkaterAlias], club_ids: set[int]):
        self._by_licence = {s.licence_number: s for s in skaters if s.licence_number}
        club = [s for s in skaters if s.id in club_ids]
        by_id = {s.id: s for s in club}
        self._by_name: dict[tuple[str, str], Skater] = {}
        self._by_last: dict[str, list[Skater]] = {}
        for s in club:
            first, last = fold(s.first_name), fold(s.last_name)
            self._by_name.setdefault((first, last), s)
            self._by_last.setdefault(last, []).append(s)
        self._by_alias: dict[tuple[str, str], Skater] = {}
        for a in aliases:
            if a.skater_id in by_id:
                self._by_alias.setdefault((fold(a.first_name), fold(a.last_name)), by_id[a.skater_id])

    @classmethod
    async def load(cls, session: AsyncSession, settings: AppSettings) -> "_Resolver":
        skaters = list((await session.execute(select(Skater).order_by(Skater.id))).scalars().all())
        aliases = list((await session.execute(select(SkaterAlias))).scalars().all())
        return cls(skaters, aliases, await club_skater_ids(session, settings))

    def set_licence(self, skater: Skater, licence: str) -> None:
        skater.licence_number = licence
        self._by_licence[licence] = skater

    def resolve(self, entry: FrenchRankingEntryRow) -> tuple[Skater | None, str]:
        by_licence = self._by_licence.get(entry.licence_number)
        if by_licence is not None:
            return by_licence, "exact"
        first, last = fold(entry.first_name), fold(entry.last_name)
        found = self._by_name.get((first, last)) or self._by_alias.get((first, last))
        if found is not None:
            return found, "exact"
        free = next((s for s in self._by_last.get(last, []) if s.licence_number is None), None)
        if free is not None:
            return free, "ambiguous"
        return None, "absent"


async def _purge_stale_candidates(session: AsyncSession) -> None:
    """Supprime les candidats `pending` devenus inacceptables : patineur déjà licencié,
    ou licence désormais rattachée à un patineur."""
    licensed = select(Skater.id).where(Skater.licence_number.is_not(None))
    taken = select(Skater.licence_number).where(Skater.licence_number.is_not(None))
    await session.execute(
        delete(FrenchRankingLinkCandidate)
        .where(FrenchRankingLinkCandidate.status == "pending")
        .where(
            FrenchRankingLinkCandidate.skater_id.in_(licensed)
            | FrenchRankingLinkCandidate.licence_number.in_(taken)
        )
    )


async def link_club_skaters(
    session: AsyncSession, entries: list[FrenchRankingEntryRow], settings: AppSettings
) -> LinkReport:
    linked = 0
    resolver: _Resolver | None = None
    known: set[tuple[str, int]] | None = None
    for entry in entries:
        if not is_club_member(entry, settings):
            continue
        if resolver is None:
            resolver = await _Resolver.load(session, settings)
        skater, mode = resolver.resolve(entry)
        if skater is None:
            continue
        if mode == "exact":
            # Déjà lié (licence identique) ou licence différente : on ne touche à rien.
            if skater.licence_number is None:
                resolver.set_licence(skater, entry.licence_number)
                linked += 1
        elif mode == "ambiguous":
            if known is None:
                known = set(
                    (
                        await session.execute(
                            select(
                                FrenchRankingLinkCandidate.licence_number,
                                FrenchRankingLinkCandidate.skater_id,
                            )
                        )
                    ).tuples()
                )
            pair = (entry.licence_number, skater.id)
            if pair not in known:  # pending ou ignored : jamais recréé
                known.add(pair)
                session.add(
                    FrenchRankingLinkCandidate(
                        licence_number=entry.licence_number,
                        skater_id=skater.id,
                        status="pending",
                    )
                )

    await session.flush()
    await _purge_stale_candidates(session)
    pending = (
        await session.execute(
            select(func.count())
            .select_from(FrenchRankingLinkCandidate)
            .where(FrenchRankingLinkCandidate.status == "pending")
        )
    ).scalar_one()
    return LinkReport(linked=linked, pending=pending)


async def _get_candidate(session: AsyncSession, candidate_id: int) -> FrenchRankingLinkCandidate:
    candidate = await session.get(FrenchRankingLinkCandidate, candidate_id)
    if candidate is None:
        raise LookupError("Candidat de rapprochement introuvable")
    return candidate


async def accept_candidate(session: AsyncSession, candidate_id: int) -> Skater:
    """Renseigne la licence du patineur et supprime les candidats de cette licence.

    LookupError si le candidat (ou son patineur) n'existe pas ; ValueError si la licence
    appartient déjà à un autre patineur ou si le patineur a déjà une autre licence.
    """
    candidate = await _get_candidate(session, candidate_id)
    skater = await session.get(Skater, candidate.skater_id)
    if skater is None:
        raise LookupError("Patineur introuvable")
    licence = candidate.licence_number
    if skater.licence_number not in (None, licence):
        raise ValueError("Ce patineur est déjà rattaché à une autre licence.")
    owner = (
        await session.execute(select(Skater).where(Skater.licence_number == licence))
    ).scalar_one_or_none()
    if owner is not None and owner.id != skater.id:
        raise ValueError(
            f"La licence {licence} est déjà rattachée au patineur {owner.display_name}."
        )
    skater.licence_number = licence
    # Plus rien à valider ni pour cette licence ni pour ce patineur.
    await session.execute(
        delete(FrenchRankingLinkCandidate).where(
            (FrenchRankingLinkCandidate.licence_number == licence)
            | (FrenchRankingLinkCandidate.skater_id == skater.id)
        )
    )
    await session.flush()
    return skater


async def ignore_candidate(session: AsyncSession, candidate_id: int) -> None:
    candidate = await _get_candidate(session, candidate_id)
    candidate.status = "ignored"
    await session.flush()


async def french_ranking_profile(session: AsyncSession, skater: Skater, season: str) -> dict | None:
    """{"licence_number", "filiere", "age_category"} ; jamais la date de naissance."""
    if not skater.licence_number:
        return None
    entry = (
        await session.execute(
            select(FrenchRankingEntry)
            .where(FrenchRankingEntry.licence_number == skater.licence_number)
            .limit(1)
        )
    ).scalar_one_or_none()
    if entry is None:
        return None
    category = None
    if entry.birth_date is not None:
        try:
            category = age_category(entry.birth_date, season)
        except ValueError:
            category = None
    return {
        "licence_number": entry.licence_number,
        "filiere": entry.filiere,
        "age_category": category,
    }
