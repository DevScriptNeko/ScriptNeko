"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const {chooseFile} = require('./editor_ui_files.cjs');
const {chooseEditorExport} = require('./editor_ui_exports.cjs');
const {
  execFileSync
} = require('node:child_process');
const path = require('node:path');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136',
  pattern = '**/api/v1/projects/*/exports/*';
async function start(page) {
  await page.addInitScript(() => {
    const create = URL.createObjectURL.bind(URL),
      revoke = URL.revokeObjectURL.bind(URL),
      fetch = window.fetch.bind(window);
    window.zipResourceEvidence = {
      created: 0,
      revoked: 0,
      aborted: 0
    };
    URL.createObjectURL = blob => {
      window.zipResourceEvidence.created++;
      return create(blob);
    };
    URL.revokeObjectURL = url => {
      window.zipResourceEvidence.revoked++;
      return revoke(url);
    };
    window.fetch = (url, options) => {
      if (/\/exports\/(edited|output)$/.test(String(url))) options?.signal?.addEventListener('abort', () => window.zipResourceEvidence.aborted++, {
        once: true
      });
      return fetch(url, options);
    };
  });
  await page.setViewportSize({
    width: 1280,
    height: 900
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  expect(await page.evaluate(async () => (await scriptNekoApi.raw('/__fixture_export', {
    method: 'POST'
  })).ok)).toBe(true);
  await page.goto(origin + '/editor/ExportFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'dialogue.json');
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await expect(page.locator('#download-files-btn')).toBeEnabled();
}
async function transition(page, name, persisted = true) {
  await page.evaluate(({
    name,
    persisted
  }) => window.dispatchEvent(new PageTransitionEvent(name, {
    persisted
  })), {
    name,
    persisted
  });
}
async function verifyZip(download, kind = 'edited') {
  expect(download.suggestedFilename()).toBe(`ExportFixture_${kind}.zip`);
  const python = process.env.SCRIPTNEKO_TEST_PYTHON || path.resolve('.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  const exported = JSON.parse(execFileSync(python, ['-c', 'import json,sys,zipfile; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; print(json.dumps({n:z.read(n).decode("utf-8") for n in z.namelist() if not n.endswith("/")}))', await download.path()], {
    encoding: 'utf8'
  }));
  const file = Object.entries(exported).find(([name]) => name.endsWith('dialogue.json'));
  expect(file).toBeDefined();
  if (kind === 'output') {
    expect(Object.entries(exported).find(([name]) => name.endsWith('raw.txt'))?.[1]).toBe('Raw fixture');
    expect(Object.keys(exported)).toHaveLength(2);
  } else expect(Object.keys(exported)).toEqual([file[0]]);
  expect(JSON.parse(file[1]).entries[0]).toMatchObject({
    id: 'one',
    text: 'Export translation'
  });
}
for (const kind of ['edited', 'output']) for (const settleInactive of [false, true]) test(`${kind} ZIP ${settleInactive ? 'settles during suspension' : 'finishes after resume'} without repeating its read or leaking an object URL`, async ({
  page
}) => {
  await start(page);
  const button = page.locator('#download-files-btn');
  let reads = 0,
    held = false,
    release;
  await page.route(pattern, async route => {
    reads++;
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  try {
    await chooseEditorExport(page, kind);
    await expect.poll(() => held).toBe(true);
    await expect(button).toBeDisabled();
    // Dispatch a second action through the actual theme binding while disabled.
    await button.evaluate(node => node.dispatchEvent(new MouseEvent('click', {
      bubbles: true
    })));
    await transition(page, 'pagehide');
    const downloaded = page.waitForEvent('download');
    if (settleInactive) {
      release();
      await page.unrouteAll({
        behavior: 'wait'
      });
      expect(await page.evaluate(() => zipResourceEvidence.created)).toBe(0);
    }
    await transition(page, 'pageshow');
    if (!settleInactive) release();
    await verifyZip(await downloaded, kind);
    await expect(button).toBeEnabled();
    expect(reads).toBe(1);
    await expect.poll(() => page.evaluate(() => zipResourceEvidence)).toEqual({
      created: 1,
      revoked: 1,
      aborted: 0
    });
    expect(await page.locator(`a[download="ExportFixture_${kind}.zip"]`).count()).toBe(0);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('disposed ZIP owner aborts its read and cannot start a late download', async ({
  page
}) => {
  await start(page);
  let held = false,
    release;
  await page.route(pattern, async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  try {
    await chooseEditorExport(page);
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide', false);
    await expect.poll(() => page.evaluate(() => zipResourceEvidence.aborted)).toBe(1);
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    expect(await page.evaluate(() => zipResourceEvidence)).toEqual({
      created: 0,
      revoked: 0,
      aborted: 1
    });
    // The patch generator has a permanent hidden download link. This owner
    // must not create an object-URL download after disposal.
    await expect(page.locator('a[download][href^="blob:"]')).toHaveCount(0);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
