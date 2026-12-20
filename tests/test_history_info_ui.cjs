"use strict";
const {projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page) {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  // Follow the login redirect in the request context to obtain the CSRF token
  // without starting an unrelated editor and interrupting its pending reads.
  const login = await page.request.get(origin + '/__fixture_login');
  expect(login.status()).toBe(200);
  const token = (await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const prepared = await page.request.post(origin + '/__fixture_relay', {
    headers: {'X-CSRF-Token': token}, data: {}
  });
  expect(prepared.status()).toBe(200);
  const data = await prepared.json();
  expect(data.fixture).toBe(true);
  await page.goto(origin + '/editor/RelayFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  expect(errors).toEqual([]);
  return data.entries;
}
async function info(page) {
  await page.evaluate(() => {
    ScriptNekoEditor.actions.openSettingsModal();
    ScriptNekoEditor.actions.switchEditorSettingsTab({
      target: document.querySelector('[onclick*="\'info\'"]')
    }, 'info');
  });
}
test('comment retry after a lost response preserves text and creates one row', async ({
  page
}) => {
  await start(page);
  const text = 'Retry <literal> @all ' + Date.now();
  let release,
    entered,
    posts = 0;
  const reached = new Promise(resolve => entered = resolve);
  const blocked = new Promise(resolve => release = resolve);
  const operations = [];
  await page.route('**/api/v1/projects/*/entries/*/comments', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    posts++;
    operations.push(route.request().postDataJSON().operation_id);
    if (posts !== 1) return route.continue();
    await route.fetch();
    entered();
    await blocked;
    await route.abort('failed');
  });
  await page.evaluate(text => {
    document.getElementById('comment-input').value = text;
    window.savingComment = ScriptNekoEditor.actions.postComment();
  }, text);
  await reached;
  await page.evaluate(() => ScriptNekoEditor.actions.postComment());
  expect(posts).toBe(1);
  release();
  await page.evaluate(() => window.savingComment);
  expect(await page.locator('#comment-input').inputValue()).toBe(text);
  await page.evaluate(() => ScriptNekoEditor.actions.postComment());
  await expect(page.locator('#comment-input')).toHaveValue('');
  expect(posts).toBe(2);
  expect(operations[0]).toBe(operations[1]);
  const rows = await page.evaluate(async () => scriptNekoTestHTTP.request('/entries/' + (await scriptNekoTestHTTP.current()).id + '/comments'));
  expect(rows.comments.filter(row => row.comment_text === text)).toHaveLength(1);
  await expect(page.locator('#comments-list literal')).toHaveCount(0);
});
test('failed entry comments and history reads display errors instead of empty results', async ({
  page
}) => {
  await start(page);
  for (const kind of ['comments', 'history']) {
    const pattern = '**/api/v1/projects/*/entries/*/' + kind + '*';
    await page.route(pattern, route => route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic ' + kind + ' failure'
      }
    }));
    await page.evaluate(async kind => kind === 'comments' ? ScriptNekoEditor.actions.refreshComments((await scriptNekoTestHTTP.current()).id) : ScriptNekoEditor.actions.refreshEntryHistory((await scriptNekoTestHTTP.current()).id), kind);
    await expect(page.locator('#' + kind + '-list')).toHaveText('Synthetic ' + kind + ' failure');
    await page.unroute(pattern);
  }
});
test('history literal comment navigates a quoted file by keyboard on mobile', async ({
  page
}, testInfo) => {
  const entries = await start(page);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.evaluate(id => scriptNekoTestHTTP.request('/entries/' + id + '/comments', 'POST', {
    text: "History's <literal>",
    operation_id: scriptNekoApi.operationId()
  }), entries[1].id);
  await page.evaluate(() => ScriptNekoEditor.actions.openHistoryPanel());
  await expect(page.locator('#history-edits-list')).toContainText("History's <literal>");
  await expect(page.locator('#history-edits-list literal')).toHaveCount(0);
  const row = page.locator('.edit-card-file').first();
  await row.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#history-panel')).toBeHidden();
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.current())?.id)).toBe(entries[1].id);
  expect(errors).toEqual([]);
  await page.evaluate(() => ScriptNekoEditor.actions.openHistoryPanel());
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.screenshot({
    path: testInfo.outputPath('history-light.png')
  });
});
test('history ignores old reads after reopen and offers retry without losing the panel', async ({
  page
}) => {
  await start(page);
  let release, held;
  try {
    await page.route('**/api/v1/projects/*/activity?*', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        json: {
          success: true,
          total: 0,
          edits: []
        }
      });
    }, {
      times: 1
    });
    await page.evaluate(() => {
      window.oldHistory = ScriptNekoEditor.actions.openHistoryPanel();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(async () => {
      ScriptNekoEditor.actions.closeHistoryPanel();
      await ScriptNekoEditor.actions.openHistoryPanel();
    });
    const before = await page.locator('#history-edits-list').textContent();
    release();
    await page.evaluate(() => window.oldHistory);
    await expect(page.locator('#history-edits-list')).toHaveText(before);
    await page.route('**/api/v1/projects/*/activity?*', r => r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic history failure'
      }
    }), {
      times: 1
    });
    await page.evaluate(() => ScriptNekoEditor.actions.openHistoryPanel());
    await expect(page.locator('#history-edits-list')).toContainText('Synthetic history failure');
    await page.locator('#history-edits-list button').click();
    await expect(page.locator('#history-edits-list')).not.toContainText('Synthetic history failure');
  } finally {
    release?.();
  }
});
test('project info waits for load, preserves failed edits and saves literal text', async ({
  page
}, testInfo) => {
  await start(page);
  let release, held;
  try {
    await page.route('**/api/v1/projects/*/info', async r => {
      const response = await r.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await info(page);
    await expect.poll(() => held).toBe(true);
    await expect(page.locator('#project-info-ta')).toBeDisabled();
    release();
    await expect(page.locator('#project-info-ta')).toBeEnabled();
    await page.locator('#project-info-ta').fill("Info's <literal>\n" + 'Long info '.repeat(100));
    await page.route('**/api/v1/projects/*/info', r => r.request().method() === 'PATCH' ? r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic info failure'
      }
    }) : r.continue(), {
      times: 1
    });
    await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
    await expect(page.locator('#project-info-status')).toContainText('Synthetic info failure');
    expect(await page.locator('#project-info-ta').inputValue()).toContain("Info's <literal>");
    const acknowledged = page.waitForResponse(response => /\/api\/v1\/projects\/[^/]+\/info$/.test(response.url()) && response.request().method() === 'PATCH');
    await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
    const response = await acknowledged;
    expect(response.ok()).toBe(true);
    const receipt = await response.json();
    expect(receipt.info_text).toBe("Info's <literal>\n" + 'Long info '.repeat(100).trimEnd());
    await expect(page.locator('#project-info-ta')).toHaveValue(receipt.info_text);
    await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
    await info(page);
    await expect(page.locator('#project-info-ta')).toHaveValue("Info's <literal>\n" + 'Long info '.repeat(100).trimEnd());
    await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'light'));
    await page.screenshot({
      path: testInfo.outputPath('project-info-light.png')
    });
  } finally {
    release?.();
  }
});
test('project info preserves a newer typed draft during an own acknowledgement and saves from its confirmed revision', async ({page}) => {
  await start(page);
  await info(page);
  const field = page.locator('#project-info-ta');
  const save = page.locator('#settings-pane-info').getByRole('button', {name: 'Save', exact: true});
  await expect(field).toBeEnabled();
  const submitted = '  First saved <literal>  ', newer = '  Newer typed <draft>  ';
  const writes = [];
  let release, held = false;
  const blocked = new Promise(resolve => release = resolve);
  try {
    await page.route('**/api/v1/projects/*/info', async route => {
      if (route.request().method() !== 'PATCH') return route.continue();
      writes.push(route.request().postDataJSON());
      const response = await route.fetch();
      if (writes.length === 1) {held = true; await blocked;}
      await route.fulfill({response});
    });
    await field.fill(submitted);
    const firstAcknowledged = page.waitForResponse(response => /\/api\/v1\/projects\/[^/]+\/info$/.test(response.url()) && response.request().method() === 'PATCH');
    await save.click();
    await expect.poll(() => held).toBe(true);
    await expect(field).toBeEnabled();
    await expect(save).toBeDisabled();
    await field.fill(newer);
    const committed = await page.evaluate(() => scriptNekoTestHTTP.request('/info'));
    expect(committed.info_text).toBe(submitted.trim());
    expect(writes).toHaveLength(1);
    release();
    const firstResponse = await firstAcknowledged;
    expect(firstResponse.ok()).toBe(true);
    const firstReceipt = await firstResponse.json();
    expect(firstReceipt.revision).toBe(committed.revision);
    await expect(save).toBeEnabled();
    await expect(field).toHaveValue(newer);
    await expect(page.locator('#project-info-status')).toContainText('Newer edits remain unsaved');
    const secondAcknowledged = page.waitForResponse(response => /\/api\/v1\/projects\/[^/]+\/info$/.test(response.url()) && response.request().method() === 'PATCH');
    await save.click();
    const secondResponse = await secondAcknowledged;
    expect(secondResponse.ok()).toBe(true);
    const secondReceipt = await secondResponse.json();
    expect(writes).toHaveLength(2);
    expect(writes[1]).toEqual({info_text:newer,revision:firstReceipt.revision});
    expect(secondReceipt.info_text).toBe(newer.trim());
    await expect(field).toHaveValue(secondReceipt.info_text);
    await expect(page.locator('#project-info-status')).toHaveText('Saved');
    const saved = await page.evaluate(() => scriptNekoTestHTTP.request('/info'));
    expect(saved.info_text).toBe(newer.trim());
    expect(saved.revision).toBe(secondReceipt.revision);
    await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
    await info(page);
    await expect(field).toBeEnabled();
    await expect(field).toHaveValue(newer.trim());
  } finally {release?.();}
});

test('project info ignores closed reads and blocks duplicate writes across reopen', async ({
  page
}) => {
  await start(page);
  let release,
    held,
    writes = 0;
  try {
    await info(page);
    await expect(page.locator('#project-info-ta')).toBeEnabled();
    await page.route('**/api/v1/projects/*/info', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        json: {
          success: true,
          info_text: 'Old opening'
        }
      });
    }, {
      times: 1
    });
    await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
    await info(page);
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
    await info(page);
    await expect(page.locator('#project-info-ta')).toBeEnabled();
    await page.locator('#project-info-ta').fill('New opening');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#project-info-ta')).toHaveValue('New opening');
    held = false;
    await page.route('**/api/v1/projects/*/info', async r => {
      writes++;
      const response = await r.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.evaluate(() => {
      window.infoWrite = ScriptNekoEditor.actions.saveProjectInfo();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
    expect(writes).toBe(1);
    await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
    await info(page);
    await expect(page.locator('#project-info-ta')).toBeDisabled();
    release();
    await page.evaluate(() => window.infoWrite);
    await expect(page.locator('#project-info-ta')).toBeEnabled();
    await expect(page.locator('#project-info-ta')).toHaveValue('New opening');
  } finally {
    release?.();
  }
});
test('history pagination keeps rows on error, retries the same page and rejects late pages after reopen', async ({
  page
}) => {
  await start(page);
  let release,
    held,
    fail = true;
  const event = id => ({
    id,
    kind: 'comment',
    entry_id: 1,
    file_key: 'missing.json',
    unit_id: 'one',
    comment_text: 'Page ' + id,
    username: 'fixture'
  });
  await page.route('**/api/v1/projects/*/activity?*', r => {
    const offset = new URL(r.request().url()).searchParams.get('offset');
    if (offset === '0') return r.fulfill({
      json: {
        success: true,
        total: 2,
        edits: [event(1)]
      }
    });
    if (fail) {
      fail = false;
      return r.fulfill({
        status: 503,
        json: {
          success: false,
          error: 'Synthetic page failure'
        }
      });
    }
    return r.fulfill({
      json: {
        success: true,
        total: 2,
        edits: [event(2)]
      }
    });
  });
  await page.evaluate(() => ScriptNekoEditor.actions.openHistoryPanel());
  await page.evaluate(() => ScriptNekoEditor.actions.loadMoreHistory());
  await expect(page.locator('#history-edits-list')).toContainText('Page 1');
  await expect(page.locator('#history-edits-list')).toContainText('Synthetic page failure');
  await page.locator('.history-message button').click();
  await expect(page.locator('.edit-card')).toHaveCount(2);
  try {
    await page.route('**/api/v1/projects/*/activity?*offset=1', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        json: {
          success: true,
          total: 2,
          edits: [event(2)]
        }
      });
    }, {
      times: 1
    });
    await page.evaluate(() => ScriptNekoEditor.actions.openHistoryPanel());
    await page.evaluate(() => {
      window.oldPage = ScriptNekoEditor.actions.loadMoreHistory();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(async () => {
      ScriptNekoEditor.actions.closeHistoryPanel();
      await ScriptNekoEditor.actions.openHistoryPanel();
    });
    release();
    await page.evaluate(() => window.oldPage);
    await expect(page.locator('.edit-card')).toHaveCount(1);
    await expect(page.locator('#history-loading-indicator')).toBeHidden();
    await page.route('**/workflow/resolve', r => r.fulfill({
      json: {
        success: true,
        workflow: {
          document_id: 'synthetic-history'
        }
      }
    }));
    const current = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
    await page.route('**/documents/*/entries?*', r => r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic navigation failure'
      }
    }), {
      times: 1
    });
    await page.locator('.edit-card-file').click();
    await expect(page.locator('#history-edits-list')).toContainText('Synthetic navigation failure');
    expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(current);
    held = false;
    await page.route('**/documents/*/entries?*', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        json: {
          success: true,
          dialogues: [{
            id: 1
          }]
        }
      });
    }, {
      times: 1
    });
    await page.locator('.edit-card-file').click();
    await expect.poll(() => held).toBe(true);
    await page.evaluate(async () => {
      ScriptNekoEditor.actions.closeHistoryPanel();
      await ScriptNekoEditor.actions.openHistoryPanel();
    });
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#history-panel')).toBeVisible();
    expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(current);
  } finally {
    release?.();
  }
});
test('info read failure has retry and member sees literal saved info and its removal', async ({
  page,
  browser
}) => {
  await start(page);
  await page.route('**/api/v1/projects/*/info', r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic info read failure'
    }
  }), {
    times: 1
  });
  await info(page);
  await expect(page.locator('#project-info-status')).toContainText('Synthetic info read failure');
  await expect(page.locator('#project-info-ta')).toBeDisabled();
  await page.locator('#project-info-status button').click();
  await expect(page.locator('#project-info-ta')).toBeEnabled();
  await page.locator('#project-info-ta').fill('Visible <literal>');
  await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
  const member = await browser.newPage();
  try {
    await member.goto(origin + '/__fixture_relay_login');
    await member.evaluate(() => scriptNekoTestDOM.ready());
    await expect(member.locator('#sidebar-info-body')).toHaveText('Visible <literal>');
    await expect(member.locator('#sidebar-info-body literal')).toHaveCount(0);
    expect((await member.evaluate(() => scriptNekoTestHTTP.request('/info', 'PATCH', {
      info_text: 'blocked',
      revision: '0'.repeat(64)
    }))).success).toBe(false);
    await page.locator('#project-info-ta').fill('');
    await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
    await member.reload();
    await expect(member.locator('#sidebar-info-wrap')).toBeHidden();
  } finally {
    await member.context().close();
  }
});
test('two info forms preserve the losing draft and reload only after an explicit choice', async ({
  page,
  browser
}) => {
  await start(page);
  await info(page);
  await expect(page.locator('#project-info-ta')).toBeEnabled();
  const other = await browser.newPage();
  try {
    await other.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
    expect((await other.request.get(origin + '/__fixture_login', {maxRedirects: 0})).status()).toBe(302);
    await other.goto(origin + '/editor/RelayFixture/');
    await other.evaluate(() => scriptNekoTestDOM.ready());
    await info(other);
    await expect(other.locator('#project-info-ta')).toBeEnabled();
    const title = 'Concurrent info ' + Date.now();
    await page.locator('#project-info-ta').fill(title);
    await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
    await other.locator('#project-info-ta').fill('My unsaved version');
    await other.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
    await expect(other.locator('#project-info-status')).toContainText('Project info changed');
    await expect(other.locator('#project-info-ta')).toHaveValue('My unsaved version');
    expect((await other.evaluate(() => scriptNekoTestHTTP.request('/info'))).info_text).toBe(title);
    await other.locator('#project-info-status button').click();
    await expect(other.locator('#project-info-ta')).toHaveValue(title);
    await other.locator('#project-info-ta').fill('Reviewed merge');
    await other.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
    expect((await page.evaluate(() => scriptNekoTestHTTP.request('/info'))).info_text).toBe('Reviewed merge');
  } finally {
    await other.context().close();
  }
});
test('lost info acknowledgement retries the original revision and refreshes the sidebar', async ({
  page
}) => {
  await start(page);
  await info(page);
  await expect(page.locator('#project-info-ta')).toBeEnabled();
  const text = 'Lost acknowledgement ' + Date.now();
  const bodies = [];
  let lose = true;
  await page.route('**/api/v1/projects/*/info', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (lose) {
      lose = false;
      return route.abort('failed');
    }
    return route.fulfill({
      response
    });
  });
  await page.locator('#project-info-ta').fill(text);
  await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
  await expect(page.locator('#project-info-status')).toContainText('Could not reach the server');
  await expect(page.locator('#project-info-ta')).toHaveValue(text);
  await page.evaluate(() => ScriptNekoEditor.actions.saveProjectInfo());
  expect(bodies).toHaveLength(2);
  expect(bodies[0]).toEqual(bodies[1]);
  await expect(page.locator('#sidebar-info-body')).toHaveText(text);
  expect((await page.evaluate(() => scriptNekoTestHTTP.request('/info'))).info_text).toBe(text);
});
for (const width of [390, 1280]) test(`project info keyboard preserves focus through failed save and read retry at ${width}px`, async ({
  page
}) => {
  const entries = await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  async function openActivity() {
    if (width === 390) {
      await page.locator('#mobile-tools-toggle').focus();
      await page.keyboard.press('Enter');
    }
    await page.locator('#project-activity-btn').focus();
    await page.keyboard.press('Enter');
  }
  async function openFromMenu() {
    await projectTab(page,'settings',{keyboard:true});
    await projectSettingsSection(page,'info',{keyboard:true});
  }
  await openFromMenu();
  const field = page.locator('#project-info-ta'),
    save = page.locator('#settings-pane-info').getByRole('button', {
      name: 'Save',
      exact: true
    });
  await expect(field).toBeEnabled();
  await expect(field).toHaveAccessibleName('Project info');
  const draft = 'Keyboard <literal> ' + width;
  await field.fill(draft);
  await page.keyboard.press('Tab');
  await expect(save).toBeFocused();
  await page.route('**/api/v1/projects/*/info', r => r.request().method() === 'PATCH' ? r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Keyboard save failure'
    }
  }) : r.continue(), {
    times: 1
  });
  await page.keyboard.press('Enter');
  await expect(page.locator('#project-info-status')).toContainText('Keyboard save failure');
  await expect(field).toHaveValue(draft);
  await expect(save).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#sidebar-info-body')).toHaveText(draft);
  await expect(save).toBeFocused();
  let release,
    held = false;
  try {
    await page.route('**/api/v1/projects/*/info', async r => {
      if (r.request().method() !== 'PATCH') return r.continue();
      const response = await r.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await save.press('Enter');
    await expect.poll(() => held).toBe(true);
    const chooser=page.locator('#project-settings-section-select');
    const tab=await chooser.isVisible()?chooser:page.locator('#project-settings-tab-info');
    await tab.focus();
    release();
    await expect(save).toBeEnabled();
    await expect(tab).toBeFocused();
  } finally {
    release?.();
  }
  await page.keyboard.press('Escape');
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
  await expect(page.locator('#settings-modal')).toBeVisible();
  await expect(field).toHaveValue(draft);
  await projectTab(page,'editor',{keyboard:true});
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
  await expect(page.locator('#settings-modal')).toBeHidden();
  await page.route('**/api/v1/projects/*/info', r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Keyboard read failure'
    }
  }), {
    times: 1
  });
  await openFromMenu();
  await expect(page.locator('#project-info-status')).toContainText('Keyboard read failure');
  const retry = page.locator('#project-info-status button');
  const retried = page.waitForResponse(response => /\/api\/v1\/projects\/[^/]+\/info$/.test(response.url()) && response.request().method() === 'GET');
  await retry.focus();
  await expect(retry).toBeFocused();
  await page.keyboard.press('Enter');
  const retryResponse = await retried;
  expect(retryResponse.ok()).toBe(true);
  expect((await retryResponse.json()).success).toBe(true);
  await expect(field).toBeEnabled();
  await expect(field).toHaveValue(draft);
  await expect(field).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
  await expect(page.locator('#settings-modal')).toBeVisible();
  await expect(field).toHaveValue(draft);
  await expect(field).toBeFocused();
  await projectTab(page,'editor',{keyboard:true});
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
  await expect(page.locator('#settings-modal')).toBeHidden();
  await page.evaluate(id => scriptNekoTestHTTP.request('/entries/' + id + '/comments', 'POST', {
    text: 'Keyboard history link',
    operation_id: scriptNekoApi.operationId()
  }), entries[1].id);
  const current = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
  await openActivity();
  await expect(page.locator('#history-panel')).toBeVisible();
  const close = page.locator('#history-panel').getByRole('button', {
    name: '✕ Close',
    exact: true
  });
  await close.focus();
  await page.keyboard.press('Space');
  await expect(page.locator('#history-panel')).toBeHidden();
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(current);
  await openActivity();
  const link = page.locator('.edit-card').filter({
    hasText: 'Keyboard history link'
  }).first().locator('.edit-card-file');
  await expect(link).toBeVisible();
  await link.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#history-panel')).toBeHidden();
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(entries[1].id);
});
