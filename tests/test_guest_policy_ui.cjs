"use strict";

const {
  test,
  expect,projectSettingsSection
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136',
  pattern = '**/api/v1/projects/*/guest-access';
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(async () => {
    const s = await scriptNekoTestHTTP.request('/guest-access');
    await scriptNekoTestHTTP.request('/guest-access', 'PATCH', {
      revision: s.revision,
      allow_guest_edit: false,
      download_allow_user: true,
      download_allow_guest: false,
      password: ''
    });
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await projectSettingsSection(page,'access');
  await expect(page.locator('#settings-pane-access')).toBeVisible();
  await expect(page.locator('#guest-edit-toggle')).toBeEnabled();
}
test('mobile policy saves password and flags together and clears protection', async ({
  page
}) => {
  await start(page);
  await page.locator('#guest-password-input').fill('Mobile policy password');
  await page.locator('[onclick="ScriptNekoEditor.actions.setGuestPassword()"] ').click();
  await expect(page.locator('#guest-password-input')).toHaveValue('');
  await expect(page.locator('#guest-edit-toggle')).toBeChecked();
  await expect(page.locator('#guest-password-status')).toHaveText(await page.evaluate(() => I18N.t('editor.guestPasswordProtected')));
  await page.locator('#download-allow-guest-toggle').check();
  await expect(page.locator('#download-allow-guest-toggle')).toBeEnabled();
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect(page.locator('#guest-edit-toggle')).toBeEnabled();
  await expect(page.locator('#download-allow-guest-toggle')).toBeChecked();
  await page.locator('[onclick="ScriptNekoEditor.actions.clearGuestPassword()"] ').click();
  await expect(page.locator('#guest-password-status')).toHaveText(await page.evaluate(() => I18N.t('editor.guestNoPassword')));
  await expect(page.locator('#guest-edit-toggle')).toBeChecked();
});
test('lost policy acknowledgement preserves draft and retries without rotating password', async ({
  page
}) => {
  await start(page);
  let held, release;
  const blocked = new Promise(r => release = r),
    reached = new Promise(r => held = r);
  let writes = 0;
  await page.route(pattern, async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    writes++;
    await route.fetch();
    held();
    await blocked;
    await route.abort();
  }, {
    times: 1
  });
  await page.locator('#guest-password-input').fill('Retry policy password');
  await page.evaluate(() => {
    window.policyWrite = ScriptNekoEditor.actions.setGuestPassword();
  });
  await reached;
  await page.evaluate(() => ScriptNekoEditor.actions.setGuestPassword());
  expect(writes).toBe(1);
  await expect(page.locator('#guest-edit-toggle')).toBeDisabled();
  const saved = await page.evaluate(() => scriptNekoTestHTTP.request('/guest-access'));
  release();
  await page.evaluate(() => window.policyWrite);
  await expect(page.locator('#guest-password-input')).toHaveValue('Retry policy password');
  await page.locator('#guest-access-status button').first().click();
  await expect(page.locator('#guest-password-input')).toHaveValue('');
  expect((await page.evaluate(() => scriptNekoTestHTTP.request('/guest-access'))).revision).toBe(saved.revision);
});
test('failed and late reads block writes and cannot replace a newer panel', async ({
  page
}) => {
  await start(page);
  await page.route(pattern, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Policy read failed'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect(page.locator('#guest-edit-toggle')).toBeDisabled();
  await page.locator('#guest-password-input').fill('Draft while unreadable');
  await page.locator('#guest-access-status button').first().click();
  await expect(page.locator('#guest-edit-toggle')).toBeEnabled();
  let release, entered;
  const block = new Promise(r => release = r),
    reached = new Promise(r => entered = r);
  await page.route(pattern, async r => {
    entered();
    await block;
    await r.fulfill({
      json: {
        success: true,
        allow_guest_edit: true,
        download_allow_user: false,
        download_allow_guest: true,
        has_password: true,
        revision: 'old'
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await reached;
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect(page.locator('#guest-edit-toggle')).toBeEnabled();
  release();
  await page.unrouteAll({
    behavior: 'wait'
  });
  await expect(page.locator('#guest-edit-toggle')).not.toBeChecked();
  await expect(page.locator('#guest-password-input')).toHaveValue('Draft while unreadable');
});
test('administrator conflict keeps password draft until explicit reload', async ({
  page
}) => {
  await start(page);
  await page.evaluate(async () => {
    const s = await scriptNekoTestHTTP.request('/guest-access');
    await scriptNekoTestHTTP.request('/guest-access', 'PATCH', {
      revision: s.revision,
      allow_guest_edit: false,
      download_allow_user: false,
      download_allow_guest: true
    });
  });
  await page.locator('#guest-password-input').fill('Conflict password');
  await page.locator('[onclick="ScriptNekoEditor.actions.setGuestPassword()"] ').click();
  await expect(page.locator('#guest-access-status')).toContainText('changed');
  await expect(page.locator('#guest-password-input')).toHaveValue('Conflict password');
  await page.locator('#guest-access-status').getByRole('button', {
    name: 'Reload settings'
  }).click();
  await expect(page.locator('#guest-edit-toggle')).toBeEnabled();
  await expect(page.locator('#download-allow-user-toggle')).not.toBeChecked();
  await page.locator('[onclick="ScriptNekoEditor.actions.setGuestPassword()"] ').click();
  await expect(page.locator('#guest-password-input')).toHaveValue('');
  await expect(page.locator('#guest-edit-toggle')).toBeChecked();
});
