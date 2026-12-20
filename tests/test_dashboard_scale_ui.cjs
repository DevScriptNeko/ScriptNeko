"use strict";

// Synthetic load acceptance. Run explicitly with tools/dashboard_scale.config.cjs.
const fs = require('node:fs');
const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = 'http://127.0.0.1:20136';
let scaleFixture;
async function login(page) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
}
test.beforeAll(async ({browser}, info) => {
  // Keep the real service creates separate from both UI timings. Stay on
  // the fixture editor so the dashboard cannot poll a partially seeded tree.
  info.setTimeout(630000);
  const page = await browser.newPage();
  try {
    await login(page);
    scaleFixture = await page.evaluate(() => scriptNekoApi.request('/__fixture_dashboard_scale', {
      json: {},
      timeoutMs: 600000
    }));
    expect(scaleFixture).toMatchObject({fixture: true, projects: 2000, files: 3000});
  } finally {
    await page.close();
  }
});
async function setup(page) {
  await login(page);
  await page.goto(origin + '/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(p => p.folder === 'Fixture'));
  return scaleFixture;
}
async function instrument(page) {
  await page.evaluate(() => {
    window.__scaleMetrics = {
      render: [],
      longTasks: []
    };
    const render = window.renderProjects;
    window.renderProjects = (...args) => {
      const started = performance.now();
      try {
        return render(...args);
      } finally {
        window.__scaleMetrics.render.push(performance.now() - started);
      }
    };
    if (PerformanceObserver.supportedEntryTypes.includes('longtask')) {
      new PerformanceObserver(list => window.__scaleMetrics.longTasks.push(...list.getEntries().map(e => e.duration))).observe({
        type: 'longtask',
        buffered: false
      });
    }
  });
}
async function refresh(page) {
  return page.evaluate(async () => {
    const started = performance.now();
    await fetchStatusSnapshot();
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return performance.now() - started;
  });
}
async function report(page, info, data) {
  const browser = info.project.use.browserName || 'chromium';
  const metrics = await page.evaluate(() => window.__scaleMetrics);
  const receipt = {
    browser,
    viewport: page.viewportSize(),
    ...data,
    ...metrics
  };
  fs.writeFileSync(info.outputPath('metrics.json'), JSON.stringify(receipt, null, 2));
  await info.attach('scale-metrics', {
    body: Buffer.from(JSON.stringify(receipt)),
    contentType: 'application/json'
  });
}
test('two thousand real projects remain searchable and stable across dashboard refresh', async ({
  page
}, info) => {
  const fixture = await setup(page);
  await instrument(page);
  const reads = [await refresh(page)];
  await expect(page.locator('.project-section[data-folder^="Scale"]')).toHaveCount(fixture.projects);
  const search = page.locator('#project-search');
  const last = page.locator('.project-section[data-folder="Scale01999"]');
  const stable = await last.elementHandle();
  const searchTimes = [];
  for (const width of [390, 1280]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    searchTimes.push(await page.evaluate(() => {
      const started = performance.now();
      const input = document.getElementById('project-search');
      input.value = 'Scale01999';
      input.dispatchEvent(new Event('input', {
        bubbles: true
      }));
      return performance.now() - started;
    }));
    await expect(page.locator('.project-section').filter({
      visible: true
    })).toHaveCount(1);
    const entry=last.locator('a[data-card-entry]');
    const projectId=await last.getAttribute('data-project-id');
    await expect(entry).toBeVisible();
    await expect(entry).toHaveAttribute('href','/editor/Scale01999/?project_id='+projectId);
    const stableEntry=await entry.elementHandle();
    await entry.focus();await expect(entry).toBeFocused();
    reads.push(await refresh(page));
    expect(await stable.evaluate(el => el.isConnected)).toBe(true);
    expect(await stableEntry.evaluate(el => el.isConnected && el===document.querySelector('.project-section[data-folder="Scale01999"] a[data-card-entry]'))).toBe(true);
    await expect(entry).toBeVisible();await expect(entry).toBeFocused();
    await expect(entry).toHaveAttribute('href','/editor/Scale01999/?project_id='+projectId);
    await expect(page.locator('.project-section').filter({
      visible: true
    })).toHaveCount(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  }
  await search.fill('No matching synthetic project');
  await expect(page.locator('#projects-search-status')).toBeVisible();
  await search.fill('');
  await expect(page.locator('.project-section[data-folder^="Scale"]').filter({
    visible: true
  })).toHaveCount(fixture.projects);
  await report(page, info, {
    fixture,
    refreshMs: reads,
    searchMs: searchTimes
  });
  const projectId=await last.getAttribute('data-project-id');
  await last.locator('a[data-card-entry]').click();
  await expect(page).toHaveURL(origin+'/editor/Scale01999/?project_id='+projectId);
  await expect(page.locator('#scriptneko-editor-bootstrap')).toHaveCount(1);
  expect(await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID)).toBe(projectId);
});
test('three thousand real files preserve selection and open the correct preview after refresh', async ({
  page
}, info) => {
  const fixture = await setup(page);
  await page.goto(origin + '/translator/LargeScale/');
  await page.waitForFunction(id => window.__projectsCache?.[id], fixture.large_project_id);
  await instrument(page);
  const rows = page.locator('.tree-file-row');
  await expect(rows).toHaveCount(fixture.files);
  const last = rows.filter({
    has: page.getByRole('checkbox', {
      name: 'file02999.json',
      exact: true
    })
  });
  const stable = await last.elementHandle();
  const reads = [];
  for (const width of [390, 1280]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.locator('.ft-check-all').check();
    await expect(page.locator('.ft-check:checked')).toHaveCount(fixture.files);
    reads.push(await refresh(page));
    expect(await stable.evaluate(el => el.isConnected)).toBe(true);
    await expect(page.locator('.ft-check:checked')).toHaveCount(fixture.files);
    await last.getByRole('checkbox').uncheck();
    reads.push(await refresh(page));
    await expect(page.locator('.ft-check:checked')).toHaveCount(fixture.files - 1);
    expect(await page.locator('.ft-check-all').evaluate(el => el.indeterminate)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  }
  const preview=last.locator('button[data-i18n="translatorView.preview"]');
  await expect(preview).toBeVisible();
  await preview.click();
  await expect.poll(() => page.evaluate(() => reviewDataCache[0]?.source)).toBe('Synthetic scale file 2999');
  await report(page, info, {
    fixture,
    refreshMs: reads
  });
});
