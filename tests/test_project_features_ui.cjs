"use strict";

const {
  test,
  expect,projectSettingsSection
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136',
  pattern = '**/api/v1/projects/*/features';
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const sharedProjectId=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
  // Each case deliberately persists disabled features. Give it its own project
  // so later collaboration cases retain their independent fixture policy.
  const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_batch',{method:'POST',json:{}}));
  expect(fixture.folder).toMatch(/^BatchFixture[a-f0-9]{8}$/);
  await page.goto(origin+'/editor/'+encodeURIComponent(fixture.folder)+'/');
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  const projectId=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
  expect(projectId).not.toBe(sharedProjectId);
  const configured=await page.evaluate(async () => {
    const s = await scriptNekoTestHTTP.request('/features');
    return scriptNekoTestHTTP.request('/features', 'PATCH', {
      revision: s.revision,
      allow_chat: true,
      allow_user_uploads: true,
      stats_public: false,
      allow_graphics: false
    });
  });
  expect(configured.success).toBe(true);expect(configured.project_id).toBe(projectId);expect(configured.allow_chat).toBe(true);
  expect(configured.allow_user_uploads).toBe(true);expect(configured.stats_public).toBe(false);expect(configured.allow_graphics).toBe(false);
  await page.evaluate(()=>ScriptNekoEditor.actions.openSettingsModal());
  await projectSettingsSection(page,'access');
  await expect(page.locator('#settings-pane-access')).toBeVisible();
  await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
}
test('mobile feature toggles persist independently across reopen', async ({
  page
}) => {
  await start(page);
  await page.locator('#chat-enabled-toggle').uncheck();
  await expect(page.locator('#user-uploads-toggle')).toBeEnabled();
  await page.locator('#user-uploads-toggle').uncheck();
  await expect(page.locator('#stats-public-toggle')).toBeEnabled();
  await page.locator('#stats-public-toggle').check();
  await expect(page.locator('#stats-public-toggle')).toBeEnabled();
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
  await expect(page.locator('#chat-enabled-toggle')).not.toBeChecked();
  await expect(page.locator('#user-uploads-toggle')).not.toBeChecked();
  await expect(page.locator('#stats-public-toggle')).toBeChecked();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
test('uncertain save retries the same state and blocks duplicate writes', async ({
  page
}) => {
  await start(page);
  let release,
    entered,
    writes = 0;
  const blocked = new Promise(r => release = r),
    reached = new Promise(r => entered = r);
  await page.route(pattern, async r => {
    writes++;
    await r.fetch();
    entered();
    await blocked;
    await r.abort();
  }, {
    times: 1
  });
  await page.locator('#chat-enabled-toggle').uncheck();
  await reached;
  await page.evaluate(() => ScriptNekoEditor.actions.toggleChatEnabled());
  expect(writes).toBe(1);
  await expect(page.locator('#user-uploads-toggle')).toBeDisabled();
  const saved = await page.evaluate(() => scriptNekoTestHTTP.request('/features'));
  release();
  await expect(page.locator('#project-features-status button')).toHaveCount(2);
  await page.locator('#project-features-status button').first().click();
  await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
  await expect(page.locator('#chat-enabled-toggle')).not.toBeChecked();
  expect((await page.evaluate(() => scriptNekoTestHTTP.request('/features'))).revision).toBe(saved.revision);
});
test('unavailable reads prevent writes and late results cannot replace a reopened panel', async ({
  page
}) => {
  await start(page);
  await page.route(pattern, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Feature read failed'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect(page.locator('#project-features-status')).toContainText('Feature read failed');
  await expect(page.locator('#chat-enabled-toggle')).toBeDisabled();
  await page.locator('#project-features-status button').first().click();
  await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
  let release, entered;
  const blocked = new Promise(r => release = r),
    reached = new Promise(r => entered = r);
  await page.route(pattern, async r => {
    entered();
    await blocked;
    await r.fulfill({
      json: {
        success: true,
        allow_chat: false,
        allow_user_uploads: false,
        stats_public: true,
        allow_graphics: false,
        revision: 'stale'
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
  await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
  release();
  await page.unrouteAll({
    behavior: 'wait'
  });
  await expect(page.locator('#chat-enabled-toggle')).toBeChecked();
  await expect(page.locator('#stats-public-toggle')).not.toBeChecked();
});
test('conflict requires reload and an in-flight save stays disabled after reopen', async ({
  page
}) => {
  await start(page);
  await page.evaluate(async () => {
    const s = await scriptNekoTestHTTP.request('/features');
    await scriptNekoTestHTTP.request('/features', 'PATCH', {
      revision: s.revision,
      allow_chat: true,
      allow_user_uploads: false,
      stats_public: true,
      allow_graphics: false
    });
  });
  await page.locator('#chat-enabled-toggle').uncheck();
  await expect(page.locator('#project-features-status')).toContainText('changed');
  await expect(page.locator('#chat-enabled-toggle')).toBeDisabled();
  await page.locator('#project-features-status').getByRole('button', {
    name: 'Reload settings'
  }).click();
  await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
  await expect(page.locator('#stats-public-toggle')).toBeChecked();
  let release, entered;
  const blocked = new Promise(r => release = r),
    reached = new Promise(r => entered = r);
  await page.route(pattern, async r => {
    const response = await r.fetch();
    entered();
    await blocked;
    await r.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.locator('#chat-enabled-toggle').uncheck();
  await reached;
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect(page.locator('#chat-enabled-toggle')).toBeDisabled();
  release();
  await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
  await expect(page.locator('#chat-enabled-toggle')).not.toBeChecked();
  await expect(page.locator('#user-uploads-toggle')).not.toBeChecked();
});
