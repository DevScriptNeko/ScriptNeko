"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const {
  chooseFile,
  readCatalog
} = require('./editor_ui_files.cjs');
const createButton = page => page.locator('#tasks-new-view .btn-editor-primary');
const replyButton = page => page.locator('#tasks-detail-view .comment-form .btn-editor-primary');
async function start(page) {
  await page.setViewportSize({
    width: 1280,
    height: 900
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await handleDialogs(page, dialog => dialog.accept());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_batch', {
    method: 'POST',
    json: {}
  }));
  await page.goto(`${origin}/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  return (await readCatalog(page)).find(row => row.file_key === 'a.json');
}
async function transition(page, name) {
  await page.evaluate(name => window.dispatchEvent(new PageTransitionEvent(name, {
    persisted: true
  })), name);
  if (name === 'pageshow') await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
}
async function createTask(page, title, body = '') {
  const result = await page.evaluate(({
    title,
    body
  }) => scriptNekoTestHTTP.request('/tasks', 'POST', {
    command_version: 2,
    title,
    body,
    operation_id: scriptNekoApi.operationId()
  }), {
    title,
    body
  });
  expect(result.success).toBe(true);
  return result.task_id;
}
async function open(page, id) {
  await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
  await page.locator('#tasks-list-body .task-card').filter({
    hasText: 'Lifecycle task'
  }).locator('.sn-task-title-button').click();
  await expect(page.locator('#tasks-detail-title')).toHaveText('Lifecycle task');
  const result = await page.evaluate(id => scriptNekoTestHTTP.request('/tasks/' + id), id);
  expect(result.success).toBe(true);
  return result.task;
}
async function row(page, id) {
  return page.evaluate(id => scriptNekoTestHTTP.request('/tasks/' + id), id);
}
for (const receipt of ['valid', 'lost', 'forged']) test(`task create ${receipt} receipt is observed after resume with one command and original context`, async ({
  page
}) => {
  const file = await start(page);
  await page.locator('[onclick="ScriptNekoEditor.actions.openTaskFromEntry()"] ').click();
  await page.locator('#tasks-new-title').fill('Lifecycle created task');
  await page.locator('#tasks-new-body').fill('Original body');
  let held = false,
    release,
    id;
  const bodies = [];
  await page.route('**/tasks', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    const result = await response.json();
    id = result.task_id;
    if (bodies.length !== 1) return route.fulfill({
      response
    });
    held = true;
    await new Promise(resolve => release = resolve);
    if (receipt === 'lost') return route.abort();
    return receipt === 'forged' ? route.fulfill({
      response,
      json: {
        ...result,
        operation_id: 'foreign_receipt_123456789'
      }
    }) : route.fulfill({
      response
    });
  });
  try {
    await createButton(page).click();
    await expect.poll(() => held).toBe(true);
    await expect(createButton(page)).toBeDisabled();
    await transition(page, 'pagehide');
    await transition(page, 'pageshow');
    await expect(page.locator('#tasks-new-title')).toHaveValue('Lifecycle created task');
    expect(bodies).toHaveLength(1);
    release();
    if (receipt !== 'valid') {
      await expect(createButton(page)).toBeEnabled();
      await expect(page.locator('#ed-toast.show.err:visible')).toHaveText(receipt === 'lost' ? 'Disconnected from the server.' : 'Task acknowledgement is invalid. Keep the draft and retry the same command.');
      await expect(page.locator('#tasks-new-view')).toBeVisible();
      expect(bodies).toHaveLength(1);
      await createButton(page).click();
      await expect(page.locator('#tasks-new-view')).toBeHidden();
      expect(bodies).toHaveLength(2);
      expect(bodies[1]).toEqual(bodies[0]);
    } else {
      await expect(page.locator('#tasks-new-view')).toBeHidden();
      expect(bodies).toHaveLength(1);
    }
    const canonical = await row(page, id);
    expect(canonical.success).toBe(true);
    expect(canonical.task.document_id).toBe(file.document_id);
    expect(canonical.task.entry_id).toBe(bodies[0].entry_id);
    const rows = await page.evaluate(() => scriptNekoTestHTTP.request('/tasks?q=Lifecycle%20created%20task'));
    expect(rows.tasks).toHaveLength(1);
    expect(bodies[0].command_version).toBe(2);
    expect(bodies[0].document_id).toBe(file.document_id);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('an accepted create that settles while suspended preserves newer title and body in the same form', async ({
  page
}) => {
  await start(page);
  await page.locator('[onclick="ScriptNekoEditor.actions.openTaskFromEntry()"] ').click();
  await page.locator('#tasks-new-title').fill('Accepted original title');
  await page.locator('#tasks-new-body').fill('Accepted original body');
  let release,
    held = false;
  const bodies = [];
  await page.route('**/tasks', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  try {
    await createButton(page).click();
    await expect.poll(() => held).toBe(true);
    await page.locator('#tasks-new-title').fill('Newer title');
    await page.locator('#tasks-new-body').fill('Newer body');
    await transition(page, 'pagehide');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#tasks-new-view')).toBeVisible();
    await expect(page.locator('#tasks-new-title')).toHaveValue('Newer title');
    await transition(page, 'pageshow');
    await expect(createButton(page)).toBeEnabled();
    await expect(page.locator('#tasks-new-view')).toBeVisible();
    await expect(page.locator('#tasks-new-title')).toHaveValue('Newer title');
    await expect(page.locator('#tasks-new-body')).toHaveValue('Newer body');
    expect(bodies).toHaveLength(1);
    const rows = await page.evaluate(() => scriptNekoTestHTTP.request('/tasks?q=Accepted%20original%20title'));
    expect(rows.tasks).toHaveLength(1);
    expect((await row(page, rows.tasks[0].id)).task.body).toBe('Accepted original body');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
for (const lost of [false, true]) test(`task reply ${lost ? 'lost' : 'valid'} receipt survives suspension with one accepted reply`, async ({
  page
}) => {
  await start(page);
  const id = await createTask(page, 'Lifecycle task');
  await open(page, id);
  let held = false,
    release;
  const bodies = [];
  await page.route(`**/tasks/${id}/comments`, async route => {
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (bodies.length !== 1) return route.fulfill({
      response
    });
    held = true;
    await new Promise(resolve => release = resolve);
    return lost ? route.abort() : route.fulfill({
      response
    });
  });
  try {
    await page.locator('#tasks-comment-input').fill('Original reply');
    await replyButton(page).click();
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide');
    await transition(page, 'pageshow');
    expect(bodies).toHaveLength(1);
    release();
    await expect(replyButton(page)).toBeEnabled();
    if (lost) {
      await expect(page.locator('#ed-toast.show.err:visible')).toHaveText('Disconnected from the server.');
      await expect(page.locator('#tasks-comment-input')).toHaveValue('Original reply');
      await replyButton(page).click();
      await expect(page.locator('#tasks-comment-input')).toHaveValue('');
      expect(bodies).toHaveLength(2);
      expect(bodies[1]).toEqual(bodies[0]);
    } else {
      await expect(page.locator('#tasks-comment-input')).toHaveValue('');
      expect(bodies).toHaveLength(1);
    }
    await expect(page.locator('#tasks-comments-list .comment-card')).toHaveCount(1);
    // The accepted reply is already visible; its own subsequent read must preserve a new draft.
    await page.locator('#tasks-comment-input').fill('Newer unsent reply');
    await transition(page, 'pagehide');
    await transition(page, 'pageshow');
    await expect(page.locator('#tasks-comment-input')).toHaveValue('Newer unsent reply');
    const canonical = await page.evaluate(id => scriptNekoTestHTTP.request(`/tasks/${id}/comments?limit=20&offset=last`), id);
    expect(canonical.total).toBe(1);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('a reply receipt that settles while suspended does not clear a newer draft', async ({
  page
}) => {
  await start(page);
  const id = await createTask(page, 'Lifecycle task');
  await open(page, id);
  let held = false,
    release;
  const bodies = [];
  await page.route(`**/tasks/${id}/comments`, async route => {
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  try {
    await page.locator('#tasks-comment-input').fill('Accepted reply');
    await replyButton(page).click();
    await expect.poll(() => held).toBe(true);
    await page.locator('#tasks-comment-input').fill('Newer unsent reply');
    await transition(page, 'pagehide');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await transition(page, 'pageshow');
    await expect(replyButton(page)).toBeEnabled();
    await expect(page.locator('#tasks-comment-input')).toHaveValue('Newer unsent reply');
    await expect(page.locator('#tasks-comments-list .comment-card')).toHaveCount(1);
    expect(bodies).toHaveLength(1);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
for (const kind of ['status', 'delete']) for (const lost of [false, true]) test(`${lost ? 'lost' : 'valid'} ${kind} receipt after resume keeps the original command through a fresh canonical read`, async ({
  page
}) => {
  await start(page);
  const id = await createTask(page, 'Lifecycle task'),
    before = await open(page, id);
  let held = false,
    release;
  const bodies = [];
  const method = kind === 'status' ? 'PATCH' : 'DELETE';
  await page.route(`**/tasks/${id}`, async route => {
    if (route.request().method() !== method) return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (bodies.length !== 1) return route.fulfill({
      response
    });
    held = true;
    await new Promise(resolve => release = resolve);
    return lost ? route.abort() : route.fulfill({
      response
    });
  });
  const action = async () => kind === 'status' ? await page.locator('#tasks-detail-metadata-retry').isVisible() ? page.locator('#tasks-detail-metadata-retry').click() : page.locator('#tasks-detail-status').selectOption('in_progress') : page.locator('#tasks-detail-delete-btn').click();
  try {
    await action();
    await expect.poll(() => held).toBe(true);
    const committed = await row(page, id);
    await transition(page, 'pagehide');
    await transition(page, 'pageshow');
    if (kind === 'status') await expect(page.locator('#tasks-detail-status')).toHaveValue('in_progress');
    release();
    if (lost) {
      await expect(page.locator('#ed-toast.show.err:visible')).toHaveText('Disconnected from the server.');
      expect(bodies).toHaveLength(1);
      await action();
      if (kind === 'delete') await expect(page.locator('#tasks-detail-view')).toBeHidden();else await expect.poll(() => bodies.length).toBe(2);
      expect(bodies).toHaveLength(2);
      expect(bodies[1]).toEqual(bodies[0]);
      expect(bodies[1].expected_revision).toBe(before.revision);
    } else {
      if (kind === 'delete') await expect(page.locator('#tasks-detail-view')).toBeHidden();else await expect(page.locator('#tasks-detail-status')).toHaveValue('in_progress');
      await page.unrouteAll({
        behavior: 'wait'
      });
      expect(bodies).toHaveLength(1);
    }
    const after = await row(page, id);
    if (kind === 'delete') {
      expect(committed).toMatchObject({
        success: false,
        code: 'not_found'
      });
      expect(after).toMatchObject({
        success: false,
        code: 'not_found'
      });
    } else expect(after).toEqual(committed);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('a held detail read and reference lookup cannot paint or navigate after their view is replaced', async ({
  page
}) => {
  await start(page);
  const file = (await readCatalog(page)).find(row => row.file_key === 'a.json');
  const entries = await page.evaluate(file => scriptNekoTestHTTP.request(`/documents/${file.document_id}/entries`), file);
  const entry = entries.dialogues[1];
  const id = await createTask(page, 'Lifecycle task', 'Reference #' + entry.id);
  let held = false,
    release;
  await page.route(`**/tasks/${id}`, async route => {
    const response = await route.fetch(),
      data = await response.json();
    data.task.title = 'Obsolete title';
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response,
      json: data
    });
  }, {
    times: 1
  });
  try {
    await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
    await page.locator('#tasks-list-body .task-card .sn-task-title-button').click();
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide');
    await transition(page, 'pageshow');
    await expect(page.locator('#tasks-detail-title')).toHaveText('Lifecycle task');
    await page.locator('#tasks-comment-input').fill('Preserve reply draft');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#tasks-detail-title')).toHaveText('Lifecycle task');
    await expect(page.locator('#tasks-comment-input')).toHaveValue('Preserve reply draft');
    const other = await createTask(page, 'Replacement task');
    held = false;
    await page.route(`**/entries/${entry.id}/location`, async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    });
    const source = await page.locator('#src-ta').textContent();
    await page.locator('#tasks-detail-body [data-task-entry]').click();
    await expect.poll(() => held).toBe(true);
    await page.locator('[onclick="ScriptNekoEditor.actions.closeTaskDetail()"] ').click();
    await page.locator('#tasks-list-body .task-card').filter({
      hasText: 'Replacement task'
    }).locator('.sn-task-title-button').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('Replacement task');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#tasks-modal')).toBeVisible();
    await expect(page.locator('#tasks-detail-title')).toHaveText('Replacement task');
    await expect(page.locator('#src-ta')).toHaveText(source);
    expect((await row(page, other)).success).toBe(true);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('suspension releases a pending task search timer and resume issues only a fresh filtered read', async ({
  page
}) => {
  await page.addInitScript(() => {
    const schedule = window.setTimeout,
      clear = window.clearTimeout,
      pending = new Set();
    window.setTimeout = function (callback, delay, ...args) {
      let id;
      id = schedule.call(this, () => {
        pending.delete(id);
        callback(...args);
      }, delay);
      if (delay === 150) pending.add(id);
      return id;
    };
    window.clearTimeout = function (id) {
      pending.delete(id);
      return clear.call(this, id);
    };
    window.taskSearchTimerCount = () => pending.size;
  });
  await start(page);
  await createTask(page, 'Lifecycle task');
  await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
  const queries = [];
  page.on('request', request => {
    const url = new URL(request.url());
    if (url.pathname.endsWith('/tasks') && url.searchParams.get('q') === 'Lifecycle task') queries.push(url.search);
  });
  // Input and suspension in the same turn make cancellation deterministic without sleeping.
  const counts = await page.evaluate(() => {
    const input = document.getElementById('tasks-search');
    input.value = 'Lifecycle task';
    input.dispatchEvent(new Event('input', {
      bubbles: true
    }));
    const before = taskSearchTimerCount();
    window.dispatchEvent(new PageTransitionEvent('pagehide', {
      persisted: true
    }));
    return [before, taskSearchTimerCount()];
  });
  expect(counts).toEqual([1, 0]);
  expect(queries).toHaveLength(0);
  await transition(page, 'pageshow');
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(1);
  await expect(page.locator('#tasks-search')).toHaveValue('Lifecycle task');
  expect(queries).toHaveLength(1);
  expect(await page.evaluate(() => taskSearchTimerCount())).toBe(0);
});
test('a late read-state failure cannot report an error over a replacement task', async ({
  page
}) => {
  await start(page);
  await createTask(page, 'Lifecycle task');
  await createTask(page, 'Replacement task');
  let held = false,
    release;
  await page.route('**/tasks/read-state', async route => {
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Obsolete read-state failure'
      }
    });
  }, {
    times: 1
  });
  try {
    await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
    await page.locator('#tasks-list-body .task-card').filter({
      hasText: 'Lifecycle task'
    }).locator('.sn-task-title-button').click();
    await expect.poll(() => held).toBe(true);
    await page.locator('[onclick="ScriptNekoEditor.actions.closeTaskDetail()"] ').click();
    await page.locator('#tasks-list-body .task-card').filter({
      hasText: 'Replacement task'
    }).locator('.sn-task-title-button').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('Replacement task');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#tasks-detail-title')).toHaveText('Replacement task');
    await expect(page.locator('#ed-toast')).not.toContainText('Obsolete read-state failure');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('a held task reference is cancelled when keyboard navigation leaves an entry and returns to it', async ({
  page
}) => {
  const file = await start(page),
    entries = await page.evaluate(file => scriptNekoTestHTTP.request(`/documents/${file.document_id}/entries`), file);
  const target = entries.dialogues[1];
  await createTask(page, 'Lifecycle task', 'Reference #' + target.id);
  let held = false,
    release;
  await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
  await page.locator('#tasks-list-body .task-card .sn-task-title-button').click();
  await expect(page.locator('#tasks-detail-title')).toHaveText('Lifecycle task');
  await page.route(`**/entries/${target.id}/location`, async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  try {
    await expect(page.locator('#dlg-counter')).toHaveText(/^1 \/ /);
    await page.locator('#tasks-detail-body [data-task-entry]').click();
    await expect.poll(() => held).toBe(true);
    // Dialogue arrow shortcuts belong to the visible Editor workspace. Leave
    // the pending task reference through public navigation before using them.
    await page.locator('.v3-nav [data-v3-tab="editor"]').click();
    await expect(page.locator('#tgt-ta')).toBeVisible();
    await page.keyboard.press('ArrowRight');
    await expect(page.locator('#dlg-counter')).toHaveText(/^2 \/ /);
    await page.keyboard.press('ArrowLeft');
    await expect(page.locator('#dlg-counter')).toHaveText(/^1 \/ /);
    await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('Lifecycle task');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#tasks-modal')).toBeVisible();
    await expect(page.locator('#dlg-counter')).toHaveText(/^1 \/ /);
    await expect(page.locator('#tasks-detail-title')).toHaveText('Lifecycle task');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
