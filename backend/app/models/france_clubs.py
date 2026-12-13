"""Réglages persistés et scénarios du module France Clubs."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FranceClubsSeason(Base):
    """Réglages partagés d'une saison : bascules des références et règles."""

    __tablename__ = "france_clubs_seasons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    # {"Novices dames": {"D2": "auto"}} ; une case absente vaut "csnpa"
    reference_modes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # sous-ensemble de Rules ; une règle absente prend sa valeur par défaut
    rules: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class FranceClubsSkaterSetting(Base):
    """Surcharges d'un patineur pour une saison (null = valeur calculée)."""

    __tablename__ = "france_clubs_skater_settings"
    __table_args__ = (
        UniqueConstraint("season", "skater_id", name="uq_fc_skater_setting_season_skater"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season: Mapped[str] = mapped_column(String(20), nullable=False)
    skater_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("skaters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    included: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    score_override: Mapped[float | None] = mapped_column(Float, nullable=True)
    age_category_override: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gender_override: Mapped[str | None] = mapped_column(String(1), nullable=True)
    level_override: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # Obsolète (un R3 peut toujours patiner en D1) : colonne conservée pour les bases
    # existantes, plus lue ni écrite par l'application.
    d1_exception: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )


class FranceClubsScenario(Base):
    """Scénario nommé : instantané {composition, reference_modes, score_overrides, rules}."""

    __tablename__ = "france_clubs_scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # NULL si l'auteur a été supprimé : le scénario est conservé
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow, onupdate=_utcnow
    )
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
