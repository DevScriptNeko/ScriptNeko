"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = 'http://127.0.0.1:20136';
const account = '/api/v1/account';
const oldPassword = 'synthetic-old-password';
const newPassword = 'synthetic-new-password';
async function createUser(page, username) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + '/');
  return page.evaluate(async ({
    username,
    password
  }) => scriptNekoApi.request('/api/v1/users', {
    json: {
      username,
      password,
      role: 'translator'
    }
  }), {
    username,
    password: oldPassword
  });
}
async function login(page, username, password) {
  await page.goto(origin + '/login');
  await page.locator('[name=username]').fill(username);
  await page.locator('[name=password]').fill(password);
  await page.locator('button[type=submit]').click();
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
  await page.waitForFunction(() => window.scriptNekoApi);
}
async function change(page, password = oldPassword) {
  return page.evaluate(({
    account,
    password,
    replacement
  }) => scriptNekoApi.result(account + '/password', {
    json: {
      current_password: password,
      new_password: replacement
    }
  }), {
    account,
    password,
    replacement: newPassword
  });
}
test('own account uses real login, wrong password preserves session and rotation revokes both browsers', async ({
  page,
  browser
}) => {
  const user = await createUser(page, 'self-account-browser');
  const first = await browser.newContext();
  const second = await browser.newContext();
  try {
    const tab = await first.newPage();
    const other = await second.newPage();
    await login(tab, user.username, oldPassword);
    await login(other, user.username, oldPassword);
    const read = await tab.request.get(origin + account);
    expect(await read.json()).toEqual({
      id: user.id,
      username: user.username,
      role: 'translator'
    });
    expect(read.headers()['set-cookie']).toBeUndefined();
    expect(await change(tab, 'incorrect')).toMatchObject({
      success: false,
      code: 'forbidden'
    });
    expect((await tab.request.get(origin + account)).status()).toBe(200);
    const saved = tab.waitForResponse(r => r.url() === origin + account + '/password');
    expect(await change(tab)).toEqual({
      success: true,
      requires_login: true
    });
    expect((await saved).headers()['set-cookie']).toBeUndefined();
    expect((await other.request.get(origin + account)).status()).toBe(401);
    expect((await tab.request.get(origin + account)).status()).toBe(401);
    await tab.goto(origin + '/login');
    await tab.locator('[name=username]').fill(user.username);
    await tab.locator('[name=password]').fill(oldPassword);
    const rejected = tab.waitForResponse(r => r.url() === origin + '/api/v1/session/login' && r.request().method() === 'POST');
    await tab.locator('button[type=submit]').click();
    expect((await rejected).status()).toBe(401);
    await expect(tab).toHaveURL(origin + '/login');
    await expect(tab.locator('[name=password]')).toBeVisible();
    expect((await tab.request.get(origin + account)).status()).toBe(401);
    await login(tab, user.username, newPassword);
    expect((await tab.request.get(origin + account)).status()).toBe(200);
  } finally {
    await first.close();
    await second.close();
  }
});
test('lost password response is not retried and fresh login resolves the committed result', async ({
  page,
  browser
}) => {
  const user = await createUser(page, 'self-account-lost-response');
  const context = await browser.newContext();
  try {
    const tab = await context.newPage();
    await login(tab, user.username, oldPassword);
    let writes = 0;
    await tab.route('**/api/v1/account/password', async route => {
      writes++;
      const committed = await route.fetch();
      expect(committed.status()).toBe(200);
      await route.abort('failed');
    });
    expect(await change(tab)).toMatchObject({
      success: false,
      uncertain: true,
      code: 'network_error'
    });
    expect(writes).toBe(1);
    expect((await tab.request.get(origin + account)).status()).toBe(401);
    await login(tab, user.username, newPassword);
    expect((await tab.request.get(origin + account)).status()).toBe(200);
    const storage = await context.storageState();
    expect(JSON.stringify(storage)).not.toContain(oldPassword);
    expect(JSON.stringify(storage)).not.toContain(newPassword);
  } finally {
    await context.close();
  }
});
test('delayed successful password response leaves a newer login cookie intact', async ({
  page,
  browser
}) => {
  const user = await createUser(page, 'self-account-delayed-response');
  const context = await browser.newContext();
  let release;
  const wait = new Promise(resolve => {
    release = resolve;
  });
  try {
    const tab = await context.newPage();
    const newer = await context.newPage();
    await login(tab, user.username, oldPassword);
    let committed;
    const confirmation = new Promise(resolve => {
      committed = resolve;
    });
    await tab.route('**/api/v1/account/password', async route => {
      const response = await route.fetch();
      committed(response.status());
      await wait;
      await route.fulfill({
        response
      });
    });
    const pending = change(tab);
    expect(await confirmation).toBe(200);
    await login(newer, user.username, newPassword);
    const cookies = await context.cookies();
    release();
    expect(await pending).toEqual({
      success: true,
      requires_login: true
    });
    expect(await context.cookies()).toEqual(cookies);
    expect((await newer.request.get(origin + account)).status()).toBe(200);
  } finally {
    release();
    await context.close();
  }
});
