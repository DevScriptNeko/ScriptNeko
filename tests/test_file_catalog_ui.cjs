"use strict";

const {
  readCatalog
} = require('./editor_ui_files.cjs');
const {
  test,
  expect, projectTools, projectTab
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136',
  pattern = '**/api/v1/projects/*/files';
test.beforeEach(async ({
  page
}) => {
  page.errors = [];
  page.on('pageerror', error => page.errors.push(error.message));
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.addInitScript(() => {
    window.readyEvents = 0;
    document.addEventListener('editor:ready', () => window.readyEvents++);
  });
});
test.afterEach(async ({
  page
}) => {
  expect(page.errors).toEqual([]);
});
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).toBeVisible();
}
test('file catalogue failure preserves tree and draft then retries current data', async ({
  page
}) => {
  await start(page);
  const before = await page.locator('#file-list').textContent();
  await page.evaluate(() => {
    const input = document.getElementById('tgt-ta');
    input.value = 'Unsent catalogue draft';
    input.classList.add('dirty');
    scriptNekoTestDOM.input();
  });
  await page.route(pattern, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic catalogue unavailable'
    }
  }));
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
  await expect(page.locator('#file-list-status')).toContainText('Synthetic catalogue unavailable');
  await expect(page.locator('#file-list')).toHaveText(before);
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await expect(page.locator('#tgt-ta')).toHaveValue('Unsent catalogue draft');
  await page.locator('#mobile-files-toggle').click();
  await page.unroute(pattern);
  await page.locator('#file-list-status button').click();
  await expect(page.locator('#file-list-status')).toBeEmpty();
  await expect(page.locator('#file-list')).toContainText('dialogue.json');
  await expect(page.locator('#tgt-ta')).toHaveValue('Unsent catalogue draft');
});
test('initial catalogue failure is not an empty project and retry opens a file', async ({
  page
}) => {
  await page.route(pattern, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Initial catalogue failure'
    }
  }));
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page.locator('#file-list-status')).toContainText('Initial catalogue failure');
  await expect(page.locator('#file-list')).not.toContainText('No project files found');
  await page.unroute(pattern);
  await page.locator('#file-list-status button').click();
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await expect(page.locator('#file-list-status')).toBeEmpty();
  await expect.poll(() => page.evaluate(() => window.readyEvents)).toBe(1);
});
test('background sync recovers a failed initial catalogue and completes startup', async ({
  page
}) => {
  let release;
  const blocked = new Promise(resolve => release = resolve);
  await page.route('**/api/v1/projects/*/document-sync', async route => {
    await blocked;
    await route.continue();
  });
  let reads = 0;
  await page.route(pattern, r => ++reads === 1 ? r.continue() : r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'First read failed'
    }
  }));
  await page.goto(origin + '/__fixture_login');
  await expect(page.locator('#file-list-status')).toContainText('First read failed');
  await page.unroute(pattern);
  release();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await expect(page.locator('#file-list-status')).toBeEmpty();
  expect(await page.evaluate(() => window.readyEvents)).toBe(1);
});
test('late catalogue response cannot overwrite a newer refresh', async ({
  page
}) => {
  await start(page);
  let release, entered;
  const blocked = new Promise(r => release = r),
    reached = new Promise(r => entered = r);
  const row = {
    ...(await readCatalog(page))[0],
    file_key: 'Late wrong file.json'
  };
  await page.route(pattern, async route => {
    entered();
    await blocked;
    await route.fulfill({
      json: {
        success: true,
        files: [row]
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldFileRequest = ScriptNekoEditor.actions.refreshFiles();
  });
  await reached;
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
  await expect(page.locator('#file-list')).toContainText('dialogue.json');
  release();
  await page.evaluate(() => window.oldFileRequest);
  await expect(page.locator('#file-list')).not.toContainText('Late wrong file');
});
test('manual retry during background sync completes startup only once', async ({
  page
}) => {
  let release;
  const blocked = new Promise(resolve => release = resolve);
  await page.route('**/api/v1/projects/*/document-sync', async route => {
    await blocked;
    await route.continue();
  });
  let reads = 0;
  await page.route(pattern, r => ++reads === 1 ? r.continue() : r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Retry before sync'
    }
  }));
  await page.goto(origin + '/__fixture_login');
  await expect(page.locator('#file-list-status')).toContainText('Retry before sync');
  await page.unroute(pattern);
  await page.locator('#file-list-status button').click();
  await expect(page.locator('#tgt-ta')).toBeVisible();
  release();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect.poll(() => page.evaluate(() => window.readyEvents)).toBe(1);
});
test('task entry reference uses scoped versioned location and opens the exact entry', async ({
  page
}) => {
  await start(page);
  const requests = [];
  page.on('request', r => {
    if (r.url().includes('/location')) requests.push(r.url());
  });
  const entry = await page.evaluate(async () => (await scriptNekoTestHTTP.entries())[1]);
  await page.evaluate(async entry => {
    await scriptNekoTestHTTP.request('/tasks', 'POST', {
      command_version: 2,
      title: 'Catalogue link ' + Date.now(),
      body: 'See #' + entry.id,
      category: 'other',
      assigned_to: null,
      operation_id: scriptNekoApi.operationId()
    });
    await ScriptNekoEditor.actions.openTasks();
  }, entry);
  // Use the actual link parser and navigation handler rendered by Tasks.
  await page.locator('#tasks-list-body').getByText(/Catalogue link/).first().click();
  await page.locator('#tasks-detail-view').getByText('#' + entry.id, {
    exact: true
  }).click();
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.current())?.id)).toBe(entry.id);
  expect(requests.some(url => url.endsWith('/entries/' + entry.id + '/location'))).toBe(true);
});
for (const width of [390, 1280]) test(`catalogue keyboard keeps selection through refresh at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  if (width < 1025) await page.locator('#mobile-files-toggle').press('Enter');
  const row = page.locator('#file-list .file-item').first();
  // A new row must work before the deferred mobile enhancer's next frame.
  const immediate = await page.evaluate(() => {
    const status = document.getElementById('editor-file-status');
    status.value = 'all';
    status.dispatchEvent(new Event('change', {bubbles: true}));
    const row = document.querySelector('#file-list .file-item');
    row.focus();
    return document.activeElement === row;
  });
  expect(immediate).toBe(true);
  await expect(row).toHaveAccessibleName('dialogue.json');
  await expect(row).toHaveAttribute('aria-pressed', 'true');
  await row.focus();
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
  await expect(row).toBeFocused();
  await projectTools(page);
  await page.evaluate(() => {
    document.getElementById('sync-btn').onclick = () => {
      window.catalogueSync = ScriptNekoEditor.actions.syncAll();
    };
  });
  const sync = page.locator('#sync-btn');
  await sync.press('Space');
  await expect(sync).toBeEnabled();
  await expect(sync).toBeFocused();
  // Wait for the entire sync and its catalogue/entry refresh, not just POST ACK.
  await page.evaluate(() => window.catalogueSync);
  await expect(sync).toBeFocused();
  await projectTab(page,'editor');
  if (width < 1025) await page.locator('#mobile-files-toggle').press('Enter');
  await page.evaluate(() => {
    window.fileSelections = 0;
    document.addEventListener('editor:file-selected', () => window.fileSelections++);
  });
  let selections = 0;
  for (const key of ['Enter', 'Space']) {
    await row.press(key);
    await expect.poll(() => page.evaluate(() => window.fileSelections)).toBe(++selections);
    await expect(page.locator('#tgt-ta')).toBeVisible();
    if (width < 1025) {
      await expect(page.locator('#mobile-files-toggle')).toBeFocused();
      await page.locator('#mobile-files-toggle').press('Enter');
    } else await expect(row).toBeFocused();
  }
});
for (const width of [390, 1280]) test(`catalogue keyboard retry keeps focus without stealing later input at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  if (width < 1025) await page.locator('#mobile-files-toggle').press('Enter');
  const status = page.locator('#file-list-status');
  await page.route(pattern, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Keyboard catalogue failure'
    }
  }));
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
  await status.locator('button').press('Enter');
  await expect(status.locator('button')).toBeEnabled();
  await expect(status).toContainText('Keyboard catalogue failure');
  await expect(status).toBeFocused();
  await page.unroute(pattern);
  await status.locator('button').press('Space');
  await expect(status).toBeEmpty();
  await expect(status).toBeFocused();
  await page.route(pattern, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Delayed catalogue retry'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
  await expect(status).toContainText('Delayed catalogue retry');
  let release, held;
  try {
    await page.route(pattern, async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await status.locator('button').press('Enter');
    await expect.poll(() => held).toBe(true);
    const other = page.locator('#editor-file-filter-toggle');
    await other.focus();
    release();
    await expect(status).toBeEmpty();
    await expect(other).toBeFocused();
  } finally {
    release?.();
  }
});
