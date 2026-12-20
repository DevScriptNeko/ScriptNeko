"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
// Each test owns the active discovery scope. Unrelated source fixtures from
// previous modules must not turn transport tests into an unbounded batch.
test.setTimeout(120_000);
async function source(page, name) {
  return page.evaluate(name => scriptNekoApi.request('/__fixture_submission_source', {
    json: {
      name: 'submission-' + name
    }
  }), name);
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
  await page.evaluate(async () => {
    for (const project of await listAccessProjects()) {
      const status = project.folder === 'Fixture' ? 'active' : 'paused';
      if (project.status !== status) await scriptNekoApi.request(`/api/v1/projects/${project.id}/status`, {
        method: 'PATCH',
        json: {
          status
        }
      });
    }
  });
  await page.evaluate(async () => {
    const scope = await scriptNekoApi.request('/api/v1/job-queue/pause-scope');
    await scriptNekoApi.request('/api/v1/job-queue/pause', {
      json: {
        revision: scope.revision,
        operation_id: scriptNekoApi.operationId()
      }
    });
    await fetchStatusSnapshot();
  });
  return source(page, name);
}
async function current(page, name) {
  return page.evaluate(async name => {
    const project = Object.values((await scriptNekoApi.request('/api/v1/dashboard')).projects).find(p => p.name === 'Fixture');
    return (await scriptNekoApi.request('/api/v1/projects/' + project.id + '/translation-job?' + new URLSearchParams({
      file_key: 'submission-' + name + '.json'
    }))).job;
  }, name);
}
for (const path of ['/translator/Fixture/']) test('global start and parser-only preview use v1 on ' + path, async ({
  page
}) => {
  const name = (path === '/' ? 'queue-start-dashboard' : 'queue-start-translator') + '-' + test.info().project.name;
  await start(page, name, path);
  let legacy = 0;
  page.on('request', r => {
    if (new URL(r.url()).pathname === '/start') legacy++;
  });
  // A full-project parse may exceed the ordinary HTTP client's 30-second limit.
  // Exercise that boundary even when this suite runs alone on a tiny fixture.
  await page.route('**/api/v1/job-queue/preview', async route => {
    await new Promise(resolve => setTimeout(resolve, 31000));
    await route.continue();
  }, {
    times: 1
  });
  const preview = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/job-queue/preview');
  await page.locator('#queue-preview-btn').click();
  expect((await preview).status()).toBe(200);
  await expect(page.locator('#queue-start-panel')).toContainText('Text units');
  expect(await current(page, name)).toBeNull();
  await page.evaluate(() => toggleGlobalProcessing());
  expect((await current(page, name)).state).toBe('queued');
  expect(await page.evaluate(() => queueStarts.hasPending())).toBe(false);
  expect(legacy).toBe(0);
});
test('lost start ACK retains its manifest through reload and never includes later files', async ({
  page
}, info) => {
  const name = 'queue-start-lost-' + info.project.name,
    later = 'queue-start-later-' + info.project.name;
  await start(page, name);
  let calls = 0,
    command;
  await page.route('**/api/v1/job-queue/start', async route => {
    calls++;
    command ??= route.request().postDataJSON();
    expect(route.request().postDataJSON()).toEqual(command);
    if (calls === 2) {
      expect((await route.fetch()).status()).toBe(200);
      await route.abort();
    } else await route.continue();
  });
  await page.evaluate(() => toggleGlobalProcessing());
  expect(await page.evaluate(() => queueStarts.hasPending())).toBe(true);
  await source(page, later);
  await page.reload();
  await expect(page.locator('#queue-start-panel')).toBeVisible();
  expect(calls).toBe(2);
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.locator('#queue-start-panel').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await expect.poll(() => page.locator('#queue-start-panel').evaluate(el => getComputedStyle(el).backgroundColor === getComputedStyle(el.querySelector('button')).backgroundColor)).toBe(true);
    await page.screenshot({
      path: info.outputPath('start-' + theme + '.png'),
      animations: 'disabled'
    });
  }
  await page.route('**/api/v1/job-queue/start', async route => {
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
  await page.locator('#queue-start-panel button').first().click();
  await expect(page.locator('#queue-start-panel')).toBeVisible();
  await page.locator('#queue-start-panel button').first().click();
  await page.waitForFunction(() => !queueStarts.busy());
  expect(await page.evaluate(() => queueStarts.hasPending())).toBe(false);
  expect((await current(page, name)).state).toBe('queued');
  expect(await current(page, later)).toBeNull();
});
test('global Stop interrupts a held start and cannot enqueue a late file', async ({
  page
}) => {
  const name = 'queue-start-stop-' + test.info().project.name;
  await start(page, name);
  let count = 0,
    held,
    release;
  try {
    await page.route('**/api/v1/job-queue/start', async route => {
      count++;
      if (count === 1) await new Promise(resolve => setTimeout(resolve, 31000));
      if (count === 2) {
        held = true;
        await new Promise(resolve => release = resolve);
      }
      await route.continue();
    });
    const manifest = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/job-queue/start');
    await page.evaluate(() => {
      window.heldStart = toggleGlobalProcessing();
    });
    expect((await manifest).status()).toBe(200);
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => fetchStatusSnapshot());
    await expect(page.locator('#global-start-stop-btn')).toBeEnabled();
    await page.evaluate(() => toggleGlobalProcessing());
    release();
    await page.evaluate(() => window.heldStart);
    await expect(page.locator('#queue-start-panel')).toContainText('Interrupted by Stop');
    expect(await current(page, name)).toBeNull();
    expect(count).toBe(2);
  } finally {
    release?.();
  }
});
for (const path of ['/translator/Fixture/']) for (const width of [390, 1280]) test(`queue keyboard: preview retry and start continuation ${path} ${width}`, async ({
  page
}, info) => {
  test.setTimeout(180000); // Preview may consume its 120-second request limit before keyboard/start checks.
  const name = 'keys-' + info.project.name + '-' + (width === 390 ? 'small' : 'wide') + (path === '/' ? '-dash' : '-view');
  await start(page, name, path);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.bringToFront();
  const preview = page.locator('#queue-preview-btn'),
    global = page.locator('#global-start-stop-btn'),
    box = page.locator('#queue-start-panel');
  await page.route('**/api/v1/job-queue/preview', r => r.fulfill({
    status: 503,
    json: {
      error: 'Preview unavailable'
    }
  }), {
    times: 1
  });
  await preview.focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => !document.getElementById('queue-preview-btn').disabled);
  await expect(preview).toBeFocused();
  // The first 503 is already handled. Register before Enter for this page's explicit empty-body POST.
  const previewResponse = page.waitForResponse(r => r.url() === origin + '/api/v1/job-queue/preview' && r.request().method() === 'POST' && r.request().postData() === '{}', {
    timeout: 120000
  });
  await page.keyboard.press('Enter');
  expect((await previewResponse).status()).toBe(200);
  await expect(box).toContainText('Text units');
  await expect(preview).toBeFocused();
  await box.locator('button').first().focus();
  await page.keyboard.press('Enter');
  await expect(box).toBeHidden();
  await expect(preview).toBeFocused();
  let command,
    calls = 0;
  await page.route('**/api/v1/job-queue/start', async r => {
    calls++;
    command ??= r.request().postDataJSON();
    expect(r.request().postDataJSON()).toEqual(command);
    if (calls === 1) {
      expect((await r.fetch()).status()).toBe(200);
      await r.abort();
    } else await r.continue();
  });
  await global.focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => !queueStarts.busy());
  await expect(box.locator('button').first()).toBeEnabled();
  await expect(global).toBeFocused();
  await box.locator('button').first().focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => !queueStarts.busy());
  expect(await page.evaluate(() => queueStarts.hasPending())).toBe(false);
  expect((await current(page, name)).state).toBe('queued');
  await expect(box.locator('button').first()).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(box).toBeHidden();
  await expect(global).toBeFocused();
});
test('queue keyboard: Stop during a held continuation and a late preview preserve new focus', async ({
  page
}) => {
  const name = 'keys-stop-' + test.info().project.name;
  await start(page, name);
  await page.bringToFront();
  let release,
    held = false,
    calls = 0;
  try {
    await page.route('**/api/v1/job-queue/start', async r => {
      if (++calls === 2) {
        held = true;
        await new Promise(resolve => release = resolve);
      }
      await r.continue();
    });
    const manifest = page.waitForResponse(r => r.url() === origin + '/api/v1/job-queue/start' && r.request().method() === 'POST', {
      timeout: 120000
    });
    const global = page.locator('#global-start-stop-btn');
    await global.focus();
    await page.keyboard.press('Enter');
    expect((await manifest).status()).toBe(200);
    await expect.poll(() => held).toBe(true);
    await expect(global).toBeEnabled();
    await expect(global).toBeFocused();
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => !queueControls.busy());
    release();
    await page.waitForFunction(() => !queueStarts.busy());
    await expect(global).toBeFocused();
    expect(await current(page, name)).toBeNull();
    held = false;
    await page.route('**/api/v1/job-queue/preview', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Late preview'
        }
      });
    });
    await page.locator('#queue-preview-btn').focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await global.focus();
    release();
    await expect(page.locator('#queue-preview-btn')).toBeEnabled();
    await expect(global).toBeFocused();
  } finally {
    release?.();
  }
});
