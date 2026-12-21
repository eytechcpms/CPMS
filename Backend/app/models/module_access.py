"""History of role → module access changes made in the Module Access Master."""
from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class UserAccessOverride(Base, TimestampMixin):
    """One person's exception to their roles: `grant` adds a capability of a module, `deny` takes it away.
    Roles stay the baseline, so a later role change still flows through; only these exceptions are personal."""
    __tablename__ = 'user_access_override'
    employee_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    module_code: Mapped[str] = mapped_column(String(80), primary_key=True)
    capability: Mapped[str] = mapped_column(String(40), primary_key=True)
    effect: Mapped[str] = mapped_column(String(10))  # 'grant' | 'deny'
    updated_by: Mapped[str | None] = mapped_column(String(100))


class ModuleAccessAudit(Base, TimestampMixin):
    __tablename__ = 'module_access_audit'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor: Mapped[str] = mapped_column(String(100))
    role_code: Mapped[str] = mapped_column(String(50), index=True)
    detail: Mapped[str | None] = mapped_column(Text)
