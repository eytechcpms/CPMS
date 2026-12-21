// Title Case for headings and labels: "KPI tree" -> "KPI Tree", "Every KPI in the library" -> "Every KPI in the Library".
// Only the first letter of a word is raised; the rest is kept as written, so acronyms (KPI, CPM, MTD) and
// codes stay intact. Short joining words stay lower case unless they open or close the text.
const MINOR = new Set([
  'a', 'an', 'the', 'and', 'but', 'or', 'nor', 'for', 'so', 'yet',
  'as', 'at', 'by', 'in', 'of', 'off', 'on', 'per', 'to', 'up', 'via', 'vs', 'vs.', 'with', 'from', 'into', 'over',
]);

export function titleCase(text) {
  if (typeof text !== 'string' || !text) return text;
  const parts = text.split(/(\s+|[–—/·›:]+)/);
  const words = parts.map((p, i) => (i % 2 === 0 ? p : null));
  const firstIdx = words.findIndex((w) => w);
  let lastIdx = -1;
  words.forEach((w, i) => { if (w) lastIdx = i; });
  return parts.map((p, i) => {
    if (i % 2 === 1 || !p) return p;
    // Leave e-mail addresses, URLs, codes with digits/underscores and words starting with a non-letter alone.
    if (/[@_\d]|^https?:/i.test(p) || !/^[a-z]/i.test(p)) return p;
    const lower = p.toLowerCase();
    // A minor word stays lower case in the middle, after a separator like ":" it opens a new phrase.
    const afterColon = i > 1 && /[:–—]/.test(parts[i - 1] || '');
    // ("Data as of", "Team of": a trailing joining word also stays lower case; it reads better in labels.)
    if (i !== firstIdx && !afterColon && MINOR.has(lower) && p === lower) return p;
    return p.charAt(0).toUpperCase() + p.slice(1);
  }).join('');
}

export default titleCase;
