"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page, name, path = '/translator/Fixture/') {
  if (!name.startsWith('submission-')) name = 'submission-' + name;
  name += '-' + test.info().project.name;
  await page.setViewportSize({
    width: 320,
    height: 800
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await handleDialogs(page, d => d.accept());
  await page.goto(origin + '/__fixture_login');
  const result = await page.evaluate(name => scriptNekoApi.request('/__fixture_submission_source', {
    json: {
      name
    }
  }), name);
  await page.goto(origin + path);
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  if (path === '/') {
    // The home page supplies project identity; file commands live in the actual
    // standalone translator, whose renderer binds every command to that ID.
    const projectId = await page.evaluate(() => Object.values(window.__projectsCache).find(project => project.folder === 'Fixture').id);
    await page.goto(origin + '/translator/Fixture/');
    await page.waitForFunction(id => GTR_PROJECT_ID === id && !!window.__projectsCache?.[id], projectId);
  }
  return result.key;
}
async function current(page, key) {
  return page.evaluate(async key => {
    const project = (await listAccessProjects()).find(p => p.folder === 'Fixture');
    return scriptNekoApi.request('/api/v1/projects/' + project.id + '/translation-job?' + new URLSearchParams({
      file_key: key.split('/').slice(1).join('/')
    }));
  }, key);
}
for (const path of ['/', '/translator/Fixture/']) test('create and reset publish through v1 on ' + path, async ({
  page
}) => {
  const key = await start(page, path === '/' ? 'submission-dashboard' : 'submission-translator', path);
  let legacy = 0;
  page.on('request', r => {
    if (/\/file\/(control|translate)/.test(r.url())) legacy++;
  });
  await page.evaluate(key => translateSingleFile(key), key);
  const first = (await current(page, key)).job;
  expect(first.state).toBe('queued');
  await page.evaluate(key => performFileAction(key, 'reset'), key);
  const second = (await current(page, key)).job;
  expect(second.id).not.toBe(first.id);
  expect((await (await page.request.get(origin + '/api/v1/jobs/' + first.id)).json()).state).toBe('cancelled');
  expect(legacy).toBe(0);
});
test('lost reset ACK replays its saved predecessor after reload and newer reset', async ({
  page
}, info) => {
  const key = await start(page, 'submission-replay');
  await page.evaluate(key => translateSingleFile(key), key);
  let original;
  await page.route('**/translation-jobs', async route => {
    original = route.request().postDataJSON();
    expect((await route.fetch()).status()).toBe(200);
    await route.abort();
  }, {
    times: 1
  });
  await page.evaluate(key => performFileAction(key, 'reset'), key);
  await expect(page.locator('#job-control-pending')).toBeVisible();
  const second = await current(page, key);
  const third = await page.evaluate(async data => scriptNekoApi.request('/api/v1/projects/' + data.project_id + '/translation-jobs', {
    json: {
      file_key: data.file_key,
      action: 'reset',
      previous_job_id: data.job.id,
      revision: data.job.revision,
      confirm_retry: true,
      operation_id: scriptNekoApi.operationId()
    }
  }), second);
  await page.reload();
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  await expect(page.locator('#job-control-pending')).toBeVisible();
  await expect(page.locator('#job-control-pending')).toContainText('New translation');
  await expect(page.locator('#job-control-pending button').first()).toBeEnabled();
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.locator('#job-control-pending').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await expect.poll(() => page.locator('#job-control-pending').evaluate(el => getComputedStyle(el.querySelector('button')).backgroundColor === getComputedStyle(el).backgroundColor)).toBe(true);
    await page.screenshot({
      path: info.outputPath('reset-' + theme + '.png'),
      animations: 'disabled'
    });
  }
  await page.route('**/translation-jobs', async route => {
    expect(route.request().postDataJSON()).toEqual(original);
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
  await page.route('**/translation-jobs', async route => {
    expect(route.request().postDataJSON()).toEqual(original);
    await route.continue();
  }, {
    times: 1
  });
  await page.locator('#job-control-pending button').first().click();
  await expect(page.locator('#job-control-pending')).toBeHidden();
  expect((await current(page, key)).job.id).toBe(third.job.id);
});
test('held creation blocks reset and repeated clicks; malformed receipt remains explicit', async ({
  page
}) => {
  const key = await start(page, 'submission-duplicate');
  let release,
    held,
    calls = 0;
  try {
    await page.route('**/translation-jobs', async route => {
      calls++;
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        json: {
          success: true
        }
      });
    });
    await page.evaluate(key => {
      window.creation = translateSingleFile(key);
    }, key);
    await expect.poll(() => held).toBe(true);
    await page.evaluate(async key => {
      await translateSingleFile(key);
      await performFileAction(key, 'reset');
    }, key);
    expect(calls).toBe(1);
    release();
    await page.evaluate(() => window.creation);
    await expect(page.locator('#job-control-pending')).toBeVisible();
    await page.locator('#job-control-pending button').last().click();
    await expect(page.locator('#job-control-pending')).toBeHidden();
    expect((await current(page, key)).job).toBeNull();
  } finally {
    release?.();
  }
});
for (const path of ['/', '/translator/Fixture/']) test('file keyboard: creation lost ACK and declined reset ' + path, async ({
  page
}) => {
  const key = await start(page, 'submission-keys-' + (path === '/' ? 'dash' : 'view'), path);
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.bringToFront();
  const run = page.locator('[id=' + JSON.stringify('job-run-' + encodeURIComponent(key)) + ']');
  const menu = page.locator('[id=' + JSON.stringify('job-menu-' + encodeURIComponent(key)) + ']');
  let calls = 0,
    command;
  await page.route('**/translation-jobs', async r => {
    calls++;
    command ??= r.request().postDataJSON();
    expect(r.request().postDataJSON()).toEqual(command);
    if (calls === 1) {
      expect((await r.fetch()).status()).toBe(200);
      await r.abort();
    } else await r.continue();
  });
  await run.focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  await expect(run).toBeFocused();
  const retry = page.locator('#job-control-pending button').first();
  await retry.focus();
  await page.keyboard.press('Space');
  await expect(page.locator('#job-control-pending')).toBeHidden();
  await expect(run).toBeFocused();
  await expect(run).toBeEnabled();
  expect(calls).toBe(2);
  const job = (await current(page, key)).job;
  expect(job.state).toBe('queued');
  clearDialogHandlers(page);
  let confirmations = 0;
  await handleDialogs(page, d => {
    if (d.type() === 'confirm') {
      confirmations++;
      return d.dismiss();
    }
    return d.accept();
  });
  await menu.focus();
  await page.keyboard.press('Enter');
  await page.locator('[id=' + JSON.stringify('job-action-reset-' + encodeURIComponent(key)) + ']').focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(key => !jobControls.busy(key), key);
  await expect(menu).toBeFocused();
  expect(confirmations).toBe(1);
  expect(calls).toBe(2);
  expect((await current(page, key)).job.id).toBe(job.id);
});
for (const path of ['/', '/translator/Fixture/']) test('scoped job intent uses rendered project ID and retries after its destination disappears ' + path, async ({
  page
}) => {
  const key = await start(page, 'scoped-destination-' + (path === '/' ? 'dash' : 'view'), path);
  let request,
    calls = 0;
  await page.evaluate(() => {
    window.listAccessProjects = () => {
      throw Error('Folder lookup is forbidden');
    };
  });
  await page.route('**/translation-jobs', async route => {
    calls++;
    request ??= {
      url: route.request().url(),
      body: route.request().postDataJSON()
    };
    expect(route.request().url()).toBe(request.url);
    expect(route.request().postDataJSON()).toEqual(request.body);
    if (calls === 1) {
      expect((await route.fetch()).status()).toBe(200);
      await route.abort();
    } else await route.continue();
  });
  await page.evaluate(key => translateSingleFile(key), key);
  expect(calls).toBe(1);
  const saved = await page.evaluate(() => {
    const scope = ScriptNekoBrowserScope.account(document),
      key = ScriptNekoBrowserScope.key(scope, 'job-controls', 1);
    return {
      scope,
      record: JSON.parse(sessionStorage.getItem(key))
    };
  });
  expect(saved.record.version).toBe(1);
  expect(saved.record.scope).toEqual(saved.scope);
  const attempt = Object.values(saved.record.records)[0];
  expect(attempt.kind).toBe('job_submission');
  expect(request.url).toContain('/projects/' + attempt.destination.project_id + '/translation-jobs');
  expect(request.body.file_key).toBe(attempt.destination.file_key);
  expect(request.body.operation_id).toBe(attempt.command.operation_id);
  await page.reload();
  await expect(page.locator('#job-control-pending')).toBeVisible();
  expect(calls).toBe(1);
  // The pending intent is restored from this tab before the first project
  // snapshot finishes. Observe the real destination before simulating its loss.
  await page.waitForFunction(key => renderedJobDestinations.has(key), key);
  await page.evaluate(async () => {
    window.listAccessProjects = () => {
      throw Error('Folder lookup is forbidden');
    };
    window.fetchStatusSnapshot = async () => renderProjects({}, {});
    await statusSnapshotRequest?.promise;
    renderProjects({}, {});
  });
  await expect(page.locator('#projects-container [data-job-command]')).toHaveCount(0);
  await page.locator('#job-control-pending button').first().click();
  await expect(page.locator('#job-control-pending')).toBeHidden();
  expect(calls).toBe(2);
});
test('quota failure preserves the unsent job intent while a later reset cannot replace it', async ({
  page
}) => {
  const key = await start(page, 'scoped-job-quota');
  let calls = 0;
  await page.evaluate(() => {
    window.originalCommandSetItem = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('scriptneko:job-controls:v1:')) {
        window.failedIntent = JSON.parse(value);
        throw new DOMException('Fixture quota', 'QuotaExceededError');
      }
      return window.originalCommandSetItem.call(this, key, value);
    };
  });
  await page.route('**/translation-jobs', async route => {
    calls++;
    await route.continue();
  });
  await page.evaluate(key => translateSingleFile(key), key);
  expect(calls).toBe(0);
  const intent = await page.evaluate(() => Object.values(window.failedIntent.records)[0]);
  await expect(page.locator('#job-control-pending')).toBeVisible();
  await page.evaluate(() => {
    Storage.prototype.setItem = window.originalCommandSetItem;
  });
  await page.route('**/translation-jobs', async route => {
    const {
      project_id,
      ...body
    } = intent.command;
    expect(route.request().postDataJSON()).toEqual(body);
    expect(route.request().url()).toContain('/projects/' + project_id + '/translation-jobs');
    await route.fallback();
  }, {
    times: 1
  });
  await page.evaluate(key => performFileAction(key, 'reset'), key);
  await expect(page.locator('#job-control-pending')).toBeHidden();
  expect(calls).toBe(1);
});
for (const path of ['/', '/translator/Fixture/']) test('foreign command envelopes are preserved and block all queue and file transports ' + path, async ({
  page
}) => {
  const key = await start(page, 'scoped-foreign-' + (path === '/' ? 'dash' : 'view'), path);
  let posts = 0;
  const originals = await page.evaluate(key => {
    const scope = ScriptNekoBrowserScope.account(document),
      foreign = ['foreign-installation', scope[1]];
    const destination = renderedJobDestinations.get(key),
      operation_id = 'foreign-command-fixture';
    const records = {
      'queue-pause': {
        pause: {
          kind: 'queue_pause',
          command: {
            operation_id,
            revision: 'a'.repeat(64)
          },
          expected: {
            count: 0,
            pending_starts: 0
          }
        }
      },
      'queue-start': {
        start: {
          kind: 'queue_start',
          command: {
            operation_id
          }
        }
      },
      'job-controls': {
        [JSON.stringify([destination.project_id, destination.file_key])]: {
          kind: 'job_submission',
          destination,
          label: key,
          command: {
            ...destination,
            action: 'create',
            previous_job_id: null,
            revision: null,
            confirm_retry: false,
            operation_id
          }
        }
      }
    };
    return Object.entries(records).map(([feature, records]) => {
      const key = ScriptNekoBrowserScope.key(scope, feature, 1),
        value = JSON.stringify({
          version: 1,
          scope: foreign,
          records
        });
      sessionStorage.setItem(key, value);
      return {
        key,
        value
      };
    });
  }, key);
  page.on('request', request => {
    if (request.method() === 'POST' && /\/api\/v1\/(?:job-queue\/(?:pause|start)|jobs\/[^/]+\/(?:pause|resume|cancel)|projects\/[^/]+\/translation-jobs)/.test(request.url())) posts++;
  });
  await page.reload();
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  for (const panel of ['#queue-control-pending', '#queue-start-panel', '#job-control-pending']) {
    await expect(page.locator(panel)).toBeVisible();
    await expect(page.locator(panel + ' button')).toHaveCount(0);
  }
  await page.evaluate(async key => {
    await toggleGlobalProcessing();
    await translateSingleFile(key);
  }, key);
  expect(posts).toBe(0);
  expect(await page.evaluate(originals => originals.map(({
    key
  }) => sessionStorage.getItem(key)), originals)).toEqual(originals.map(({
    value
  }) => value));
});
test('historical ownerless queue and job keys remain untouched and never supply a new operation', async ({
  page
}) => {
  const key = await start(page, 'scoped-historical');
  const originals = await page.evaluate(() => ['queue-pause', 'queue-start', 'job-controls'].map(feature => {
    const key = 'scriptneko:' + feature + ':v1:' + document.querySelector('meta[name="scriptneko-user-id"]').content;
    const value = JSON.stringify({
      operation_id: 'historical-command-fixture'
    });
    sessionStorage.setItem(key, value);
    return {
      key,
      value
    };
  }));
  await page.reload();
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  for (const panel of ['#queue-control-pending', '#queue-start-panel', '#job-control-pending']) await expect(page.locator(panel)).toBeHidden();
  let calls = 0;
  await page.route('**/translation-jobs', async route => {
    calls++;
    expect(route.request().postDataJSON().operation_id).not.toBe('historical-command-fixture');
    await route.continue();
  });
  await page.evaluate(key => translateSingleFile(key), key);
  expect(calls).toBe(1);
  expect(await page.evaluate(originals => originals.map(({
    key
  }) => sessionStorage.getItem(key)), originals)).toEqual(originals.map(({
    value
  }) => value));
});
