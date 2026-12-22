import React, { useEffect, useMemo, useState } from 'react';
import {
  X, Save, IdCard, Building2, MapPin, GitBranch, ShieldCheck, AlertTriangle, Pencil, Link2, Link2Off,
} from 'lucide-react';
import { Button } from '../ui';
import { api } from '../../services/api';
import Select from '../ui/Select';
import { desigCode } from '../../lib/designation';
import Portal from '../common/Portal';

const EMPTY = {
  employee_code: '', prefix: '', full_name: '', date_of_joining: '', work_email: '', mobile_number: '',
  company: '', business_unit: '', department: '', sub_department: '', designation: '', grade: '', project: '',
  state: '', region: '', branch_name: '', sub_branch_name: '', location: '',
  reporting_manager_code: '', reporting_manager: '', functional_manager_code: '', functional_manager: '',
  // HR details (Setup › Master Data lists); `designation` is the system role, hr_designation the HR designation
  job_role: '', hr_designation: '', job_description: '', country: '', date_of_birth: '', gender: '', blood_group: '',
  nationality: '', employment_type: '', employment_status: '',
  roles: [], status: 'Active', password: '',
};

const inputCls = (err) => `w-full rounded-md border text-sm px-3 py-2 bg-white text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-[#f26522]/60 focus:border-[#f26522] transition disabled:bg-slate-50 disabled:text-slate-500 ${err ? 'border-rose-400 bg-rose-50/40' : 'border-slate-300'}`;

function Field({ label, name, required, error, hint, children, span = 1 }) {
  return (
    <div className={span === 2 ? 'sm:col-span-2' : ''}>
      <label htmlFor={`f-${name}`} className="block text-xs font-extrabold text-slate-800 mb-1.5">
        {label} {required && <span className="text-rose-500">*</span>}
      </label>
      {children}
      {error ? <p className="mt-1 text-[11px] font-medium text-rose-600">{error}</p>
        : hint ? <p className="mt-1 text-[11px] text-slate-400">{hint}</p> : null}
    </div>
  );
}

function Section({ icon: Icon, title, children }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white">
      <header className="flex items-center gap-2 px-4 py-2.5 border-b border-slate-100 bg-slate-50/70 rounded-t-xl">
        <Icon className="w-4 h-4 text-[#f26522]" />
        <h4 className="text-xs font-extrabold text-[#0d2a44]">{title}</h4>
      </header>
      <div className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-3">{children}</div>
    </section>
  );
}

function ReadRow({ label, value }) {
  return (
    <div>
      <dt className="text-[11px] font-bold text-slate-400">{label}</dt>
      <dd className="text-sm text-slate-800 mt-0.5 break-words">{value || <span className="text-slate-300">—</span>}</dd>
    </div>
  );
}

export default function EmployeeFormDrawer({ open, mode, employee, lookups, canManage, onClose, onSaved, onEdit }) {
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [detail, setDetail] = useState(null);

  const isView = mode === 'view';
  const isEdit = mode === 'edit';

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setFormError('');
    if (employee) {
      setForm({
        ...Object.fromEntries(Object.keys(EMPTY).map((k) => [k, employee[k] ?? EMPTY[k]])),
        designation: employee.designation_code || '',
        roles: employee.roles || [],
        password: '',
      });
      api.employees.get(employee.id).then(setDetail).catch(() => setDetail(null));
    } else {
      setForm({ ...EMPTY, state: lookups?.states?.[0]?.name || '', company: lookups?.distinct?.company?.[0] || '' });
      setDetail(null);
    }
  }, [open, employee, lookups]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape' && open) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const managerByCode = useMemo(
    () => Object.fromEntries((lookups?.managers || []).map((m) => [m.employee_code, m])),
    [lookups],
  );

  if (!open) return null;

  const set = (k) => (ev) => {
    const v = ev.target.value;
    setForm((f) => {
      const next = { ...f, [k]: v };
      const mgr = managerByCode[String(v).toUpperCase()];
      if (k === 'reporting_manager_code' && mgr) next.reporting_manager = mgr.full_name;
      if (k === 'functional_manager_code' && mgr) next.functional_manager = mgr.full_name;
      // a Job Role brings its system role (Master Data › Job Role) when none is picked yet
      const sysFromJob = k === 'job_role' ? lookups?.job_role_system?.[v] : null;
      if (sysFromJob && (!f.designation || f.designation === lookups?.job_role_system?.[f.job_role])) next.designation = sysFromJob;
      if ((k === 'designation' || sysFromJob) && !isEdit && f.roles.length === 0) {
        const d = lookups?.designations?.find((x) => x.code === next.designation);
        if (d) next.roles = [d.default_role_code];
      }
      // a sub-department / sub-branch / region that does not sit under the new parent is cleared
      const par = lookups?.master_parents || {};
      if (k === 'department' && next.sub_department && par.sub_department?.[next.sub_department] && par.sub_department[next.sub_department] !== v) next.sub_department = '';
      if (k === 'branch_name' && next.sub_branch_name && par.sub_branch?.[next.sub_branch_name] && par.sub_branch[next.sub_branch_name] !== v) { next.sub_branch_name = ''; next.region = ''; }
      if ((k === 'branch_name' || k === 'sub_branch_name') && next.region && par.region?.[next.region] && par.region[next.region] !== next.sub_branch_name) next.region = '';
      return next;
    });
    setErrors((e) => ({ ...e, [k]: undefined }));
  };

  const toggleRole = (code) => {
    setForm((f) => ({ ...f, roles: f.roles.includes(code) ? f.roles.filter((r) => r !== code) : [...f.roles, code] }));
    setErrors((e) => ({ ...e, roles: undefined }));
  };

  // Mirrors the server rules for instant feedback; the server remains the source of truth.
  const clientValidate = () => {
    const e = {};
    const req = {
      employee_code: 'Employee Code', full_name: 'Full name', work_email: 'Work email', mobile_number: 'Mobile number',
      company: 'Company', department: 'Department', designation: 'Designation', state: 'State',
    };
    Object.entries(req).forEach(([k, l]) => { if (!String(form[k] || '').trim()) e[k] = `${l} is required`; });
    if (form.work_email && !/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(form.work_email)) e.work_email = 'Enter a valid email address';
    const digits = String(form.mobile_number || '').replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '');
    if (form.mobile_number && !/^[6-9]\d{9}$/.test(digits)) e.mobile_number = '10-digit mobile starting with 6-9';
    if (form.reporting_manager_code && form.reporting_manager_code.toUpperCase() === form.employee_code.toUpperCase()) {
      e.reporting_manager_code = 'An employee cannot report to themselves';
    }
    if (!form.roles.length) e.roles = 'Select at least one role';
    if (form.password && form.password.length < 8) e.password = 'Minimum 8 characters';
    return e;
  };

  const submit = async (ev) => {
    ev.preventDefault();
    if (isView) return;
    const ce = clientValidate();
    if (Object.keys(ce).length) {
      setErrors(ce);
      setFormError('Please fix the highlighted fields.');
      return;
    }
    setSaving(true);
    setFormError('');
    try {
      const body = { ...form, password: form.password || null };
      const saved = isEdit ? await api.employees.update(employee.id, body) : await api.employees.create(body);
      onSaved(saved, isEdit ? 'updated' : 'created');
    } catch (err) {
      const fe = {};
      (err.errors || []).forEach((x) => { fe[x.field] = fe[x.field] ? `${fe[x.field]} ${x.message}` : x.message; });
      setErrors(fe);
      setFormError(err.message || 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  const desigName = lookups?.designations?.find((d) => d.code === form.designation)?.name || form.designation;
  const title = isView ? form.full_name : isEdit ? `Edit ${form.full_name}` : 'Add Employee';
  const sub = isView || isEdit ? `${form.employee_code} • ${desigName}` : 'Create a new record in Employee Master';
  const dl = (id, values) => <datalist id={id}>{(values || []).map((v) => <option key={v} value={v} />)}</datalist>;
  const inp = (name, props = {}) => (
    <input id={`f-${name}`} value={form[name] ?? ''} onChange={set(name)} className={inputCls(errors[name])} {...props} />
  );
  const sel = (name, options, placeholder = 'Select…') => (
    <Select id={`f-${name}`} value={form[name] ?? ''} onChange={set(name)} className={inputCls(errors[name])}>
      <option value="">{placeholder}</option>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </Select>
  );
  // A drop-down from a Setup › Master Data list. `under` narrows it to the values under a parent (a sub-department
  // under the chosen department). A stored value no longer in the list stays offered, marked, so it is not lost.
  const masters = lookups?.masters || {};
  const msel = (name, kind, { under, parentKind } = {}) => {
    let values = masters[kind] || [];
    const parents = parentKind ? lookups?.master_parents?.[parentKind] || {} : null;
    if (parents && under) values = values.filter((v) => !parents[v] || parents[v] === under);
    const opts = values.map((v) => ({ value: v, label: v }));
    if (form[name] && !values.includes(form[name])) opts.unshift({ value: form[name], label: `${form[name]} (not in the list)` });
    return sel(name, opts, '—');
  };
  // the list's drop-down when the list has values, else the free-text box it replaced
  const pick = (name, kind, fallback, opt) => ((masters[kind] || []).length ? msel(name, kind, opt) : fallback);

  const viewSections = [
    [IdCard, 'Identity & Contact', [
      ['Employee Code', form.employee_code], ['Full Name', `${form.prefix || ''} ${form.full_name}`.trim()],
      ['Work Email', form.work_email], ['Mobile Number', form.mobile_number], ['Date of Joining', form.date_of_joining],
      ['Date of Birth', form.date_of_birth], ['Gender', form.gender], ['Blood Group', form.blood_group],
      ['Nationality', form.nationality]]],
    [Building2, 'Organisation', [
      ['Company', form.company], ['Business Unit', form.business_unit], ['Department', form.department],
      ['Sub Department', form.sub_department], ['Job Role', form.job_role], ['Designation', form.hr_designation],
      ['System Role', desigName], ['Grade', form.grade], ['Project', form.project],
      ['Job Description', form.job_description], ['Employment Type', form.employment_type],
      ['Employment Status', form.employment_status]]],
    [MapPin, 'Location', [
      ['State', form.state], ['Country', form.country], ['Branch', form.branch_name],
      ['Sub Branch', form.sub_branch_name], ['Region', form.region], ['Location', form.location]]],
    [GitBranch, 'Reporting Line', [
      ['Reporting Manager', form.reporting_manager_code ? `${form.reporting_manager || ''} (${form.reporting_manager_code})` : ''],
      ['Functional Manager', form.functional_manager_code ? `${form.functional_manager || ''} (${form.functional_manager_code})` : ''],
      ['Hierarchy Link', employee?.reporting_manager_linked ? 'Linked to master record'
        : form.reporting_manager_code ? 'Not linked (manager code not in master)' : 'Top of hierarchy']]],
    [ShieldCheck, 'Access & Audit', [
      ['Roles', (form.roles || []).join(', ')], ['Login Username', employee?.username],
      ['Last Modified By', employee?.last_modified_by],
      ['Last Updated', employee?.updated_at ? new Date(employee.updated_at).toLocaleString() : '']]],
  ];

  return (
    <Portal>
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-slate-900/50" onClick={onClose} />
      <form onSubmit={submit} noValidate className="relative h-full w-full max-w-3xl bg-slate-50 shadow-2xl flex flex-col">
        <div className="bg-[#0d2a44] text-white px-6 py-4 flex items-start justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-11 h-11 rounded-xl bg-[#f26522] flex items-center justify-center font-extrabold text-sm shrink-0">
              {(form.full_name || 'New').split(' ').map((p) => p[0]).join('').slice(0, 2).toUpperCase()}
            </div>
            <div className="min-w-0">
              <h3 className="font-bold text-lg truncate">{title || 'Employee'}</h3>
              <p className="text-xs text-slate-300 truncate">{sub}</p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {isView && canManage && <Button size="sm" icon={Pencil} onClick={onEdit}>Edit</Button>}
            <button type="button" onClick={onClose} className="p-1.5 rounded-md text-slate-300 hover:text-white hover:bg-white/10" aria-label="Close">
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {formError && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
              <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" /> <span>{formError}</span>
            </div>
          )}

          {isView ? (
            <>
              <div className="grid grid-cols-1 min-[400px]:grid-cols-2 sm:grid-cols-4 gap-3">
                {[
                  ['Status', form.status],
                  ['Hierarchy Level', `L${employee?.hierarchy_level ?? 0}`],
                  ['Direct Reports', employee?.direct_reports_count ?? 0],
                  ['Roles', (form.roles || []).length],
                ].map(([l, v]) => (
                  <div key={l} className="min-w-0 rounded-lg bg-white border border-slate-200 px-3 py-2">
                    <p className="text-[10px] font-bold text-slate-400 truncate" title={l}>{l}</p>
                    <p className={`text-sm font-bold truncate ${v === 'Inactive' ? 'text-rose-600' : v === 'Active' ? 'text-emerald-600' : 'text-[#0d2a44]'}`}>{v}</p>
                  </div>
                ))}
              </div>
              {viewSections.map(([Icon, t, rows]) => (
                <section key={t} className="rounded-xl border border-slate-200 bg-white">
                  <header className="flex items-center gap-2 px-4 py-2.5 border-b border-slate-100 bg-slate-50/70 rounded-t-xl">
                    <Icon className="w-4 h-4 text-[#f26522]" />
                    <h4 className="text-xs font-extrabold text-[#0d2a44]">{t}</h4>
                  </header>
                  <dl className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-3">
                    {rows.map(([l, v]) => <ReadRow key={l} label={l} value={v} />)}
                  </dl>
                </section>
              ))}
              {detail?.direct_reports?.length > 0 && (
                <section className="rounded-xl border border-slate-200 bg-white p-4">
                  <h4 className="text-xs font-extrabold text-[#0d2a44] mb-2">
                    Direct Reports ({detail.direct_reports.length})
                  </h4>
                  <div className="flex flex-wrap gap-2">
                    {detail.direct_reports.map((r) => (
                      <span key={r.id} className="text-xs rounded-full bg-slate-100 border border-slate-200 px-2.5 py-1">
                        <strong>{r.full_name}</strong> <span className="text-slate-500">· {r.employee_code} · {desigCode(r.designation_code) || '—'}</span>
                      </span>
                    ))}
                  </div>
                </section>
              )}
            </>
          ) : (
            <>
              <Section icon={IdCard} title="Identity & Contact">
                <Field label="Employee Code" name="employee_code" required error={errors.employee_code}
                  hint={isEdit ? 'Employee Code cannot be changed' : '3-20 chars: letters, digits, - _ /'}>
                  {inp('employee_code', { disabled: isEdit, placeholder: 'e.g. 1010934', maxLength: 20 })}
                </Field>
                <div className="grid grid-cols-[90px_minmax(0,1fr)] gap-2">
                  <Field label="Prefix" name="prefix" error={errors.prefix}>
                    {sel('prefix', (lookups?.prefixes || []).map((p) => ({ value: p, label: p })), '—')}
                  </Field>
                  <Field label="Full Name" name="full_name" required error={errors.full_name}>
                    {inp('full_name', { placeholder: 'e.g. Aarav Mehta', maxLength: 150 })}
                  </Field>
                </div>
                <Field label="Work Email" name="work_email" required error={errors.work_email} hint="Unique; also used as login identity">
                  {inp('work_email', { type: 'email', placeholder: 'name@genuspower.com' })}
                </Field>
                <Field label="Mobile Number" name="mobile_number" required error={errors.mobile_number} hint="10 digits, unique">
                  {inp('mobile_number', { inputMode: 'numeric', placeholder: '9XXXXXXXXX', maxLength: 14 })}
                </Field>
                <Field label="Date of Joining" name="date_of_joining" error={errors.date_of_joining}>
                  {inp('date_of_joining', { type: 'date', max: new Date().toISOString().slice(0, 10) })}
                </Field>
                <Field label="Date of Birth" name="date_of_birth" error={errors.date_of_birth}>
                  {inp('date_of_birth', { type: 'date', max: new Date().toISOString().slice(0, 10) })}
                </Field>
                <Field label="Gender" name="gender" error={errors.gender}>{pick('gender', 'gender', inp('gender'))}</Field>
                <Field label="Blood Group" name="blood_group" error={errors.blood_group}>{pick('blood_group', 'blood_group', inp('blood_group', { maxLength: 10 }))}</Field>
                <Field label="Nationality" name="nationality" error={errors.nationality}>{pick('nationality', 'nationality', inp('nationality'))}</Field>
              </Section>

              <Section icon={Building2} title="Organisation">
                <Field label="Company" name="company" required error={errors.company}>
                  {pick('company', 'company', <>{inp('company', { list: 'dl-company' })}{dl('dl-company', lookups?.distinct?.company)}</>)}
                </Field>
                <Field label="Business Unit" name="business_unit" error={errors.business_unit}>
                  {pick('business_unit', 'business_unit', <>{inp('business_unit', { list: 'dl-bu' })}{dl('dl-bu', lookups?.distinct?.business_unit)}</>)}
                </Field>
                <Field label="Department" name="department" required error={errors.department}>
                  {pick('department', 'department', <>{inp('department', { list: 'dl-dept' })}{dl('dl-dept', lookups?.distinct?.department)}</>)}
                </Field>
                <Field label="Sub Department" name="sub_department" error={errors.sub_department} hint={form.department ? `Under ${form.department}` : 'Pick the department first to narrow this list'}>
                  {pick('sub_department', 'sub_department', <>{inp('sub_department', { list: 'dl-subdept' })}{dl('dl-subdept', lookups?.distinct?.sub_department)}</>,
                    { under: form.department, parentKind: 'sub_department' })}
                </Field>
                <Field label="Job Role" name="job_role" error={errors.job_role} hint="Brings its system role (Master Data › Job Role)">
                  {pick('job_role', 'job_role', inp('job_role'))}
                </Field>
                <Field label="Designation" name="hr_designation" error={errors.hr_designation} hint="HR designation: Junior Engineer, Manager …">
                  {pick('hr_designation', 'designation', inp('hr_designation'))}
                </Field>
                <Field label="System Role" name="designation" required error={errors.designation} hint="Drives dashboards, KPIs and hierarchy level">
                  {sel('designation', (lookups?.designations || []).map((d) => ({ value: d.code, label: `${d.name} (${desigCode(d.code)}) · L${d.hierarchy_level}` })))}
                </Field>
                <Field label="Grade" name="grade" error={errors.grade}>{pick('grade', 'grade', inp('grade', { maxLength: 20, placeholder: 'e.g. CI01' }))}</Field>
                <Field label="Project" name="project" error={errors.project}>
                  {pick('project', 'project', <>{inp('project', { list: 'dl-project', placeholder: 'e.g. JCC-NORTH' })}{dl('dl-project', lookups?.distinct?.project)}</>)}
                </Field>
                <Field label="Employment Type" name="employment_type" error={errors.employment_type}>{pick('employment_type', 'employment_type', inp('employment_type'))}</Field>
                <Field label="Employment Status" name="employment_status" error={errors.employment_status}>{pick('employment_status', 'employment_status', inp('employment_status'))}</Field>
                <Field label="Job Description" name="job_description" error={errors.job_description} span={2} hint="What the person does (blank = the Job Role)">
                  {inp('job_description', { maxLength: 200 })}
                </Field>
              </Section>

              <Section icon={MapPin} title="Location">
                <Field label="State" name="state" required error={errors.state}>
                  {sel('state', (lookups?.states || []).map((s) => ({ value: s.name, label: s.name })))}
                </Field>
                <Field label="Country" name="country" error={errors.country}>{pick('country', 'country', inp('country'))}</Field>
                <Field label="Branch Name" name="branch_name" error={errors.branch_name}>{pick('branch_name', 'branch', inp('branch_name'))}</Field>
                <Field label="Sub Branch Name" name="sub_branch_name" error={errors.sub_branch_name}>
                  {pick('sub_branch_name', 'sub_branch', inp('sub_branch_name'), { under: form.branch_name, parentKind: 'sub_branch' })}
                </Field>
                <Field label="Region" name="region" error={errors.region}>
                  {pick('region', 'region', sel('region', (lookups?.regions || []).map((r) => ({ value: r, label: r })), '—'),
                    { under: form.sub_branch_name, parentKind: 'region' })}
                </Field>
                <Field label="Location" name="location" error={errors.location}>
                  {inp('location', { list: 'dl-loc' })}{dl('dl-loc', lookups?.distinct?.location)}
                </Field>
              </Section>

              <Section icon={GitBranch} title="Reporting Line">
                <Field label="Reporting Manager Code" name="reporting_manager_code" error={errors.reporting_manager_code}
                  hint={form.reporting_manager_code
                    ? (managerByCode[form.reporting_manager_code.toUpperCase()] ? 'Found in Employee Master — hierarchy will be linked' : 'Not in Employee Master — stored as reference only')
                    : 'Leave blank for top of hierarchy'}>
                  {inp('reporting_manager_code', { list: 'dl-mgr', placeholder: 'Employee Code' })}
                </Field>
                <Field label="Reporting Manager" name="reporting_manager" error={errors.reporting_manager}>{inp('reporting_manager')}</Field>
                <Field label="Functional Manager Code" name="functional_manager_code" error={errors.functional_manager_code}>
                  {inp('functional_manager_code', { list: 'dl-mgr', placeholder: 'Employee Code' })}
                </Field>
                <Field label="Functional Manager" name="functional_manager" error={errors.functional_manager}>{inp('functional_manager')}</Field>
                <datalist id="dl-mgr">
                  {(lookups?.managers || []).filter((m) => m.employee_code !== form.employee_code).map((m) => (
                    <option key={m.employee_code} value={m.employee_code}>{`${m.full_name} · ${desigCode(m.designation_code) || '—'}`}</option>
                  ))}
                </datalist>
              </Section>

              <Section icon={ShieldCheck} title="Access & Status">
                <Field label="Roles" name="roles" required error={errors.roles} span={2}
                  hint="CPM, CI, DI and other field designations normally use the User role">
                  <div className="flex flex-wrap gap-2">
                    {(lookups?.roles || []).map((r) => {
                      const on = form.roles.includes(r.code);
                      const locked = r.code === 'ADMIN' && !lookups?.can_grant_admin;
                      return (
                        <button key={r.code} type="button" disabled={locked}
                          title={locked ? 'Only an Administrator can grant this role' : r.description}
                          onClick={() => toggleRole(r.code)}
                          className={`px-3 py-1.5 rounded-full text-xs font-bold border transition ${on ? 'bg-[#0d2a44] text-white border-[#0d2a44]' : 'bg-white text-slate-600 border-slate-300 hover:border-[#f26522]'} ${locked ? 'opacity-40 cursor-not-allowed' : ''}`}>
                          {r.name}
                        </button>
                      );
                    })}
                  </div>
                </Field>
                <Field label="Status" name="status" error={errors.status}>
                  {sel('status', (lookups?.statuses || ['Active', 'Inactive']).map((s) => ({ value: s, label: s })), '—')}
                </Field>
                <Field label={isEdit ? 'Reset password' : 'Initial password'} name="password" error={errors.password}
                  hint={isEdit ? 'Leave blank to keep the current password' : 'Leave blank to use the default initial password'}>
                  {inp('password', { type: 'password', autoComplete: 'new-password', placeholder: '••••••••' })}
                </Field>
              </Section>
            </>
          )}
        </div>

        <div className="border-t border-slate-200 bg-white px-6 py-3 flex items-center justify-between">
          <p className="text-[11px] text-slate-400 flex items-center gap-1">
            {isView
              ? (employee?.reporting_manager_linked
                ? <><Link2 className="w-3.5 h-3.5" /> Hierarchy linked</>
                : <><Link2Off className="w-3.5 h-3.5" /> Not linked to a manager record</>)
              : <><span className="text-rose-500">*</span> Mandatory fields</>}
          </p>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={onClose}>{isView ? 'Close' : 'Cancel'}</Button>
            {!isView && <Button type="submit" icon={Save} loading={saving}>{isEdit ? 'Save changes' : 'Create employee'}</Button>}
          </div>
        </div>
      </form>
    </div>
    </Portal>
  );
}
