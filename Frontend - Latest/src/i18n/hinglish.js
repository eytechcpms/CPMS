/**
 * Hinglish view of the whole tool, switched on with the language toggle in the top bar.
 *
 * The pages are written in English; instead of changing every component, this module watches the page (a
 * MutationObserver) and rewrites visible text, placeholders, titles and aria-labels into Hinglish:
 *   1. a text that exactly matches a phrase of PHRASES (or a whole-text PATTERN) gets that translation;
 *   2. any other text is translated piece by piece: number-aware sentence RULES first (date ranges, "N of M" ...),
 *      then the GLOSSARY (glossary.js) — longest English phrase first, case-insensitive, whole words only.
 * Figures, dates, month / weekday names (kept English on purpose), names and codes (GEN_001, TN-95) are never
 * changed, nor is anything inside data-no-translate, inputs, selects, textareas, code or pre.
 * The English original of every changed node is kept, so switching back restores it exactly.
 * The choice is kept in localStorage ('cpms.lang' = 'hi' | 'en').
 *
 * To add a translation: a whole label goes in PHRASES; a word or phrase used inside sentences goes in glossary.js.
 */
import { GLOSSARY, BUTTONS, VERBS, STEMS } from './glossary.js';

const KEY = 'cpms.lang';

const PHRASES = {
  // menu, places and tabs
  'today': 'Aaj', 'command centre': 'Command Centre', 'performance': 'Performance', 'plan': 'Plan',
  'action tracker': 'Kaam ki List', 'check-in': 'Check-in', 'approvals': 'Manzooriyan', 'my team': 'Meri Team',
  'engagement': 'Engagement', 'month end': 'Mahine ka Ant', 'setup': 'Setup', 'get the app': 'App Download Karein',
  'overview': 'Saaransh', 'briefing': 'Briefing', 'scoreboard': 'Scoreboard', 'scorecards': 'Scorecards', 'league': 'League',
  'kpi tree': 'KPI Tree', 'my plan': 'Mera Plan', 'next week': 'Agla Hafta', 'month plan': 'Mahine ka Plan',
  'month': 'Mahina', 'year': 'Saal', 'week': 'Hafta', 'day': 'Din', 'quarter': 'Timahi', 'half-yearly': 'Chhamahi', 'yearly': 'Saalana',
  'hindrances': 'Rukawatein', 'work queue': 'Kaam ki Line', 'team tree': 'Team Tree', 'team targets': 'Team ke Target',
  'team performance': 'Team ka Performance', 'team hierarchy': 'Team ka Dhaancha', 'people': 'Log', 'team kpi access': 'Team KPI Access',
  'wall': 'Wall', 'points': 'Points', 'best practices': 'Achhe Tareeke', 'quests': 'Quests', 'recognition': 'Shabaashi',
  'figures': 'Aankde', 'money': 'Paisa', 'scoring': 'Scoring', 'month close': 'Mahina Band',
  'employee master': 'Karmachari Master', 'location master': 'Location Master', 'kpi library': 'KPI Library',
  'kpi access master': 'KPI Access Master', 'installation data': 'Installation Data', 'module access master': 'Module Access Master',
  'role master': 'Role Master', 'role assignment': 'Role Assignment', 'week calendar': 'Hafte ka Calendar', 'page data': 'Page ka Data',
  'call kpi': 'KPI Mangaayein', 'data apis & formulas': 'Data APIs aur Formule',
  // top bar and menus
  'search pages…': 'Page khojein…', 'search pages...': 'Page khojein…', 'search': 'Khojein', 'sign out': 'Log out karein',
  'log out': 'Log out karein', 'logout': 'Log out karein', 'profile': 'Profile', 'settings': 'Settings', 'theme': 'Theme',
  'light': 'Light', 'dark': 'Dark', 'system': 'System', 'notifications': 'Soochnayein', 'mark all read': 'Sab padha hua karein',
  // periods and filters — the period pills must stay short; the long meaning lives in their title tooltip
  'wtd': 'Hafta', 'mtd': 'Mahina', 'qtd': 'Timahi', 'ytd': 'Saal', 'latest': 'Latest',
  'week to date': 'Hafta ab tak', 'month to date': 'Mahina ab tak', 'quarter to date': 'Timahi ab tak', 'year to date': 'Saal ab tak',
  'as of': 'Tak', 'start date': 'Shuru ki Tareekh', 'end date': 'Ant ki Tareekh', 'date': 'Tareekh', 'project': 'Project',
  'all projects': 'Sabhi Project', 'all my projects': 'Mere Sabhi Project', 'period (up to 4)': 'Avadhi (4 tak)',
  'kpi month': 'KPI Mahina', 'any status': 'Koi bhi Status', 'any category': 'Koi bhi Category', 'find in this team': 'Team mein khojein',
  'current': 'Abhi', 'custom range': 'Apni Avadhi', 'hide custom range': 'Apni Avadhi Chhupayein',
  // common card words
  'current rate for month': 'Mahine ki Abhi ki Raftaar', 'current rate for quarter': 'Timahi ki Abhi ki Raftaar',
  'current rate for year': 'Saal ki Abhi ki Raftaar', 'required rate for month': 'Mahine ki Zaroori Raftaar',
  'required rate for quarter': 'Timahi ki Zaroori Raftaar', 'required rate for year': 'Saal ki Zaroori Raftaar',
  'current rate': 'Abhi ki Raftaar', 'required rate': 'Zaroori Raftaar', 'ask rate': 'Zaroori Raftaar',
  'actual': 'Actual', 'target': 'Target', 'achievement': 'Uplabdhi', '% ach': '% Uplabdhi', 'weightage': 'Bhaar',
  'installed': 'Lag Gaye', 'good meters': 'Sahi Meter', 'plan to date': 'Aaj tak ka Plan', 'gap': 'Kami',
  'of plan': 'Plan ka', 'of target': 'Target ka', 'vs plan': 'Plan ke Mukaable', 'vs target': 'Target ke Mukaable',
  'open': 'Khule', 'meters blocked': 'Ruke hue Meter', 'escalated': 'Upar bheje gaye', 'oldest': 'Sabse Purana',
  'days open': 'din se khula', 'overdue': 'Der se', 'unowned': 'Bina Maalik', 'in progress': 'Chal raha hai',
  'resolved': 'Hal ho gaya', 'withdrawn': 'Wapas liya', 'by status': 'Status ke hisaab se',
  'by category and age': 'Category aur Umar ke hisaab se', 'register': 'Register', 'review by owner': 'Maalik ke hisaab se Review',
  'areas': 'Ilaake', 'owners': 'Maalik', 'category': 'Category', 'title': 'Sheershak', 'area': 'Ilaaka', 'raised': 'Darj kiya',
  'age / target': 'Umar / Target', 'owner': 'Maalik', 'status': 'Status', 'close': 'Band karein', 'no owner': 'Koi Maalik nahi',
  'delayed': 'Der se', 'due this week': 'Is hafte dena hai', 'to do': 'Karna hai', 'done': 'Ho gaya',
  'my kpis': 'Mere KPI', 'project summary': 'Project Saaransh', 'scorecard': 'Scorecard', 'table': 'Table', 'tree': 'Tree',
  'cards': 'Cards', 'outline': 'Outline', 'org chart': 'Org Chart', 'expand': 'Kholein', 'collapse': 'Band karein',
  'expand all': 'Sab kholein', 'collapse all': 'Sab band karein', 'up': 'Upar', 'fit': 'Fit', 'kpis': 'KPI', 'all kpis': 'Sabhi KPI',
  'overall score': 'Kul Score', 'kpi code': 'KPI Code', 'kpi name': 'KPI ka Naam', 'uom': 'Ikai', 'frequency': 'Kitni baar',
  'monthly': 'Mahine mein', 'weekly': 'Hafte mein', 'daily': 'Rozana',
  'target achieved kpis': 'Target Poore KPI', 'target missed kpis': 'Target Chhoote KPI', 'team members': 'Team ke Sadasya',
  'what went well': 'Kya achha raha', 'what needs improvement': 'Kahan sudhaar chahiye', 'graph': 'Graph', 'trend': 'Trend',
  'save': 'Save karein', 'cancel': 'Radd karein', 'submit': 'Jama karein', 'refresh': 'Refresh', 'retry': 'Phir koshish karein',
  'upload': 'Upload karein', 'uploads': 'Uploads', 'download': 'Download karein', 'previous': 'Pichhla', 'next': 'Agla',
  'loading…': 'Load ho raha hai…', 'loading...': 'Load ho raha hai…', 'no data': 'Koi data nahi',
  'sign in': 'Sign in karein', 'username': 'Username', 'password': 'Password', 'welcome back': 'Wapas swagat hai',
  'yes': 'Haan', 'no': 'Nahi', 'new': 'Naya', 'old': 'Purana', 'back': 'Wapas', 'behind': 'Peeche', 'ahead': 'Aage',
  'watch': 'Dhyaan dein', 'on plan': 'Plan par', 'no plan': 'Koi Plan nahi', 'no plan yet': 'Abhi Plan nahi',
};

// whole-text patterns (figures and names inside are kept)
const PATTERNS = [
  [/^Good morning,?\s*(.*)$/i, (m) => `Suprabhat${m[1] ? `, ${m[1]}` : ''}`],
  [/^Good afternoon,?\s*(.*)$/i, (m) => `Namaste${m[1] ? `, ${m[1]}` : ''}`],
  [/^Good evening,?\s*(.*)$/i, (m) => `Shubh Sandhya${m[1] ? `, ${m[1]}` : ''}`],
  [/^Team of (.+)$/i, (m) => `${m[1]} ki Team`],
  [/^(\d[\d,.]*) of (\d[\d,.]*)$/i, (m) => `${m[2]} mein se ${m[1]}`],
  [/^Page (\d+) of (\d+)$/i, (m) => `Page ${m[1]} / ${m[2]}`],
  [/^(\d[\d,]*) direct(.*)$/i, (m) => `${m[1]} seedhe${m[2].replace(/total/i, 'kul')}`],
];

// ---------- piece-by-piece pass ----------
const MON = '(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\\.?';
const WD = '(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,?\\s+';
const DATE = `(?:(?:${WD})?\\d{1,2}(?:st|nd|rd|th)?\\s+${MON}(?:,?\\s+\\d{4})?|${MON}\\s+\\d{4}|\\d{4}-\\d{2}-\\d{2})`;
const NUM = '[-+]?\\d[\\d,]*(?:\\.\\d+)?%?';

const FAILS = {
  load: 'load nahi ho saka', loaded: 'load nahi ho saka', save: 'save nahi ho saka', saved: 'save nahi ho saka',
  create: 'ban nahi saka', created: 'ban nahi saka', delete: 'hata nahi sake', deleted: 'hata nahi sake',
  remove: 'hata nahi sake', removed: 'hata nahi sake', update: 'update nahi ho saka', updated: 'update nahi ho saka',
  find: 'nahi mila', found: 'nahi mila', read: 'padh nahi sake', open: 'khul nahi saka', opened: 'khul nahi saka',
  upload: 'upload nahi ho saka', uploaded: 'upload nahi ho saka', send: 'bhej nahi sake', sent: 'bhej nahi sake',
  submit: 'jama nahi ho saka', submitted: 'jama nahi ho saka', approve: 'manzoor nahi ho saka', approved: 'manzoor nahi ho saka',
  reach: 'pahunch nahi sake', fetch: 'la nahi sake', fetched: 'la nahi sake', import: 'import nahi ho saka',
  imported: 'import nahi ho saka', export: 'export nahi ho saka', 'worked out': 'nikaala nahi ja saka', run: 'chal nahi saka',
  start: 'shuru nahi ho saka', started: 'shuru nahi ho saka', change: 'badal nahi sake', changed: 'badal nahi sake',
  publish: 'publish nahi ho saka', published: 'publish nahi ho saka', reject: 'radd nahi ho saka', rejected: 'radd nahi ho saka',
  edit: 'badal nahi sake', edited: 'badal nahi sake', copy: 'copy nahi ho saka', copied: 'copy nahi ho saka',
};

const OF_WHAT = {
  'period plan': 'avadhi ke plan ka', 'plan to date': 'aaj tak ke plan ka', plan: 'plan ka', target: 'Target ka',
  'their plan to date': 'apne aaj tak ke plan ka', 'their plan': 'apne plan ka',
};

/** Number- and date-aware sentence pieces; their output is final (the glossary does not touch it again). */
const RULES = [
  [new RegExp(`(${DATE})\\s+to\\s+(${DATE})`, 'g'), (m, a, b) => `${a} se ${b} tak`],
  [new RegExp(`\\bFigures\\s+(?:up\\s+to|through)\\s+(${DATE})`, 'gi'), (m, d) => `${d} tak ke aankde`],
  [new RegExp(`\\b(?:up\\s+to|through)\\s+(${DATE})`, 'gi'), (m, d) => `${d} tak`],
  [new RegExp(`\\bover\\s+(?:the\\s+)?(${NUM})\\s+working\\s+days?(\\s+left)?`, 'gi'),
    (m, n, left) => (left ? `baaki ${n} kaam ke dinon mein` : `${n} kaam ke dinon mein`)],
  [new RegExp(`\\bNo\\s+plan\\s+for\\s+(.{1,30}?)\\s+yet\\b`, 'gi'), (m, x) => `${x} ke liye abhi Plan nahi`],
  [new RegExp(`(?<![\\w.])(${NUM})\\s+of\\s+(${NUM})(?![\\w.])`, 'g'), (m, a, b) => `${b} mein se ${a}`],
  [new RegExp(`\\bin\\s+(${DATE})`, 'g'), (m, d) => `${d} mein`],
  // "at 92% of plan" -> "plan ka 92%"
  [new RegExp(`\\b(?:at\\s+)?(${NUM})\\s+of\\s+(?:the\\s+)?(period plan|plan to date|plan|target|their plan to date|their plan)(?![\\w-])`, 'gi'),
    (m, n, w) => `${OF_WHAT[w.toLowerCase()]} ${n}`],
  [new RegExp(`\\bagainst\\s+the\\s+(${NUM})\\s+days\\s+before`, 'gi'), (m, n) => `pichhle ${n} din ke mukaable`],
  [new RegExp(`\\b(current|required)\\s+rate\\s+for\\s+((?:the\\s+)?(?:month|quarter|year|week)|[WMQY]TD|${DATE}|${MON}(?:\\s+\\d{4})?)(?![\\w])`, 'gi'),
    (m, k, p) => `${GLOSSARY[p.toLowerCase().replace(/^the\s+/, '')] ?? p} ki ${k.toLowerCase() === 'current' ? 'abhi ki' : 'zaroori'} raftaar`],
  // "Only KPI administrators can edit KPI drafts" -> "Sirf KPI administrators KPI drafts badal sakte hain"
  [new RegExp(`\\bcan(not|'t)?\\s+(${Object.keys(STEMS).join('|')})\\s+(?:the\\s+|a\\s+|an\\s+)?([^.,;:!?()]{1,40}?)(?=[.,;:!?)]|$)`, 'gi'),
    (m, neg, v, obj) => `${glossary(obj).out} ${neg ? 'nahi ' : ''}${STEMS[v.toLowerCase()]} sakte hain`],
  // "Your plan could not be loaded" / "Could not load tasks" -> "... load nahi ho saka"
  [new RegExp(`\\bcould\\s+not\\s+(?:be\\s+)?(${Object.keys(FAILS).join('|')})\\b(?:\\s+(?:the\\s+|a\\s+|an\\s+|this\\s+)?([^.;:!?()"]{1,40}?))?(?=\\s*[.;:!?)]|\\s*$)`, 'gi'),
    (m, v, obj) => `${obj ? `${glossary(obj).out} ` : ''}${FAILS[v.toLowerCase()]}`],
  [/(?<![\w.,])(\d[\d,]*)\s+short\b/g, (m, n) => `${n} kam`],
  // "No reason given", "No rows found", "No requests here." -> "Koi ... nahi ..."
  [/(^|[.:!?]\s+)No\s+([A-Za-z][^.,;:!?()"]{0,40}?)(?:\s+(here|found|given|yet|so far|to show))?(?=\s*(?:[.;:!?)]|$))/g,
    (m, pre, np, tail) => {
      const verbs = /\b(is|are|was|were|has|have|had|can|could|will|match|matches|do|does|did|in|on|of|to|from|with|by)\b/i;
      if (verbs.test(np)) return m;
      const pf = np.match(/^(.+?)\s+for\s+(.+)$/i);      // "No weightage for this KPI" -> "Is KPI ke liye koi bhaar nahi"
      if (pf) {
        if (/\bfor\b/i.test(pf[1])) return m;
        const whole = GLOSSARY[`for ${pf[2].toLowerCase().replace(/\s+/g, ' ')}`];
        const tl = tail ? ` ${GLOSSARY[tail.toLowerCase()] ?? tail}` : '';
        if (whole) return `${pre}${capFirst(whole)} koi ${glossary(pf[1]).out} nahi${tl}`;
        const y =glossary(pf[2].replace(/^this\s+/i, '\u0002is ').replace(/^your\s+/i, '\u0002aapke ')).out.replace(/\u0002/g, '');
        return `${pre}${capFirst(y)} ke liye koi ${glossary(pf[1]).out} nahi${tl}`;
      }
      if (/\bfor\b/i.test(np)) return m;
      const x = glossary(np).out;
      const t = (tail || '').toLowerCase();
      if (t === 'here') return `${pre}Yahan koi ${x} nahi`;
      if (t === 'found') return `${pre}Koi ${x} nahi mila`;
      if (t === 'given') return `${pre}Koi ${x} nahi diya gaya`;
      if (t === 'yet' || t === 'so far') return `${pre}Abhi tak koi ${x} nahi`;
      if (t === 'to show') return `${pre}Dikhane ko koi ${x} nahi`;
      return `${pre}Koi ${x} nahi`;
    }],
  [/^Loading\s+(.{1,40}?)\s*(…|\.\.\.)?$/i, (m, x, e) => `${glossary(x).out} load ho raha hai${e ? '…' : ''}`],
  [/\b[Nn]ot\s+in\s+(?:the\s+)?([A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,3})(?![\w-])/g, (m, x) => `${x} mein nahi`],
  // "Select a valid priority." -> "Sahi praathmikta chunein."
  [/^(Select|Choose|Pick|Enter)\s+a\s+valid\s+([^.,;:!?()]{1,40}?)(?=\s*(?:[.!]|$))/i,
    (m, v, x) => `sahi ${glossary(x).out} ${VERBS[v.toLowerCase()]}`],
];

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const GKEYS = Object.keys(GLOSSARY).sort((a, b) => b.length - a.length);
const GLOSS_RX = new RegExp(
  `(?<![A-Za-z0-9_\\-'’])(?:${GKEYS.map((k) => esc(k).replace(/\s+/g, '\\s+')).join('|')})(?![A-Za-z0-9_\\-]|['’][A-Za-z])`,
  'gi',
);
const VERB_RX = new RegExp(`^(${Object.keys(VERBS).join('|')})\\s+(?:the\\s+|a\\s+|an\\s+|your\\s+|this\\s+)?([^.,;:!?()<>›»→\\[\\]{}"]{1,48}?)(\\s*(?:…|\\.\\.\\.))?$`, 'i');
// links, e-mail addresses, file names and quoted names ("Total", 'Employee Code') are kept as they are
const KEEP_RX = /https?:\/\/\S+|[\w.+-]+@[\w-]+\.[\w.]+|\b[\w-]+\.(?:xlsx|xls|csv|pdf|json|png|jpg)\b|"[^"\n]{1,60}"|“[^”\n]{1,60}”|(?<![A-Za-z])'[^'\n]{1,40}'(?![A-Za-z])/gi;
const ARTICLES = new Set(['the']);

function capFirst(s) {
  const i = s.search(/[A-Za-z]/);
  return i < 0 ? s : s.slice(0, i) + s[i].toUpperCase() + s.slice(i + 1);
}

/** Glossary replacement on one string; returns { out, hits }. Text between \u0001 markers is left alone. */
function glossary(s) {
  let hits = 0;
  const out = s.replace(GLOSS_RX, (m) => {
    const k = m.toLowerCase().replace(/\s+/g, ' ');
    let v = GLOSSARY[k];
    if (v == null || v.toLowerCase() === k) return m;     // same word in Hinglish: keep the original casing
    if (!ARTICLES.has(k)) hits += 1;
    if (v && /^[A-Z]/.test(m)) v = capFirst(v);
    return v;
  });
  return { out, hits };
}

function piecewise(core) {
  if (!/[a-z]/.test(core)) return null;                 // only numbers, codes or capitals: leave it
  const kept = [];
  const hold = (s) => { kept.push(s); return `\u0001${kept.length - 1}\u0001`; };
  let s = core.replace(KEEP_RX, hold);
  let hits = 0;

  // a short command such as "Select project" or "Search name or code…": verb goes to the end
  const vm = s.match(VERB_RX);
  const whole = GLOSSARY[s.toLowerCase().replace(/\s+/g, ' ').replace(/[.…]+$/, '')];
  if (whole == null && vm && /[A-Za-z]/.test(vm[2]) && vm[2].trim().split(/\s+/).length <= 4
      && !/(?:ed|ing)$|^(?:failed|error|errors|results?|by|as|and|or|to|is|are)$/i.test(vm[2].trim().split(/\s+/).pop())
      && /^[A-Za-z0-9]/.test(vm[2].trim()) && !/[/&|]/.test(vm[2])
      && !/^(?:failed|error|by|as|and|or|to|is|are)\b/i.test(vm[2].trim())) {
    const rest = glossary(vm[2].trim());
    s = hold(`${rest.out} ${VERBS[vm[1].toLowerCase()]}${vm[3] ? vm[3].trim() : ''}`);
    hits += 1;
  } else {
    for (const [rx, fn] of RULES) {
      s = s.replace(rx, (...a) => {
        const r = fn(...a);
        if (r === a[0]) return a[0];
        hits += 1;
        return hold(r);   // what a rule wrote is final
      });
    }
    const g = glossary(s);
    s = g.out;
    hits += g.hits;
  }
  if (!hits) return null;
  s = s.replace(/\u0001(\d+)\u0001/g, (m, i) => kept[+i]).replace(/\u0001(\d+)\u0001/g, (m, i) => kept[+i]);
  s = s.replace(/[ \t]{2,}/g, ' ').replace(/ ([,.;:!?)])(?=\s|$)/g, '$1').replace(/\( /g, '(').replace(/:\s*:/g, ':').trim();
  if (/^[^A-Za-z]*[A-Z]/.test(core) || (!/^[A-Za-z]/.test(core) && /^[a-z]/.test(s))) s = capFirst(s);
  // a sentence the glossary started in lower case gets its capital back ("... ho gaya. Kripya ...")
  s = s.replace(/(\b\w+)?([.!?]\s+)([a-z])/g, (m, w, sep, c) => (/^(e\.g|i\.e|etc|vs|no)$/i.test(w || '') || (w && w.length === 1) ? m : (w || '') + sep + c.toUpperCase()));
  return s === core ? null : s;
}

const cache = new Map();

/**
 * English -> Hinglish for one text (a text node's value or an attribute). Returns the translated text with the
 * original leading / trailing spaces, or null when nothing changes.
 */
export function translateText(text) {
  if (text == null) return null;
  const hit = cache.get(text);
  if (hit !== undefined) return hit;
  const res = translateUncached(text);
  if (cache.size > 20000) cache.clear();
  cache.set(text, res);
  return res;
}

function translateUncached(text) {
  const t = text.trim();
  if (!t || t.length > 1500 || !/[A-Za-z]{2}/.test(t)) return null;
  let out;
  if (t.length <= 120) {
    const k = t.toLowerCase();
    out = PHRASES[k];
    if (!out && BUTTONS[k]) out = capFirst(BUTTONS[k]);
  }
  if (!out && t.length <= 120) {
    for (const [rx, fn] of PATTERNS) {
      const m = t.match(rx);
      if (m) { out = fn(m); break; }
    }
  }
  if (!out) out = piecewise(t);
  if (!out || out === t) return null;
  const lead = text.slice(0, text.length - text.trimStart().length);
  const trail = text.slice(text.trimEnd().length);
  return lead + out + trail;
}

// ---------- the page ----------
const ATTRS = ['placeholder', 'title', 'aria-label'];
const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'CODE', 'PRE', 'INPUT', 'SELECT', 'NOSCRIPT']);

const orig = new WeakMap();      // text node -> its English text
const origAttr = new WeakMap();  // element -> { attr: English }
let observer = null;

export function getLang() {
  try { return localStorage.getItem(KEY) === 'hi' ? 'hi' : 'en'; } catch { return 'en'; }
}

/** True when el (or an ancestor) opts out. selfOk: el's own tag may be INPUT etc. (its placeholder is translated). */
function skipped(el, selfOk = false) {
  for (let e = el; e; e = e.parentElement) {
    if ((!selfOk || e !== el) && SKIP.has(e.tagName)) return true;
    if (e.isContentEditable || e.hasAttribute?.('data-no-translate')) return true;
  }
  return false;
}

function doText(node) {
  const p = node.parentElement;
  if (!p || skipped(p)) return;
  const cur = node.nodeValue;
  const known = orig.get(node);
  if (known != null && known !== cur && translateText(known) === cur) return;   // already ours
  const tr = translateText(cur);
  if (tr == null) { orig.delete(node); return; }
  orig.set(node, cur);           // the English, kept before the first change
  node.nodeValue = tr;
}

function doAttrs(el) {
  if (!el.getAttribute || skipped(el, true)) return;
  for (const a of ATTRS) {
    const v = el.getAttribute(a);
    if (!v) continue;
    const saved = origAttr.get(el) || {};
    if (saved[a] != null && saved[a] !== v && translateText(saved[a]) === v) continue;
    const tr = translateText(v);
    if (tr == null) { if (saved[a] != null) delete saved[a]; continue; }
    saved[a] = v;
    origAttr.set(el, saved);
    el.setAttribute(a, tr);
  }
}

function walk(root) {
  if (root.nodeType === 3) { doText(root); return; }
  if (root.nodeType !== 1) return;
  if (skipped(root, true)) { doAttrs(root); return; }
  doAttrs(root);
  const it = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = it.nextNode(); n; n = it.nextNode()) {
    if (n.nodeType === 3) doText(n); else doAttrs(n);
  }
}

function restore(root = document.body) {
  const it = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = it.nextNode(); n; n = it.nextNode()) {
    if (n.nodeType === 3) {
      const o = orig.get(n);
      if (o != null && translateText(o) === n.nodeValue) n.nodeValue = o;
      orig.delete(n);
    } else {
      const saved = origAttr.get(n);
      if (saved) {
        Object.entries(saved).forEach(([a, v]) => { if (translateText(v) === n.getAttribute(a)) n.setAttribute(a, v); });
        origAttr.delete(n);
      }
    }
  }
}

function handle(muts) {
  for (const m of muts) {
    if (m.type === 'characterData') doText(m.target);
    else if (m.type === 'attributes') doAttrs(m.target);
    else m.addedNodes.forEach((n) => { if (n.isConnected) walk(n); });
  }
}

function start() {
  if (observer || typeof MutationObserver === 'undefined') return;
  walk(document.body);
  observer = new MutationObserver((muts) => {
    handle(muts);
    // the records queued now are only our own writes (nothing else runs inside this callback): drop them, so the
    // observer never feeds on itself
    observer?.takeRecords();
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}

function stop() {
  if (observer) { observer.disconnect(); observer = null; }
  restore();
}

export function setLang(lang) {
  try { localStorage.setItem(KEY, lang); } catch { /* private mode */ }
  document.documentElement.setAttribute('lang', lang === 'hi' ? 'hi-Latn' : 'en');
  if (lang === 'hi') start(); else stop();
  window.dispatchEvent(new CustomEvent('cpms-lang', { detail: lang }));
}

/** Call once at start-up: applies the saved choice. */
export function initLang() {
  if (getLang() === 'hi') setLang('hi');
}
