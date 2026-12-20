"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const base = '/api/v1/session';
async function form(page) {
  await page.goto(origin + '/login');
  await page.locator('[name=username]').fill('fixture-member');
  await page.locator('[name=password]').fill('fixture-only-member-password');
}
async function login(page) {
  await form(page);
  await page.locator('button[type=submit]').click();
  await expect(page).toHaveURL(origin + '/my-projects');
  await page.waitForLoadState('domcontentloaded');
  await page.waitForFunction(() => window.scriptNekoApi);
}
async function logout(page) {
  const menu=page.locator('details.v3-account-menu');
  if(!await menu.evaluate(node=>node.open))await menu.locator('summary').click();
  await menu.locator('[data-session-command=logout] button').click();
}
test('mobile login and logout use v1 and copied cookies lose access', async ({
  page,
  browser
}) => {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await login(page);
  const copy = await browser.newContext({
    storageState: await page.context().storageState()
  });
  try {
    expect((await copy.request.get(origin + '/api/v1/account')).status()).toBe(200);
    await logout(page);
    await expect(page).toHaveURL(origin + '/login');
    expect((await copy.request.get(origin + '/api/v1/account')).status()).toBe(401);
    expect(await (await page.request.get(origin + base)).json()).toEqual({
      authenticated: false,
      user: null
    });
  } finally {
    await copy.close();
  }
});
test('login blocks double submit, reports wrong password and never stores secrets', async ({
  page
}) => {
  await form(page);
  await page.locator('[name=password]').fill('incorrect');
  let release;
  const wait = new Promise(resolve => {
    release = resolve;
  });
  let count = 0;
  await page.route('**/api/v1/session/login', async route => {
    count++;
    await wait;
    await route.continue();
  });
  await page.locator('button[type=submit]').click();
  try {
    await expect(page.locator('button[type=submit]')).toBeDisabled();
    await page.locator('[data-session-command=login]').evaluate(form => form.requestSubmit());
  } finally {
    release();
  }
  await expect(page.locator('[role=alert]')).toContainText('Invalid username or password');
  expect(count).toBe(1);
  await expect(page.locator('[name=password]')).toHaveValue('');
  await expect(page.locator('[name=username]')).toHaveValue('fixture-member');
  expect(JSON.stringify(await page.context().storageState())).not.toContain('incorrect');
});
test('lost login acknowledgement asks for explicit recovery and does not repeat password', async ({
  page
}) => {
  await form(page);
  let count = 0;
  await page.route('**/api/v1/session/login', async route => {
    count++;
    expect((await route.fetch()).status()).toBe(200);
    await route.abort('failed');
  });
  await page.locator('button[type=submit]').click();
  await expect(page.locator('[role=alert]')).toContainText('Reload to check your session');
  await expect(page.locator('[name=password]')).toHaveValue('');
  expect(count).toBe(1);
  // Playwright's route.fetch shares cookies; when no cookie reached the browser,
  // a fresh GET /login instead supplies a new one-use form (covered by HTTP).
  await page.unroute('**/api/v1/session/login');
  await page.goto(origin + '/login');
  await expect(page).toHaveURL(origin + '/my-projects');
});
test('late logout response cannot delete a newer login cookie', async ({
  page
}) => {
  await login(page);
  let release, committed;
  const wait = new Promise(resolve => {
    release = resolve;
  });
  const done = new Promise(resolve => {
    committed = resolve;
  });
  const other = await page.context().newPage();
  await page.route('**/api/v1/session/logout', async route => {
    const response = await route.fetch();
    committed(response.status());
    await wait;
    await route.fulfill({
      response
    });
  });
  try {
    await logout(page);
    expect(await done).toBe(200);
    await login(other);
    const cookies = await page.context().cookies();
    release();
    await expect(page).toHaveURL(origin + '/my-projects');
    expect(await page.context().cookies()).toEqual(cookies);
    expect((await other.request.get(origin + '/api/v1/account')).status()).toBe(200);
  } finally {
    release();
    await other.close();
  }
});
test('delayed login acknowledgement cannot revive a session already logged out', async ({
  page
}) => {
  await form(page);
  let release, committed;
  const wait = new Promise(resolve => {
    release = resolve;
  });
  const done = new Promise(resolve => {
    committed = resolve;
  });
  await page.route('**/api/v1/session/login', async route => {
    const response = await route.fetch();
    committed(response.status());
    await wait;
    await route.fulfill({
      response
    });
  });
  const other = await page.context().newPage();
  try {
    await page.locator('button[type=submit]').click();
    expect(await done).toBe(200);
    await other.goto(origin + '/my-projects');
    await logout(other);
    await expect(other).toHaveURL(origin + '/login');
    release();
    await expect(page.locator('[name=password]')).toHaveValue('');
    await expect(page.locator('button[type=submit]')).toBeEnabled();
    expect((await page.request.get(origin + '/api/v1/account')).status()).toBe(401);
  } finally {
    release();
    await other.close();
  }
});
