"use strict";

const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const {
  test,
  expect
} = require("./editor_ui_public.cjs");
test('editor tunnel uses the host client and hides controls after authorization is lost', async ({
  page
}) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  const commands = [];
  await page.route('**/api/v1/plugins/cloudflare_quick_tunnel/actions/*', route => {
    commands.push({
      body: route.request().postDataJSON(),
      headers: route.request().headers()
    });
    return route.fulfill({
      json: {
        success: true,
        result: {
          status: 'stopped'
        }
      }
    });
  });
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.evaluate(()=>ScriptNekoEditor.actions.openSettingsModal());
  await expect.poll(()=>commands.length).toBe(1);
  await expect(page.locator('#btn-tunnel-toggle')).toHaveText(await page.evaluate(()=>I18N.t('editor.tunnelStart')));
  await expect(page.locator('#tunnel-link-row')).toBeHidden();
  expect(commands.at(-1).body).toEqual({
    payload: {}
  });
  expect(commands.at(-1).headers['x-csrf-token']).toBeTruthy();
  expect(commands.at(-1).headers['x-request-id']).toBeTruthy();
  await page.route('**/api/v1/plugins/cloudflare_quick_tunnel/actions/status', route => route.fulfill({
    status: 403,
    json: {
      success: false,
      error: 'Access denied'
    }
  }));
  await page.evaluate(()=>ScriptNekoEditor.actions.closeSettingsModal());
  await page.evaluate(()=>ScriptNekoEditor.actions.openSettingsModal());
  await expect(page.locator('#editor-public-link-section')).toBeHidden();
});
test('external Workbench panel uses authenticated project services on mobile and desktop', async ({
  page
}, testInfo) => {
  const oldRequests = [];
  page.on('request', request => {
    if (/\/(plugins|appearance)\/api\//.test(request.url())) oldRequests.push(request.url());
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  for (const width of [390, 1280]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.goto(origin+'/__fixture_login');
    // The plugin can mount before editor startup hides/reloads the dialogue.
    await page.evaluate(() => scriptNekoTestDOM.ready());
    const panel = page.locator('[data-plugin-id="workbench"]');
    await expect(panel).toBeVisible();
    await panel.getByRole('button', {
      name: 'Show project documents'
    }).click();
    await expect(panel.locator('pre')).toContainText('dialogue.json');
    expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    for (const theme of ['light', 'dark']) {
      await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
      await panel.screenshot({
        path: testInfo.outputPath(`workbench-${width}-${theme}.png`)
      });
      const colors = await panel.locator('button').evaluate(el => ({
        button: getComputedStyle(el).color,
        panel: getComputedStyle(el.closest('section')).color
      }));
      expect(colors.button).toBe(colors.panel);
    }
    await page.evaluate(() => ScriptNeko.dispose('workbench'));
    await expect(panel).toHaveCount(0);
  }
  expect(oldRequests).toEqual([]);
});
