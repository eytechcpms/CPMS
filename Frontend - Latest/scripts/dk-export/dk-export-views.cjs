// Export the command-centre view for every period at India, state and circle level.
// usage: node dk-export-views.cjs <out dir> <base url>
const fs = require('fs');
const path = require('path');
const [outDir, base = 'http://localhost:3000'] = process.argv.slice(2);
const PERIODS = ['day', 'week', 'month', 'quarter', 'ytd'];
const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

(async () => {
  const r = await fetch(base + '/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ username: 'md', password: process.env.DK_PW }) });
  if (!r.ok) throw new Error('login ' + r.status);
  const cookie = r.headers.getSetCookie().map((c) => c.split(';')[0]).join('; ');
  const get = async (q) => {
    const res = await fetch(base + '/api/cc/view?' + new URLSearchParams(q), { headers: { cookie } });
    if (!res.ok) throw new Error(JSON.stringify(q) + ' ' + res.status + ' ' + (await res.text()).slice(0, 100));
    return res.text();
  };
  let files = 0, bytes = 0;
  const save = (rel, body) => { const f = path.join(outDir, rel); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, body); files++; bytes += body.length; };
  for (const period of PERIODS) {
    const india = await get({ period });
    save(`view/${period}/india.json`, india);
    for (const st of JSON.parse(india).children) {
      const sBody = await get({ period, state: st.key });
      save(`view/${period}/${slug(st.key)}.json`, sBody);
      for (const ci of JSON.parse(sBody).children || []) {
        save(`view/${period}/${slug(st.key)}/${slug(ci.key)}.json`, await get({ period, state: st.key, circle: ci.key }));
      }
    }
  }
  console.log('views', files, 'bytes', bytes);
})().catch((e) => { console.error(e); process.exit(1); });
