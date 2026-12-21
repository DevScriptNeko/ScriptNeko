"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const fs = require('node:fs/promises');
const {chooseEditorExport, exportChoice} = require('./editor_ui_exports.cjs');
const {
  installProjectFixtures
} = require('./project_identity_ui_helpers.cjs');
test.beforeEach(async ({
  page
}) => installProjectFixtures(page));
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const guestProjects = new WeakMap();
async function editorEntered(guest) {
  await guest.waitForURL(origin + '/editor/GuestFixture/?project_id=' + encodeURIComponent(guestProjects.get(guest)));
}
async function setup(page, browser) {
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_guest', {
    json: {}
  }))).fixture).toBe(true);
  const context = await browser.newContext({
    viewport: {
      width: 390,
      height: 844
    }
  });
  await context.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  const guest = await context.newPage();
  await guest.goto(origin + '/editor/GuestFixture/');
  await expect(guest.locator('#access-form')).toBeVisible();
  guestProjects.set(guest, await guest.evaluate(() => JSON.parse(document.getElementById('page-bootstrap').textContent).projectId));
  return {
    context,
    guest
  };
}
async function login(guest, password = 'fixture-guest-password') {
  await guest.locator('#password-input').fill(password);
  await guest.locator('#submit-btn').click();
}
async function policy(page, route, data) {
  const result = await page.evaluate(async ({
    route,
    data
  }) => {
    const projectId = await fixtureProjectId('GuestFixture');
    const url = '/api/v1/projects/' + projectId + '/guest-access';
    const before = await scriptNekoApi.request(url);
    const body = {
      revision: before.revision,
      allow_guest_edit: before.allow_guest_edit,
      download_allow_user: before.download_allow_user,
      download_allow_guest: before.download_allow_guest
    };
    if (route === 'guest_password') body.password = data.password;
    if (route === 'guest_edit') body.allow_guest_edit = data.allow;
    if (route === 'download_access') Object.assign(body, {
      download_allow_user: data.allow_user,
      download_allow_guest: data.allow_guest
    });
    return scriptNekoApi.result(url, {
      method: 'PATCH',
      json: body
    });
  }, {
    route,
    data
  });
  expect(result.success).toBe(true);
}
for (const width of [390, 1280]) test(`guest keyboard: named password, Enter retry and Tab navigation at ${width}`, async ({
  page,
  browser
}) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  try {
    await guest.setViewportSize({
      width,
      height: 844
    });
    await guest.bringToFront();
    const password = guest.locator('#password-input'),
      button = guest.locator('#submit-btn');
    await expect(password).toHaveAccessibleName('Project password');
    await expect(password).toBeFocused();
    await password.fill('wrong');
    await guest.keyboard.press('Enter');
    await expect(guest.getByRole('alert')).toContainText('Incorrect password');
    await expect(button).toBeEnabled();
    await expect(password).toBeFocused();
    await expect(password).toHaveValue('wrong');
    await guest.keyboard.press('Tab');
    await expect(button).toBeFocused();
    await guest.keyboard.press('Tab');
    await expect(guest.getByRole('link', {
      name: 'Sign in'
    })).toBeFocused();
    await guest.keyboard.press('Shift+Tab');
    await expect(button).toBeFocused();
    await guest.keyboard.press('Shift+Tab');
    await expect(password).toBeFocused();
    await password.fill('fixture-guest-password');
    await guest.keyboard.press('Enter');
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    await expect(guest.locator('#tgt-ta')).toBeVisible();
  } finally {
    await context.close();
  }
});
for (const width of [390, 1280]) test(`guest keyboard: delayed denial restores submit focus only while still in the form at ${width}`, async ({
  page,
  browser
}) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  let release;
  try {
    await guest.setViewportSize({
      width,
      height: 844
    });
    await guest.bringToFront();
    const password = guest.locator('#password-input'),
      button = guest.locator('#submit-btn');
    const form = guest.locator('#access-form'),
      link = guest.getByRole('link', {
        name: 'Sign in'
      });
    for (const move of [false, true]) {
      let held = false,
        posts = 0;
      await guest.route('**/guest-session', async route => {
        posts++;
        held = true;
        await new Promise(resolve => release = resolve);
        await route.fulfill({
          status: 403,
          json: {
            success: false,
            error: 'Guest access denied'
          }
        });
      });
      await password.fill('fixture-guest-password');
      await guest.keyboard.press('Tab');
      await expect(button).toBeFocused();
      await guest.keyboard.press('Enter');
      await expect.poll(() => held).toBe(true);
      await expect(button).toBeDisabled();
      await expect(form).toHaveAttribute('aria-busy', 'true');
      await expect(form).toBeFocused();
      // Repeated Enter and programmatic submit cannot start another request.
      await guest.keyboard.press('Enter');
      await form.dispatchEvent('submit');
      expect(posts).toBe(1);
      if (move) {
        await guest.keyboard.press('Tab');
        await expect(password).toBeFocused();
        await guest.keyboard.press('Tab');
        await expect(link).toBeFocused();
      }
      release();
      await expect(button).toBeEnabled();
      await expect(form).toHaveAttribute('aria-busy', 'false');
      await expect(guest.getByRole('alert')).toHaveText('Guest access denied');
      await expect(move ? link : button).toBeFocused();
      await expect(password).toHaveValue('fixture-guest-password');
      expect(posts).toBe(1);
      await guest.unroute('**/guest-session');
    }
    await guest.keyboard.press('Enter');
    await expect(guest).toHaveURL(url => url.origin===origin && url.pathname==='/login'
      && url.searchParams.get('next')==='/editor/GuestFixture/?project_id='+guestProjects.get(guest));
    expect(await guest.evaluate(() => JSON.stringify({
      ...localStorage,
      ...sessionStorage
    }))).not.toContain('fixture-guest-password');
  } finally {
    release?.();
    await context.close();
  }
});
test('guest password, editor save, ZIP download, password rotation and revocation use real sessions', async ({
  page,
  browser
}, info) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  try {
    await login(guest, 'wrong');
    await expect(guest.locator('#error-msg')).toContainText('Incorrect password');
    await expect(guest.locator('#submit-btn')).toBeEnabled();
    await guest.screenshot({
      path: info.outputPath('guest-access.png'),
      animations: 'disabled'
    });
    await login(guest);
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    await guest.locator('#tgt-ta').fill('Guest UI translation');
    await expect.poll(() => guest.evaluate(async () => !!(await scriptNekoTestHTTP.current()) && !scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id])).toBe(true);
    await expect(guest.locator('#download-files-btn')).toHaveCount(0);
    expect((await guest.request.get(origin + (await page.evaluate(() => '/api/v1/projects/' + scriptNekoTestHTTP.config().PROJECT_ID + '/files')))).status()).toBe(401);
    await policy(page, 'download_access', {
      allow_user: true,
      allow_guest: true
    });
    await guest.reload();
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    const download = guest.waitForEvent('download');
    await chooseEditorExport(guest);
    await expect(exportChoice(guest, 'output')).toHaveCount(0);
    const saved = await download;
    const bytes = await fs.readFile(await saved.path());
    expect(bytes.subarray(0, 2).toString()).toBe('PK');
    await policy(page, 'guest_password', {
      password: 'new-fixture-password'
    });
    await guest.reload();
    await expect(guest.locator('#access-form')).toBeVisible();
    await login(guest);
    await expect(guest.locator('#error-msg')).toContainText('Incorrect password');
    await login(guest, 'new-fixture-password');
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    await policy(page, 'guest_edit', {
      allow: false
    });
    await guest.locator('#tgt-ta').fill('Guest draft after revoke');
    await expect(guest.locator('#save-indicator')).toContainText('Save not confirmed. Your text is still in the editor. Project access denied');
    await expect(guest.locator('#save-indicator').getByRole('button', {name: 'Retry'})).toBeEnabled();
    await expect(guest.locator('#tgt-ta')).toHaveValue('Guest draft after revoke');
    expect((await guest.request.get(origin + (await guest.evaluate(() => '/api/v1/projects/' + scriptNekoTestHTTP.config().PROJECT_ID + '/files')))).status()).toBe(401);
    expect((await guest.request.get(origin + (await guest.evaluate(() => '/api/v1/projects/' + scriptNekoTestHTTP.config().PROJECT_ID + '/exports/edited')))).status()).toBe(401);
  } finally {
    await context.close();
  }
});
test('guest form retries network failures and ignores duplicate submits while verifying', async ({
  page,
  browser
}) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  let release;
  let held = false,
    posts = 0;
  try {
    await guest.route('**/guest-session', r => r.abort(), {
      times: 1
    });
    await login(guest);
    await expect(guest.locator('#error-msg')).toBeVisible();
    await expect(guest.locator('#submit-btn')).toBeEnabled();
    await guest.route('**/guest-session', async r => {
      posts++;
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 401,
        json: {
          success: false,
          error: 'Synthetic <literal> error'
        }
      });
    });
    await login(guest);
    await expect.poll(() => held).toBe(true);
    await guest.locator('#access-form').dispatchEvent('submit');
    await expect(guest.locator('#submit-btn')).toBeDisabled();
    await guest.evaluate(() => new Promise(resolve => setTimeout(resolve, 100)));
    expect(posts).toBe(1);
    release();
    await expect(guest.locator('#error-msg')).toHaveText('Synthetic <literal> error');
    await expect(guest.locator('#error-msg literal')).toHaveCount(0);
  } finally {
    release?.();
    await context.close();
  }
});
test('a revoked guest download reports denial instead of an empty project', async ({
  page,
  browser
}) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  try {
    await policy(page, 'download_access', {
      allow_user: true,
      allow_guest: true
    });
    await login(guest);
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    await policy(page, 'download_access', {
      allow_user: true,
      allow_guest: false
    });
    await chooseEditorExport(guest);
    await expect(guest.locator('#editor-download-choice #editor-download-status:visible')).toContainText('Project downloads are disabled');
  } finally {
    await context.close();
  }
});
test('guest download rejects HTML and network failures, blocks duplicates, and can retry', async ({
  page,
  browser
}) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  let release,
    held = false,
    requests = 0;
  try {
    await policy(page, 'download_access', {
      allow_user: true,
      allow_guest: true
    });
    await login(guest);
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    // Keep the guest download in the foreground even when the previous
    // policy update activated the administrator tab.
    await guest.bringToFront();
    // Keep interception active across all three attempts, including the retry.
    const choice = exportChoice(guest);
    const dialog = guest.locator('#editor-download-choice');
    const status = dialog.locator('#editor-download-status:visible');
    let attempts = 0, retry;
    await guest.route('**/api/v1/projects/*/exports/edited', async r => {
      attempts++;
      if (attempts === 1) return r.fulfill({
        contentType: 'text/html',
        body: '<html>Sign in</html>'
      });
      if (attempts === 2) {
        retry = r;
        return;
      }
      requests++;
      const response = await r.fetch();
      expect(response.status()).toBe(200);
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({response});
    });
    await chooseEditorExport(guest);
    await expect(status).toContainText('Could not download');
    await expect(choice).toBeEnabled();
    await expect(choice).toBeFocused();
    // Retry from the restored focus. Keep both pointer activations around it.
    await guest.keyboard.press('Enter');
    await expect(dialog).toHaveAttribute('aria-busy', 'true');
    await expect(choice).toBeDisabled();
    await expect(status).toContainText('Preparing ZIP');
    await expect.poll(() => Boolean(retry), {timeout: 15000}).toBe(true);
    await Promise.all([
      guest.waitForEvent('requestfailed', {
        predicate: request => request === retry.request(), timeout: 15000
      }),
      retry.abort()
    ]);
    await expect(status).toContainText('Could not download');
    await expect(choice).toBeEnabled();
    await expect(choice).toBeFocused();

    await guest.evaluate(() => {
      window.downloadTest = ScriptNekoEditor.actions.downloadEditorFiles();
    });
    await exportChoice(guest).click();
    await expect.poll(() => held).toBe(true);
    await guest.evaluate(() => ScriptNekoEditor.actions.downloadEditorFiles());
    expect(requests).toBe(1);
    await expect(guest.locator('#download-files-btn')).toBeDisabled();
    const download = guest.waitForEvent('download', {timeout: 15000});
    release();
    const saved = await download;
    const bytes = await fs.readFile(await saved.path());
    expect(bytes.subarray(0, 2).toString()).toBe('PK');
    await guest.evaluate(() => window.downloadTest);
    await expect(guest.locator('#download-files-btn')).toBeEnabled();
    expect(requests).toBe(1);
    // Finish the download on the guest page before disposing its context.
    await guest.close();
  } finally {
    release?.();
    await context.close();
  }
});
test('guest gate fits mobile and tablet themes and submits the project ID with challenge tokens', async ({
  page,
  browser
}, info) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  try {
    for (const [width, height] of [[360, 800], [390, 844], [844, 390]]) for (const theme of ['dark', 'light']) {
      await guest.setViewportSize({
        width,
        height
      });
      await guest.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
      await expect(guest.locator('#access-form')).toBeVisible();
      expect(await guest.locator('.login-box').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      if (width === 390 && theme === 'dark') await guest.screenshot({
        path: info.outputPath('guest-entry-mobile-dark.png'),
        animations: 'disabled'
      });
    }
    await guest.evaluate(() => {
      const input = document.createElement('input');
      input.type = 'hidden';
      input.name = 'challenge_fixture';
      input.value = 'synthetic-token';
      document.getElementById('access-form').append(input);
    });
    let seen;
    await guest.route('**/guest-session', route => {
      seen = route.request().postDataJSON();
      return route.continue();
    });
    await login(guest);
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    expect(seen).toEqual({
      password: 'fixture-guest-password',
      challenge_tokens: {
        fixture: 'synthetic-token'
      }
    });
  } finally {
    await context.close();
  }
});
for (const failure of ['lost', 'wrong-project', 'malformed']) test(`guest ${failure} confirmation does not navigate or store credentials and permits explicit retry`, async ({
  page,
  browser
}) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  try {
    let posts = 0;
    await guest.evaluate(() => {
      window.challengeResets = 0;
      document.addEventListener('scriptneko:challenge-reset', () => window.challengeResets++);
    });
    await guest.route('**/guest-session', async route => {
      posts++;
      if (posts === 1) {
        if (failure === 'lost') {
          const response = await route.fetch();
          expect(response.status()).toBe(200);
          return route.abort();
        }
        return route.fulfill({
          status: 200,
          json: failure === 'wrong-project' ? {
            success: true,
            project_id: 'another-project'
          } : {
            unexpected: true
          }
        });
      }
      return route.continue();
    });
    await login(guest);
    await expect(guest.locator('#error-msg')).toBeVisible();
    await expect(guest.locator('#submit-btn')).toBeEnabled();
    await expect(guest.locator('#password-input')).toHaveValue('fixture-guest-password');
    expect(posts).toBe(1);
    expect(await guest.evaluate(() => window.challengeResets)).toBe(1);
    expect(await guest.evaluate(() => JSON.stringify({
      ...localStorage,
      ...sessionStorage
    }))).not.toContain('fixture-guest-password');
    await guest.locator('#submit-btn').click();
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    expect(posts).toBe(2);
  } finally {
    await context.close();
  }
});
test('an old successful guest response cannot reopen access after a password rotation', async ({
  page,
  browser
}) => {
  const {
    context,
    guest
  } = await setup(page, browser);
  let release, held;
  try {
    await guest.route('**/guest-session', async route => {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      held = true;
      await new Promise(resolve => release = resolve);
      return route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await login(guest);
    await expect.poll(() => held).toBe(true);
    await policy(page, 'guest_password', {
      password: 'rotated-during-request'
    });
    release();
    await expect(guest.locator('#submit-btn')).toBeEnabled();
    await expect(guest.locator('#access-form')).toBeVisible();
    await expect(guest.locator('#password-input')).toHaveValue('');
    await login(guest, 'rotated-during-request');
    await editorEntered(guest);
    await guest.evaluate(() => scriptNekoTestDOM.ready());
  } finally {
    release?.();
    await context.close();
  }
});
