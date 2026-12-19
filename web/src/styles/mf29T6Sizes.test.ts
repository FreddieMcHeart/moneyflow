import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-29/T6 sizes (red): every size, spacing, radius and font in app.css / tokens.css follows the Juice anchors on all 5 screens, both themes
// (target list: the story's t6-targets-final.md). jsdom does not apply stylesheets,
// so the CSS text is read from disk. Tests run with cwd web/. One it() per target group; a group fails with the list of its misses.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');
const tokensCss: string = readFileSync('src/styles/tokens.css', 'utf8');

const norm = (s: string): string => s.replace(/\s+/g, ' ').trim();
const stripComments = (s: string): string => s.replace(/\/\*[\s\S]*?\*\//g, ' ');

type Rule = { media: string | null; selector: string; decls: Map<string, string> };
type Check = [selector: string, prop: string, value: string];
type Group = { name: string; checks: Check[]; absent: Check[] };

function parseDecls(body: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const d of body.split(';')) {
    const i = d.indexOf(':');
    if (i > 0) out.set(d.slice(0, i).trim(), norm(d.slice(i + 1)));
  }
  return out;
}

// Flat list of style rules in file order; a rule inside an @media block carries its condition text.
function parseRules(css: string): Rule[] {
  const src = stripComments(css);
  const rules: Rule[] = [];
  let media: string | null = null;
  let buf = '';
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if (ch === '{') {
      const head = norm(buf);
      buf = '';
      if (head.startsWith('@media')) {
        media = head;
        i++;
        continue;
      }
      const end = src.indexOf('}', i);
      const body = src.slice(i + 1, end);
      if (!head.startsWith('@')) {
        for (const sel of head.split(',')) rules.push({ media, selector: norm(sel), decls: parseDecls(body) });
      }
      i = end + 1;
      continue;
    }
    if (ch === '}') {
      media = null;
      buf = '';
      i++;
      continue;
    }
    buf += ch;
    i++;
  }
  return rules;
}

const RULES = parseRules(appCss);
// base rules only: no media condition, no theme in the selector (the design is one set for both themes)
const BASE = RULES.filter((r) => r.media === null && !/data-theme=/.test(r.selector));

function rootDecls(sel: string): Map<string, string> {
  const css = stripComments(tokensCss);
  const start = css.indexOf(sel + ' {') >= 0 ? css.indexOf(sel + ' {') : css.indexOf(sel + '{');
  const open = css.indexOf('{', start);
  return parseDecls(css.slice(open + 1, css.indexOf('}', open)));
}
const lightTok = rootDecls(':root');
const darkTok = rootDecls(':root[data-theme="dark"]');

// Compare form: lower case, no spaces, 0px = 0, 0.5 = .5, rgba(r,g,b,a) = rgb(r g b / a).
const canon = (s: string | undefined): string | undefined =>
  s
    ?.toLowerCase()
    .replace(/rgba?\((\d+)[ ,]+(\d+)[ ,]+(\d+)\s*[,/]\s*([\d.]+)\)/g, 'rgb($1 $2 $3 / $4)')
    .replace(/(^|[^\d.])0px/g, '$10')
    .replace(/(^|[^0-9])0\./g, '$1.')
    .replace(/\s+/g, '');

// var(--x) replaced by its light token value, up to 5 levels
function resolve(v: string): string {
  let out = v;
  for (let n = 0; n < 5 && /var\(--[\w-]+\)/.test(out); n++) {
    out = out.replace(/var\((--[\w-]+)\)/g, (m, name: string) => lightTok.get(name) ?? m);
  }
  return out;
}

// The last declaration of prop among the base rules whose selector is exactly sel (the cascade winner for equal specificity).
function lastDecl(sel: string, prop: string): string | undefined {
  let v: string | undefined;
  for (const r of BASE) if (r.selector === sel && r.decls.has(prop)) v = r.decls.get(prop);
  return v;
}

function misses(g: Group): string[] {
  const out: string[] = [];
  for (const [sel, prop, want] of g.checks) {
    if (sel.startsWith(':root')) {
      const got = (sel === ':root' ? lightTok : darkTok).get(prop);
      if (canon(got) !== canon(want)) out.push(sel + ' ' + prop + ': want ' + want + ', got ' + (got ?? 'missing'));
      continue;
    }
    const got = lastDecl(sel, prop);
    const ok = got !== undefined && (canon(got) === canon(want) || canon(resolve(got)) === canon(resolve(want)));
    if (!ok) out.push(sel + ' ' + prop + ': want ' + want + ', got ' + (got ?? 'missing'));
  }
  for (const [selRe, prop, bad] of g.absent) {
    for (const r of BASE) {
      if (new RegExp(selRe).test(r.selector) && canon(r.decls.get(prop)) === canon(bad)) out.push(r.selector + ' must not set ' + prop + ': ' + bad);
    }
  }
  return out;
}

const GROUPS: Group[] = [
 {
  "name": "type scale tokens --fs-* (body, small, eyebrow, h2, stat)",
  "checks": [
   [
    ":root",
    "--fs-body",
    "12.5px"
   ],
   [
    ":root",
    "--fs-small",
    "11.5px"
   ],
   [
    ":root",
    "--fs-eyebrow",
    "10px"
   ],
   [
    ":root",
    "--fs-h2",
    "14px"
   ],
   [
    ":root",
    "--fs-stat",
    "25px"
   ]
  ],
  "absent": []
 },
 {
  "name": "sidebar: width and padding (MF-30: var(--sidebar-w, 224px), 16px 12px)",
  "checks": [
   [
    ".sidebar",
    "width",
    "var(--sidebar-w, 224px)"
   ],
   [
    ".sidebar",
    "padding",
    "16px 12px"
   ]
  ],
  "absent": []
 },
 {
  "name": "brand row and logo: padding and letter-spacing",
  "checks": [
   [
    ".brand",
    "padding",
    "0 4px"
   ],
   [
    ".brand",
    "margin-bottom",
    "24px"
   ],
   [
    ".brand",
    "letter-spacing",
    "-0.13px"
   ],
   [
    ".logo",
    "letter-spacing",
    "0.2px"
   ]
  ],
  "absent": []
 },
 {
  "name": "nav list and nav item: gap 3px, height 34px, padding 0 12px, gap 5px, muted ink",
  "checks": [
   [
    ".nav-list",
    "gap",
    "3px"
   ],
   [
    ".sidebar .nav-link",
    "height",
    "34px"
   ],
   [
    ".sidebar .nav-link",
    "padding",
    "0 12px"
   ],
   [
    ".sidebar .nav-link",
    "gap",
    "5px"
   ],
   [
    ":root",
    "--nav-ink",
    "var(--ink-3)"
   ],
   [
    ":root[data-theme=\"dark\"]",
    "--nav-ink",
    "#9d9289"
   ]
  ],
  "absent": []
 },
 {
  "name": "nav count badge: accent-filled, 10px/600, padding 3px 6.5px, active badge token",
  "checks": [
   [
    ".nav-link .cnt",
    "background",
    "var(--fill-strong)"
   ],
   [
    ".nav-link .cnt",
    "color",
    "var(--on-fill-strong)"
   ],
   [
    ".nav-link .cnt",
    "padding",
    "3px 6.5px"
   ],
   [
    ".nav-link .cnt",
    "font-size",
    "calc(10px * var(--fs-scale))"
   ],
   [
    ".nav-link .cnt",
    "font-weight",
    "600"
   ],
   [
    ".nav-link .cnt",
    "line-height",
    "10px"
   ],
   [
    ":root",
    "--nav-count-active-bg",
    "rgb(0 0 0 / .16)"
   ],
   [
    ":root[data-theme=\"dark\"]",
    "--nav-count-active-bg",
    "rgb(0 0 0 / .16)"
   ]
  ],
  "absent": []
 },
 {
  "name": "main area: padding 20px 20px 30px, This cycle block gap 14px, panels row gap 12px",
  "checks": [
   [
    ".main",
    "padding",
    "20px 20px 30px"
   ],
   [
    ".cycle",
    "gap",
    "14px"
   ],
   [
    ".cycle-cols",
    "gap",
    "12px"
   ]
  ],
  "absent": []
 },
 {
  "name": "page header: h1 32px/500, h1 line-height 1.12, .page-title line-height 1.1, tracking -0.03em, header gap 12px",
  "checks": [
   [
    ".headline h1",
    "font-size",
    "var(--fs-title)"
   ],
   [
    ".headline h1",
    "font-weight",
    "500"
   ],
   [
    ".headline h1",
    "letter-spacing",
    "-0.03em"
   ],
   [
    ".headline h1",
    "line-height",
    "1.12"
   ],
   [
    ".page-title",
    "font-size",
    "var(--fs-title)"
   ],
   [
    ".page-title",
    "font-weight",
    "500"
   ],
   [
    ".page-title",
    "letter-spacing",
    "-0.03em"
   ],
   [
    ".page-title",
    "line-height",
    "1.1"
   ],
   [
    ".head",
    "gap",
    "12px"
   ],
   [
    ".page-head",
    "gap",
    "12px"
   ],
   [
    ".page-header",
    "gap",
    "12px"
   ]
  ],
  "absent": []
 },
 {
  "name": "page sub-line: 12px / 1.4, muted ink",
  "checks": [
   [
    ".headline-sub",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".headline-sub",
    "line-height",
    "1.4"
   ],
   [
    ".headline-sub",
    "color",
    "var(--ink-3)"
   ]
  ],
  "absent": []
 },
 {
  "name": "eyebrow / kicker: 10px, 600, tracking 0.08em, uppercase",
  "checks": [
   [
    ".eyebrow",
    "font-weight",
    "600"
   ],
   [
    ".eyebrow",
    "letter-spacing",
    "0.08em"
   ],
   [
    ".page-header .eyebrow",
    "font-size",
    "calc(10px * var(--fs-scale))"
   ],
   [
    ".page-header .eyebrow",
    "letter-spacing",
    "0.08em"
   ]
  ],
  "absent": []
 },
 {
  "name": "segment control: padding 3px, gap 2px, no border; pills 11px/500, padding 5.5px 10px",
  "checks": [
   [
    ".toggle",
    "padding",
    "3px"
   ],
   [
    ".toggle",
    "gap",
    "2px"
   ],
   [
    ".toggle",
    "border",
    "0"
   ],
   [
    ".toggle button",
    "font-size",
    "calc(var(--fs-small) * var(--fs-scale))"
   ],
   [
    ".toggle button",
    "font-weight",
    "500"
   ],
   [
    ".toggle button",
    "padding",
    "5.5px 10px"
   ]
  ],
  "absent": []
 },
 {
  "name": "panel: padding 18px; header gap 8px",
  "checks": [
   [
    ".panel",
    "padding",
    "18px"
   ],
   [
    ".ph",
    "gap",
    "8px"
   ],
   [
    ".panel-head",
    "gap",
    "8px"
   ]
  ],
  "absent": []
 },
 {
  "name": "panel title: 14px / 500 / tracking -0.01em on every screen",
  "checks": [
   [
    ".panel h2",
    "font-size",
    "calc(14px * var(--fs-scale))"
   ],
   [
    ".panel h2",
    "font-weight",
    "500"
   ],
   [
    ".panel h2",
    "letter-spacing",
    "-0.01em"
   ],
   [
    ".ph h2",
    "letter-spacing",
    "-0.01em"
   ],
   [
    ".panel-plain.card-rows h2",
    "font-size",
    "calc(14px * var(--fs-scale))"
   ],
   [
    ".panel-plain.card-rows h2",
    "font-weight",
    "500"
   ]
  ],
  "absent": []
 },
 {
  "name": "count pill: 10px/500, line-height 13px, padding 2px 6.5px, chip fill, no border",
  "checks": [
   [
    ".cnt",
    "background",
    "var(--chip-bg)"
   ],
   [
    ".cnt",
    "color",
    "var(--ink-2)"
   ],
   [
    ".cnt",
    "border",
    "0"
   ],
   [
    ".cnt",
    "padding",
    "2px 6.5px"
   ],
   [
    ".cnt",
    "font-size",
    "calc(10px * var(--fs-scale))"
   ],
   [
    ".cnt",
    "font-weight",
    "500"
   ],
   [
    ".cnt",
    "line-height",
    "13px"
   ],
   [
    ".count-pill",
    "background",
    "var(--chip-bg)"
   ],
   [
    ".count-pill",
    "color",
    "var(--ink-2)"
   ],
   [
    ".count-pill",
    "border",
    "0"
   ],
   [
    ".count-pill",
    "padding",
    "2px 6.5px"
   ],
   [
    ".count-pill",
    "font-size",
    "calc(10px * var(--fs-scale))"
   ],
   [
    ".count-pill",
    "font-weight",
    "500"
   ],
   [
    ".count-pill",
    "line-height",
    "13px"
   ]
  ],
  "absent": []
 },
 {
  "name": "summary grids: gap 11px",
  "checks": [
   [
    ".stats-grid",
    "gap",
    "11px"
   ],
   [
    ".stat-grid",
    "gap",
    "11px"
   ]
  ],
  "absent": []
 },
 {
  "name": "table header cell: padding 0 11px 4px (10.5px / 500 / muted already match)",
  "checks": [
   [
    ".card-rows .data-table th",
    "padding",
    "0 11px 4px"
   ]
  ],
  "absent": []
 },
 {
  "name": "table body cells: padding 9px 11px, 11.5px; numbers 11.5px / 400 (pass 3: Months and Plan numbers are 400; Transactions amount 500 is pinned in pass 3)",
  "checks": [
   [
    ".card-rows .data-table td",
    "padding",
    "9px 11px"
   ],
   [
    ".card-rows .data-table td",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".card-rows .data-table td.num",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".card-rows .data-table td.num",
    "font-weight",
    "400"
   ]
  ],
  "absent": []
 },
 {
  "name": "Transactions group tables are bordered row cards, not hairline lines",
  "checks": [],
  "absent": [
   [
    "^\\.panel-plain\\.card-rows \\.data-table$",
    "border-spacing",
    "0"
   ],
   [
    "^\\.panel-plain\\.card-rows \\.data-table td$",
    "background",
    "transparent"
   ],
   [
    "^\\.panel-plain\\.card-rows \\.data-table td$",
    "border-radius",
    "0"
   ]
  ]
 },
 {
  "name": "Plan rows: name cell 12px, padding 10px 10px 10px 11px; sub rows 11px, indent 26px; total row indent 14px; numbers 11.5px",
  "checks": [
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table tr:not(:has(.plan-editor)) td:first-child",
    "padding",
    "10px 10px 10px 11px"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table tr:not(:has(.plan-editor)) td:first-child",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table tr:not(:has(.plan-editor)) td.num",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table tr.plan-sub:not(:has(.plan-editor)) td:first-child",
    "padding-left",
    "26px"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table tr.plan-sub:not(:has(.plan-editor)) td:first-child",
    "font-size",
    "calc(var(--fs-small) * var(--fs-scale))"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table tr.plan-total:not(:has(.plan-editor)) td:first-child",
    "padding-left",
    "14px"
   ]
  ],
  "absent": []
 },
 {
  "name": "category left bar is 3px on table rows",
  "checks": [
   [
    ".card-rows .data-table td.cat-stripe",
    "border-left",
    "3px solid var(--cat)"
   ],
   [
    ".card-rows .data-table tr.plan-sub td:first-child",
    "border-left",
    "3px solid var(--cat)"
   ]
  ],
  "absent": []
 },
 {
  "name": "category dots: 7px round (legend swatch 7px, Categories colour marker 9px)",
  "checks": [
   [
    ".cat-dot",
    "width",
    "7px"
   ],
   [
    ".cat-dot",
    "height",
    "7px"
   ],
   [
    ".swatch",
    "width",
    "7px"
   ],
   [
    ".swatch",
    "height",
    "7px"
   ],
   [
    ".color-dot",
    "width",
    "9px"
   ],
   [
    ".color-dot",
    "height",
    "9px"
   ]
  ],
  "absent": []
 },
 {
  "name": "MCC chip: 10px / 500, padding 2px 6px, var(--ink-2)",
  "checks": [
   [
    ".mcc-chip",
    "font-size",
    "calc(10px * var(--fs-scale))"
   ],
   [
    ".mcc-chip",
    "font-weight",
    "500"
   ],
   [
    ".mcc-chip",
    "padding",
    "2px 6px"
   ],
   [
    ".mcc-chip",
    "color",
    "var(--ink-2)"
   ]
  ],
  "absent": []
 },
 {
  "name": "This cycle rows: padding 12px 13px, gap 10px; left pill 10.5px/500, padding 2.5px 7px",
  "checks": [
   [
    ".row",
    "padding",
    "12px 13px"
   ],
   [
    ".row",
    "gap",
    "10px"
   ],
   [
    ".cchip",
    "font-size",
    "calc(var(--fs-eyebrow) * var(--fs-scale))"
   ],
   [
    ".cchip",
    "font-weight",
    "500"
   ],
   [
    ".cchip",
    "padding",
    "2.5px 7px"
   ]
  ],
  "absent": []
 },
 {
  "name": "This cycle text sizes: names 13px, amounts 13px/600-500, legend amount 12.5px/600, meta 11.5px",
  "checks": [
   [
    ".cname",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".cname",
    "font-weight",
    "600"
   ],
   [
    ".tname",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".coming-name",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".review-row .num",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".review-row .num",
    "font-weight",
    "600"
   ],
   [
    ".coming-row .num",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".coming-row .num",
    "font-weight",
    "500"
   ],
   [
    ".leg .num",
    "font-size",
    "calc(12.5px * var(--fs-scale))"
   ],
   [
    ".leg .num",
    "font-weight",
    "600"
   ],
   [
    ".pc",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".ph .va",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".ph .va",
    "font-weight",
    "500"
   ]
  ],
  "absent": []
 },
 {
  "name": "donut: box 152px, ring fills the box (pass 3: 152px svg at 0,0, stroke 28), hole inset 32.3px, total 14px/600",
  "checks": [
   [
    ".donut-box",
    "width",
    "152px"
   ],
   [
    ".donut-box",
    "height",
    "152px"
   ],
   [
    ".donut",
    "width",
    "152px"
   ],
   [
    ".donut",
    "height",
    "152px"
   ],
   [
    ".donut",
    "top",
    "0"
   ],
   [
    ".donut",
    "left",
    "0"
   ],
   [
    ".donut-hole",
    "inset",
    "32.3px"
   ],
   [
    ".donut-hole b",
    "font-size",
    "calc(14px * var(--fs-scale))"
   ],
   [
    ".donut-hole b",
    "font-weight",
    "600"
   ]
  ],
  "absent": []
 },
 {
  "name": "Plan add-line button: 32px high, radius 10px, 11.5px, padding 0 12px",
  "checks": [
   [
    ".al-open",
    "height",
    "32px"
   ],
   [
    ".al-open",
    "border-radius",
    "var(--r-row)"
   ],
   [
    ".al-open",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".al-open",
    "padding",
    "0 12px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Transactions filter bar: gap 8px; field 34px, padding 0 10px, radius 10px, gap 6px; label 11px/400; select 11.5px",
  "checks": [
   [
    ".tx-toolbar",
    "gap",
    "8px"
   ],
   [
    ".tx-toolbar .field",
    "height",
    "34px"
   ],
   [
    ".tx-toolbar .field",
    "padding",
    "0 10px"
   ],
   [
    ".tx-toolbar .field",
    "border-radius",
    "var(--r-row)"
   ],
   [
    ".tx-toolbar .field",
    "gap",
    "6px"
   ],
   [
    ".field-label",
    "font-size",
    "calc(var(--fs-small) * var(--fs-scale))"
   ],
   [
    ".field-label",
    "font-weight",
    "400"
   ],
   [
    ".tx-toolbar select",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ]
  ],
  "absent": []
 },
 {
  "name": "Categories Add category button: 34px, padding 0 13px, 12px/500, gap 6px",
  "checks": [
   [
    ".cat-page .btn-primary",
    "height",
    "34px"
   ],
   [
    ".cat-page .btn-primary",
    "padding",
    "0 13px"
   ],
   [
    ".cat-page .btn-primary",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".cat-page .btn-primary",
    "font-weight",
    "500"
   ],
   [
    ".cat-page .btn-primary",
    "gap",
    "6px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Categories token bar: radius 14px, padding 9px 11px, gap 8px; input and button 30px high, radius 8px",
  "checks": [
   [
    ".cat-token",
    "border-radius",
    "14px"
   ],
   [
    ".cat-token",
    "padding",
    "9px 11px"
   ],
   [
    ".cat-token",
    "gap",
    "8px"
   ],
   [
    ".cat-token input",
    "height",
    "30px"
   ],
   [
    ".cat-token input",
    "border-radius",
    "var(--r-row)"
   ],
   [
    ".cat-token input",
    "padding",
    "0 10px"
   ],
   [
    ".cat-token button",
    "height",
    "30px"
   ],
   [
    ".cat-token button",
    "border-radius",
    "var(--r-row)"
   ],
   [
    ".cat-token button",
    "padding",
    "0 11px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Category card: radius 14px, padding 14px 14px 12px, border var(--line); grid gap 11px; head gap 8px; icon buttons 24px / radius 7px",
  "checks": [
   [
    ".category-card",
    "border-radius",
    "14px"
   ],
   [
    ".category-card",
    "padding",
    "14px 14px 12px"
   ],
   [
    ".category-card",
    "border",
    "1px solid var(--line)"
   ],
   [
    ".categories-grid",
    "gap",
    "11px"
   ],
   [
    ".cat-header",
    "gap",
    "8px"
   ],
   [
    ".cat-entry-name",
    "font-size",
    "calc(var(--fs-h2) * var(--fs-scale))"
   ],
   [
    ".icon-btn",
    "width",
    "24px"
   ],
   [
    ".icon-btn",
    "height",
    "24px"
   ],
   [
    ".icon-btn",
    "border-radius",
    "var(--r-sm)"
   ]
  ],
  "absent": []
 },
 {
  "name": "Category sub rows: gap 5px, padding 6.5px 8px 6.5px 10px, 11.5px/400; empty text; add-sub; action buttons 22px",
  "checks": [
   [
    ".sub-list",
    "gap",
    "5px"
   ],
   [
    ".sub-row",
    "padding",
    "6.5px 8px 6.5px 10px"
   ],
   [
    ".sub-row",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".sub-row",
    "font-weight",
    "400"
   ],
   [
    ".sub-empty",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".sub-empty",
    "padding",
    "3px 2px 6px"
   ],
   [
    ".add-sub-trigger",
    "font-size",
    "calc(var(--fs-small) * var(--fs-scale))"
   ],
   [
    ".add-sub-trigger",
    "padding",
    "4px 6px 4px 2px"
   ],
   [
    ".add-sub-trigger",
    "gap",
    "5px"
   ],
   [
    ".add-sub-trigger",
    "border-radius",
    "var(--r-sm)"
   ],
   [
    ".sub-actions .icon-btn",
    "width",
    "22px"
   ],
   [
    ".sub-actions .icon-btn",
    "height",
    "22px"
   ],
   [
    ".sub-actions .icon-btn",
    "border-radius",
    "var(--r-sm)"
   ]
  ],
  "absent": []
 }
];

describe('MF-29/T6 sizes: app.css and tokens.css follow the anchors', () => {
  for (const g of GROUPS) {
    it(g.name, () => {
      expect(misses(g)).toEqual([]);
    });
  }
});

describe('MF-29/T6 sizes pass 2: Transactions columns and panels, donut, Plan vs actual, Plan marker, Categories', () => {
  const GROUPS2: Group[] = [
 {
  "name": "Transactions panels: padding 14px 15px 15px, head gap 10px, title 13px/600",
  "checks": [
   [
    "[aria-labelledby=\"tx-review\"]",
    "padding",
    "14px 15px 15px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"]",
    "padding",
    "14px 15px 15px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .panel-head",
    "gap",
    "10px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .panel-head",
    "gap",
    "10px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] h2",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] h2",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    "[aria-labelledby=\"tx-review\"] h2",
    "font-weight",
    "600"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] h2",
    "font-weight",
    "600"
   ],
   [
    "[aria-labelledby=\"tx-review\"] h2",
    "letter-spacing",
    "-0.01em"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] h2",
    "letter-spacing",
    "-0.01em"
   ]
  ],
  "absent": []
 },
 {
  "name": "Transactions table: fixed layout, Date 88/92px, Account 30.6/32.4%, MCC 54px, Amount 86/88px (pass 3: td = text x minus 11px pad, so Date td 97/101px, Amount td 109/111px)",
  "checks": [
   [
    "[aria-labelledby=\"tx-review\"] .data-table",
    "table-layout",
    "fixed"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table",
    "table-layout",
    "fixed"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table .col-date",
    "width",
    "97px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table .col-date",
    "width",
    "101px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table .col-mcc",
    "width",
    "62px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table th:nth-child(3)",
    "width",
    "30.6%"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table th:nth-child(3)",
    "width",
    "32.4%"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table th.num",
    "width",
    "109px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table th.num",
    "width",
    "111px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Transactions rows: cell padding 8.5px 11px, tabular-nums, head 10px/500, padding 0 11px 3px",
  "checks": [
   [
    "[aria-labelledby=\"tx-review\"] .data-table td",
    "padding",
    "8.5px 11px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table td",
    "padding",
    "8.5px 11px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table",
    "font-variant-numeric",
    "tabular-nums"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table",
    "font-variant-numeric",
    "tabular-nums"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table th",
    "font-size",
    "calc(10px * var(--fs-scale))"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table th",
    "font-size",
    "calc(10px * var(--fs-scale))"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table th",
    "font-weight",
    "500"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table th",
    "font-weight",
    "500"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table th",
    "letter-spacing",
    "0.1px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table th",
    "letter-spacing",
    "0.1px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table th",
    "padding",
    "0 11px 3px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table th",
    "padding",
    "0 11px 3px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Transactions cells: date 400/--ink-2, description 500, account --ink-2, MCC chip --ink-2 500 padding 2px 6px",
  "checks": [
   [
    ".data-table td.col-date",
    "color",
    "var(--ink-2)"
   ],
   [
    ".data-table td.col-date",
    "font-weight",
    "400"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table td:nth-child(2)",
    "font-weight",
    "500"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table td:nth-child(2)",
    "font-weight",
    "500"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table td:nth-child(3)",
    "color",
    "var(--ink-2)"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table td:nth-child(3)",
    "color",
    "var(--ink-2)"
   ],
   [
    ".mcc-chip",
    "color",
    "var(--ink-2)"
   ],
   [
    ".mcc-chip",
    "font-weight",
    "500"
   ],
   [
    ".mcc-chip",
    "padding",
    "2px 6px"
   ]
  ],
  "absent": []
 },
 {
  "name": "This cycle donut: ring r60/26 of 160 in a 152px box (outer 69.35px, thickness 24.7px), svg 152px at 0,0, track var(--track-bg), centre 14px/600, sub 11px",
  "checks": [
   [
    ".donut",
    "width",
    "152px"
   ],
   [
    ".donut",
    "height",
    "152px"
   ],
   [
    ".donut",
    "top",
    "0"
   ],
   [
    ".donut",
    "left",
    "0"
   ],
   [
    ".donut-slice",
    "stroke-width",
    "26"
   ],
   [
    ".donut-track",
    "stroke-width",
    "26"
   ],
   [
    ".donut-track",
    "stroke",
    "var(--track-bg)"
   ],
   [
    ".donut-hole",
    "inset",
    "32.3px"
   ],
   [
    ".donut-hole b",
    "letter-spacing",
    "-0.02em"
   ],
   [
    ".donut-hole .small",
    "font-size",
    "calc(var(--fs-small) * var(--fs-scale))"
   ]
  ],
  "absent": []
 },
 {
  "name": "This cycle Plan vs actual rows: grid row gap 8px (anchor cat row 51px, sub row 48px)",
  "checks": [
   [
    ".cat-group > .cat",
    "row-gap",
    "8px"
   ],
   [
    ".cat-group > ul > .cat.sub",
    "row-gap",
    "8px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Panel head icon 15px, muted; Plan chevron 11px muted; current-month header not bold",
  "checks": [
   [
    ".ph svg",
    "width",
    "15px"
   ],
   [
    ".ph svg",
    "height",
    "15px"
   ],
   [
    ".ph svg",
    "color",
    "var(--ink-3)"
   ],
   [
    ".plan-toggle span[aria-hidden=\"true\"]",
    "font-size",
    "calc(var(--fs-small) * var(--fs-scale))"
   ],
   [
    ".plan-toggle span[aria-hidden=\"true\"]",
    "color",
    "var(--ink-3)"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table th[data-open-month]",
    "font-weight",
    "500"
   ]
  ],
  "absent": []
 },
 {
  "name": "Categories page: full width, line-height normal, kicker 10px/600 3px, title 1.1 --ink, card no gap, head margin 11px, list margin 12px, footer pad 2px",
  "checks": [
   [
    ".cat-page",
    "max-width",
    "none"
   ],
   [
    ".cat-page",
    "line-height",
    "normal"
   ],
   [
    ".page-header .eyebrow",
    "margin",
    "0 0 3px"
   ],
   [
    ".page-header .eyebrow",
    "letter-spacing",
    "0.08em"
   ],
   [
    ".page-title",
    "line-height",
    "1.1"
   ],
   [
    ".page-title",
    "color",
    "var(--ink)"
   ],
   [
    ".category-card",
    "gap",
    "0"
   ],
   [
    ".cat-header",
    "margin-bottom",
    "11px"
   ],
   [
    ".sub-list",
    "margin-bottom",
    "12px"
   ],
   [
    ".add-sub-wrap",
    "padding-top",
    "2px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Categories colours and icons: card title/sub name --ink, sub row --row, token bar border --line, add button no shadow, icons 13/12px",
  "checks": [
   [
    ".cat-entry-name",
    "color",
    "var(--ink)"
   ],
   [
    ".sub-name",
    "color",
    "var(--ink)"
   ],
   [
    ".sub-row",
    "border",
    "1px solid var(--row-border)"
   ],
   [
    ".cat-token",
    "border",
    "1px solid var(--line)"
   ],
   [
    ".cat-page .btn-primary",
    "box-shadow",
    "none"
   ],
   [
    ".icon-btn svg",
    "width",
    "13px"
   ],
   [
    ".icon-btn svg",
    "height",
    "13px"
   ],
   [
    ".sub-actions .icon-btn svg",
    "width",
    "12px"
   ],
   [
    ".sub-actions .icon-btn svg",
    "height",
    "12px"
   ]
  ],
  "absent": []
 }
];
  for (const g of GROUPS2) {
    it(g.name, () => {
      expect(misses(g)).toEqual([]);
    });
  }
});

// MF-29/T6 pass 3 (2026-12-12): geometry measured box by box against the anchors (top offset in the main column, height, width).
// Targets and sources: the story's t6-targets-final.md ("Pass 3") and t6-geometry-diff.md.
describe('MF-29/T6 sizes pass 3: geometry (donut ring, cards, headers, Months, Transactions, Plan, Categories)', () => {
  const GROUPS3: Group[] = [
 {
  "name": "This cycle: donut: full round ring in the 152px box (viewBox 160, r60, stroke 26), no clipping",
  "checks": [
   [
    ".donut",
    "width",
    "152px"
   ],
   [
    ".donut",
    "height",
    "152px"
   ],
   [
    ".donut",
    "top",
    "0"
   ],
   [
    ".donut",
    "left",
    "0"
   ],
   [
    ".donut-slice",
    "stroke-width",
    "26"
   ],
   [
    ".donut-track",
    "stroke-width",
    "26"
   ],
   [
    ".donut-box",
    "margin",
    "6px auto 18px"
   ]
  ],
  "absent": []
 },
 {
  "name": "This cycle: summary cards: figure line-height 1.1, figure+caption block pinned to the card bottom",
  "checks": [
   [
    ".scard-big",
    "line-height",
    "1.1"
   ],
   [
    ".scard-big",
    "margin",
    "auto 0 0"
   ]
  ],
  "absent": []
 },
 {
  "name": "This cycle: panel head margin 14px, list ends flush, left pill borderless, sub row without divider",
  "checks": [
   [
    ".ph",
    "margin-bottom",
    "14px"
   ],
   [
    ".panel-head",
    "margin-bottom",
    "14px"
   ],
   [
    ".row:last-child",
    "margin-bottom",
    "0"
   ],
   [
    ".cchip",
    "border-width",
    "0"
   ],
   [
    ".cat-group > ul > .cat.sub",
    "border-top",
    "0"
   ]
  ],
  "absent": []
 },
 {
  "name": "All: page header: sub-line margin 4px, header gap, toggle centred",
  "checks": [
   [
    ".headline-sub",
    "margin",
    "4px 0 0"
   ],
   [
    ".page-head .headline-sub",
    "margin-top",
    "4px"
   ],
   [
    ".cycle .headline",
    "margin-bottom",
    "4px"
   ],
   [
    ".page-head",
    "margin-bottom",
    "16px"
   ],
   [
    ".page-head",
    "align-items",
    "center"
   ],
   [
    ".page-head .toggle",
    "margin-bottom",
    "0"
   ],
   [
    ".head",
    "align-items",
    "center"
   ],
   [
    ".head .toggle",
    "margin-bottom",
    "0"
   ]
  ],
  "absent": []
 },
 {
  "name": "All: sidebar: nav icon 16px, count badge 16px high, logo mark keeps 26px",
  "checks": [
   [
    ".sidebar .nav-link svg",
    "width",
    "16px"
   ],
   [
    ".sidebar .nav-link svg",
    "height",
    "16px"
   ],
   [
    ".nav-link .cnt",
    "height",
    "16px"
   ],
   [
    ".logo",
    "flex",
    "none"
   ],
   [
    ".nav-link .cnt",
    "display",
    "inline-block"
   ]
  ],
  "absent": []
 },
 {
  "name": "Months: summary cards: padding 14px 14px 15px, min-height 114px, figure 23px, caption gap 6px, grid gap 10px",
  "checks": [
   [
    ".months-stats",
    "gap",
    "10px"
   ],
   [
    ".months-stats .scard",
    "padding",
    "14px 14px 15px"
   ],
   [
    ".months-stats .scard",
    "min-height",
    "114px"
   ],
   [
    ".months-stats .scard-big",
    "font-size",
    "min(var(--fs-stat), calc(100cqi / (var(--chars, 15) * 0.6)))"
   ],
   [
    ".months-stats .scard-cap",
    "margin-top",
    "6px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Months: panels: padding 16px, head margin 12px, row pitch 6px, status chip 18.6px, columns aligned",
  "checks": [
   [
    "[aria-labelledby^=\"months-\"]",
    "padding",
    "16px"
   ],
   [
    "[aria-labelledby^=\"months-\"] .panel-head",
    "margin-bottom",
    "12px"
   ],
   [
    "[aria-labelledby^=\"months-\"] .data-table",
    "border-spacing",
    "0 6px"
   ],
   [
    ".months-chip",
    "display",
    "inline-block"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(6)",
    "text-align",
    "center"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table td:nth-child(6)",
    "text-align",
    "center"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(7)",
    "text-align",
    "left"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table td:nth-child(7)",
    "text-align",
    "left"
   ],
   [
    "[aria-labelledby^=\"months-\"] .data-table-wrap",
    "margin",
    "-6px 0"
   ]
  ],
  "absent": []
 },
 {
  "name": "Months, Plan: table values 400, Balance 500 (Months), Transactions amount 500",
  "checks": [
   [
    ".card-rows .data-table td.num",
    "font-weight",
    "400"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table td:nth-child(5)",
    "font-weight",
    "500"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table td.num",
    "font-weight",
    "500"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table td.num",
    "font-weight",
    "500"
   ]
  ],
  "absent": []
 },
 {
  "name": "Transactions: columns (th carries the width, text at the anchor x), row pitch 5px, head gap 10px, Date 400",
  "checks": [
   [
    "[aria-labelledby=\"tx-review\"] .data-table th:nth-child(1)",
    "width",
    "97px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table th:nth-child(1)",
    "width",
    "101px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table th:nth-child(4)",
    "width",
    "62px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table",
    "border-spacing",
    "0 5px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table",
    "border-spacing",
    "0 5px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .panel-head",
    "margin-bottom",
    "10px"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .panel-head",
    "margin-bottom",
    "10px"
   ],
   [
    ".card-rows .data-table td.col-date",
    "font-weight",
    "400"
   ],
   [
    ".card-rows .data-table td.col-date",
    "color",
    "var(--ink-2)"
   ],
   [
    ".tx-toolbar input",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".tx-toolbar input",
    "font-weight",
    "400"
   ],
   [
    ".cycle:has([aria-labelledby=\"tx-review\"])",
    "gap",
    "11px"
   ],
   [
    "[aria-labelledby=\"tx-review\"] .data-table-wrap",
    "margin",
    "-5px 0"
   ],
   [
    "[aria-labelledby^=\"tx-group-\"] .data-table-wrap",
    "margin",
    "-5px 0"
   ],
   [
    ".tx-toolbar",
    "margin-bottom",
    "14px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Plan: panel title 15px/600, note margin, header cells padding",
  "checks": [
   [
    ".panel-plan .panel-head h2",
    "font-size",
    "calc(var(--fs-h2) * var(--fs-scale))"
   ],
   [
    ".panel-plan .panel-head h2",
    "font-weight",
    "600"
   ],
   [
    ".panel-plan .stat-note",
    "margin-bottom",
    "12px"
   ],
   [
    ".panel-plan .stat-note",
    "line-height",
    "1.4"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table th",
    "padding",
    "4px 10px"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table th",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table th:first-child",
    "padding",
    "4px 10px 4px 12px"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table th:first-child",
    "font-size",
    "calc(var(--fs-body) * var(--fs-scale))"
   ],
   [
    ".panel-plan .panel-head",
    "margin-bottom",
    "8px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Categories: header and token bar gaps 13px, token input 11.5px, default sub row 32px",
  "checks": [
   [
    ".page-header",
    "margin-bottom",
    "13px"
   ],
   [
    ".cat-token",
    "margin-bottom",
    "13px"
   ],
   [
    ".cat-token input",
    "font-size",
    "calc(11.5px * var(--fs-scale))"
   ],
   [
    ".sub-row",
    "min-height",
    "32px"
   ]
  ],
  "absent": []
 }
];
  // Lead ruling 2026-12-12 ("Plan rows as in the anchor"): Plan rows, legend, Months column widths, Categories card heights
  const GROUPS3B: Group[] = [
 {
  "name": "Plan: rows as in the anchor: fixed layout, category column 141px, six equal month columns, 37px row box",
  "checks": [
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table",
    "table-layout",
    "fixed"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table th:first-child",
    "width",
    "141px"
   ],
   [
    "[aria-labelledby=\"plan-ahead\"] .data-table tr:not(:has(.plan-editor)) td:first-child",
    "padding",
    "10px 10px 10px 11px"
   ],
   [
    ".card-rows .data-table td",
    "border-top",
    "1px solid var(--row-border)"
   ],
   [
    ".card-rows .data-table td",
    "border-bottom",
    "1px solid var(--row-border)"
   ]
  ],
  "absent": []
 },
 {
  "name": "This cycle: legend rows as in the anchor: dot 7px, gap 8px, amount and percent right, percent gap 10px",
  "checks": [
   [
    ".leg",
    "grid-template-columns",
    "7px 1fr auto auto"
   ],
   [
    ".leg",
    "column-gap",
    "8px"
   ],
   [
    ".leg",
    "font-weight",
    "500"
   ],
   [
    ".leg .pc",
    "margin-left",
    "2px"
   ],
   [
    ".leg .pc",
    "text-align",
    "right"
   ],
   [
    ".leg .pc",
    "font-weight",
    "400"
   ],
   [
    ".leg .pc",
    "min-width",
    "28px"
   ]
  ],
  "absent": []
 },
 {
  "name": "Months: column widths from the anchor grids: fixed layout, Overview 16.7/14.2/15.2/13.6/14.9/12.1/13.3%, History 19.5% + 6 x 13.4%",
  "checks": [
   [
    "[aria-labelledby=\"months-overview\"] .data-table",
    "table-layout",
    "fixed"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(1)",
    "width",
    "16.7%"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(2)",
    "width",
    "14.2%"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(3)",
    "width",
    "15.2%"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(4)",
    "width",
    "13.6%"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(5)",
    "width",
    "14.9%"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(6)",
    "width",
    "12.1%"
   ],
   [
    "[aria-labelledby=\"months-overview\"] .data-table th:nth-child(7)",
    "width",
    "13.3%"
   ],
   [
    "[aria-labelledby=\"months-history\"] .data-table",
    "table-layout",
    "fixed"
   ],
   [
    "[aria-labelledby=\"months-history\"] .data-table th:nth-child(1)",
    "width",
    "19.5%"
   ],
   [
    "[aria-labelledby=\"months-history\"] .data-table th:nth-child(n+2)",
    "width",
    "13.4%"
   ]
  ],
  "absent": []
 },
 {
  "name": "Categories: card heights from the anchor: empty-subcategory card keeps the 12px list margin (122px, app 110px)",
  "checks": [
   [
    ".sub-empty",
    "margin-bottom",
    "12px"
   ],
   [
    ".sub-list",
    "margin-bottom",
    "12px"
   ],
   [
    ".cat-header",
    "margin-bottom",
    "11px"
   ],
   [
    ".categories-grid",
    "gap",
    "11px"
   ],
   [
    ".sub-row",
    "min-height",
    "32px"
   ]
  ],
  "absent": []
 }
];
  for (const g of [...GROUPS3, ...GROUPS3B]) {
    it(g.name, () => {
      expect(misses(g)).toEqual([]);
    });
  }

  // The ring must fit its viewBox: pass 2 set stroke 19.3 on a 42-unit viewBox with r 15.915, so the outer edge (25.6) left the box and the ring was clipped square.
  const tsx: string = readFileSync('src/screens/cyclePanels.tsx', 'utf8');
  const num = (re: RegExp): number => Number(re.exec(tsx)?.[1] ?? NaN);
  it('This cycle donut svg: viewBox 160 with centre 80 and ring radius 60 (anchor .donut-svg)', () => {
    expect(/<svg className="donut" viewBox="([^"]+)"/.exec(tsx)?.[1]).toBe('0 0 160 160');
    expect(num(/const R = ([\d.]+);/)).toBe(60);
    expect(num(/const CX = ([\d.]+);/)).toBe(80);
  });
  it('This cycle donut ring fits its viewBox: outer edge R + stroke/2 <= half the viewBox (anchor 60 + 14 = 74 of 80)', () => {
    const stroke = Number(lastDecl('.donut-slice', 'stroke-width'));
    const view = Number(/<svg className="donut" viewBox="0 0 (\d+) /.exec(tsx)?.[1]);
    const outer = num(/const R = ([\d.]+);/) + stroke / 2;
    expect(outer).toBeLessThanOrEqual(view / 2);
  });
  it('This cycle donut ring is 24.7px thick and 69.35px outer radius on screen (26/160 and 73/160 of 152px)', () => {
    const stroke = Number(lastDecl('.donut-slice', 'stroke-width'));
    const box = parseFloat(lastDecl('.donut', 'width') ?? '0');
    const view = Number(/<svg className="donut" viewBox="0 0 (\d+) /.exec(tsx)?.[1]);
    const scale = box / view;
    expect(Math.abs(stroke * scale - 24.7)).toBeLessThan(0.7);
    expect(Math.abs((num(/const R = ([\d.]+);/) + stroke / 2) * scale - 69.35)).toBeLessThan(0.7);
  });
});
