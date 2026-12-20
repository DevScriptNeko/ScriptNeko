"use strict";

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const {
  chooseFile,
  readCatalog
} = require('./editor_ui_files.cjs');
async function start(page) {
  await page.setViewportSize({
    width: 1280,
    height: 900
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  // Create the project without opening a second editor and interrupting
  // its live subscription as the editor under test starts.
  const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
  const login = await page.request.get(origin + '/__fixture_login');
  expect(login.status()).toBe(200);
  const token = (await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const prepared = await page.request.post(origin + '/__fixture_batch', {
    headers: {'X-CSRF-Token': token}, data: {}
  });
  expect(prepared.status()).toBe(200);
  const fixture = await prepared.json();
  await page.goto(origin + `/editor/${fixture.folder}/`);
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
  const file = (await readCatalog(page)).find(row => row.file_key === 'a.json');
  return {
    file,
    folder: fixture.folder,
    entries: await rows(page, file)
  };
}
async function rows(page, file) {
  const result = await page.evaluate(file => scriptNekoTestHTTP.request(`/documents/${file.document_id}/entries`), file);
  expect(result.success).toBe(true);
  return result.dialogues;
}
async function edit(page, entry, changes) {
  const result = await page.evaluate(({
    entry,
    changes
  }) => scriptNekoApi.result(`/api/v1/projects/${entry.project_id}/documents/${entry.document_id}/entries/${entry.id}`, {
    method: 'PATCH',
    json: {
      changes,
      expected_revision: entry.revision,
      operation_id: scriptNekoApi.operationId()
    }
  }), {
    entry,
    changes
  });
  expect(result.success).toBe(true);
  return result.entries[0];
}
async function transition(page, name) {
  await page.evaluate(name => window.dispatchEvent(new PageTransitionEvent(name, {
    persisted: true
  })), name);
}
for (const useLocal of [false, true]) test(`a conflict choice must review a newer remote version before ${useLocal ? 'resubmitting' : 'discarding'} local text`, async ({
  page
}) => {
  const {
      file,
      entries
    } = await start(page),
    entry = entries[0];
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  const localBodies = [];
  await page.route('**/api/v1/projects/*/documents/*/entries/*', route => {
    if (route.request().method() === 'PATCH' && route.request().postDataJSON().changes.target_text === 'Keep my local text') localBodies.push(route.request().postDataJSON());
    return route.continue();
  });
  await page.locator('#tgt-ta').fill('Keep my local text');
  const first = await edit(page, entry, {
    target_text: 'First remote version'
  });
  const dialog = page.locator('#edit-conflict-dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('pre').nth(1)).toHaveText('First remote version');
  await page.evaluate(() => scriptNekoTransportProbe.socket().connect());
  await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
  const latest = await edit(page, first, {
    target_text: 'Newer remote version'
  });
  await expect.poll(() => page.evaluate(id => scriptNekoTestStorage.editor().records[id]?.remote?.target_text, entry.id)).toBe('Newer remote version');
  const choice = useLocal ? 'Keep my text and retry the save' : 'Load server version';
  await dialog.getByRole('button', {
    name: choice,
    exact: true
  }).click();
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('pre').nth(1)).toHaveText('Newer remote version');
  await expect(page.locator('#tgt-ta')).toHaveValue('Keep my local text');
  await dialog.getByRole('button', {
    name: choice,
    exact: true
  }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('#tgt-ta')).not.toHaveClass(/dirty/);
  const expected = useLocal ? 'Keep my local text' : 'Newer remote version';
  await expect(page.locator('#tgt-ta')).toHaveValue(expected);
  expect((await rows(page, file))[0].target_text).toBe(expected);
  expect(localBodies).toHaveLength(useLocal ? 2 : 1);
  if (useLocal) {
    expect(localBodies[1].expected_revision).toBe(latest.revision);
    expect(localBodies[1].operation_id).not.toBe(localBodies[0].operation_id);
  }
});
test('a lock note keeps its original entry when keyboard navigation selects another entry', async ({
  page
}) => {
  const {
    file,
    entries
  } = await start(page);
  await page.locator('#lock-btn').click();
  await page.locator('#lock-note-input').fill('Note for the original entry');
  await page.locator('.lock-note-box').getByRole('heading').click();
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('#dlg-counter')).toHaveText('2 / 2');
  await page.locator('[onclick="ScriptNekoEditor.actions.confirmLock()"] ').click();
  await expect.poll(async () => {
    const latest = await rows(page, file);
    return latest.find(row => row.id === entries[0].id).lock_note;
  }).toBe('Note for the original entry');
  const latest = await rows(page, file);
  expect(!!latest.find(row => row.id === entries[0].id).is_locked).toBe(true);
  expect(!!latest.find(row => row.id === entries[1].id).is_locked).toBe(false);
  await expect(page.locator('#tgt-ta')).toBeEditable();
});
for (const width of [390, 1280]) test(`lock cancellation at ${width}px preserves theme and mobile actions`, async ({
  page
}) => {
  const {
    file
  } = await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.locator('#lock-btn').click();
  await page.locator('#lock-note-input').fill('Cancelled lock note');
  await expect(page.locator('#lock-note-modal')).toHaveClass(/show/);
  if (width === 390) await page.keyboard.press('Escape');else await page.locator('[onclick="ScriptNekoEditor.actions.closeLockModal()"] ').click();
  await expect(page.locator('#lock-note-modal')).not.toHaveClass(/show/);
  expect(!!(await rows(page, file))[0].is_locked).toBe(false);
  await expect(page.locator('#tgt-ta')).toBeEditable();
});
for (const receipt of ['valid', 'lost', 'forged']) test(`translation ${receipt} receipt settles while suspended without automatic replay`, async ({
  page
}) => {
  const {
      file,
      entries
    } = await start(page),
    entry = entries[0],
    text = 'Original suspended translation';
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  let held = false,
    release,
    completed = false;
  const bodies = [];
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (bodies.length !== 1) return route.fulfill({
      response
    });
    held = true;
    await new Promise(resolve => release = resolve);
    try {
      if (receipt === 'lost') return await route.abort();
      if (receipt === 'forged') return await route.fulfill({
        response,
        json: {
          ...(await response.json()),
          operation_id: 'foreign_receipt_123456789'
        }
      });
      return await route.fulfill({
        response
      });
    } finally {
      completed = true;
    }
  });
  try {
    await page.locator('#tgt-ta').fill(text);
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide');
    release();
    await expect.poll(() => completed).toBe(true);
    if (receipt === 'valid') await expect.poll(() => page.evaluate(id => !!scriptNekoTestStorage.editor().records[id], entry.id)).toBe(false);
    await expect(page.locator('#tgt-ta')).toHaveValue(text);
    await transition(page, 'pageshow');
    if (receipt === 'valid') {
      await expect(page.locator('#tgt-ta')).not.toHaveClass(/dirty/);
      expect(bodies).toHaveLength(1);
      expect(await page.evaluate(id => scriptNekoTestStorage.editor().records[id], entry.id)).toBeUndefined();
    } else {
      await expect(page.locator('#tgt-ta')).toHaveClass(/dirty/);
      expect(await page.evaluate(id => scriptNekoTestStorage.editor().records[id].request.operation_id, entry.id)).toBe(bodies[0].operation_id);
      // Explicitly editing and restoring this text requests a save. Resume itself sends none.
      await page.locator('#tgt-ta').press('End');
      await page.locator('#tgt-ta').press('Space');
      await page.locator('#tgt-ta').press('Backspace');
      await expect(page.locator('#tgt-ta')).not.toHaveClass(/dirty/);
      expect(bodies).toHaveLength(2);
      expect(bodies[1]).toEqual(bodies[0]);
    }
    expect((await rows(page, file))[0].target_text).toBe(text);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('an accepted save preserves newer typing across suspension and saves it with a new intent', async ({
  page
}) => {
  const {
      file,
      entries
    } = await start(page),
    entry = entries[0];
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  let held = false,
    release;
  const bodies = [];
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (bodies.length !== 1) return route.fulfill({
      response
    });
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  try {
    await page.locator('#tgt-ta').fill('First accepted text');
    await expect.poll(() => held).toBe(true);
    await page.locator('#tgt-ta').fill('Newer typed text');
    await transition(page, 'pagehide');
    release();
    await expect.poll(() => page.evaluate(id => scriptNekoTestStorage.editor().records[id]?.request, entry.id)).toBeUndefined();
    expect(bodies).toHaveLength(1);
    await expect(page.locator('#tgt-ta')).toHaveValue('Newer typed text');
    await transition(page, 'pageshow');
    await expect(page.locator('#tgt-ta')).not.toHaveClass(/dirty/);
    await expect(page.locator('#tgt-ta')).toHaveValue('Newer typed text');
    expect(bodies).toHaveLength(2);
    expect(bodies[1].operation_id).not.toBe(bodies[0].operation_id);
    expect(bodies[1].expected_revision).toBeGreaterThan(bodies[0].expected_revision);
    expect((await rows(page, file))[0].target_text).toBe('Newer typed text');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('a late conflict keeps its draft without opening a dialog over another entry', async ({
  page
}) => {
  const {
      file,
      entries
    } = await start(page),
    entry = entries[0];
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await edit(page, entry, {
    target_text: 'Server text for first entry'
  });
  let held = false,
    release;
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    const response = await route.fetch();
    expect(response.status()).toBe(409);
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  try {
    await page.locator('#tgt-ta').fill('Local text for first entry');
    await expect.poll(() => held).toBe(true);
    await page.locator('#btn-next').click();
    await expect(page.locator('#dlg-counter')).toHaveText('2 / 2');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect.poll(() => page.evaluate(id => scriptNekoTestStorage.editor().records[id]?.remote?.target_text, entry.id)).toBe('Server text for first entry');
    await expect(page.locator('#edit-conflict-dialog')).toHaveCount(0);
    await expect(page.locator('#tgt-ta')).toHaveValue(entries[1].target_text);
    await page.locator('#btn-prev').click();
    await expect(page.locator('#tgt-ta')).toHaveValue('Local text for first entry');
    await page.locator('#tgt-ta').press('End');
    await page.locator('#tgt-ta').press('Space');
    await page.locator('#tgt-ta').press('Backspace');
    await expect(page.locator('#edit-conflict-dialog')).toBeVisible();
    await page.locator('#edit-conflict-dialog').getByRole('button', {
      name: 'Load server version',
      exact: true
    }).click();
    await expect(page.locator('#tgt-ta')).toHaveValue('Server text for first entry');
    expect((await rows(page, file))[0].target_text).toBe('Server text for first entry');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('failed conflict persistence keeps the local draft and the reviewed dialog available', async ({
  page
}) => {
  const {
    file,
    entries
  } = await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await page.locator('#tgt-ta').fill('Local draft preserved on storage failure');
  await edit(page, entries[0], {
    target_text: 'Reviewed remote text'
  });
  const dialog = page.locator('#edit-conflict-dialog');
  await expect(dialog).toBeVisible();
  const stored = await page.evaluate(() => scriptNekoTestStorage.editor());
  await page.evaluate(key => {
    const set = Storage.prototype.setItem;
    window.editorStorageQuota = true;
    Storage.prototype.setItem = function (candidate, value) {
      if (window.editorStorageQuota && this === sessionStorage && candidate === key) throw new DOMException('Synthetic draft quota', 'QuotaExceededError');
      return set.call(this, candidate, value);
    };
  }, stored.key);
  await dialog.getByRole('button', {
    name: 'Load server version',
    exact: true
  }).click();
  await expect(dialog).toBeVisible();
  await expect(page.locator('#tgt-ta')).toHaveValue('Local draft preserved on storage failure');
  expect(await page.evaluate(() => scriptNekoTestStorage.editor().raw)).toBe(stored.raw);
  await expect(page.locator('#ed-toast')).toContainText('Draft storage is unavailable');
  await page.evaluate(() => window.editorStorageQuota = false);
  await dialog.getByRole('button', {
    name: 'Load server version',
    exact: true
  }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('#tgt-ta')).toHaveValue('Reviewed remote text');
  expect((await rows(page, file))[0].target_text).toBe('Reviewed remote text');
});
test('a resumed metadata receipt preserves the caret of the same newer local draft', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  let held = false,
    release;
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  try {
    await page.locator('#lock-btn').click();
    await page.locator('#lock-note-input').fill('Caret test note');
    await page.locator('[onclick="ScriptNekoEditor.actions.confirmLock()"] ').click();
    await expect.poll(() => held).toBe(true);
    await page.locator('#tgt-ta').fill('Newer local draft with a selected fragment');
    await page.locator('#tgt-ta').evaluate(field => field.setSelectionRange(2, 7, 'backward'));
    await transition(page, 'pagehide');
    release();
    await transition(page, 'pageshow');
    await expect(page.locator('#tgt-ta')).not.toBeEditable();
    await expect(page.locator('#tgt-ta')).toHaveValue('Newer local draft with a selected fragment');
    expect(await page.locator('#tgt-ta').evaluate(field => [field.selectionStart, field.selectionEnd, field.selectionDirection])).toEqual([2, 7, 'backward']);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('retrying a lost lock receipt clears its recovery action while preserving a newer remote unlock', async ({
  page
}) => {
  const {
    file,
    entries
  } = await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  const bodies = [];
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH' || route.request().postDataJSON().changes.is_locked !== true) return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    return bodies.length === 1 ? route.abort() : route.fulfill({
      response
    });
  });
  await page.locator('#lock-btn').click();
  await page.locator('#lock-note-input').fill('Superseded lock');
  await page.locator('[onclick="ScriptNekoEditor.actions.confirmLock()"] ').click();
  await expect(page.locator('#entry-write-error button')).toBeEnabled();
  const locked = (await rows(page, file))[0],
    unlocked = await edit(page, locked, {
      is_locked: false,
      lock_note: ''
    });
  // Deliver the resumed canonical read after the older retry receipt. The read
  // belongs to the same selection and must survive its presentation refresh.
  let releaseRefresh,heldRefresh=false;
  await page.route(`**/documents/${file.document_id}/entries?*`,async route=>{
    const response=await route.fetch();
    expect((await response.json()).dialogues[0].revision).toBe(unlocked.revision);
    heldRefresh=true;await new Promise(resolve=>releaseRefresh=resolve);
    await route.fulfill({response});
  },{times:1});
  try {
  await transition(page, 'pagehide');
  await transition(page, 'pageshow');
  await expect.poll(()=>heldRefresh).toBe(true);
  await expect(page.locator('#entry-write-error button')).toBeEnabled();
  await expect(page.locator('#tgt-ta')).toBeEditable();
  await page.locator('#entry-write-error button').click();
  await expect(page.locator('#entry-write-error')).toHaveCount(0);
  releaseRefresh();
  await expect(page.locator('#tgt-ta')).toBeEditable();
  await expect(page.locator('#lock-note-bar')).not.toHaveClass(/show/);
  const current = (await rows(page, file))[0];
  expect(current.revision).toBe(unlocked.revision);
  expect(current.is_locked).toBe(0);
  expect(bodies).toHaveLength(2);
  expect(bodies[1]).toEqual(bodies[0]);
  expect(current.revision).toBe(entries[0].revision + 2);
  } finally {releaseRefresh?.();await page.unrouteAll({behavior:'wait'});}
});
for (const lost of [false, true]) test(`lock ${lost ? 'lost' : 'valid'} receipt is observed after suspension with the original command`, async ({
  page
}) => {
  const {
    file
  } = await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  let held = false,
    completed = false,
    release;
  const bodies = [];
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (bodies.length !== 1) return route.fulfill({
      response
    });
    held = true;
    await new Promise(resolve => release = resolve);
    try {
      return lost ? await route.abort() : await route.fulfill({
        response
      });
    } finally {
      completed = true;
    }
  });
  try {
    await page.locator('#lock-btn').click();
    await page.locator('#lock-note-input').fill('Original suspended note');
    await page.locator('[onclick="ScriptNekoEditor.actions.confirmLock()"] ').click();
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide');
    release();
    await expect.poll(() => completed).toBe(true);
    await transition(page, 'pageshow');
    await expect(page.locator('#tgt-ta')).not.toBeEditable();
    await expect(page.locator('#lock-note-text')).toHaveText('Original suspended note');
    expect(bodies).toHaveLength(1);
    if (lost) {
      await expect(page.locator('#entry-write-error button')).toBeEnabled();
      // An already visible recovery action must be rebound after another suspension.
      await transition(page, 'pagehide');
      await transition(page, 'pageshow');
      await page.locator('#entry-write-error button').click();
      await expect(page.locator('#entry-write-error')).toHaveCount(0);
      expect(bodies).toHaveLength(2);
      expect(bodies[1]).toEqual(bodies[0]);
    } else await expect(page.locator('#entry-write-error')).toHaveCount(0);
    expect((await rows(page, file))[0].lock_note).toBe('Original suspended note');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('20 conflict suspension cycles release all old dialog actions and restore one reviewed dialog', async ({
  page
}) => {
  await page.addInitScript(() => {
    const listeners = new Map(),
      add = EventTarget.prototype.addEventListener,
      remove = EventTarget.prototype.removeEventListener;
    EventTarget.prototype.addEventListener = function (type, listener, options) {
      if (this instanceof HTMLDialogElement || this instanceof HTMLButtonElement && this.closest('#edit-conflict-dialog')) {
        const records = listeners.get(this) || [];
        records.push({
          type,
          listener
        });
        listeners.set(this, records);
      }
      return add.call(this, type, listener, options);
    };
    EventTarget.prototype.removeEventListener = function (type, listener, options) {
      listeners.set(this, (listeners.get(this) || []).filter(record => record.type !== type || record.listener !== listener));
      return remove.call(this, type, listener, options);
    };
    window.conflictResourceEvidence = () => [...listeners].filter(([node]) => node instanceof HTMLDialogElement && node.id === 'edit-conflict-dialog' || node instanceof HTMLButtonElement && node.closest('#edit-conflict-dialog')).reduce((total, [, records]) => total + records.length, 0);
  });
  const {
    entries
  } = await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await page.locator('#tgt-ta').fill('Conflict kept across twenty suspensions');
  await edit(page, entries[0], {
    target_text: 'Reviewed server text'
  });
  const dialog = page.locator('#edit-conflict-dialog');
  await expect(dialog).toBeVisible();
  expect(await page.evaluate(() => conflictResourceEvidence())).toBe(4);
  for (let cycle = 0; cycle < 20; cycle++) {
    await transition(page, 'pagehide');
    await expect(dialog).toHaveCount(0);
    expect(await page.evaluate(() => conflictResourceEvidence())).toBe(0);
    await transition(page, 'pageshow');
    await expect(dialog).toHaveCount(1);
    // Complete the polling handshake before suspending again so pagehide can close its transport.
    await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id),
        {intervals: [100, 200]}).toMatch(/^[a-f0-9]{32}$/);
    await expect(dialog.locator('pre').first()).toHaveText('Conflict kept across twenty suspensions');
    expect(await page.evaluate(() => conflictResourceEvidence())).toBe(4);
  }
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide', {
    persisted: false
  })));
  await expect(dialog).toHaveCount(0);
  expect(await page.evaluate(() => conflictResourceEvidence())).toBe(0);
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('#dlg-counter')).toHaveText('1 / 2');
});
// Password hashing, real login and three independent editor sessions are bounded
// fixture preparation. The conflict/history/TM workflow keeps its 60-second budget.
const threeAccountTest = test.extend({
  editingAccounts: [async ({page, browser}, use) => {
    const {file, folder, entries} = await start(page),
      contexts = [], editors = [page], createdAccounts = [];
    const suffix = Date.now().toString(36), password = 'synthetic-editor-password-123';
    try {
    for (let index = 1; index < 3; index++) {
      const username = `editing-${suffix}-${index}`;
      const account = await page.evaluate(data => scriptNekoApi.request('/api/v1/users', {
        method: 'POST',
        json: data
      }), {
        username,
        password,
        role: 'admin'
      });
      expect(account.id).toBeGreaterThan(0);
      createdAccounts.push(account.id);
      const context = await browser.newContext({
        viewport: {
          width: 1280,
          height: 900
        }
      });
      contexts.push(context);
      const other = await context.newPage();
      editors.push(other);
      await other.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
      await other.goto('http://127.0.0.1:20136/login');
      await other.locator('[name=username]').fill(username);
      await other.locator('[name=password]').fill(password);
      await other.locator('button[type=submit]').click();
      await other.waitForURL('http://127.0.0.1:20136/');
      const session = await (await other.request.get('http://127.0.0.1:20136/api/v1/session')).json();
      expect(session.user.id).toBe(account.id);
      await other.goto(`http://127.0.0.1:20136/editor/${folder}/`);
      await other.evaluate(()=>scriptNekoTestDOM.ready());
      await chooseFile(other, 'a.json');
      await expect(other.locator('#tgt-ta')).toBeVisible();
    }
      await use({file, entries, editors, suffix});
    } finally {
      for (const context of contexts) await context.close();
      for (const id of createdAccounts) {
        const account = await page.evaluate(id => scriptNekoApi.request(`/api/v1/users/${id}/activation`, {
          method: 'PUT', json: {active: false}
        }), id);
        expect(account.id).toBe(id);
        expect(account.is_active === 0 || account.is_active === false).toBe(true);
      }
    }
  }, {timeout: 60000}]
});

threeAccountTest('three separate accounts edit one revision and resolve two conflicts without duplicate history or TM', async ({
  page, editingAccounts: {file, entries, editors, suffix}
}) => {
  const entry = entries[0];
  let releaseEdits;
  const history = async () => {
    const result = await page.evaluate(id => scriptNekoTestHTTP.request(`/entries/${id}/history`), entry.id);
    expect(result.success).toBe(true);
    return result.history;
  };
  try {
    const accounts = await Promise.all(editors.map(async editor => (await (await editor.request.get('http://127.0.0.1:20136/api/v1/session')).json()).user.id));
    expect(new Set(accounts).size).toBe(3);
    for (const editor of editors) await editor.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
    const before = await history(),
      results = [],
      texts = accounts.map(id => `Concurrent account ${id} ${suffix}`);
    const initialMemory = await page.evaluate(source => scriptNekoTestHTTP.request('/translation-memory/suggestions', 'POST', {
      source
    }), entry.source_text);
    expect(initialMemory.success).toBe(true);
    const initialUsage = initialMemory.suggestions.find(row => row.source_text === entry.source_text)?.usage_count || 0;
    let waiting = 0;
    const barrier = new Promise(resolve => releaseEdits = resolve);
    for (const [index, editor] of editors.entries()) await editor.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
      if (route.request().method() !== 'PATCH') return route.continue();
      const body = route.request().postDataJSON();
      if (++waiting === 3) releaseEdits();
      await barrier;
      const response = await route.fetch();
      results.push({
        index,
        status: response.status(),
        body
      });
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await Promise.all(editors.map((editor, index) => editor.locator('#tgt-ta').fill(texts[index])));
    await expect.poll(() => results.length).toBe(3);
    expect(results.map(result => result.status).sort()).toEqual([200, 409, 409]);
    for (const result of results) expect(result.body.expected_revision).toBe(entry.revision);
    const winner = results.find(result => result.status === 200).index,
      losers = results.filter(result => result.status === 409).map(result => result.index);
    await expect(editors[winner].locator('#tgt-ta')).not.toHaveClass(/dirty/);
    for (const index of losers) {
      await expect(editors[index].locator('#edit-conflict-dialog')).toBeVisible();
      await expect(editors[index].locator('#tgt-ta')).toHaveValue(texts[index]);
    }
    expect((await history()).length).toBe(before.length + 1);
    const retained = losers[0],
      discarded = losers[1],
      retaining = editors[retained],
      discarding = editors[discarded];
    await retaining.locator('#edit-conflict-dialog').getByRole('button', {
      name: 'Keep my text and retry the save',
      exact: true
    }).click();
    await expect(retaining.locator('#tgt-ta')).not.toHaveClass(/dirty/);
    expect((await history()).length).toBe(before.length + 2);
    await transition(discarding, 'pagehide');
    await transition(discarding, 'pageshow');
    await expect.poll(() => discarding.evaluate(id => scriptNekoTestStorage.editor().records[id]?.remote?.target_text, entry.id)).toBe(texts[retained]);
    const dialog = discarding.locator('#edit-conflict-dialog'),
      load = dialog.getByRole('button', {
        name: 'Load server version',
        exact: true
      });
    // Review whichever snapshot resume displayed; a newer one requires another click.
    if ((await dialog.locator('pre').nth(1).textContent()) !== texts[retained]) {
      await load.click();
      await expect(dialog).toBeVisible();
      await expect(dialog.locator('pre').nth(1)).toHaveText(texts[retained]);
    }
    await load.click();
    await expect(discarding.locator('#tgt-ta')).toHaveValue(texts[retained]);
    for (const editor of editors) {
      await editor.reload();
      await expect(editor.locator('#tgt-ta')).toHaveValue(texts[retained]);
      expect(await editor.evaluate(id => scriptNekoTestStorage.editor().records[id], entry.id)).toBeUndefined();
    }
    const latest = (await rows(page, file))[0];
    expect(latest.revision).toBe(entry.revision + 2);
    expect((await history()).length).toBe(before.length + 2);
    const tm = await page.evaluate(source => scriptNekoTestHTTP.request('/translation-memory/suggestions', 'POST', {
      source
    }), entry.source_text);
    expect(tm.success).toBe(true);
    // Canonical TM keeps one current translation per source and counts each
    // committed edit; earlier versions remain in history, not extra TM rows.
    expect(tm.suggestions).toHaveLength(1);
    expect(tm.suggestions[0].target_text).toBe(texts[retained]);
    expect(tm.suggestions[0].usage_count).toBe(initialUsage + 2);
    expect(tm.suggestions.some(row => row.target_text === texts[discarded])).toBe(false);
  } finally {
    releaseEdits?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
