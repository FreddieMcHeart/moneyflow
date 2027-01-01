// The app version line: where it shows at phone and desktop widths. Made-up data only.
import { expect, test, type Page } from '@playwright/test';
import * as data from './fixtures';

const ANSWERS: Record<string, unknown> = {
  '/api/meta': data.meta,
  '/api/transactions': data.transactions,
  '/api/transfers': data.transfers,
  '/api/cash-edits': data.cashEdits,
  '/api/accounts': data.accounts,
  '/api/categories': data.categories,
  '/api/bank-load': data.bankLoad,
};

// Every request is answered here or refused: nothing reaches a backend or another host.
async function open(page: Page, baseURL: string, width: number, height: number) {
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== new URL(baseURL).origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    const body = ANSWERS[url.pathname];
    if (body === undefined) return route.fulfill({ status: 404, json: { detail: 'no fixture' } });
    return route.fulfill({ json: body });
  });
  await page.setViewportSize({ width, height });
  await page.goto('/transactions');
  await expect(page.locator('h1').first()).toBeVisible();
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => document.fonts.ready);
}

const inMain = (page: Page) => page.locator('main.main > .app-version:last-child');
const inSidebar = (page: Page) => page.locator('.sidebar-bottom > .app-version:last-child');

for (const [width, height] of [[390, 844], [639, 360]] as const) {
  test(`${width}x${height}: the line under the page is visible, centred and clear of the tab bar`, async ({ page, baseURL }) => {
    await open(page, baseURL!, width, height);
    await expect(inMain(page)).toHaveText('Version 0.100.0');
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await expect(inMain(page)).toBeInViewport();
    await expect(inSidebar(page)).toBeHidden();
    // the text's own box: the paragraph is as wide as the page whatever its alignment
    const { centre, bottom, pageCentre } = await inMain(page).evaluate((el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const r = range.getBoundingClientRect();
      return { centre: r.left + r.width / 2, bottom: r.bottom, pageCentre: document.documentElement.clientWidth / 2 };
    });
    expect(Math.abs(centre - pageCentre)).toBeLessThanOrEqual(2);
    const tabbar = (await page.locator('.tabbar').boundingBox())!;
    expect(bottom).toBeLessThanOrEqual(tabbar.y);
  });
}

for (const [width, height] of [[640, 360], [1440, 900]] as const) {
  test(`${width}x${height}: only the sidebar line is visible`, async ({ page, baseURL }) => {
    await open(page, baseURL!, width, height);
    await expect(inSidebar(page)).toHaveText('Version 0.100.0');
    await inSidebar(page).scrollIntoViewIfNeeded();
    await expect(inSidebar(page)).toBeVisible();
    await expect(inMain(page)).toHaveCount(1);
    await expect(inMain(page)).toBeHidden();
  });
}

for (const [width, height] of [[768, 1024], [1440, 900]] as const) {
  test(`${width}x${height} collapsed: the number does not overflow the sidebar`, async ({ page, baseURL }) => {
    await open(page, baseURL!, width, height);
    await page.getByRole('button', { name: 'Collapse sidebar' }).click();
    await expect(inSidebar(page)).toHaveText('Version 0.100.0');
    await expect(inSidebar(page)).toBeVisible();
    await expect.poll(async () => (await page.locator('aside.sidebar').boundingBox())!.width).toBe(64);
    const { left, right, aside, spill } = await inSidebar(page).evaluate((el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const r = range.getBoundingClientRect();
      const a = el.closest('aside')!.getBoundingClientRect();
      return { left: r.left, right: r.right, aside: { left: a.left, right: a.right }, spill: el.scrollWidth - el.clientWidth };
    });
    expect(left).toBeGreaterThanOrEqual(aside.left);
    expect(right).toBeLessThanOrEqual(aside.right);
    expect(spill).toBeLessThanOrEqual(0);
  });
}

for (const height of [560, 582, 615, 616]) {
  test(`1440x${height}: a low window still shows at least three balance lines`, async ({ page, baseURL }) => {
    await open(page, baseURL!, 1440, height);
    await expect(inSidebar(page)).toHaveText('Version 0.100.0');
    const shown = await page.locator('.side-bal-lines').evaluate((el) => {
      const box = el.getBoundingClientRect();
      return [...el.querySelectorAll('.side-bal-line')].filter((l) => l.getBoundingClientRect().bottom <= box.bottom + 1).length;
    });
    expect(shown).toBeGreaterThanOrEqual(3);
  });
}
