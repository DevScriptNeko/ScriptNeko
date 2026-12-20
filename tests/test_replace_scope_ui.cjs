"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  chooseFile,
  readCatalog
} = require('./editor_ui_files.cjs');
const {
  test,
  expect, projectTools
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function setup(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.request('/__fixture_batch', {
    json: {
      scenario: 'matching'
    }
  }));
  await page.goto(origin + `/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  // Selecting a file closes the mobile drawer, even when reselecting a.json.
  // Wait for that transition before projectTools decides whether to close it.
  await expect(page.locator('#mobile-files-toggle')).toHaveAttribute('aria-expanded', 'false');
  await handleDialogs(page, d => d.accept());
  return fixture;
}
async function open(page) {
  await projectTools(page);
  await expect(page.locator('#settings-pane-bulk')).toBeVisible();
}
async function preview(page, find = 'Cat', replacement = 'Dog') {
  await page.locator('#bulk-find').fill(find);
  await page.locator('#bulk-replace').fill(replacement);
  const response = page.waitForResponse(r => r.url().endsWith('/batch-edits/replace/preview'));
  await page.locator('button[onclick="ScriptNekoEditor.actions.previewBulkReplace()"]').click();
  return (await response).json();
}
test('replacement combines explicit file and status scope and ignores navigation filters', async ({
  page
}, info) => {
  await setup(page);
  const selected = await page.evaluate(async () => {
    const row = await scriptNekoTestHTTP.current();
    const result = await scriptNekoTestHTTP.patch(row, {
      changes: {
        entry_status: 'translated'
      },
      expected_revision: row.revision,
      operation_id: scriptNekoApi.operationId()
    });
    if (!result.success) throw Error(result.error);
    return {
      id: row.id,
      document_id: row.document_id
    };
  });
  // The navigation filter hides translated entries; explicit batch scope must still select one.
  await page.evaluate(() => ScriptNekoEditor.actions.setFileStatusFilter('untranslated'));
  await open(page);
  await page.locator('#bulk-scope').selectOption(selected.document_id);
  await expect(page.locator('#bulk-scope-note')).toHaveText('a.json');
  await page.locator('#bulk-status').selectOption('translated');
  const plan = await preview(page);
  expect(plan.edits.map(row => row.id)).toEqual([selected.id]);
  expect(plan.edits[0].new_text).toBe('Dog Dog sDogter');
  for (const width of [320, 844]) for (const mode of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    expect(await page.locator('#settings-pane-bulk').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    if (width === 320) await page.screenshot({
      path: info.outputPath('scope-' + mode + '.png'),
      animations: 'disabled'
    });
  }
  await page.locator('#bulk-status').selectOption('approved');
  await expect(page.locator('#bulk-apply-btn')).toBeHidden();
  expect((await preview(page)).count).toBe(0);
  await expect(page.locator('#bulk-apply-btn')).toBeHidden();
  await page.locator('#bulk-status').selectOption('translated');
  await preview(page);
  await page.locator('#bulk-apply-btn').click();
  await expect(page.locator('#bulk-result')).toContainText('updated entries: 1');
  const files = await readCatalog(page);
  const rows = await page.evaluate(async files => {
    const values = [];
    for (const file of files) {
      const result = await ScriptNekoDialogueQueries.collect(scriptNekoTestHTTP.request, `/documents/${encodeURIComponent(file.document_id)}/entries`, 'dialogues');
      if (!result.success) throw new Error(result.error);
      values.push(...result.dialogues);
    }
    return values;
  }, files);
  expect(rows.filter(row => row.target_text.includes('Dog')).map(row => row.id)).toEqual([selected.id]);
  expect(rows.find(row => row.id === selected.id).entry_status).toBe('translated');
});
test('matching options cover literal words, case, regex captures, deletion and invalid patterns', async ({
  page
}) => {
  await setup(page);
  await open(page);
  const id = await page.evaluate(async () => (await scriptNekoTestHTTP.file()).document_id);
  await page.locator('#bulk-scope').selectOption(id);
  await page.locator('#bulk-case-sensitive').check();
  await page.locator('#bulk-whole-word').check();
  let plan = await preview(page);
  expect(plan.count).toBe(4);
  expect(plan.edits[0].new_text).toBe('Dog cat scatter');
  await page.locator('#bulk-case-sensitive').uncheck();
  await expect(page.locator('#bulk-apply-btn')).toBeHidden();
  plan = await preview(page);
  expect(plan.edits[0].new_text).toBe('Dog Dog scatter');
  await page.locator('#bulk-whole-word').uncheck();
  plan = await preview(page, '[Cat]', '');
  expect(plan.count).toBe(1);
  expect(plan.edits[0].new_text).toBe('');
  await page.locator('#bulk-use-regex').check();
  await expect(page.locator('#bulk-whole-word')).toBeDisabled();
  await expect(page.locator('#bulk-regex-note')).toBeVisible();
  plan = await preview(page, '(Cat)', String.raw`\1!`);
  expect(plan.edits[0].new_text).toBe('Cat! cat! scat!ter');
  expect((await preview(page, '(')).success).toBe(false);
  await expect(page.locator('#bulk-apply-btn')).toBeHidden();
  expect((await preview(page, '(Cat)', String.raw`\g<missing>`)).success).toBe(false);
  await page.locator('#bulk-use-regex').uncheck();
  await expect(page.locator('#bulk-whole-word')).toBeEnabled();
  plan = await preview(page, '[Cat]', '');
  await page.locator('#bulk-apply-btn').click();
  await expect(page.locator('#bulk-result')).toContainText('updated entries: 1');
  const rows = await page.evaluate(async () => (await scriptNekoTestHTTP.readDocument(await scriptNekoTestHTTP.file())).dialogues);
  expect(rows.find(row => row.unit_id === '2').target_text).toBe('');
});
test('scoped pending command restores its scope and retries the identical edits after reload', async ({
  page
}) => {
  await setup(page);
  await open(page);
  const id = await page.evaluate(async () => (await scriptNekoTestHTTP.file()).document_id);
  await page.locator('#bulk-scope').selectOption(id);
  await page.locator('#bulk-status').selectOption('untranslated');
  await preview(page);
  const sent = [];
  let lost = true;
  await page.route('**/batch-edits/replace/apply', async route => {
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (lost) {
      lost = false;
      await route.abort();
    } else await route.fulfill({
      response
    });
  });
  await page.locator('#bulk-apply-btn').click();
  await expect(page.locator('#bulk-apply-btn')).toHaveText('Retry');
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#bulk-scope')).toHaveValue(id);
  await expect(page.locator('#bulk-status')).toHaveValue('untranslated');
  await expect(page.locator('#bulk-scope')).toBeDisabled();
  await expect(page.locator('#bulk-status')).toBeDisabled();
  await page.locator('#bulk-apply-btn').click();
  await expect(page.locator('#bulk-apply-btn')).toBeHidden();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
  expect(sent[0].edits.every(row => row.document_id === id)).toBe(true);
});
