# backend/app/models/french_ranking_link_candidate.py
"""File de validation admin du rapprochement patineur ↔ French Ranking.

Une ligne = une entrée French Ranking du club dont le nom approche celui d'un
patineur local sans le égaler. `status` : pending | ignored. Un candidat
`ignored` n'est jamais recréé ; un candidat accepté est supprimé.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FrenchRankingLinkCandidate(Base):
    __tablename__ = "french_ranking_link_candidates"
    __table_args__ = (
        UniqueConstraint("licence_number", "skater_id", name="uq_fr_link_candidate"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    licence_number: Mapped[str] = mapped_column(String(50), nullable=False)
    skater_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("skaters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
