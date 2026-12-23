"""KPI Access Master: designation ↔ KPI matrix (Admin) and team / per-person delegation (managers)."""
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee, KPI, KPIDesignation, Designation
from app.models.checkin import AppNotification
from app.models.kpi_access import KpiUserAccess, KpiPersonWeight, TeamViewGrant, DesignationTeamView, KpiAccessAudit
from app.services.kpi_access import KpiAccess, SCOPES

W_MIN, W_MAX = Decimal(5), Decimal(50)  # weightage of a single KPI, in %; a person's KPIs total 100 (5: Meter Devolution GEN_003)

SCOPE_LABEL = {'NONE': 'Own KPIs only', 'DIRECT': 'Direct reports', 'SUBTREE': 'Whole team below'}


class KpiAccessService:
    def __init__(self, db: AsyncSession, me: Employee, perms: set[str], roles: set[str] | None):
        self.db, self.me, self.perms, self.roles = db, me, perms, roles or set()
        self.manage = 'kpi_access:manage' in perms
        self.delegate = 'kpi_access:delegate' in perms or self.manage   # change team access (Team KPI access: Edit)
        self.read = self.delegate or 'kpi_access:delegate_read' in perms  # open it read-only (Team KPI access: View)
        self.acc = KpiAccess(db)

    async def _acc(self) -> KpiAccess:
        return await self.acc.load()

    def _reset(self):
        # Drop the shared 30-second snapshot too: a new KpiAccess would otherwise reload the same stale tables, and the
        # answer sent back after a save (the matrix the page redraws) would miss the change just made.
        KpiAccess.invalidate()
        self.acc = KpiAccess(self.db)

    def _audit(self, action, subject, detail):
        self.db.add(KpiAccessAudit(actor=self.me.full_name, action=action, subject=(subject or '')[:150], detail=detail))

    def _notify(self, emp_id, title, body):
        if emp_id != self.me.id:
            self.db.add(AppNotification(employee_id=emp_id, category='KPI', title=title[:200], body=body[:1000],
                                        link_view='kpi_library', link_ref=None))

    def _require_manage(self):
        if not self.manage:
            raise HTTPException(403, 'Only KPI access administrators can change designation access.')

    async def _people_scope(self, acc: KpiAccess) -> set[str]:
        """People whose access I may change: everyone (admin) or only the people who report to me directly
        (CPM -> CIs, CI -> DIs, DI -> SDIs; a person below a direct report is managed by that report)."""
        if self.manage:
            return {e.id for e in acc.emps.values() if e.is_active and e.id != self.me.id}
        return set(acc.children.get(self.me.id, []))

    @staticmethod
    def _kpi_out(k: KPI):
        return {'id': k.id, 'code': k.code, 'name': k.name, 'scope': k.scope, 'unit': k.unit,
                'in_scorecard': k.in_scorecard, 'is_active': k.is_active, 'parent_code': k.parent_code}

    # ------------------------------------------------------------------ lookups / matrix
    async def lookups(self):
        if not self.read:
            raise HTTPException(403, 'You cannot manage KPI access.')
        acc = await self._acc()
        desigs = (await self.db.scalars(select(Designation).order_by(Designation.sort_order))).all()
        # only main KPIs can be given to a designation or a person; sub-KPIs (parent_code set) are never shown to users
        kpis = sorted([k for k in acc.kpis.values() if k.is_active and not k.parent_code], key=lambda k: k.code)
        return {
            'kpis': [self._kpi_out(k) for k in kpis],
            'designations': [{'code': d.code, 'name': d.name, 'title': d.title} for d in desigs],
            'matrix': {d.code: sorted(acc.by_designation.get(d.code, set())) for d in desigs},
            'team_defaults': {d.code: acc.team_defaults.get(d.code, 'NONE') for d in desigs},
            'scopes': [{'code': s, 'label': SCOPE_LABEL[s]} for s in SCOPES],
            'permissions': {'manage': self.manage, 'delegate': self.delegate, 'read': self.read},
            'me': {'id': self.me.id, 'name': self.me.full_name, 'designation_code': self.me.designation_code,
                   'kpi_ids': sorted(acc.kpis_for(self.me)), 'team_scope': acc.team_scope(self.me)[0]},
        }

    async def save_matrix(self, changes: list[dict]):
        """changes: [{designation, kpi_id, granted}]"""
        self._require_manage()
        acc = await self._acc()
        desigs = {d.code: d for d in (await self.db.scalars(select(Designation))).all()}
        added, removed = [], []
        for c in changes:
            d, kpi = desigs.get(c.get('designation')), acc.kpis.get(c.get('kpi_id'))
            if not d or not kpi:
                raise HTTPException(422, 'Unknown designation or KPI in the change list.')
            row = await self.db.get(KPIDesignation, {'kpi_id': kpi.id, 'designation_id': d.id})
            if c.get('granted') and not row:
                self.db.add(KPIDesignation(kpi_id=kpi.id, designation_id=d.id))
                added.append(f'{d.code}+{kpi.code}')
            elif not c.get('granted') and row:
                await self.db.delete(row)
                removed.append(f'{d.code}-{kpi.code}')
        if added or removed:
            self._audit('DESIGNATION_ACCESS', 'Designation matrix',
                        f'Granted: {", ".join(added) or "—"} · Removed: {", ".join(removed) or "—"}')
        await self.db.commit()
        self._reset()
        return {**(await self.lookups()), 'saved': {'granted': len(added), 'removed': len(removed)}}

    async def save_team_defaults(self, defaults: dict[str, str]):
        self._require_manage()
        changed = []
        for code, scope in defaults.items():
            if scope not in SCOPES:
                raise HTTPException(422, f'Scope for {code} must be one of {", ".join(SCOPES)}.')
            row = await self.db.scalar(select(DesignationTeamView).where(DesignationTeamView.designation_code == code))
            if not row:
                self.db.add(DesignationTeamView(designation_code=code, scope=scope))
                changed.append(f'{code}={scope}')
            elif row.scope != scope:
                row.scope = scope
                changed.append(f'{code}={scope}')
        if changed:
            self._audit('TEAM_DEFAULTS', 'Designation team visibility', ', '.join(changed))
        await self.db.commit()
        self._reset()
        return await self.lookups()

    # ------------------------------------------------------------------ people
    async def people(self):
        if not self.read:
            raise HTTPException(403, 'You cannot manage KPI access.')
        acc = await self._acc()
        rows = []
        for eid in await self._people_scope(acc):
            e = acc.emps[eid]
            scope, src = acc.team_scope(e)
            rows.append({'id': e.id, 'name': e.full_name, 'employee_code': e.employee_code,
                         'designation_code': e.designation_code, 'section': e.section,
                         'manager': acc.emps[e.manager_id].full_name if e.manager_id in acc.emps else None,
                         'manager_id': e.manager_id, 'reports': len(acc.children.get(e.id, [])),
                         'kpi_count': len(acc.kpis_for(e)), 'grants': len(acc.grants(e)), 'revokes': len(acc.revokes(e)),
                         'team_scope': scope, 'team_source': src})
        return sorted(rows, key=lambda r: (r['manager'] or '~', r['name']))

    async def person(self, emp_id: str):
        acc = await self._acc()
        if emp_id not in await self._people_scope(acc):
            raise HTTPException(404, 'Person not found in your team')
        e = acc.emps[emp_id]
        desig = acc.designation_kpis(e)
        revoked = {r.kpi_id: r for r in acc.revokes(e)}
        granted = {r.kpi_id: r for r in acc.grants(e)}

        def name(i):
            return acc.emps[i].full_name if i in acc.emps else '—'

        grantable = set(k.id for k in acc.kpis.values() if k.is_active) if self.manage else acc.kpis_for(self.me)
        scope, src = acc.team_scope(e)
        weights = await self._weights(acc, e)
        return {
            'weights': weights,
            'person': {'id': e.id, 'name': e.full_name, 'employee_code': e.employee_code, 'designation_code': e.designation_code,
                       'section': e.section, 'reports': len(acc.children.get(e.id, [])),
                       'manager': name(e.manager_id) if e.manager_id else None},
            'designation_kpis': [{**self._kpi_out(acc.kpis[i]), 'revoked': i in revoked,
                                  'revoked_by': name(revoked[i].granted_by_id) if i in revoked else None,
                                  'remarks': revoked[i].remarks if i in revoked else None}
                                 for i in sorted(desig, key=lambda i: acc.kpis[i].code) if i in acc.kpis],
            'granted_kpis': [{**self._kpi_out(acc.kpis[i]), 'granted_by': name(r.granted_by_id), 'remarks': r.remarks,
                              'granted_at': r.created_at.isoformat() if r.created_at else None,
                              'can_remove': self.manage or i in grantable}
                             for i, r in sorted(granted.items(), key=lambda kv: acc.kpis[kv[0]].code) if i in acc.kpis],
            'grantable_kpis': [self._kpi_out(acc.kpis[i]) for i in sorted(grantable - acc.kpis_for(e) - desig,
                                                                          key=lambda i: acc.kpis[i].code)
                               if i in acc.kpis and acc.kpis[i].is_active],
            'effective_kpi_codes': sorted(acc.codes_for(e)),
            'team': {'scope': scope, 'source': src, 'default': acc.team_defaults.get(e.designation_code or '', 'NONE'),
                     'visible_people': [{'id': i, 'name': name(i), 'designation_code': acc.emps[i].designation_code}
                                        for i in acc.team_of(e)]},
        }

    # ------------------------------------------------------------------ weightage
    async def _weights(self, acc: KpiAccess, e: Employee) -> dict:
        """The person's KPIs (designation and shared, not hidden) with the weightage their manager set."""
        rows = {w.kpi_id: w for w in (await self.db.scalars(select(KpiPersonWeight).where(KpiPersonWeight.employee_id == e.id))).all()}
        ids = self._weight_ids(acc, e)
        desig = acc.designation_kpis(e)
        items = [{**self._kpi_out(acc.kpis[i]), 'source': 'designation' if i in desig else 'shared',
                  'weight': float(rows[i].weight) if i in rows else None,
                  'set_by': acc.emps[rows[i].set_by_id].full_name if i in rows and rows[i].set_by_id in acc.emps else None,
                  'set_at': rows[i].updated_at.isoformat() if i in rows and rows[i].updated_at else None} for i in ids]
        total = round(sum(x['weight'] or 0 for x in items), 2)
        orphans = [acc.kpis[i].code for i in rows if i not in ids and i in acc.kpis]
        n = len(items)
        return {'items': items, 'total': total, 'set': any(x['weight'] is not None for x in items), 'orphans': orphans,
                'min': float(W_MIN), 'max': float(W_MAX),
                # 5-50% each and 100% in all only works for 2 to 20 KPIs
                'possible': n > 0 and n * W_MIN <= 100 <= n * W_MAX}

    @staticmethod
    def _weight_ids(acc: KpiAccess, e: Employee) -> list[str]:
        """The KPIs that carry a weightage: the person's active KPIs (designation and shared), by code."""
        return sorted((i for i in acc.kpis_for(e) if i in acc.kpis and acc.kpis[i].is_active), key=lambda i: acc.kpis[i].code)

    async def set_weights(self, emp_id: str, weights: dict[str, float | None], remarks: str | None):
        """Replace the person's weightage. Every KPI given a weight must be one of their KPIs; the weights total 100.
        An empty map clears the weightage (score = plain average again)."""
        if not self.delegate:
            raise HTTPException(403, 'You cannot manage KPI access.')
        acc = await self._acc()
        if emp_id not in await self._people_scope(acc):
            raise HTTPException(404, 'Person not found in your team')
        e = acc.emps[emp_id]
        theirs = acc.kpis_for(e)
        clean: dict[str, Decimal] = {}
        errors = []
        for kpi_id, w in (weights or {}).items():
            if w is None or w == '':
                continue
            k = acc.kpis.get(kpi_id)
            if not k or kpi_id not in theirs:
                errors.append(f'{k.code if k else kpi_id} is not one of {e.full_name}\'s KPIs.')
                continue
            try:
                d = Decimal(str(w)).quantize(Decimal('0.01'))
            except InvalidOperation:
                errors.append(f'{k.code}: enter a number.')
                continue
            if d < W_MIN or d > W_MAX:
                errors.append(f'{k.code}: weightage must be between {W_MIN}% and {W_MAX}% (now {d.normalize():f}%).')
                continue
            clean[kpi_id] = d
        if clean and not errors:
            # All or nothing: once weightage is set, every KPI of the person carries 5-50%.
            missing = [acc.kpis[i].code for i in self._weight_ids(acc, e) if i not in clean]
            if missing:
                errors.append(f'Give every KPI a weightage of {W_MIN}-{W_MAX}%; missing: {", ".join(missing)}.')
            total = sum(clean.values(), Decimal(0))
            if not missing and total != Decimal(100):
                errors.append(f'Weightage must total 100% (now {total.normalize():f}%).')
        if errors:
            raise HTTPException(422, ' '.join(errors))
        old = {w.kpi_id: w for w in (await self.db.scalars(select(KpiPersonWeight).where(KpiPersonWeight.employee_id == emp_id))).all()}
        for kpi_id, row in old.items():
            if kpi_id not in clean:
                await self.db.delete(row)
        for kpi_id, d in clean.items():
            row = old.get(kpi_id) or KpiPersonWeight(employee_id=emp_id, kpi_id=kpi_id)
            row.weight, row.set_by_id = d, self.me.id
            self.db.add(row)
        summary = ', '.join(f'{acc.kpis[i].code} {d.normalize():f}%' for i, d in sorted(clean.items(), key=lambda kv: acc.kpis[kv[0]].code))
        self._audit('KPI_WEIGHTAGE', e.full_name, (summary or 'Weightage cleared (equal weighting)') + (f' · {remarks}' if remarks else ''))
        self._notify(emp_id, 'KPI weightage updated', (summary or 'Equal weighting') + f' · by {self.me.full_name}')
        await self.db.commit()
        self._reset()
        return await self.person(emp_id)

    async def set_kpi(self, emp_id: str, kpi_id: str, mode: str, remarks: str | None):
        """mode: GRANT (extra KPI), REVOKE (hide a designation KPI), CLEAR (back to designation default)."""
        if not self.delegate:
            raise HTTPException(403, 'You cannot manage KPI access.')
        acc = await self._acc()
        if emp_id not in await self._people_scope(acc):
            raise HTTPException(404, 'Person not found in your team')
        e, kpi = acc.emps[emp_id], acc.kpis.get(kpi_id)
        if not kpi:
            raise HTTPException(404, 'KPI not found')
        if mode not in ('GRANT', 'REVOKE', 'CLEAR'):
            raise HTTPException(422, 'Mode must be GRANT, REVOKE or CLEAR.')
        mine = acc.kpis_for(self.me)
        if mode == 'GRANT' and not self.manage and kpi_id not in mine:
            raise HTTPException(403, 'You can only share KPIs that you can see yourself.')
        if mode == 'GRANT' and kpi_id in acc.designation_kpis(e):
            raise HTTPException(409, f'{kpi.code} is already available through the {e.designation_code} designation.')
        if mode == 'REVOKE' and kpi_id not in acc.designation_kpis(e):
            raise HTTPException(409, f'{kpi.code} is not a designation KPI for this person; remove the grant instead.')
        row = await self.db.scalar(select(KpiUserAccess).where(KpiUserAccess.employee_id == emp_id, KpiUserAccess.kpi_id == kpi_id))
        if mode == 'CLEAR':
            if row:
                if not self.manage and row.mode == 'GRANT' and kpi_id not in mine:
                    raise HTTPException(403, 'This KPI was shared by someone with wider access.')
                await self.db.delete(row)
        else:
            row = row or KpiUserAccess(employee_id=emp_id, kpi_id=kpi_id)
            row.mode, row.granted_by_id, row.remarks = mode, self.me.id, (remarks or '').strip()[:300] or None
            self.db.add(row)
        verb = {'GRANT': 'granted', 'REVOKE': 'revoked', 'CLEAR': 'reset to designation default'}[mode]
        self._audit(f'KPI_{mode}', e.full_name, f'{kpi.code} {verb}' + (f' · {remarks}' if remarks else ''))
        if mode in ('GRANT', 'REVOKE'):
            self._notify(emp_id, f'KPI access {verb}: {kpi.code}', f'{kpi.name} · by {self.me.full_name}')
        await self.db.commit()
        self._reset()
        return await self.person(emp_id)

    async def set_team_view(self, emp_id: str, scope: str, remarks: str | None):
        """scope: DEFAULT (follow designation) | NONE | DIRECT | SUBTREE."""
        if not self.delegate:
            raise HTTPException(403, 'You cannot manage KPI access.')
        acc = await self._acc()
        if emp_id not in await self._people_scope(acc):
            raise HTTPException(404, 'Person not found in your team')
        if scope not in SCOPES + ('DEFAULT',):
            raise HTTPException(422, 'Scope must be DEFAULT, NONE, DIRECT or SUBTREE.')
        e = acc.emps[emp_id]
        row = await self.db.scalar(select(TeamViewGrant).where(TeamViewGrant.employee_id == emp_id))
        if scope == 'DEFAULT':
            if row:
                await self.db.delete(row)
        else:
            row = row or TeamViewGrant(employee_id=emp_id)
            row.scope, row.granted_by_id, row.remarks = scope, self.me.id, (remarks or '').strip()[:300] or None
            self.db.add(row)
        label = SCOPE_LABEL.get(scope, 'designation default')
        self._audit('TEAM_VIEW', e.full_name, f'Team visibility → {label}')
        self._notify(emp_id, 'Team KPI visibility updated', f'You can now see: {label} · by {self.me.full_name}')
        await self.db.commit()
        self._reset()
        return await self.person(emp_id)

    async def audit(self):
        rows = (await self.db.scalars(select(KpiAccessAudit).order_by(KpiAccessAudit.created_at.desc()).limit(100))).all()
        if not self.manage:
            acc = await self._acc()
            names = {acc.emps[i].full_name for i in acc.subtree(self.me.id)}
            rows = [r for r in rows if r.actor == self.me.full_name or r.subject in names]
        return [{'actor': r.actor, 'action': r.action, 'subject': r.subject, 'detail': r.detail,
                 'at': r.created_at.isoformat()} for r in rows]
