"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page, name, path = '/translator/Fixture/') {
  name += '-' + test.info().project.name;
  await page.setViewportSize({
    width: 320,
    height: 800
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await handleDialogs(page, d => d.accept());
  await page.goto(origin + '/__fixture_login');
  const job = await page.evaluate(async name => scriptNekoApi.request('/__fixture_uncertain_job', {
    method: 'POST',
    json: {
      name
    }
  }), name);
  expect(job.state).toBe('uncertain');
  await page.goto(origin + path);
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  if (path === '/') {
    // The home page supplies project identity; file commands live in the actual
    // standalone translator, whose renderer binds every command to that ID.
    const projectId = await page.evaluate(() => Object.values(window.__projectsCache).find(project => project.folder === 'Fixture').id);
    await page.goto(origin + '/translator/Fixture/');
    await page.waitForFunction(id => GTR_PROJECT_ID === id && !!window.__projectsCache?.[id], projectId);
  }
  return {
    job,
    key: 'Fixture/' + name + '.json'
  };
}
for (const path of ['/', '/translator/Fixture/']) test('existing job resume and pause use durable v1 commands on ' + path, async ({
  page
}) => {
  const {
    job,
    key
  } = await start(page, path === '/' ? 'controls-dashboard' : 'controls-translator', path);
  await page.evaluate(key => performFileAction(key, 'resume'), key);
  await expect.poll(async () => (await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('queued');
  await page.evaluate(key => stopSingleFile(key), key);
  await expect.poll(async () => (await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('paused');
  await expect(page.locator('#job-control-pending')).toBeHidden();
});
test('lost ACK survives reload and replays the same command without undoing a newer state', async ({
  page
}, info) => {
  const {
    job,
    key
  } = await start(page, 'controls-lost');
  let command;
  await page.route('**/api/v1/jobs/*/resume', async route => {
    command = route.request().postDataJSON();
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    await route.abort();
  }, {
    times: 1
  });
  await page.evaluate(key => performFileAction(key, 'resume'), key);
  await expect(page.locator('#job-control-pending')).toBeVisible();
  const current = await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json();
  expect(current.state).toBe('queued');
  await page.evaluate(async job => scriptNekoApi.request('/api/v1/jobs/' + job.id + '/pause', {
    json: {
      revision: job.revision,
      operation_id: scriptNekoApi.operationId(),
      confirm_retry: false
    }
  }), current);
  await page.reload();
  await expect(page.locator('#job-control-pending')).toBeVisible();
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.locator('#job-control-pending').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await page.screenshot({
      path: info.outputPath('pending-' + theme + '.png'),
      animations: 'disabled'
    });
  }
  await page.route('**/api/v1/jobs/*/resume', async route => {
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
  await page.locator('#job-control-pending button').first().click();
  await expect(page.locator('#job-control-pending')).toBeVisible();
  await page.route('**/api/v1/jobs/*/resume', async route => {
    expect(route.request().postDataJSON()).toEqual(command);
    await route.continue();
  }, {
    times: 1
  });
  await page.locator('#job-control-pending button').first().click();
  await expect(page.locator('#job-control-pending')).toBeHidden();
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('paused');
});
test('held command blocks duplicate clicks while polling refreshes the row', async ({
  page
}) => {
  const {
    key
  } = await start(page, 'controls-double');
  let release,
    held,
    calls = 0;
  try {
    await page.route('**/api/v1/jobs/*/resume', async route => {
      calls++;
      held = true;
      await new Promise(resolve => release = resolve);
      await route.continue();
    });
    await page.evaluate(key => {
      window.heldControl = performFileAction(key, 'resume');
    }, key);
    await expect.poll(() => held).toBe(true);
    await page.evaluate(async key => {
      await fetchStatusSnapshot();
      await performFileAction(key, 'resume');
    }, key);
    expect(calls).toBe(1);
    release();
    await page.evaluate(() => window.heldControl);
    await expect(page.locator('#job-control-pending')).toBeHidden();
  } finally {
    release?.();
  }
});
test('revision conflict sends no implicit retry and malformed ACK remains pending', async ({
  page
}) => {
  const {
    key
  } = await start(page, 'controls-conflict');
  let calls = 0;
  await page.route('**/api/v1/jobs/*/resume', r => {
    calls++;
    return r.fulfill({
      status: 409,
      json: {
        success: false,
        code: 'conflict',
        error: 'Changed'
      }
    });
  }, {
    times: 1
  });
  const run = page.locator('[id=' + JSON.stringify('job-run-' + encodeURIComponent(key)) + ']');
  await run.focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  expect(calls).toBe(1);
  await expect(run).toBeFocused();
  await expect(run).toBeEnabled();
  await expect(page.locator('#job-control-pending')).toBeVisible();
  await page.locator('#job-control-pending button').last().click();
  await expect(page.locator('#job-control-pending')).toBeHidden();
  await page.route('**/api/v1/jobs/*/resume', r => {
    calls++;
    return r.fulfill({
      json: {
        success: true,
        job_id: 'wrong'
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(key => performFileAction(key, 'resume'), key);
  expect(calls).toBe(2);
  await expect(page.locator('#job-control-pending')).toBeVisible();
  await page.locator('#job-control-pending button').last().click();
  await expect(page.locator('#job-control-pending')).toBeHidden();
});
for (const path of ['/', '/translator/Fixture/']) for (const width of [390, 1280]) test(`file keyboard: resume retry, pause and reset ${path} ${width}`, async ({
  page
}, info) => {
  const {
    job,
    key
  } = await start(page, 'keys-' + width + (path === '/' ? '-dash' : '-view'), path);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.bringToFront();
  const row = page.locator('.tree-file-row').filter({
    has: page.locator('.ft-name', {
      hasText: key.split('/')[1]
    })
  });
  const run = row.locator('.btn-mini-run,.ft-btn-run');
  let command,
    calls = 0;
  await page.route('**/api/v1/jobs/*/resume', async r => {
    calls++;
    command ??= r.request().postDataJSON();
    expect(r.request().postDataJSON()).toEqual(command);
    if (calls === 1) await r.fulfill({
      status: 503,
      json: {
        error: 'Unavailable'
      }
    });else await r.continue();
  });
  await run.focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  await expect(run).toBeFocused();
  await expect(run).toBeEnabled();
  const retry = page.locator('#job-control-pending button').first();
  await retry.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#job-control-pending')).toBeHidden();
  await expect(run).toBeEnabled();
  await expect(run).toBeFocused();
  expect(calls).toBe(2);
  const menu = row.locator('.btn-gear');
  await menu.focus();
  await page.keyboard.press('Enter');
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
    const menuBox = row.locator('.file-menu');
    await expect(menuBox).toBeVisible();
    const bounds = await menuBox.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width);
    expect(await menuBox.evaluate(el => {
      const r = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height - 12));
    })).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    await page.screenshot({
      path: info.outputPath('file-menu-' + theme + '.png')
    });
  }
  await page.keyboard.press('Tab');
  await expect(row.locator('[data-file-action="pause"]')).toBeFocused();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('paused');
  await expect(menu).toBeFocused();
  await page.unroute('**/api/v1/jobs/*/resume');
  await page.keyboard.press('Enter');
  await row.locator('[data-file-action="resume"]').focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('queued');
  await expect(menu).toBeFocused();
  await page.keyboard.press('Enter');
  await row.locator('[data-file-action="stop"]').focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('cancelled');
  await expect(menu).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(row.locator('[data-file-action="resume"]')).toHaveCount(0);
  await row.locator('[data-file-action="reset"]').focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('cancelled');
  await expect(menu).toBeFocused();
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(menu).toBeFocused();
  await page.keyboard.press('Enter');
  await row.locator('[data-file-action="reset"]').focus();
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await page.keyboard.press('Enter');
  await row.locator('[data-file-action="reset"]').focus();
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(row.locator('[data-file-action="reset"]')).toBeFocused();
  await expect(page.locator('.file-menu:popover-open')).toHaveCount(1);
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  const other = page.locator('#queue-preview-btn');
  await other.focus();
  await page.keyboard.press('Escape');
  await expect(other).toBeFocused();
});
test('file keyboard: polling during a held command and late failure preserve another control', async ({
  page
}) => {
  const {
    key
  } = await start(page, 'keys-held');
  await page.bringToFront();
  let held = false,
    release;
  const run = page.locator('[id=' + JSON.stringify('job-run-' + encodeURIComponent(key)) + ']');
  try {
    await page.route('**/api/v1/jobs/*/resume', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Late failure'
        }
      });
    });
    await run.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => fetchStatusSnapshot());
    await expect(run).toBeDisabled();
    const other = page.locator('#queue-preview-btn');
    await other.focus();
    release();
    await page.waitForFunction(key => !jobControls.busy(key), key);
    await expect(run).toBeEnabled();
    await expect(other).toBeFocused();
    const discard = page.locator('#job-control-pending button').last();
    await discard.focus();
    await page.evaluate(() => jobControls.panel());
    await expect(discard).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.locator('#job-control-pending')).toBeHidden();
    await expect(run).toBeFocused();
  } finally {
    release?.();
  }
});
