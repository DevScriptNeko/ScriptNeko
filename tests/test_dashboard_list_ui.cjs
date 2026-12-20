"use strict";

const {
  test,
  expect,
  projectTab
} = require("./editor_ui_public.cjs");
const {installTransport} = require("./editor_ui_transport.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function waitForFileTransport(page) {
  await expect.poll(() => page.evaluate(() => {
    const socket = window.scriptNekoTransportProbe?.socket();
    return Boolean(socket && socket.listeners('file_update').length);
  })).toBe(true);
}
async function start(page) {
  await installTransport(page);
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + '/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
}
// Constructing 101 durable synthetic projects is setup, independent of the
// ordinary timeout for user navigation, search and responsive layout checks.
const dashboardListTest=test.extend({
  dashboardData:[async({page},use)=>{
    await start(page);
    const fixture=await page.evaluate(()=>scriptNekoApi.request('/__fixture_dashboard_list',{json:{},timeoutMs:90000}));
    await use(fixture);
  },{timeout:120000}]
});
dashboardListTest('dashboard searches 101 real projects by name and folder and keeps long names usable', async ({
  page,dashboardData
}, info) => {
  const fixture=dashboardData;
  await page.evaluate(() => fetchStatusSnapshot());
  const rows = page.locator('.project-section[data-folder^="DashboardList"]');
  await expect(rows).toHaveCount(101);
  const search = page.locator('#project-search');
  await search.fill(' dashboardlist100 ');
  await expect(rows.filter({
    visible: true
  })).toHaveCount(1);
  const last = page.locator('.project-section[data-folder="DashboardList100"]');
  await expect(last.locator('.project-name')).toHaveText(fixture.name);
  await expect(last.locator('literal')).toHaveCount(0);
  await expect(last.locator('.v3-project-actions,.project-files-grid,.project-filters')).toHaveCount(0);
  const stable = await last.elementHandle();
  await page.evaluate(() => fetchStatusSnapshot());
  expect(await stable.evaluate(node => node.isConnected)).toBe(true);
  await expect(rows.filter({
    visible: true
  })).toHaveCount(1);
  for (const width of [320, 390, 844, 1280]) for (const theme of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
    expect(await last.locator('.project-bar').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    if (width === 320) {
      await expect(last.locator('.project-controls')).toHaveCSS('opacity', '1');
      await page.screenshot({
        path: info.outputPath(`dashboard-${theme}.png`),
        animations: 'disabled'
      });
    }
  }
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  const projectId = await last.getAttribute('data-project-id');
  expect(projectId).toMatch(/^[a-f0-9]{32}$/);
  const configuration = page.waitForResponse(response =>
    response.url() === origin + '/api/v1/projects/' + projectId + '/configuration'
    && response.request().method() === 'GET');
  await last.locator('.v3-project-open').click();
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  await projectTab(page,'settings');
  await expect(page).toHaveURL(origin + '/editor/DashboardList100/?project_id=' + projectId + '#tab=settings');
  // Settings starts its configuration read after the editor publishes readiness.
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  expect((await configuration).status()).toBe(200);
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
  expect(await page.evaluate(() => JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).FOLDER)).toBe('DashboardList100');
  await page.goto(origin + '/');
  await expect(rows).toHaveCount(101);
  await search.fill('日本語');
  await expect(rows.filter({
    visible: true
  })).toHaveCount(1);
  await search.fill('No project with this name');
  await expect(page.locator('#projects-search-status')).toContainText(/No matching projects|Brak pasujących projektów/);
  await expect(rows.filter({
    visible: true
  })).toHaveCount(0);
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(page.locator('#projects-search-status')).toBeVisible();
  await search.fill('');
  await expect(page.locator('#projects-search-status')).toBeHidden();
  await expect(rows.filter({
    visible: true
  })).toHaveCount(101);
});
test('dashboard card consumes saved dialogue meters independently of live file job progress', async ({
  page
}) => {
  await start(page);
  const projectId = await page.evaluate(() => Object.values(window.__projectsCache).find(project => project.folder === 'Fixture').id);
  const files = {
    'running.json': {
      status: 'processing',
      progress: 100
    },
    'failed.json': {
      status: 'error',
      progress: 100
    },
    'done.json': {
      status: 'completed',
      progress: 0
    },
    'empty.json': {
      status: 'empty',
      progress: 100
    }
  };
  const progress={translation:{done:41566,total:43718,percent:95,status:'processing'},review:{done:1,total:2,percent:50},tasks:{done:1,total:4,percent:25}};
  await page.route('**/api/v1/dashboard', route => route.fulfill({
    json: {
      projects: {
        [projectId]: {
          id: projectId,
          folder: 'Fixture',
          name: 'Fixture',
          status: 'active',
          engine:'fixture',cover:null,progress,download_allowed:true,
          files
        }
      },
      unassigned: {},
      is_processing: false
    }
  }));
  await page.evaluate(() => fetchStatusSnapshot());
  const row = page.locator('.project-section[data-folder="Fixture"]');
  await expect(row.locator('[data-project-meter="translation"] .project-progress-text')).toHaveText('95%');
  await expect(row.locator('[data-project-meter="translation"] .v3-project-meter-count')).toHaveText(/^41,566 \/ 43,718 dialogues$/);
  await page.locator('#project-search').fill('Missing');
  await expect(row.locator('[data-project-meter="translation"] .v3-project-meter-count')).toHaveText(/^41,566 \/ 43,718 dialogues$/);
  await page.locator('#project-search').fill('');
  const emit = async (name, data) => {
    files[name] = data;
    await waitForFileTransport(page);
    await page.evaluate(({
      name,
      data
    }) => scriptNekoTransportProbe.inject('file_update', {
      key: 'Fixture/' + name,
      data
    }), {
      name,
      data
    });
  };
  progress.translation={done:41566,total:43718,percent:95,status:'pending'};
  await emit('running.json', {
    status: 'completed',
    progress: 100
  });
  await expect(row.locator('[data-project-meter="translation"] .project-progress-text')).toHaveText('95%');
  progress.translation={done:3,total:3,percent:100,status:'completed'};
  await emit('failed.json', {
    status: 'completed',
    progress: 100
  });
  await expect(row.locator('[data-project-meter="translation"] .project-progress-text')).toHaveText('100%');
  progress.translation={done:0,total:0,percent:0,status:'pending'};
  for (const name of Object.keys(files)) await emit(name, {
    status: 'empty',
    progress: 0
  });
  await expect(row.locator('[data-project-meter="translation"] .project-progress-text')).toHaveText('0%');
  await expect(row.locator('[data-project-meter="review"] .project-progress-text')).toHaveText('50%');
  await expect(row.locator('[data-project-meter="tasks"] .project-progress-text')).toHaveText('25%');
  await expect(row.locator('.project-meta-info')).not.toHaveText(/Completed|Ukończon/);
});
test('unchanged authorized snapshots keep the DOM and changed status and language update it', async ({
  page
}) => {
  await start(page);
  const fixture = page.locator('.project-section[data-folder="Fixture"]');
  const identity = await fixture.getAttribute('data-project-id');
  // The same disposable server serves all browser engines. Set the initial
  // state explicitly instead of depending on the previous engine's mutation.
  await page.evaluate(async identity => {
    await scriptNekoApi.request('/api/v1/projects/' + identity + '/status', {
      method: 'PATCH',
      json: {
        status: 'active'
      }
    });
    await fetchStatusSnapshot();
  }, identity);
  await expect(fixture).not.toHaveClass(/paused/);
  const before = await fixture.elementHandle();
  await page.evaluate(() => fetchStatusSnapshot());
  expect(await before.evaluate(el => el.isConnected)).toBe(true);
  await expect(fixture.locator('.project-files-grid,.project-filters')).toHaveCount(0);
  expect(await before.evaluate(el => el.isConnected)).toBe(true);
  await page.evaluate(async identity => {
    await scriptNekoApi.request('/api/v1/projects/' + identity + '/status', {
      method: 'PATCH',
      json: {
        status: 'paused'
      }
    });
    await fetchStatusSnapshot();
  }, identity);
  await expect(fixture).toHaveClass(/paused/);
  await page.evaluate(async () => {
    await I18N.setLang('pl');
    refreshDynamicLabels();
  });
  await expect(fixture.locator('.project-meta-info')).toHaveText('Wstrzymany');
});
