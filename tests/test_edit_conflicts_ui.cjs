"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

const {
  chooseFile,
  readCatalog
} = require('./editor_ui_files.cjs');
const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const {
  installProjectFixtures
} = require('./project_identity_ui_helpers.cjs');
test.beforeEach(async ({
  page
}) => installProjectFixtures(page));
for (const width of [320, 390, 1280]) for (const review of [false, true]) test(`conflict keyboard restores the edited field at ${width}px review=${review}`, async ({
  page
},info) => {
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.addInitScript(width=>localStorage.setItem('gtr_theme',width===390?'dark':'light'),width);
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.fallback() : r.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => scriptNekoTransportProbe.socket()?.disconnect());
  if (review) {
    await page.goto(origin+'/');
    await page.evaluate(async () => openReviewEditor('Fixture/dialogue.json', await fixtureReviewDestination('Fixture/dialogue.json')));
  } else {
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));
    expect(fixture.folder,'Disposable fixture creation must complete before editor navigation').toMatch(/^HookFixture[a-f0-9]{8}$/);
    await page.goto(`${origin}/editor/${fixture.folder}/`);
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>scriptNekoTransportProbe.socket()?.disconnect());
  }
  const localText = `Keyboard local draft ${width} ${review}`,
    remoteText = `Keyboard server version ${width} ${review}`;
  const target = page.locator(review ? '#target-0' : '#tgt-ta');
  const row=await page.evaluate(review=>review?reviewDataCache[0]:scriptNekoTestHTTP.current(),review);
  const entryId=review?row.entry_id:row.id;
  let releaseLocal;
  const localPending=new Promise(resolve=>releaseLocal=resolve);
  // The remote write must precede the local autosave. Public HTTP observation
  // can take longer than the autosave delay; hold the local command until the
  // real competing write has committed, then allow a real 409 response.
  await page.route(`**/projects/${row.project_id}/documents/${row.document_id}/entries/${entryId}`,async route=>{
    if(route.request().method()==='PATCH'&&route.request().postDataJSON()?.changes?.target_text===localText)await localPending;
    await route.fallback();
  });
  try {
    await target.fill(localText);
    const saved = await page.evaluate(async ({
      row,
      entryId,
      remoteText
    }) => {
      return scriptNekoApi.result(`/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${entryId}`, {
        method: 'PATCH',
        json: {
          changes: {
            target_text: remoteText
          },
          expected_revision: row.revision,
          operation_id: scriptNekoApi.operationId()
        }
      });
    }, {
      row,
      entryId,
      remoteText
    });
    expect(saved.success).toBe(true);
    releaseLocal();
    const open = () => page.evaluate(review => review ? saveReviewChanges() : scriptNekoTestDOM.flush(), review);
    await open();
    const dialog = page.locator(review ? '#review-conflict-dialog' : '#edit-conflict-dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveAccessibleName(/Save conflict/);
    await expect(dialog.locator('[data-version=local] pre')).toHaveText(localText);
    await expect(dialog.locator('[data-version=server] pre')).toHaveText(remoteText);
    expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath(`conflict-${width}-${review?'review':'editor'}.png`)});
    const back = dialog.getByRole('button', {
      name: review ? 'Return to editing' : 'Continue editing',
      exact: true
    });
    await expect(back).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(target).toBeFocused();
    await expect(target).toHaveValue(localText);
    await open();
    await expect(dialog).toBeVisible();
    await back.press('Enter');
    await expect(target).toBeFocused();
    await expect(target).toHaveValue(localText);
    await open();
    await expect(dialog).toBeVisible();
    await dialog.getByRole('button', {
      name: review ? 'Load the server version' : 'Load server version',
      exact: true
    }).press('Space');
    await expect(dialog).toHaveCount(0);
    await expect(target).toHaveValue(remoteText);
    await expect(target).toBeFocused();
  } finally {releaseLocal();}
});
async function commandFixture(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_workflow', {
    method: 'POST',
    json: {}
  }))).fixture).toBe(true);
  await page.goto(origin+'/editor/WorkflowFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  // A preceding serial case may have left this shared fixture locked.
  const file = (await readCatalog(page)).find(row => row.file_key === 'a.json');
  const rows = await page.evaluate(file => scriptNekoTestHTTP.request(`/documents/${file.document_id}/entries`), file);
  if (rows.dialogues[0].is_locked) {
    const entry = rows.dialogues[0];
    expect((await page.evaluate(entry => scriptNekoApi.result(`/api/v1/projects/${entry.project_id}/documents/${entry.document_id}/entries/${entry.id}`, {
      method: 'PATCH',
      json: {
        changes: {
          is_locked: false,
          lock_note: ''
        },
        expected_revision: entry.revision,
        operation_id: scriptNekoApi.operationId()
      }
    }), entry)).success).toBe(true);
    await page.reload();
    await expect(page.locator('#tgt-ta')).toBeEditable();
  }
}
async function lockThroughControls(page, note) {
  const field = page.locator('#tgt-ta');
  if (await field.evaluate(node => node.readOnly)) {
    // Reopening a page can reveal the committed lock while its ACK remains
    // uncertain. The visible recovery action retries the existing command.
    await page.locator('#lock-btn').click();
    await expect(page.locator('#entry-write-error button')).toBeVisible();
    await page.locator('#entry-write-error button').click();
  } else {
    await page.locator('#lock-btn').click();
    await page.locator('#lock-note-input').fill(note);
    await page.locator('[onclick="ScriptNekoEditor.actions.confirmLock()"] ').click();
  }
}
test('K06d translation lost ACK then access denial keeps exact intent through reload', async ({
  page
}) => {
  await commandFixture(page);
  const entryId = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id),
    sent = [];
  let denied = true;
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    sent.push(route.request().postDataJSON());
    if (sent.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    if (denied) return route.fulfill({
      status: 403,
      json: {
        success: false,
        code: 'forbidden',
        error: 'Fixture edit access denied'
      }
    });
    return route.continue();
  });
  await page.locator('#tgt-ta').fill('Translation original intent');
  const save = () => page.evaluate(async () => {
    void 0;
    return scriptNekoTestDOM.saveCurrent(document.getElementById('tgt-ta').value);
  });
  await page.evaluate(() => scriptNekoTestDOM.flush());
  const indicator = page.locator('#save-indicator');
  const retry = indicator.getByRole('button', {name: 'Retry', exact: true});
  await expect(indicator).toContainText('Save not confirmed');
  await expect(indicator).toContainText('Network error');
  await retry.click();
  await expect(indicator).toContainText('Fixture edit access denied');
  await expect(retry).toBeEnabled();
  await expect(page.locator('#tgt-ta')).toHaveValue('Translation original intent');
  expect(await page.evaluate(async () => !!scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id]?.request)).toBe(true);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  denied = false;
  await save();
  await expect.poll(() => page.evaluate(async () => !!scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id]?.request)).toBe(false);
  expect(sent.length).toBeGreaterThanOrEqual(3);
  for (const body of sent) expect(body).toEqual(sent[0]);
  const rows = await page.evaluate(async () => scriptNekoTestHTTP.readDocument(await scriptNekoTestHTTP.file()));
  expect(rows.dialogues.find(row => row.id === entryId).target_text).toBe('Translation original intent');
});
test('K06d status and lock access denial after lost ACK preserve immutable commands across reload', async ({
  page
}) => {
  await commandFixture(page);
  const sent = [];
  let denied = true,
    first = true;
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    sent.push(route.request().postDataJSON());
    if (first) {
      first = false;
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    if (denied) return route.fulfill({
      status: 403,
      json: {
        success: false,
        code: 'forbidden',
        error: 'Fixture metadata access denied'
      }
    });
    return route.continue();
  });
  for (const kind of ['status', 'lock']) {
    const begin = sent.length;
    first = true;
    denied = true;
    if (kind === 'status') await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('translated'));else await lockThroughControls(page, 'Metadata original note');
    await expect(page.locator('#entry-write-error button')).toBeVisible();
    await page.locator('#entry-write-error button').click();
    await expect(page.locator('#entry-write-error')).toContainText('Fixture metadata access denied');
    await expect(page.locator('#entry-write-error button')).toBeEnabled();
    await page.reload();
    await page.evaluate(() => scriptNekoTestDOM.ready());
    denied = false;
    if (kind === 'status') await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('translated'));else await lockThroughControls(page, 'Metadata original note');
    await expect(page.locator('#entry-write-error')).toHaveCount(0);
    expect(sent.slice(begin)).toHaveLength(3);
    for (const body of sent.slice(begin)) expect(body).toEqual(sent[begin]);
  }
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).lock_note)).toBe('Metadata original note');
  // This fixture database is shared by serial cases; restore its editable state.
  await page.locator('#lock-btn').click();
  await expect(page.locator('#tgt-ta')).toBeEditable();
});
test('editor ignores historical folder drafts until text is explicitly recovered for the current entry', async ({
  page
}) => {
  await commandFixture(page);
  const legacy = await page.evaluate(async () => {
    const key = 'scriptneko-drafts:' + scriptNekoTestHTTP.config().USER_ID + ':' + scriptNekoTestHTTP.config().FOLDER;
    const raw = JSON.stringify({
      [(await scriptNekoTestHTTP.current()).id]: {
        content: 'Old <literal> text',
        revision: 999,
        request: {
          id: (await scriptNekoTestHTTP.current()).id,
          content: 'Do not replay',
          operation_id: 'old',
          expected_revision: 999
        }
      }
    });
    sessionStorage.setItem(key, raw);
    return {
      key,
      raw
    };
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).not.toHaveValue('Old <literal> text');
  let writes = 0;
  await page.route('**/api/v1/projects/*/documents/*/entries/*', r => {
    if (r.request().method() === 'PATCH') writes++;
    return r.continue();
  });
  const currentRevision=await page.evaluate(async()=>(await scriptNekoTestHTTP.current()).revision);
  await page.locator('#editor-recover-drafts').click();
  const dialog = page.locator('#draft-recovery-dialog');
  await expect(dialog.locator('textarea')).toHaveValue('Old <literal> text');
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await dialog.getByRole('button', {
    name: 'Copy text to current entry',
    exact: true
  }).click();
  await expect(page.locator('#tgt-ta')).toHaveValue('Old <literal> text');
  // Recovery only prepares a draft. Wait beyond the normal 900 ms autosave
  // window to prove no old command or revision was silently transmitted.
  await page.waitForTimeout(1200);
  expect(writes).toBe(0);
  expect(await page.evaluate(async () => scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id].request)).toBeUndefined();
  expect(await page.evaluate(async () => scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id].revision)).toBe(currentRevision);
  expect(await page.evaluate(key => sessionStorage.getItem(key), legacy.key)).toBe(legacy.raw);
  await page.evaluate(() => scriptNekoTestDOM.flush());
  await expect(page.locator('#tgt-ta')).not.toHaveClass(/dirty/);
  expect(writes).toBe(1);
});
test('lost status and lock acknowledgements reuse their intent after current state changes and reload', async ({
  page
}) => {
  await commandFixture(page);
  const sent = [];
  let lose = true;
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (lose) {
      lose = false;
      return route.abort();
    }
    return route.fulfill({
      response
    });
  });
  await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('translated'));
  await expect(page.locator('#entry-write-error button')).toBeVisible();
  await page.locator('#entry-write-error button').click();
  await expect(page.locator('#entry-write-error')).toHaveCount(0);
  expect(sent[1]).toEqual(sent[0]);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).entry_status)).toBe('translated');
  lose = true;
  await lockThroughControls(page, 'Keep this note');
  await expect(page.locator('#entry-write-error button')).toBeVisible();
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await lockThroughControls(page, 'Keep this note');
  await expect(page.locator('#entry-write-error')).toHaveCount(0);
  expect(sent[3]).toEqual(sent[2]);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).lock_note)).toBe('Keep this note');
});
test('a late lock receipt cannot regress a newer unlock or navigate away from another entry', async ({
  page
}) => {
  await commandFixture(page);
  let held, release;
  const blocked = new Promise(resolve => release = resolve);
  try {
    // This scenario orders a live update before an older HTTP receipt.
    // editorReady completes the HTTP snapshot, not the socket subscription.
    await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
    await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
      const response = await route.fetch();
      held = true;
      await blocked;
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await lockThroughControls(page, 'Old note');
    await expect.poll(() => held).toBe(true);
    const updated = await page.evaluate(async () => {
      const rows = await scriptNekoTestHTTP.readDocument(await scriptNekoTestHTTP.file()),
        entry = rows.dialogues[0];
      return scriptNekoTestHTTP.patch(entry, {
        changes: {
          is_locked: false,
          lock_note: ''
        },
        expected_revision: entry.revision,
        operation_id: scriptNekoApi.operationId()
      });
    });
    expect(updated.success).toBe(true);
    await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.entries())[0].revision)).toBe(updated.entries[0].revision);
    await page.locator('#btn-next').click();
    const current = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(current);
    expect(await page.evaluate(async () => (await scriptNekoTestHTTP.entries())[0].is_locked)).toBe(0);
    expect(await page.evaluate(async () => (await scriptNekoTestHTTP.entries())[0].revision)).toBe(updated.entries[0].revision);
  } finally {
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('lost translation acknowledgement recovers after reload with the same operation and preserves newer typing', async ({
  page
}) => {
  await commandFixture(page);
  const sent = [];
  let lose = true;
  await page.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (lose) {
      lose = false;
      return route.abort();
    }
    return route.fulfill({
      response
    });
  });
  await page.locator('#tgt-ta').fill('Original pending translation');
  await page.evaluate(() => scriptNekoTestDOM.flush());
  const indicator = page.locator('#save-indicator');
  await expect(indicator).toContainText('Save not confirmed');
  await expect(indicator).toContainText('Network error');
  await expect(indicator.getByRole('button', {name: 'Retry', exact: true})).toBeEnabled();
  await expect(page.locator('#tgt-ta')).toHaveValue('Original pending translation');
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.locator('#tgt-ta').fill('New typing after reconnect');
  await page.evaluate(async () => {
    void 0;
    return scriptNekoTestDOM.saveCurrent(document.getElementById('tgt-ta').value);
  });
  expect(sent[1]).toEqual(sent[0]);
  await expect(page.locator('#tgt-ta')).toHaveValue('New typing after reconnect');
  // Reload can trigger additional beforeunload/pagehide retries. Assert each
  // intent, not a fixed network-array index. Receipt recovery queues new typing.
  await expect.poll(() => page.evaluate(async () => !scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id])).toBe(true);
  const retries = sent.filter(body => body.operation_id === sent[0].operation_id);
  expect(retries.length).toBeGreaterThanOrEqual(2);
  for (const body of retries) expect(body).toEqual(sent[0]);
  const newer = sent.filter(body => body.changes.target_text === 'New typing after reconnect');
  expect(newer.length).toBeGreaterThanOrEqual(1);
  for (const body of newer) expect(body.operation_id).not.toBe(sent[0].operation_id);
  const current = await page.evaluate(async () => {
    const result = await scriptNekoTestHTTP.readDocument(await scriptNekoTestHTTP.file());
    const current=await scriptNekoTestHTTP.current();
    return result.dialogues.find(row => row.id === current.id);
  });
  expect(current.target_text).toBe('New typing after reconnect');
});
test('two real editors preserve conflicting drafts and require an explicit resolution', async ({
  browser
}, testInfo) => {
  const context = await browser.newContext({
    viewport: {
      width: 390,
      height: 844
    }
  });
  await context.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  const first = await context.newPage();
  const second = await context.newPage();
  try {
    await first.goto(origin+'/__fixture_login');
    await first.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await first.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));
    expect(fixture.folder,'Disposable fixture creation must complete before editor navigation').toMatch(/^HookFixture[a-f0-9]{8}$/);
    for (const page of [first, second]) {
      await page.goto(`${origin}/editor/${fixture.folder}/`);
      await page.evaluate(()=>scriptNekoTestDOM.ready());
      await chooseFile(page,'a.json');
      // Two independent loaded revisions; freeze automatic remote refresh
      // to exercise the server's conflict rather than only the UI guard.
      await page.evaluate(() => scriptNekoTransportProbe.socket()?.disconnect());
    }
    const targetA = first.locator('#tgt-ta');
    const targetB = second.locator('#tgt-ta');
    expect(await first.evaluate(()=>scriptNekoTestDOM.saveCurrent('First editor committed'))).toBe(true);
    await expect(targetA).toHaveValue('First editor committed');
    await targetB.fill('Local second draft');
    await second.evaluate(()=>scriptNekoTestDOM.flush());
    const dialog = second.locator('#edit-conflict-dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText('First editor committed');
    await expect(dialog).toContainText('Local second draft');
    await second.screenshot({
      path: testInfo.outputPath('mobile-conflict.png')
    });
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await dialog.getByText('Continue editing', {
      exact: true
    }).click();
    await expect(targetB).toHaveValue('Local second draft');
    await second.evaluate(async () => {
      await scriptNekoTestDOM.selectIndex(1);
      await scriptNekoTestDOM.selectIndex(0);
    });
    await expect(targetB).toHaveValue('Local second draft');
    await second.reload();
    await second.evaluate(()=>scriptNekoTestDOM.ready());
    await chooseFile(second,'a.json');
    await expect(targetB).toHaveValue('Local second draft');
    await second.evaluate(() => scriptNekoTestDOM.flush());
    await expect(dialog).toBeVisible();
    const entry = await second.evaluate(() => scriptNekoTestHTTP.current());
    expect(entry).toMatchObject({file_key:'a.json', unit_id:'a0', target_text:'First editor committed'});
    const endpoint = '/api/v1/projects/' + entry.project_id + '/documents/' + entry.document_id + '/entries/' + entry.id;
    const saved = second.waitForResponse(response => response.url() === origin + endpoint &&
      response.request().method() === 'PATCH' && response.request().postDataJSON().changes?.target_text === 'Local second draft');
    await dialog.getByText('Keep my text and retry the save', {
      exact: true
    }).click();
    const response = await saved;
    expect(response.status()).toBe(200);
    const command = response.request().postDataJSON();
    expect(command.expected_revision).toBe(entry.revision);
    const receipt = await response.json();
    expect(receipt).toMatchObject({success:true, operation_id:command.operation_id,
      entries:[{id:entry.id, target_text:'Local second draft', revision:entry.revision + 1}]});
    await second.waitForFunction(id => !scriptNekoTestStorage.editor().records[id], entry.id);
    // Check the canonical service response independently of the displayed draft.
    const result = await second.evaluate(async id => {
      const r = await scriptNekoTestHTTP.readDocument({file_key:'a.json'});
      return (r.entries || r.dialogues || r).find(row => row.id === id);
    }, entry.id);
    expect(result).toMatchObject({target_text:'Local second draft', revision:entry.revision + 1});
  } finally {
    await context.close();
  }
});
test('review preserves a conflicting draft and can explicitly load the server version', async ({
  browser
}, testInfo) => {
  const context = await browser.newContext({
    viewport: {
      width: 1280,
      height: 900
    }
  });
  await context.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  const page = await context.newPage();
  await installProjectFixtures(page);
  await handleDialogs(page, dialog => dialog.dismiss());
  try {
    await page.goto(origin+'/__fixture_login');
    await page.goto(origin+'/');
    await page.waitForFunction(() => typeof openReviewEditor === 'function');
    await page.evaluate(async () => openReviewEditor('Fixture/dialogue.json', await fixtureReviewDestination('Fixture/dialogue.json')));
    await page.locator('#target-0').fill('Review local draft');
    const saved = await page.evaluate(async () => {
      const row = reviewDataCache[0];
      return (await scriptNekoApi.raw(`/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${row.entry_id}`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          changes: {
            target_text: 'Concurrent server text'
          },
          expected_revision: row.revision,
          operation_id: scriptNekoApi.operationId()
        })
      })).json();
    });
    expect(saved.success).toBe(true);
    await page.evaluate(() => saveReviewChanges());
    const dialog = page.locator('#review-conflict-dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText('Review local draft');
    await expect(dialog).toContainText('Concurrent server text');
    await page.screenshot({
      path: testInfo.outputPath('review-conflict.png')
    });
    await dialog.getByText('Return to editing', {
      exact: true
    }).click();
    await expect(page.locator('#target-0')).toHaveValue('Review local draft');
    await page.evaluate(() => saveReviewChanges());
    await dialog.getByText('Load the server version', {
      exact: true
    }).click();
    await expect(page.locator('#target-0')).toHaveValue('Concurrent server text');
    expect(await page.evaluate(() => reviewDataCache[0].modified)).toBe(false);
  } finally {
    await context.close();
  }
});
