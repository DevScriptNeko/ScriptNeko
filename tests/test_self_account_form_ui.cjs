"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const password = 'synthetic-form-old';
const replacement = 'synthetic-form-new';
const dialog = page => page.locator('#self-account-dialog');
async function admin(page) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
}
async function member(page, info) {
  // Keep the admin editor's pending responses out of the member's login session.
  const username = 'form-' + info.workerIndex + '-' + Date.now();
  const context = await page.context().browser().newContext();
  try {
    await require('./editor_ui_public.cjs').installPublic(context);
    const owner = await context.newPage();
    await admin(owner);
    await owner.evaluate(({username, password}) => scriptNekoApi.request('/api/v1/users', {
      json: {username, password, role: 'translator'}
    }), {username, password});
  } finally {
    await context.close();
  }
  await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  await page.setViewportSize({
    width: 320,
    height: 640
  });
  await page.goto(origin + '/login');
  await page.locator('[name=username]').fill(username);
  await page.locator('[name=password]').fill(password);
  await page.locator('button[type=submit]').click();
  await expect(page).toHaveURL(origin + '/my-projects');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  return username;
}
async function accountLauncher(page) {
  const surface=await page.locator('html').getAttribute('data-neko-page');
  if(surface==='index'||surface==='my_projects') {
    const menu=page.locator('.v3-account-menu:visible');
    await expect(menu).toBeVisible();
    if(await menu.getAttribute('open')===null)await menu.locator('summary').click();
  }
  const selector=['index','my_projects'].includes(surface)?'.v3-account-menu:visible [data-account-open]':surface==='translator'?'.btn-logout[data-account-open]':'#user-dropdown [data-account-open]';
  return page.locator(selector);
}
async function open(page) {
  await (await accountLauncher(page)).click();
  await expect(dialog(page)).toBeVisible();
  await expect(dialog(page).locator('[type=submit]')).toBeEnabled();
}
async function fill(page, current = password, confirmation = replacement) {
  await dialog(page).locator('[name=current_password]').fill(current);
  await dialog(page).locator('[name=new_password]').fill(replacement);
  await dialog(page).locator('[name=confirmation]').fill(confirmation);
}
async function emptySecrets(page) {
  for (const field of ['current_password', 'new_password', 'confirmation']) await expect(dialog(page).locator(`[name=${field}]`)).toHaveValue('');
  const stored = await page.evaluate(() => JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)]));
  expect(stored).not.toContain(password);
  expect(stored).not.toContain(replacement);
}
test('own-password form opens from dashboard, translator and mobile editor with focus and theme support', async ({
  page
}, info) => {
  await admin(page);
  for (const path of ['/', '/translator/Fixture/', '/editor/Fixture/']) {
    await page.setViewportSize({
      width: 390,
      height: 844
    });
    await page.goto(origin + path);
    if (path.startsWith('/editor/')) {
      await page.evaluate(() => scriptNekoTestDOM.ready());
      await page.locator('#mobile-tools-toggle').click();
      await page.locator('#user-avatar-btn').click();
    }
    await open(page);
    await fill(page);
    for (const width of [320, 844, 1280]) for (const mode of ['dark', 'light']) {
      await page.setViewportSize({
        width,
        height: 640
      });
      await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
      expect(await dialog(page).evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      const box = await dialog(page).boundingBox();
      expect(box.x).toBeGreaterThanOrEqual(10);
      expect(box.y).toBeGreaterThanOrEqual(10);
      await dialog(page).locator('[name=current_password]').focus();
      await page.keyboard.press('Tab');
      await expect(dialog(page).locator('[name=new_password]')).toBeFocused();
      if (width === 320 && path.startsWith('/editor/')) await page.screenshot({
        path: info.outputPath('password-' + mode + '.png'),
        animations: 'disabled'
      });
    }
    await page.keyboard.press('Escape');
    await expect(dialog(page)).not.toBeVisible();
    await emptySecrets(page);
    if (path.startsWith('/editor/')) await expect(page.locator('#user-avatar-btn')).toBeFocused();
  }
});
test('guest editor does not offer an account password form', async ({
  page,
  browser
}) => {
  await admin(page);
  await page.evaluate(() => scriptNekoApi.request('/__fixture_guest', {
    json: {}
  }));
  const guest = await browser.newContext();
  try {
    await guest.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
    const tab = await guest.newPage();
    await tab.goto(origin + '/editor/GuestFixture/');
    const projectId = await tab.evaluate(() => JSON.parse(document.getElementById('page-bootstrap').textContent).projectId);
    await tab.locator('#password-input').fill('fixture-guest-password');
    await tab.locator('#submit-btn').click();
    await tab.waitForURL(origin + '/editor/GuestFixture/?project_id=' + encodeURIComponent(projectId));
    await tab.evaluate(() => scriptNekoTestDOM.ready());
    await expect(tab.locator('[data-account-open]')).toHaveCount(0);
    expect((await tab.request.get(origin + '/api/v1/account')).status()).toBe(401);
  } finally {
    await guest.close();
  }
});
test('member form validates confirmation, rejects wrong password and changes own password', async ({
  page
}, info) => {
  const username = await member(page, info);
  await open(page);
  let writes = 0;
  page.on('request', r => {
    if (r.url().endsWith('/api/v1/account/password')) writes++;
  });
  await fill(page, password, 'different-confirmation');
  await dialog(page).locator('[type=submit]').click();
  await expect(dialog(page).locator('[role=status]')).toContainText('do not match');
  expect(writes).toBe(0);
  await fill(page, 'wrong-password');
  await dialog(page).locator('[type=submit]').click();
  await expect(dialog(page).locator('[role=status]')).toContainText('rejected');
  await emptySecrets(page);
  await fill(page);
  await dialog(page).locator('[type=submit]').click();
  await expect(dialog(page).locator('[role=status]')).toContainText('Password changed');
  await expect(dialog(page).locator('[type=submit]')).toBeDisabled();
  await emptySecrets(page);
  expect(writes).toBe(2);
  expect((await page.request.get(origin + '/api/v1/account')).status()).toBe(401);
  await dialog(page).locator('[data-account-login]').click();
  await page.locator('[name=username]').fill(username);
  await page.locator('[name=password]').fill(replacement);
  await page.locator('button[type=submit]').click();
  await expect(page).toHaveURL(origin + '/my-projects');
});
test('lost committed response checks session and never repeats the password command', async ({
  page
}, info) => {
  await member(page, info);
  await open(page);
  let writes = 0;
  await page.route('**/api/v1/account/password', async route => {
    writes++;
    expect((await route.fetch()).status()).toBe(200);
    await route.abort();
  });
  await fill(page);
  await dialog(page).locator('[type=submit]').click();
  await expect(dialog(page).locator('[role=status]')).toContainText('try signing in with the new password');
  await expect(dialog(page).locator('[data-account-login]')).toBeVisible();
  await expect(dialog(page).locator('[type=submit]')).toBeDisabled();
  expect(writes).toBe(1);
  await emptySecrets(page);
});
test('pending change survives close and reopen without duplicate submission or stale feedback', async ({
  page
}, info) => {
  await member(page, info);
  await open(page);
  let release,
    received = false,
    writes = 0;
  await page.route('**/api/v1/account/password', async route => {
    writes++;
    const response = await route.fetch();
    received = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  try {
    await fill(page);
    await dialog(page).locator('[type=submit]').click();
    await expect.poll(() => received).toBe(true);
    await dialog(page).locator('form').evaluate(form => form.requestSubmit());
    await page.keyboard.press('Escape');
    await (await accountLauncher(page)).click();
    await expect(dialog(page).locator('[type=submit]')).toBeDisabled();
    await emptySecrets(page);
    release();
    await expect(dialog(page).locator('[data-account-login]')).toBeVisible();
    await expect(dialog(page).locator('[role=status]')).not.toContainText('Password changed');
    expect(writes).toBe(1);
  } finally {
    release?.();
  }
});
test('uncertain uncommitted change requires session check and explicit re-entry', async ({
  page
}, info) => {
  await member(page, info);
  await open(page);
  let writes = 0;
  await page.route('**/api/v1/account/password', route => {
    writes++;
    return route.abort();
  });
  await page.route('**/api/v1/account', route => route.fulfill({
    status: 503,
    json: {
      error: 'Synthetic read failure'
    }
  }), {
    times: 1
  });
  await fill(page);
  await dialog(page).locator('[type=submit]').click();
  await expect(dialog(page).locator('[data-account-retry]')).toBeVisible();
  await expect(dialog(page).locator('[type=submit]')).toBeDisabled();
  await emptySecrets(page);
  await dialog(page).locator('[data-account-retry]').click();
  await expect(dialog(page).locator('[role=status]')).toContainText('still active');
  await expect(dialog(page).locator('[type=submit]')).toBeEnabled();
  expect(writes).toBe(1);
});
