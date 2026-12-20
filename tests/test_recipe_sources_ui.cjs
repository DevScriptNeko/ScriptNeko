"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function setup(page, translator) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.request('/__fixture_translator_list', {
    json: {}
  }));
  await page.goto(origin + (translator ? '/translator/Fixture/' : '/'));
  await page.evaluate(() => openTemplateEditor());
  await expect(page.locator('#editor-project-list')).toContainText(fixture.folder);
  return fixture;
}
async function downloadSource(page, key, trigger) {
  const [response] = await Promise.all([
    page.waitForResponse('**/recipe-sources/content?*'),
    trigger()
  ]);
  expect(new URL(response.request().url()).searchParams.get('source_key')).toBe(key);
  expect(response.ok()).toBe(true);
}
for (const translator of [false, true]) {
  test(`recipe source picker distinguishes paths and loads the chosen long filename (${translator})`, async ({
    page
  }, info) => {
    const {
      folder,
      keys
    } = await setup(page, translator);
    await page.locator('#editor-project-list').selectOption({
      label: folder
    });
    const select = page.locator('#editor-file-list');
    await expect(select.locator('option')).toHaveCount(keys.length + 1);
    const labels = await select.locator('option').allTextContents();
    expect(new Set(labels).size).toBe(labels.length);
    await page.locator('#recipe-file-search').fill('chapter-159/');
    await expect(select.locator('option')).toHaveCount(2);
    await select.selectOption(keys[159]);
    await expect(page.locator('#recipe-file-path')).toHaveText(keys[159]);
    const chosenLabel = await select.locator('option:checked').textContent();
    await page.locator('#recipe-file-search').fill('CHAPTER-159');
    await expect(select).toHaveValue(keys[159]);
    await expect(select.locator('option:checked')).toHaveText(chosenLabel);
    await page.locator('#recipe-file-search').fill('日本語');
    await expect(select).toHaveValue('');
    await select.selectOption(keys[160]);
    for (const width of [320, 390, 844]) for (const mode of ['light', 'dark']) {
      await page.setViewportSize({
        width,
        height: 844
      });
      await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
      const picker = page.locator('#editor-server-selector');
      expect(await picker.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      if (width < 500) expect((await select.boundingBox()).height).toBeGreaterThanOrEqual(44);
      await expect(page.locator('#recipe-file-path')).toHaveText(keys[160]);
      if (width === 320) await page.screenshot({
        path: info.outputPath(`source-${mode}.png`)
      });
    }
    await downloadSource(page, keys[160], () => page.locator('#recipe-load-source').click());
    await expect(page.locator('#file-structure-tree')).toContainText(keys[160]);
  });
  test(`recipe source picker explains empty folders and ignores a late list (${translator})`, async ({
    page
  }) => {
    const {
      folder,
      empty
    } = await setup(page, translator);
    const projects = page.locator('#editor-project-list');
    await page.evaluate(() => {
      const original = onEditorProjectChange;
      window.pickerReads = [];
      window.onEditorProjectChange = (...args) => {
        const work = original(...args);
        pickerReads.push(work);
        return work;
      };
    });
    let release,
      held = false;
    await page.route('**/recipe-sources', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    try {
      await projects.selectOption({
        label: folder
      });
      await expect.poll(() => held).toBe(true);
      await projects.selectOption({
        label: empty
      });
      // Wait only for the empty folder. The first list must still be held.
      await page.evaluate(() => pickerReads[1]);
      await expect(page.locator('#recipe-file-path')).toHaveText(/No files\.|Brak plików\./);
      await expect(page.locator('#editor-file-list')).toBeDisabled();
      await expect(page.locator('#recipe-file-search')).toBeDisabled();
      release();
      await page.evaluate(() => Promise.all(pickerReads));
      await expect(page.locator('#recipe-file-path')).toHaveText(/No files\.|Brak plików\./);
      await expect(page.locator('#editor-file-list')).toBeDisabled();
      await projects.selectOption({
        label: folder
      });
      await expect(page.locator('#editor-file-list')).toBeEnabled();
      await page.locator('#recipe-file-search').fill('no-such-source');
      await expect(page.locator('#editor-file-list')).toBeDisabled();
      await expect(page.locator('#recipe-file-path')).toHaveText(/No matching files|Brak pasujących plików/);
      await page.locator('#recipe-file-search').fill('chapter-000/');
      await expect(page.locator('#editor-file-list option')).toHaveCount(2);
      await expect(page.locator('#editor-file-list')).toBeEnabled();
      await page.keyboard.press('Escape');
      await page.evaluate(() => openTemplateEditor());
      await expect(page.locator('#recipe-file-search')).toHaveValue('');
      await expect(page.locator('#recipe-file-path')).toBeEmpty();
    } finally {
      release?.();
    }
  });
}
for (const translator of [false, true]) for (const width of [390, 1280]) test(`source keyboard: download error and mapping focus ${translator} ${width}`, async ({
  page
}) => {
  const {
    folder,
    keys
  } = await setup(page, translator);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.bringToFront();
  const projects = page.locator('#editor-project-list'),
    search = page.locator('#recipe-file-search'),
    files = page.locator('#editor-file-list');
  await projects.focus();
  await projects.selectOption({
    label: folder
  });
  await expect(search).toBeEnabled();
  await expect(projects).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(search).toBeFocused();
  await page.keyboard.type('chapter-159/');
  await page.keyboard.press('Tab');
  await expect(files).toBeFocused();
  await files.press('ArrowDown');
  await files.press('Tab');
  await expect(files).toHaveValue(keys[159]);
  const load = page.locator('[onclick="loadSelectedServerFileInternal()"]');
  await expect(load).toBeFocused();
  await page.route('**/recipe-sources/content?*', r => r.fulfill({
    status: 503,
    json: {
      error: 'Sample unavailable'
    }
  }), {
    times: 1
  });
  await page.keyboard.press('Enter');
  await expect(page.locator('#template-editor-alert')).toContainText('Sample unavailable');
  await expect(load).toBeEnabled();
  await expect(load).toBeFocused();
  await downloadSource(page, keys[159], () => page.keyboard.press('Enter'));
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await expect(page.locator('#recipe-json-id-mode')).toBeFocused();
  await expect(page.locator('#file-structure-tree')).toContainText(keys[159]);
});
for (const translator of [false, true]) test(`source keyboard: explicit list retries ${translator}`, async ({
  page
}, info) => {
  const {
    folder
  } = await setup(page, translator);
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.bringToFront();
  await page.keyboard.press('Escape');
  await page.route('**/api/v1/projects?limit=100&offset=*', r => r.fulfill({
    status: 503,
    json: {
      error: 'Unavailable'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => openTemplateEditor());
  const projects = page.locator('#editor-project-list'),
    projectRetry = page.locator('#recipe-retry-projects'),
    fileRetry = page.locator('#recipe-retry-files');
  await expect(projectRetry).toBeVisible();
  await expect(projects).toBeDisabled();
  await projectRetry.focus();
  await page.keyboard.press('Enter');
  await expect(projects).toBeEnabled();
  await expect(projects).toBeFocused();
  await expect(projectRetry).toBeHidden();
  await page.route('**/recipe-sources', r => r.fulfill({
    status: 503,
    json: {
      error: 'Unavailable'
    }
  }), {
    times: 1
  });
  await projects.selectOption({
    label: folder
  });
  await expect(fileRetry).toBeVisible();
  await fileRetry.focus();
  for (const theme of ['light', 'dark']) {
    await page.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
    expect(await page.locator('#editor-server-selector').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    const surface = await fileRetry.evaluate(el => {
      const color = document.createElement('span');
      color.style.backgroundColor = getComputedStyle(el).getPropertyValue('--surface').trim();
      return color.style.backgroundColor;
    });
    expect(surface).not.toBe('');
    await expect.poll(() => fileRetry.evaluate(el => getComputedStyle(el).backgroundColor)).toBe(surface);
    await page.screenshot({
      path: info.outputPath('source-retry-' + theme + '.png'),
      animations: 'disabled'
    });
  }
  await page.keyboard.press('Space');
  await expect(page.locator('#editor-file-list')).toBeEnabled();
  await expect(page.locator('#editor-file-list')).toBeFocused();
  await expect(fileRetry).toBeHidden();
});
test('source keyboard: late download failure keeps the new focus', async ({
  page
}) => {
  await setup(page, false);
  await page.bringToFront();
  await page.locator('#editor-project-list').selectOption({
    label: 'Fixture'
  });
  await expect(page.locator('#editor-file-list')).toBeEnabled();
  await page.locator('#editor-file-list').selectOption('dialogue.json');
  let held = false,
    release;
  try {
    await page.route('**/recipe-sources/content?*', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Late failure'
        }
      });
    });
    await page.locator('#recipe-load-source').focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    const encoding = page.locator('#recipe-source-encoding');
    await encoding.focus();
    release();
    await expect(page.locator('#recipe-load-source')).toBeEnabled();
    await expect(encoding).toBeFocused();
  } finally {
    release?.();
  }
});
test('source keyboard: download stays busy until asynchronous analysis finishes', async ({
  page
}) => {
  await setup(page, true);
  await page.bringToFront();
  await page.route('**/recipe-sources', r => r.fulfill({
    json: {
      project_id: new URL(r.request().url()).pathname.split('/')[4],
      files: ['sample.sc']
    }
  }));
  await page.locator('#editor-project-list').selectOption({
    label: 'Fixture'
  });
  await expect(page.locator('#editor-file-list')).toBeEnabled();
  await page.locator('#editor-file-list').selectOption('sample.sc');
  await page.route('**/recipe-sources/content?*', r => r.fulfill({
    json: {
      project_id: new URL(r.request().url()).pathname.split('/')[4],
      source_key: 'sample.sc',
      content: 'Synthetic parser input',
      encoding: 'utf-8'
    }
  }));
  let held = false,
    release,
    calls = 0;
  try {
    await page.route('**/api/v1/recipes/preview', async r => {
      held = true;
      calls++;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Analysis unavailable'
        }
      });
    });
    const load = page.locator('#recipe-load-source');
    await load.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await expect(load).toBeDisabled();
    await page.evaluate(() => loadSelectedServerFileInternal());
    expect(calls).toBe(1);
    release();
    await expect(page.locator('#template-editor-alert')).toContainText('Analysis unavailable');
    await expect(load).toBeEnabled();
    await expect(load).toBeFocused();
  } finally {
    release?.();
  }
});
