"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect,
  projectTab
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const editorUrl = (project, tab = '') => origin + '/editor/' + encodeURIComponent(project.folder) + '/?project_id=' + project.id + (tab ? '#tab=' + tab : '');
const fixtureTokens = new WeakMap();
async function start(page, folder) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await handleDialogs(page, dialog => dialog.accept());
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + '/');
  fixtureTokens.set(page, await page.locator('meta[name="csrf-token"]').getAttribute('content'));
  expect(fixtureTokens.get(page)).toBeTruthy();
  const project = await page.evaluate(folder => scriptNekoApi.request('/api/v1/projects', {
    json: {
      folder,
      name: folder,
      templates: ['fixture']
    }
  }), folder);
  await page.evaluate(() => fetchStatusSnapshot());
  const card = page.locator('.project-section').filter({
    has: page.getByText(folder, {
      exact: true
    })
  });
  await expect(card).toBeVisible();
  // Keep the actual old render, as on an offline or delayed dashboard.
  const snapshot = await (await page.request.get(origin + '/api/v1/dashboard')).json();
  await page.route('**/api/v1/dashboard', route => route.fulfill({
    json: snapshot
  }));
  return project;
}
async function replace(page, old) {
  // Fixture setup must remain usable while the browser's navigation is held.
  const headers = {'X-CSRF-Token': fixtureTokens.get(page)};
  const deleted = await page.request.delete(origin + '/api/v1/projects/' + old.id, {
    headers, data: {delete_folder: true}
  });
  expect(deleted.status()).toBe(204);
  const relocated = await page.request.post(origin + '/__fixture_relocate_retired', {
    headers, data: {project_id: old.id}
  });
  expect(relocated.ok()).toBe(true);
  const created = await page.request.post(origin + '/api/v1/projects', {
    headers, data: {folder: old.folder, name: 'Replacement ' + old.folder, templates: ['fixture']}
  });
  expect(created.status()).toBe(201);
  return created.json();
}
for (const entry of ['editor', 'cover', 'name']) test(`retained ${entry} navigation rejects a replacement created after the entry is requested`, async ({
  page
}) => {
  const old = await start(page, 'HeldCommandIdentity-' + entry + '-' + Date.now());
  const paths = [];
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith('/api/v1/projects/')) paths.push(path);
  });
  let release, entered;
  const blocked = new Promise(resolve => release = resolve),
    requested = new Promise(resolve => entered = resolve);
  const entryPath = '/editor/' + encodeURIComponent(old.folder) + '/';
  const response = page.waitForResponse(response => response.request().isNavigationRequest() && new URL(response.url()).pathname === entryPath);
  try {
    await page.route(url => url.pathname === entryPath, async route => {
      entered(route.request());
      await blocked;
      await route.continue();
    }, {
      times: 1
    });
    const card = page.locator('.project-section[data-project-id="' + old.id + '"]');
    const navigating = card.locator(entry === 'editor' ? '.v3-project-open' : entry === 'cover' ? '.v3-project-cover' : '.v3-project-link').click();
    const request = await requested;
    expect(new URL(request.url()).searchParams.get('project_id')).toBe(old.id);
    // Replace after the click, while the outgoing HTML request is still held.
    const replacement = await replace(page, old);
    expect(replacement.id).not.toBe(old.id);
    release();
    await navigating;
    const denied = await response;
    expect(denied.status()).toBe(404);
    await expect(page).toHaveURL(editorUrl(old));
    await expect(page.locator('#scriptneko-editor-bootstrap')).toHaveCount(0);
    expect(await denied.text()).not.toContain(replacement.id);
    expect(paths.some(path => path.includes(replacement.id))).toBe(false);
  } finally {
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('retained project IDs cannot mutate or export the next owner of a folder; stale primary links are denied', async ({
  page
}) => {
  const old = await start(page, 'CommandIdentity-' + Date.now()),
    replacement = await replace(page, old);
  expect(replacement.id).not.toBe(old.id);
  const paths = [];
  page.on('request', request => {
    const url = new URL(request.url());
    if (url.pathname.startsWith('/api/v1/projects/')) paths.push(url.pathname);
  });
  // Secondary card controls are gone; the canonical API still must reject an
  // old project identity independently of the folder's current owner.
  const statuses = await page.evaluate(async id=>{
    const pause=await scriptNekoApi.raw('/api/v1/projects/'+id+'/status',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:'paused'})});
    const exported=await scriptNekoApi.raw('/api/v1/projects/'+id+'/exports/edited');
    const deleted=await scriptNekoApi.raw('/api/v1/projects/'+id,{method:'DELETE',headers:{'Content-Type':'application/json'},body:JSON.stringify({delete_folder:true})});
    return [pause.status,exported.status,deleted.status];
  },old.id);
  expect(statuses).toEqual([404,404,404]);
  await expect.poll(() => paths.includes('/api/v1/projects/' + old.id)).toBe(true);
  expect(paths).toEqual(expect.arrayContaining(['/api/v1/projects/' + old.id + '/status', '/api/v1/projects/' + old.id + '/exports/edited', '/api/v1/projects/' + old.id]));
  const denied = page.waitForResponse(response => response.request().isNavigationRequest() && response.url() === editorUrl(old));
  await page.locator('.project-section[data-project-id="'+old.id+'"] .v3-project-open').click();
  expect((await denied).status()).toBe(404);
  await expect(page).toHaveURL(editorUrl(old));
  await expect(page.locator('#scriptneko-editor-bootstrap')).toHaveCount(0);
  // The entry guard denies the old identity before any configuration is read.
  expect(paths.filter(path => path.endsWith('/configuration'))).toEqual([]);
  expect(paths.some(path => path.includes(replacement.id))).toBe(false);
  const current = await (await page.request.get(origin + '/api/v1/projects/' + replacement.id)).json();
  expect(current.status).toBe('active');
  expect(current.name).toBe(replacement.name);
});
test('an open settings draft cannot save into a replacement project at the same location', async ({
  page
}) => {
  const old = await start(page, 'SettingsIdentity-' + Date.now());
  const configurationPath = '/api/v1/projects/' + old.id + '/configuration';
  const reading = page.waitForResponse(response => response.url() === origin + configurationPath && response.request().method() === 'GET');
  await page.locator('.project-section[data-project-id="'+old.id+'"] .v3-project-open').click();
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  await projectTab(page,'settings');
  await expect(page).toHaveURL(editorUrl(old, 'settings'));
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  const loaded = await reading;
  expect(loaded.status()).toBe(200);
  const baseline = await loaded.json();
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
  await page.locator('[data-project-settings-tab="translation"]').click();
  await page.locator('#v3-config-preset').selectOption('custom');
  await page.locator('#v3-config-prompt').fill('Old project draft');
  const replacement = await replace(page, old);
  const paths = [];
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith('/api/v1/projects/')) paths.push(path);
  });
  const failedSave = page.waitForResponse(response => response.url() === origin + configurationPath && response.request().method() === 'PATCH');
  await page.locator('#v3-config-save').click();
  const failed = await failedSave;
  expect(failed.status()).toBe(404);
  const command = failed.request().postDataJSON();
  expect(command.revision).toBe(baseline.revision);
  expect(command.prompt).toBe('Old project draft');
  await expect(page.locator('#v3-config-status')).toContainText(/not found/i);
  await expect(page.locator('#v3-config-prompt')).toHaveValue('Old project draft');
  await expect(page.locator('#v3-config-fields')).toBeVisible();
  await expect(page).toHaveURL(editorUrl(old, 'settings'));
  const failedRetry = page.waitForResponse(response => response.url() === origin + configurationPath && response.request().method() === 'PATCH');
  await page.locator('#v3-config-retry').click();
  const retried = await failedRetry;
  expect(retried.status()).toBe(404);
  expect(retried.request().postDataJSON()).toEqual(command);
  await expect(page.locator('#v3-config-prompt')).toHaveValue('Old project draft');
  expect(paths.filter(path => path.endsWith('/configuration'))).toEqual([configurationPath, configurationPath]);
  expect(paths.some(path => path.includes(replacement.id))).toBe(false);
  const configuration = await (await page.request.get(origin + '/api/v1/projects/' + replacement.id + '/configuration')).json();
  expect(configuration.prompt).not.toBe('Old project draft');
});
test('review retry retains its project destination after the dashboard adopts a different location owner', async ({
  page
}) => {
  const old = await start(page, 'ReviewIdentity-' + Date.now());
  const label = old.folder + '/a.json',
    destination = {
      project_id: old.id,
      file_key: 'a.json'
    };
  await page.route('**/api/v1/projects/' + old.id + '/review-documents', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Temporary review failure'
    }
  }), {
    times: 1
  });
  await page.evaluate(({
    label,
    destination
  }) => openReviewEditor(label, destination), {
    label,
    destination
  });
  await expect(page.locator('#review-load-retry')).toBeVisible();
  const replacement = await replace(page, old);
  const snapshot = await (await page.request.get(origin+'/api/v1/dashboard')).json();
  await page.evaluate(project=>renderProjects({[project.id]:project},{}),snapshot.projects[replacement.id]);
  const paths = [];
  page.on('request', request => {
    if (request.url().endsWith('/review-documents')) paths.push(new URL(request.url()).pathname);
  });
  await page.locator('#review-load-retry').click();
  await expect(page.locator('#review-content-body')).toContainText(/not found/i);
  expect(paths).toEqual(['/api/v1/projects/' + old.id + '/review-documents']);
  expect(await page.evaluate(() => currentReviewDocument)).toBeNull();
});
