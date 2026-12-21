"""Workflow diagram generator (diagram-as-code).

Builds the complete functional workflow of the platform from its sources of truth and renders
Mermaid diagrams + a browsable HTML page, so diagrams never drift from the code.

Algorithm
---------
1. HARVEST   Collect facts from the real artefacts:
               - FastAPI routes + the permission each route requires (from the `require()` closure)
               - SQLAlchemy metadata (tables, foreign keys)
               - Static analysis of endpoints/services -> tables they read/write
               - KPI loader (scripts/load_kpi_data.py): source file/sheet -> source table -> KPI code
               - Analytics metric catalogue: source table -> metric -> KPI code
               - Live RBAC config from the DB (roles, permissions, designations, modules); seed fallback
               - React: api.js (client fn -> HTTP route), components (component -> client fn), App views
               - Infra manifest (Azure resources; not derivable from code)
2. MODEL     Typed directed graph G = (V, E). Node kinds: source, table, metric, kpi, service, endpoint,
             permission, role, designation, module, apifn, component, view, infra.
3. VALIDATE  Consistency rules (frontend calls with no route, permissions no role grants, views with
             no component, unused endpoints, untouched tables, designations without dashboards).
4. LAYER     Longest-path layering (Kahn's topological sort) assigns each node a column so every
             edge points left->right; nodes on cycles are pinned to their kind's default lane.
             A 2-hop transitive reduction removes shortcut edges so each view shows the true path.
5. PROJECT   Slice G into views: infra, KPI lineage, admin flow, RBAC/navigation, ER model, catalogue.
6. RENDER    Mermaid (flowchart / erDiagram) -> docs/generated/workflow.md, workflow.html, graph.json.

Usage (from Backend/):  .venv\\Scripts\\python scripts\\generate_workflow_diagram.py
"""
import argparse
import inspect
import json
import re
import sys
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from fastapi.routing import APIRoute  # noqa: E402

from app.db.base import Base  # noqa: E402
import app.models  # noqa: E402,F401
from app.models import entities, kpi_data  # noqa: E402

KIND_LANE = {'source': 0, 'infra': 0, 'table': 1, 'metric': 2, 'kpi': 2, 'service': 3, 'permission': 3,
             'endpoint': 4, 'role': 4, 'designation': 4, 'apifn': 5, 'module': 5, 'component': 6, 'view': 7}
KIND_STYLE = {
    'source': 'fill:#fef3c7,stroke:#d97706', 'table': 'fill:#e0f2fe,stroke:#0369a1',
    'metric': 'fill:#ede9fe,stroke:#7c3aed', 'kpi': 'fill:#fce7f3,stroke:#be185d',
    'service': 'fill:#dcfce7,stroke:#15803d', 'endpoint': 'fill:#ffedd5,stroke:#c2410c',
    'permission': 'fill:#f1f5f9,stroke:#475569', 'role': 'fill:#0d2a44,stroke:#0d2a44,color:#fff',
    'designation': 'fill:#195584,stroke:#195584,color:#fff', 'module': 'fill:#fff7ed,stroke:#f26522',
    'apifn': 'fill:#f8fafc,stroke:#94a3b8', 'component': 'fill:#ecfeff,stroke:#0e7490',
    'view': 'fill:#f26522,stroke:#f26522,color:#fff', 'infra': 'fill:#eff6ff,stroke:#1d4ed8',
}

# Azure deployment manifest (infrastructure is not derivable from application code).
INFRA = [
    ('users', 'Users (Browser)', []),
    ('afd', 'Azure Front Door + WAF', ['users']),
    ('swa', 'Azure Static Web Apps (React SPA)', ['afd']),
    ('api', 'Azure Container Apps (FastAPI)', ['afd']),
    ('job', 'Container Apps Job (KPI ingestion)', []),
    ('entra', 'Microsoft Entra ID / AD', ['api']),
    ('sql', 'Azure SQL / SQL MI (genus_tool)', ['api', 'job']),
    ('redis', 'Azure Cache for Redis', ['api']),
    ('blob', 'Azure Blob Storage', ['api', 'job']),
    ('kv', 'Azure Key Vault', ['api', 'job']),
    ('appi', 'Application Insights + Log Analytics', ['api', 'job', 'swa']),
    ('sendgrid', 'SendGrid (email)', ['api']),
]


def nid(kind, key):
    return f'{kind}_' + re.sub(r'[^A-Za-z0-9]', '_', str(key))


def esc(s):
    return str(s).replace('"', '#quot;').replace('<', '#lt;').replace('>', '#gt;')


class Graph:
    def __init__(self):
        self.nodes: dict[str, dict] = {}
        self.edges: set[tuple[str, str, str]] = set()

    def node(self, kind, key, label=None, **attrs):
        i = nid(kind, key)
        if i not in self.nodes:
            self.nodes[i] = dict(id=i, kind=kind, key=str(key), label=label or str(key), **attrs)
        else:
            self.nodes[i].update({k: v for k, v in attrs.items() if v is not None})
        return i

    def edge(self, a, b, label=''):
        if a in self.nodes and b in self.nodes and a != b:
            self.edges.add((a, b, label))

    def out(self, i):
        return [(b, l) for a, b, l in self.edges if a == i]

    def inn(self, i):
        return [(a, l) for a, b, l in self.edges if b == i]


# ------------------------------------------------------------------ 1. HARVEST
MODEL_TABLE = {}
for mod in (entities, kpi_data):
    for name, obj in vars(mod).items():
        if inspect.isclass(obj) and getattr(obj, '__tablename__', None):
            MODEL_TABLE[name] = obj.__tablename__
MODEL_RE = re.compile(r'\b(' + '|'.join(sorted(MODEL_TABLE, key=len, reverse=True)) + r')\b')
WRITE_RE = re.compile(r'\b(db|self\.db)\.(add|add_all|delete)\b|\bdelete\(|\.commit\(\)')


STRIP_RE = re.compile(r'(?s)""".*?"""|\'\'\'.*?\'\'\'|\'[^\'\n]*\'|"[^"\n]*"|#[^\n]*')


def tables_in(src: str) -> set[str]:
    """Tables referenced by ORM model names in code (string literals/comments ignored)."""
    return {MODEL_TABLE[m] for m in MODEL_RE.findall(STRIP_RE.sub('', src))}


def iter_routes(routes, prefix=''):
    """Yield (full_path, APIRoute); supports FastAPI's lazily included routers (>=0.16x) and classic flattening."""
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif hasattr(r, 'include_context'):
            ctx = r.include_context
            yield from iter_routes(ctx.included_router.routes, prefix + (ctx.prefix or ''))
        elif hasattr(r, 'original_router'):
            yield from iter_routes(r.original_router.routes, prefix)


def harvest_backend(g: Graph):
    from app.main import app
    services = {}
    for path in (ROOT / 'app' / 'management').glob('*/service.py'):
        modname = f'app.management.{path.parent.name}.service'
        mod = __import__(modname, fromlist=['*'])
        src = path.read_text(encoding='utf-8')
        for cname, cls in vars(mod).items():
            if inspect.isclass(cls) and cname.endswith('Service') and cls.__module__ == modname:
                services[cname] = (src, f'management/{path.parent.name}')
    for path in (ROOT / 'app' / 'services').glob('*.py'):
        if path.stem not in ('__init__', 'access_control'):
            services[path.stem] = (path.read_text(encoding='utf-8'), 'services')
    for sname, (src, pkg) in services.items():
        s = g.node('service', sname, f'{sname}', pkg=pkg)
        writes = bool(WRITE_RE.search(src))
        for t in tables_in(src):
            g.node('table', t)
            g.edge(nid('table', t), s, 'read/write' if writes else 'read')

    for full_path, route in iter_routes(app.routes):
        method = sorted(route.methods - {'HEAD', 'OPTIONS'})[0]
        perm, authed = None, False
        stack = list(route.dependant.dependencies)
        while stack:
            d = stack.pop()
            stack.extend(d.dependencies)
            if d.call is None:
                continue
            try:
                nl = inspect.getclosurevars(d.call).nonlocals
            except TypeError:
                nl = {}
            if 'permission' in nl:
                perm = nl['permission']
            if getattr(d.call, '__name__', '') in ('current_principal', 'dependency'):
                authed = True
        key = f'{method} {full_path}'
        e = g.node('endpoint', key, key, method=method, path=full_path, tag=(route.tags or ['-'])[0],
                   permission=perm or ('authenticated' if authed else 'public'), handler=route.endpoint.__name__)
        if perm:
            g.edge(g.node('permission', perm), e, 'guards')
        fn = route.endpoint
        mod = sys.modules[fn.__module__]
        src = inspect.getsource(fn)
        # follow same-module helpers (e.g. _svc()) one level deep
        for helper in re.findall(r'\b(_\w+)\(', src):
            h = getattr(mod, helper, None)
            if inspect.isfunction(h):
                src += inspect.getsource(h)
        used = set(re.findall(r'\b(\w+Service)\(', src)) | set(re.findall(r'\b(analytics|scorecard|blob|key_vault|sendgrid_email|kpi)\.', src))
        for s in used:
            if nid('service', s) in g.nodes:
                g.edge(nid('service', s), e, 'serves')
        for t in tables_in(src):
            g.node('table', t)
            g.edge(nid('table', t), e, 'direct query')
    return app


def harvest_kpi_pipeline(g: Graph):
    """scripts/load_kpi_data.py: source workbook/sheet -> parser -> source table -> KPI codes."""
    src = (ROOT / 'scripts' / 'load_kpi_data.py').read_text(encoding='utf-8')
    funcs = dict(re.findall(r'\ndef (parse_\w+)\(\):\n(.*?)(?=\n(?:def |async def |# -))', src, re.S))
    parser_sources = {p: re.findall(r"rows_of\('([^']+)', '([^']+)'\)", body) for p, body in funcs.items()}
    var_parser = {}
    for lhs, rhs in re.findall(r'^\s*([\w, ]+?)\s*=\s*((?:parse_\w+\(\)(?:,\s*)?)+)\s*$', src, re.M):
        vars_, parsers = [v.strip() for v in lhs.split(',')], re.findall(r'(parse_\w+)\(\)', rhs)
        for i, v in enumerate(vars_):
            # one parser returning several datasets -> remember the output position to pair it with its sheet
            var_parser[v] = (parsers[i], None) if len(parsers) == len(vars_) else (parsers[0], i)
    var_table = {v: MODEL_TABLE[m] for m, v in re.findall(r'\((\w+), (\w+)\)', src) if m in MODEL_TABLE and v in var_parser}

    for var, table in var_table.items():
        t = g.node('table', table, layer='source data')
        parser, pos = var_parser[var]
        sheets = parser_sources.get(parser, [])
        if pos is not None and len(sheets) > pos:
            sheets = [sheets[pos]]
        for wb, sheet in sheets:
            s = g.node('source', f'{wb}::{sheet}', f'{wb} / {sheet}')
            g.edge(s, t, parser)
    # KPI codes produced per dataset: track the loop variable feeding each put('GEN_xxx')
    current = None
    load_body = src[src.index('async def load('):]
    for line in load_body.splitlines():
        m = re.match(r'\s*for .+ in (\w+)(?:\.items\(\))?:', line)
        if m:
            current = m.group(1) if m.group(1) in var_table else current  # derived aggregates inherit the last dataset
        for code in re.findall(r"put\(f?'(GEN_\d+[ab]?)(\{sfx\})?'", line):
            if current:
                label = code[0] + ('.n (per CI)' if code[1] else '')
                k = g.node('kpi', label, label)
                g.edge(nid('table', var_table[current]), k, 'derive')
                for t in ('kpi_target', 'kpi_achievement'):
                    g.node('table', t)
                    g.edge(k, nid('table', t), 'load')
    for t in ('kpi_master', 'kpi_designation'):
        g.node('table', t)
    for s in {f'KPI library Demo.xlsx::KPI Library'}:
        g.node('source', s, 'KPI library Demo.xlsx / KPI Library')
        g.edge(nid('source', s), nid('table', 'kpi_master'), 'parse_library')
        g.edge(nid('source', s), nid('table', 'kpi_designation'), 'scope CPM/CI')


def harvest_metrics(g: Graph):
    from app.services import analytics
    for key, m in analytics.METRICS.items():
        mt = g.node('metric', key, f"{m['name']} ({m['kpi_code'] or 'n/a'})", grain=m['native'])
        for t in tables_in(inspect.getsource(m['load'])):
            g.node('table', t)
            g.edge(nid('table', t), mt, f"agg {','.join(sorted(set(m['agg'].values())))}")
        g.edge(mt, nid('service', 'analytics'), 'METRICS')


def harvest_rbac(g: Graph):
    rows = None
    try:
        from sqlalchemy import create_engine, text
        from app.core.config import settings
        eng = create_engine(settings.sync_database_url)
        with eng.connect() as c:
            q = lambda sql: [tuple(r) for r in c.execute(text(sql)).all()]  # noqa: E731
            rows = dict(
                roles=q('select code, name from role_master where is_active=1 order by rank'),
                role_perm=q('select r.code, p.code from role_permission rp join role_master r on r.id=rp.role_id '
                            'join permission_master p on p.id=rp.permission_id'),
                desigs=q('select code, name, hierarchy_level from designation_master where is_active=1 order by sort_order'),
                modules=q('select code, name, category, view_code from module_master where is_active=1 order by sort_order'),
                role_mod=q('select r.code, m.code from role_module rm join role_master r on r.id=rm.role_id '
                           'join module_master m on m.id=rm.module_id'),
                desig_mod=q('select d.code, m.code from designation_module dm join designation_master d '
                            'on d.id=dm.designation_id join module_master m on m.id=dm.module_id'),
                source='database')
        eng.dispose()
    except Exception as ex:  # fall back to the seed definitions
        import seed
        print(f'  RBAC: database unavailable ({type(ex).__name__}); using scripts/seed.py definitions')
        perms = [p[0] for p in seed.PERMS]
        rows = dict(
            roles=[(r[0], r[1]) for r in seed.ROLES_DEF],
            role_perm=[(r[0], p) for r in seed.ROLES_DEF for p in (perms if r[4] == ['*'] else r[4])],
            desigs=[(d[0], d[1], d[4]) for d in seed.DESIGNATIONS_DEF],
            modules=[(m[0], m[1], m[2], m[3]) for m in seed.MODULES_DEF],
            role_mod=[(r, m) for r, ms in seed.ROLE_MODULE_MAP.items() for m in ms],
            desig_mod=[(d, m) for d, ms in seed.DESIGNATION_MODULE_MAP.items() for m in ms],
            source='seed')
    for code, name in rows['roles']:
        g.node('role', code, name)
    for r, p in rows['role_perm']:
        g.edge(nid('role', r), g.node('permission', p), 'grants')
    for code, name, lvl in rows['desigs']:
        g.node('designation', code, f'{code} · {name} (L{lvl})')
    for code, name, cat, view in rows['modules']:
        g.node('module', code, name, category=cat, view=view)
        if view:
            g.edge(nid('module', code), g.node('view', view, f'view: {view}'), 'opens')
    for r, m in rows['role_mod']:
        g.edge(nid('role', r), nid('module', m), 'menu')
    for d, m in rows['desig_mod']:
        g.edge(nid('designation', d), nid('module', m), 'menu')
    return rows['source']


def harvest_frontend(g: Graph, src_dir: Path):
    api_src = (src_dir / 'services' / 'api.js').read_text(encoding='utf-8')
    prefix, current, fns = '', None, {}
    for line in api_src.splitlines():
        if re.match(r'^\s{2}(\w+):\s*\{\s*$', line):
            prefix = re.match(r'^\s{2}(\w+):', line).group(1) + '.'
            continue
        if prefix and re.match(r'^\s{2}\},?\s*$', line):
            prefix = ''
            continue
        m = re.match(r'^\s*(\w+):\s*(async\s*)?\(', line)
        if m:
            current = prefix + m.group(1)
        for path in re.findall(r"(?:fetch|downloadFile)\(`?(?:\$\{BASE_URL\})?(/(?:api/v1|health)[^`'\"?]*)", line) + \
                re.findall(r"downloadFile\('(/api/v1[^'?]*)", line):
            if current:
                path = re.sub(r'(?<=[^/])\$\{[^}]+\}$', '', path)  # trailing `${q}` is a query string, not a segment
                fns.setdefault(current, dict(path=re.sub(r'\$\{[^}]+\}', '{p}', path.rstrip('/')), method='GET'))
        mm = re.search(r"method:\s*'(\w+)'", line)
        if mm and current in fns:
            fns[current]['method'] = mm.group(1)

    endpoints = {n['id']: n for n in g.nodes.values() if n['kind'] == 'endpoint'}

    def match(fn):
        pat = re.sub(r'\\\{p\\\}', '[^/]+', re.escape(fn['path']))
        cands = [e for e in endpoints.values() if e['method'] == fn['method']
                 and re.fullmatch(re.sub(r'\{[^}]+\}', '[^/]+', e['path']), fn['path'].replace('{p}', 'x'))]
        if not cands:
            cands = [e for e in endpoints.values() if e['method'] == fn['method'] and re.fullmatch(pat, e['path'])]
        return cands[0]['id'] if cands else None

    unmatched = []
    for name, fn in fns.items():
        a = g.node('apifn', name, f'api.{name}()', method=fn['method'], path=fn['path'])
        ep = match(fn)
        if ep:
            g.edge(ep, a, 'HTTP')
        else:
            unmatched.append(f"{fn['method']} {fn['path']} (api.{name})")

    comps = {}
    for f in (src_dir / 'components').rglob('*.jsx'):
        comps[f.stem] = f.read_text(encoding='utf-8')
    comps['App'] = (src_dir / 'App.jsx').read_text(encoding='utf-8')
    for name, src in comps.items():
        if name != 'App':
            g.node('component', name)
        for call in set(re.findall(r'\bapi\.((?:employees\.)?\w+)\(', src)):
            if nid('apifn', call) in g.nodes and name != 'App':
                g.edge(nid('apifn', call), nid('component', name), 'calls')
    for name, src in comps.items():
        for child in set(re.findall(r'<([A-Z]\w+)[\s/>]', src)):
            if child in comps and child != name and name != 'App':
                g.edge(nid('component', child), nid('component', name), 'nested in')
    for view, comp in re.findall(r"currentView === '(\w+)' && [^<]*<(\w+)", comps['App'], re.S):
        v = g.node('view', view, f'view: {view}')
        if nid('component', comp) in g.nodes:
            g.edge(nid('component', comp), v, 'renders')
    return unmatched


def harvest_infra(g: Graph):
    for key, label, deps in INFRA:
        g.node('infra', key, label)
    for key, _, deps in INFRA:
        for d in deps:
            g.edge(nid('infra', d), nid('infra', key))


# ------------------------------------------------------------------ 3. VALIDATE
def validate(g: Graph, unmatched):
    issues = []
    for u in unmatched:
        issues.append(('error', f'Frontend calls a route that does not exist: {u}'))
    for n in g.nodes.values():
        if n['kind'] == 'permission' and not any(g.nodes[a]['kind'] == 'role' for a, _ in g.inn(n['id'])):
            if any(g.nodes[b]['kind'] == 'endpoint' for b, _ in g.out(n['id'])):
                issues.append(('error', f"Permission '{n['key']}' guards endpoints but no role grants it"))
        if n['kind'] == 'view' and not any(g.nodes[a]['kind'] == 'component' for a, _ in g.inn(n['id'])):
            issues.append(('warning', f"View '{n['key']}' is referenced by a module but not rendered in App.jsx"))
        if n['kind'] == 'designation' and not g.out(n['id']):
            issues.append(('warning', f"Designation {n['key']} has no dashboard modules"))
        if n['kind'] == 'endpoint' and not any(g.nodes[b]['kind'] == 'apifn' for b, _ in g.out(n['id'])):
            issues.append(('info', f"Endpoint not used by the React app: {n['key']} (Swagger/integration only)"))
        if n['kind'] == 'table' and not g.out(n['id']) and not g.inn(n['id']):
            issues.append(('info', f"Table '{n['key']}' is not read by any service/endpoint"))
    return issues


# ------------------------------------------------------------------ 4. LAYER
def layer(g: Graph, ids: set[str]) -> dict[str, int]:
    """Longest-path layering via Kahn's algorithm on the subgraph; cycle members fall back to kind lanes."""
    edges = [(a, b) for a, b, _ in g.edges if a in ids and b in ids]
    indeg, adj = defaultdict(int), defaultdict(list)
    for a, b in edges:
        adj[a].append(b)
        indeg[b] += 1
    rank = {i: KIND_LANE[g.nodes[i]['kind']] for i in ids}
    q = deque(i for i in ids if indeg[i] == 0)
    seen = set()
    while q:
        a = q.popleft()
        seen.add(a)
        for b in adj[a]:
            rank[b] = max(rank[b], rank[a] + 1)
            indeg[b] -= 1
            if indeg[b] == 0:
                q.append(b)
    return rank


# ------------------------------------------------------------------ 5/6. PROJECT + RENDER
def reduce_edges(g: Graph, ids: set[str]):
    """Transitive reduction (2-hop): drop a->b when a->x->b exists, so diagrams show the real path only."""
    sub = {(a, b): l for a, b, l in g.edges if a in ids and b in ids}
    succ = defaultdict(set)
    for a, b in sub:
        succ[a].add(b)
    return sorted((a, b, l) for (a, b), l in sub.items() if not any(b in succ[x] for x in succ[a] if x != b))


def flowchart(g: Graph, ids: set[str], direction='LR', group_by_layer=True, title=None):
    ids = {i for i in ids if i in g.nodes}
    rank = layer(g, ids)
    lines = [f'flowchart {direction}']
    by_rank = defaultdict(list)
    for i in ids:
        by_rank[rank[i]].append(i)
    shape = {'table': ('[(', ')]'), 'source': ('[/', '/]'), 'endpoint': ('[', ']'), 'role': ('([', '])'),
             'designation': ('([', '])'), 'view': ('[[', ']]'), 'kpi': ('{{', '}}'), 'metric': ('{{', '}}')}
    for r in sorted(by_rank):
        if group_by_layer:
            lines.append(f'  subgraph L{r}[" "]')
            lines.append('    direction TB')
        for i in sorted(by_rank[r], key=lambda x: g.nodes[x]['label']):
            n = g.nodes[i]
            o, c = shape.get(n['kind'], ('[', ']'))
            lines.append(f'    {i}{o}"{esc(n["label"])}"{c}')
        if group_by_layer:
            lines.append('  end')
    for a, b, l in reduce_edges(g, ids):
        lines.append(f'  {a} -->|{esc(l)}| {b}' if l else f'  {a} --> {b}')
    for kind, style in KIND_STYLE.items():
        members = [i for i in ids if g.nodes[i]['kind'] == kind]
        if members:
            lines.append(f'  classDef {kind} {style}')
            lines.append(f'  class {",".join(sorted(members))} {kind}')
    if group_by_layer:
        lines += [f'  style L{r} fill:none,stroke:none' for r in sorted(by_rank)]
    return '\n'.join(lines)


def reach(g: Graph, start: set[str], forward=True, kinds=None, stop_kinds=()):
    seen, q = set(start), deque(start)
    while q:
        a = q.popleft()
        if g.nodes[a]['kind'] in stop_kinds and a not in start:
            continue
        nxt = [b for b, _ in g.out(a)] if forward else [b for b, _ in g.inn(a)]
        for b in nxt:
            if b not in seen and (kinds is None or g.nodes[b]['kind'] in kinds):
                seen.add(b)
                q.append(b)
    return seen


def er_diagram(tables: list[str]):
    lines = ['erDiagram']
    for t in tables:
        tbl = Base.metadata.tables[t]
        cols = [c for c in tbl.columns if c.primary_key or c.foreign_keys or c.name in ('code', 'employee_code', 'name', 'full_name')]
        lines.append(f'  {t} {{')
        for c in cols:
            tag = 'PK' if c.primary_key else 'FK' if c.foreign_keys else ''
            lines.append(f'    {re.sub(r"[^A-Za-z0-9]", "_", str(c.type).split("(")[0]).lower() or "col"} {c.name} {tag}'.rstrip())
        lines.append('  }')
    for t in tables:
        for fk in Base.metadata.tables[t].foreign_keys:
            ref = fk.column.table.name
            if ref in tables:
                lines.append(f'  {ref} ||--o{{ {t} : "{fk.parent.name}"')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--frontend', default=str(ROOT.parent / 'Frontend' / 'src'))
    ap.add_argument('--out', default=str(ROOT.parent / 'docs' / 'generated'))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    g = Graph()
    print('1. Harvesting facts ...')
    harvest_backend(g)
    harvest_kpi_pipeline(g)
    harvest_metrics(g)
    rbac_source = harvest_rbac(g)
    unmatched = harvest_frontend(g, Path(args.frontend))
    harvest_infra(g)
    print(f'2. Graph: {len(g.nodes)} nodes, {len(g.edges)} edges (RBAC from {rbac_source})')
    issues = validate(g, unmatched)
    print(f"3. Validation: {sum(i[0] == 'error' for i in issues)} errors, {sum(i[0] == 'warning' for i in issues)} warnings, "
          f"{sum(i[0] == 'info' for i in issues)} info")

    K = lambda kind: {i for i, n in g.nodes.items() if n['kind'] == kind}  # noqa: E731
    views = []

    views.append(('Azure deployment topology', 'Runtime infrastructure on Azure.', flowchart(g, K('infra'), 'LR', False)))

    # KPI lineage: source sheet -> source table -> KPI / metric -> service -> endpoint -> client -> component -> view
    kpi_eps = {i for i in K('endpoint') if re.match(r'^/api/v1/(analytics|kpis/(hierarchy|dashboard))', g.nodes[i]['path'])}
    lineage = reach(g, K('source'), True, {'table', 'kpi', 'metric'}) | K('source')
    lineage |= {i for i in K('service') if g.nodes[i]['key'] in ('analytics', 'scorecard', 'KPIManagementService')}
    lineage |= kpi_eps
    lineage |= reach(g, kpi_eps, True, {'apifn', 'component', 'view'})
    lineage = {i for i in lineage if g.nodes[i]['kind'] != 'table' or g.nodes[i]['key'] in
               {g.nodes[a]['key'] for a in K('table') if any(b in lineage for b, _ in g.out(a))} | {'kpi_target', 'kpi_achievement'}}
    lineage |= {nid('table', t) for t in ('kpi_target', 'kpi_achievement', 'kpi_master')}
    views.append(('KPI data lineage (source → screen)',
                  'How every KPI travels from the source workbook to the React screen. Derived automatically from '
                  'load_kpi_data.py, analytics.METRICS, service/endpoint source code, api.js and the React components.',
                  flowchart(g, lineage)))

    admin_eps = {i for i in K('endpoint') if g.nodes[i]['path'].startswith('/api/v1/employees')}
    admin = admin_eps | reach(g, admin_eps, True, {'apifn', 'component', 'view'})
    admin |= {a for e in admin_eps for a, _ in g.inn(e) if g.nodes[a]['kind'] in ('service', 'permission')}
    admin |= {a for s in admin if g.nodes[s]['kind'] == 'service' for a, _ in g.inn(s) if g.nodes[a]['kind'] == 'table'}
    admin |= {a for p in admin if g.nodes[p]['kind'] == 'permission' for a, _ in g.inn(p) if g.nodes[a]['kind'] == 'role'}
    views.append(('Administration — Employee Master flow',
                  'Roles → permissions → endpoints → service → tables, and the React screens that drive them.',
                  flowchart(g, admin)))

    nav = K('role') | K('designation') | K('module') | K('view')
    nav |= {i for i in K('component') if any(b in K('view') for b, _ in g.out(i))}
    views.append(('Navigation & access (roles / designations → modules → screens)',
                  'Designations grant dashboard modules; roles grant administration modules and API permissions.',
                  flowchart(g, nav)))

    core = ['designation_master', 'employee_master', 'role_master', 'employee_role', 'permission_master', 'role_permission',
            'module_master', 'role_module', 'designation_module', 'kpi_master', 'kpi_designation', 'kpi_target',
            'kpi_achievement', 'state_master', 'circle_master', 'employee_import_batch']
    views.append(('Core data model', 'Generated from SQLAlchemy metadata (PK/FK and key columns).', er_diagram(core)))

    # ---- catalogue tables
    role_perm = defaultdict(set)
    for a, b, l in g.edges:
        if g.nodes[a]['kind'] == 'role' and g.nodes[b]['kind'] == 'permission':
            role_perm[g.nodes[b]['key']].add(g.nodes[a]['key'])
    cat = ['| Method | Path | Permission | Roles allowed | Service(s) | Tables | Used by (React) |', '|---|---|---|---|---|---|---|']
    for i in sorted(K('endpoint'), key=lambda x: g.nodes[x]['path']):
        n = g.nodes[i]
        svcs = sorted(g.nodes[a]['key'] for a, _ in g.inn(i) if g.nodes[a]['kind'] == 'service')
        tbls = sorted({g.nodes[t]['key'] for s, _ in g.inn(i) for t, _ in g.inn(s) if g.nodes[t]['kind'] == 'table'}
                      | {g.nodes[a]['key'] for a, _ in g.inn(i) if g.nodes[a]['kind'] == 'table'})
        comps = sorted({g.nodes[c]['key'] for f, _ in g.out(i) for c, _ in g.out(f) if g.nodes[c]['kind'] == 'component'})
        roles = 'all authenticated' if n['permission'] == 'authenticated' else ('public' if n['permission'] == 'public'
                                                                                else ', '.join(sorted(role_perm.get(n['permission'], [])) or ['—']))
        cat.append(f"| {n['method']} | `{n['path']}` | `{n['permission']}` | {roles} | {', '.join(svcs) or '—'} | "
                   f"{', '.join(tbls[:6]) + (' …' if len(tbls) > 6 else '') or '—'} | {', '.join(comps) or '—'} |")

    perms = sorted(K('permission'), key=lambda x: g.nodes[x]['key'])
    roles = [i for i in g.nodes if g.nodes[i]['kind'] == 'role']
    matrix = ['| Permission | ' + ' | '.join(g.nodes[r]['key'] for r in roles) + ' |', '|---|' + '---|' * len(roles)]
    for p in perms:
        matrix.append(f"| `{g.nodes[p]['key']}` | " + ' | '.join('✔' if (r, p, 'grants') in g.edges else '' for r in roles) + ' |')

    # ---- write outputs
    stamp = datetime.now().strftime('%Y-%m-%d %H:%M')
    md = [f'# Generated workflow diagrams\n\n> Auto-generated by `Backend/scripts/generate_workflow_diagram.py` on {stamp} '
          f'(RBAC source: {rbac_source}). Do not edit by hand — re-run the generator.\n',
          '**Legend:** `[/ /]` source file · `[( )]` table · `{{ }}` KPI/metric · `[ ]` endpoint/service · '
          '`([ ])` role/designation · `[[ ]]` screen\n']
    for title, desc, mer in views:
        md += [f'## {title}\n', desc + '\n', '```mermaid', mer, '```\n']
    md += ['## API catalogue\n', '\n'.join(cat) + '\n', '## Role × permission matrix\n', '\n'.join(matrix) + '\n',
           '## Validation report\n']
    md += [f'- **{lvl.upper()}** {msg}' for lvl, msg in sorted(issues, key=lambda x: ['error', 'warning', 'info'].index(x[0]))] or ['- No issues']
    (out / 'workflow.md').write_text('\n'.join(md) + '\n', encoding='utf-8')

    sections = ''.join(
        f'<section><h2>{t}</h2><p>{d}</p><div class="zoom"><pre class="mermaid">{m.replace("&", "&amp;").replace("<", "&lt;")}</pre></div></section>'
        for t, d, m in views)
    html_issues = ''.join(f'<li class="{lvl}"><b>{lvl.upper()}</b> {msg.replace("<", "&lt;")}</li>'
                          for lvl, msg in sorted(issues, key=lambda x: ['error', 'warning', 'info'].index(x[0])))
    (out / 'workflow.html').write_text(f'''<!doctype html><html><head><meta charset="utf-8">
<title>Genus CPMS – Workflow diagrams</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#f8fafd;color:#0d2a44}}
header{{background:#0d2a44;color:#fff;padding:18px 28px}}header span{{color:#f26522}}
section{{background:#fff;margin:18px 28px;padding:18px 22px;border:1px solid #e2e8f0;border-radius:12px}}
h2{{margin:0 0 4px}}p{{color:#475569;margin:0 0 12px;font-size:14px}}.zoom{{overflow:auto}}
li.error{{color:#b91c1c}}li.warning{{color:#b45309}}li.info{{color:#475569}}</style></head><body>
<header><h1 style="margin:0">Genus CPMS <span>workflow diagrams</span></h1>
<div style="font-size:13px;opacity:.8">Generated {stamp} · {len(g.nodes)} nodes · {len(g.edges)} edges · RBAC from {rbac_source}</div></header>
{sections}<section><h2>Validation report</h2><ul>{html_issues or '<li>No issues</li>'}</ul></section>
<script type="module">import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
mermaid.initialize({{startOnLoad:true,securityLevel:"strict",maxTextSize:500000,maxEdges:5000,flowchart:{{useMaxWidth:false}}}});</script>
</body></html>''', encoding='utf-8')
    (out / 'graph.json').write_text(json.dumps(dict(
        generated=stamp, nodes=list(g.nodes.values()), edges=[dict(source=a, target=b, label=l) for a, b, l in sorted(g.edges)],
        issues=[dict(level=a, message=b) for a, b in issues]), indent=2, default=str), encoding='utf-8')
    print(f'4. Wrote {out / "workflow.md"}, workflow.html, graph.json')


if __name__ == '__main__':
    main()
