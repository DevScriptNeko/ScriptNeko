"use strict";
const {chooseProjectLanguage}=require('./project_language_ui_helpers.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

const {
  chooseFile
} = require('./editor_ui_files.cjs');
const {
  test,
  expect, projectTools, projectTab
} = require("./editor_ui_public.cjs");
test.beforeEach(async ({
  page
}) => {
  page.errors = [];
  page.on('pageerror', error => page.errors.push(error.message));
});
test.afterEach(async ({
  page
}) => {
  expect(page.errors).toEqual([]);
});
async function importCase(page, count = 1) {
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  // Multi-page fixtures open a second editor. Finish the first editor's
  // deferred device request before replacing its document.
  const prepared = count === 1 ? null : page.waitForResponse(response =>
    response.request().method() === 'POST' && response.url().startsWith(origin + '/api/v1/projects/') &&
    response.url().endsWith('/local-devices/native-prepare'));
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(()=>I18N.setLang('pl'));
  const metadata = await page.evaluate(async count => {
    const response = await scriptNekoApi.raw('/__fixture_import_case', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        count
      })
    });
    if (!response.ok) throw new Error('Import fixture failed');
    await ScriptNekoEditor.actions.refreshFiles();
    return response.json();
  }, count);
  if (prepared) {
    const response = await prepared;
    expect(response.url()).toBe(origin + '/api/v1/projects/' + await page.evaluate(() => scriptNekoTestHTTP.config().PROJECT_ID) + '/local-devices/native-prepare');
    expect([200, 503]).toContain(response.status());
    expect(await response.finished()).toBeNull();
    await page.goto(origin + '/editor/' + (count === 26 ? 'ImportPages' : 'ImportLarge') + '/');
    await page.evaluate(() => scriptNekoTestDOM.ready());
  }
  return metadata;
}
async function importKeyboard(page, width, count = 1) {
  await importCase(page, count);
  await page.setViewportSize({
    width,
    height: 844
  });
  await chooseFile(page, count === 1 ? 'import-case.json' : 'import-pages.json');
  await projectTools(page);
  return page.locator('#import-review-btn');
}
test('a possible former source stays visible for manual review and defaults to keep', async ({page}) => {
  const trigger = await importKeyboard(page, 390);
  await page.route('**/import-plans', async route => {
    const response = await route.fetch();
    const result = await response.json();
    const [change] = result.plan.changes;
    change.incoming.target = change.current.source_text;
    change.possible_previous_source = true;
    await route.fulfill({response, json: result});
  }, {times: 1});
  await trigger.click();
  const dialog = page.locator('#import-review-dialog');
  await expect(dialog).toContainText('identyczne z wcześniejszym oryginałem');
  await expect(dialog.locator('select')).toHaveValue('keep');
  await expect(dialog.locator('[data-side="incoming"]')).toContainText(['Changed source', 'Original source']);
  await dialog.locator('select').selectOption('import');
  await expect(dialog.locator('select')).toHaveValue('import');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
});
test('recipe change can be reviewed when dialogue text has no changes', async ({
  page
}) => {
  const trigger = await importKeyboard(page, 390);
  await trigger.click();
  let dialog = page.locator('#import-review-dialog');
  await dialog.locator('select').selectOption('import');
  await dialog.locator('.import-commit').click();
  await expect(dialog).toHaveCount(0);
  const original = await page.evaluate(async () => scriptNekoApi.request('/api/v1/recipes/item?name=fixture'));
  async function save(recipe) {
    return page.evaluate(async recipe => {
      const current = await scriptNekoApi.request('/api/v1/recipes/item?name=fixture');
      return scriptNekoApi.request('/api/v1/recipes', {
        json: {
          recipe,
          revision: current.revision,
          operation_id: crypto.randomUUID()
        }
      });
    }, recipe);
  }
  try {
    await save({
      ...original.template,
      description: 'Reviewed definition update'
    });
    // Import review now belongs to project settings; the editor file drawer
    // correctly remains hidden while this project tab is open.
    await trigger.click();
    dialog = page.locator('#import-review-dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog.locator('select')).toHaveCount(0);
    await expect(dialog.locator('.import-commit')).toHaveText('Zatwierdź recepturę');
    await expect(dialog.locator('.import-commit')).toBeEnabled();
    await dialog.locator('.import-commit').click();
    await expect(dialog).toHaveCount(0);
  } finally {
    await save(original.template);
  }
});
for (const width of [390, 1280]) test(`import keyboard cancel preserves launcher and parent drawer at ${width}px`, async ({
  page
}) => {
  const trigger = await importKeyboard(page, width);
  await trigger.press('Enter');
  const dialog = page.locator('#import-review-dialog'),
    select = dialog.locator('select');
  await expect(dialog).toBeVisible();
  await expect(dialog).toHaveAccessibleName('Import — import-case.json');
  await expect(select).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(dialog.locator('.import-commit')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
});
for (const width of [390, 1280]) test(`import keyboard uncertain save keeps a usable retry at ${width}px`, async ({
  page
}) => {
  const trigger = await importKeyboard(page, width);
  await trigger.press('Enter');
  const dialog = page.locator('#import-review-dialog'),
    commit = dialog.locator('.import-commit');
  await dialog.locator('select').selectOption('import');
  let release, held;
  try {
    await page.route('**/import-plans/*/apply', async route => {
      await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.abort('failed');
    }, {
      times: 1
    });
    await commit.press('Enter');
    await expect.poll(() => held).toBe(true);
    await expect(dialog).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(dialog).toBeVisible();
    release();
    await expect(commit).toHaveText('Ponów potwierdzenie importu');
    await expect(commit).toBeFocused();
    await page.keyboard.press('Space');
    await expect(dialog).toHaveCount(0);
    await expect(trigger).toBeFocused();
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
  } finally {
    release?.();
  }
});
for (const width of [390, 1280]) test(`import keyboard recipe choice returns to original launcher at ${width}px`, async ({
  page
}) => {
  const trigger = await importKeyboard(page, width);
  const ambiguous = () => page.route('**/import-plans', route => route.fulfill({
    status: 409,
    json: {
      success: false,
      code: 'ambiguous_recipe',
      current: {
        recipes: ['fixture', 'other']
      }
    }
  }), {
    times: 1
  });
  await ambiguous();
  await trigger.press('Enter');
  const recipe = page.locator('#import-recipe-dialog');
  await expect(recipe).toBeVisible();
  await expect(recipe).toHaveAccessibleName('Wybierz format dla import-case.json');
  await page.keyboard.press('Escape');
  await expect(recipe).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await ambiguous();
  await trigger.press('Enter');
  await expect(recipe).toBeVisible();
  await recipe.getByRole('button', {
    name: 'Pokaż plan importu',
    exact: true
  }).press('Space');
  const dialog = page.locator('#import-review-dialog');
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', {
    name: 'Anuluj',
    exact: true
  }).press('Enter');
  await expect(trigger).toBeFocused();
});
for (const width of [390, 1280]) test(`import keyboard retains choices across pages and applies only selected changes at ${width}px`, async ({
  page
}, info) => {
  const trigger = await importKeyboard(page, width, 26);
  await trigger.press('Enter');
  const dialog = page.locator('#import-review-dialog'),
    selects = dialog.locator('select');
  await expect(selects).toHaveCount(25);
  await expect(selects.first()).toBeFocused();
  await selects.first().selectOption('import');
  const next = dialog.getByRole('button', {
    name: 'Następna',
    exact: true
  });
  const previous = dialog.getByRole('button', {
    name: 'Poprzednia',
    exact: true
  });
  await next.press('Enter');
  await expect(selects).toHaveCount(1);
  await expect(next).toBeFocused();
  await selects.first().selectOption('import');
  await previous.press('Space');
  await expect(selects).toHaveCount(25);
  await expect(selects.first()).toHaveValue('import');
  await expect(previous).toBeFocused();
  await next.press('Space');
  await expect(selects).toHaveCount(1);
  await expect(selects.first()).toHaveValue('import');
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.screenshot({
    path: info.outputPath('import-pages.png')
  });
  await dialog.locator('.import-commit').press('Enter');
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
  const rows = await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument({
    file_key: 'import-pages.json'
  })).dialogues);
  expect(rows).toHaveLength(26);
  expect(rows.filter(row => row.source_text.startsWith('Changed source'))).toHaveLength(2);
  expect(rows.filter(row => row.source_text.startsWith('Original source'))).toHaveLength(24);
});
for (const width of [390, 1280]) test(`import arrows leave the underlying dialogue unchanged at ${width}px`, async ({
  page
}) => {
  const trigger = await importKeyboard(page, width, 26);
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(1));
  const before = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
  await trigger.press('Enter');
  const dialog = page.locator('#import-review-dialog');
  const cancel = dialog.getByRole('button', {
    name: 'Anuluj',
    exact: true
  });
  await cancel.focus();
  await page.keyboard.press('ArrowRight');
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(before);
  await page.keyboard.press('ArrowLeft');
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(before);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await projectTab(page,'editor');
  await page.locator('#btn-next').focus();
  await page.keyboard.press('ArrowRight');
  expect(await page.evaluate(() => scriptNekoTestHTTP.index())).toBe(2);
  await page.keyboard.press('ArrowLeft');
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(before);
});
for (const width of [390, 1280]) test(`larger import preserves all 1001 choices with bounded rows at ${width}px`, async ({
  page
}, info) => {
  test.setTimeout(120000);
  const metadata = await importCase(page, 1001);
  await page.setViewportSize({
    width,
    height: 844
  });
  const revisions = await page.evaluate(async () => Object.fromEntries((await scriptNekoTestHTTP.entries()).map(row => [row.id, row.revision])));
  expect(Object.keys(revisions)).toHaveLength(1001);
  await projectTools(page);await page.locator('#import-review-btn').focus();
  const timing = await page.evaluate(async () => {
    performance.clearResourceTimings();
    const start = performance.now();
    await ScriptNekoEditor.actions.openImportReview();
    const ready = performance.now();
    await new Promise(requestAnimationFrame);
    const request = performance.getEntriesByType('resource').filter(r => r.name.endsWith('/import-plans')).at(-1);
    return {
      previewToDOMMs: ready - start,
      previewToFrameMs: performance.now() - start,
      previewHttpMs: request.responseEnd - request.startTime,
      previewBytes: request.decodedBodySize
    };
  });
  const dialog = page.locator('#import-review-dialog'),
    selects = dialog.locator('select');
  const next = dialog.getByRole('button', {
    name: 'Następna',
    exact: true
  });
  const pageTimes = [];
  for (let index = 0; index < 41; index++) {
    await expect(selects).toHaveCount(index === 40 ? 1 : 25);
    await page.evaluate(index => {
      document.querySelectorAll('#import-review-dialog select').forEach((select, row) => {
        select.value = index === 0 && row === 0 ? 'keep' : 'import';
        select.dispatchEvent(new Event('change', {
          bubbles: true
        }));
      });
    }, index);
    if (index < 40) pageTimes.push(await next.evaluate(button => {
      const start = performance.now();
      button.click();
      return performance.now() - start;
    }));
  }
  await expect(dialog).toContainText('Strona 41/41 · 1001 zmian');
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.screenshot({
    path: info.outputPath('larger-import.png')
  });
  const response = page.waitForResponse(r => r.url().endsWith('/apply') && r.request().method() === 'POST');
  await dialog.locator('.import-commit').press('Enter');
  const saved = await response;
  expect(saved.status()).toBe(200);
  const choices = saved.request().postDataJSON().choices;
  expect(Object.keys(choices)).toHaveLength(1001);
  expect(Object.values(choices).filter(value => value === 'keep')).toHaveLength(1);
  expect((await saved.json()).entries).toHaveLength(1000);
  await expect(dialog).toHaveCount(0);
  const rows = await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument({
    file_key: 'import-pages.json'
  })).dialogues);
  expect(rows).toHaveLength(1001);
  expect(rows.filter(row => row.source_text.startsWith('Changed source') && row.revision === revisions[row.id] + 1)).toHaveLength(1000);
  expect(rows.filter(row => row.source_text.startsWith('Original source') && row.revision === revisions[row.id])).toHaveLength(1);
  const apply = await page.evaluate(() => {
    const r = performance.getEntriesByType('resource').filter(r => r.name.endsWith('/apply')).at(-1);
    return {
      applyHttpMs: r.responseEnd - r.startTime,
      applyBytes: r.decodedBodySize
    };
  });
  const metrics = {
    width,
    units: 1001,
    sourceBytes: metadata.source_bytes,
    ...timing,
    ...apply,
    pageRenderMedianMs: [...pageTimes].sort((a, b) => a - b)[20],
    pageRenderMaxMs: Math.max(...pageTimes)
  };
  await info.attach('import-measurements', {
    body: JSON.stringify(metrics, null, 2),
    contentType: 'application/json'
  });
  console.log('IMPORT_MEASUREMENTS ' + JSON.stringify(metrics));
});
for (const lost of ['network', 'malformed']) test(`import ${lost} acknowledgement freezes choices and retries the same plan`, async ({
  page
}) => {
  await importCase(page);
  await page.evaluate(() => ScriptNekoEditor.actions.openImportReview(null, 'import-case.json'));
  const dialog = page.locator('#import-review-dialog'),
    commit = dialog.locator('.import-commit');
  await dialog.locator('select').selectOption('import');
  const requests = [];
  let release, reached;
  const blocked = new Promise(r => release = r),
    entered = new Promise(r => reached = r);
  await page.route('**/import-plans/*/apply', async route => {
    requests.push({
      url: route.request().url(),
      body: route.request().postDataJSON()
    });
    const response = await route.fetch();
    if (requests.length === 1) {
      reached();
      await blocked;
      if (lost === 'network') await route.abort('failed');else await route.fulfill({
        json: {
          success: true
        }
      });
    } else await route.fulfill({
      response
    });
  });
  await commit.click();
  await entered;
  await expect(commit).toBeDisabled();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeVisible();
  release();
  await expect(commit).toHaveText('Ponów potwierdzenie importu');
  await expect(dialog.locator('select')).toBeDisabled();
  const revision = await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument({
    file_key: 'import-case.json'
  })).dialogues[0].revision);
  await commit.click();
  await expect(dialog).toHaveCount(0);
  expect(requests).toHaveLength(2);
  expect(requests[0]).toEqual(requests[1]);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument({
    file_key: 'import-case.json'
  })).dialogues[0].revision)).toBe(revision);
});
test('late import preview cannot open over another entry', async ({
  page
}) => {
  await importCase(page);
  await chooseFile(page, 'dialogue.json');
  let release, reached;
  const blocked = new Promise(r => release = r),
    entered = new Promise(r => reached = r);
  await page.route('**/import-plans', async route => {
    const response = await route.fetch();
    reached();
    await blocked;
    await route.fulfill({
      response
    });
  });
  await page.evaluate(() => {
    window.pendingImport = ScriptNekoEditor.actions.openImportReview(null, 'import-case.json');
  });
  await entered;
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(scriptNekoTestHTTP.index() === 0 ? 1 : 0));
  release();
  await page.evaluate(() => window.pendingImport);
  await expect(page.locator('#import-review-dialog')).toHaveCount(0);
});
test('sync stops between bounded batches and preserves completed results', async ({
  page
}) => {
  await importCase(page);
  let release, reached;
  const blocked = new Promise(r => release = r),
    entered = new Promise(r => reached = r);
  const calls = [];
  try {
    await page.route('**/document-sync', async route => {
      const body = route.request().postDataJSON();
      calls.push(body);
      reached();
      await blocked;
      await route.fulfill({
        json: {
          success: true,
          results: body.sources.map(source => ({
            source,
            status: 'synchronized',
            count: 1
          }))
        }
      });
    });
    await page.route('**/api/v1/projects/*/files', route => route.fulfill({
      json: {
        success: true,
        files: Array.from({
          length: 26
        }, (_, i) => ({
          file_key: 'synthetic-' + i + '.json',
          document_id: null,
          workflow_revision: 0,
          entry_count: 0,
          translated_count: 0,
          pipeline_status: 'untranslated',
          assigned_to: null
        }))
      }
    }), {
      times: 1
    });
    await page.evaluate(() => {
      window.batchSync = ScriptNekoEditor.actions.syncAll();
    });
    await entered;
    await page.evaluate(() => ScriptNekoEditor.actions.syncAll());
    release();
    await page.evaluate(() => window.batchSync);
    expect(calls).toHaveLength(1);
    expect(calls[0].sources).toHaveLength(25);
    await expect(page.locator('#ed-toast')).toContainText('Zatrzymano: 25 plików, 25 wpisów');
  } finally {
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
for (const malformed of [false, true]) test(`import receipt after suspension ${malformed ? 'keeps a malformed acknowledgement uncertain and retries exactly' : 'closes only after a valid acknowledgement without replay'}`, async ({
  page
}) => {
  await importCase(page);
  await page.evaluate(() => ScriptNekoEditor.actions.openImportReview(null, 'import-case.json'));
  const dialog = page.locator('#import-review-dialog');
  await expect(dialog).toBeVisible();
  await dialog.locator('select').selectOption('import');
  const before = await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument({
    file_key: 'import-case.json'
  })).dialogues[0].revision);
  const requests = [];
  let release;
  let markHeld, markCompleted;
  const receiptHeld = new Promise(resolve => markHeld = resolve),
    receiptCompleted = new Promise(resolve => markCompleted = resolve);
  await page.route('**/import-plans/*/apply', async route => {
    requests.push({
      path: new URL(route.request().url()).pathname,
      body: route.request().postDataJSON()
    });
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (requests.length !== 1) return route.fulfill({
      response
    });
    markHeld();
    await new Promise(resolve => {
      release = resolve;
    });
    if (malformed) await route.fulfill({
      json: {
        success: true,
        operation_id: 'forged-operation',
        entries: []
      }
    });else await route.fulfill({
      response
    });
    markCompleted();
  });
  try {
    await dialog.locator('.import-commit').click();
    await receiptHeld;
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide', {
      persisted: true
    })));
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', {
      persisted: true
    })));
    await expect(dialog.locator('.import-commit')).toBeDisabled();
    release();
    await receiptCompleted;
    if (malformed) {
      await expect(dialog.locator('.import-commit')).toHaveText('Ponów potwierdzenie importu');
      await expect(dialog.locator('select')).toBeDisabled();
      await dialog.locator('.import-commit').click();
      await expect.poll(() => requests.length).toBe(2);
      expect(requests[1]).toEqual(requests[0]);
    } else expect(requests).toHaveLength(1);
    await expect(dialog).toHaveCount(0);
    const after = await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument({
      file_key: 'import-case.json'
    })).dialogues[0]);
    expect(after.revision).toBe(before + 1);
    expect(after.source_text).toBe('Changed source');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('late sync refresh preserves a different file and its unsent draft', async ({
  page
}) => {
  await importCase(page);
  await chooseFile(page, 'import-case.json');
  let release, reached, releaseDraft;
  const blocked = new Promise(r => release = r),
    entered = new Promise(r => reached = r),
    draftHeld = new Promise(r => releaseDraft = r);
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() === 'PATCH' && route.request().postDataJSON()?.changes?.target_text === 'Unsent import draft') await draftHeld;
    return route.continue();
  });
  await page.route('**/api/v1/projects/*/files', async route => {
    const response = await route.fetch();
    reached();
    await blocked;
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  try {
    await page.evaluate(() => {
      window.pendingRefresh = ScriptNekoEditor.actions.syncAll();
    });
    await entered;
    await chooseFile(page, 'dialogue.json');
    await page.evaluate(() => {
      const input = document.getElementById('tgt-ta');
      input.value = 'Unsent import draft';
      input.classList.add('dirty');
      scriptNekoTestDOM.input();
    });
    release();
    await page.evaluate(() => window.pendingRefresh);
    await expect(page.locator('#file-list').getByRole('button', {name:'dialogue.json', exact:true, includeHidden:true})).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#tgt-ta')).toHaveValue('Unsent import draft');
    await expect(page.locator('#tgt-ta')).toHaveClass(/dirty/);
  } finally {
    release(); releaseDraft();
    await page.unrouteAll({behavior:'wait'});
  }
});
test('mobile reviewed import shows both sources and applies only an explicit choice', async ({
  browser
}, testInfo) => {
  const context = await browser.newContext({
    viewport: {
      width: 390,
      height: 844
    }
  });
  await context.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  const page = await context.newPage();
  try {
    await page.goto(origin + '/__fixture_login');
    await page.evaluate(() => scriptNekoTestDOM.ready());
    await page.evaluate(() => I18N.setLang('pl'));
    const synchronized = page.waitForResponse(response => response.url().endsWith('/document-sync'));
    await page.evaluate(() => ScriptNekoEditor.actions.syncAll());
    expect((await synchronized).status()).toBe(200);
    const prepared = await page.evaluate(async () => (await scriptNekoApi.raw('/__fixture_import_case', {
      method: 'POST'
    })).json());
    expect(prepared.fixture).toBe(true);
    const initialRevision = await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument({
      file_key: 'import-case.json'
    })).dialogues[0].revision);
    await page.evaluate(async () => {
      await ScriptNekoEditor.actions.syncAll();
      await ScriptNekoEditor.actions.openImportReview(null, 'import-case.json');
    });
    const dialog = page.locator('#import-review-dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText('Original source');
    await expect(dialog).toContainText('Changed source');
    await expect(dialog.locator('select')).toHaveValue('keep');
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await page.screenshot({
      path: testInfo.outputPath('mobile-import.png')
    });
    await dialog.locator('select').selectOption('import');
    await dialog.getByText('Importuj nowe i wybrane zmiany', {
      exact: true
    }).click();
    await expect(dialog).toHaveCount(0);
    const result = await page.evaluate(() => scriptNekoTestHTTP.readDocument({
      file_key: 'import-case.json'
    }));
    expect(result.dialogues[0].source_text).toBe('Changed source');
    expect(result.dialogues[0].revision).toBe(initialRevision + 1);
    const repeated = await page.evaluate(() => scriptNekoTestHTTP.request('/import-plans', 'POST', {
      source_key: 'import-case.json'
    }));
    expect(repeated.plan.changes).toEqual([]);
  } finally {
    await context.close();
  }
});
test('project language controls save a neutral nonlegacy pair on mobile', async ({
  browser
}, testInfo) => {
  const context = await browser.newContext({
    viewport: {
      width: 390,
      height: 844
    }
  });
  await context.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  const page = await context.newPage();
  await handleDialogs(page, dialog => dialog.accept());
  try {
    await page.goto(origin + '/__fixture_login');
    await page.goto(origin + '/');
    await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
    const project = await page.evaluate(async () => (await scriptNekoApi.raw('/api/v1/projects', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        folder: 'Locales',
        name: 'Locales',
        templates: ['fixture'],
        engine: 'deepseek',
        source_locale: 'ja',
        target_locale: 'pl'
      })
    })).json());
    expect(project.prompt_mode).toBe('default');
    await page.goto(origin+'/editor/Locales/?project_id='+project.id+'#tab=settings');
    await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
    await expect(page.locator('#v3-config-source')).toHaveValue('ja');
    await chooseProjectLanguage(page,'target','de','de');
    await expect(page.locator('#v3-config-preset')).toHaveValue('default');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    await page.screenshot({path: testInfo.outputPath('mobile-languages.png')});
    const acknowledgement=page.waitForResponse(response => response.request().method()==='PATCH' && response.url().endsWith('/projects/'+project.id+'/configuration'));
    await page.locator('#v3-config-save').click();
    expect((await acknowledgement).status()).toBe(200);
    await expect(page.locator('#v3-config-save')).toBeEnabled();
    const saved = await page.evaluate(async id => (await scriptNekoApi.raw('/api/v1/projects/' + id)).json(), project.id);
    expect([saved.source_locale, saved.target_locale, saved.prompt_mode]).toEqual(['ja', 'de', 'default']);
  } finally {
    await context.close();
  }
});
