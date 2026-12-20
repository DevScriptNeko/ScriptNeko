"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
// Real registration controls Win32 windows; browser-only overlays have separate tests.
test.skip(process.platform !== 'win32', 'Native window registration requires Windows');
test('standalone window uses its registration and latest settings; close never waits for OS', async ({
  page
}, info) => {
  const commands = [],
    registrations = [],
    errors = [];
  let releaseStyle;
  let delayedStartup = false;
  // A catalog read may outlive the default five-second visibility assertion.
  // Wait for application readiness below, including that initial synchronization.
  await page.context().route(/\/api\/v1\/projects\/[^/]+\/files$/, async route => {
    if (!delayedStartup && route.request().frame().url().includes('standalone_overlay=1')) {
      delayedStartup = true;
      await new Promise(resolve => setTimeout(resolve, 5500));
    }
    await route.continue();
  });
  page.context().on('page', p => p.on('pageerror', e => errors.push(e.message)));
  // Use real registration/CSRF/ACL but intercept every OS command, even on Windows hosts.
  await page.context().route(/\/local-overlay-windows\/[a-f0-9]{32}$/, async route => {
    const body = route.request().postDataJSON(),
      window_id = route.request().url().split('/').pop();
    commands.push({
      body,
      window_id,
      csrf: route.request().headers()['x-csrf-token']
    });
    if (body.action === 'style' && !releaseStyle) await new Promise(resolve => releaseStyle = resolve);
    try {
      await route.fulfill({
        json: {
          success: true,
          window_id,
          ...body
        }
      });
    } catch {}
  });
  page.context().on('response', async response => {
    if (response.url().endsWith('/local-overlay-windows') && response.status() === 200) registrations.push(await response.json());
  });
  await page.goto('http://127.0.0.1:20136/__fixture_login');
  const opening = page.waitForEvent('popup');
  await page.evaluate(() => ScriptNekoEditor.actions.openStandaloneOverlayWindow());
  const popup = await opening;
  try {
    await popup.waitForLoadState('load');
    await expect(popup.locator('#ov-tgt')).toBeVisible();
    expect(delayedStartup).toBe(true);
    await expect.poll(() => registrations.length).toBe(1);
    await expect(popup).toHaveTitle(registrations[0].title);
    await expect.poll(() => commands.some(c => c.body.action === 'style')).toBe(true);
    await popup.locator('#ov-gear').click();
    await popup.locator('#ov-set-opacity').evaluate(el => {
      el.value = '55';
      el.dispatchEvent(new Event('input', {
        bubbles: true
      }));
    });
    await popup.locator('#ov-set-opacity').evaluate(el => {
      el.value = '90';
      el.dispatchEvent(new Event('input', {
        bubbles: true
      }));
    });
    await popup.locator('#ov-set-frameless').check();
    releaseStyle();
    await expect.poll(() => commands.filter(c => c.body.action === 'style').at(-1)?.body).toEqual({
      action: 'style',
      opacity: 90,
      frameless: true
    });
    await popup.locator('#ov-speaker').dispatchEvent('pointerdown', {
      screenX: 10,
      screenY: 10,
      pointerId: 1
    });
    await popup.locator('#ov-speaker').dispatchEvent('pointermove', {
      screenX: 30,
      screenY: 20,
      pointerId: 1
    });
    await expect.poll(() => commands.some(c => c.body.action === 'move')).toBe(true);
    await popup.screenshot({
      path: info.outputPath('registered-overlay-settings.png')
    });
    // Closing Firefox may cancel transport before Playwright sees it;
    // Chromium keepalive may bypass routing entirely. Observe the synchronous
    // handoff and hold it forever, without issuing an actual OS close.
    await popup.evaluate(() => {
      window.scriptNekoApi = {
        ...window.scriptNekoApi,
        raw: (path, options) => {
          window.opener.sessionStorage.setItem('fixture-overlay-close', JSON.stringify({
            path,
            ...options
          }));
          return new Promise(() => {});
        }
      };
    });
    const closed = popup.waitForEvent('close', {
      timeout: 2000
    });
    await popup.locator('#ov-close').click({
      noWaitAfter: true
    });
    await closed;
    const disposal = await page.evaluate(() => JSON.parse(sessionStorage.getItem('fixture-overlay-close')));
    expect(disposal.path.split('/').pop()).toBe(registrations[0].window_id);
    expect(JSON.parse(disposal.body)).toEqual({
      action: 'close'
    });
    expect(disposal.keepalive).toBe(true);
    expect(commands.every(c => c.window_id === registrations[0].window_id && c.csrf)).toBe(true);
    expect(errors).toEqual([]);
  } finally {
    releaseStyle?.();
    if (!popup.isClosed()) await popup.close();
  }
});
test('navigation releases its binding and reload registers a different window', async ({
  page
}) => {
  await page.context().route(/\/local-overlay-windows\/[a-f0-9]{32}$/, route => {
    const body = route.request().postDataJSON(),
      window_id = route.request().url().split('/').pop();
    return route.fulfill({
      json: {
        success: true,
        window_id,
        ...body
      }
    });
  });
  await page.goto('http://127.0.0.1:20136/__fixture_login');
  await page.goto('http://127.0.0.1:20136/editor/Fixture/?standalone_overlay=1');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page).toHaveTitle(/^ScriptNeko Overlay \[[a-f0-9]{32}\]$/);
  const first = await page.title();
  // Chromium can send unload keepalive outside Playwright routing. Record the
  // disposal synchronously, then let the real safe release reach the fixture.
  await page.evaluate(() => {
    const original = window.scriptNekoApi;
    window.scriptNekoApi = {
      ...original,
      raw: (path, options) => {
        sessionStorage.setItem('fixture-window-disposal', JSON.stringify({
          path,
          ...options
        }));
        return original.raw(path, options);
      }
    };
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page).toHaveTitle(/^ScriptNeko Overlay \[[a-f0-9]{32}\]$/);
  expect(await page.title()).not.toBe(first);
  const disposal = await page.evaluate(() => JSON.parse(sessionStorage.getItem('fixture-window-disposal')));
  expect(first).toContain(disposal.path.split('/').pop());
  expect(JSON.parse(disposal.body)).toEqual({
    action: 'release'
  });
  expect(disposal.keepalive).toBe(true);
});
