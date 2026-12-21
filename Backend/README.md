# FastAPI KPI & Access Control Platform

A production-oriented starter codebase for:

- Azure Blob Storage connection and file upload
- Microsoft SQL Server connection and health/test query
- Module-wise, state-wise, and hierarchy-wise access control
- Role-based KPI assignment and achievement tracking
- KPI, role, permission, authentication, middleware, and user management
- Customer, employee, KPI, role, site, state, target, and achievement tables
- Employee types: SI, CI, DI, and Technician
- Technician targets by day/week/year, frequency, polarity, and individual

## Architecture

```text
Client / Swagger UI
        |
        v
FastAPI API Layer (routers + schemas)
        |
        v
Authentication Middleware + JWT
        |
        v
RBAC / Scope Authorization
(module + state + hierarchy)
        |
        v
Service Layer
  |            |                |
  v            v                v
Repositories  Azure Blob       KPI Engine
  |
  v
SQLAlchemy Async ORM
  |
  v
Microsoft SQL Server
```

## Folder structure

```text
app/
  api/v1/endpoints/      # API routes by business domain
  core/                  # configuration, security, logging
  db/                    # database session, base, initialization
  middleware/            # request ID and timing middleware
  models/                # SQLAlchemy tables
  repositories/          # database access
  schemas/                # request/response DTOs
  services/               # business logic, Blob Storage, access control
  main.py                 # FastAPI app
scripts/                  # utility scripts
tests/                    # unit/API tests
```

## Prerequisites

- Python 3.11+
- SQL Server 2019+ or Azure SQL
- Microsoft ODBC Driver 18 for SQL Server
- Azure Storage account or Azurite

## Local setup

1. Copy environment file:

```bash
cp .env.example .env
```

2. Update `MSSQL_*`, `JWT_SECRET_KEY`, and Azure Blob values.

3. Start SQL Server and Azurite with Docker:

```bash
docker compose up -d
```

4. Create a virtual environment and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

5. Run migrations:

```bash
alembic upgrade head
```

6. Seed initial roles, permissions, admin user, states, and sites:

```bash
python scripts/seed.py
```

7. Start API:

```bash
uvicorn app.main:app --reload --port 8000
```

Open Swagger UI at `http://localhost:8000/docs`.

## Default seeded users

| Username | Password | Role | Designation |
|---|---|---|---|
| `admin` | value of `INITIAL_ADMIN_PASSWORD` | Admin | — |
| `hr.admin` | `HrAdmin@2026` | Functional Admin + User | HR |
| `kapil.kulhari` | `Kapil@2026` | User | CPM |
| `pankaj.pathak` / `sampat.ram` / `dhan.rajput` | `Pankaj@2026` / `Sampat@2026` / `Dhan@2026` | User | CI |
| `kpi.checker` | `Checker@2026` | Approver + User (KPI Library checker) | MIS |

Change them immediately outside local development.

## Roles vs designations

- **Designations** (`designation_master`: EH, CPM, CI, DI, SDI, TECHNICIAN, HR, MIS) describe the job. They drive
  dashboards/views (`designation_module`), KPI ownership (`kpi_designation`) and hierarchy level.
- **Roles** (`role_master`: ADMIN, FUNCTIONAL_ADMIN, LEADERSHIP, APPROVER, MANAGER, USER) describe access. They drive
  permissions (`role_permission`) and administration modules (`role_module`). CPM, CI, DI etc. normally hold the USER role.

## Employee Master (Administration)

Available to roles with `employee:read` / `employee:manage` / `employee:import` (Admin, Functional Admin; Leadership read-only).

- `GET /api/v1/employees` - search, filter, sort, paginate (+ summary counts)
- `GET|POST|PUT|DELETE /api/v1/employees/{id}` - CRUD with structural and business validation
- `PATCH /api/v1/employees/{id}/status` - activate / deactivate
- `GET /api/v1/employees/template` - styled Excel template with dropdowns and instructions
- `POST /api/v1/employees/import` - `.xlsx`/`.csv` import; `commit=false` validates only, `commit=true` imports valid rows
- `GET /api/v1/employees/export`, `GET /api/v1/employees/imports`, `GET /api/v1/employees/lookups`

Key rules: unique Employee Code / work email / mobile; designation, state and roles must exist in master data;
no self-reporting or reporting cycles; only Admins can grant or modify the ADMIN role and at least one active Admin
must remain; employees with active reportees cannot be deactivated; employees with linked records cannot be deleted.

## API summary

- `GET /health/live` - process health
- `GET /health/ready` - SQL connectivity (`SELECT 1`)
- `POST /api/v1/auth/login` - issue JWT
- `POST /api/v1/blobs/upload` - upload file to Azure Blob
- `POST /api/v1/users` - create employee/user
- `GET /api/v1/users` - filtered employee list
- `POST /api/v1/roles` - create role
- `POST /api/v1/permissions` - create permission
- `POST /api/v1/kpis` - create KPI
- `POST /api/v1/kpis/assignments` - assign KPI target
- `POST /api/v1/kpis/achievements` - record achievement
- `GET /api/v1/kpis/dashboard/{employee_id}` - KPI dashboard

## Action Tracker (Workspace)

Available to every role (`action:read`, `action:create`, `action:update`); `action:manage` (Admin, Leadership) adds
visibility of all tasks, setting a non-To-Do status at creation, and running follow-ups.

- `GET /api/v1/action-tracker/lookups` · `GET /tasks` (grouped by To Do / In Progress / Submitted / Delayed / Completed / Cancelled) · `GET /report`
- `POST /tasks` (idempotent via `request_key`, `parent_id` for sub-tasks) · `GET|PUT /tasks/{id}` · `PATCH /tasks/{id}/status`
- `POST /tasks/{id}/archive|restore` · `GET|POST /tasks/{id}/messages?channel=COMMENT|CHAT`
- `POST /attachments` (pdf, docx, xlsx, pptx, png, jpg; 20 MB; 10 per task) · `GET /attachments/{id}/download` · `DELETE /attachments/{id}`
- `POST /follow-ups/run` — also runs hourly in the API (`ACTION_FOLLOW_UP_SCHEDULER`); emails via SendGrid when `SENDGRID_API_KEY` is set

Visibility: creator, accountable, responsible, co-owners and their reporting managers. Assignees move work
(To Do → In Progress → Submitted); the creator, accountable owner or `action:manage` completes, cancels or reopens.
"Delayed" is derived when an open task passes its target date. Attachments use Azure Blob when configured,
otherwise the local `storage/` folder.

## Authorization model

A JWT carries the user identity, while current role/permission/scope mappings are loaded from SQL Server for every protected request. This prevents stale permissions after role changes.

A user is allowed only when all relevant checks pass:

1. Permission: e.g. `kpi:read`, `kpi:manage`, `user:manage`.
2. Module: role scope contains the requested module or `*`.
3. State: role scope contains the requested state or `*`.
4. Hierarchy: own record, direct/indirect report, or unrestricted level.

## KPI calculation

KPIs managed in the **KPI Library** are calculated by the engine (`app/management/kpi_library/engine.py`):

`source table → Data API (filters, group-by, SUM/AVG/MIN/MAX/COUNT/LAST + derived formulas, bucketed by month)
→ KPI operands → plan / actual formulas (safe AST evaluator) → missing-data & zero-denominator rules, precision, rounding
→ GPS achievement (polarity type, LL/UL, floor/cap) → kpi_target / kpi_achievement (source KPI_ENGINE) + kl_calc_result`.

- Roll-up KPIs (e.g. GEN_001 = Σ CI GEN_001.x) aggregate child KPI results (SUM / AVERAGE / RATIO_OF_SUMS).
- The version effective in each month is used; locked months (`kl_period_lock`) are never rewritten.
- A missing actual is never written as zero: the result is flagged NO_RESULT and the scorecard falls back.
- The engine runs on publication, on `POST /api/v1/kpi-library/recalculate`, hourly for scheduled versions, and in `scripts/seed.py`.

## KPI Library & Data APIs (Administration)

Permissions: `kpi_library:read | manage (maker) | approve (checker) | export | request_change`, `data_api:read | manage`.
Functional Admin = maker, Approver / Leadership = checker, users = read-only scoped to their own / team KPIs + change requests.

- `GET|POST /api/v1/data-apis`, `PUT /data-apis/{code}`, `PATCH /data-apis/{code}/active`, `POST /data-apis/preview`
- `GET /api/v1/data-apis/{code}/data?start=YYYY-MM&end=YYYY-MM&group=` — the API itself (used by KPI formulas)
- `GET /api/v1/kpi-library/kpis` (search, status/category/frequency filters, paging) · `GET /kpis/export` · `GET /kpis/{code}`
- `POST /kpis` (Draft v1) · `PUT|DELETE /versions/{id}` · `POST /kpis/{code}/revisions` · `GET /kpis/{code}/compare?a=&b=`
- `POST|PUT|DELETE /versions/{id}/tests`, `POST /versions/{id}/tests/run`, `GET /versions/{id}/preview` (dry run), `GET /versions/{id}/impact`
- `POST /versions/{id}/submit` → `POST /versions/{id}/decision` (APPROVE / RETURN / REJECT; self-approval blocked and audited)
- `POST /versions/{id}/publish` (retry) · `POST /kpis/{code}/lifecycle` + `/versions/{id}/lifecycle-decision` (suspend / retire)
- `GET /upload/template` · `POST /upload` (structural + business validation, Create / Revise / No Change) · `GET /upload/{id}/errors` · `POST /upload/{id}/stage`
- `GET|POST /kpis/{code}/change-requests`, `PATCH /change-requests/{id}` · `GET|POST /locks` · `POST /kpis/{code}/recalculate`

Lifecycle: Draft → Submitted → Returned | Rejected | Approved (Scheduled until the effective date) → Published →
Superseded by a revision | Suspended | Retired. Published versions are immutable and never deleted.

## KPI Access Master (Administration) & Team KPI Access (managers)

Effective KPI access (`app/services/kpi_access.py`), enforced on `/analytics/scorecard`, `/analytics/kpi-monthly`,
`/analytics/catalog|series|overview`, `/kpis/hierarchy`, `/kpis/dashboard/{id}` and the KPI Library list:

- **KPIs a person sees** = KPIs of their designation (`kpi_designation`, ticked by Admin)
  + KPIs shared with them (`kpi_user_access` GRANT) − KPIs hidden for them (REVOKE).
  Shared KPIs appear under "Shared with me" on the scorecard with the grantor's data and are not scored.
- **Whose data they see** = themselves + team per `kpi_team_view_grant` override, else the designation default
  (`kpi_designation_team_view`: EH/CPM = whole team below, CI/DI = direct reports, others = own only).
- Admin / Leadership roles see everything. `kpi_access:manage` lets a role administer access but not see KPI data.
  Circle copies (`GEN_001.1/.2/.3`) are ticked together per designation; each person gets only their own circle's copy.
  Designation dashboards are hidden from people who cannot see any KPI.

Permissions: `kpi_access:manage` (Admin, Functional Admin — designation matrix, defaults, anyone's overrides) and
`kpi_access:delegate` (every role — only for people in the user's own reporting tree, and only KPIs the manager can see).
The "Team KPI Access" menu appears only for users with direct reports.

- `GET /api/v1/kpi-access/lookups` · `PUT /kpi-access/designations` `{changes:[{designation,kpi_id,granted}]}` · `PUT /kpi-access/team-defaults`
- `GET /kpi-access/people` · `GET /kpi-access/people/{id}` · `POST /kpi-access/people/{id}/kpis` `{kpi_id, mode: GRANT|REVOKE|CLEAR}`
- `PUT /kpi-access/people/{id}/team-view` `{scope: DEFAULT|NONE|DIRECT|SUBTREE}` · `GET /kpi-access/audit`

## Module Access Master (Admin only)

Decides which modules each access role (Functional Admin, Leadership, Approver, Manager, User) sees and what it may do
there: View / Create / Edit / Delete / Approve / Import / Export / Manage all (+ "Change request" in the KPI Library).
Each capability maps onto the API permissions that already guard the endpoints (`app/management/module_access/service.py`,
`CAPS`), so the server enforces it; View also adds / removes the `role_module` row (menu entry). Capabilities that share
one permission (e.g. Employee Master Create / Edit / Delete = `employee:manage`) switch together.

- Admin is locked to full access; the module itself needs `role:manage` (Admin only).
- Dashboards (designation modules) are listed with View only; their data still follows KPI access.
- Changes are audited in `module_access_audit`. Once any change exists, `scripts/seed.py` keeps the admin's choices
  for these permissions / modules instead of resetting them to the defaults.
- Frontend: the address bar follows the open page (`?view=<view>`); opening a view the user may not see (typed URL,
  back / forward, stale link) shows a 404 page. Users pick up new access when they return to the tab or sign in again.
- `GET /api/v1/module-access` · `PUT /module-access/roles/{role}` `{modules:{<module>:[caps]}}` · `GET /module-access/audit`

### Legacy formula (KPIs outside the library)

- Positive polarity: achievement percentage = actual / target * 100
- Negative polarity: achievement percentage = target / actual * 100
- Zero actual for negative polarity is treated as 100% when target is non-negative.

## Production notes

- Put secrets in Azure Key Vault, not `.env`.
- Prefer managed identity and `DefaultAzureCredential` for Blob Storage.
- Use HTTPS, short-lived access tokens, refresh-token rotation, and secret rotation.
- Add Redis-backed token revocation if immediate logout is mandatory.
- Run Alembic migrations through the deployment pipeline.
- Configure SQL connection pool and API worker count from load-test evidence.
- Add OpenTelemetry/Application Insights and structured log shipping.


## Azure Key Vault setup

The Key Vault implementation is located at `app/services/key_vault.py`, while
protected diagnostic API routes are under `app/api/v1/endpoints/key_vault.py`.

1. Set `AZURE_KEY_VAULT_URL` in `.env`.
2. For local development, run `az login`. `DefaultAzureCredential` will use the Azure CLI identity.
3. In Azure App Service, Functions, Container Apps, VM, or AKS, enable a managed identity.
4. Assign the identity the **Key Vault Secrets User** RBAC role on the vault for secret reads.
5. Test using `python scripts/test_key_vault.py` or `GET /api/v1/key-vault/connectivity`.

The API intentionally never returns secret values. Application services should call
`await KeyVaultService().get_secret_value(name)` internally. Secret values must not
be written to logs, API responses, source control, or exception messages.


## SendGrid notification setup

The SendGrid adapter is in `app/services/sendgrid_email.py`. For Azure deployment,
store the API key in Key Vault under `sendgrid-api-key`, set
`AKV_SENDGRID_API_KEY_SECRET_NAME`, and configure a verified sender in
`SENDGRID_FROM_EMAIL`. The protected APIs are:

- `GET /api/v1/notifications/email/connectivity`
- `POST /api/v1/notifications/email/send`

Management modules are isolated under `app/management`, and each is consumed by a
corresponding API adapter under `app/api/v1/endpoints`.
