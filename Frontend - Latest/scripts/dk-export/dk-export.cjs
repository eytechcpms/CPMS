// Export every plain GET page of the running Genus_dk command centre to JSON files.
// usage: node dk-export.cjs <dk repo dir> <out dir> <base url>
const path = require('path');
const fs = require('fs');
const [dkDir, outDir, base = 'http://localhost:3000'] = process.argv.slice(2);
const routes = require(path.join(dkDir, 'lib/command'))._routes;
const pw = process.env.DK_PW;

async function login(username) {
  const r = await fetch(base + '/api/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ username, password: pw }) });
  const set = r.headers.getSetCookie ? r.headers.getSetCookie() : [r.headers.get('set-cookie')];
  if (!r.ok) throw new Error(username + ' login ' + r.status + ' ' + (await r.text()));
  return set.filter(Boolean).map((c) => c.split(';')[0]).join('; ');
}

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const cookies = { admin: await login('admin'), md: await login('md') };
  const gets = routes.filter((r) => r.method === 'GET' && typeof r.path === 'string' && r.path.startsWith('/api/cc/'));
  const index = [];
  for (const r of gets) {
    const name = r.path.replace('/api/cc/', '').replace(/[^a-z0-9]+/gi, '-').replace(/-+$/, '') || 'root';
    let got = null;
    for (const who of ['md', 'admin']) {
      if (!r.roles.includes(who)) continue;
      const res = await fetch(base + r.path, { headers: { cookie: cookies[who] } });
      const type = res.headers.get('content-type') || '';
      if (res.ok && type.includes('json')) { got = { who, body: await res.text() }; break; }
      got = { who, error: res.status + ' ' + (await res.text()).slice(0, 120) };
    }
    if (got && got.body) {
      fs.writeFileSync(path.join(outDir, name + '.json'), got.body);
      index.push({ name, path: r.path, file: r.file, as: got.who, bytes: got.body.length });
    } else {
      index.push({ name, path: r.path, file: r.file, error: got ? got.error : 'no md/admin role' });
    }
  }
  fs.writeFileSync(path.join(outDir, '_index.json'), JSON.stringify(index, null, 1));
  const ok = index.filter((i) => !i.error);
  console.log('saved', ok.length, 'of', index.length, 'total bytes', ok.reduce((s, i) => s + i.bytes, 0));
  for (const i of index.filter((i) => i.error)) console.log('SKIP', i.path, i.error);
})().catch((e) => { console.error(e); process.exit(1); });
