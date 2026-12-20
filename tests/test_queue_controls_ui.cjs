"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function queued(page, name) {
  name += '-' + test.info().project.name;
  return page.evaluate(async name => {
    const job = await scriptNekoApi.request('/__fixture_uncertain_job', {
      json: {
        name
      }
    });
    return (await scriptNekoApi.request('/api/v1/jobs/' + job.id + '/resume', {
      json: {
        revision: job.revision,
        operation_id: scriptNekoApi.operationId(),
        confirm_retry: true
      }
    })).job;
  }, name);
}
async function start(page, name, path = '/translator/Fixture/') {
  await page.setViewportSize({
    width: 320,
    height: 800
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await handleDialogs(page, d => d.accept());
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + path);
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  const job = await queued(page, name);
  await page.evaluate(() => fetchStatusSnapshot());
  return job;
}
for (const path of ['/translator/Fixture/']) test('global pause uses atomic v1 command on ' + path, async ({
  page
}) => {
  const job = await start(page, path === '/' ? 'queue-dashboard' : 'queue-translator', path);
  let legacy = 0;
  page.on('request', request => {
    if (new URL(request.url()).pathname === '/stop') legacy++;
  });
  await page.evaluate(() => toggleGlobalProcessing());
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('paused');
  await expect(page.locator('#queue-control-pending')).toBeHidden();
  expect(legacy).toBe(0);
});
test('queue pause lost ACK survives reload and cannot pause newly queued jobs', async ({
  page
}, info) => {
  await start(page, 'queue-lost');
  let command;
  await page.route('**/api/v1/job-queue/pause', async route => {
    command = route.request().postDataJSON();
    expect((await route.fetch()).status()).toBe(200);
    await route.abort();
  }, {
    times: 1
  });
  await page.evaluate(() => toggleGlobalProcessing());
  await expect(page.locator('#queue-control-pending')).toBeVisible();
  const newer = await queued(page, 'queue-newer');
  await page.reload();
  await expect(page.locator('#queue-control-pending')).toBeVisible();
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.locator('#queue-control-pending').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await expect.poll(() => page.locator('#queue-control-pending').evaluate(el => getComputedStyle(el).backgroundColor === getComputedStyle(el.querySelector('button')).backgroundColor)).toBe(true);
    await page.screenshot({
      path: info.outputPath('queue-' + theme + '.png'),
      animations: 'disabled'
    });
  }
  await page.route('**/api/v1/job-queue/pause', async route => {
    expect(route.request().postDataJSON()).toEqual(command);
    await route.fulfill({
      status: 403,
      json: {
        success: false,
        error: 'Fixture access temporarily denied'
      }
    });
  }, {
    times: 1
  });
  await page.locator('#queue-control-pending button').first().click();
  await expect(page.locator('#queue-control-pending')).toBeVisible();
  await page.route('**/api/v1/job-queue/pause', async route => {
    expect(route.request().postDataJSON()).toEqual(command);
    await route.continue();
  }, {
    times: 1
  });
  await page.locator('#queue-control-pending button').first().click();
  await expect(page.locator('#queue-control-pending')).toBeHidden();
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + newer.id)).json()).state).toBe('queued');
});
test('polling cannot enable global button during pause; concurrent queue change is explicit conflict', async ({
  page
}) => {
  const job = await start(page, 'queue-held');
  let release,
    held,
    calls = 0;
  try {
    await page.route('**/api/v1/job-queue/pause', async route => {
      held = true;
      calls++;
      await new Promise(resolve => release = resolve);
      await route.continue();
    });
    const button = page.locator('#global-start-stop-btn');
    await button.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => fetchStatusSnapshot());
    await expect(page.locator('#global-start-stop-btn')).toBeDisabled();
    await page.evaluate(() => toggleGlobalProcessing());
    expect(calls).toBe(1);
    const newer = await queued(page, 'queue-conflict');
    release();
    await page.waitForFunction(() => !queueControls.busy());
    await expect(button).toBeFocused();
    await expect(page.locator('#queue-control-pending')).toBeVisible();
    for (const id of [job.id, newer.id]) expect((await (await page.request.get(origin + '/api/v1/jobs/' + id)).json()).state).toBe('queued');
    expect(calls).toBe(1);
  } finally {
    release?.();
  }
});
for (const path of ['/translator/Fixture/']) for (const width of [390, 1280]) test(`queue keyboard: pause error and exact retry ${path} ${width}`, async ({
  page
}, info) => {
  const job = await start(page, 'keys-pause-' + info.project.name + '-' + width + (path === '/' ? '-dash' : '-view'), path);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.bringToFront();
  let calls = 0,
    command;
  await page.route('**/api/v1/job-queue/pause', r => {
    calls++;
    command ??= r.request().postDataJSON();
    expect(r.request().postDataJSON()).toEqual(command);
    return calls === 1 ? r.fulfill({
      status: 503,
      json: {
        error: 'Pause unavailable'
      }
    }) : r.continue();
  });
  const button = page.locator('#global-start-stop-btn');
  await button.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#queue-control-pending')).toBeVisible();
  await expect(button).toBeEnabled();
  await expect(button).toBeFocused();
  const retry = page.locator('#queue-control-pending button').first();
  await retry.focus();
  await page.keyboard.press('Space');
  await expect(page.locator('#queue-control-pending')).toBeHidden();
  await expect(button).toBeFocused();
  expect(calls).toBe(2);
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('paused');
});
test('queue keyboard: late pause failure respects a moved focus', async ({
  page
}) => {
  await start(page, 'keys-late-pause');
  let release,
    held = false;
  try {
    await page.route('**/api/v1/job-queue/pause', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Late pause failure'
        }
      });
    });
    await page.locator('#global-start-stop-btn').focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await page.locator('#queue-preview-btn').focus();
    release();
    await page.waitForFunction(() => !queueControls.busy());
    await expect(page.locator('#queue-preview-btn')).toBeFocused();
  } finally {
    release?.();
  }
});
test('queue keyboard: overlapping preview and pause keep the newest focus owner', async ({
  page
}) => {
  await start(page, 'keys-overlap');
  await page.bringToFront();
  let releasePreview,
    releasePause,
    previewHeld = false,
    pauseHeld = false;
  const global = page.locator('#global-start-stop-btn'),
    preview = page.locator('#queue-preview-btn');
  try {
    await page.route('**/api/v1/job-queue/preview', async r => {
      previewHeld = true;
      await new Promise(resolve => releasePreview = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Preview unavailable'
        }
      });
    });
    await page.route('**/api/v1/job-queue/pause', async r => {
      pauseHeld = true;
      await new Promise(resolve => releasePause = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Pause unavailable'
        }
      });
    });
    await preview.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => previewHeld).toBe(true);
    await global.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => pauseHeld).toBe(true);
    releasePreview();
    await expect(preview).toBeEnabled();
    await expect(preview).not.toBeFocused();
    releasePause();
    await page.waitForFunction(() => !queueControls.busy());
    await expect(global).toBeFocused();
    const retry = page.locator('#queue-control-pending button').first();
    await retry.focus();
    await page.evaluate(() => refreshDynamicLabels());
    await expect(retry).toBeFocused();
    const discard = page.locator('#queue-control-pending button').last();
    await discard.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#queue-control-pending')).toBeHidden();
    await expect(global).toBeFocused();
  } finally {
    releasePreview?.();
    releasePause?.();
  }
});
