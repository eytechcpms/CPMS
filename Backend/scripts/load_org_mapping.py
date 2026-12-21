"""Reset the Employee Master to the organisation mapping workbook and link every person to their areas.

    python scripts/load_org_mapping.py <workbook.xlsx>            # dry run: prints what would happen, writes nothing
    python scripts/load_org_mapping.py <workbook.xlsx> --apply    # backup, then reset and load

Workbook: sheet "Consolidated Data" (EH / CPM / CI with Emp IDs, Circle / Division / Sub-division codes, Division
Incharge and Subdivision Incharge names) and sheet "Project Summary" (Tender -> Employee Master project).

What --apply does, in one transaction after a JSON backup of every table it touches (backups/):
  1. Keeps ADMIN001 and the people of the workbook whose Emp ID is already in the master (their HR details stay).
  2. Deletes everyone else, and for everyone except ADMIN001 the records that belong to them: action tasks,
     check-ins, notifications, KPI targets / plans / achievements, KPI results, KPI access grants, area owners,
     refresh tokens. KPI Library versions and change requests they authored are handed to ADMIN001.
  3. Sets designation (EH / CPM / CI / DI / SDI), project, location and reporting manager from the workbook, and
     creates the people with no Emp ID (the EH's placeholder -987, Division and Sub-division incharges) with
     generated codes EH-001, DI-<tender>-<nnn>, SDI-<tender>-<nnn> and placeholder emails <code>@genus.local.
  4. Area owners (install_area_owner): EH -> every project, CPM -> project, CI -> circle, DI -> division,
     SDI -> sub-division; every code is checked against location_master (a sub-division with no code is found by
     name under its circle). circle_master.lead_employee_id is set to the circle's CI.
  5. Recomputes the WFM installation KPIs for every person (installations.service.compute_kpis).
"""
import argparse
import asyncio
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

import openpyxl
from sqlalchemy import delete, select, text, update

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.entities import Employee, EmployeeRole, Designation, Role, State, CircleMaster  # noqa: E402
from app.models.location import LocationMaster  # noqa: E402
from app.models.meter_installation import InstallAreaOwner  # noqa: E402

ADMIN_CODE = 'ADMIN001'
BLANK = {'', '-', 'NA', 'N/A', '#N/A', 'NONE', 'NULL', 'VACANT'}
ACTOR = 'org-mapping'


def s(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r'\s+', ' ', str(v)).strip()


def code_of(v):
    t = s(v)
    return '' if t.upper() in BLANK else t.split('.')[0]


def name_of(v):
    t = s(v)
    if t.upper() in BLANK:
        return ''
    t = re.sub(r"[^A-Za-z .'\-]", ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    if t and (t.islower() or t.isupper()):
        t = t.title()
    return t


def tender_of(v):
    m = re.search(r'(\d+)', s(v))
    return m.group(1) if m else ''


def split_ids(ids, names):
    """'109603; 109604' with 'A; B' -> [('109603','A'), ('109604','B')]."""
    i = [code_of(x) for x in re.split(r'[;,/]', s(ids))] if s(ids) else []
    n = [name_of(x) for x in re.split(r'[;,/]', s(names))] if s(names) else []
    i = [x for x in i if x]
    out = []
    for k, c in enumerate(i):
        out.append((c, n[k] if k < len(n) else (n[0] if len(n) == 1 else '')))
    if not i and n:
        out = [('', x) for x in n if x]
    return out


# ---------------------------------------------------------------------------------------------- read the workbook
def read_book(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    summary = {}
    for r in list(wb['Project Summary'].iter_rows(values_only=True))[1:]:
        if r and r[0]:
            summary[tender_of(r[0])] = s(r[5]) if len(r) > 5 else ''
    rows = []
    for r in list(wb['Consolidated Data'].iter_rows(values_only=True))[1:]:
        if not r or not any(r):
            continue
        rows.append({
            'eh': split_ids(r[0], r[1]), 'cpm': split_ids(r[2], r[3]), 'ci': split_ids(r[4], r[5]),
            'circle_name': s(r[6]), 'circle': code_of(r[7]), 'tender': tender_of(r[8]),
            'division_name': s(r[10]), 'division': code_of(r[11]), 'di': name_of(r[12]),
            'sub_name': s(r[13]), 'sub': code_of(r[14]), 'sdi': name_of(r[15]),
        })
    return summary, rows


# ---------------------------------------------------------------------------------------------- the plan
class Person:
    def __init__(self, key, desig, code, name):
        self.key, self.desig, self.code, self.name = key, desig, code, name
        self.areas = []            # (level, tender, code, name)
        self.tenders = []          # in order of first appearance
        self.location = ''
        self.manager_key = None

    def own(self, level, tender, code, name):
        a = (level, tender, code or '', name)
        if a[:3] not in {x[:3] for x in self.areas}:
            self.areas.append(a)
        if tender and tender not in self.tenders:
            self.tenders.append(tender)


def plan(summary, rows, loc_rows):
    """People, their areas and managers, and what could not be matched to location_master."""
    loc = defaultdict(list)
    for L in loc_rows:
        loc[L.tender_no].append(L)
    circles = {(L.tender_no, L.circle_code) for L in loc_rows if L.circle_code}
    divisions = {(L.tender_no, L.division_code) for L in loc_rows if L.division_code}
    subs = {(L.tender_no, L.subdivision_code) for L in loc_rows if L.subdivision_code}
    norm = lambda t: re.sub(r'[^a-z0-9]', '', t.lower())  # noqa: E731
    issues = defaultdict(list)
    people = {}
    order = []

    def person(key, desig, code, name):
        p = people.get(key)
        if p is None:
            p = people[key] = Person(key, desig, code, name)
            order.append(key)
        return p

    tenders_all = sorted({r['tender'] for r in rows if r['tender']}, key=int)
    eh = None
    for r in rows:
        t = r['tender']
        if not t:
            issues['row without a project'].append(r['sub_name'] or r['circle_name'])
            continue
        # EH: one per workbook (placeholder IDs such as -987 get EH-001)
        for c, n in r['eh']:
            if n:
                c = c if c and not c.startswith('-') else ''
                eh = person(('EH', c or norm(n)), 'EH', c, n)
        # CPM
        cpm = None
        for c, n in r['cpm']:
            cpm = person(('C', c) if c else ('CPM', t, norm(n)), 'CPM', c, n)
            cpm.own('PROJECT', t, '', f'TN-{t}')
            if eh:
                cpm.manager_key = cpm.manager_key or eh.key
        # CI
        circle_ok = (t, r['circle']) in circles
        if r['circle'] and not circle_ok:
            issues['circle code not in Location Master'].append(f"TN-{t} {r['circle']} {r['circle_name']}")
        ci_list = []
        for c, n in r['ci']:
            ci = person(('C', c) if c else ('CI', t, norm(n)), 'CI', c, n)
            if r['circle'] and circle_ok:
                ci.own('CIRCLE', t, r['circle'], r['circle_name'])
                ci.location = ci.location or r['circle_name']
            ci.tenders.append(t) if t not in ci.tenders else None
            if cpm:
                ci.manager_key = ci.manager_key or cpm.key
            ci_list.append(ci)
        head = ci_list[0] if ci_list else cpm
        # DI
        di = None
        div_ok = (t, r['division']) in divisions
        if r['di']:
            di = person(('DI', t, norm(r['di'])), 'DI', '', r['di'])
            if r['division'] and div_ok:
                di.own('DIVISION', t, r['division'], r['division_name'])
                di.location = di.location or r['division_name']
            elif r['division']:
                issues['division code not in Location Master'].append(f"TN-{t} {r['division']} {r['division_name']}")
            di.tenders.append(t) if t not in di.tenders else None
            if head:
                di.manager_key = di.manager_key or head.key
        # SDI
        if r['sdi']:
            sub = r['sub'] if (t, r['sub']) in subs else ''
            if not sub:
                # by name under the circle (or the project)
                want = norm(r['sub_name'])
                cands = [L for L in loc[t] if want and norm(L.subdivision_name or '') == want
                         and (not r['circle'] or L.circle_code == r['circle'])]
                if len({L.subdivision_code for L in cands}) == 1:
                    sub = cands[0].subdivision_code
            sdi = person(('SDI', t, norm(r['sdi'])), 'SDI', '', r['sdi'])
            if sub:
                sdi.own('SUBDIVISION', t, sub, r['sub_name'])
                sdi.location = sdi.location or r['sub_name']
            else:
                issues['sub-division not in Location Master'].append(f"TN-{t} {r['sub'] or '(no code)'} {r['sub_name']}")
            sdi.tenders.append(t) if t not in sdi.tenders else None
            mgr = di or head
            if mgr:
                sdi.manager_key = sdi.manager_key or mgr.key
    if eh:
        for t in tenders_all:
            eh.own('PROJECT', t, '', f'TN-{t}')
    # A row with a blank CPM or CI column still has a line above it: the project's CPM (from its other rows), the
    # circle's CI, else the EH.
    proj_cpm, circle_ci = {}, {}
    for k in order:
        p = people[k]
        for level, t, code, _ in p.areas:
            if p.desig == 'CPM':
                proj_cpm.setdefault(t, p.key)
            if p.desig == 'CI' and level == 'CIRCLE':
                circle_ci.setdefault((t, code), p.key)
    circle_of = {(L.tender_no, L.division_code): L.circle_code for L in loc_rows if L.division_code}
    circle_of.update({(L.tender_no, L.subdivision_code): L.circle_code for L in loc_rows if L.subdivision_code})
    for k in order:
        p = people[k]
        if p.manager_key or p.desig == 'EH':
            continue
        t = p.tenders[0] if p.tenders else ''
        if p.desig in ('DI', 'SDI'):
            for level, tt, code, _ in p.areas:
                ci = circle_ci.get((tt, circle_of.get((tt, code), '')))
                if ci and ci != p.key:
                    p.manager_key = ci
                    break
        if not p.manager_key and p.desig != 'CPM' and proj_cpm.get(t) and proj_cpm[t] != p.key:
            p.manager_key = proj_cpm[t]
        if not p.manager_key and eh and eh.key != p.key:
            p.manager_key = eh.key
    return [people[k] for k in order], issues, tenders_all


# ---------------------------------------------------------------------------------------------- backup
TOUCHED = ['employee_master', 'employee_role', 'install_area_owner', 'app_notification', 'kpi_target',
           'kpi_achievement', 'kl_calc_result', 'kpi_user_access', 'kpi_person_weight', 'kpi_team_view_grant', 'refresh_token',
           'action_task', 'action_task_activity', 'action_task_attachment', 'action_task_message',
           'action_task_person', 'checkin', 'checkin_activity', 'checkin_assignee', 'checkin_card',
           'checkin_kpi_value', 'kl_kpi_version', 'kl_change_request', 'circle_master', 'work_order', 'red_item']


def jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, bytes):
        return v.hex()
    return v


async def backup(db, folder):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f'employee_reset_{datetime.now():%Y%m%d_%H%M%S}.json')
    out = {}
    for t in TOUCHED:
        res = await db.execute(text(f'SELECT * FROM [{t}]'))
        cols = list(res.keys())
        out[t] = [{c: jsonable(v) for c, v in zip(cols, row)} for row in res.all()]
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    return path, {t: len(v) for t, v in out.items()}


# ---------------------------------------------------------------------------------------------- reset
async def in_chunks(db, sql_tmpl, ids, extra=None):
    ids = list(ids)
    n = 0
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        params = {f'p{k}': v for k, v in enumerate(part)}
        if extra:
            params.update(extra)
        res = await db.execute(text(sql_tmpl.format(ids=', '.join(f':p{k}' for k in range(len(part))))), params)
        n += res.rowcount or 0
    return n


async def ids_where(db, table, col, emp_ids):
    found = set()
    emp_ids = list(emp_ids)
    for i in range(0, len(emp_ids), 500):
        part = emp_ids[i:i + 500]
        params = {f'p{k}': v for k, v in enumerate(part)}
        q = f'SELECT id FROM [{table}] WHERE [{col}] IN ({", ".join(f":p{k}" for k in range(len(part)))})'
        found |= {r[0] for r in (await db.execute(text(q), params)).all()}
    return found


async def reset(db, admin_id, wipe_ids, drop_ids):
    """wipe_ids: every employee except the admin (their records go); drop_ids: the employees removed."""
    n = {}
    # action tasks: any that involves a wiped person, with their sub-tasks
    tasks = await ids_where(db, 'action_task', 'accountable_id', wipe_ids) | await ids_where(db, 'action_task', 'created_by_id', wipe_ids)
    frontier = set(tasks)
    while frontier:
        kids = await ids_where(db, 'action_task', 'parent_id', frontier)
        frontier = kids - tasks
        tasks |= kids
    for child in ('action_task_activity', 'action_task_attachment', 'action_task_message', 'action_task_person'):
        n[child] = await in_chunks(db, f'DELETE FROM [{child}] WHERE task_id IN ({{ids}})', tasks)
    for child, col in (('action_task_attachment', 'uploaded_by_id'), ('action_task_message', 'author_id'),
                       ('action_task_person', 'employee_id')):
        n[child] += await in_chunks(db, f'DELETE FROM [{child}] WHERE [{col}] IN ({{ids}})', wipe_ids)
    await in_chunks(db, 'UPDATE [action_task] SET parent_id = NULL WHERE id IN ({ids})', tasks)
    n['action_task'] = await in_chunks(db, 'DELETE FROM [action_task] WHERE id IN ({ids})', tasks)
    # check-ins
    cks = await ids_where(db, 'checkin', 'created_by_id', wipe_ids)
    for child in ('checkin_activity', 'checkin_assignee', 'checkin_card', 'checkin_kpi_value'):
        n[child] = await in_chunks(db, f'DELETE FROM [{child}] WHERE checkin_id IN ({{ids}})', cks)
    for child, col in (('checkin_assignee', 'employee_id'), ('checkin_card', 'employee_id'),
                       ('checkin_card', 'author_id'), ('checkin_kpi_value', 'employee_id')):
        n[child] += await in_chunks(db, f'DELETE FROM [{child}] WHERE [{col}] IN ({{ids}})', wipe_ids)
    n['checkin'] = await in_chunks(db, 'DELETE FROM [checkin] WHERE id IN ({ids})', cks)
    # KPI targets, plans and achievements; KPI results
    targets = await ids_where(db, 'kpi_target', 'employee_id', wipe_ids)
    n['kpi_achievement'] = await in_chunks(db, 'DELETE FROM [kpi_achievement] WHERE target_id IN ({ids})', targets)
    n['kpi_target'] = await in_chunks(db, 'DELETE FROM [kpi_target] WHERE id IN ({ids})', targets)
    await in_chunks(db, 'UPDATE [kpi_target] SET set_by_id = NULL, set_source = NULL WHERE set_by_id IN ({ids})', wipe_ids)
    for table, cols in (('kl_calc_result', ['employee_id']), ('app_notification', ['employee_id']),
                        ('kpi_user_access', ['employee_id', 'granted_by_id']),
                        ('kpi_person_weight', ['employee_id', 'set_by_id']),
                        ('kpi_team_view_grant', ['employee_id', 'granted_by_id']),
                        ('refresh_token', ['employee_id']), ('install_area_owner', ['employee_id']),
                        ('employee_role', ['employee_id'])):
        n[table] = 0
        for col in cols:
            n[table] += await in_chunks(db, f'DELETE FROM [{table}] WHERE [{col}] IN ({{ids}})', wipe_ids)
    # authored KPI Library records stay, handed to the admin
    n['kl_kpi_version (to admin)'] = 0
    for col in ('owner_id', 'created_by_id', 'submitted_by_id', 'reviewer_id', 'lifecycle_requested_by_id',
                'lifecycle_reviewer_id'):
        n['kl_kpi_version (to admin)'] += await in_chunks(db, f'UPDATE [kl_kpi_version] SET [{col}] = :admin WHERE [{col}] IN ({{ids}})', drop_ids, {'admin': admin_id})
    n['kl_change_request (to admin)'] = 0
    for col in ('raised_by_id', 'assigned_to_id'):
        n['kl_change_request (to admin)'] += await in_chunks(db, f'UPDATE [kl_change_request] SET [{col}] = :admin WHERE [{col}] IN ({{ids}})', drop_ids, {'admin': admin_id})
    for table, col in (('circle_master', 'lead_employee_id'), ('work_order', 'employee_id'), ('red_item', 'owner_employee_id')):
        await in_chunks(db, f'UPDATE [{table}] SET [{col}] = NULL WHERE [{col}] IN ({{ids}})', wipe_ids)
    await db.execute(text('UPDATE [employee_master] SET manager_id = NULL WHERE employee_code <> :a'), {'a': ADMIN_CODE})
    n['employee_master'] = await in_chunks(db, 'DELETE FROM [employee_master] WHERE id IN ({ids})', drop_ids)
    return n


# ---------------------------------------------------------------------------------------------- main
async def main(path, apply, relink=False):
    summary, rows = read_book(path)
    async with SessionLocal() as db:
        loc_rows = (await db.scalars(select(LocationMaster).where(LocationMaster.is_active == True))).all()  # noqa: E712
        people, issues, tenders = plan(summary, rows, loc_rows)
        emps = (await db.scalars(select(Employee))).all()
        by_code = {e.employee_code.upper(): e for e in emps}
        admin = by_code.get(ADMIN_CODE)
        if not admin:
            raise SystemExit('ADMIN001 not found; nothing done.')
        keep_codes = {p.code.upper() for p in people if p.code and p.code.upper() in by_code}
        # codes for the people with none
        counters = defaultdict(int)
        for p in people:
            if p.code and (p.code.upper() in by_code or p.desig in ('CPM', 'CI')):
                continue
            t = p.tenders[0] if p.tenders and p.desig in ('DI', 'SDI') else ''
            counters[(p.desig, t)] += 1
            p.code = f'{p.desig}-{t}-{counters[(p.desig, t)]:03d}' if t else f'{p.desig}-{counters[(p.desig, t)]:03d}'
        drop = [e for e in emps if e.employee_code.upper() != ADMIN_CODE and e.employee_code.upper() not in keep_codes]
        wipe = [e for e in emps if e.employee_code.upper() != ADMIN_CODE]

        by_desig = defaultdict(int)
        for p in people:
            by_desig[p.desig] += 1
        print(f'Workbook: {len(rows)} rows, projects {", ".join("TN-" + t for t in tenders)}')
        print('People:', dict(by_desig), f'= {len(people)}')
        print(f'  already in the master (kept, HR details stay): {len(keep_codes)}')
        print(f'  new: {len(people) - len(keep_codes)}')
        lv = defaultdict(int)
        for p in people:
            for a in p.areas:
                lv[a[0]] += 1
        print('Area links:', dict(lv))
        print(f'Employees removed: {len(drop)} (of {len(emps)}); records cleared for {len(wipe)} (all but {ADMIN_CODE})')
        for k, v in issues.items():
            print(f'  {k}: {len(v)}', '; '.join(sorted(set(v))[:6]), '...' if len(set(v)) > 6 else '')
        no_area = [f'{p.desig} {p.name}' for p in people if not p.areas]
        print(f'People with no area matched: {len(no_area)}', '; '.join(no_area[:10]))
        no_mgr = [f'{p.desig} {p.name}' for p in people if not p.manager_key and p.desig != 'EH']
        print(f'People with no reporting manager: {len(no_mgr)}', '; '.join(no_mgr[:10]))
        if relink:
            # after a load: only set each person's reporting manager again (codes are generated the same way)
            made = {p.key: by_code.get(p.code.upper()) for p in people}
            changed = 0
            for p in people:
                e, m = made[p.key], made.get(p.manager_key) if p.manager_key else None
                if not e:
                    continue
                if (e.manager_id or None) != (m.id if m else None):
                    changed += 1
                e.manager_id = m.id if m and m.id != e.id else None
                e.reporting_manager_id = m.employee_code if m else None
                e.reporting_manager_name = m.full_name if m else None
            await db.commit()
            print('Reporting managers set again:', changed, 'changed')
            return
        if not apply:
            print('\nDry run: nothing written. Add --apply to back up and load.')
            return

        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backups')
        bpath, bcounts = await backup(db, folder)
        print('Backup:', bpath, sum(bcounts.values()), 'rows')

        n = await reset(db, admin.id, [e.id for e in wipe], [e.id for e in drop])
        print('Cleared:', {k: v for k, v in n.items() if v})
        await db.flush()

        desigs = {d.code: d for d in (await db.scalars(select(Designation))).all()}
        roles = {r.code: r for r in (await db.scalars(select(Role))).all()}
        rj = await db.scalar(select(State).where(State.code == 'RJ'))
        default_hash = hash_password(settings.employee_default_password)
        kept = {e.employee_code.upper(): e for e in emps if e.employee_code.upper() in keep_codes}
        made = {}
        for p in people:
            e = kept.get(p.code.upper())
            if e is None:
                e = Employee(employee_code=p.code, username=p.code.lower(), email=f'{p.code.lower()}@genus.local',
                             full_name=p.name, password_hash=default_hash, company='Genus Power Infrastructures Ltd.',
                             department='Project Operations', is_active=True, last_modified_by=ACTOR)
                db.add(e)
            d = desigs.get(p.desig)
            e.designation_code = p.desig if d else None
            e.hierarchy_level = d.hierarchy_level if d else 0
            e.state_id = e.state_id or (rj.id if rj else None)
            e.project = summary.get(p.tenders[0], f'TN-{p.tenders[0]}') if p.tenders and p.desig != 'EH' else (e.project if p.desig == 'EH' else e.project)
            if p.desig == 'EH':
                e.project = 'All projects'
            e.location = (p.location or e.location or '')[:100] or None
            e.is_active = True
            e.last_modified_by = ACTOR
            made[p.key] = e
        await db.flush()
        for p in people:
            e = made[p.key]
            m = made.get(p.manager_key) if p.manager_key else None
            e.manager_id = m.id if m and m.id != e.id else None
            e.reporting_manager_id = m.employee_code if m else None
            e.reporting_manager_name = m.full_name if m else None
            d = desigs.get(p.desig)
            role = roles.get(d.default_role_code if d else 'USER') or roles.get('USER')
            if role:
                db.add(EmployeeRole(employee_id=e.id, role_id=role.id))
            for level, t, code, name in p.areas:
                db.add(InstallAreaOwner(employee_id=e.id, level=level, tender_no=t, area_code=code,
                                        area_name=(name or '')[:150] or None, source='AUTO', updated_by=ACTOR))
        # circle leads
        for p in people:
            if p.desig == 'CI':
                for level, t, code, _ in p.areas:
                    await db.execute(update(CircleMaster).where(CircleMaster.code == code).values(lead_employee_id=made[p.key].id))
        await db.commit()
        print('Loaded:', len(made), 'people')

        from app.management.installations.service import compute_kpis
        stats = await compute_kpis(db)
        print('KPIs:', stats)
    await engine.dispose()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('workbook')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--relink', action='store_true', help='after a load: set reporting managers again, nothing else')
    a = ap.parse_args()
    asyncio.run(main(a.workbook, a.apply, a.relink))
