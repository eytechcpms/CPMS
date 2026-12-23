// One styled, wrapped hover hint for the whole app, replacing the browser's plain tooltip on every element with a
// `title`. On a card it opens inside that same card, in the empty space beside the name and number (under the name when there is none), and never outside it. Elsewhere (buttons,
// headings) it opens just below the element. The title is held back while the pointer is over the element and put
// back when it leaves. Styles: .app-tip in index.css.
const CARD = '.dkm-kpi,.dk-kpi,.ui-four-i,.me-fact';
let tip = null, current = null, saved = '';

function hide() {
  if (tip) tip.style.display = 'none';
  if (current && saved && !current.hasAttribute('title')) current.setAttribute('title', saved);
  current = null; saved = '';
}

// The card the hovered element belongs to: a known card class, or the element itself when it is card-sized.
function cardOf(el) {
  const c = el.closest(CARD);
  if (c) return c;
  const r = el.getBoundingClientRect();
  return r.width >= 120 && r.height >= 50 ? el : null;
}

function place(el) {
  if (!tip) return;
  const card = cardOf(el), m = 8;
  if (card) {
    const cr = card.getBoundingClientRect();
    const textBox = (n) => { if (!n) return null; const g = document.createRange(); g.selectNodeContents(n); const b = g.getBoundingClientRect(); return b.width > 0 ? b : null; };
    const name = card.querySelector('.l,.ui-four-l,.me-fact-l') || el, nr = textBox(name);
    const vr = textBox(card.querySelector('.v,.ui-four-v,.me-fact-v'));
    // The empty space of the card: right of the name and the number, inside the card.
    const freeLeft = Math.max(nr ? nr.right : cr.left, vr ? vr.right : cr.left) + 14, freeW = cr.right - 10 - freeLeft;
    if (freeW >= 110) {
      tip.style.maxWidth = `${Math.floor(freeW)}px`;
      const h = tip.offsetHeight;
      tip.style.left = `${freeLeft}px`;
      tip.style.top = `${Math.max(Math.min(cr.top + cr.height / 2 - h / 2, cr.bottom - h - 4), cr.top + 4)}px`;
      return;
    }
    // No free space: under the name, across the card.
    tip.style.maxWidth = `${Math.max(cr.width - 20, 80)}px`;
    const under = nr ? nr.bottom + 6 : cr.top + 10, w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = `${Math.min(Math.max(cr.left + 10, m), window.innerWidth - w - m)}px`;
    tip.style.top = `${Math.max(Math.min(under, cr.bottom - h - 6), cr.top + 4)}px`;
    return;
  }
  tip.style.maxWidth = '240px';
  const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = `${Math.min(Math.max(r.left, m), window.innerWidth - w - m)}px`;
  tip.style.top = `${r.bottom + 6 + h + m > window.innerHeight ? Math.max(r.top - 6 - h, m) : r.bottom + 6}px`;
}

function show(text, el) {
  if (!tip) { tip = document.createElement('div'); tip.className = 'app-tip'; tip.setAttribute('role', 'tooltip'); document.body.appendChild(tip); }
  tip.textContent = text;
  tip.style.display = 'block';
  place(el);
}

export function initTooltip() {
  if (window.__appTip) return;
  window.__appTip = true;
  document.addEventListener('mouseover', (e) => {
    const t = e.target instanceof Element ? e.target : null;
    if (!t || t.closest('.app-tip')) return;
    const el = t.closest('[title]');
    if (!el || el === current) return;
    const text = (el.getAttribute('title') || '').trim();
    if (!text) return;
    hide();
    current = el; saved = el.getAttribute('title');
    el.removeAttribute('title');
    show(text, el);
  }, true);
  document.addEventListener('mouseout', (e) => {
    if (current && !(e.relatedTarget instanceof Node && current.contains(e.relatedTarget))) hide();
  }, true);
  window.addEventListener('scroll', hide, true);
  window.addEventListener('blur', hide);
  document.addEventListener('keydown', hide, true);
}
