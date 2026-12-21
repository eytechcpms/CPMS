// Hover hint: wherever a heading or label reads "UOM" / "UoM", the tooltip says what it stands for.
const TEXT = 'Unit of measurement';
const isUom = (t) => /^\s*uom\s*:?\s*$/i.test(t || '');

function mark(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (!isUom(node.nodeValue)) continue;
    const el = node.parentElement;
    if (!el || el.tagName === 'OPTION' || el.tagName === 'SCRIPT' || el.tagName === 'STYLE') continue;
    // the text itself, and the whole header cell around it, so the hint shows anywhere over the heading
    const cell = el.closest('th, [role="columnheader"], label') || el;
    [el, cell].forEach((x) => { x.title = TEXT; x.style.cursor = 'help'; });
  }
}

export function initUomHint() {
  if (typeof document === 'undefined') return;
  let t = null;
  const run = () => { t = null; mark(document.body); };
  new MutationObserver(() => { if (!t) t = setTimeout(run, 100); })
    .observe(document.body, { childList: true, subtree: true, characterData: true });
  run();
}
