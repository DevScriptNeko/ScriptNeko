"use strict";

const {
  chooseFile
} = require('./editor_ui_files.cjs');
const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_queries', {
    method: 'POST',
    json: {}
  }))).fixture).toBe(true);
  // The initial paint and the startup catalogue refresh are independent.
  // Observe both before interacting with the narrow, initially closed drawer.
  await page.addInitScript(() => {
    window.queryCatalogueRefreshed = new Promise(resolve => {
      document.addEventListener('editor:file-selected', event => {
        if (event.detail.background) resolve(true);
      });
    });
  });
  await page.goto(origin + '/editor/QueryFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => window.queryCatalogueRefreshed);
  const files = page.locator('#mobile-files-toggle');
  await expect(files).toBeVisible();
  await files.click();
  await expect(files).toHaveAttribute('aria-expanded', 'true');
  await expect(page.locator('#file-list .file-item')).toHaveCount(3);
  await chooseFile(page, 'a.json');
}
async function drawer(page) {
  if ((await page.locator('#mobile-files-toggle').getAttribute('aria-expanded')) !== 'true') await page.locator('#mobile-files-toggle').click();
  if (!(await page.locator('#adv-filter-panel').evaluate(el => el.classList.contains('open')))) await page.locator('#editor-file-filter-toggle').click();
}
async function matches(page, text) {
  await expect(page.locator('#af-match-info')).toContainText(text);
}
test('advanced filters combine file status and assignment, survive navigation and reset', async ({
  page
}) => {
  await start(page);
  await drawer(page);
  await page.locator('#af-comments').check();
  await page.locator('#af-apply').click();
  await matches(page, '1 / 2');
  await expect(page.locator('#file-list .file-item')).toHaveCount(2);
  await page.locator('#editor-file-status').selectOption('translated');
  await expect(page.locator('#file-list .file-item')).toHaveCount(1);
  await page.locator('#editor-file-mine').click();
  await page.locator('#af-apply').click();
  await expect(page.locator('#file-list')).toContainText('a.json');
  await page.locator('#editor-file-status').selectOption('edited');
  await expect(page.locator('#file-list .file-item')).toHaveCount(0);
  await page.locator('#editor-file-mine').click();
  await page.locator('#af-apply').click();
  await expect(page.locator('#file-list')).toContainText("Bob's.json");
  await page.locator('#file-list .file-item').click();
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.file()).file_key)).toBe("Bob's.json");
  await page.locator('#btn-next').click();
  await expect(page.locator('#src-ta')).toContainText('Beta second');
  await drawer(page);
  await matches(page, '1 / 2');
  await page.locator('#af-unapproved').check();
  await page.locator('#af-apply').click();
  await matches(page, '0 / 2');
  await expect(page.locator('#file-list .file-item')).toHaveCount(0);
  await page.locator('#af-comments').uncheck();
  await page.locator('#af-apply').click();
  await page.locator('#af-unapproved').uncheck();
  await page.locator('#af-apply').click();
  await page.locator('#editor-file-status').selectOption('all');
  await expect(page.locator('#file-list .file-item')).toHaveCount(3);
});
test('late filter responses cannot restore a cleared filter', async ({
  page
}) => {
  await start(page);
  await drawer(page);
  let held, release;
  await page.route('**/dialogue-matches?*limit=500*', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    document.getElementById('af-comments').checked = true;
    window.oldFilter = ScriptNekoEditor.actions.applyAdvFilters();
  });
  await expect.poll(() => held).toBe(true);
  await page.locator('#af-reset').click();
  release();
  await page.evaluate(() => window.oldFilter);
  await expect(page.locator('#file-list .file-item')).toHaveCount(3);
  await expect(page.locator('#af-match-info')).toHaveText('');
});
test('search rejects late queries, short inputs and responses after closing', async ({
  page
}) => {
  await start(page);
  let held, release;
  await page.route('**/dialogue-search?*', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldSearch = ScriptNekoEditor.actions.searchDialogues('Alpha');
  });
  await expect.poll(() => held).toBe(true);
  await page.locator('#search-input').fill('Beta');
  await expect(page.locator('#search-panel-title')).toContainText('Beta');
  release();
  await page.evaluate(() => window.oldSearch);
  await expect(page.locator('#search-panel-title')).toContainText('Beta');
  await page.locator('#search-results-list .search-result-item').first().click();
  await expect(page.locator('#src-ta')).toContainText('Beta first');
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Alpha'));
  await page.locator('#search-input').fill('Al');
  await expect(page.locator('#search-panel')).toBeHidden();
});
test('filter errors, character limits and live presence share the same matching entry', async ({
  page
}, testInfo) => {
  await startWithEmptyTranslation(page);
  await page.evaluate(() => I18N.setLang('pl'));
  await drawer(page);
  await page.route('**/dialogue-matches?*limit=500*', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic filter failure'
    }
  }), {
    times: 1
  });
  await page.locator('#af-comments').check();
  await page.locator('#af-apply').click();
  await expect(page.locator('#af-match-info')).toContainText('Synthetic filter failure');
  await expect(page.locator('#file-list .file-item')).toHaveCount(0);
  await page.locator('#af-match-info button').click();
  await matches(page, '1 / 2');
  await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
  await page.evaluate(async index => {
    const snapshot = scriptNekoTransportProbe.delivered('presence.v1.snapshot').payload || scriptNekoTransportProbe.join().snapshot;
    const entry = (await scriptNekoTestHTTP.entries())[index];
    scriptNekoTransportProbe.inject('presence.v1.snapshot', {
      ...snapshot,
      revision: snapshot.revision + 10,
      users: [{
        participant_id: 'user:987',
        name: 'Other',
        color: '#aa2211',
        is_admin: false,
        user_id: 987,
        file_key: entry.file_key,
        document_id: entry.document_id,
        entry_id: entry.id
      }]
    });
  }, 0);
  await page.locator('#af-being-edited').check();
  await page.locator('#af-apply').click();
  await matches(page, '0 / 2');
  await expect(page.locator('#file-list .file-item')).toHaveCount(0);
  await page.evaluate(async index => {
    const snapshot = scriptNekoTransportProbe.delivered('presence.v1.snapshot').payload || scriptNekoTransportProbe.join().snapshot;
    const entry = (await scriptNekoTestHTTP.entries())[index];
    scriptNekoTransportProbe.inject('presence.v1.snapshot', {
      ...snapshot,
      revision: snapshot.revision + 10,
      users: [{
        participant_id: 'user:987',
        name: 'Other',
        color: '#aa2211',
        is_admin: false,
        user_id: 987,
        file_key: entry.file_key,
        document_id: entry.document_id,
        entry_id: entry.id
      }]
    });
  }, 1);
  await matches(page, '1 / 2');
  await expect(page.locator('#file-list .file-item')).toHaveCount(1);
  await page.locator('#af-reset').click();
  await page.locator('#af-charlimit').check();
  await page.locator('#af-apply').click();
  await expect(page.locator('#af-match-info')).toContainText('Podaj dodatni');
  await page.keyboard.press('Escape');
  await page.locator('#char-limit-input').fill('2');
  await drawer(page);
  await page.locator('#af-apply').click();
  await matches(page, '1 / 2');
  await expect(page.locator('#file-list .file-item')).toHaveCount(2);
  await page.locator('#file-list .file-item').filter({
    hasText: "Bob's.json"
  }).click();
  await expect(page.locator('#tgt-char-count')).toHaveText('2 zn.');
  await page.locator('#btn-next').click();
  await expect(page.locator('#src-ta')).toContainText('Beta second');
  await drawer(page);
  for (const [width, height, theme] of [[360, 800, 'dark'], [390, 844, 'light'], [844, 390, 'dark']]) {
    await page.setViewportSize({
      width,
      height
    });
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.locator('#editor-files').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    if (width === 390) await page.screenshot({
      animations: 'disabled',
      path: testInfo.outputPath('filters-mobile-light.png')
    });
  }
});
test('search pagination, scope and literal results do not mix across queries', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Paged'));
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(20);
  let held, release;
  await page.route('**/dialogue-search?*offset=20&*', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldPage = ScriptNekoEditor.actions.loadMoreSearch();
  });
  await expect.poll(() => held).toBe(true);
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Beta'));
  release();
  await page.evaluate(() => window.oldPage);
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(2);
  await expect(page.locator('#search-results-list')).not.toContainText('Paged');
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Paged'));
  await page.evaluate(() => ScriptNekoEditor.actions.loadMoreSearch());
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(25);
  expect(await page.locator('#search-results-list .search-result-item').evaluateAll(rows => new Set(rows.map(r => r.dataset.entryId)).size)).toBe(25);
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Target only'));
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(1);
  await page.locator('#scope-tgt').uncheck();
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(0);
  await expect(page.locator('#search-panel-title')).toContainText('0 result');
  await page.locator('#scope-tgt').check();
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(1);
  await page.route('**/dialogue-search?*', async route => {
    const response = await route.fetch(),
      data = await response.json();
    data.results = [{
      ...data.results[0],
      file_key: "Bob's <literal>.json",
      unit_id: 'quoted',
      source_text: "It's <img src=x onerror=alert(1)>"
    }];
    data.total = 1;
    await route.fulfill({
      response,
      json: data
    });
  }, {
    times: 1
  });
  await page.locator('#search-input').fill('Beta');
  await expect(page.locator('#search-results-list img')).toHaveCount(0);
  await expect(page.locator('#search-results-list')).toContainText("It's <img src=x onerror=alert(1)>");
});
test('closing search invalidates queued results and a delayed initial response', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Alpha'));
  let held, release;
  await page.route('**/dialogue-search?*limit=500&offset=0', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldQueue = ScriptNekoEditor.actions.openSearchAsQueue();
  });
  await expect.poll(() => held).toBe(true);
  await page.evaluate(() => ScriptNekoEditor.actions.closeSearch());
  release();
  await page.evaluate(() => window.oldQueue);
  await expect(page.locator('#queue-banner')).not.toHaveClass(/show/);
  await expect(page.locator('#queue-banner')).not.toHaveClass(/show/);
  held = false;
  await page.route('**/dialogue-search?*', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldInitial = ScriptNekoEditor.actions.searchDialogues('Beta');
  });
  await expect.poll(() => held).toBe(true);
  await page.locator('#clear-search-btn').click();
  release();
  await page.evaluate(() => window.oldInitial);
  await expect(page.locator('#search-panel')).toBeHidden();
  await page.route('**/dialogue-search?*', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic search failure'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Beta'));
  await expect(page.locator('#search-results-list')).toContainText('Synthetic search failure');
  await page.locator('#search-results-list button').click();
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(2);
  await page.locator('#open-queue-btn').click();
  await expect(page.locator('#queue-banner')).toHaveClass(/show/);
  await page.locator('#btn-next').click();
  await expect(page.locator('#src-ta')).toContainText('Beta second');
});
test('edited-by names stay literal and obsolete filter reads cannot replace newer criteria', async ({
  page
}) => {
  await startWithEmptyTranslation(page);
  await drawer(page);
  const name = 'Literal "<option>" & name';
  await page.route('**/workflow/members', async route => {
    const response = await route.fetch(),
      data = await response.json();
    data.users = [{
      ...data.users[0],
      username: name
    }];
    await route.fulfill({
      response,
      json: data
    });
  }, {
    times: 1
  });
  await page.evaluate(async () => {
    await ScriptNekoEditor.actions.refreshProjectUsers();
  });
  await expect(page.locator('#af-editedby-user option')).toHaveCount(2);
  await expect(page.locator('#af-editedby-user option').last()).toHaveText(name);
  let held, release;
  await page.route('**/dialogue-matches?*limit=500*', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    document.getElementById('af-comments').checked = true;
    window.oldCriteria = ScriptNekoEditor.actions.applyAdvFilters();
  });
  await expect.poll(() => held).toBe(true);
  await page.evaluate(() => {
    document.getElementById('af-comments').checked = false;
    document.getElementById('af-unapproved').checked = true;
    return ScriptNekoEditor.actions.applyAdvFilters();
  });
  release();
  await page.evaluate(() => window.oldCriteria);
  await matches(page, '1 / 2');
  // Observe the filter through navigation, including skipping a nonmatching row.
  await page.evaluate(async()=>{const row=(await scriptNekoTestHTTP.entries())[1];return ScriptNekoEditor.actions.navigateToEntry(row.file_key,row.id);});
  // The open file drawer deliberately owns inertness; dispatch its navigation
  // through the same published theme command while inspecting filter criteria.
  await page.evaluate(()=>ScriptNekoEditor.actions.prevDialogue());
  await expect(page.locator('#meta-key')).toHaveText('a0');
  await page.evaluate(()=>ScriptNekoEditor.actions.nextDialogue());
  await expect(page.locator('#meta-key')).toHaveText('a0');
  await page.locator('#af-editedby-user').selectOption(name);
  await page.locator('#af-apply').click();
  await matches(page, '0 / 2');
});
test('saved translations refresh active empty-translation filters', async ({
  page
}) => {
  await startWithEmptyTranslation(page);
  await drawer(page);
  await page.locator('#af-unapproved').check();
  await page.locator('#af-apply').click();
  await matches(page, '1 / 2');
  await page.keyboard.press('Escape');
  await page.locator('#tgt-ta').fill('Saved for filter acceptance');
  await page.evaluate(async () => scriptNekoTestDOM.saveCurrent(document.getElementById('tgt-ta').value));
  await drawer(page);
  await matches(page, '0 / 2');
  await page.evaluate(async () => scriptNekoTestDOM.saveCurrent(''));
  await matches(page, '1 / 2');
});
test('large files, filters and search queues collect all pages beyond the former queue cap', async ({
  page
}) => {
  await start(page);
  expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_query_pages', {
    method: 'POST',
    json: {}
  }))).fixture).toBe(true);
  await page.goto(origin + '/editor/PagingFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const requests = [];
  page.on('request', request => {
    if (!request.headers()['x-scriptneko-test-observation'] && /\/(entries|dialogue-search|dialogue-matches)\?/.test(request.url())) requests.push(new URL(request.url()));
  });
  await chooseFile(page, 'many.json');
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.entries()).length)).toBe(5105);
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(5104));
  await expect(page.locator('#src-ta')).toHaveText('Longpaged source 5104');
  await page.evaluate(() => {
    document.getElementById('af-unapproved').checked = true;
    return ScriptNekoEditor.actions.applyAdvFilters();
  });
  await expect(page.locator('#af-match-info')).toHaveText(await page.evaluate(()=>I18N.t('editor.filterMatchCount',{count:5105,total:5105})));
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Longpaged'));
  await page.evaluate(() => ScriptNekoEditor.actions.openSearchAsQueue());
  await expect(page.locator('#queue-banner')).toHaveClass(/show/);
  await expect(page.locator('#dlg-counter')).toHaveText('1 / 5105');
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.entries()).length)).toBe(5105);
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(5103));
  await page.locator('#btn-next').click();
  await expect(page.locator('#src-ta')).toHaveText('Longpaged source 5104');
  expect(requests.filter(url => url.searchParams.get('offset') === '5000')).toHaveLength(3);
  expect(requests.every(url => Number(url.searchParams.get('limit')) <= 500)).toBe(true);
});
test('a changed search page requires reload and never mixes old and new rows', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => ScriptNekoEditor.actions.searchDialogues('Paged'));
  const entry = await page.evaluate(() => document.querySelector('#search-results-list .search-result-item').dataset.entryId);
  await page.evaluate(async id => {
    // Resolve the selected result through its stable project identity.
    const location = await scriptNekoTestHTTP.request(`/entries/${id}/location`);
    if (!location.success) throw new Error(location.error);
    const rows = await scriptNekoTestHTTP.readDocument({
      file_key: location.file_key,
      document_id: location.document_id
    });
    const row = rows.dialogues.find(r => r.id === Number(id));
    const saved = await scriptNekoTestHTTP.patch(row, {
      changes: {
        target_text: 'Concurrent page change'
      },
      expected_revision: row.revision,
      operation_id: scriptNekoApi.operationId()
    });
    if (!saved.success) throw new Error(saved.error);
  }, entry);
  await page.evaluate(() => ScriptNekoEditor.actions.loadMoreSearch());
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(20);
  await expect(page.locator('#search-results-list .query-retry')).toBeVisible();
  await expect(page.locator('#search-results-list .query-retry')).toBeEnabled();
  await page.evaluate(() => ScriptNekoEditor.actions.loadMoreSearch());
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(20);
  await page.locator('#search-results-list .query-retry').click();
  await expect(page.locator('#search-results-list .query-retry')).toHaveCount(0);
  await expect(page.locator('#search-loading-indicator')).toBeHidden();
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(20);
  await page.evaluate(() => ScriptNekoEditor.actions.loadMoreSearch());
  await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(25);
});
for (const width of [390, 1280]) test(`search keyboard returns to editing and preserves retry focus at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  const input = page.locator('#search-input'),
    target = page.locator('#tgt-ta'),
    rows = page.locator('#search-results-list .search-result-item');
  await input.fill('Beta');
  await expect(page.locator('#search-panel')).toBeVisible();
  await expect(rows).toHaveCount(2);
  await expect(input).toBeFocused();
  // The render must be keyboard-ready before the next animation frame.
  const immediateFocus = await page.evaluate(async () => {
    await ScriptNekoEditor.actions.searchDialogues('Beta');
    const row = document.querySelector('#search-results-list .search-result-item');
    row.focus();
    return document.activeElement === row;
  });
  expect(immediateFocus).toBe(true);
  await rows.first().press('Enter');
  await expect(page.locator('#src-ta')).toContainText('Beta first');
  await expect(target).toBeFocused();
  await input.fill('Beta');
  await expect(page.locator('#search-panel')).toBeVisible();
  await expect(rows).toHaveCount(2);
  await rows.last().press('Space');
  await expect(page.locator('#src-ta')).toContainText('Beta second');
  await expect(target).toBeFocused();
  await input.fill('Alpha');
  await expect(page.locator('#search-panel')).toBeVisible();
  await expect(rows).toHaveCount(2);
  await page.locator('#clear-search-btn').press('Enter');
  await expect(page.locator('#search-panel')).toBeHidden();
  await expect(input).toBeFocused();
  await page.route('**/dialogue-search?*', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Keyboard search failure'
    }
  }), {
    times: 1
  });
  await input.fill('Beta');
  await expect(page.locator('#search-results-list')).toContainText('Keyboard search failure');
  await page.locator('#search-results-list button').press('Space');
  await expect(rows).toHaveCount(2);
  await expect(input).toBeFocused();
  await input.fill('Alpha');
  await expect(page.locator('#search-panel')).toBeVisible();
  await expect(rows).toHaveCount(2);
  let held, release;
  try {
    await page.route('**/documents/*/entries?*', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await rows.first().press('Enter');
    await expect.poll(() => held).toBe(true);
    await input.focus();
    release();
    await expect(page.locator('#src-ta')).toContainText('Alpha first');
    await expect(input).toBeFocused();
  } finally {
    release?.();
  }
});
for (const width of [390, 1280]) test(`filter keyboard exposes expansion and keeps retry and reset focus at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  if (width < 1025) await page.locator('#mobile-files-toggle').click();
  const trigger = page.locator('#editor-file-filter-toggle'),
    checkbox = page.locator('#af-comments'),
    info = page.locator('#af-match-info');
  await trigger.press('Enter');
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
  await page.route('**/dialogue-matches?*limit=500*', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Keyboard filter failure'
    }
  }), {
    times: 1
  });
  await checkbox.press('Space');
  await expect(checkbox).toBeFocused();
  await page.locator('#af-apply').press('Enter');
  await expect(info).toContainText('Keyboard filter failure');
  await expect(page.locator('#af-apply')).toBeFocused();
  await info.locator('button').press('Enter');
  await matches(page, '1 / 2');
  await expect(info).toBeFocused();
  const reset = page.locator('#af-reset');
  await reset.press('Space');
  await expect(checkbox).not.toBeChecked();
  await expect(info).toHaveText('');
  await expect(reset).toBeFocused();
  let held, release;
  try {
    await page.route('**/dialogue-matches?*limit=500*', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await checkbox.press('Space');
    await page.locator('#af-apply').press('Space');
    await expect.poll(() => held).toBe(true);
    await reset.focus();
    release();
    await matches(page, '1 / 2');
    await expect(reset).toBeFocused();
  } finally {
    release?.();
  }
  await trigger.press('Space');
  await expect(trigger).toHaveAttribute('aria-expanded', 'false');
  await expect(trigger).toBeFocused();
});

async function startWithEmptyTranslation(page) {
  await start(page);
  // The shared QueryFixture is seeded only once. An earlier editor test can
  // flush its draft on unload, changing both the empty and length filters.
  const first = await page.evaluate(() => scriptNekoTestHTTP.current());
  expect(first).toMatchObject({unit_id: 'a0', source_text: 'Alpha first'});
  if (first.target_text !== '') {
    expect(await page.evaluate(() => scriptNekoTestDOM.saveCurrent(''))).toBe(true);
    expect(await page.evaluate(() => scriptNekoTestHTTP.current())).toMatchObject({id: first.id, target_text: ''});
  }
  await expect(page.locator('#tgt-ta')).toHaveValue('');
}
