from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.action_tracker.service import ActionTrackerService, run_follow_ups
from app.services.access_control import Principal, require

router = APIRouter(prefix='/action-tracker', tags=['Action Tracker'])


class TaskIn(BaseModel):
    name: str | None = None
    description: str | None = None
    status: str | None = None
    priority: str | None = None
    function_code: str | None = None
    reference_code: str | None = None
    target_date: str | None = None
    follow_up: str | None = None
    accountable_id: str | None = None
    responsible_ids: list[str] = Field(default_factory=list)
    coowner_ids: list[str] = Field(default_factory=list)
    attachment_ids: list[str] = Field(default_factory=list)
    parent_id: str | None = None
    request_key: str | None = Field(default=None, description='Client idempotency key to prevent duplicate creation')


class StatusIn(BaseModel):
    status: str
    note: str | None = None


class MessageIn(BaseModel):
    body: str


def svc(db: AsyncSession, p: Principal) -> ActionTrackerService:
    return ActionTrackerService(db, p.employee, p.permissions)


READ = Depends(require('action:read', 'ACTIONS'))


@router.get('/lookups')
async def lookups(db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).lookups()


@router.get('/tasks')
async def list_tasks(q: str | None = None, group: str | None = None, priority: str | None = None,
                     function_code: str | None = None, reference_code: str | None = None,
                     accountable_id: str | None = None, follow_up: str | None = None,
                     scope: str = Query('all', pattern='^(all|accountable|assigned|created)$'),
                     due: str | None = Query(None, pattern='^(today|delayed|week)$'),
                     target_date: date | None = None,
                     archived: bool = False, show_subtasks: bool = False,
                     db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).list(q=q, group=group, priority=priority, function_code=function_code,
                                 reference_code=reference_code, accountable_id=accountable_id, follow_up=follow_up,
                                 scope=scope, archived=archived, show_subtasks=show_subtasks, due=due,
                                 target_date=target_date)


@router.get('/report')
async def report(on: date | None = None, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).report(on)


@router.post('/tasks', status_code=201)
async def create_task(body: TaskIn, db: AsyncSession = Depends(get_db),
                      p: Principal = Depends(require('action:create', 'ACTIONS'))):
    return await svc(db, p).create(body.model_dump())


@router.get('/tasks/{task_id}')
async def get_task(task_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).detail(task_id)


@router.put('/tasks/{task_id}')
async def update_task(task_id: str, body: TaskIn, db: AsyncSession = Depends(get_db),
                      p: Principal = Depends(require('action:update', 'ACTIONS'))):
    return await svc(db, p).update(task_id, body.model_dump(exclude={'parent_id', 'status', 'request_key'}))


@router.patch('/tasks/{task_id}/status')
async def change_status(task_id: str, body: StatusIn, db: AsyncSession = Depends(get_db),
                        p: Principal = Depends(require('action:update', 'ACTIONS'))):
    return await svc(db, p).change_status(task_id, body.status, body.note)


@router.post('/tasks/{task_id}/archive')
async def archive(task_id: str, db: AsyncSession = Depends(get_db),
                  p: Principal = Depends(require('action:update', 'ACTIONS'))):
    return await svc(db, p).set_archived(task_id, True)


@router.post('/tasks/{task_id}/restore')
async def restore(task_id: str, db: AsyncSession = Depends(get_db),
                  p: Principal = Depends(require('action:update', 'ACTIONS'))):
    return await svc(db, p).set_archived(task_id, False)


@router.get('/tasks/{task_id}/messages')
async def messages(task_id: str, channel: str = Query('COMMENT', pattern='^(COMMENT|CHAT)$'),
                   db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).messages(task_id, channel)


@router.post('/tasks/{task_id}/messages', status_code=201)
async def post_message(task_id: str, body: MessageIn, channel: str = Query('COMMENT', pattern='^(COMMENT|CHAT)$'),
                       db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).post_message(task_id, channel, body.body)


@router.post('/attachments', status_code=201)
async def upload(file: UploadFile = File(...), db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).upload(file)


@router.delete('/attachments/{attachment_id}', status_code=204)
async def remove_attachment(attachment_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    await svc(db, p).remove_attachment(attachment_id)
    return Response(status_code=204)


@router.get('/attachments/{attachment_id}/download')
async def download(attachment_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    a, data = await svc(db, p).download(attachment_id)
    return Response(data, media_type=a.content_type or 'application/octet-stream',
                    headers={'Content-Disposition': f"attachment; filename*=UTF-8''{quote(a.file_name)}"})


@router.post('/follow-ups/run')
async def run_followups(run_date: date | None = None, db: AsyncSession = Depends(get_db),
                        _: Principal = Depends(require('action:manage', 'ACTIONS'))):
    return await run_follow_ups(db, run_date)
