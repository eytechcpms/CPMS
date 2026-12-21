"""Master Data (Setup › Master Data): the HR lists an employee's details are picked from.

One table holds every list; `kind` says which (department, sub_department, job_role, grade ...). A list may hang
under another (a sub-department under a department, a sub-branch under a branch, a region under a sub-branch) through
parent_id. The State list is the existing state_master table and is not stored here. The kinds and their labels live in
app/management/masters/kinds.py.
"""
import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


def uid():
    return str(uuid.uuid4())


class HrMaster(Base, TimestampMixin):
    __tablename__ = 'hr_master'
    __table_args__ = (UniqueConstraint('kind', 'name', name='uq_hr_master_kind_name'),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    code: Mapped[str | None] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(150))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('hr_master.id'), index=True)
    # Job Role only: the system role (designation_master code: CPM, CI, DI ...) that drives dashboards and KPIs
    system_role: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str | None] = mapped_column(String(300))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[str | None] = mapped_column(String(100))
