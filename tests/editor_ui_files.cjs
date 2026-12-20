"use strict";

/* Observe the published file-selection event and HTTP catalogue, never a private store. */
const {
  expect, projectTab
} = require("./editor_ui_public.cjs");
async function chooseFile(page, fileKey) {
  if(await page.locator('body').getAttribute('data-v3-tab')!=='editor')await projectTab(page,'editor');
  const drawer = page.locator('#mobile-files-toggle');
  if ((await drawer.isVisible()) && (await drawer.getAttribute('aria-expanded')) !== 'true') await drawer.click();
  const row = page.locator('#file-list').getByRole('button', {
    name: fileKey,
    exact: true
  });
  await expect(row).toBeVisible();
  await page.evaluate(target => {
    const probe = {
      finished: false
    };
    probe.listener = event => {
      // Startup sync can refresh the old file during the click. aria-pressed
      // alone also becomes true before the new dialogue has loaded.
      if (event.detail?.name === target && event.detail.background === false) probe.finished = true;
    };
    window.scriptNekoFileSelectionProbe = probe;
    document.addEventListener('editor:file-selected', probe.listener);
  }, fileKey);
  try {
    await row.click();
    await page.waitForFunction(() => window.scriptNekoFileSelectionProbe.finished, null, {polling: 50});
    // The published event closes the mobile drawer. Its selected row is
    // still in DOM, but excluded from the visible accessibility tree.
    await expect(page.locator('#file-list').getByRole('button', {
      name: fileKey,
      exact: true,
      includeHidden: true
    })).toHaveAttribute('aria-pressed', 'true');
  } finally {
    await page.evaluate(() => {
      const probe = window.scriptNekoFileSelectionProbe;
      if (probe) document.removeEventListener('editor:file-selected', probe.listener);
      delete window.scriptNekoFileSelectionProbe;
    });
  }
}
async function readCatalog(page) {
  const result = await page.evaluate(() => {
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    return scriptNekoApi.result(`/api/v1/projects/${encodeURIComponent(config.PROJECT_ID)}/files`);
  });
  expect(result.success).toBe(true);
  expect(Array.isArray(result.files)).toBe(true);
  return result.files;
}
async function readWorkflow(page, fileKey = 'a.json') {
  const file = (await readCatalog(page)).find(row => row.file_key === fileKey);
  expect(file?.document_id).toMatch(/^[a-f0-9]{32}$/);
  const result = await page.evaluate(file => {
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    return scriptNekoApi.result(`/api/v1/projects/${encodeURIComponent(config.PROJECT_ID)}/documents/${encodeURIComponent(file.document_id)}/workflow`);
  }, file);
  expect(result.success).toBe(true);
  return result;
}
module.exports = {
  chooseFile,
  readCatalog,
  readWorkflow
};
