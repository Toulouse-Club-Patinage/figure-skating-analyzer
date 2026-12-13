from __future__ import annotations

from datetime import datetime, timezone

from litestar import Router, Response, get, post, Request
from litestar.di import Provide
from litestar.exceptions import ClientException, HTTPException, NotFoundException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.guards import require_admin
from app.auth.passwords import hash_password
from app.database import get_session, engine, Base, _bootstrap
from app.models.account_request import AccountRequest
from app.models.app_settings import AppSettings
from app.models.french_ranking_entry import FrenchRankingEntry
from app.models.french_ranking_link_candidate import FrenchRankingLinkCandidate
from app.models.skater import Skater
from app.models.user import User
from app.models.user_skater import UserSkater
from app.services.account_request import fold, generate_temp_password
from app.services.email_service import get_smtp_config, send_email
from app.services.french_ranking.cache import refresh_cache
from app.services.french_ranking.cache_repository import fetch_entries
from app.services.french_ranking.linking import (
    accept_candidate,
    ignore_candidate,
    link_club_skaters,
)


@post("/reset-database")
async def reset_database(request: Request) -> dict:
    """Drop all data tables and re-create them. Admin only."""
    require_admin(request)

    # Filet de sécurité : sans sauvegarde de l'état courant, pas de réinitialisation.
    from app.services.backup import service as backup_service

    safety_backup = None
    if backup_service.is_available():
        try:
            safety_backup = (await backup_service.run_backup("avant-reinit")).name
        except Exception as exc:
            raise ClientException(
                detail=f"Sauvegarde préalable impossible, réinitialisation annulée : {exc}",
                status_code=500,
            ) from None

    import app.models  # noqa: F401 — ensure all models registered

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    await _bootstrap()

    return {"status": "ok", "message": "Database reset successfully", "safety_backup": safety_backup}


@post("/recalculate-clubs")
async def recalculate_clubs(request: Request, session: AsyncSession) -> dict:
    """Update Skater.club to match the club from their most recent score."""
    require_admin(request)

    from sqlalchemy import select, func, update
    from app.models.skater import Skater
    from app.models.score import Score
    from app.models.competition import Competition

    # Single query: for each skater, get the club from the score with the latest competition date
    # Use a subquery with DISTINCT ON equivalent for SQLite (window function)
    latest_club_subq = (
        select(
            Score.skater_id,
            Score.club,
            func.row_number().over(
                partition_by=Score.skater_id,
                order_by=Competition.date.desc().nullslast(),
            ).label("rn"),
        )
        .join(Competition, Score.competition_id == Competition.id)
        .where(Score.club.isnot(None), Score.club != "")
        .subquery()
    )

    latest_clubs = (
        await session.execute(
            select(latest_club_subq.c.skater_id, latest_club_subq.c.club)
            .where(latest_club_subq.c.rn == 1)
        )
    ).all()

    updated = 0
    for skater_id, club in latest_clubs:
        result = await session.execute(
            update(Skater)
            .where(Skater.id == skater_id, Skater.club != club)
            .values(club=club)
        )
        updated += result.rowcount

    await session.commit()
    return {"status": "ok", "skaters_updated": updated}


def _serialize_account_request(r: AccountRequest) -> dict:
    return {
        "id": r.id,
        "email": r.email,
        "display_name": r.display_name,
        "licence_numbers": r.licence_numbers,
        "status": r.status,
        "reject_reason": r.reject_reason,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
        "user_id": r.user_id,
        "archived_at": r.archived_at.isoformat() if r.archived_at else None,
    }


@get("/account-requests")
async def list_account_requests(
    request: Request, session: AsyncSession, include_archived: bool = False
) -> list[dict]:
    """Demandes non archivées ; `include_archived=true` renvoie tout l'historique."""
    require_admin(request)
    query = select(AccountRequest).order_by(AccountRequest.created_at.desc())
    if not include_archived:
        query = query.where(AccountRequest.archived_at.is_(None))
    rows = (await session.execute(query)).scalars().all()
    return [_serialize_account_request(r) for r in rows]


async def _get_account_request(session: AsyncSession, request_id: int) -> AccountRequest:
    req = (
        await session.execute(select(AccountRequest).where(AccountRequest.id == request_id))
    ).scalar_one_or_none()
    if req is None:
        raise NotFoundException("Demande introuvable")
    return req


@post("/account-requests/{request_id:int}/archive", status_code=200)
async def archive_account_request(
    request_id: int, request: Request, session: AsyncSession
) -> dict:
    require_admin(request)
    req = await _get_account_request(session, request_id)
    if req.archived_at is None:
        req.archived_at = datetime.now(timezone.utc)
        await session.commit()
    return _serialize_account_request(req)


@post("/account-requests/{request_id:int}/unarchive", status_code=200)
async def unarchive_account_request(
    request_id: int, request: Request, session: AsyncSession
) -> dict:
    require_admin(request)
    req = await _get_account_request(session, request_id)
    if req.archived_at is not None:
        req.archived_at = None
        await session.commit()
    return _serialize_account_request(req)


@post("/account-requests/archive-all", status_code=200)
async def archive_all_account_requests(request: Request, session: AsyncSession) -> dict:
    """Archive toutes les demandes traitées. Celles qui attendent une validation
    admin restent visibles : les archiver en masse les ferait oublier."""
    require_admin(request)
    result = await session.execute(
        update(AccountRequest)
        .where(
            AccountRequest.archived_at.is_(None),
            AccountRequest.status != "pending_admin",
        )
        .values(archived_at=datetime.now(timezone.utc))
    )
    await session.commit()
    return {"archived": result.rowcount}


async def _licence_assignments(
    session: AsyncSession, skaters: list[Skater], licences: list[str]
) -> dict[int, str]:
    """Licence à renseigner pour chaque patineur choisi qui n'en a pas encore.

    Un seul patineur et une seule licence : correspondance directe. Sinon, la licence
    va au patineur dont le nom (foldé) est celui de l'entrée French Ranking ; sans
    correspondance, rien n'est renseigné. ValueError si la licence appartient déjà à un
    autre patineur.
    """
    if len(skaters) == 1 and len(licences) == 1:
        pairs = [(skaters[0], licences[0])]
    else:
        entries = (
            await session.execute(
                select(FrenchRankingEntry).where(FrenchRankingEntry.licence_number.in_(licences))
            )
        ).scalars().all() if licences else []
        by_name = {(fold(e.first_name), fold(e.last_name)): e.licence_number for e in entries}
        pairs = [
            (s, by_name[(fold(s.first_name), fold(s.last_name))])
            for s in skaters
            if (fold(s.first_name), fold(s.last_name)) in by_name
        ]
    result: dict[int, str] = {}
    for skater, licence in pairs:
        if skater.licence_number is not None:
            continue
        owner = (
            await session.execute(select(Skater).where(Skater.licence_number == licence))
        ).scalar_one_or_none()
        if owner is not None and owner.id != skater.id:
            raise ValueError(
                f"La licence {licence} est déjà rattachée au patineur {owner.display_name}."
            )
        result[skater.id] = licence
    return result


@post("/account-requests/{request_id:int}/approve")
async def approve_account_request(
    request_id: int, data: dict, request: Request, session: AsyncSession
) -> Response:
    """Résout une demande `pending_admin` en liant les patineurs choisis par l'admin."""
    require_admin(request)

    req = (
        await session.execute(select(AccountRequest).where(AccountRequest.id == request_id))
    ).scalar_one_or_none()
    if req is None:
        raise NotFoundException("Demande introuvable")
    if req.status != "pending_admin":
        return Response(
            content={"detail": "Cette demande a déjà été traitée."}, status_code=400
        )

    skater_ids = data.get("skater_ids") or []
    if not isinstance(skater_ids, list) or not skater_ids:
        return Response(
            content={"detail": "Au moins un patineur doit être sélectionné."},
            status_code=400,
        )

    chosen = [s for s in [await session.get(Skater, sid) for sid in skater_ids] if s]
    try:
        licence_by_skater = await _licence_assignments(
            session, chosen, [l for l in (req.licence_numbers or []) if l]
        )
    except ValueError as exc:
        return Response(content={"detail": str(exc)}, status_code=400)

    existing = (
        await session.execute(select(User).where(User.email == req.email))
    ).scalar_one_or_none()

    # Une demande portant un `user_id` vient d'un compte déjà connecté qui
    # rattache un patineur de plus : on lie à ce compte au lieu d'en créer un.
    is_attach = req.user_id is not None
    if is_attach:
        user = await session.get(User, req.user_id)
        if user is None:
            return Response(
                content={"detail": "Le compte à l'origine de la demande n'existe plus."},
                status_code=400,
            )
        temp_password = None
    else:
        if existing is not None:
            return Response(
                content={"detail": "Un compte existe déjà pour cette adresse."},
                status_code=400,
            )
        temp_password = generate_temp_password()
        user = User(
            email=req.email,
            display_name=req.display_name,
            role="skater",
            password_hash=hash_password(temp_password),
            must_change_password=True,
        )
        session.add(user)
        await session.flush()

    linked_names: list[str] = []
    for skater_id in skater_ids:
        skater = await session.get(Skater, skater_id)
        if skater is None:
            continue
        if skater.id in licence_by_skater:
            skater.licence_number = licence_by_skater[skater.id]
        already = (
            await session.execute(
                select(UserSkater).where(
                    UserSkater.user_id == user.id, UserSkater.skater_id == skater.id
                )
            )
        ).scalar_one_or_none()
        if already is None:
            session.add(UserSkater(user_id=user.id, skater_id=skater.id))
        linked_names.append(skater.display_name)

    req.status = "created"
    req.user_id = user.id
    req.resolved_at = datetime.now(timezone.utc)
    await session.commit()

    settings = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
    smtp = await get_smtp_config(session)
    if smtp:
        club_name = settings.club_name if settings else "SkateLab"
        if is_attach:
            await send_email(
                to=req.email,
                subject=f"Patineur rattaché à votre compte {club_name}",
                template_name="skater_attached.html",
                context={
                    "club_name": club_name,
                    "display_name": user.display_name,
                    "skaters": linked_names,
                },
                smtp_config=smtp,
            )
        else:
            await send_email(
                to=req.email,
                subject=f"Votre compte {club_name} est prêt",
                template_name="account_created.html",
                context={
                    "club_name": club_name,
                    "display_name": user.display_name,
                    "email": req.email,
                    "temp_password": temp_password,
                    "skaters": linked_names,
                    "failures": [],
                },
                smtp_config=smtp,
            )

    detail = "Patineur rattaché" if is_attach else "Compte créé"
    return Response(content={"detail": detail, "user_id": user.id}, status_code=200)


# --- Rapprochement patineur ↔ French Ranking ---------------------------------


async def _french_ranking_status(session: AsyncSession, url: str | None) -> dict:
    count, last = (
        await session.execute(
            select(func.count(), func.max(FrenchRankingEntry.fetched_at)).select_from(FrenchRankingEntry)
        )
    ).one()
    fetched_at = None
    if last is not None:
        aware = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
        fetched_at = aware.isoformat()
    return {"url": url or None, "fetched_at": fetched_at, "entries": count}


@get("/french-ranking/status")
async def french_ranking_status(request: Request, session: AsyncSession) -> dict:
    """Classement utilisé : URL configurée, date du dernier téléchargement, nombre de licences."""
    require_admin(request)
    settings = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
    return await _french_ranking_status(session, settings.french_ranking_url if settings else None)


@post("/french-ranking/link", status_code=200)
async def link_french_ranking(request: Request, session: AsyncSession) -> dict:
    """Retélécharge le classement (si une URL est configurée) puis rapproche les patineurs."""
    require_admin(request)
    settings = (await session.execute(select(AppSettings).limit(1))).scalar_one_or_none()
    if settings is None:
        raise ClientException(detail="Le club n'est pas encore configuré.", status_code=400)
    refreshed = False
    if settings.french_ranking_url:
        entries = await refresh_cache(session, settings.french_ranking_url, datetime.now(timezone.utc))
        if entries is None:
            raise HTTPException(
                status_code=502,
                detail="Téléchargement du classement impossible : vérifiez l'URL (feuille Google "
                "publiée sur le web). Le classement précédent est conservé.",
            )
        refreshed = True
    else:
        entries = await fetch_entries(session)
    report = await link_club_skaters(session, entries, settings)
    await session.commit()
    status = await _french_ranking_status(session, settings.french_ranking_url)
    return {"linked": report.linked, "pending": report.pending, "refreshed": refreshed, **status}


@get("/french-ranking/link-candidates")
async def list_french_ranking_link_candidates(
    request: Request, session: AsyncSession
) -> list[dict]:
    """Candidats en attente ; jamais la date de naissance."""
    require_admin(request)
    rows = (
        await session.execute(
            select(FrenchRankingLinkCandidate, Skater)
            .join(Skater, Skater.id == FrenchRankingLinkCandidate.skater_id)
            .where(FrenchRankingLinkCandidate.status == "pending")
            .order_by(FrenchRankingLinkCandidate.created_at, FrenchRankingLinkCandidate.id)
        )
    ).all()
    licences = {c.licence_number for c, _ in rows}
    entries = {}
    if licences:
        for e in (
            await session.execute(
                select(FrenchRankingEntry).where(FrenchRankingEntry.licence_number.in_(licences))
            )
        ).scalars():
            entries.setdefault(e.licence_number, e)
    result = []
    for candidate, skater in rows:
        entry = entries.get(candidate.licence_number)
        result.append(
            {
                "id": candidate.id,
                "licence_number": candidate.licence_number,
                "ranking_name": f"{entry.first_name} {entry.last_name}" if entry else None,
                "ranking_club": entry.club_name_raw if entry else None,
                "skater_id": skater.id,
                "skater_name": skater.display_name,
            }
        )
    return result


@post("/french-ranking/link-candidates/{candidate_id:int}/accept", status_code=200)
async def accept_french_ranking_link_candidate(
    candidate_id: int, request: Request, session: AsyncSession
) -> dict:
    require_admin(request)
    try:
        skater = await accept_candidate(session, candidate_id)
    except LookupError as exc:
        raise NotFoundException(detail=str(exc)) from exc
    except ValueError as exc:
        raise ClientException(detail=str(exc), status_code=400) from exc
    await session.commit()
    return {
        "skater_id": skater.id,
        "skater_name": skater.display_name,
        "licence_number": skater.licence_number,
    }


@post("/french-ranking/link-candidates/{candidate_id:int}/ignore", status_code=200)
async def ignore_french_ranking_link_candidate(
    candidate_id: int, request: Request, session: AsyncSession
) -> dict:
    require_admin(request)
    try:
        await ignore_candidate(session, candidate_id)
    except LookupError as exc:
        raise NotFoundException(detail=str(exc)) from exc
    await session.commit()
    return {"status": "ignored"}


router = Router(
    path="/api/admin",
    route_handlers=[
        reset_database,
        recalculate_clubs,
        list_account_requests,
        approve_account_request,
        archive_account_request,
        unarchive_account_request,
        archive_all_account_requests,
        french_ranking_status,
        link_french_ranking,
        list_french_ranking_link_candidates,
        accept_french_ranking_link_candidate,
        ignore_french_ranking_link_candidate,
    ],
    dependencies={"session": Provide(get_session)},
)
