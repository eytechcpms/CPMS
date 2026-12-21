// Print the shape of a JSON file: keys, types, array lengths, a sample of scalars. usage: node shape.cjs file [depth]
const fs = require('fs');
const j = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const maxDepth = +(process.argv[3] || 4);
function show(v, ind, depth) {
  if (Array.isArray(v)) {
    if (!v.length) return '[]';
    if (typeof v[0] !== 'object' || v[0] === null) return `[${v.length}] e.g. ${JSON.stringify(v.slice(0, 4)).slice(0, 90)}`;
    if (depth >= maxDepth) return `[${v.length} objects] keys ${Object.keys(v[0]).join(',').slice(0, 120)}`;
    return `[${v.length}] of\n` + obj(v[0], ind + '  ', depth + 1);
  }
  if (v && typeof v === 'object') {
    if (depth >= maxDepth) return `{${Object.keys(v).join(',').slice(0, 120)}}`;
    return '\n' + obj(v, ind + '  ', depth + 1);
  }
  return JSON.stringify(v)?.slice(0, 90);
}
function obj(o, ind, depth) {
  return Object.entries(o).slice(0, 40).map(([k, v]) => `${ind}${k}: ${show(v, ind, depth)}`).join('\n');
}
console.log(obj(j, '', 0));
