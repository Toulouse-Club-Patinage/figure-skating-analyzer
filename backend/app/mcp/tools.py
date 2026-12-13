"""Outils MCP (données de compétition : lecture, et import pour les admins).

Chaque outil appelle une route existante via `api_get` / `api_post` : les droits
sont ceux de l'application web (un compte skater ne voit que ses patineurs,
l'import est réservé aux admins). L'import exige en plus le scope skatelab:import.
"""
from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import app.database as db_mod
from app.mcp.loopback import api_get, api_post, current_principal
from app.mcp.oauth_provider import IMPORT_SCOPE
from app.models.user import User
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
IMPORT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
MAX_IMPORT_URLS = 20
MAX_LIMIT = 200
DEFAULT_LIMIT = 50
_UI_ONLY_KEYS = frozenset({"pdf_url", "pdf_path"})
_SEGMENT_ALIASES = {"libre": "FS", "court": "SP"}
GLOSSARY = (Path(__file__).parent / "glossary.md").read_text(encoding="utf-8")


def _slim(value: Any, drop: frozenset[str] = _UI_ONLY_KEYS) -> Any:
    if isinstance(value, dict):
        return {k: _slim(v, drop) for k, v in value.items() if k not in drop}
    if isinstance(value, list):
        return [_slim(v, drop) for v in value]
    return value


def _page(rows: list, limit: int, drop: frozenset[str] = _UI_ONLY_KEYS) -> dict:
    limit = max(1, min(limit, MAX_LIMIT))
    return {"total": len(rows), "returned": min(len(rows), limit), "items": _slim(rows[:limit], drop)}


def _check_import_url(raw: str) -> str:
    """URL publique http(s) uniquement : le scraper la téléchargera côté serveur."""
    url = raw.strip()
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        raise ToolError(f"URL invalide (http ou https attendu) : {raw}")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ToolError(f"URL non publique refusée : {raw}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return url
    if not ip.is_global:
        raise ToolError(f"URL non publique refusée : {raw}")
    return url


def register_tools(server: MCPServer) -> None:
    @server.resource("skatelab://glossaire", name="glossaire", title="Glossaire de notation",
                     mime_type="text/markdown")
    def glossary() -> str:
        """Vocabulaire de notation (TES, PCS, GOE, codes d'éléments, catégories FFSG)."""
        return GLOSSARY

    @server.tool(annotations=READ_ONLY)
    async def whoami() -> dict:
        """Identité du compte SkateLab connecté (nom, email, rôle).

        Rôles : admin, coach et reader voient les données du club ; skater ne voit
        que ses patineurs rattachés (voir list_my_skaters).
        """
        user_id, _ = current_principal()
        async with db_mod.async_session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise ToolError("Utilisateur introuvable")
            return {"id": user.id, "display_name": user.display_name, "email": user.email, "role": user.role}

    @server.tool(annotations=READ_ONLY)
    async def list_my_skaters() -> list[dict]:
        """Patineurs rattachés au compte (rôle skater). Liste vide pour les autres rôles."""
        return await api_get("/api/me/skaters")

    @server.tool(annotations=READ_ONLY)
    async def search_skaters(query: str = "", club: str | None = None, limit: int = DEFAULT_LIMIT) -> dict:
        """Recherche des patineurs par prénom/nom (sous-chaîne), éventuellement par club."""
        rows = await api_get("/api/skaters/", {"search": query or None, "club": club})
        return _page(rows, limit)

    @server.tool(annotations=READ_ONLY)
    async def get_skater(skater_id: int) -> dict:
        """Fiche d'un patineur (identité, club, licence, date de naissance si connue)."""
        return _slim(await api_get(f"/api/skaters/{skater_id}"))

    @server.tool(annotations=READ_ONLY)
    async def get_skater_scores(skater_id: int, season: str | None = None, include_elements: bool = False,
                                limit: int = DEFAULT_LIMIT) -> dict:
        """Scores d'un patineur par compétition et segment (TES, PCS, déductions, rang).

        `season` au format 2025-2026. Les éléments détaillés sont omis sauf si
        include_elements=true (préférer get_skater_elements ou get_score_elements).
        """
        rows = await api_get(f"/api/skaters/{skater_id}/scores", {"season": season})
        drop = _UI_ONLY_KEYS if include_elements else _UI_ONLY_KEYS | {"elements"}
        return _page(rows, limit, drop)

    @server.tool(annotations=READ_ONLY)
    async def get_skater_elements(skater_id: int, element_type: str | None = None, season: str | None = None,
                                  limit: int = MAX_LIMIT) -> dict:
        """Historique des éléments d'un patineur (valeur de base, GOE, score) ; filtre par type."""
        rows = await api_get(f"/api/skaters/{skater_id}/elements",
                             {"element_type": element_type, "season": season})
        return _page(rows, limit)

    @server.tool(annotations=READ_ONLY)
    async def get_skater_category_results(skater_id: int, season: str | None = None,
                                          limit: int = DEFAULT_LIMIT) -> dict:
        """Classements finaux d'un patineur par catégorie et compétition."""
        rows = await api_get(f"/api/skaters/{skater_id}/category-results", {"season": season})
        return _page(rows, limit)

    @server.tool(annotations=READ_ONLY)
    async def get_skater_seasons(skater_id: int) -> list[str]:
        """Saisons pendant lesquelles le patineur a des résultats."""
        return await api_get(f"/api/skaters/{skater_id}/seasons")

    @server.tool(annotations=READ_ONLY)
    async def list_seasons() -> list[str]:
        """Saisons disponibles dans SkateLab."""
        return await api_get("/api/competitions/seasons")

    @server.tool(annotations=READ_ONLY)
    async def list_competitions(season: str | None = None, club: str | None = None, my_club: bool = False,
                                competition_type: str | None = None, limit: int = DEFAULT_LIMIT) -> dict:
        """Compétitions importées (nom, dates, lieu, type), filtrables par saison, club ou type.

        `competition_type` : code du type de compétition (ex. tdf, tf, cr).
        """
        rows = await api_get("/api/competitions/", {"season": season, "club": club,
                                                    "my_club": "true" if my_club else None})
        if competition_type:
            wanted = competition_type.strip().lower()
            rows = [r for r in rows if (r.get("competition_type") or "").lower() == wanted]
        return _page(rows, limit)

    @server.tool(annotations=READ_ONLY)
    async def get_competition(competition_id: int) -> dict:
        """Détail d'une compétition (dates, lieu, type). Pour ses catégories : list_competition_categories."""
        return _slim(await api_get(f"/api/competitions/{competition_id}"))

    @server.tool(annotations=READ_ONLY)
    async def list_competition_categories(competition_id: int) -> list[dict]:
        """Catégories d'une compétition (niveau, âge, sexe, segments, nombre de patineurs).

        Copier le nom exact pour list_category_scores.
        """
        return _slim(await api_get(f"/api/competitions/{competition_id}/categories"))

    @server.tool(annotations=READ_ONLY)
    async def list_category_scores(competition_id: int, category: str, segment: str | None = None,
                                   limit: int = DEFAULT_LIMIT) -> dict:
        """Scores des patineurs d'une catégorie d'une compétition (TES, PCS, total, rang).

        `category` : nom exact tel que renvoyé par list_competition_categories.
        `segment` : FS = programme libre, SP = programme court (alias « libre » / « court »,
        sans distinction de casse) ; sans valeur, tous les segments. Les scores de
        référence France Clubs reposent sur le programme libre (FS) uniquement.
        Les éléments détaillés sont omis (voir get_score_elements).
        """
        segment = (segment or "").strip() or None
        if segment:
            segment = _SEGMENT_ALIASES.get(segment.lower(), segment.upper())
            if segment not in ("FS", "SP"):
                raise ToolError("Segment inconnu : utilisez FS (libre) ou SP (court).")
        rows = await api_get("/api/scores/", {"competition_id": competition_id, "category": category,
                                              "segment": segment})
        return _page(rows, limit, _UI_ONLY_KEYS | {"elements", "components"})

    @server.tool(annotations=READ_ONLY)
    async def france_clubs_reference_scores(season: str, until: str | None = None) -> dict:
        """Scores de référence France Clubs par division et catégorie (programme libre uniquement).

        `season` au format 2025-2026 ; `until` (AAAA-MM-JJ) : date limite des scores retenus,
        par défaut le 31 décembre de la première année de la saison. Règle du Book France
        Clubs (chap. 4-E-1) : le Book parle de score moyen, alors que le calcul peut aussi
        donner la médiane (voir `rules` dans le résultat et le glossaire). Les blocs A/B des
        TDF ne sont pas distingués. Le résultat contient aussi `excluded` (scores écartés, avec
        leur `reason` : « catégorie sans clé France Clubs », « sans date », « niveau non reconnu »)
        et `untyped_competitions` (compétitions de la saison sans type reconnu mais avec des
        programmes libres : données possiblement perdues, à signaler). Réservé à l'encadrement du club (refusé aux comptes skater).
        """
        return _slim(await api_get("/api/stats/france-clubs-reference", {"season": season, "until": until}))

    @server.tool(annotations=READ_ONLY)
    async def france_clubs_ideal_team(season: str) -> dict:
        """Équipe idéale France Clubs du club pour une saison (`season` au format 2026-2027).

        Points d'un patineur = 10 × score estimé (programme libre) / score de référence de sa
        case (division, catégorie d'âge France Clubs, sexe). L'optimum est exact sous les
        contraintes du Book CSNPA (chap. 4-D-1) : 2 à 6 titulaires par division engagée,
        2 au plus par catégorie et par division, 18 au total, une seule division par
        titulaire, division compatible avec le niveau (National D1, Fédéral D1-D2, Régional
        — R1, R2, R3 confondus — D1-D3), surclassement d'une catégorie au plus. Le résultat donne la composition (titulaires
        puis remplaçants proposés, 6 max par division), le total, les divisions non remplies
        (`shortfalls`), les remplaçants (`substitutes`, avec coulissage) et l'évaluation
        détaillée (points par entrée et par division, non-conformités). Il dépend des
        réglages partagés de l'onglet Club › France Clubs (références CSNPA ou calcul,
        scores ajustés, patineurs inclus, règles). Réservé à l'encadrement du club (refusé
        aux comptes skater).
        """
        if not re.fullmatch(r"\d{4}-\d{4}", season or ""):
            raise ToolError("Saison invalide : format attendu AAAA-AAAA.")
        return _slim(await api_get(f"/api/france-clubs/{season}/ideal-team"))

    @server.tool(annotations=READ_ONLY)
    async def get_score_elements(score_id: int) -> list[dict]:
        """Éléments détaillés d'un score (code, valeur de base, GOE, notes des juges)."""
        return _slim(await api_get(f"/api/scores/{score_id}/elements"))

    @server.tool(annotations=READ_ONLY)
    async def get_team_scores(competition_id: int) -> dict:
        """Points d'équipe d'une compétition France Clubs."""
        return _slim(await api_get(f"/api/competitions/{competition_id}/team-scores"))

    @server.tool(annotations=READ_ONLY)
    async def club_progression_ranking(season: str | None = None, club: str | None = None,
                                       skating_level: str | None = None, age_group: str | None = None,
                                       gender: str | None = None, limit: int = DEFAULT_LIMIT) -> Any:
        """Classement de progression des patineurs du club sur une saison."""
        data = await api_get("/api/stats/progression-ranking", {
            "season": season, "club": club, "skating_level": skating_level,
            "age_group": age_group, "gender": gender})
        return _page(data, limit) if isinstance(data, list) else _slim(data)

    @server.tool(annotations=READ_ONLY)
    async def club_benchmarks(skating_level: str, age_group: str, gender: str, season: str | None = None) -> dict:
        """Repères de score (médianes, quartiles) pour une catégorie donnée."""
        return _slim(await api_get("/api/stats/benchmarks", {
            "skating_level": skating_level, "age_group": age_group, "gender": gender, "season": season}))

    @server.tool(annotations=READ_ONLY)
    async def club_element_mastery(season: str | None = None, club: str | None = None,
                                   skating_level: str | None = None, age_group: str | None = None,
                                   gender: str | None = None) -> Any:
        """Taux de réussite par élément pour le club (GOE moyen, fréquence, erreurs)."""
        return _slim(await api_get("/api/stats/element-mastery", {
            "season": season, "club": club, "skating_level": skating_level,
            "age_group": age_group, "gender": gender}))

    @server.tool(annotations=READ_ONLY)
    async def competition_club_analysis(competition_id: int, club: str | None = None) -> dict:
        """Analyse des résultats du club sur une compétition (progressions, records)."""
        return _slim(await api_get("/api/stats/competition-club-analysis",
                                   {"competition_id": competition_id, "club": club}))

    @server.tool(annotations=IMPORT)
    async def import_competitions(urls: list[str], season: str | None = None, discipline: str | None = None,
                                  enrich: bool = False) -> dict:
        """Ajoute des compétitions et lance leur import (réservé aux administrateurs).

        `urls` : pages d'index des résultats (FS Manager), 20 au plus. Une URL déjà
        connue n'est pas dupliquée : son import est relancé. `season` au format
        2025-2026. enrich=true ajoute l'enrichissement (date de naissance, licence).
        L'import est asynchrone : suivre chaque tâche avec get_import_job.
        """
        if not urls:
            raise ToolError("Aucune URL fournie.")
        if len(urls) > MAX_IMPORT_URLS:
            raise ToolError(f"Trop d'URL : {MAX_IMPORT_URLS} au plus par appel.")
        body = {"urls": [_check_import_url(u) for u in urls], "enrich": enrich,
                "season": season or "", "discipline": discipline or ""}
        return await api_post("/api/competitions/bulk-import", body, scope=IMPORT_SCOPE)

    @server.tool(annotations=READ_ONLY)
    async def get_import_job(job_id: str) -> dict:
        """État d'une tâche d'import (queued, running, completed, failed) et son résultat."""
        return _slim(await api_get(f"/api/jobs/{job_id}"))
