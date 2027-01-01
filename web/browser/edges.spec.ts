// MF-56/T6: wide tables fade where there is more, and nothing sits under the device's edges. Made-up data only.
import { expect, test, type Locator, type Page } from '@playwright/test';
import * as data from './fixtures';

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

// the bottom one is bigger than the 24px the toast keeps anyway
const INSET = { top: 32, bottom: 34 };

// fades and inset overrides are checked in Chromium: the override is a DevTools protocol call
test.skip(({ browserName }) => browserName !== 'chromium', 'Chromium only');

// Every request is answered here or refused: nothing reaches a backend or another host.
async function open(page: Page, baseURL: string, path: string, width: number, height: number) {
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== new URL(baseURL).origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    if (route.request().method() === 'PUT' && url.pathname === '/api/plan/closed') return route.fulfill({ json: { updated: 1 } });
    const body = ANSWERS[url.pathname];
    if (body === undefined || route.request().method() !== 'GET') return route.fulfill({ status: 404, json: { detail: 'no fixture' } });
    return route.fulfill({ json: body });
  });
  await page.setViewportSize({ width, height });
  await page.goto(path);
  await expect(page.locator('h1').first()).toBeVisible();
  await expect(page.getByRole('status').filter({ hasText: 'Loading' })).toHaveCount(0);
  await page.waitForLoadState('networkidle');
  await frames(page);
}

const frames = (page: Page) =>
  page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  });

const OVERVIEW = '[aria-labelledby="months-overview"] .data-table-wrap';
const PLAN = '[aria-labelledby="plan-ahead"] .data-table-wrap';

const fades = (wrap: Locator) =>
  wrap.evaluate((el) => {
    const s = getComputedStyle(el);
    return { left: s.getPropertyValue('--fade-left').trim(), right: s.getPropertyValue('--fade-right').trim() };
  });

// Makes the table wider than its card.
async function widen(page: Page, wrap: Locator) {
  await wrap.locator('table').evaluate((t) => { (t as HTMLElement).style.minWidth = '3000px'; });
  await frames(page);
  expect(await wrap.evaluate((el) => el.scrollWidth - el.clientWidth), 'the table is wider than its card').toBeGreaterThan(200);
}

// to: 0 is the start, 1 the end
async function scroll(page: Page, wrap: Locator, to: number) {
  await wrap.evaluate((el, t) => { el.scrollLeft = (el.scrollWidth - el.clientWidth) * t; }, to);
  await frames(page);
}

async function expectFades(wrap: Locator, left: boolean, right: boolean) {
  const got = await fades(wrap);
  for (const [side, shown] of [['left', left], ['right', right]] as const) {
    if (shown) expect(parseFloat(got[side]) || 0, `--fade-${side} is "${got[side]}"`).toBeGreaterThan(0);
    else expect(got[side], `--fade-${side}`).toBe('0px');
  }
}

test('a table that fits has no fade', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/months', 1440, 900);
  const wrap = page.locator(OVERVIEW);
  expect(await wrap.evaluate((el) => el.scrollWidth - el.clientWidth), 'the table fits').toBeLessThanOrEqual(0);
  await expectFades(wrap, false, false);
});

for (const [name, at, left, right] of [
  ['at the start fades only on the right', 0, false, true],
  ['in the middle fades on both sides', 0.5, true, true],
  ['at the end fades only on the left', 1, true, false],
] as const) {
  test(`a wider table ${name}`, async ({ page, baseURL }) => {
    await open(page, baseURL!, '/months', 1440, 900);
    const wrap = page.locator(OVERVIEW);
    await widen(page, wrap);
    await scroll(page, wrap, at);
    await expectFades(wrap, left, right);
  });
}

for (const [width, height] of [[1440, 900], [390, 844]] as const) {
  test(`the Plan table never fades on the left, at ${width}`, async ({ page, baseURL }) => {
    await open(page, baseURL!, '/plan', width, height);
    const wrap = page.locator(PLAN);
    await widen(page, wrap);
    for (const at of [0, 0.5, 1]) {
      await scroll(page, wrap, at);
      await expectFades(wrap, false, at < 1);
    }
  });
}

test('the Months table with a pinned column does not fade on the left, at 390', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/months', 390, 844);
  const wrap = page.locator(OVERVIEW);
  await widen(page, wrap);
  for (const at of [0, 0.5, 1]) {
    await scroll(page, wrap, at);
    await expectFades(wrap, false, at < 1);
  }
});

test('a click at the faded right edge reaches the cell under it', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/months', 1440, 900);
  const wrap = page.locator(OVERVIEW);
  await widen(page, wrap);
  await scroll(page, wrap, 0);
  expect(parseFloat((await fades(wrap)).right) || 0, 'the right edge is faded').toBeGreaterThan(0);
  const hit = await wrap.evaluate((el) => {
    const cell = el.querySelector('tbody td')!;
    cell.scrollIntoView({ block: 'center', inline: 'nearest' });
    const row = cell.getBoundingClientRect();
    const found = document.elementFromPoint(el.getBoundingClientRect().right - 4, row.top + row.height / 2);
    return { inTable: !!found && el.querySelector('table')!.contains(found), tag: found?.tagName };
  });
  expect(hit.inTable, `hit ${hit.tag}`).toBe(true);
});

// The first thing the main column shows, which may sit above the heading.
const firstInMain = (page: Page) => page.locator('main.main > *').filter({ visible: true }).first();

// The app adds viewport-fit=cover itself, so env() has the insets there; the same here.
async function insets(page: Page) {
  await page.evaluate(() => { document.querySelector('meta[name="viewport"]')!.setAttribute('content', 'width=device-width, initial-scale=1, viewport-fit=cover'); });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Emulation.setSafeAreaInsetsOverride', { insets: INSET });
  await frames(page);
  const seen = await page.evaluate(() => {
    const probe = document.body.appendChild(document.createElement('div'));
    probe.style.cssText = 'position:fixed;padding:env(safe-area-inset-top) 0 env(safe-area-inset-bottom)';
    const s = getComputedStyle(probe);
    const out = { top: parseFloat(s.paddingTop), bottom: parseFloat(s.paddingBottom) };
    probe.remove();
    return out;
  });
  expect(seen, 'the override reaches env()').toEqual(INSET);
}

async function expectSafe(page: Page, what: Locator, name: string) {
  await expect(what, name).toBeVisible();
  const box = (await what.boundingBox())!;
  expect.soft(box.y, name + ' top').toBeGreaterThanOrEqual(INSET.top);
  expect.soft(box.y + box.height, name + ' bottom').toBeLessThanOrEqual(page.viewportSize()!.height - INSET.bottom);
}

test('the sidebar starts below the top inset', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/transactions', 1440, 900);
  await insets(page);
  await expectSafe(page, page.locator('.sidebar .brand'), 'sidebar brand');
});

test('the page heading starts below the top inset', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/transactions', 1440, 900);
  await insets(page);
  await expectSafe(page, firstInMain(page), 'first thing in the main column');
  await expectSafe(page, page.locator('main h1').first(), 'heading');
});

test('the first line and the heading start below the top inset at 390', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/transactions', 390, 844);
  await insets(page);
  await expectSafe(page, page.locator('.topbar .brand'), 'top bar brand');
  await expectSafe(page, page.locator('main h1').first(), 'heading');
});

test('the tab bar buttons stay above the bottom inset at 390', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/transactions', 390, 844);
  await insets(page);
  const links = page.locator('.tabbar .nav-link');
  expect(await links.count()).toBeGreaterThan(0);
  for (const link of await links.all()) await expectSafe(page, link, 'tab ' + (await link.innerText()));
});

test('a toast stays inside the safe area', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/', 1440, 900);
  await insets(page);
  await page.getByRole('button', { name: /^Close\b/ }).filter({ visible: true }).first().click();
  await expectSafe(page, page.locator('.toast'), 'toast');
});

test('an open modal stays inside the safe area, even at full height', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/transactions', 1440, 900);
  await insets(page);
  await page.locator('[aria-labelledby="tx-review"] tbody tr').first().locator('td').first().click();
  const dialog = page.locator('.modal-backdrop [role="dialog"]');
  await expect(dialog).toBeVisible();
  // stretched over the backdrop's whole content box, as a long dialog would be
  await page.locator('.modal-backdrop').evaluate((el) => { (el as HTMLElement).style.placeItems = 'stretch center'; });
  await expectSafe(page, dialog, 'modal');
});

test('with no insets the page and the sidebar are where a plain browser puts them', async ({ page, baseURL }) => {
  await open(page, baseURL!, '/transactions', 1440, 900);
  const at = await page.evaluate(() => {
    const y = (s: string) => document.querySelector(s)!.getBoundingClientRect().y;
    const pad = (s: string) => getComputedStyle(document.querySelector(s)!).paddingTop;
    return {
      sidebarPad: pad('.sidebar'), mainPad: pad('.main'),
      brand: y('.sidebar .brand') - y('.sidebar'),
      first: [...document.querySelector('.main')!.children].find((c) => c.getClientRects().length)!.getBoundingClientRect().y - y('.main'),
      strip: parseFloat(getComputedStyle(document.body, '::before').height) || 0,
    };
  });
  // 37: the padding, and 17px for the line the top bar's hidden theme toggle takes on a wide screen
  expect(at).toEqual({ sidebarPad: '16px', mainPad: '20px', brand: 16, first: 37, strip: 0 });
});
