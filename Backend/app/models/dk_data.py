"""Data of the DK pages that no other table holds (quests, points, recognition, wall, practices, hindrances, money,
next-week readiness, scoring bands ...): one JSON answer per page, for all projects or for one project.

  source SAMPLE  seeded by scripts/seed_dk_page_data.py so every page shows something until real data arrives
  source UPLOAD  uploaded from the portal (Setup > Page data) by an admin, or by a manager for their own project

Served by GET /api/v1/dk/<name> when no live builder exists (app/management/dk_live). An upload for the same name and
project wins over the sample; deleting the upload brings the sample back.
"""
from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class DkPageData(Base, TimestampMixin):
    __tablename__ = 'dk_page_data'
    __table_args__ = (Index('ix_dk_page_data_lookup', 'name', 'tender_no', 'source'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(120))                       # page data name, e.g. wall, league/CI
    tender_no: Mapped[str | None] = mapped_column(String(20), nullable=True)  # NULL = every project
    source: Mapped[str] = mapped_column(String(10), default='SAMPLE')    # SAMPLE | UPLOAD
    payload: Mapped[str] = mapped_column(Text)                            # the page's JSON answer
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by: Mapped[str | None] = mapped_column(String(150), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
