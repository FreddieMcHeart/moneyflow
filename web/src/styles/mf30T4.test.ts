import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-30/T4 (red): CSS pins for the smooth collapse/expand (spec §11 rules 1-4). jsdom applies no stylesheet, so app.css text is parsed.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');

const norm = (s: string): string => s.replace(/\s+/g, ' ').trim();
const stripComments = (s: string): string => s.replace(/\/\*[\s\S]*?\*\//g, ' ');

type Rule = { media: string | null; selector: string; decls: Map<string, string> };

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
const REDUCED = '@media (prefers-reduced-motion: reduce)';

// last declaration of prop among rules whose selector is exactly sel and whose media is exactly media (null = no media)
function decl(sel: string, prop: string, media: string | null = null): string | undefined {
  let v: string | undefined;
  for (const r of RULES) if (r.selector === sel && r.media === media && r.decls.has(prop)) v = r.decls.get(prop);
  return v;
}

describe('MF-30/T4 sidebar smooth-motion CSS pins', () => {
  it('.sidebar: transition width 120ms ease-out', () => {
    expect(decl('.sidebar', 'transition'), '.sidebar transition').toBe('width 120ms ease-out');
  });

  it('.sidebar[data-resizing="true"]: transition none', () => {
    expect(decl('.sidebar[data-resizing="true"]', 'transition'), 'resizing transition').toBe('none');
  });

  it('prefers-reduced-motion: reduce -> .sidebar transition none (inside the media block)', () => {
    expect(decl('.sidebar', 'transition', REDUCED), 'reduced-motion .sidebar transition').toBe('none');
  });

  it('.sidebar: overflow clip with overflow-clip-margin 3px', () => {
    expect(decl('.sidebar', 'overflow'), '.sidebar overflow').toBe('clip');
    expect(decl('.sidebar', 'overflow-clip-margin'), '.sidebar overflow-clip-margin').toBe('3px');
  });

  it('.sidebar .nav-link and .sidebar-toggle: white-space nowrap (labels must not wrap while width animates)', () => {
    expect(decl('.sidebar .nav-link', 'white-space'), '.sidebar .nav-link white-space').toBe('nowrap');
    expect(decl('.sidebar-toggle', 'white-space'), '.sidebar-toggle white-space').toBe('nowrap');
  });
});
