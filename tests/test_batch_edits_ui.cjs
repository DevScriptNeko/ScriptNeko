"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');


const {
  chooseFile
} = require('./editor_ui_files.cjs');
const {
  installStorageProbe
} = require('./editor_ui_storage.cjs');
const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function setup(page, kind = 'replace') {
  await page.addInitScript(installStorageProbe);
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_batch', {
    method: 'POST',
    json: {}
  }));
  await page.goto(`${origin}/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  await handleDialogs(page, dialog => dialog.accept());
  await open(page, kind);
}
async function open(page,kind='replace') {
  await page.evaluate(() => {
    ScriptNekoEditor.actions.openSettingsModal();
    document.querySelector('[data-project-settings-tab="tools"]').click();
  });
  await expect(page.locator('#settings-pane-bulk')).toBeVisible();
  // The file list above the tools changes their position when it loads at 390px.
  await expect(page.locator('#group-file-selector input[type="checkbox"]').first()).toBeEnabled();
  const tool = kind === 'copy-source' ? 'copy' : 'replace';
  const button = page.locator('[data-settings-tool="' + tool + '"]');
  await button.click();
  await expect(button).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('[data-settings-tool-pane="' + tool + '"]')).toBeVisible();
}
async function preview(page, kind = 'replace') {
  if (kind === 'replace') {
    await page.locator('#bulk-find').fill('Cat');
    await page.locator('#bulk-replace').fill('Dog <literal>');
    await page.locator('button[onclick="ScriptNekoEditor.actions.previewBulkReplace()"]').click();
  } else {
    await page.locator('#copy-src-only-empty').uncheck();
    await page.locator('button[onclick="ScriptNekoEditor.actions.copySourceToTarget()"]').click();
  }
  await expect(apply(page, kind)).toBeVisible();
}
function apply(page, kind) {
  return page.locator(kind === 'replace' ? '#bulk-apply-btn' : '#copy-src-result button.btn-editor-primary');
}
test('batch forged receipt revision retains the command until the real original receipt is recovered', async ({
  page
}) => {
  await setup(page);
  await preview(page);
  const sent = [];
  await page.route('**/batch-edits/replace/apply', async route => {
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (sent.length === 1) {
      const body = await response.json();
      body.entries[0].revision += 20;
      return route.fulfill({
        json: body
      });
    }
    return route.fulfill({
      response
    });
  });
  await apply(page, 'replace').click();
  await expect(apply(page, 'replace')).toHaveText('Retry');
  expect(await page.evaluate(() => !!scriptNekoTestStorage.batch().records.replace?.command)).toBe(true);
  await apply(page, 'replace').click();
  await expect(apply(page, 'replace')).toBeHidden();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
});
test('mobile preview is literal, read-only and invalidates when options change', async ({
  page
}) => {
  await setup(page);
  const before = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).target_text);
  await preview(page);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).target_text)).toBe(before);
  await expect(page.locator('#bulk-result')).toContainText('Dog <literal>');
  expect(await page.locator('#bulk-result').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.locator('#bulk-replace').fill('Different');
  await expect(apply(page, 'replace')).toBeHidden();
  await page.locator('button[onclick="ScriptNekoEditor.actions.previewBulkReplace()"]').click();
  await expect(apply(page, 'replace')).toBeVisible();
  await apply(page, 'replace').click();
  await expect(page.locator('#bulk-result')).toContainText('4');
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.current()).target_text)).toContain('Different');
});
for (const kind of ['replace', 'copy-source']) test(`${kind} retries the exact committed command after lost acknowledgement and reload`, async ({
  page
}) => {
  await setup(page, kind);
  await preview(page, kind);
  const sent = [];
  let lost = true,
    receipt;
  await page.route(`**/batch-edits/${kind}/apply`, async route => {
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    receipt = await response.json();
    if (lost) {
      lost = false;
      return route.abort();
    }
    return route.fulfill({
      response
    });
  });
  await apply(page, kind).click();
  await expect(apply(page, kind)).toHaveText('Retry');
  await expect(apply(page, kind)).toBeEnabled();
  const committed = receipt;
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page,kind);
  await expect(apply(page, kind)).toHaveText('Retry');
  await apply(page, kind).click();
  await expect(apply(page, kind)).toBeHidden();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
  expect(receipt).toEqual(committed);
});
test('late batch receipt keeps newer entry state, current navigation and local typing', async ({
  page
}) => {
  await setup(page);
  await preview(page);
  let held, release;
  await page.route('**/batch-edits/replace/apply', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  });
  await page.evaluate(() => {
    window.applying = ScriptNekoEditor.actions.applyBulkReplace();
  });
  await expect.poll(() => held).toBe(true);
  const newer = await page.evaluate(async () => {
    const rows = await scriptNekoTestHTTP.readDocument(await scriptNekoTestHTTP.file()),
      row = rows.dialogues[0];
    return scriptNekoTestHTTP.patch(row, {
      changes: {
        target_text: 'Newer external edit'
      },
      expected_revision: row.revision,
      operation_id: scriptNekoApi.operationId()
    });
  });
  expect(newer.success).toBe(true);
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.entries())[0].target_text)).toBe('Newer external edit');
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    scriptNekoTestDOM.selectIndex(1);
  });
  await page.locator('#tgt-ta').fill('Local unsaved draft');
  await page.evaluate(() => void 0);
  const current = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
  release();
  await page.evaluate(() => window.applying);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(current);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.entries())[0].target_text)).toBe('Newer external edit');
  await expect(page.locator('#tgt-ta')).toHaveValue('Local unsaved draft');
});
test('closing settings discards a late preview and permits a fresh preview', async ({
  page
}) => {
  await setup(page);
  let held, release;
  await page.locator('#bulk-find').fill('Cat');
  await page.route('**/batch-edits/replace/preview', async route => {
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
    window.previewing = ScriptNekoEditor.actions.previewBulkReplace();
  });
  await expect.poll(() => held).toBe(true);
  await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
  release();
  await page.evaluate(() => window.previewing);
  await open(page);
  await expect(apply(page, 'replace')).toBeHidden();
  await expect(page.locator('#bulk-find')).toBeEnabled();
  await preview(page);
  await expect(apply(page, 'replace')).toBeVisible();
});
test('storage quota failure blocks batch transport until the exact command can be retained', async ({
  page
}) => {
  await setup(page);
  await preview(page);
  const commands = [];
  await page.evaluate(() => {
    window.originalBatchSetItem = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('scriptneko:batch-edits:')) {
        window.failedBatchCommand = JSON.parse(value).records.replace?.command;
        throw new Error('Fixture quota exceeded');
      }
      return window.originalBatchSetItem.call(this, key, value);
    };
  });
  await page.route('**/batch-edits/replace/apply', async route => {
    commands.push(route.request().postDataJSON());
    return route.continue();
  });
  await apply(page, 'replace').click();
  await expect(page.locator('#bulk-result')).toContainText('Keep this tab open');
  await expect(apply(page, 'replace')).toBeEnabled();
  expect(commands).toHaveLength(0);
  const retained = await page.evaluate(() => failedBatchCommand);
  await page.evaluate(() => {
    Storage.prototype.setItem = window.originalBatchSetItem;
  });
  await apply(page, 'replace').click();
  await expect(apply(page, 'replace')).toBeHidden();
  expect(commands).toEqual([retained]);
});
for (const defect of ['json', 'owner', 'version', 'nested']) test(`batch ${defect} saved record stays intact and blocks the real UI`, async ({
  page
}) => {
  await setup(page);
  await preview(page);
  const evidence = await page.evaluate(async defect => {
    const {
      key,
      scope
    } = scriptNekoTestStorage.batch();
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    const options = {
      find_text: 'Cat',
      replace_with_text: 'Dog <literal>',
      case_sensitive: false,
      whole_word: false,
      use_regex: false
    };
    const plan = await scriptNekoApi.request(`/api/v1/projects/${config.PROJECT_ID}/batch-edits/replace/preview`, {
      method: 'POST',
      json: options
    });
    const saved = {
      version: 1,
      scope,
      records: {
        replace: {
          options,
          command: {
            edits: plan.edits,
            operation_id: scriptNekoApi.operationId()
          },
          preview: plan.preview
        }
      }
    };
    if (defect === 'owner') saved.scope = ['different-installation', ...scope.slice(1)];
    if (defect === 'version') saved.version = 9;
    if (defect === 'nested') delete saved.records.replace.command.edits[0].document_id;
    const raw = defect === 'json' ? '{damaged' : JSON.stringify(saved);
    sessionStorage.setItem(key, raw);
    return {
      key,
      raw
    };
  }, defect);
  const commands = [];
  await page.route('**/batch-edits/**', route => {
    commands.push(route.request().url());
    return route.continue();
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#bulk-result')).toContainText('Keep this tab open');
  await page.locator('#bulk-find').fill('Cat');
  await page.locator('button[onclick="ScriptNekoEditor.actions.previewBulkReplace()"]').click();
  await expect(apply(page, 'replace')).toBeHidden();
  expect(commands).toHaveLength(0);
  expect(await page.evaluate(key => sessionStorage.getItem(key), evidence.key)).toBe(evidence.raw);
});
test('historical batch commands are retained as evidence and never adopted by the editor', async ({
  page
}) => {
  await setup(page);
  await preview(page);
  const evidence = await page.evaluate(async () => {
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    const options = {
      find_text: 'Cat',
      replace_with_text: 'Dog <literal>',
      case_sensitive: false,
      whole_word: false,
      use_regex: false
    };
    const plan = await scriptNekoApi.request(`/api/v1/projects/${config.PROJECT_ID}/batch-edits/replace/preview`, {
      method: 'POST',
      json: options
    });
    const key = `scriptneko-batch-edits:${config.USER_ID}:${config.PROJECT_ID}`;
    const raw = JSON.stringify({
      replace: {
        options,
        command: {
          edits: plan.edits,
          operation_id: 'historical-operation'
        },
        preview: plan.preview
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
  await open(page);
  await expect(apply(page, 'replace')).toBeHidden();
  await expect(page.locator('#bulk-find')).toBeEnabled();
  expect(await page.evaluate(key => sessionStorage.getItem(key), evidence.key)).toBe(evidence.raw);
  expect(await page.evaluate(() => scriptNekoTestStorage.batch().records.replace)).toBeUndefined();
});
test('batch lost ACK and later access denial retain the exact command until receipt recovery', async ({
  page
}) => {
  await setup(page);
  await preview(page);
  const sent = [];
  await page.route('**/batch-edits/replace/apply', async route => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    if (sent.length === 2) return route.fulfill({
      status: 403,
      json: {
        success: false,
        code: 'forbidden',
        error: 'Fixture access denied'
      }
    });
    return route.continue();
  });
  await apply(page, 'replace').click();
  await expect(apply(page, 'replace')).toHaveText('Retry');
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await apply(page, 'replace').click();
  await expect(page.locator('#bulk-result')).toContainText('Fixture access denied');
  await expect(apply(page, 'replace')).toHaveText('Retry');
  await expect(page.locator('#bulk-find')).toBeDisabled();
  await apply(page, 'replace').click();
  await expect(apply(page, 'replace')).toBeHidden();
  expect(sent).toHaveLength(3);
  expect(sent[1]).toEqual(sent[0]);
  expect(sent[2]).toEqual(sent[0]);
});
test('batch rejection requires explicit local discard before another preview', async ({
  page
}) => {
  await setup(page);
  await preview(page);
  const sent = [];
  await page.route('**/batch-edits/replace/apply', route => {
    sent.push(route.request().postDataJSON());
    return route.fulfill({
      status: 409,
      json: {
        success: false,
        code: 'conflict',
        error: 'Fixture conflict'
      }
    });
  });
  await apply(page, 'replace').click();
  await expect(page.locator('#bulk-result')).toContainText('Fixture conflict');
  await expect(page.locator('#bulk-find')).toBeDisabled();
  await expect(page.locator('#bulk-result .batch-discard')).toBeVisible();
  const warnings = [];
  clearDialogHandlers(page);
  await handleDialogs(page, async dialog => {warnings.push(dialog.message());await dialog.accept();});
  await page.locator('#bulk-result .batch-discard').click();
  await expect(page.locator('#bulk-find')).toBeEnabled();
  await expect(apply(page, 'replace')).toBeHidden();
  expect(sent).toHaveLength(1);
  expect(warnings[0]).toContain('does not undo');
  await preview(page);
  await expect(apply(page, 'replace')).toBeVisible();
});
test('old batch receipt cannot regress the remote version of an unsaved draft', async ({
  page
}) => {
  await setup(page);
  await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
  // Keep this case's explicitly unsaved draft pending while real batch commits run.
  let releaseLocal;
  const localPending=new Promise(resolve=>releaseLocal=resolve);
  await page.route('**/documents/*/entries/*',async route=>{
    if(route.request().method()==='PATCH' && route.request().postDataJSON()?.changes?.target_text==='My pending draft')await localPending;
    await route.continue();
  });
  let held, release;
  try {
  await page.locator('#tgt-ta').fill('My pending draft');
  await page.evaluate(() => void 0);
  await open(page);
  await preview(page);
  await page.route('**/batch-edits/replace/apply', async route => {
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  });
  await page.evaluate(() => {
    window.pendingBatch = ScriptNekoEditor.actions.applyBulkReplace();
  });
  await expect.poll(() => held).toBe(true);
  const newer = await page.evaluate(async () => {
    const rows = await scriptNekoTestHTTP.readDocument(await scriptNekoTestHTTP.file()),
      row = rows.dialogues[0];
    return scriptNekoTestHTTP.patch(row, {
      changes: {
        target_text: 'Newest server text'
      },
      expected_revision: row.revision,
      operation_id: scriptNekoApi.operationId()
    });
  });
  expect(newer.success).toBe(true);
  await expect.poll(() => page.evaluate(async () => scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id]?.remote?.revision)).toBe(newer.entries[0].revision);
  release();
  await page.evaluate(() => window.pendingBatch);
  expect(await page.evaluate(async () => scriptNekoTestStorage.editor().records[(await scriptNekoTestHTTP.current()).id]?.remote?.revision)).toBe(newer.entries[0].revision);
  await expect(page.locator('#tgt-ta')).toHaveValue('My pending draft');
  } finally {release?.();releaseLocal();await page.unrouteAll({behavior:'wait'});}
});
