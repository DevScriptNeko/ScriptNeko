"use strict";

const {test, expect} = require("./editor_ui_public.cjs");
const {exportChoice, chooseEditorExport} = require('./editor_ui_exports.cjs');
const {chooseFile} = require('./editor_ui_files.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const pattern = '**/api/v1/projects/*/exports/*';

async function openEditor(page, folder = 'ExportFixture') {
  await page.goto(origin + '/editor/' + folder + '/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'dialogue.json');
  return page.evaluate(() => JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
}
async function start(page, width = 390) {
  await page.setViewportSize({width, height: 844});
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  expect(await page.evaluate(async () => (await scriptNekoApi.raw('/__fixture_export', {method: 'POST'})).ok)).toBe(true);
  return openEditor(page);
}
async function downloadButton(page) {
  const button = page.locator('#download-files-btn');
  await expect(button).toBeVisible();
  return button;
}

for (const width of [390, 1280]) test(`export keyboard: retry, both ZIPs and return to the current Editor launcher at ${width}`, async ({page}) => {
  await start(page, width);
  const button = await downloadButton(page);
  await expect(button).toHaveAccessibleName('Download files');
  await button.focus();
  await page.route(pattern, route => route.fulfill({status: 503, json: {error: 'Temporary export failure'}}), {times: 1});
  await page.keyboard.press('Enter');
  const modal = page.locator('#editor-download-choice'), close = modal.locator('[data-editor-export-close]');
  await expect(modal).toBeVisible();
  await expect(modal).toHaveAttribute('role', 'dialog');
  await expect(modal).toHaveAttribute('aria-modal', 'true');
  await expect(close).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(exportChoice(page, 'output')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(exportChoice(page)).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Temporary export failure');
  await expect(exportChoice(page)).toBeEnabled();
  await expect(exportChoice(page)).toBeFocused();
  const first = page.waitForEvent('download');
  await page.keyboard.press('Enter');
  expect((await first).suggestedFilename()).toBe('ExportFixture_edited.zip');
  await expect(modal).toBeHidden();
  await expect(button).toBeFocused();
  await (await downloadButton(page)).focus();
  await page.keyboard.press('Enter');
  await expect(close).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(exportChoice(page, 'output')).toBeFocused();
  const repeated = page.waitForEvent('download');
  await page.keyboard.press('Space');
  expect((await repeated).suggestedFilename()).toBe('ExportFixture_output.zip');
  await expect(button).toBeEnabled();
  await expect(button).toBeFocused();
  await (await downloadButton(page)).focus();
  await page.keyboard.press('Enter');
  await expect(close).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(exportChoice(page)).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(close).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(button).toBeFocused();
});

test('export keyboard: late completion cannot replace a newly opened project or its focus', async ({page}) => {
  const originalProject = await start(page, 1280);
  const reads = [], downloads = [];
  page.on('download', download => downloads.push(download));
  let release, held = false, fulfilled;
  const finished = new Promise(resolve => fulfilled = resolve);
  try {
    const button = await downloadButton(page);
    await page.route(pattern, async route => {
      reads.push(route.request().url());
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      held = true;
      await new Promise(resolve => release = resolve);
      try { await route.fulfill({response}); } finally { fulfilled(); }
    }, {times: 1});
    await button.focus();
    await page.keyboard.press('Enter');
    await exportChoice(page).focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await expect(button).toBeDisabled();
    const nextProject = await openEditor(page, 'Fixture');
    expect(nextProject).not.toBe(originalProject);
    const nextButton = await downloadButton(page);
    await nextButton.focus();
    await page.keyboard.press('Enter');
    await exportChoice(page).focus();
    release();
    await finished;
    await expect(page.locator('#editor-download-choice')).toBeVisible();
    await expect(exportChoice(page)).toBeFocused();
    await expect(nextButton).toBeEnabled();
    expect(downloads).toHaveLength(0);
    expect(reads).toEqual([`${origin}/api/v1/projects/${originalProject}/exports/edited`]);
    const current = page.waitForEvent('download');
    await page.keyboard.press('Enter');
    expect((await current).suggestedFilename()).toBe('Fixture_edited.zip');
    await expect(nextButton).toBeFocused();
  } finally { release?.(); }
});

for (const width of [390, 1280]) test(`editor export keyboard: retry and late response respect navigation at ${width}`, async ({page}) => {
  await start(page, width);
  const button = await downloadButton(page);
  await button.focus();
  await page.route(pattern, route => route.fulfill({status: 503, json: {error: 'Temporary export failure'}}), {times: 1});
  await page.keyboard.press('Enter');
  await exportChoice(page).focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Temporary export failure');
  await expect(button).toBeEnabled();
  await expect(exportChoice(page)).toBeFocused();
  const download = page.waitForEvent('download');
  await page.keyboard.press('Space');
  expect((await download).suggestedFilename()).toBe('ExportFixture_edited.zip');
  await expect(button).toBeEnabled();
  await expect(button).toBeFocused();
  await (await downloadButton(page)).focus();
  let release, held = false;
  try {
    await page.route(pattern, async route => {
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({status: 503, json: {error: 'Late export failure'}});
    }, {times: 1});
    await page.keyboard.press('Enter');
    await exportChoice(page).focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await expect(button).toBeDisabled();
    const next = page.locator('#tgt-ta');
    await page.keyboard.press('Escape');
    await next.focus();
    await expect(next).toBeFocused();
    release();
    await expect(button).toBeEnabled();
    await expect(next).toBeFocused();
  } finally { release?.(); }
});

test('both Editor export choices download actual ZIPs through canonical project IDs', async ({page}) => {
  const projectId = await start(page, 1280);
  const seen = [];
  page.on('request', request => { if (request.url().includes('/exports/')) seen.push(request.url()); });
  for (const kind of ['edited', 'output']) {
    const download = page.waitForEvent('download');
    await chooseEditorExport(page, kind);
    expect((await download).suggestedFilename()).toBe(`ExportFixture_${kind}.zip`);
    await expect(page.locator('#editor-download-choice')).toBeHidden();
  }
  expect(seen).toEqual(['edited', 'output'].map(kind => `${origin}/api/v1/projects/${projectId}/exports/${kind}`));
  const output = await page.request.get(`${origin}/api/v1/projects/${projectId}/exports/output`);
  expect(output.ok()).toBe(true);
  expect(output.headers()['content-type']).toContain('application/zip');
  expect(output.headers()['content-disposition']).toContain('ExportFixture_output.zip');
  expect((await output.body()).subarray(0, 4)).toEqual(Buffer.from([0x50, 0x4b, 0x03, 0x04]));
});

test('Editor export rejects HTML and server failure, restores the launcher and retries', async ({page}) => {
  await start(page);
  const button = await downloadButton(page);
  let reads = 0, downloads = 0;
  page.on('request', request => { if (request.url().includes('/exports/')) reads++; });
  page.on('download', () => downloads++);
  await page.route(pattern, route => route.fulfill({status: 503, json: {success: false, error: 'Export failed'}}), {times: 1});
  await chooseEditorExport(page);
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Export failed');
  await expect(button).toBeEnabled();
  expect(reads).toBe(1);
  await page.route(pattern, route => route.fulfill({contentType: 'text/html', body: 'Sign in'}), {times: 1});
  await chooseEditorExport(page);
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Could not download the file. Please try again.');
  await expect(button).toBeEnabled();
  expect(downloads).toBe(0);
  const download = page.waitForEvent('download');
  await chooseEditorExport(page);
  expect((await download).suggestedFilename()).toBe('ExportFixture_edited.zip');
  expect(reads).toBe(3);
});

test('duplicate export is blocked and returning from Translator resumes the existing read', async ({page}) => {
  const projectId = await start(page, 1280);
  const button = await downloadButton(page);
  let release, entered, reads = 0;
  const reached = new Promise(resolve => entered = resolve);
  const blocked = new Promise(resolve => release = resolve);
  try {
    await page.route(pattern, async route => {
      reads++;
      entered();
      await blocked;
      await route.continue();
    });
    await chooseEditorExport(page);
    await reached;
    await expect(button).toBeDisabled();
    await expect(page.locator('#editor-download-choice')).toHaveAttribute('aria-busy', 'true');
    await page.evaluate(() => ScriptNekoEditor.actions.downloadEditorFiles());
    expect(reads).toBe(1);
    await page.keyboard.press('Escape');
    await page.locator('.v3-sidebar [data-v3-tab="translator"]').click();
    await expect(page.locator('#v3-translator-panel')).toBeVisible();
    await expect(page.locator('#v3-translator-file-rows tr')).toHaveCount(1);
    await page.locator('.v3-sidebar [data-v3-tab="editor"]').click();
    const resumed = await downloadButton(page);
    await expect(resumed).toBeDisabled();
    expect(reads).toBe(1);
    const download = page.waitForEvent('download');
    release();
    expect((await download).suggestedFilename()).toBe('ExportFixture_edited.zip');
    await expect(resumed).toBeEnabled();
    expect(reads).toBe(1);
    expect(await page.evaluate(() => JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID)).toBe(projectId);
  } finally { release?.(); }
});
