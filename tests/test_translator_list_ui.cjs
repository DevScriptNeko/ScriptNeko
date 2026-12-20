"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function setup(page) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => I18N.setLang('pl'));
  return page.evaluate(() => scriptNekoApi.request('/__fixture_translator_list', {
    json: {}
  }));
}
test('long translator list identifies nested files and opens the selected source on mobile', async ({
  page
}, info) => {
  const {
    folder,
    keys,
    project_id
  } = await setup(page);
  await page.goto(`${origin}/translator/${folder}/`);
  await page.waitForFunction(id => window.__projectsCache?.[id], project_id);
  const rows = page.locator('.tree-file-row');
  await expect(rows).toHaveCount(keys.length);
  const nested = rows.filter({
    has: page.getByRole('checkbox', {
      name: keys[159],
      exact: true
    })
  });
  const long = rows.filter({
    has: page.getByRole('checkbox', {
      name: keys[160],
      exact: true
    })
  });
  await expect(nested.locator('.ft-name')).toHaveText(keys[159]);
  await expect(long.locator('.ft-name')).toHaveText(keys[160]);
  for (const width of [320, 390, 844, 1280]) for (const mode of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    // Reacquire the row if a live dashboard snapshot replaced it mid-scroll.
    await expect(async () => {
      await long.scrollIntoViewIfNeeded();
      await expect(long).toBeInViewport();
    }).toPass();
    await page.screenshot({
      path: info.outputPath(`row-${width}-${mode}.png`)
    });
    const bounds = await long.evaluate(el => ({
      scroll: el.scrollWidth,
      width: el.getBoundingClientRect().width,
      cells: [...el.cells].map(c => [c.scrollWidth, c.getBoundingClientRect().width])
    }));
    expect(bounds.scroll, JSON.stringify({
      width,
      mode,
      bounds
    })).toBeLessThanOrEqual(bounds.width + 1);
    await expect(long.getByRole('button', {
      name: 'Podgląd',
      exact: true
    })).toBeInViewport();
    if (width === 320) await page.screenshot({
      path: info.outputPath(`long-list-${mode}.png`)
    });
  }
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  await page.locator('.ft-check-all').check();
  await expect(page.locator('.ft-check:checked')).toHaveCount(keys.length);
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(page.locator('.ft-check:checked')).toHaveCount(keys.length);
  await expect(page.locator('.ft-check-all')).toBeChecked();
  await nested.getByRole('checkbox').uncheck();
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(page.locator('.ft-check:checked')).toHaveCount(keys.length - 1);
  expect(await page.locator('.ft-check-all').evaluate(el => el.indeterminate)).toBe(true);
  // The selected path is resolved first. Only the subsequent document
  // request supplies the rows, so wait for the full read before checking them.
  async function preview(row) {
    const [response] = await Promise.all([
      page.waitForResponse(r => {
        const url = new URL(r.url());
        return r.request().method() === 'GET' && url.origin === origin &&
          url.pathname.startsWith('/api/v1/projects/' + project_id + '/documents/') &&
          url.pathname.endsWith('/review') && url.searchParams.get('offset') === '0';
      }),
      row.getByRole('button', {name:'Podgląd', exact:true}).click()
    ]);
    expect(response.status()).toBe(200);
    expect(await response.finished()).toBeNull();
  }
  await preview(nested);
  await expect(page.locator('#target-0')).toBeVisible();
  expect(await page.evaluate(() => reviewDataCache[0].source)).toBe(keys[159]);
  await page.keyboard.press('Escape');
  await preview(long);
  await expect.poll(() => page.evaluate(() => reviewDataCache[0]?.source)).toBe(keys[160]);
});
test('translator explains an empty directory without a select-all control', async ({
  page
}, info) => {
  const {
    empty,
    empty_project_id
  } = await setup(page);
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  await page.goto(`${origin}/translator/${empty}/`);
  await page.waitForFunction(id => window.__projectsCache?.[id], empty_project_id);
  const status = page.locator('.file-tree-container [role=status]');
  await expect(status).toHaveText(/No files\.|Brak plików\./);
  await expect(page.locator('.ft-check-all')).toHaveCount(0);
  await expect(page.locator('#ts-total')).toHaveText('0');
  await page.reload();
  await page.waitForFunction(id => window.__projectsCache?.[id], empty_project_id);
  await expect(status).toBeVisible();
  for (const mode of ['light', 'dark']) {
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    expect(await page.locator('.topbar-actions button').evaluateAll(buttons => buttons.every(button => {
      const r = button.getBoundingClientRect();
      return r.left >= 0 && r.right <= innerWidth;
    }))).toBe(true);
    await page.screenshot({
      path: info.outputPath(`empty-list-${mode}.png`)
    });
  }
});
