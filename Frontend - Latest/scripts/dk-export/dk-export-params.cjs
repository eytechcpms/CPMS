// Export DK pages that take a role, project or period. usage: node dk-export-params.cjs <out dir> <base>
const fs = require('fs');
const path = require('path');
const [outDir, base = 'http://localhost:3000'] = process.argv.slice(2);
(async () => {
  const r = await fetch(base + '/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ username: 'md', password: process.env.DK_PW }) });
  const cookie = r.headers.getSetCookie().map((c) => c.split(';')[0]).join('; ');
  const get = async (p) => { const res = await fetch(base + p, { headers: { cookie } }); return { ok: res.ok, status: res.status, body: await res.text() }; };
  const save = (rel, body) => { const f = path.join(outDir, rel); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, body); };
  const log = [];
  const tryGet = async (rel, p) => { const g = await get(p); if (g.ok) save(rel, g.body); log.push(`${g.ok ? 'ok  ' : 'FAIL'} ${p} ${g.ok ? g.body.length : g.body.slice(0, 100)}`); return g.ok ? JSON.parse(g.body) : null; };
  for (const role of ['EH', 'CPM', 'CI', 'DI', 'SDI']) {
    await tryGet(`scorecards/${role}.json`, `/api/cc/scorecards?role=${role}`);
    await tryGet(`league/${role}.json`, `/api/cc/league?role=${role}`);
  }
  for (const p of ['day', 'today', 'week', 'month', 'quarter', 'ytd']) await tryGet(`scoreboard/${p}.json`, `/api/cc/scoreboard?period=${p}`);
  const meta = JSON.parse((await get('/api/cc/meta')).body);
  for (const pr of meta.projects) {
    await tryGet(`plan/${pr.id}.json`, `/api/cc/plan?project=${pr.id}`);
    await tryGet(`money-history/${pr.id}.json`, `/api/cc/money/history?project=${pr.id}`);
    await tryGet(`year-annual/${pr.id}.json`, `/api/cc/year/annual?project=${pr.id}`);
  }
  for (const p of ['day', 'week', 'month', 'quarter', 'ytd']) await tryGet(`kpi-tree/${p}.json`, `/api/cc/kpi-tree?period=${p}`);
  console.log(log.join('\n'));
})().catch((e) => { console.error(e); process.exit(1); });
