"""Action Tracker: tasks, people, attachments, comments/chat and configuration masters."""
from datetime import date, datetime
from sqlalchemy import String, Boolean, ForeignKey, Date, DateTime, Text, Integer, UniqueConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class ActionFunction(Base, TimestampMixin):
    __tablename__ = 'action_function'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ActionReference(Base, TimestampMixin):
    __tablename__ = 'action_reference'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    # NULL = applies to every function; otherwise only to this function.
    function_code: Mapped[str | None] = mapped_column(String(40))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ActionTask(Base, TimestampMixin):
    __tablename__ = 'action_task'
    __table_args__ = (
        # Unique only when present (SQL Server treats NULLs as equal in plain unique constraints).
        Index('ux_action_task_request_key', 'request_key', unique=True,
              mssql_where=text('request_key IS NOT NULL'), sqlite_where=text('request_key IS NOT NULL')),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='TODO', index=True)
    priority: Mapped[str | None] = mapped_column(String(20))
    function_code: Mapped[str] = mapped_column(String(40), index=True)
    reference_code: Mapped[str | None] = mapped_column(String(40))
    target_date: Mapped[date | None] = mapped_column(Date)
    follow_up: Mapped[str] = mapped_column(String(20), default='NONE')
    next_follow_up_date: Mapped[date | None] = mapped_column(Date)
    last_follow_up_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accountable_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    created_by_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('action_task.id'), index=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_key: Mapped[str | None] = mapped_column(String(64))  # idempotency key from the client
    updated_by: Mapped[str | None] = mapped_column(String(100))


class ActionTaskPerson(Base):
    __tablename__ = 'action_task_person'
    __table_args__ = (UniqueConstraint('task_id', 'employee_id', 'role'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey('action_task.id'), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    role: Mapped[str] = mapped_column(String(20))  # RESPONSIBLE | COOWNER


class ActionTaskAttachment(Base, TimestampMixin):
    __tablename__ = 'action_task_attachment'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_id: Mapped[str | None] = mapped_column(ForeignKey('action_task.id'), index=True)  # NULL until the task is created
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage: Mapped[str] = mapped_column(String(10))  # BLOB | LOCAL
    storage_key: Mapped[str] = mapped_column(String(500))
    uploaded_by_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))


class ActionTaskMessage(Base, TimestampMixin):
    __tablename__ = 'action_task_message'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey('action_task.id'), index=True)
    channel: Mapped[str] = mapped_column(String(10))  # COMMENT | CHAT
    author_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))
    body: Mapped[str] = mapped_column(Text)


class ActionTaskActivity(Base, TimestampMixin):
    __tablename__ = 'action_task_activity'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey('action_task.id'), index=True)
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(String(500))
