import { expect, test, type Page } from '@playwright/test';
import * as data from './fixtures';
import { findLayoutFaults, type Finding } from './overlap';

// no node types in this project
declare const process: { env: Record<string, string | undefined> };

// [width, height]: phones upright and on their side, tablets, desktops
const SIZES: [number, number][] = [
  [320, 568], [360, 740], [375, 667], [390, 844], [430, 932], [568, 320], [639, 360], [640, 360], [667, 375], [740, 360], [768, 1024],
  [834, 1194], [844, 390], [899, 700], [900, 700], [932, 430], [980, 1366], [1024, 768], [1099, 800], [1100, 800], [1180, 820], [1280, 800],
  [1366, 768], [1440, 900],
];

const PAGES = [
  { name: 'Transactions', path: '/transactions' },
  { name: 'Transactions USD', path: '/transactions?currency=USD' },
  { name: 'Months', path: '/months' },
  { name: 'Plan', path: '/plan' },
  { name: 'Accounts', path: '/accounts' },
  { name: 'This cycle', path: '/' },
  { name: 'Categories', path: '/categories' },
  { name: 'People', path: '/people' },
];

const ANSWERS: Record<string, unknown> = {
  '/api/meta': data.meta,
  '/api/people': data.people,
  '/api/transactions': data.transactions,
  '/api/months': data.months,
  '/api/plan': data.plan,
  '/api/accounts': data.accounts,
  '/api/transfers': data.transfers,
  '/api/cash-edits': data.cashEdits,
  '/api/cycle': data.cycle,
  '/api/categories': data.categories,
  '/api/bank-load': data.bankLoad,
  '/api/salaries/salary-1': data.salary,
};

// Every request is answered here or refused: nothing reaches a backend or another host.
async function fakeApi(page: Page, baseURL: string): Promise<string[]> {
  const unanswered: string[] = [];
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== new URL(baseURL).origin) {
      unanswered.push(url.href);
      return route.abort();
    }
    if (!url.pathname.startsWith('/api/')) return route.continue();
    const body = ANSWERS[url.pathname];
    if (body === undefined || route.request().method() !== 'GET') {
      unanswered.push(route.request().method() + ' ' + url.pathname);
      return route.fulfill({ status: 404, json: { detail: 'no fixture' } });
    }
    return route.fulfill({ json: body });
  });
  return unanswered;
}

async function settle(page: Page) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  });
}

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.locator('h1').first()).toBeVisible();
  await expect(page.getByRole('status').filter({ hasText: 'Loading' })).toHaveCount(0);
  await page.waitForLoadState('networkidle');
  await settle(page);
}

// The phone layout of This cycle keeps categories closed.
async function openRows(page: Page) {
  for (const selector of ['button.more-btn', 'button.row-open[aria-expanded="false"]']) {
    const buttons = page.locator(selector);
    while (await buttons.count()) await buttons.first().click();
  }
}

type Seen = Finding & { width: string };

async function measure(page: Page, width: number, height: number, sidebar: string, into: Seen[]) {
  await page.setViewportSize({ width, height });
  await settle(page);
  await openRows(page);
  await settle(page);
  for (const f of await page.evaluate(findLayoutFaults)) {
    // The approved phone card keeps the amount centred beside both lines. At 375 to 390 an account name of 30+ letters next to a
    // 7-digit amount and an MCC gets a narrow column: many lines, but nothing covered.
    if (f.rule === 'squeezed' && width >= 375 && width <= 390 && f.a.includes('col-account')) continue;
    into.push({ ...f, width: width + sidebar });
  }
}

// One line per pair of texts, with every width it shows at and the largest overlap.
function report(pageName: string, engine: string, seen: Seen[]): string {
  const byPair = new Map<string, { widths: Set<string>; px: number }>();
  for (const f of seen) {
    // an overlap has no order: one line for the pair
    const [a, b] = f.rule === 'overlap' ? [f.a, f.b].sort() : [f.a, f.b];
    const key = f.rule + ': ' + a + ' / ' + b;
    const row = byPair.get(key) ?? { widths: new Set<string>(), px: 0 };
    row.widths.add(f.width);
    row.px = Math.max(row.px, f.px);
    byPair.set(key, row);
  }
  return [...byPair].map(([key, row]) => `${pageName} [${engine}] widths ${[...row.widths].join(', ')} | ${key} | up to ${row.px}px`).join('\n');
}

for (const { name, path } of PAGES) {
  test(`no text over text: ${name}`, async ({ page, baseURL }, info) => {
    const unanswered = await fakeApi(page, baseURL!);
    const seen: Seen[] = [];
    await open(page, path);
    // an empty page has no overlap either: the made-up names must be there
    await expect(page.locator('main').getByText(/Imaginary|Household|Вигадан/).filter({ visible: true }).first()).toBeVisible();
    for (const [width, height] of SIZES) await measure(page, width, height, '', seen);
    // the sidebar collapsed, on two widths
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.getByRole('button', { name: 'Collapse sidebar' }).click();
    await measure(page, 768, 1024, ' collapsed', seen);
    await measure(page, 1024, 768, ' collapsed', seen);

    await info.attach('findings', { body: JSON.stringify(seen), contentType: 'application/json' });
    expect(unanswered, 'requests with no fixture').toEqual([]);
    expect(seen.length, `\n${report(name, info.project.name, seen)}\n`).toBe(0);
  });
}

test('the rule fails on an overlap, a spill, a cut chip, a two-line chip and squeezed text', async ({ page }) => {
  await page.setContent(`
    <style>body { font: 16px/20px monospace } span, button { position: absolute; white-space: nowrap }
      table { table-layout: fixed; width: 200px; position: absolute; top: 100px } td { white-space: nowrap; padding: 0 }</style>
    <span style="left:0;top:0">first text</span><span style="left:40px;top:0">second text</span>
    <table><tr><td>a description far too long for this cell</td><td>account</td></tr></table>
    <div style="position:absolute;top:150px;width:20px;height:20px;overflow:hidden"><button style="position:static">cut button</button></div>
    <div style="position:absolute;top:200px;width:50px"><div class="chip" style="white-space:normal">two lines</div></div>
    <div style="position:absolute;top:260px;width:2em;overflow-wrap:anywhere">unbroken</div>`);
  const rules = (await page.evaluate(findLayoutFaults)).map((f) => f.rule);
  expect(new Set(rules)).toEqual(new Set(['overlap', 'out-of-cell', 'cut', 'two-lines', 'squeezed']));
});

test('the rule passes a page with no fault', async ({ page }) => {
  await page.setContent(`
    <style>body { font: 16px/20px monospace } table { table-layout: fixed; width: 300px }
      td { overflow: hidden; text-overflow: ellipsis; white-space: nowrap }</style>
    <p><span>first text</span> <span>second text</span></p>
    <table><tr><td>a description far too long for this cell</td><td>account</td></tr></table>
    <div class="chip">Edited</div> <button>Undo</button>
    <!-- short words on many lines in a narrow box, and a long word broken in a wide one -->
    <div style="width:2em">a b c d e f</div>
    <div style="width:6em;overflow-wrap:anywhere">supercalifragilisticexpialidocious</div>
    <span style="position:absolute;top:0;left:0;clip-path:inset(50%)">for screen readers</span>
    <span style="position:absolute;top:0;left:0;visibility:hidden">hidden</span>`);
  expect(await page.evaluate(findLayoutFaults)).toEqual([]);
});

const SHOTS = process.env.SHOTS;

test('screenshots of Transactions', async ({ page, baseURL }, info) => {
  test.skip(!SHOTS, 'only with SHOTS=<dir>');
  await fakeApi(page, baseURL!);
  await open(page, '/transactions');
  for (const theme of ['light', 'dark']) {
    // the attribute on <html> is the live theme (src/theme.ts)
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const [width, height] of SIZES.filter(([w]) => [390, 768, 834, 844, 1024, 1440].includes(w))) {
      await page.setViewportSize({ width, height });
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/transactions-${width}-${theme}-${info.project.name}.png`, fullPage: true });
    }
  }
});
