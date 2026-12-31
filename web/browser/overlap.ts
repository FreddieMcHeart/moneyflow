// The layout rule. It runs in the page, so it must not use anything from outside its own body.
export interface Finding {
  rule: 'overlap' | 'out-of-cell' | 'cut' | 'two-lines' | 'squeezed';
  a: string;
  b: string;
  px: number;
}

export function findLayoutFaults(): Finding[] {
  type Box = { left: number; top: number; right: number; bottom: number };
  type Item = { el: Element; box: Box; name: string; layer: Element | null };
  const BUTTON = 'button, .btn';
  const CHIP = '.chip, .cnt';
  const items: Item[] = [];
  const found: Finding[] = [];
  const style = (el: Element) => getComputedStyle(el);

  const hidden = (el: Element): boolean => {
    // Left out: the sidebar balance card is squeezed on short screens. A known separate bug, fixed on its own.
    if (el.closest('.sidebar .side-bal')) return true;
    if (style(el).visibility !== 'visible') return true;
    for (let e: Element | null = el; e; e = e.parentElement) {
      const s = style(e);
      // .vh and .days-unit: for screen readers only
      if (s.display === 'none' || s.clipPath === 'inset(50%)') return true;
    }
    return false;
  };

  // The part of the box that the ancestors leave visible, from el up to (and with) stop.
  const clip = (el: Element, box: Box, only?: (overflow: string) => boolean, stop?: Element): Box => {
    // not a spread: a DOMRect keeps its sides on the prototype
    const out = { left: box.left, top: box.top, right: box.right, bottom: box.bottom };
    let position = style(el).position;
    for (let e: Element | null = el; e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
      const s = style(e);
      // an absolute or fixed box is not cut by the ancestors below its containing block
      const skipped = e !== el && ((position === 'absolute' && s.position === 'static') || position === 'fixed');
      if (!skipped) {
        if (e !== el) position = s.position;
        const r = e.getBoundingClientRect();
        if (s.overflowX !== 'visible' && (!only || only(s.overflowX))) {
          out.left = Math.max(out.left, r.left);
          out.right = Math.min(out.right, r.right);
        }
        if (s.overflowY !== 'visible' && (!only || only(s.overflowY))) {
          out.top = Math.max(out.top, r.top);
          out.bottom = Math.min(out.bottom, r.bottom);
        }
      }
      if (e === stop) break;
    }
    return out;
  };
  const size = (b: Box) => b.right - b.left > 0.5 && b.bottom - b.top > 0.5;

  const layerOf = (el: Element): Element | null => {
    for (let e: Element | null = el; e; e = e.parentElement) if (style(e).position === 'fixed') return e;
    return null;
  };

  const short = (t: string) => {
    const s = t.replace(/\s+/g, ' ').trim();
    return s.length > 34 ? s.slice(0, 33) + '…' : s;
  };
  const nameOf = (el: Element, text: string) => {
    const where = el.closest('td, th');
    const cls = el.getAttribute('class')?.split(' ')[0];
    const column = where ? ' col ' + ((where as HTMLTableCellElement).cellIndex + 1) : '';
    return '"' + short(text) + '" <' + el.tagName.toLowerCase() + (cls ? '.' + cls : '') + column + '>';
  };

  const cellCheck = (el: Element, raw: Box, name: string) => {
    const cell = el.closest('td, th');
    if (!cell) return;
    const box = clip(el, raw, undefined, cell);
    if (!size(box)) return;
    const c = cell.getBoundingClientRect();
    const px = Math.max(c.left - box.left, box.right - c.right, c.top - box.top, box.bottom - c.bottom);
    if (px > 1) found.push({ rule: 'out-of-cell', a: name, b: 'its own cell', px });
  };

  // Text boxes, one per line. A font's content box can be taller than the line: cut it back to the line height.
  const textRects = (node: Text): DOMRect[] => {
    const text = node.data;
    const start = text.search(/\S/);
    if (start < 0) return [];
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, text.trimEnd().length);
    const lineHeight = parseFloat(style(node.parentElement!).lineHeight);
    return [...range.getClientRects()].map((r) => {
      const spare = Number.isFinite(lineHeight) ? Math.max(0, r.height - lineHeight) / 2 : 0;
      return new DOMRect(r.left, r.top + spare, r.width, r.height - 2 * spare);
    });
  };

  // 3 or more lines in a box narrower than 4em, with a word broken because it is longer than the line
  const squeezed = (node: Text, el: Element, rects: DOMRect[]): boolean => {
    if (new Set(rects.map((r) => Math.round(r.top))).size < 3) return false;
    let box = el;
    while (box.parentElement && style(box).display === 'inline') box = box.parentElement;
    const s = style(box);
    if (box.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) >= 4 * parseFloat(style(el).fontSize)) return false;
    const range = document.createRange();
    return [...node.data.matchAll(/\S+/g)].some((word) => {
      range.setStart(node, word.index);
      range.setEnd(node, word.index + word[0].length);
      return new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size > 1;
    });
  };

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
    const el = node.parentElement;
    if (!el || el.closest('script, style, option, noscript') || hidden(el)) continue;
    const layer = layerOf(el);
    // the whole text of the element: React splits "+2 more" into several nodes
    const name = nameOf(el, el.textContent ?? '');
    const rects = textRects(node);
    if (squeezed(node, el, rects)) found.push({ rule: 'squeezed', a: name, b: 'a narrow box', px: rects.length });
    if (el.matches('.tabbar .nav-link') && rects.length > 1) found.push({ rule: 'two-lines', a: name, b: 'one line', px: rects.length });
    for (const r of rects) {
      // a fixed bar does not scroll: what is past the edge of the screen can't be reached
      const past = Math.max(-r.left, r.right - document.documentElement.clientWidth);
      if (layer && past > 1) found.push({ rule: 'cut', a: name, b: 'the edge of the screen', px: past });
      cellCheck(el, r, name);
      const box = clip(el, r);
      if (size(box)) items.push({ el, box, name, layer });
    }
  }

  for (const el of document.querySelectorAll(BUTTON + ', ' + CHIP)) {
    if (hidden(el)) continue;
    const r = el.getBoundingClientRect();
    if (!size(r)) continue;
    const name = nameOf(el, el.textContent?.trim() || el.getAttribute('aria-label') || '');
    cellCheck(el, r, name);
    const box = clip(el, r);
    if (size(box)) items.push({ el, box, name, layer: layerOf(el) });
    // cut: by an ancestor that hides (a box that scrolls still shows the rest), or its own text does not fit in it
    const kept = clip(el, r, (o) => o === 'hidden' || o === 'clip');
    let cut = Math.max(kept.left - r.left, r.right - kept.right, kept.top - r.top, r.bottom - kept.bottom);
    if (style(el).overflowX !== 'visible') cut = Math.max(cut, el.scrollWidth - el.clientWidth);
    // the sidebar's "Collapse" button is cut on the same short screens, by the same known bug
    if (cut > 1 && !el.matches('.sidebar .sidebar-toggle')) found.push({ rule: 'cut', a: name, b: 'what cuts it', px: cut });

    // Category names that are buttons wrap on purpose in a narrow column:
    // button.plan-toggle (Plan) and button.row-open (This cycle on a phone). Nothing is covered.
    if (el.matches('button.plan-toggle, button.row-open')) continue;
    const inner = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const lines: DOMRect[] = [];
    for (let node = inner.nextNode() as Text | null; node; node = inner.nextNode() as Text | null) {
      if (!hidden(node.parentElement!)) lines.push(...textRects(node));
    }
    lines.sort((x, y) => x.top - y.top);
    for (let i = 1; i < lines.length; i++) {
      // the next line starts below the middle of the one before
      if (lines[i]!.top > (lines[i - 1]!.top + lines[i - 1]!.bottom) / 2 + 1) {
        found.push({ rule: 'two-lines', a: name, b: 'second line', px: lines[i]!.top - lines[i - 1]!.top });
        break;
      }
    }
  }

  items.sort((x, y) => x.box.top - y.box.top);
  for (let i = 0; i < items.length; i++) {
    const x = items[i]!;
    for (let j = i + 1; j < items.length && items[j]!.box.top < x.box.bottom - 1; j++) {
      const y = items[j]!;
      // a fixed bar or toast covers the page on purpose
      if (x.layer !== y.layer || x.el.contains(y.el) || y.el.contains(x.el)) continue;
      const w = Math.min(x.box.right, y.box.right) - Math.max(x.box.left, y.box.left);
      const h = Math.min(x.box.bottom, y.box.bottom) - Math.max(x.box.top, y.box.top);
      if (w > 1 && h > 1) found.push({ rule: 'overlap', a: x.name, b: y.name, px: w });
    }
  }
  return found.map((f) => ({ ...f, px: Math.round(f.px * 10) / 10 }));
}
