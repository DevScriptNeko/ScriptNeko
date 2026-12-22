"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect,
  projectTab
} = require("./editor_ui_public.cjs");
const {installTransport} = require("./editor_ui_transport.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const fixtureProjectId = page => page.evaluate(() => Object.values(window.__projectsCache || {}).find(project => project.folder === 'Fixture').id);
async function acceptWithFiles(page,dialog) {
  if(dialog.type()==='confirm') {
    const option=page.locator('.sn-confirm-dialog[open] .sn-confirm-option input');
    if(await option.isVisible())await option.check();
  }
  await dialog.accept();
}
async function waitForFileTransport(page) {
  await expect.poll(() => page.evaluate(() => {
    const socket = window.scriptNekoTransportProbe?.socket();
    return Boolean(socket && socket.listeners('file_update').length);
  })).toBe(true);
}
async function waitForDashboard(page) {
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'), null, {
    timeout: 10000
  });
}
async function start(page) {
  await installTransport(page);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  // Follow only the navigation under test, not the login redirect to the editor.
  const login = await page.request.get(origin + '/__fixture_login', {maxRedirects: 0});
  expect(login.status()).toBe(302);
  await page.goto(origin + '/');
  try {
    await waitForDashboard(page);
  } catch (error) {
    throw new Error(errors.join('\n') || error.message);
  }
}
async function create(page, folder, name = folder) {
  expect((await page.evaluate(({
    folder,
    name
  }) => scriptNekoApi.result('/api/v1/projects', {
    json: {
      folder,
      name,
      templates: ['fixture']
    }
  }), {
    folder,
    name
  })).success).not.toBe(false);
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(page.locator('.project-section').filter({
    has: page.locator('.project-name').filter({
      hasText: name
    })
  })).toBeVisible();
}
async function projectUrl(page, folder) {
  return page.evaluate(async folder => {
    const project = (await listAccessProjects()).find(p => p.folder === folder);
    return `/api/v1/projects/${project.id}`;
  }, folder);
}
const card = (page, name) => page.locator('.project-section').filter({
  has: page.getByText(name, {
    exact: true
  })
});
async function independentAdministrator(page, browser, folder) {
  await start(page);
  await create(page, folder);
  const username = 'admin-' + folder,
    password = 'fixture-password-123';
  await page.evaluate(({
    username,
    password
  }) => scriptNekoApi.request('/api/v1/users', {
    json: {
      username,
      password,
      role: 'admin'
    }
  }), {
    username,
    password
  });
  const context = await browser.newContext({
    viewport: {
      width: 390,
      height: 844
    }
  });
  try {
    const other = await context.newPage();
    await other.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
    await other.goto(origin + '/login');
    await other.locator('[name=username]').fill(username);
    await other.locator('[name=password]').fill(password);
    await other.locator('button[type=submit]').click();
    await other.waitForURL(origin + '/', {waitUntil: 'domcontentloaded'});
    await waitForDashboard(other);
    await expect(card(other, folder)).toBeVisible();
    const one = await (await page.request.get(origin + '/api/v1/session')).json();
    const two = await (await other.request.get(origin + '/api/v1/session')).json();
    expect(one.user.id).not.toBe(two.user.id);
    expect(two.user.role).toBe('admin');
    await handleDialogs(other, d => acceptWithFiles(other,d));
    return {
      other,
      context
    };
  } catch (error) {
    await context.close();
    throw error;
  }
}
test('two administrators: an older dashboard cannot restore a project removed by the other session', async ({
  page,
  browser,
  browserName
}) => {
  const folder = 'ConcurrentSnapshot-' + browserName;
  const {
    other,
    context
  } = await independentAdministrator(page, browser, folder);
  let release,
    held = false;
  try {
    await page.route('**/api/v1/dashboard', async r => {
      const response = await r.fetch();
      expect(Object.values((await response.json()).projects).find(project => project.folder === folder)).toBeTruthy();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.evaluate(() => {
      window.olderDashboard = fetchStatusSnapshot();
    });
    await expect.poll(() => held).toBe(true);
    await other.evaluate(id=>deleteProjectInternal(id),await card(other,folder).getAttribute('data-project-id'));
    await expect(card(other, folder)).toHaveCount(0);
    await page.evaluate(() => fetchStatusSnapshot());
    await expect(card(page, folder)).toHaveCount(0);
    release();
    await page.evaluate(() => window.olderDashboard);
    await expect(card(page, folder)).toHaveCount(0);
    expect(await page.evaluate(folder => Object.values(window.__projectsCache).find(project => project.folder === folder), folder)).toBeUndefined();
  } finally {
    release?.();
    await context.close();
  }
});
test('two administrators: polling removes a remotely deleted card without a local mutation', async ({
  page,
  browser,
  browserName
}) => {
  const folder = 'ConcurrentPolling-' + browserName;
  const {
    other,
    context
  } = await independentAdministrator(page, browser, folder);
  try {
    await page.bringToFront();
    await other.evaluate(async folder => deleteProjectInternal((await listAccessProjects()).find(project => project.folder === folder).id), folder);
    await expect(card(other, folder)).toHaveCount(0);
    await expect(card(page, folder)).toHaveCount(0, {
      timeout: 12000
    });
    expect(await page.evaluate(folder => Object.values(window.__projectsCache).find(project => project.folder === folder), folder)).toBeUndefined();
  } finally {
    await context.close();
  }
});
test('literal project name and quoted folder keep settings and editor actions working', async ({
  page
}) => {
  await start(page);
  const {editorPageErrors} = require('./editor_page_errors.cjs');
  const errors = editorPageErrors(page, origin);
  const folder = "Bob's #project",
    name = 'Bob\'s "<literal>" project';
  await create(page, folder, name);
  const row = card(page, name);
  await expect(row.locator('literal')).toHaveCount(0);
  await expect(row.locator('.v3-project-actions,.project-files-grid,.project-filters')).toHaveCount(0);
  const projectId = await row.getAttribute('data-project-id');
  const editorUrl = origin + '/editor/' + encodeURIComponent(folder) + '/?project_id=' + encodeURIComponent(projectId);
  // An empty catalogue is ready before the server acknowledges the project
  // subscription. Exercise both entry points through that acknowledgement
  // before navigating away from their respective editors.
  const openProject = async action => {
    const prepared = page.waitForResponse(response => response.request().method() === 'POST' &&
      response.url() === origin + '/api/v1/projects/' + projectId + '/local-devices/native-prepare');
    await action.click();
    await expect(page).toHaveURL(editorUrl);
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready', 'true');
    await page.waitForFunction(id => {
      const probe = window.scriptNekoTransportProbe;
      return probe?.socket()?.connected && probe.join()?.success && probe.join().project_id === id;
    }, projectId, {timeout: 15000});
    const response = await prepared;
    // The local Windows service is unavailable on the Linux runner.
    expect([200,503]).toContain(response.status());
    expect(await response.finished()).toBeNull();
  };
  await openProject(row.locator('.v3-project-open'));
  await projectTab(page,'settings');
  await expect(page).toHaveURL(editorUrl + '#tab=settings');
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
  expect(await page.evaluate(() => JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).FOLDER)).toBe(folder);
  await expect(page.locator('#file-list')).toContainText('No project files found.');
  await page.goto(origin + '/');
  await expect(row).toBeVisible();
  await openProject(row.locator('[data-project-action="editor"]'));
  await expect(page.locator('#scriptneko-editor-bootstrap')).toBeAttached();
  expect(await page.evaluate(() => JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).FOLDER)).toBe(folder);
  await expect(page.locator('#file-list')).toContainText('No project files found.');
  await page.goto(origin + '/');
  await expect(row).toBeVisible();
  expect(errors).toEqual([]);
});
test('snapshot failure has retry and polling preserves search and file filters', async ({
  page
}) => {
  await start(page);
  await create(page, 'FilterAcceptance');
  await page.locator('#project-search').fill('FilterAcceptance');
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(card(page, 'Fixture')).toBeHidden();
  await page.locator('#project-search').fill('Fixture');
  const fixture = card(page, 'Fixture');
  await expect(fixture.locator('.project-files-grid,.project-filters')).toHaveCount(0);
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(page.locator('#project-search')).toHaveValue('Fixture');
  const failedSnapshot = r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic list failure'
    }
  });
  await page.route('**/api/v1/dashboard', failedSnapshot);
  try {
    await page.evaluate(() => fetchStatusSnapshot());
    await expect(page.locator('#projects-status')).toContainText('Synthetic list failure');
    await expect(fixture).toBeVisible();
  } finally {
    await page.unroute('**/api/v1/dashboard', failedSnapshot);
  }
  await page.locator('#projects-status button').click();
  await expect(page.locator('#projects-status')).toBeHidden();
  await page.goto(origin + '/translator/Fixture/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  const translator = card(page, 'Fixture');
  await translator.locator('.filter-chip').nth(1).click();
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(translator.locator('.filter-chip').nth(1)).toHaveClass(/active/);
  await expect(translator.locator('.tree-file-row').first()).toBeHidden();
});
test('delete handles cancellation, failure, retry and explicit removal of only its test folder', async ({
  page
}) => {
  await start(page);
  await create(page, 'DeleteAcceptance');
  const row = card(page, 'DeleteAcceptance');
  const url = await projectUrl(page, 'DeleteAcceptance');
  const dialogs = [];
  let answers = [false];
  await handleDialogs(page, async d => {
    dialogs.push(d.message());
    if(answers.shift()) {
      const option=page.locator('.sn-confirm-dialog[open] .sn-confirm-option input');
      await expect(option).not.toBeChecked();await option.check();
      await d.accept();
    } else await d.dismiss();
  });
  await page.evaluate(id=>deleteProjectInternal(id),await row.getAttribute('data-project-id'));
  await expect(row).toBeVisible();
  expect(dialogs).toHaveLength(1);
  answers = [true];
  await page.route('**' + url, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic delete failure'
    }
  }), {
    times: 1
  });
  await page.evaluate(id=>deleteProjectInternal(id),await row.getAttribute('data-project-id'));
  await expect(page.locator('#projects-status')).toContainText('Synthetic delete failure');
  await expect(row).toBeVisible();
  answers = [true];
  await page.evaluate(id=>deleteProjectInternal(id),await row.getAttribute('data-project-id'));
  await expect(row).toHaveCount(0);
  expect(dialogs).toHaveLength(3);
  expect((await (await page.request.get(origin + '/api/v1/projects/storage-folders')).json()).folders).not.toContain('DeleteAcceptance');
  expect((await (await page.request.get(origin + '/api/v1/projects/storage-folders')).json()).folders).toContain('Fixture');
});
test('member list shows only grants, hides drafts and loses access after revocation', async ({
  page,
  browser
}, info) => {
  await start(page);
  await create(page, 'MemberVisible', 'Member <literal>');
  await create(page, 'MemberDraft');
  await create(page, 'MemberHidden');
  await page.evaluate(async () => {
    const projects = await listAccessProjects();
    for (const folder of ['MemberVisible', 'MemberDraft']) {
      const p = projects.find(p => p.folder === folder);
      await scriptNekoApi.request(`/api/v1/projects/${p.id}/members/2`, {
        method: 'PUT',
        responseType: 'empty'
      });
    }
    const draft = projects.find(p => p.folder === 'MemberDraft');
    await scriptNekoApi.request(`/api/v1/projects/${draft.id}/status`, {
      method: 'PATCH',
      json: {
        status: 'draft'
      }
    });
  });
  const member = await browser.newPage();
  try {
    await member.setViewportSize({
      width: 390,
      height: 844
    });
    await member.goto(origin + '/__fixture_relay_login');
    await member.goto(origin + '/');
    await expect(member).toHaveURL(origin + '/my-projects');
    await expect(member.locator('.project-section[data-project-id]').filter({
      hasText: 'Member <literal>'
    })).toBeVisible();
    await expect(member.locator('literal')).toHaveCount(0);
    await expect(member.locator('.project-section[data-project-id]').filter({
      hasText: /MemberDraft|MemberHidden/
    })).toHaveCount(0);
    for (const theme of ['dark', 'light']) {
      await member.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
      expect(await member.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
    await member.screenshot({
      path: info.outputPath('my-projects-light.png')
    });
    await page.evaluate(async () => {
      const p = (await listAccessProjects()).find(p => p.folder === 'MemberVisible');
      await scriptNekoApi.request(`/api/v1/projects/${p.id}/members/2`, {
        method: 'DELETE',
        responseType: 'empty'
      });
    });
    await member.reload();
    await expect(member.locator('.project-section[data-project-id]').filter({
      hasText: 'Member <literal>'
    })).toHaveCount(0);
    expect((await member.request.get(origin + '/editor/MemberVisible/')).status()).toBe(403);
    const grants = (await (await member.request.get(origin + '/api/v1/projects')).json()).items;
    for (const project of grants) await page.evaluate(id => scriptNekoApi.request(`/api/v1/projects/${id}/members/2`, {
      method: 'DELETE',
      responseType: 'empty'
    }), project.id);
    await member.reload();
    await expect(member.locator('.mp-empty')).toBeVisible();
    await expect(member.locator('.project-section[data-project-id]')).toHaveCount(0);
  } finally {
    await member.context().close();
  }
});
test('failed draft removal retains local draft and duplicate deletion cannot clear a newer draft', async ({
  page
}) => {
  await start(page);
  await create(page, 'DraftRemoval');
  const url = await projectUrl(page, 'DraftRemoval');
  let release,
    held,
    writes = 0;
  await handleDialogs(page, d => acceptWithFiles(page,d));
  await page.evaluate(async () => {
    const draft = (await listAccessProjects()).find(p => p.folder === 'DraftRemoval');
    await scriptNekoApi.request(`/api/v1/projects/${draft.id}/status`, {
      method: 'PATCH',
      json: {
        status: 'draft'
      }
    });
    const store = createWizardDraftStore();
    store.read();
    await store.write({
      ...ScriptNekoWizardDrafts.empty(),
      name: 'Draft <literal>',
      wizFolder: 'DraftRemoval',
      projectId: draft.id
    });
    await fetchStatusSnapshot();
  });
  try {
    await page.route('**' + url, r => r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic draft failure'
      }
    }), {
      times: 1
    });
    await page.evaluate(() => deleteWizardDraft(Object.values(window.__projectsCache || {}).find(project => project.folder === 'DraftRemoval').id));
    await expect(page.locator('#projects-status')).toContainText('Synthetic draft failure');
    expect(await page.evaluate(() => createWizardDraftStore().read().wizFolder)).toBe('DraftRemoval');
    await page.route('**' + url, async r => {
      writes++;
      const response = await r.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.evaluate(() => {
      window.draftDelete = deleteWizardDraft(Object.values(window.__projectsCache || {}).find(project => project.folder === 'DraftRemoval').id);
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => deleteWizardDraft(Object.values(window.__projectsCache || {}).find(project => project.folder === 'DraftRemoval').id));
    expect(writes).toBe(1);
    await page.evaluate(async () => {
      const store = createWizardDraftStore();
      store.read();
      await store.write({
        ...ScriptNekoWizardDrafts.empty(),
        name: 'New <literal>'
      });
    });
    release();
    await page.evaluate(() => window.draftDelete);
    expect(await page.evaluate(() => createWizardDraftStore().read().name)).toBe('New <literal>');
    const localDraft = page.locator('.draft-section[data-folder=""]');
    await expect(localDraft.locator('.project-name')).toContainText('New <literal>');
    await expect(localDraft.locator('literal')).toHaveCount(0);
    await page.evaluate(() => deleteWizardDraft(''));
    await expect(localDraft).toHaveCount(0);
    expect(await page.evaluate(() => createWizardDraftStore().raw())).toBeNull();
  } finally {
    release?.();
  }
});
test('server draft card resumes the selected project by ID without a browser draft', async ({
  page
}) => {
  await start(page);
  await create(page, 'SelectedDraft');
  await handleDialogs(page, d => acceptWithFiles(page,d));
  const id = await page.evaluate(async () => {
    const p = Object.values(window.__projectsCache || {}).find(project => project.folder === 'SelectedDraft');
    await scriptNekoApi.request(`/api/v1/projects/${p.id}/status`, {
      method: 'PATCH',
      json: {
        status: 'draft'
      }
    });
    await fetchStatusSnapshot();
    return p.id;
  });
  // With no local draft, the card must load both server records before
  // restoring the wizard. Observe those reads separately from panel rendering.
  expect(await page.evaluate(() => createWizardDraftStore().read())).toBeNull();
  const endpoint = origin + '/api/v1/projects/' + id;
  const read = url => page.waitForResponse(response => response.url() === url && response.request().method() === 'GET');
  const [project, configuration] = await Promise.all([
    read(endpoint),
    read(endpoint + '/configuration'),
    card(page, '📝 SelectedDraft').locator('[data-project-action="resume-draft"]').click()
  ]);
  expect(project.status()).toBe(200);
  expect(configuration.status()).toBe(200);
  expect(await project.json()).toMatchObject({id, status:'draft'});
  expect((await configuration.json()).id).toBe(id);
  await expect(page.locator('#np-step-2')).toBeVisible();
  expect(await page.evaluate(() => wizardProjectId)).toBe(id);
  expect((await page.evaluate(() => createWizardDraftStore().read())).projectId).toBe(id);
});
test('draft deletion never resolves an obsolete folder to a different project', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => acceptWithFiles(page,d));
  const oldId = 'e'.repeat(32),
    requests = [];
  await page.evaluate(async id => {
    const store = createWizardDraftStore();
    store.read();
    await store.write({
      ...ScriptNekoWizardDrafts.empty(),
      name: 'Stale draft',
      wizFolder: 'Fixture',
      projectId: id
    });
  }, oldId);
  await page.route('**/api/v1/projects/**', route => {
    if (route.request().method() === 'DELETE') {
      requests.push(route.request().url());
      return route.fulfill({
        status: 404,
        json: {
          error: 'Missing original project'
        }
      });
    }
    return route.continue();
  });
  await page.evaluate(id => deleteWizardDraft(id), oldId);
  expect(requests).toEqual([origin + '/api/v1/projects/' + oldId]);
  expect((await page.evaluate(() => createWizardDraftStore().read())).projectId).toBe(oldId);
  expect((await page.request.get(origin + (await projectUrl(page, 'Fixture')))).status()).toBe(200);
});
test('project commands retain the selected ID without another folder lookup', async ({
  page
}) => {
  await start(page);
  const id = 'c'.repeat(32),
    offsets = [],
    writes = [];
  await page.route('**/api/v1/projects?*', r => {
    const offset = Number(new URL(r.request().url()).searchParams.get('offset'));
    offsets.push(offset);
    return r.fulfill({
      json: {
        items: offset === 0 ? Array.from({
          length: 100
        }, (_, i) => ({
          id: String(i).padStart(32, '0'),
          folder: 'Other' + i
        })) : [{
          id,
          folder: 'PagedTarget'
        }],
        total: 101
      }
    });
  });
  await page.route(`**/api/v1/projects/${id}/status`, r => {
    writes.push({
      method: r.request().method(),
      body: r.request().postDataJSON()
    });
    return r.fulfill({
      json: {
        id,
        folder: 'PagedTarget',
        status: 'paused'
      }
    });
  });
  const selected = await page.evaluate(async () => (await listAccessProjects()).find(project => project.folder === 'PagedTarget').id);
  await page.evaluate(id => scriptNekoApi.request('/api/v1/projects/'+id+'/status',{method:'PATCH',json:{status:'paused'}}), selected);
  expect(offsets).toEqual([0, 100]);
  expect(writes).toEqual([{
    method: 'PATCH',
    body: {
      status: 'paused'
    }
  }]);
  await page.route('**/api/v1/projects?*', r => r.fulfill({
    status: 503,
    json: {
      error: 'Lookup <literal> failed'
    }
  }), {
    times: 1
  });
  await page.evaluate(id => scriptNekoApi.request('/api/v1/projects/'+id+'/status',{method:'PATCH',json:{status:'active'}}), selected);
  expect(offsets).toEqual([0, 100]);
  expect(writes).toHaveLength(2);
  await page.route(`**/api/v1/projects/${id}/status`, r => r.fulfill({
    status: 503,
    json: {
      error: 'Status <literal> failed'
    }
  }), {
    times: 1
  });
  const failure=await page.evaluate(id => scriptNekoApi.result('/api/v1/projects/'+id+'/status',{method:'PATCH',json:{status:'paused'}}), selected);
  expect(failure.success).toBe(false);expect(failure.error).toBe('Status <literal> failed');
  expect(writes).toHaveLength(2);
  await handleDialogs(page, d => acceptWithFiles(page,d));
  await page.route(`**/api/v1/projects/${id}`, r => {
    writes.push({
      method: r.request().method(),
      body: r.request().postDataJSON()
    });
    return r.fulfill({
      status: 204,
      body: ''
    });
  });
  await page.evaluate(id => deleteProjectInternal(id), selected);
  expect(writes[2]).toEqual({
    method: 'DELETE',
    body: {
      delete_folder: true
    }
  });
  expect(offsets).toEqual([0, 100]);
});
test('restart confirms a different ready process through Operations/v1', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => acceptWithFiles(page,d));
  let restarts = 0,
    reads = 0;
  const before = 'a'.repeat(32),
    after = 'b'.repeat(32);
  await page.route('**/api/v1/operations/restart', r => {
    restarts++;
    const command = r.request().postDataJSON();
    return r.fulfill({
      json: {
        success: true,
        ...command,
        state: 'accepted',
        replayed: false
      }
    });
  });
  await page.route('**/api/v1/operations/process', r => {
    reads++;
    return r.fulfill({
      json: {
        instance_id: restarts && reads > 2 ? after : before,
        ready: true,
        restart_available: true,
        restart: null
      }
    });
  });
  const navigation = page.waitForEvent('domcontentloaded');
  await page.evaluate(() => restartServer());
  await navigation;
  expect(restarts).toBe(1);
  expect(reads).toBeGreaterThan(2);
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
});
async function translatorFixture(page, errors) {
  // Read the fixture over HTTP without starting a dashboard socket and
  // aborting its polling requests during navigation to the translator.
  await installTransport(page);
  page.on('pageerror', error => errors.push(error.message));
  await page.setViewportSize({width:390, height:844});
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  const login = await page.request.get(origin + '/__fixture_login', {maxRedirects:0});
  expect(login.status()).toBe(302);
  const response = await page.request.get(origin + '/api/v1/dashboard');
  expect(response.status()).toBe(200);
  return Object.values((await response.json()).projects).find(project => project.folder === 'Fixture');
}
test('translator adapter renders literal file names once and passes unchanged keys to actions', async ({
  page
}, testInfo) => {
  const errors = [];
  const original = await translatorFixture(page, errors);
  const name = `Bob's "<literal>" &.json`,
    key = 'Fixture/' + name;
  const projectId = original.id;
  const project = {
    ...original,
    id: projectId,
    folder: 'Fixture',
    name: 'Fixture',
    status: 'active',
    files: {
      'pending.json': {
        status: 'pending',
        progress: -10
      },
      [name]: {
        status: 'error',
        progress: 130,
        duration: '<literal>&'
      },
      'empty.json': {
        status: 'empty'
      },
      'complete.json': {
        status: 'completed',
        progress: 0
      }
    }
  };
  await page.route('**/api/v1/dashboard', route => route.fulfill({
    json: {
      projects: {
        [projectId]: project
      },
      unassigned: {},
      is_processing: false
    }
  }));
  await page.goto(origin + '/translator/Fixture/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  await page.evaluate(async () => {
    window.fileActions = [];
    translateSingleFile = key => fileActions.push(['run', key]);
    stopSingleFile = key => fileActions.push(['stop', key]);
    openLogsModal = key => fileActions.push(['logs', key]);
    openReviewEditor = key => fileActions.push(['review', key]);
    await fetchStatusSnapshot();
  });
  const rows = page.locator('.file-table tbody tr'),
    row = rows.first();
  await expect(rows).toHaveCount(4);
  await expect(row.locator('.ft-name')).toHaveText(name);
  await expect(row).toHaveAttribute('data-file', key);
  await expect(row.locator('literal')).toHaveCount(0);
  await expect(row.locator('td').nth(5)).toHaveText('<literal>&');
  expect(await row.locator('.ft-progress-fill').evaluate(el => el.style.width)).toBe('100%');
  expect(await rows.filter({
    hasText: 'pending.json'
  }).locator('.ft-progress-fill').evaluate(el => el.style.width)).toBe('0%');
  await row.locator('.ft-btn-run').click();
  await row.locator('button[data-i18n="translatorView.logs"]').click();
  await row.locator('button[data-i18n="translatorView.preview"]').click();
  expect(await page.evaluate(() => fileActions)).toEqual([['run', key], ['logs', key], ['review', key]]);
  await expect(rows.filter({
    hasText: 'empty.json'
  }).locator('.ft-btn-run')).toBeHidden();
  await expect(page.locator('#ts-total')).toHaveText('3');
  await expect(page.locator('#ts-pct')).toHaveText('67%');
  await waitForFileTransport(page);
  expect(await page.evaluate(() => scriptNekoTransportProbe.socket().listeners('file_update').length)).toBe(1);
  for (const [width, theme] of [[390, 'dark'], [1280, 'light']]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await expect(page.locator('.file-tree-container')).toHaveCSS('display', 'block');
    await page.screenshot({
      path: testInfo.outputPath('translator-' + width + '-' + theme + '.png'),
      animations: 'disabled'
    });
  }
  expect(errors).toEqual([]);
});
test('translator live events refresh table, counters and active filter, then clear a missing project', async ({
  page
}) => {
  const errors = [];
  const original = await translatorFixture(page, errors);
  const projectId = original.id;
  const key = 'Fixture/live.json';
  let snapshots = 0,
    present = true,
    liveInfo = {
      status: 'empty'
    };
  await page.route('**/api/v1/dashboard', route => {
    snapshots++;
    return route.fulfill({
      json: {
        projects: present ? {
          [projectId]: {
            ...original,
            id: projectId,
            folder: 'Fixture',
            name: 'Fixture',
            status: 'active',
            files: {
              'live.json': liveInfo
            }
          }
        } : {},
        unassigned: {},
        is_processing: false
      }
    });
  });
  await page.goto(origin + '/translator/Fixture/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  await page.evaluate(() => {
    window.fileActions = [];
    stopSingleFile = key => fileActions.push(key);
  });
  const row = page.locator('.file-table tbody tr');
  await expect(row.locator('.ft-btn-run')).toBeHidden();
  await page.locator('[data-file-filter="processing"]').click();
  await expect(row).toBeHidden();
  liveInfo = {
    status: 'running',
    progress: 42,
    words_total: 123,
    duration: '2s'
  };
  await waitForFileTransport(page);
  await page.evaluate(key => scriptNekoTransportProbe.inject('file_update', {
    key,
    data: {
      status: 'completed',
      progress: 99
    }
  }), key);
  await expect(row).toBeVisible();
  await expect(row.locator('.ft-btn-run')).toHaveText('⏹');
  await row.locator('.ft-btn-run').click();
  expect(await page.evaluate(() => fileActions)).toEqual([key]);
  await expect(row.locator('.tf-progress')).toHaveText('42%');
  await expect(row.locator('.ft-pct')).toHaveText('42%');
  await expect(row.locator('td').nth(4)).toHaveText('123');
  await expect(row.locator('td').nth(5)).toHaveText('2s');
  await expect(page.locator('#ts-processing')).toHaveText('1');
  await expect(page.locator('#ts-pct')).toHaveText('42%');
  liveInfo = {
    status: 'completed',
    progress: 10
  };
  await waitForFileTransport(page);
  await page.evaluate(key => scriptNekoTransportProbe.inject('file_update', {
    key,
    data: {
      status: 'running',
      progress: 99
    }
  }), key);
  await expect(row).toBeHidden();
  await expect(page.locator('#ts-pct')).toHaveText('100%');
  await expect(page.locator('#ts-completed')).toHaveText('1');
  await expect(row.locator('.tf-progress')).toHaveText('100%');
  await expect(row.locator('td').nth(5)).toHaveText('–');
  const before = snapshots;
  await waitForFileTransport(page);
  await page.evaluate(() => scriptNekoTransportProbe.inject('file_update', {
    key: 'Fixture/new.json',
    data: {
      status: 'pending'
    }
  }));
  await expect.poll(() => snapshots).toBeGreaterThan(before);
  await page.locator('[data-file-filter="all"]').click();
  await row.locator('.ft-check').check();
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(row.locator('.ft-check')).toBeChecked();
  present = false;
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(row).toHaveCount(0);
  await expect(page.locator('#ts-total')).toHaveText('0');
  await expect(page.locator('#ts-pct')).toHaveText('0%');
  present = true;
  await page.evaluate(() => fetchStatusSnapshot());
  await expect(row.locator('.ft-check')).not.toBeChecked();
  await expect(page.locator('.ft-check-all')).not.toBeChecked();
  expect(errors).toEqual([]);
});
const fileSnapshots = new WeakMap();
async function fileSnapshot(page, files) {
  const projectId = await fixtureProjectId(page);
  const original = await page.evaluate(id=>window.__projectsCache[id],projectId);
  fileSnapshots.set(page, files);
  await page.route('**/api/v1/dashboard', route => route.fulfill({
    json: {
      projects: {
        [projectId]: {
          ...original,
          id: projectId,
          folder: 'Fixture',
          name: 'Fixture',
          status: 'active',
          files
        }
      },
      unassigned: {},
      is_processing: false
    }
  }));
  await page.goto(origin+'/translator/Fixture/');
  await page.waitForFunction(id=>!!window.__projectsCache?.[id],projectId);
  await page.evaluate(()=>fetchStatusSnapshot());
}
async function fileEvent(page, key, data) {
  const files = fileSnapshots.get(page);
  if (files) files[key.slice('Fixture/'.length)] = data;
  await waitForFileTransport(page);
  await page.evaluate(({
    key,
    data
  }) => scriptNekoTransportProbe.inject('file_update', {
    key,
    data
  }), {
    key,
    data
  });
}
test('standalone file table binds one current action across updates and preserves special path segments', async ({
  page
}) => {
  await start(page);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const name = `Bob's "<literal>" &.json`,
    key = 'Fixture/__proto__/' + name;
  await fileSnapshot(page, {
    ['__proto__/' + name]: {
      status: 'pending'
    },
    'constructor/second.json': {
      status: 'empty'
    },
    '__file__/third.json': {
      status: 'completed'
    }
  });
  await page.evaluate(() => {
    window.actions = [];
    translateSingleFile = key => actions.push(['start', key]);
    stopSingleFile = key => actions.push(['stop', key]);
    openLogsModal = key => actions.push(['logs', key]);
    openReviewEditor = key => actions.push(['review', key]);
  });
  const row = page.locator('.tree-file-row').filter({
    has: page.getByText('__proto__/'+name, {
      exact: true
    })
  });
  await expect(page.locator('.tree-file-row')).toHaveCount(3);
  await expect(row.locator('.ft-name')).toHaveText('__proto__/'+name);
  await expect(row.locator('literal')).toHaveCount(0);
  await expect(row).toHaveAttribute('data-file', key);
  await row.locator('.ft-btn-run').click();
  for (const status of ['processing', 'running']) {
    await fileEvent(page, key, {
      status,
      progress: 37
    });
    await expect(row.locator('.ft-btn-run')).toHaveText('⏹');
    await row.locator('.ft-btn-run').click();
  }
  await page.locator('[data-file-filter="processing"]').click();
  await expect(row).toBeVisible();
  await fileEvent(page, key, {
    status: 'completed',
    progress: 2
  });
  await expect(row).toBeHidden();
  await page.locator('[data-file-filter="all"]').click();
  await expect(row.locator('.tf-progress')).toHaveText('100%');
  await row.locator('.ft-btn-run').click();
  await row.locator('button[data-i18n="translatorView.logs"]').click();
  await row.locator('button[data-i18n="translatorView.preview"]').click();
  expect(await page.evaluate(() => actions)).toEqual([['start', key], ['stop', key], ['stop', key], ['start', key], ['logs', key], ['review', key]]);
  const empty = page.locator('.tree-file-row').filter({
    hasText: 'second.json'
  });
  await expect(empty.locator('.ft-btn-run')).toBeHidden();
  await fileEvent(page, 'Fixture/constructor/second.json', {
    status: 'pending',
    progress: -5
  });
  await expect(empty.locator('.ft-btn-run')).toBeVisible();
  await expect(empty.locator('.tf-progress')).toHaveText('0%');
  await empty.locator('.ft-btn-run').click();
  expect((await page.evaluate(() => actions)).at(-1)).toEqual(['start', 'Fixture/constructor/second.json']);
  expect(errors).toEqual([]);
});
test('standalone file menus keep literal names and independent identities for colliding names', async ({
  page
}, testInfo) => {
  await start(page);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  // Escape outside any dialog must not try to save an unopened wizard.
  await page.evaluate(async () => {
    const store = createWizardDraftStore();
    store.read();
    await store.write({
      ...ScriptNekoWizardDrafts.empty(),
      name: 'Untouched draft'
    });
  });
  await page.keyboard.press('Escape');
  expect(await page.evaluate(() => createWizardDraftStore().read().name)).toBe('Untouched draft');
  await page.evaluate(async () => {
    const store = createWizardDraftStore();
    store.read();
    await store.remove(store.snapshot());
  });
  const first = "a'b.json",
    second = 'a"b.json',
    key = 'Fixture/' + first;
  await fileSnapshot(page, {
    [first]: {
      status: 'pending'
    },
    [second]: {
      status: 'error',
      error: '<literal> & "oops"'
    }
  });
  await page.evaluate(() => {
    window.actions = [];
    performFileAction = (key, action) => actions.push([action, key]);
    openLogsModal = key => actions.push(['logs', key]);
    openReviewEditor = key => actions.push(['review', key]);
  });
  const card = page.locator('.file-table tbody tr').filter({
    has: page.getByText(first, {
      exact: true
    })
  });
  const other = page.locator('.file-table tbody tr').filter({
    has: page.getByText(second, {
      exact: true
    })
  });
  expect(await card.locator('.btn-gear').getAttribute('id')).not.toBe(await other.locator('.btn-gear').getAttribute('id'));
  const errorLabel=await other.locator('.ft-status-label').textContent();
  await expect(other.locator('.ft-status-label')).toHaveText(/Błąd|Error/);
  await expect(other.locator('literal')).toHaveCount(0);
  await card.locator('.btn-gear').click();
  await expect(card.locator('.btn-gear')).toHaveAttribute('aria-expanded', 'true');
  await card.locator('[data-file-action="pause"]').click();
  expect(await page.evaluate(() => actions)).toEqual([['pause', key]]);
  await fileEvent(page, key, {
    status: 'processing',
    progress: 23
  });
  await expect(card.locator('.ft-pct')).toHaveText('23%');
  await expect(other.locator('.ft-status-label')).toHaveText(errorLabel);
  await card.locator('.btn-gear').click();
  await card.locator('[data-file-action="stop"]').click();
  await card.locator('.btn-gear').click();
  await card.locator('[data-file-action="review"]').click();
  expect(await page.evaluate(() => actions)).toEqual([['pause', key], ['stop', key], ['review', key]]);
  await other.locator('.btn-gear').click();
  await other.locator('[data-file-action="resume"]').click();
  expect((await page.evaluate(() => actions)).at(-1)).toEqual(['resume', 'Fixture/' + second]);
  await card.locator('.btn-gear').click();
  await page.keyboard.press('Escape');
  await expect(card.locator('.file-menu')).toBeHidden();
  await expect(card.locator('.btn-gear')).toBeFocused();
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    await card.locator('.btn-gear').click();
    await expect(card.locator('.file-menu')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const last = card.locator('[data-file-action="review"]');
    await last.scrollIntoViewIfNeeded();
    // Visible is insufficient: overflow clipping can still swallow clicks.
    expect(await last.evaluate(el => {
      const r = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    })).toBe(true);
    await page.screenshot({
      path: testInfo.outputPath('file-menu-' + theme + '.png'),
      animations: 'disabled'
    });
    await page.keyboard.press('Escape');
  }
  await expect(page.locator('.file-table [onclick]')).toHaveCount(0);
  expect(errors).toEqual([]);
});
test('standalone processing rows keep file content literal and open the correct log with keyboard', async ({
  page
}) => {
  await start(page);
  const name = `Bob's "<literal>" &.json`,
    key = 'Fixture/' + name;
  await fileSnapshot(page, {
    [name]: {
      status: 'processing',
      progress: 130
    },
    'second.json': {
      status: 'running',
      progress: -5
    },
    'waiting.json': {
      status: 'pending'
    }
  });
  await page.evaluate(() => {
    window.actions = [];
    openLogsModal = key => actions.push(key);
  });
  await page.locator('[data-file-filter="processing"]').click();
  const rows = page.locator('.file-table tbody tr').filter({visible:true});
  await expect(rows).toHaveCount(2);
  const row = rows.filter({
    hasText: name
  });
  await expect(row.locator('.ft-name')).toHaveText(name);
  await expect(page.locator('.file-table literal,.file-table [onclick]')).toHaveCount(0);
  await expect(row.locator('.tf-progress')).toHaveText('100%');
  await expect(rows.filter({
    hasText: 'second.json'
  }).locator('.tf-progress')).toHaveText('0%');
  await row.locator('button[data-i18n="translatorView.logs"]').focus();
  await page.keyboard.press('Enter');
  expect(await page.evaluate(() => actions)).toEqual([key]);
  await fileEvent(page, key, {
    status: 'completed'
  });
  await expect(rows).toHaveCount(1);
  await fileEvent(page, 'Fixture/second.json', {
    status: 'error'
  });
  await expect(rows).toHaveCount(0);
  await expect(page.locator('#ts-processing')).toHaveText('0');
});
