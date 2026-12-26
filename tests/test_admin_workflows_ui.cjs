"use strict";
const {seedWizardContext,continueWizardCollections,selectWizardArchive,submitWizardArchive}=require('./wizard_context_helpers.cjs');
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');

const {
  test,
  expect,
  openWorkspaceNavigation,
  projectTab,
  projectSettingsSection
} = require("./editor_ui_public.cjs");
const {
  writeProjectConfiguration
} = require('./project_configuration_ui_helpers.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {globalSection}=require('./settings_ui_public.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const zip = Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA', 'base64');
async function start(page, width = 390) {
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + '/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
}
async function settings(page, tab) {
  await page.evaluate(() => openSettings());
  await globalSection(page,tab);
}
async function openSampleEditor(page) {
  // openSettings refreshes labels while the launcher is already visible.
  // setInputFiles also works on a hidden input, even if a click missed the
  // launcher during that redraw. Require a fresh, visible first step.
  const labels = await page.evaluateHandle(() => {
    const state = {ready:false};
    document.addEventListener('i18n:changed', () => { state.ready=true; }, {once:true});
    return state;
  });
  try {
    await settings(page, 'templates');
    await expect.poll(() => labels.evaluate(state => state.ready)).toBe(true);
  } finally { await labels.dispose(); }
  await page.locator('#settings-templates [onclick="openTemplateEditor()"]').click();
  await expect(page.locator('#template-editor-modal')).toBeVisible();
  await expect(page.locator('#editor-step-1')).toBeVisible();
}
async function fits(locator) {
  expect(await locator.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
}
/** Format authoring panels use their visible navigation on narrow screens. */
async function recipePane(page, pane) {
  await expect(page.locator('#editor-step-2')).toBeVisible();
  const tabs = page.locator('#recipe-pane-tabs');
  if (await tabs.isVisible()) {
    const button = page.locator('#recipe-pane-tab-' + pane);
    if (await button.getAttribute('aria-selected') !== 'true') await button.click();
  }
  await expect(page.locator('#recipe-' + pane + '-pane')).toBeVisible();
}
/** Reveal the actual field and any parser disclosure before editing it. */
async function recipeField(page, selector) {
  const control = page.locator(selector);
  // A new sample is inspected asynchronously; resolve its actual owning pane
  // only after the control exists, rather than treating absence as Fields.
  await expect(control).toBeAttached();
  const pane = control.locator('xpath=ancestor::*[@data-recipe-pane][1]');
  await recipePane(page, await pane.count() ? await pane.getAttribute('data-recipe-pane') : 'fields');
  if(selector==='#recipe-id_field')await page.locator('#recipe-json-id-mode').selectOption('field');
  if(selector==='#recipe-delimiter')await page.locator('#recipe-delimiter-preset').selectOption('');
  const disclosure = control.locator('xpath=ancestor::details[1]');
  if (await disclosure.count() && await disclosure.getAttribute('open') === null) await disclosure.locator('summary').click();
  await expect(control).toBeVisible();
  return control;
}
async function recipeSample(page,index) {
  await recipePane(page,'preview');
  await page.locator(`[data-recipe-preview-index="${index}"]`).click();
}
async function accountAdministrators(page, browser) {
  await start(page);
  const suffix = Date.now() + '-' + Math.random().toString(36).slice(2, 7);
  const username = 'concurrent-admin-' + suffix,
    password = 'fixture-password-123';
  await page.evaluate(data => scriptNekoApi.request('/api/v1/users', {
    json: data
  }), {
    username,
    password,
    role: 'admin'
  });
  const target = await page.evaluate(username => scriptNekoApi.request('/api/v1/users', {
    json: {
      username,
      password: 'fixture-member-password',
      role: 'translator'
    }
  }), 'concurrent-member-' + suffix);
  const context = await browser.newContext();
  try {
    const other = await context.newPage();
    await other.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
    await other.goto(origin + '/login');
    await other.locator('[name=username]').fill(username);
    await other.locator('[name=password]').fill(password);
    await other.locator('button[type=submit]').click();
    await other.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
    const one = await (await page.request.get(origin + '/api/v1/session')).json();
    const two = await (await other.request.get(origin + '/api/v1/session')).json();
    expect(one.user.id).not.toBe(two.user.id);
    expect(two.user.role).toBe('admin');
    await settings(page, 'users');
    await settings(other, 'users');
    const project = await page.evaluate(async () => (await listAccessProjects()).find(p => p.folder === 'Fixture'));
    for (const tab of [page, other]) await tab.locator(`[data-account-id="${target.id}"] select`).selectOption(project.id);
    await page.bringToFront();
    return {
      other,
      context,
      uid: target.id,
      projectId: project.id,
      url: `/api/v1/projects/${project.id}/members/${target.id}/roles`
    };
  } catch (error) {
    await context.close();
    throw error;
  }
}
for (const [refresh, uncertain] of [[false, false], [true, false], [false, true]]) test(`concurrent accounts: late role acknowledgement reconciles the other admin's write (refresh=${refresh}, uncertain=${uncertain})`, async ({
  page,
  browser
}) => {
  const {
    other,
    context,
    uid,
    projectId,
    url
  } = await accountAdministrators(page, browser);
  await handleDialogs(page, dialog => dialog.accept());
  const role = page.locator(`[data-account-id="${uid}"] [data-role=editor]`);
  const otherRole = other.locator(`[data-account-id="${uid}"] [data-role=proofreader]`);
  let release,
    held = false;
  try {
    await page.route('**' + url, async route => {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      held = true;
      await new Promise(resolve => release = resolve);
      if (uncertain) await route.fulfill({
        status: 503,
        json: {
          error: 'Response lost after commit'
        }
      });else await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await role.check();
    await expect.poll(() => held).toBe(true);
    // The second administrator replaces roles after the first commit, before its ACK.
    await other.bringToFront();
    await otherRole.check();
    await expect(otherRole).toBeEnabled();
    expect((await (await other.request.get(origin + url)).json()).roles).toEqual(['proofreader']);
    await page.bringToFront();
    if (refresh) {
      await page.evaluate(() => loadUsersTab());
      await expect(role).not.toBeChecked();
    }
    release();
    await expect(role).toBeEnabled();
    await expect(role).not.toBeChecked();
    await expect(page.locator(`[data-account-id="${uid}"] [data-role=proofreader]`)).toBeChecked();
    expect(await page.evaluate(({
      uid,
      projectId
    }) => _usersTabUsers.find(u => u.id === uid).project_roles[projectId], {
      uid,
      projectId
    })).toEqual(['proofreader']);
  } finally {
    release?.();
    await context.close();
  }
});
test('concurrent accounts: failed reconciliation hides stale roles and a new read recovers committed state', async ({
  page
}) => {
  await start(page);
  await settings(page, 'users');
  const user = await page.evaluate(username => scriptNekoApi.request('/api/v1/users', {
    json: {
      username,
      password: 'fixture-password',
      role: 'translator'
    }
  }), 'role-reconciliation-' + Date.now());
  await page.evaluate(() => loadUsersTab());
  const row = page.locator(`[data-account-id="${user.id}"]`);
  await row.locator('select').selectOption({
    label: 'Fixture'
  });
  // The module-access catalog reads the same endpoint alongside the role list.
  // Fail the complete read generation, rather than whichever GET wins the race.
  const failedUsersRead = route => route.fulfill({
    status: 503,
    json: {
      error: 'Cannot refresh roles'
    }
  });
  await page.route('**/api/v1/users?*', failedUsersRead);
  await row.locator('[data-role=editor]').check();
  await expect(page.locator('#users-tab-list')).toHaveText('Cannot refresh roles');
  await expect(page.locator('#users-tab-list [data-role]')).toHaveCount(0);
  await page.unroute('**/api/v1/users?*', failedUsersRead);
  await page.evaluate(() => loadUsersTab());
  await row.locator('select').selectOption({
    label: 'Fixture'
  });
  await expect(row.locator('[data-role=editor]')).toBeChecked();
  await expect(row.locator('[data-role=editor]')).toBeEnabled();
});
test('concurrent accounts: stale account list cannot replace a newer remote activation or role change', async ({
  page,
  browser
}) => {
  const {
    other,
    context,
    uid
  } = await accountAdministrators(page, browser);
  let release,
    held = false,
    holdOldGeneration = true;
  const oldReadGate = new Promise(resolve => release = resolve);
  try {
    await page.route('**/api/v1/users?*', async route => {
      if (!holdOldGeneration) return route.fallback();
      const response = await route.fetch();
      held = true;
      await oldReadGate;
      await route.fulfill({
        response
      });
    });
    await page.evaluate(() => {
      window.oldAccountList = loadUsersTab();
    });
    await expect.poll(() => held).toBe(true);
    const otherRow = other.locator(`[data-account-id="${uid}"]`);
    await other.bringToFront();
    await otherRow.locator('[data-role=editor]').check();
    await expect(otherRow.locator('[data-role=editor]')).toBeEnabled();
    await otherRow.locator('[data-account-action=activation]').click();
    await expect(otherRow.locator('[data-account-action=activation]')).toHaveText('Activate');
    holdOldGeneration = false;
    await page.evaluate(() => loadUsersTab());
    release();
    await page.evaluate(() => window.oldAccountList);
    const row = page.locator(`[data-account-id="${uid}"]`);
    await expect(row.locator('[data-account-action=activation]')).toHaveText('Activate');
    await expect(row.locator('[data-role=editor]')).toBeChecked();
  } finally {
    release?.();
    await context.close();
  }
});
test('project wizard resumes uploaded draft, saves configuration and retains files on deletion', async ({
  page
}, testInfo) => {
  test.setTimeout(90000);
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.locator('.btn-new-project[onclick="openNewProjectModal()"]').click();
  await page.locator('#np-mode-ai').check();
  await page.locator('#np-name').fill('Wizard Acceptance');
  await selectWizardArchive(page, origin, zip);
  await submitWizardArchive(page, origin);
  const uploaded = await page.evaluate(() => createWizardDraftStore().read());
  const folder = uploaded.folder;
  expect(folder).toMatch(/^project-Wizard_Acceptance-[a-f0-9]{12}$/);
  await page.locator('#np-template input[value="fixture"]').check();
  await seedWizardContext(page,{glossary:[{term:'Hello',trans:'Cześć'}],characters:[{name:'Alice',gender:'F',desc:'Narrator',aliases:[],speakers:[],external_refs:[]}]});
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-6')).toBeVisible();
  await page.locator('#np-prompt').fill('Translate the synthetic fixture faithfully.');
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);
  await expect(page.locator('#np-step-3')).toBeVisible();
  await page.locator('#np-engine').selectOption('deepseek');
  await page.locator('#np-btn-back').click();await expect(page.locator('#np-step-6')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
  await page.reload();
  await page.waitForFunction(() => window.__projectsCache);
  await page.locator('.btn-new-project[onclick="openNewProjectModal()"]').click();
  await expect(page.locator('#np-step-6')).toBeVisible();
  await expect(page.locator('#np-prompt')).toHaveValue('Translate the synthetic fixture faithfully.');
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-3')).toBeVisible();
  await expect(page.locator('#np-engine')).toHaveValue('deepseek');
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-5')).toBeVisible();
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);
  await expect(page.locator('#np-step-4')).toBeVisible();
  await expect(page.locator('#np-access-private')).toBeChecked();
  await fits(page.locator('#new-project-wizard .modal').first());
  await page.locator('#np-btn-finish').click();
  await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
  const saved = await page.evaluate(id => readProjectConfiguration(id), uploaded.projectId);
  expect(saved.id).toBeTruthy();
  expect(saved.engine).toBe('deepseek');
  expect(saved.prompt).toBe('Translate the synthetic fixture faithfully.');
  expect(saved.glossary).toContainEqual({
    term: 'Hello',
    trans: 'Cześć'
  });
  expect(saved.characters).toContainEqual(expect.objectContaining({
    name: 'Alice',
    gender: 'F',
    desc: 'Narrator'
  }));
  expect(await page.evaluate(() => createWizardDraftStore().raw())).toBeNull();
  await expect(page.locator('#np-result-name')).toHaveText('Wizard Acceptance');
  await page.locator('#np-result-close').click();
  await expect(page.locator('#np-result-dialog')).toBeHidden();
  await page.locator('.project-section[data-project-id="'+saved.id+'"]').locator('.v3-project-open').click();
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  await projectTab(page,'settings');
  await projectSettingsSection(page,'translation');
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
  await expect(page.locator('#v3-config-prompt')).toHaveValue(saved.prompt);
  await page.locator('#v3-config-prompt').fill('Updated synthetic prompt');
  await page.locator('#v3-config-preset').selectOption('custom');
  await fits(page.locator('#v3-project-configuration'));
  await page.screenshot({path: testInfo.outputPath('project-settings-mobile.png'), animations: 'disabled'});
  const acknowledgement = page.waitForResponse(response => response.request().method() === 'PATCH' && response.url().endsWith('/projects/'+saved.id+'/configuration'));
  await page.locator('#v3-config-save').click();
  expect((await acknowledgement).status()).toBe(200);
  await expect(page.locator('#v3-config-save')).toBeEnabled();
  const confirmed = await page.evaluate(id => scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'), saved.id);
  expect(confirmed.prompt).toBe('Updated synthetic prompt');
  expect(confirmed.glossary).toEqual(saved.glossary);
  expect(confirmed.characters).toEqual(saved.characters);
  await page.goto(origin + '/');
  await expect(page.locator('.project-section[data-project-id="'+saved.id+'"]').locator('[data-project-action="editor"]')).toBeVisible();
  // Real delete endpoint from the dashboard: retain uploaded files deliberately.
  clearDialogHandlers(page);
  await handleDialogs(page, async d => {
    await page.locator('.sn-confirm-dialog .sn-confirm-option input').uncheck();
    await d.accept();
  }, {once:true});
  await page.evaluate(id => deleteProjectInternal(id), saved.id);
  expect((await (await page.request.get(origin + '/api/v1/projects')).json()).items.some(p => p.folder === folder)).toBe(false);
  const folders = await (await page.request.get(origin + '/api/v1/projects/storage-folders')).json();
  expect(folders.folders).toContain(folder);
});
test('recipe editor creates, reopens and deletes a recipe with literal punctuation', async ({
  page
}) => {
  test.setTimeout(90000);
  await start(page, 360);
  await handleDialogs(page, d => d.accept());
  await settings(page, 'templates');
  await page.locator('#settings-templates [onclick="openTemplateEditor()"]').click();
  const sample = Buffer.from(JSON.stringify({
    entries: [{
      id: 'one',
      text: 'Hello',
      speaker: 'Alice'
    }]
  }));
  await page.locator('#sample-file-input').setInputFiles({
    name: 'fixture.json',
    mimeType: 'application/json',
    buffer: sample
  });
  await expect(page.locator('#editor-step-2')).toBeVisible();
  for (const field of ['id', 'text', 'speaker']) {
    await (await recipeField(page, `#recipe-${field}_field`)).click();
    await recipePane(page, 'source');
    await page.locator('.tree-node').filter({
      has: page.locator('.node-key').filter({
        hasText: new RegExp(`^${field}$`)
      })
    }).click();
    await expect(page.locator(`#recipe-${field}_field`)).toHaveValue('/'+field);
  }
  await page.locator('#recipe-review').click();
  const name = "QA <literal> 'recipe'";
  await page.locator('#recipe-name').fill(name);
  await page.locator('#recipe-description').fill('Synthetic recipe');
  await fits(page.locator('#template-editor-modal .modal').first());
  const saving = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes'));
  await page.locator('#recipe-save').click();
  const result = await (await saving).json();
  expect(result, result.error).toMatchObject({
    success: true
  });
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: name
  });
  await expect(row).toBeVisible();
  await expect(row.locator('literal')).toHaveCount(0);
  await row.locator('button').first().click();
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-description').fill('Changed');
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('account creation and project roles survive reload; failed role save restores the UI', async ({
  page,
  browser
}) => {
  test.setTimeout(90000);
  await start(page);
  await handleDialogs(page, d => d.accept());
  await settings(page, 'users');
  const form = page.locator('#settings-users form.sn-settings-user-create');
  await form.locator('[name=username]').fill('acceptance-user');
  await form.locator('[name=password]').fill('synthetic-password-123');
  await form.locator('button[type=submit]').click();
  const row = page.locator('.user-row-card').filter({
    hasText: 'acceptance-user'
  });
  await expect(row).toBeVisible();
  const [projectId] = await row.locator('select').selectOption({
    label: 'Fixture'
  });
  expect(projectId).toMatch(/^[a-f0-9]{32}$/);
  const editor = row.locator('[data-role=editor]');
  await editor.check();
  await expect.poll(async () => {
    const users = (await (await page.request.get(origin + '/api/v1/users')).json()).items;
    return users.find(u => u.username === 'acceptance-user').project_roles[projectId];
  }).toEqual(['editor']);
  await page.reload();
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  await settings(page, 'users');
  await row.locator('select').selectOption(projectId);
  await expect(editor).toBeChecked();
  const member = await browser.newContext();
  try {
    const tab = await member.newPage();
    await tab.goto(origin + '/login');
    await tab.locator('[name=username]').fill('acceptance-user');
    await tab.locator('[name=password]').fill('synthetic-password-123');
    await tab.locator('button[type=submit]').click();
    await expect(tab).toHaveURL(origin + '/my-projects');
    await tab.goto(origin + '/editor/Fixture/');
    await tab.evaluate(() => scriptNekoTestDOM.ready());
    await chooseFile(tab, 'dialogue.json');
    await expect(tab.locator('#tgt-ta')).toBeVisible();
    expect((await tab.request.get(origin + '/api/v1/users')).status()).toBe(403);
    let release;
    const pending = new Promise(resolve => {
      release = resolve;
    });
    const rolesUrl = origin + '/api/v1/projects/' + projectId + '/members/' + await row.getAttribute('data-account-id') + '/roles';
    const failRoleSave = async route => {
      if (route.request().method() !== 'PUT') return route.fallback();
      await pending;
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({
          success: false,
          error: 'Synthetic save failure'
        })
      });
    };
    await page.route(rolesUrl, failRoleSave);
    try {
      await page.bringToFront();
      await editor.uncheck();
      await expect(editor).toBeDisabled();
      await expect(row.locator('select')).toBeDisabled();
      // Observe the failed write and its subsequent fresh account read before
      // relying on the controls in a replacement row.
      let failed = false;
      const responses = Promise.all([
        page.waitForResponse(response => {
          if (response.url() !== rolesUrl || response.request().method() !== 'PUT') return false;
          failed = true;
          return true;
        }),
        page.waitForResponse(response => failed && response.request().method() === 'GET' &&
          response.url() === origin + '/api/v1/users?limit=100&offset=0')
      ]);
      release();
      const [save, users] = await responses;
      expect(save.status()).toBe(503);
      expect(users.status()).toBe(200);
    } finally {
      release();
      await page.unroute(rolesUrl, failRoleSave);
    }
    await expect(editor).toBeChecked();
    await expect(editor).toBeEnabled();
    await expect(row.locator('select')).toBeEnabled();
    await expect(row.locator('select')).toHaveValue(projectId);
    await page.bringToFront();
    await editor.uncheck();
    const infoUrl = origin + (await tab.evaluate(() => '/api/v1/projects/' + scriptNekoTestHTTP.config().PROJECT_ID + '/info'));
    await expect.poll(async () => (await tab.request.get(infoUrl)).status()).toBe(403);
  } finally {
    await member.close();
  }
});
test('recipe samples stay literal and XML/CSV mappings save and reopen with typed fields', async ({
  page
}) => {
  test.setTimeout(90000);
  await start(page, 390);
  await handleDialogs(page, d => d.accept());
  const cases = [{
    ext: 'json',
    data: JSON.stringify({
      entries: [{
        id: 'one',
        text: 'Hello <literal>',
        speaker: 'Alice'
      }]
    }),
    fields: {
      id_field: 'id',
      text_field: 'text'
    }
  }, {
    ext: 'xml',
    data: '<root><entry id="one"><text>Hello &lt;literal&gt;</text></entry><entry id="two"><text>Bye</text></entry></root>',
    fields: {
      id_source: '@id',
      source_path: '<text>'
    }
  }, {
    ext: 'csv',
    data: 'id,text<literal>,speaker\none,Hello,Alice\ntwo,Bye,Bob',
    fields: {
      id_column: '0',
      text_column: '1',
      speaker_column: '2'
    }
  }];
  for (const sample of cases) {
    await openSampleEditor(page);
    await page.locator('#sample-file-input').setInputFiles({
      name: 'fixture.' + sample.ext,
      mimeType: 'text/plain',
      buffer: Buffer.from(sample.data)
    });
    await expect(page.locator('#editor-step-2')).toBeVisible();
    if (sample.ext === 'csv') await expect(page.locator('#recipe-text_column')).toContainText('text<literal>');else await expect(page.locator('#file-structure-tree')).toContainText('Hello <literal>');
    await expect(page.locator('#template-editor-modal literal')).toHaveCount(0);
    for (const [field, key] of Object.entries(sample.fields)) {
      const input = await recipeField(page, '#recipe-' + field);
      if (sample.ext === 'csv') await input.selectOption(key);else {
        await input.click();
        await recipePane(page, 'source');
        await page.locator('.tree-node').filter({
          has: page.locator('.node-key').filter({
            hasText: new RegExp('^' + key + '$')
          })
        }).click();
      }
    }
    await recipePane(page, 'preview');
    await expect(page.locator('#preview-dialog')).toHaveText(sample.ext === 'csv' ? 'Hello' : 'Hello <literal>');
    await page.locator('#recipe-review').click();
    const name = 'Typed ' + sample.ext;
    await page.locator('#recipe-name').fill(name);
    const saving = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes'));
    await page.locator('#recipe-save').click();
    const result = await (await saving).json();
    expect(result, result.error).toMatchObject({
      success: true
    });
    await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
    if (sample.ext === 'csv') {
      const stored = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(name))).json()).template;
      expect(stored.config).toMatchObject({
        gender_column: null,
        speaker_column: 2
      });
    }
    await settings(page, 'templates');
    const row = page.locator('#templates-management-list .template-assoc-item').filter({
      hasText: name
    });
    await row.locator('button').first().click();
    await expect(page.locator('#editor-step-2')).toBeVisible();
    for (const [field, key] of Object.entries(sample.fields)) await expect(page.locator('#recipe-' + field)).toHaveValue(sample.ext==='json'?'/'+key:key.replace(/[<>]/g, ''));
    await recipePane(page, 'preview');
    await expect(page.locator('#preview-dialog')).toHaveText(sample.ext === 'csv' ? 'Hello' : 'Hello <literal>');
    await page.keyboard.press('Escape');
    await settings(page, 'templates');
    await row.locator('button').last().click();
    await expect(row).toHaveCount(0);
  }
});
test('recipes without samples keep author options and support manual mappings', async ({
  page
}, testInfo) => {
  test.setTimeout(90000);
  await start(page);
  await handleDialogs(page, d => d.accept());
  const cases = [{
    name: 'No sample CSV',
    schema_version: 2,
    template_type: 'csv',
    file_extension: '.csv',
    config: {
      encoding: 'cp1250',
      delimiter: ';',
      has_header: false,
      id_column: 0,
      text_column: 2,
      target_column: 4,
      gender_column: 1,
      id_mode: 'column'
    },
    field: 'text_column',
    value: '3'
  }, {
    name: 'No sample JSON',
    schema_version: 2,
    template_type: 'json',
    file_extension: '.json',
    config: {
  "mapping": {
    "records": [
      "entries",
      {
        "each": true
      }
    ],
    "id": {
      "mode": "field",
      "value": {
        "pointer": "/key"
      }
    },
    "sources": [
      {
        "pointer": "/source"
      }
    ]
  },
  "encoding": "utf-8-sig",
  "gender_map": {
    "girl": "F"
  }
},
    field: 'text_field',
    value: '/body'
  }, {
    name: 'No sample XML',
    schema_version: 2,
    template_type: 'xml',
    file_extension: '.xml',
    config: {
      encoding: 'utf-8',
      base_unit_xpath: './/u:entry',
      id_source: 'key',
      source_path: 'u:source',
      namespace_map: {
        u: 'urn:sample'
      },
      gender_map: {
        girl: 'F'
      },
      target_path: 'u:target',
      write_target: true
    },
    field: 'source_path',
    value: 'u:body'
  }, {
    name: 'No sample SC',
    schema_version: 2,
    template_type: 'sc',
    file_extension: '.sc',
    config: {
      encoding: 'cp1250',
      custom_option: true
    }
  }, {
    name: 'No sample Unity',
    schema_version: 2,
    template_type: 'unity',
    file_extension: '.txt',
    config: {
      encoding: 'utf-8-sig',
      custom_option: true
    }
  }];
  for (const recipe of cases) {
    const {
      field,
      value,
      ...payload
    } = recipe;
    const seeded = await page.evaluate(async payload => (await scriptNekoApi.raw('/api/v1/recipes', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        recipe: payload,
        revision: null,
        operation_id: crypto.randomUUID()
      })
    })).json(), payload);
    expect(seeded, seeded.error).toMatchObject({
      success: true
    });
    await settings(page, 'templates');
    const row = page.locator('#templates-management-list .template-assoc-item').filter({
      hasText: recipe.name
    });
    await row.locator('button').first().click();
    await expect(page.locator('#editor-step-2')).toBeVisible();
    if (field) await (await recipeField(page, '#recipe-' + field)).fill(value);
    if (recipe.template_type === 'xml') await expect(page.locator('#recipe-id_source')).toHaveValue(recipe.config.id_source);
    await fits(page.locator('#template-editor-modal .modal').first());
    if (recipe.template_type === 'csv') await page.screenshot({
      path: testInfo.outputPath('recipe-without-sample-mobile.png'),
      animations: 'disabled'
    });
    await page.locator('#recipe-review').click();
    await page.locator('#recipe-description').fill('Edited without sample');
    const saving = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes'));
    await page.locator('#recipe-save').click();
    const result = await (await saving).json();
    expect(result, result.error).toMatchObject({
      success: true
    });
    const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name))).json()).template;
    const expected = {
      ...recipe.config
    };
    if (recipe.template_type==='json') expected.mapping.sources=[{pointer:value}];
    else if (field) expected[field] = recipe.template_type === 'csv' ? Number(value) : value;
    expect(saved.config).toMatchObject(expected);
    if (recipe.template_type === 'csv') expect(saved.config.gender_column).toBe(1);
    await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
    await settings(page, 'templates');
    await row.locator('button').last().click();
    await expect(row).toHaveCount(0);
  }
});
test('plugin recipes preserve format and sample, validate config and refuse name collisions', async ({
  page
}, testInfo) => {
  test.setTimeout(90000);
  await start(page, 360);
  await handleDialogs(page, d => d.accept());
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  const sample = JSON.stringify({
    dialogues: [{
      key: 'one',
      source: 'Hello <literal>'
    }]
  });
  const base = {
    file_extension: '.json',
    schema_version: 2,
    template_type: 'workbench:dialogue',
    sample_content: sample,
    config: {
      author_option: {
        keep: true
      }
    },
    custom_metadata: 'preserve'
  };
  const names = ['Plugin <recipe>', 'Plugin recipe'];
  for (const name of names) {
    const result = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        recipe: data,
        revision: null,
        operation_id: crypto.randomUUID()
      })
    })).json(), {
      ...base,
      name
    });
    expect(result, result.error).toMatchObject({
      success: true
    });
  }
  await settings(page, 'templates');
  const row = name => page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: name
  });
  await row(names[0]).locator('button').first().click();
  const config = await recipeField(page, '#recipe-plugin-config');
  await expect(config).toBeVisible();
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toHaveText(sample);
  await expect(page.locator('#file-structure-tree literal')).toHaveCount(0);
  await recipePane(page, 'fields');
  await config.fill('[]');
  await page.locator('#recipe-review').click();
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await recipePane(page, 'fields');
  await config.fill(JSON.stringify({
    author_option: {
      keep: true
    },
    changed: 42
  }));
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('plugin-recipe-mobile.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-name').fill(names[1]);
  let saved = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes'));
  await page.locator('#recipe-save').click();
  expect((await saved).status()).toBe(409);
  await expect(page.locator('#template-editor-modal')).toHaveClass(/active/);
  const untouched = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(names[1]))).json()).template;
  expect(untouched.config).toEqual(base.config);
  await page.locator('#recipe-name').fill(names[0]);
  saved = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes'));
  await page.locator('#recipe-save').click();
  expect((await saved).status()).toBe(200);
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const updated = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(names[0]))).json()).template;
  expect(updated).toMatchObject({
    ...base,
    name: names[0],
    config: {
      author_option: {
        keep: true
      },
      changed: 42
    }
  });
  await settings(page, 'templates');
  await row(names[0]).locator('button').first().click();
  await expect(config).toHaveValue(JSON.stringify(updated.config, null, 2));
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  for (const name of names) {
    await row(name).locator('button').last().click();
    await expect(row(name)).toHaveCount(0);
  }
});
test('late recipe read cannot replace a new form or reopen a closed editor', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.evaluate(() => {
    const original = window.editTemplate;
    window.editTemplate = async (...args) => {
      try {
        return await original(...args);
      } finally {
        window.__recipeReadSettled = true;
      }
    };
  });
  let release;
  const pending = new Promise(resolve => {
    release = resolve;
  });
  let entered;
  const reading = new Promise(resolve => {
    entered = resolve;
  });
  await page.route('**/api/v1/recipes/item?name=fixture', async route => {
    const response = await route.fetch();
    entered();
    await pending;
    await route.fulfill({
      response
    });
  });
  await settings(page, 'templates');
  await page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'fixture'
  }).locator('button').first().click();
  await reading;
  await page.evaluate(() => {
    closeTemplateEditor();
    openTemplateEditor();
  });
  await page.locator('#sample-file-input').setInputFiles({
    name: 'fresh.json',
    mimeType: 'application/json',
    buffer: Buffer.from('[{"id":"fresh","text":"New form 1 string text ="}]')
  });
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('New form');
  const received = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes/item?name=fixture'));
  release();
  await received;
  // Completion barrier for the actual handler; no timer-based assumption.
  await page.waitForFunction(() => window.__recipeReadSettled === true);
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('New form');
  await expect(page.locator('#recipe-name')).toHaveValue('');
  await page.keyboard.press('Escape');
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  await page.unroute('**/api/v1/recipes/item?name=fixture');
  let releaseClosed;
  const pendingClosed = new Promise(resolve => {
    releaseClosed = resolve;
  });
  let enteredClosed;
  const readingClosed = new Promise(resolve => {
    enteredClosed = resolve;
  });
  await page.route('**/api/v1/recipes/item?name=fixture', async route => {
    const response = await route.fetch();
    enteredClosed();
    await pendingClosed;
    await route.fulfill({
      response
    });
  });
  await page.evaluate(() => {
    window.__recipeReadSettled = false;
    void editTemplate('fixture');
  });
  await readingClosed;
  await page.keyboard.press('Escape');
  releaseClosed();
  await page.waitForFunction(() => window.__recipeReadSettled === true);
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
});
test('SC and Unity previews use format adapters and reopen custom extensions', async ({
  page
}) => {
  test.setTimeout(90000);
  await start(page);
  await handleDialogs(page, d => d.accept());
  const cases = [{
    ext: 'sc',
    type: 'sc',
    sample: '.message 17 voice-id Alice Hello\n.jump 90\n.message 18 Bye',
    expected: 'Hello'
  }, {
    ext: 'txt',
    type: 'unity',
    sample: 'Header\n [0]\n 1 string text = "Hello\\nfriend"\n [1]\n 1 string text = "Bye"',
    expected: 'Hello\nfriend'
  }];
  for (const sample of cases) {
    await openSampleEditor(page);
    await page.locator('#sample-file-input').setInputFiles({
      name: 'sample.' + sample.ext,
      mimeType: 'text/plain',
      buffer: Buffer.from(sample.sample)
    });
    await expect(page.locator('#editor-step-2')).toBeVisible();
    await recipePane(page, 'preview');
    await expect(page.locator('#preview-dialog')).toHaveText(sample.expected);
    await page.locator('#recipe-review').click();
    const name = 'Adapter preview ' + sample.type;
    await page.locator('#recipe-name').fill(name);
    const saving = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes'));
    await page.locator('#recipe-save').click();
    expect((await saving).status()).toBe(200);
    await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
    // The detected extension is read-only in the wizard. Seed an existing
    // custom-extension recipe through the supported API before reopening it.
    const recipe = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(name))).json()).template;
    const customized = await page.evaluate(async recipe => {
      const current = await scriptNekoApi.request('/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name));
      return scriptNekoApi.request('/api/v1/recipes', {
        json: {
          recipe: {
            ...recipe,
            file_extension: '.custom'
          },
          revision: current.revision,
          operation_id: scriptNekoApi.operationId()
        }
      });
    }, recipe);
    expect(customized, customized.error).toMatchObject({
      success: true
    });
    await settings(page, 'templates');
    const row = page.locator('#templates-management-list .template-assoc-item').filter({
      hasText: name
    });
    await row.locator('button').first().click();
    await recipePane(page, 'preview');
    await expect(page.locator('#preview-dialog')).toHaveText(sample.expected);
    await expect(page.locator('#recipe-extension')).toHaveValue('.custom');
    await page.keyboard.press('Escape');
    await settings(page, 'templates');
    await row.locator('button').last().click();
    await expect(row).toHaveCount(0);
  }
});
for (const draft of ['', '~']) {
  test('CSV custom delimiter survives a pending header inspection with ' + (draft ? 'typed text' : 'an empty draft'), async ({page}) => {
    await start(page, 360);
    await openSampleEditor(page);
    await page.locator('#sample-file-input').setInputFiles({
      name: 'delayed.csv', mimeType: 'text/csv',
      buffer: Buffer.from('one;Hello;Alice\ntwo;Bye;Bob')
    });
    const header = await recipeField(page, '#recipe-has_header');
    const grid = page.locator('.sn-format-source-grid-wrap');
    await expect(grid).toHaveAttribute('aria-busy', 'false');
    await expect(header).toBeChecked();
    // Delay only the next real inspection so the user can edit its still-visible controls.
    let release;
    const pending = new Promise(resolve => { release = resolve; });
    const url = '**/api/v1/recipes/samples/inspect';
    await page.route(url, async route => {
      await pending;
      await route.continue();
    }, {times: 1});
    const delimiter = page.locator('#recipe-delimiter');
    const preset = page.locator('#recipe-delimiter-preset');
    try {
      const requested = page.waitForRequest(url);
      await header.uncheck();
      expect((await requested).postDataJSON().config.has_header).toBe(false);
      await expect(grid).toHaveAttribute('aria-busy', 'true');
      await preset.selectOption('');
      await delimiter.fill(draft);
      await expect(delimiter).toBeFocused();
    } finally {
      release();
    }
    await expect(grid).toHaveAttribute('aria-busy', 'false');
    await expect(header).not.toBeChecked();
    await expect(preset).toHaveValue('');
    await expect(delimiter).toBeVisible();
    await expect(delimiter).toHaveValue(draft);
    await expect(delimiter).toBeFocused();
  });
}

test('CSV preview respects header mode, duplicate headers and an explicit delimiter', async ({
  page
}, testInfo) => {
  test.setTimeout(90000);
  await start(page, 360);
  await handleDialogs(page, d => d.accept());
  const cases = [{
    name: 'CSV headerless',
    sample: 'one;Hello;Alice',
    header: false,
    delimiter: ';'
  }, {
    name: 'CSV duplicate headers',
    sample: 'id;text;text\none;Hello;Alice',
    header: true,
    delimiter: ';'
  }, {
    name: 'CSV empty header row',
    sample: '\none;Hello;Alice',
    header: true,
    delimiter: ';'
  }, {
    name: 'CSV quoted source',
    sample: 'one;"Hello; world";Alice',
    header: false,
    delimiter: ';',
    expected: 'Hello; world'
  }];
  for (const item of cases) {
    const recipe = {
      name: item.name,
      file_extension: '.csv',
      schema_version: 2,
      template_type: 'csv',
      sample_content: item.sample,
      config: {
        has_header: item.header,
        delimiter: item.delimiter,
        id_column: 0,
        text_column: 1,
        speaker_column: 2,
        gender_column: null,
        target_column: 3
      }
    };
    const result = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        recipe: data,
        revision: null,
        operation_id: crypto.randomUUID()
      })
    })).json(), recipe);
    expect(result, result.error).toMatchObject({
      success: true
    });
    await settings(page, 'templates');
    const row = page.locator('#templates-management-list .template-assoc-item').filter({
      hasText: item.name
    });
    const preview = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes/preview', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(data)
    })).json(), recipe);
    expect(preview.units[0].source).toBe(item.expected || 'Hello');
    await row.locator('button').first().click();
    await recipePane(page, 'preview');
    await expect(page.locator('#preview-dialog')).toHaveText(item.expected || 'Hello');
    await expect(page.locator('#recipe-text_column')).toHaveValue('1');
    await expect(page.locator('#recipe-has_header')).toBeChecked({
      checked: item.header
    });
    await (await recipeField(page, '#recipe-text_column')).selectOption('2');
    await recipePane(page, 'preview');
    await expect(page.locator('#preview-dialog')).toHaveText('Alice');
    await (await recipeField(page, '#recipe-text_column')).selectOption('1');
    await page.locator('#recipe-review').click();
    await page.locator('#recipe-save').click();
    await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
    const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(item.name))).json()).template;
    expect(saved.config).toMatchObject(recipe.config);
    expect(saved.sample_content).toBe(item.sample);
    await settings(page, 'templates');
    await row.locator('button').last().click();
    await expect(row).toHaveCount(0);
  }
  await settings(page, 'templates');
  await page.locator('#settings-templates [onclick="openTemplateEditor()"]').click();
  await page.locator('#sample-file-input').setInputFiles({
    name: 'new.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('one;Hello;Alice\ntwo;Bye;Bob')
  });
  await (await recipeField(page, '#recipe-has_header')).uncheck();
  await (await recipeField(page, '#recipe-delimiter')).fill('');
  await page.locator('#recipe-review').click();
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await (await recipeField(page, '#recipe-delimiter')).fill(';');
  await (await recipeField(page, '#recipe-delimiter')).blur();
  await (await recipeField(page, '#recipe-id_column')).selectOption('0');
  await (await recipeField(page, '#recipe-text_column')).selectOption('1');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Hello');
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('csv-options-mobile.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-name').fill('CSV new headerless');
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=CSV%20new%20headerless')).json()).template;
  expect(saved.config).toMatchObject({
    has_header: false,
    delimiter: ';',
    id_column: 0,
    text_column: 1
  });
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'CSV new headerless'
  });
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Hello');
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('late recipe save cannot close or notify a newly opened form', async ({
  page
}) => {
  await start(page);
  const dialogs = [];
  await handleDialogs(page, async d => {
    dialogs.push(d.message());
    await d.accept();
  });
  await page.evaluate(() => {
    const original = window.saveAndCloseEditor;
    window.saveAndCloseEditor = async (...args) => {
      try {
        return await original(...args);
      } finally {
        window.__saveSettled = true;
      }
    };
  });
  await settings(page, 'templates');
  await page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'fixture'
  }).locator('button').first().click();
  await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await page.locator('#recipe-review').click();
  let release;
  const pending = new Promise(resolve => {
    release = resolve;
  });
  let entered;
  const saving = new Promise(resolve => {
    entered = resolve;
  });
  await page.route('**/api/v1/recipes', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    const response = await route.fetch();
    entered();
    await pending;
    await route.fulfill({
      response
    });
  });
  await page.locator('#recipe-save').click();
  await saving;
  await expect(page.locator('#recipe-name')).toBeDisabled();
  await page.keyboard.press('Escape');
  await page.evaluate(() => openTemplateEditor());
  await page.locator('#sample-file-input').setInputFiles({
    name: 'fresh.json',
    mimeType: 'application/json',
    buffer: Buffer.from('[{"id":"one","text":"Fresh after save"}]')
  });
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Fresh after save');
  release();
  await page.waitForFunction(() => window.__saveSettled === true);
  await expect(page.locator('#template-editor-modal')).toHaveClass(/active/);
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Fresh after save');
  expect(dialogs).toEqual([]);
});
test('recipe save blocks duplicates and restores the draft after a server error', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await settings(page, 'templates');
  await page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'fixture'
  }).locator('button').first().click();
  await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-description').fill('Retry this draft');
  let release;
  const pending = new Promise(resolve => {
    release = resolve;
  });
  let entered;
  const saving = new Promise(resolve => {
    entered = resolve;
  });
  let calls = 0;
  await page.route('**/api/v1/recipes', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    if (++calls === 1) {
      entered();
      await pending;
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({
          success: false,
          error: 'Synthetic save failure'
        })
      });
    } else await route.continue();
  });
  const button = page.locator('#recipe-save');
  await button.click();
  await saving;
  await expect(button).toBeDisabled();
  await expect(page.locator('#recipe-description')).toBeDisabled();
  await page.evaluate(() => saveAndCloseEditor());
  release();
  await expect(button).toBeEnabled();
  expect(calls).toBe(1);
  await expect(page.locator('#template-editor-alert')).toContainText('Synthetic save failure');
  await expect(page.locator('#recipe-description')).toHaveValue('Retry this draft');
  await button.click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect(calls).toBe(2);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=fixture')).json()).template;
  expect(saved.description).toBe('Retry this draft');
});
test('late server file list cannot replace a newer project selection', async ({
  page
}) => {
  await start(page);
  await settings(page, 'templates');
  await page.locator('#settings-templates [onclick="openTemplateEditor()"]').click();
  await expect(page.locator('#editor-project-list')).toContainText('Fixture');
  await page.evaluate(() => {
    const original = window.onEditorProjectChange;
    window.onEditorProjectChange = async (...args) => {
      try {
        return await original(...args);
      } finally {
        window.__fileListSettled = true;
      }
    };
  });
  let release;
  const pending = new Promise(resolve => {
    release = resolve;
  });
  let entered;
  const reading = new Promise(resolve => {
    entered = resolve;
  });
  await page.route('**/api/v1/projects/*/recipe-sources', async route => {
    const response = await route.fetch();
    entered();
    await pending;
    await route.fulfill({
      response
    });
  });
  await page.locator('#editor-project-list').selectOption({
    label: 'Fixture'
  });
  await reading;
  await page.locator('#editor-project-list').selectOption('');
  await expect(page.locator('#editor-file-list')).toBeDisabled();
  await page.evaluate(() => {
    window.__fileListSettled = false;
  });
  release();
  await page.waitForFunction(() => window.__fileListSettled === true);
  await expect(page.locator('#editor-file-list')).toBeDisabled();
  await expect(page.locator('#editor-file-list option')).toHaveCount(1);
});
test('late project list cannot reset the selected project after reopening', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => {
    const original = window.fetchServerProjectsForEditor;
    window.fetchServerProjectsForEditor = async (...args) => {
      try {
        return await original(...args);
      } finally {
        window.__projectListsDone = (window.__projectListsDone || 0) + 1;
      }
    };
  });
  let release;
  const pending = new Promise(resolve => {
    release = resolve;
  });
  let entered;
  const reading = new Promise(resolve => {
    entered = resolve;
  });
  let calls = 0;
  await page.route('**/api/v1/projects?limit=100&offset=*', async route => {
    const response = await route.fetch();
    if (++calls === 1) {
      entered();
      await pending;
    }
    await route.fulfill({
      response
    });
  });
  // Direct host handler avoids the settings popup's independent folder request.
  await page.evaluate(() => openTemplateEditor());
  await reading;
  await page.keyboard.press('Escape');
  await page.evaluate(() => openTemplateEditor());
  await expect(page.locator('#editor-project-list')).toContainText('Fixture');
  await page.locator('#editor-project-list').selectOption({
    label: 'Fixture'
  });
  await expect(page.locator('#editor-file-list')).toBeEnabled();
  release();
  await page.waitForFunction(() => window.__projectListsDone === 2);
  await expect(page.locator('#editor-project-list option:checked')).toHaveText('Fixture');
});
test('changing server source drops old content and preserves a newer download state', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => openTemplateEditor());
  await expect(page.locator('#editor-project-list')).toContainText('Fixture');
  await page.locator('#editor-project-list').selectOption({
    label: 'Fixture'
  });
  await expect(page.locator('#editor-file-list')).toBeEnabled();
  await page.locator('#editor-file-list').selectOption('dialogue.json');
  await page.evaluate(() => {
    const original = window.loadSelectedServerFileInternal;
    window.loadSelectedServerFileInternal = async (...args) => {
      try {
        return await original(...args);
      } finally {
        window.__downloadsDone = (window.__downloadsDone || 0) + 1;
      }
    };
  });
  const releases = [],
    entered = [];
  const waits = [0, 1].map(i => new Promise(resolve => {
    entered[i] = resolve;
  }));
  const pending = [0, 1].map(i => new Promise(resolve => {
    releases[i] = resolve;
  }));
  let calls = 0;
  await page.route('**/api/v1/projects/*/recipe-sources/content?*', async route => {
    const index = calls++;
    const response = await route.fetch();
    entered[index]();
    await pending[index];
    await route.fulfill({
      response
    });
  });
  const button = page.locator('#recipe-load-source');
  const label = await button.textContent();
  await button.click();
  await waits[0];
  await expect(button).toBeDisabled();
  await page.locator('#editor-file-list').selectOption('');
  await expect(button).toBeEnabled();
  await expect(button).toHaveText(label);
  await page.locator('#editor-file-list').selectOption('dialogue.json');
  await button.click();
  await waits[1];
  releases[0]();
  await page.waitForFunction(() => window.__downloadsDone === 1);
  await expect(page.locator('#editor-step-1')).toBeVisible();
  await expect(button).toBeDisabled();
  await page.keyboard.press('Escape');
  await page.evaluate(() => openTemplateEditor());
  await expect(button).toBeEnabled();
  await expect(button).toHaveText(label);
  releases[1]();
  await page.waitForFunction(() => window.__downloadsDone === 2);
  await expect(page.locator('#editor-step-1')).toBeVisible();
  await expect(page.locator('#file-structure-tree')).toBeEmpty();
});
test('JSON recipe uses its canonical collection selector and escaped literal field pointers in preview and save', async ({
  page
}, testInfo) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const sample = JSON.stringify({
    metadata: {
      text: 'Wrong metadata'
    },
    chapters: [{
      lines: {
        first: {
          'dialog.id': 'one',
          'source.text': 'Right source',
          translation: 'Existing target'
        },
        second: {
          'dialog.id': 'two',
          'source.text': 'Second source',
          translation: ''
        }
      }
    }]
  });
  const recipe = {
    name: 'Nested JSON paths',
    schema_version: 2,
    template_type: 'json',
    file_extension: '.json',
    sample_content: sample,
    config: {
  "mapping": {
    "records": [
      "chapters",
      0,
      "lines",
      {
        "each": true
      }
    ],
    "id": {
      "mode": "field",
      "value": {
        "pointer": "/dialog.id"
      }
    },
    "sources": [
      {
        "pointer": "/source.text"
      }
    ],
    "targets": [
      "/translation"
    ]
  }
}
  };
  const seeded = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(seeded, seeded.error).toMatchObject({
    success: true
  });
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  await row.locator('button').first().click();
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Right source');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Right source');
  await (await recipeField(page, '#recipe-json-id-mode')).selectOption('key');
  await (await recipeField(page, '#recipe-records')).fill('["missing",{"each":true}]');
  await (await recipeField(page, '#recipe-records')).blur();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await (await recipeField(page, '#recipe-records')).fill('["chapters",0,"lines",{"each":true}]');
  await (await recipeField(page, '#recipe-records')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Right source');
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name))).json()).template;
  expect(saved.config).toMatchObject({
    ...recipe.config,
    mapping:{...recipe.config.mapping,id:{mode:'key'}}
  });
  const preview = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes/preview', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(data)
  })).json(), saved);
  expect(preview.units[0]).toMatchObject({
    key: 'first',
    source: 'Right source'
  });
  await settings(page, 'templates');
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Right source');
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
  // New samples can select a deep container manually; keys retain the original
  // array index when non-object values precede the actual dialogue.
  await settings(page, 'templates');
  await page.locator('#settings-templates [onclick="openTemplateEditor()"]').click();
  await page.locator('#sample-file-input').setInputFiles({
    name: 'deep.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({
      chapters: [{
        lines: [null, 42, {
          'source.text': 'Array source',
          source: {
            text: 'Wrong nested value'
          }
        }]
      }]
    }))
  });
  await (await recipeField(page, '#recipe-records')).fill('["chapters",0,"lines",{"each":true}]');
  await (await recipeField(page, '#recipe-records')).blur();
  await (await recipeField(page, '#recipe-json-id-mode')).selectOption('key');
  await (await recipeField(page, '#recipe-text_field')).fill('/source.text');
  await expect(page.locator('#preview-dialog')).toHaveText('Array source');
  await (await recipeField(page, '#recipe-text_field')).click();
  await recipePane(page, 'source');
  await page.locator('.tree-node').filter({
    has: page.locator('.node-key').filter({
      hasText: /^source.text$/
    })
  }).click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Array source');
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('json-path-mobile.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-name').fill('Manual nested JSON');
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  await settings(page, 'templates');
  const manual = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'Manual nested JSON'
  });
  await manual.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Array source');
  const arrayRecipe = (await (await page.request.get(origin + '/api/v1/recipes/item?name=Manual%20nested%20JSON')).json()).template;
  const arrayPreview = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes/preview', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(data)
  })).json(), arrayRecipe);
  expect(arrayPreview.units[0]).toMatchObject({
    key: '2',
    source: 'Array source'
  });
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await manual.locator('button').last().click();
  await expect(manual).toHaveCount(0);
});
test('XML recipe preview follows namespaces, nested paths and selected units', async ({
  page
}, testInfo) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const sample = '<r:root xmlns:r="urn:rows" xmlns:s="urn:source" xmlns:o="urn:other"><r:meta>Wrong</r:meta><r:meta>Wrong</r:meta><r:meta>Wrong</r:meta><r:entry id="one"><r:body><o:text>Wrong namespace</o:text><s:text>Hello <s:b>world</s:b>!</s:text><s:plain>Plain source</s:plain></r:body><r:who name="Alice"/></r:entry></r:root>';
  const recipe = {
    name: 'Nested namespaced XML',
    schema_version: 2,
    template_type: 'xml',
    file_extension: '.xml',
    sample_content: sample,
    config: {
      base_unit_xpath: './/u:entry',
      id_source: '@id',
      source_path: 'u:body/v:text',
      namespace_map: {
        u: 'urn:rows',
        v: 'urn:source',
        other: 'urn:other'
      },
      speaker_path: 'u:who',
      target_path: 'u:target',
      write_target: true
    }
  };
  const result = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(result, result.error).toMatchObject({
    success: true
  });
  const preview = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes/preview', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(data)
  })).json(), recipe);
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText(preview.units[0].source);
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Plain source');
  await (await recipeField(page, '#recipe-source_path')).click();
  await recipePane(page, 'source');
  await page.locator('.tree-node').filter({
    has: page.locator('.node-key').filter({
      hasText: '<v:plain>'
    })
  }).click();
  await expect(page.locator('#recipe-source_path')).toHaveValue('u:body/v:plain');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Plain source');
  await (await recipeField(page, '#recipe-namespace_map')).fill('[]');
  await (await recipeField(page, '#recipe-namespace_map')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await (await recipeField(page, '#recipe-namespace_map')).fill('{"u":"urn:wrong","v":"urn:source"}');
  await (await recipeField(page, '#recipe-namespace_map')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await page.locator('#recipe-review').click();
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await (await recipeField(page, '#recipe-namespace_map')).fill(JSON.stringify(recipe.config.namespace_map));
  await (await recipeField(page, '#recipe-namespace_map')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Plain source');
  await (await recipeField(page, '#recipe-base_unit_xpath')).fill('.//u:entry[@id="missing"]');
  await (await recipeField(page, '#recipe-base_unit_xpath')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await (await recipeField(page, '#recipe-base_unit_xpath')).fill('.//u:entry[@id="one"]');
  await (await recipeField(page, '#recipe-base_unit_xpath')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Plain source');
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('xml-mapping-mobile.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name))).json()).template;
  expect(saved.config).toMatchObject({
    ...recipe.config,
    base_unit_xpath: './/u:entry[@id="one"]',
    source_path: 'u:body/v:plain'
  });
  await settings(page, 'templates');
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Plain source');
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('XML preview ignores a delayed mapping response after edits and closing', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const recipe = {
    name: 'Delayed XML',
    schema_version: 2,
    template_type: 'xml',
    file_extension: '.xml',
    sample_content: '<root><entry id="one"><source>Current source</source><old>Old source</old></entry></root>',
    config: {
      base_unit_xpath: './/entry',
      id_source: '@id',
      source_path: 'source'
    }
  };
  const result = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(result.success).toBe(true);
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Current source');
  for (const close of [false, true]) {
    let release;
    const pending = new Promise(resolve => {
      release = resolve;
    });
    let entered;
    const reading = new Promise(resolve => {
      entered = resolve;
    });
    await page.route('**/api/v1/recipes/preview', async route => {
      if (route.request().postDataJSON().config.source_path !== 'old') {
        await route.continue();
        return;
      }
      const response = await route.fetch();
      entered();
      await pending;
      await route.fulfill({
        response
      });
    });
    await (await recipeField(page, '#recipe-source_path')).fill('old');
    await reading;
    await page.evaluate(() => {
      window.__xmlSettled = false;
      void updateMappingPreview().finally(() => {
        window.__xmlSettled = true;
      });
    });
    if (close) {
      await page.keyboard.press('Escape');
      await page.evaluate(() => openTemplateEditor());
    } else {
      await (await recipeField(page, '#recipe-source_path')).fill('source');
      await recipePane(page, 'preview');
      await expect(page.locator('#preview-dialog')).toHaveText('Current source');
    }
    release();
    await page.waitForFunction(() => window.__xmlSettled === true);
    if (close) {
      await expect(page.locator('#editor-step-1')).toBeVisible();
      await expect(page.locator('#file-structure-tree')).toBeEmpty();
    } else {
      await recipePane(page, 'preview');
      await expect(page.locator('#preview-dialog')).toHaveText('Current source');
    }
    await page.unroute('**/api/v1/recipes/preview');
  }
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('JSON preview filters required fields and preserves empty targets through save', async ({
  page
}, testInfo) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const rows = [{
    id: 'skip',
    source: 'Excluded missing field'
  }, {
    id: 'null',
    source: 'Excluded null',
    ready: null
  }, {
    id: 'empty',
    source: '',
    fallback: 'Actual fallback',
    ready: false,
    target: '',
    legacy: ''
  }, {
    id: 'value',
    source: 'Second source',
    ready: 0,
    target: '',
    legacy: 'Existing translation'
  }, {
    id: 'absent',
    source: 'Third source',
    ready: '',
    keep: {
      nested: true
    }
  }];
  const recipe = {
    name: 'JSON required and targets',
    schema_version: 2,
    template_type: 'json',
    file_extension: '.json',
    sample_content: JSON.stringify({
      rows
    }),
    config: {
  "mapping": {
    "records": [
      "rows",
      {
        "each": true
      }
    ],
    "id": {
      "mode": "field",
      "value": {
        "pointer": "/id"
      }
    },
    "sources": [
      {
        "pointer": "/source"
      },
      {
        "pointer": "/fallback"
      }
    ],
    "targets": [
      "/target",
      "/legacy"
    ],
    "required": [
      {
        "pointer": "/ready"
      }
    ]
  }
}
  };
  const seeded = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(seeded.success).toBe(true);
  const preview = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes/preview', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(data)
  })).json(), recipe);
  expect(preview.total).toBe(3);
  expect(preview.units[0]).toMatchObject({
    key: 'empty',
    source: 'Actual fallback'
  });
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText(preview.units[0].source);
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Actual fallback');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'empty');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('/rows/2/target');
  await recipePane(page, 'source');
  await recipeSample(page,1);
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Second source');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveText('Existing translation');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('/rows/3/legacy');
  await recipePane(page, 'source');
  await recipeSample(page,2);
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'missing');
  await (await recipeField(page, '#recipe-required_fields')).fill("[{\"pointer\":\"/missing\"}]");
  await (await recipeField(page, '#recipe-required_fields')).blur();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await page.locator('#recipe-review').click();
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await (await recipeField(page, '#recipe-required_fields')).fill('{}');
  await (await recipeField(page, '#recipe-required_fields')).blur();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await (await recipeField(page, '#recipe-required_fields')).fill("[{\"pointer\":\"/ready\"}]");
  await (await recipeField(page, '#recipe-required_fields')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Actual fallback');
  await recipePane(page, 'preview');
  await page.locator('#preview-target-field').scrollIntoViewIfNeeded();
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('json-required-mobile.png'),
    animations: 'disabled'
  });
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.screenshot({
    path: testInfo.outputPath('json-required-dark-mobile.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name))).json()).template;
  expect(saved.config).toMatchObject({
    mapping:{required:[{pointer:'/ready'}],sources:[{pointer:'/source'},{pointer:'/fallback'}],targets:['/target','/legacy']}
  });
  expect(saved.config).not.toHaveProperty('target_text_field');
  await settings(page, 'templates');
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Actual fallback');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'empty');
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('JSON preview ignores stale success and failure after mapping changes and closing', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const recipe = {
    name: 'Delayed JSON',
    schema_version: 2,
    template_type: 'json',
    file_extension: '.json',
    sample_content: JSON.stringify([{
      id: 'one',
      source: 'Current source',
      old: 'Old source'
    }]),
    config: {
  "mapping": {
    "records": [
      {
        "each": true
      }
    ],
    "id": {
      "mode": "field",
      "value": {
        "pointer": "/id"
      }
    },
    "sources": [
      {
        "pointer": "/source"
      }
    ]
  }
}
  };
  const seeded = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(seeded.success).toBe(true);
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Current source');
  for (const close of [false, true]) {
    let release;
    const pending = new Promise(resolve => {
      release = resolve;
    });
    let entered;
    const reading = new Promise(resolve => {
      entered = resolve;
    });
    await page.route('**/api/v1/recipes/preview', async route => {
      if (route.request().postDataJSON().config.mapping?.sources[0].pointer !== '/old') {
        await route.continue();
        return;
      }
      const response = await route.fetch();
      entered();
      await pending;
      if (close) await route.fulfill({
        response
      });else await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({
          success: false,
          error: 'Stale synthetic failure'
        })
      });
    });
    await (await recipeField(page, '#recipe-text_field')).fill("/old");
    await reading;
    await page.evaluate(() => {
      window.__jsonSettled = false;
      void updateMappingPreview().finally(() => {
        window.__jsonSettled = true;
      });
    });
    if (close) {
      await page.keyboard.press('Escape');
      await page.evaluate(() => openTemplateEditor());
    } else {
      await (await recipeField(page, '#recipe-text_field')).fill("/source");
      await recipePane(page, 'preview');
      await expect(page.locator('#preview-dialog')).toHaveText('Current source');
    }
    release();
    await page.waitForFunction(() => window.__jsonSettled === true);
    if (close) {
      await expect(page.locator('#editor-step-1')).toBeVisible();
      await expect(page.locator('#file-structure-tree')).toBeEmpty();
    } else {
      await recipePane(page, 'preview');
      await expect(page.locator('#preview-dialog')).toHaveText('Current source');
      await expect(page.locator('#template-editor-alert')).toBeEmpty();
    }
    await page.unroute('**/api/v1/recipes/preview');
  }
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('XML target mapping previews write destination and survives save and reopen', async ({
  page
}, testInfo) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const recipe = {
    name: 'XML target mapping',
    schema_version: 2,
    template_type: 'xml',
    file_extension: '.xml',
    sample_content: '<root xmlns="urn:rows"><entry id="one"><source>Hello</source><target/></entry><entry id="two"><source>Other</source><target>Old translation</target></entry></root>',
    config: {
      base_unit_xpath: './/u:entry',
      id_source: '@id',
      source_path: 'u:source',
      namespace_map: {
        u: 'urn:rows',
        t: 'urn:translations'
      },
      target_path: 'u:target',
      write_target: true
    }
  };
  const seeded = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(seeded.success).toBe(true);
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  await row.locator('button').first().click();
  await expect(page.locator('#recipe-write_target')).toBeChecked();
  await expect(page.locator('#recipe-target_path')).toHaveValue('u:target');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'empty');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('u:target');
  await recipePane(page, 'source');
  await recipeSample(page,1);
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveText('Old translation');
  await (await recipeField(page, '#recipe-write_target')).uncheck();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('u:source');
  await (await recipeField(page, '#recipe-write_target')).check();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('u:target');
  await (await recipeField(page, '#recipe-target_path')).fill('u:translations/u:target');
  await (await recipeField(page, '#recipe-target_path')).blur();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await page.locator('#recipe-review').click();
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await (await recipeField(page, '#recipe-target_path')).fill('t:target');
  await (await recipeField(page, '#recipe-target_path')).blur();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('t:target');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'missing');
  await (await recipeField(page, '#recipe-target_path')).scrollIntoViewIfNeeded();
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('xml-target-mobile.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name))).json()).template;
  expect(saved.config).toMatchObject({
    ...recipe.config,
    target_path: 't:target'
  });
  await settings(page, 'templates');
  await row.locator('button').first().click();
  await expect(page.locator('#recipe-write_target')).toBeChecked();
  await expect(page.locator('#recipe-target_path')).toHaveValue('t:target');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'missing');
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('CSV target and row IDs use parser previews and persist editable options', async ({
  page
}, testInfo) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const recipe = {
    name: 'CSV row targets',
    schema_version: 2,
    template_type: 'csv',
    file_extension: '.csv',
    sample_content: 'id;source;target\n;"First; line";\n\n;Second;Old\n;Third',
    config: {
      has_header: true,
      delimiter: ';',
      id_column: 0,
      text_column: 1,
      target_column: 2,
      id_mode: 'row',
      gender_column: null
    }
  };
  const seeded = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(seeded.success).toBe(true);
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  const previewStatus = page.locator('#recipe-preview-status');
  const alert = page.locator('#template-editor-alert');
  // Target edits are debounced and Review can retry a rejected mapping.
  // Match the exact CSV configuration, then wait for the UI to consume it
  // before clicking a panel tab that can move when the alert changes.
  async function csvPreview(mode, target, action, status = 200) {
    const [response] = await Promise.all([
      page.waitForResponse(response => {
        const request = response.request();
        if (response.url() !== origin + '/api/v1/recipes/preview' || request.method() !== 'POST') return false;
        const body = request.postDataJSON();
        return body.template_type === 'csv' && body.sample_content === recipe.sample_content &&
          body.config.id_mode === mode && body.config.target_column === target;
      }),
      action()
    ]);
    expect(response.status()).toBe(status);
    await expect(previewStatus).toHaveAttribute('data-state', status === 200 ? 'ready' : 'error');
    if (status === 200) await expect(alert).toBeEmpty();
    else await expect(alert).not.toBeEmpty();
  }
  await row.locator('button').first().click();
  await expect(page.locator('#recipe-id_mode')).toHaveValue('row');
  await expect(page.locator('#recipe-target_column')).toHaveValue('2');
  await expect(previewStatus).toHaveAttribute('data-state', 'ready');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog-id')).toHaveText('row:1');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('First; line');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'empty');
  await recipePane(page, 'source');
  await recipeSample(page,1);
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog-id')).toHaveText('row:3');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveText('Old');
  await recipePane(page, 'source');
  await recipeSample(page,2);
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog-id')).toHaveText('row:4');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state', 'missing');
  await csvPreview('column', 2, async () => (await recipeField(page, '#recipe-id_mode')).selectOption('column'), 400);
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await csvPreview('column', 2, () => page.locator('#recipe-review').click(), 400);
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await csvPreview('row', 2, async () => (await recipeField(page, '#recipe-id_mode')).selectOption('row'));
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('First; line');
  await csvPreview('row', 5, async () => (await recipeField(page, '#recipe-target_column')).fill('5'));
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('5');
  await csvPreview('row', undefined, async () => (await recipeField(page, '#recipe-target_column')).fill(''));
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('1');
  // A negative column fails local validation before a preview can be sent.
  await (await recipeField(page, '#recipe-target_column')).fill('-1');
  await expect(previewStatus).toHaveAttribute('data-state', 'error');
  await expect(alert).not.toBeEmpty();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('---');
  await csvPreview('row', 5, async () => (await recipeField(page, '#recipe-target_column')).fill('5'));
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target-field')).toHaveText('5');
  await (await recipeField(page, '#recipe-target_column')).scrollIntoViewIfNeeded();
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('csv-target-mobile.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name))).json()).template;
  expect(saved.config).toMatchObject({
    ...recipe.config,
    target_column: 5
  });
  await settings(page, 'templates');
  await row.locator('button').first().click();
  await expect(page.locator('#recipe-target_column')).toHaveValue('5');
  await expect(previewStatus).toHaveAttribute('data-state', 'ready');
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog-id')).toHaveText('row:1');
  await csvPreview('row', undefined, async () => (await recipeField(page, '#recipe-target_column')).fill(''));
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect((await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(recipe.name))).json()).template.config).not.toHaveProperty('target_column');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('CSV preview ignores a delayed target after header changes and closing', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const recipe = {
    name: 'Delayed CSV target',
    schema_version: 2,
    template_type: 'csv',
    file_extension: '.csv',
    sample_content: 'id;source;old;target\none;Hello;Old;Current',
    config: {
      has_header: true,
      delimiter: ';',
      id_column: 0,
      text_column: 1,
      target_column: 3,
      gender_column: null
    }
  };
  const seeded = await page.evaluate(async data => (await scriptNekoApi.raw('/api/v1/recipes', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      recipe: data,
      revision: null,
      operation_id: crypto.randomUUID()
    })
  })).json(), recipe);
  expect(seeded.success).toBe(true);
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: recipe.name
  });
  await row.locator('button').first().click();
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-target')).toHaveText('Current');
  for (const close of [false, true]) {
    let release;
    const pending = new Promise(resolve => {
      release = resolve;
    });
    let entered;
    const reading = new Promise(resolve => {
      entered = resolve;
    });
    await page.route('**/api/v1/recipes/preview', async route => {
      const config = route.request().postDataJSON().config;
      if (config.target_column !== 2 || !config.has_header) {
        await route.continue();
        return;
      }
      const response = await route.fetch();
      entered();
      await pending;
      await route.fulfill({
        response
      });
    });
    await (await recipeField(page, '#recipe-target_column')).fill('2');
    await reading;
    await page.evaluate(() => {
      window.__csvSettled = false;
      void updateMappingPreview().finally(() => {
        window.__csvSettled = true;
      });
    });
    if (close) {
      await page.keyboard.press('Escape');
      await page.evaluate(() => openTemplateEditor());
    } else {
      await (await recipeField(page, '#recipe-has_header')).uncheck();
      await recipePane(page, 'preview');
      await expect(page.locator('#preview-dialog')).toHaveText('source');
    }
    release();
    await page.waitForFunction(() => window.__csvSettled === true);
    if (close) {
      await expect(page.locator('#editor-step-1')).toBeVisible();
      await expect(page.locator('#file-structure-tree')).toBeEmpty();
    } else {
      await recipePane(page, 'preview');
      await expect(page.locator('#preview-dialog')).toHaveText('source');
      await expect(page.locator('#recipe-target_column')).toHaveValue('2');
    }
    await page.unroute('**/api/v1/recipes/preview');
    if (!close) {
      await (await recipeField(page, '#recipe-target_column')).fill('3');
      await (await recipeField(page, '#recipe-has_header')).check();
      await recipePane(page, 'preview');
      await expect(page.locator('#preview-target')).toHaveText('Current');
    }
  }
  await page.keyboard.press('Escape');
  await settings(page, 'templates');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('global role changes keep assigned graphics roles when the last text role is removed', async ({page}) => {
  await start(page);
  const {account, project} = await page.evaluate(async () => ({
    account: await scriptNekoApi.request('/api/v1/users', {json:{
      username: 'graphics-member-' + Date.now(), password: 'synthetic-password-123', role: 'translator'
    }}),
    project: (await listAccessProjects()).find(p => p.folder === 'Fixture')
  }));
  const endpoint = '/api/v1/projects/' + project.id + '/members/' + account.id + '/roles';
  const graphics = ['graphics_ai', 'graphics_editor', 'graphics_reviewer'];
  await page.evaluate(({endpoint, graphics}) => scriptNekoApi.request(endpoint, {
    method: 'PUT', json: {roles: graphics}
  }), {endpoint, graphics});
  await settings(page, 'users');
  const row = page.locator('[data-account-id="' + account.id + '"]');
  await row.locator('select').selectOption(project.id);
  for (const role of graphics) await expect(row.locator('[data-role="' + role + '"]')).toBeChecked();
  const translator = row.locator('[data-role=translator]');
  const saved = async () => (await (await page.request.get(origin + endpoint)).json()).roles.slice().sort();
  await translator.check();
  await expect.poll(saved).toEqual([...graphics, 'translator']);
  await expect(translator).toBeEnabled();
  await translator.uncheck();
  await expect.poll(saved).toEqual(graphics);
  await expect(translator).toBeEnabled();
  await fits(row);
});
test('account project selection compares IDs through folder collisions and changed labels', async ({
  page
}) => {
  await start(page);
  const first = 'a'.repeat(32),
    second = 'b'.repeat(32);
  let renamed = false,
    saved;
  await page.route('**/api/v1/users?*', r => r.fulfill({
    json: {
      items: [{
        id: 2,
        username: 'ID account',
        role: 'translator',
        is_active: true,
        projects: [first, second],
        project_roles: {
          [first]: ['editor'],
          [second]: ['proofreader']
        }
      }],
      total: 1,
      limit: 100,
      offset: 0
    }
  }));
  await page.route('**/api/v1/projects?*', r => r.fulfill({
    json: {
      items: [{
        id: first,
        folder: renamed ? 'Moved' : 'Original',
        name: renamed ? 'Changed label' : 'First project',
        status: 'active'
      }, {
        id: second,
        folder: first,
        name: 'ID-shaped folder',
        status: 'active'
      }],
      total: 2,
      limit: 100,
      offset: 0
    }
  }));
  await settings(page, 'users');
  const row = page.locator('[data-account-id="2"]'),
    select = row.locator('select');
  await select.selectOption(first);
  await expect(row.locator('[data-role=editor]')).toBeChecked();
  await expect(row.locator('[data-role=proofreader]')).not.toBeChecked();
  renamed = true;
  await page.evaluate(() => loadUsersTab());
  await expect(select).toHaveValue(first);
  await expect(select.locator('option:checked')).toHaveText('Changed label');
  await expect(row.locator('[data-role=editor]')).toBeChecked();
  await select.selectOption(second);
  await expect(row.locator('[data-role=proofreader]')).toBeChecked();
  await expect(row.locator('[data-role=editor]')).not.toBeChecked();
  await page.route('**/api/v1/projects/*/members/*/roles', r => {
    saved = {
      url: r.request().url(),
      body: r.request().postDataJSON()
    };
    return r.fulfill({
      json: {
        roles: ['editor', 'proofreader']
      }
    });
  });
  await row.locator('[data-role=editor]').check();
  await expect(row.locator('[data-role=editor]')).toBeEnabled();
  expect(saved).toEqual({
    url: origin + `/api/v1/projects/${second}/members/2/roles`,
    body: {
      roles: ['editor', 'proofreader']
    }
  });
});
test('project roles use versioned IDs beyond the first page and ignore an older list response', async ({
  page
}) => {
  await start(page);
  let release,
    held = false;
  const requests = [];
  await page.route('**/api/v1/projects?*', r => {
    const offset = Number(new URL(r.request().url()).searchParams.get('offset'));
    requests.push(offset);
    const items = offset === 0 ? Array.from({
      length: 100
    }, (_, i) => ({
      id: String(i).padStart(32, '0'),
      folder: 'Paged' + i,
      name: 'Paged ' + i,
      status: 'active'
    })) : [{
      id: 'a'.repeat(32),
      folder: 'LastPaged',
      name: 'Last paged project',
      status: 'active'
    }];
    return r.fulfill({
      json: {
        items,
        total: 101,
        limit: 100,
        offset
      }
    });
  });
  await settings(page, 'users');
  const row = page.locator('.user-row-card').filter({
    hasText: 'fixture-member'
  });
  const projectId = 'a'.repeat(32);
  await expect(row.locator(`option[value="${projectId}"]`)).toHaveText('Last paged project');
  expect([...new Set(requests)]).toEqual([0, 100]);
  await row.locator('select').selectOption(projectId);
  let saved;
  await page.route('**/api/v1/projects/*/members/*/roles', r => {
    saved = {
      url: r.request().url(),
      method: r.request().method(),
      body: r.request().postDataJSON()
    };
    return r.fulfill({
      json: {
        roles: ['editor']
      }
    });
  });
  await row.locator('[data-role=editor]').check();
  await expect(row.locator('[data-role=editor]')).toBeEnabled();
  expect(saved).toEqual({
    url: origin + '/api/v1/projects/' + 'a'.repeat(32) + '/members/2/roles',
    method: 'PUT',
    body: {
      roles: ['editor']
    }
  });
  try {
    await page.route('**/api/v1/projects?*', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        json: {
          items: [],
          total: 0,
          limit: 100,
          offset: 0
        }
      });
    }, {
      times: 1
    });
    await page.evaluate(() => {
      window.olderUsers = loadUsersTab();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => loadUsersTab());
    await expect(row.locator(`option[value="${projectId}"]`)).toHaveCount(1);
    release();
    await page.evaluate(() => window.olderUsers);
    await expect(row.locator(`option[value="${projectId}"]`)).toHaveCount(1);
  } finally {
    release?.();
  }
});
for (const width of [390, 1280]) for (const surface of ['dashboard', 'translator']) test(`account keyboard: create retry, activation and focus at ${width} ${surface}`, async ({
  page
}) => {
  await start(page, width);
  await handleDialogs(page, d => d.accept());
  if (surface === 'translator') await page.goto(origin + '/translator/Fixture/');
  const launcher = surface === 'translator' ? page.locator('[onclick="openSettings()"]').first() : page.locator('.v3-nav [data-v3-tab="settings"]');
  if (surface === 'translator') {
    await launcher.focus();
    await page.keyboard.press('Enter');
  } else {
    await projectTab(page, 'settings', {keyboard: true});
  }
  const chooser = page.locator('#global-settings-section');
  if (await chooser.isVisible()) {
    await chooser.focus();
    await page.keyboard.press('Home');
    const index = await chooser.locator('option').evaluateAll(options => options.findIndex(option => option.value === 'users'));
    for (let step = 0; step < index; step++) await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Enter');
    await expect(chooser).toHaveValue('users');
  } else {
    await page.locator('#settings-modal [data-global-settings-tab="users"]').focus();
    await page.keyboard.press('Enter');
  }
  await expect(page.locator('#settings-users')).toBeVisible();
  const host = page.locator('#settings-users');
  const form = host.locator('form:has([name=username])'),
    submit = form.locator('[type=submit]');
  await form.locator('[name=username]').fill(`Keyboard ${width} ${surface} ${Date.now()}`);
  const name = await form.locator('[name=username]').inputValue();
  await form.locator('[name=password]').fill('fixture-password-123');
  await page.route('**/api/v1/users', r => r.fulfill({
    status: 503,
    json: {
      error: 'Temporary create failure'
    }
  }), {
    times: 1
  });
  await submit.focus();
  await page.keyboard.press('Enter');
  await expect(submit).toBeEnabled();
  await expect(submit).toBeFocused();
  await expect(form.locator('[name=username]')).toHaveValue(name);
  await page.keyboard.press('Enter');
  const row = host.locator('.user-row-card').filter({
    hasText: name
  });
  await expect(row).toBeVisible();
  await expect(submit).toBeFocused();
  const deactivate = row.getByRole('button', {
    name: 'Deactivate',
    exact: true
  });
  await deactivate.focus();
  await page.keyboard.press('Space');
  const activate = row.getByRole('button', {
    name: 'Activate',
    exact: true
  });
  await expect(activate).toBeVisible();
  await expect(activate).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(deactivate).toBeFocused();
  if (surface === 'dashboard') {
    const select = row.locator('select');
    const [projectId] = await select.selectOption({
      label: 'Fixture'
    });
    const role = row.locator('[data-role=editor]');
    await role.focus();
    await page.route('**/api/v1/projects/*/members/*/roles', r => r.fulfill({
      status: 503,
      json: {
        error: 'Temporary role failure'
      }
    }), {
      times: 1
    });
    await page.keyboard.press('Space');
    await expect(role).toBeEnabled();
    await expect(role).not.toBeChecked();
    await expect(role).toBeFocused();
    await page.keyboard.press('Space');
    await expect(role).toBeChecked();
    await expect(role).toBeEnabled();
    await expect(role).toBeFocused();
    await page.evaluate(() => loadUsersTab());
    await expect(select).toHaveValue(projectId);
    await expect(role).toBeFocused();
  }
  await page.keyboard.press('Escape');
  if (surface === 'translator') {
    await expect(page.locator('#settings-modal')).toBeHidden();
    await expect(launcher).toBeFocused();
  } else {
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
    await expect(page.locator('#settings-modal')).toBeVisible();
    await expect(deactivate).toBeVisible();
    await page.locator('#settings-modal [data-v3-tab="projects"]').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'projects');
    await expect(page.locator('#settings-modal')).toBeHidden();
    await expect(page.locator('.v3-page-heading h1')).toBeFocused();
  }
});
test('account keyboard: delayed role receipt survives refresh and does not steal a moved focus', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await settings(page, 'users');
  const row = page.locator('#users-tab-list .user-row-card').filter({
    hasText: 'fixture-member'
  });
  const [projectId] = await row.locator('select').selectOption({
    label: 'Fixture'
  });
  const role = row.locator('[data-role=proofreader]');
  let release;
  try {
    for (const move of [false, true]) {
      let held = false;
      await page.route('**/api/v1/projects/*/members/*/roles', async route => {
        const response = await route.fetch();
        held = true;
        await new Promise(resolve => release = resolve);
        await route.fulfill({
          response
        });
      }, {
        times: 1
      });
      await role.focus();
      await page.keyboard.press('Space');
      await expect.poll(() => held).toBe(true);
      await page.evaluate(() => loadUsersTab());
      await expect(row.locator('select')).toHaveValue(projectId);
      const name = page.locator('#settings-users [name=username]');
      if (move) {
        await name.focus();
        await name.fill('Unsubmitted new account');
      }
      release();
      await expect(role).toBeEnabled();
      await expect(move ? name : role).toBeFocused();
    }
  } finally {
    release?.();
  }
});
for (const width of [390, 1280]) test(`membership keyboard: grant retry and refresh retain action at ${width}`, async ({
  page
}) => {
  await start(page, width);
  await handleDialogs(page, d => d.accept());
  const folder = 'KeyboardAccess' + width + '-' + Date.now();
  const project = await page.evaluate(folder => scriptNekoApi.request('/api/v1/projects', {
    json: {
      folder,
      name: folder
    }
  }), folder);
  await page.evaluate(folder => openProjectAccess(folder), folder);
  const row = page.locator('#access-user-list .user-row-card').filter({
    hasText: 'fixture-member'
  });
  const grant = row.getByRole('button', {
    name: 'Grant',
    exact: true
  });
  await expect(grant).toBeVisible();
  await page.route(`**/api/v1/projects/${project.id}/members/2`, r => r.fulfill({
    status: 503,
    json: {
      error: 'Temporary grant failure'
    }
  }), {
    times: 1
  });
  await grant.focus();
  await page.keyboard.press('Space');
  await expect(grant).toBeEnabled();
  await expect(grant).toBeFocused();
  await page.keyboard.press('Enter');
  const revoke = row.getByRole('button', {
    name: 'Revoke',
    exact: true
  });
  await expect(revoke).toBeVisible();
  await expect(revoke).toBeFocused();
  await page.keyboard.press('Space');
  await expect(grant).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.locator('#project-access-modal')).not.toHaveClass(/active/);
});
test('account creation preserves a failed form and blocks duplicate submission through the new API', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await settings(page, 'users');
  const form = page.locator('#settings-users form:has([name=username])');
  let release,
    held = false,
    posts = 0;
  try {
    await form.locator('[name=username]').fill('Retry <account>');
    await form.locator('[name=password]').fill('fixture-password-123');
    await page.route('**/api/v1/users', async r => {
      posts++;
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          success: false,
          error: 'Synthetic create failure'
        }
      });
    }, {
      times: 1
    });
    await form.locator('[type=submit]').click();
    await expect.poll(() => held).toBe(true);
    await form.dispatchEvent('submit');
    expect(posts).toBe(1);
    await expect(form.locator('[name=username]')).toBeDisabled();
    release();
    await expect(form.locator('[type=submit]')).toBeEnabled();
    await expect(form.locator('[name=username]')).toHaveValue('Retry <account>');
    await expect(form.locator('[name=password]')).toHaveValue('fixture-password-123');
    await form.locator('[type=submit]').click();
    const row = page.locator('.user-row-card').filter({
      hasText: 'Retry <account>'
    });
    await expect(row).toBeVisible();
    await expect(row.locator('account')).toHaveCount(0);
    await expect(form.locator('[name=username]')).toHaveValue('');
    await row.getByRole('button', {
      name: 'Deactivate',
      exact: true
    }).click();
    const inactive = await page.evaluate(() => I18N.t('users.inactive'));
    await expect(row.getByText(inactive, {exact: true})).toBeVisible();
    await row.getByRole('button', {
      name: 'Activate',
      exact: true
    }).click();
    await expect(row.getByText(inactive, {exact: true})).toHaveCount(0);
    await expect(row.locator('.sn-settings-badge-active')).toBeVisible();
  } finally {
    release?.();
  }
});
test('global account screen creates accounts and resets passwords using the current endpoints', async ({
  page
}) => {
  const name = 'Dialog account ' + Date.now();
  await start(page);
  await settings(page,'users');
  const form = page.locator('#settings-users form:has([name=username])');
  await form.locator('[name=username]').fill(name);
  await form.locator('[name=password]').fill('initial-password');
  await form.locator('[type=submit]').click();
  const row = page.locator('#users-tab-list .user-row-card').filter({
    hasText: name
  });
  await expect(row).toBeVisible();
  const reset = page.waitForResponse(r => r.url().includes('/api/v1/users/') && r.url().endsWith('/password'));
  await row.getByRole('button', {
    name: 'Reset password',
    exact: true
  }).click();
  await expect(page.locator('#user-password-dialog')).toBeVisible();
  await page.locator('#user-password-value').fill('changed-password');
  await page.locator('#user-password-form button[type=submit]').click();
  expect((await reset).status()).toBe(200);
  await expect(page.locator('#user-password-status')).toContainText('Password updated');
  await expect(page.locator('#user-password-value')).toHaveValue('');
  await page.locator('#user-password-dialog .modal-close').click();
  await row.getByRole('button', {
    name: 'Deactivate',
    exact: true
  }).click();
  await expect(row.locator('[data-account-action=activation]')).toHaveText('Activate');
  await row.getByRole('button', {
    name: 'Activate',
    exact: true
  }).click();
  await expect(row.locator('[data-account-action=activation]')).toHaveText('Deactivate');
});
test('account lists load all pages and keep literal fetch errors', async ({
  page
}) => {
  await start(page);
  const offsets = [];
  const user = id => ({
    id,
    username: 'Page user ' + id,
    role: 'translator',
    is_active: true,
    projects: [],
    project_roles: {}
  });
  await page.route('**/api/v1/users?*', r => {
    const offset = Number(new URL(r.request().url()).searchParams.get('offset'));
    offsets.push(offset);
    return r.fulfill({
      json: {
        items: offset === 0 ? Array.from({
          length: 100
        }, (_, i) => user(i + 1)) : [user(101)],
        total: 101,
        limit: 100,
        offset
      }
    });
  });
  await settings(page, 'users');
  await expect(page.locator('.user-row-card')).toHaveCount(101);
  // The module-access catalog and role list both paginate the public account API.
  expect([...new Set(offsets)].sort((one,two)=>one-two)).toEqual([0, 100]);
  const failedAccountPages = r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Failure <literal>'
    }
  });
  await page.route('**/api/v1/users?*', failedAccountPages);
  await page.evaluate(() => loadUsersTab());
  await expect(page.locator('#users-tab-list')).toHaveText('Failure <literal>');
  await expect(page.locator('#users-tab-list literal')).toHaveCount(0);
  await page.unroute('**/api/v1/users?*', failedAccountPages);
  await page.evaluate(() => loadUsersTab());
  await expect(page.locator('.user-row-card')).toHaveCount(101);
});
test('project access uses versioned IDs, handles failed and duplicate grants, and revokes a real member', async ({
  page,
  browser
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  const folder = "Access ' project";
  const project = await page.evaluate(folder => scriptNekoApi.request('/api/v1/projects', {
    json: {
      folder,
      name: 'Access acceptance'
    }
  }), folder);
  const member = await browser.newPage();
  let release,
    held = false,
    writes = 0;
  try {
    await member.goto(origin + '/__fixture_relay_login');
    expect((await member.request.get(origin + '/api/v1/projects/' + project.id)).status()).toBe(404);
    await page.evaluate(folder => openProjectAccess(folder), folder);
    const row = page.locator('#access-user-list .user-row-card').filter({
      hasText: 'fixture-member'
    });
    await page.route(`**/api/v1/projects/${project.id}/members/2`, async r => {
      writes++;
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          success: false,
          error: 'Synthetic grant failure'
        }
      });
    }, {
      times: 1
    });
    await row.getByRole('button', {
      name: 'Grant',
      exact: true
    }).click();
    await expect.poll(() => held).toBe(true);
    await page.evaluate(folder => toggleProjectAccess(folder, 2, false), folder);
    expect(writes).toBe(1);
    await expect(row.locator('button')).toBeDisabled();
    release();
    await expect(row.getByRole('button', {
      name: 'Grant',
      exact: true
    })).toBeEnabled();
    await row.getByRole('button', {
      name: 'Grant',
      exact: true
    }).click();
    await expect(row.getByRole('button', {
      name: 'Revoke',
      exact: true
    })).toBeEnabled();
    expect((await member.request.get(origin + '/api/v1/projects/' + project.id)).status()).toBe(200);
    held = false;
    await page.route(`**/api/v1/projects/${project.id}/members/2`, async r => {
      const response = await r.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await row.getByRole('button', {
      name: 'Revoke',
      exact: true
    }).click();
    await expect.poll(() => held).toBe(true);
    await page.evaluate(folder => {
      closeProjectAccess();
      return openProjectAccess(folder);
    }, folder);
    await expect(row.locator('button')).toBeDisabled();
    release();
    await expect(row.getByRole('button', {
      name: 'Grant',
      exact: true
    })).toBeEnabled();
    expect((await member.request.get(origin + '/api/v1/projects/' + project.id)).status()).toBe(404);
  } finally {
    release?.();
    await member.context().close();
  }
});
test('project access ignores a delayed list after switching or closing the modal', async ({
  page
}) => {
  await start(page);
  const projects = await page.evaluate(async () => {
    const result = [];
    for (const folder of ['AccessLateA-' + Date.now(), 'AccessLateB-' + Date.now()]) result.push(await scriptNekoApi.request('/api/v1/projects', {
      json: {
        folder,
        name: folder
      }
    }));
    return result;
  });
  let release, held;
  try {
    for (const close of [false, true]) {
      held = false;
      await page.route(`**/api/v1/projects/${projects[0].id}/members`, async r => {
        held = true;
        await new Promise(resolve => release = resolve);
        await r.fulfill({
          json: {
            items: [{
              id: 2,
              username: 'fixture-member',
              role: 'translator'
            }]
          }
        });
      }, {
        times: 1
      });
      await page.evaluate(folder => {
        window.accessPending = openProjectAccess(folder);
      }, projects[0].folder);
      await expect.poll(() => held).toBe(true);
      if (close) await page.evaluate(() => closeProjectAccess());else await page.evaluate(folder => openProjectAccess(folder), projects[1].folder);
      release();
      await page.evaluate(() => window.accessPending);
      if (close) await expect(page.locator('#project-access-modal')).not.toHaveClass(/active/);else {
        await expect(page.locator('#access-project-name')).toHaveText(projects[1].folder);
        await expect(page.locator('#access-user-list .user-row-card').filter({
          hasText: 'fixture-member'
        }).getByRole('button', {
          name: 'Grant',
          exact: true
        })).toBeEnabled();
      }
    }
  } finally {
    release?.();
  }
});
test('project access paginates projects and accounts and retries literal read errors', async ({
  page
}) => {
  await start(page);
  const offsets = {
    projects: [],
    users: []
  };
  const id = 'b'.repeat(32);
  let granted = false,
    saved;
  await page.route('**/api/v1/projects?*', r => {
    const offset = Number(new URL(r.request().url()).searchParams.get('offset'));
    offsets.projects.push(offset);
    return r.fulfill({
      json: {
        items: offset === 0 ? Array.from({
          length: 100
        }, (_, i) => ({
          id: String(i).padStart(32, '0'),
          folder: 'Other' + i
        })) : [{
          id,
          folder: 'AccessLast'
        }],
        total: 101
      }
    });
  });
  await page.route('**/api/v1/users?*', r => {
    const offset = Number(new URL(r.request().url()).searchParams.get('offset'));
    offsets.users.push(offset);
    const user = i => ({
      id: i,
      username: i === 101 ? 'Last <literal>' : 'User ' + i,
      role: 'translator',
      is_active: true
    });
    return r.fulfill({
      json: {
        items: offset === 0 ? Array.from({
          length: 100
        }, (_, i) => user(i + 1)) : [user(101)],
        total: 101
      }
    });
  });
  await page.route(`**/api/v1/projects/${id}/members`, r => r.fulfill({
    json: {
      items: granted ? [{
        id: 101
      }] : []
    }
  }));
  await page.route(`**/api/v1/projects/${id}/members`, r => r.fulfill({
    status: 503,
    json: {
      error: 'Unavailable <literal>'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => openProjectAccess('AccessLast'));
  await expect(page.locator('#access-user-list')).toContainText('Unavailable <literal>');
  await expect(page.locator('#access-user-list literal')).toHaveCount(0);
  await page.locator('#access-user-list').getByRole('button', {
    name: 'Retry'
  }).click();
  await expect(page.locator('#access-user-list .user-row-card')).toHaveCount(101);
  expect(offsets.projects).toEqual([0, 100, 0, 100]);
  expect(offsets.users).toEqual([0, 100, 0, 100]);
  await page.route(`**/api/v1/projects/${id}/members/101`, r => {
    saved = r.request().method();
    granted = true;
    return r.fulfill({
      status: 204,
      body: ''
    });
  });
  const row = page.locator('#access-user-list .user-row-card').filter({
    hasText: 'Last <literal>'
  });
  await row.getByRole('button', {
    name: 'Grant',
    exact: true
  }).click();
  await expect(row.getByRole('button', {
    name: 'Revoke',
    exact: true
  })).toBeEnabled();
  expect(saved).toBe('PUT');
  await expect(row.locator('literal')).toHaveCount(0);
});
test('wizard retries a lost upload response with the same identity and blocks duplicate writes', async ({
  page
}) => {
  await page.addInitScript(() => {
    const transport = window.fetch.bind(window);
    let calls = 0, release;
    const statuses = [];
    window.fetch = async (input, init) => {
      const request = input instanceof Request ? input : null;
      const url = new URL(request ? request.url : input, location.href);
      const method = (init?.method || request?.method || 'GET').toUpperCase();
      if (url.pathname !== '/api/v1/projects/imports' || method !== 'POST') return transport(input, init);
      const attempt = ++calls;
      // The browser sends its original FormData. Lose only the first committed
      // response; proxying multipart through route.fetch corrupts it in WebKit.
      const response = await transport(input, init);
      statuses.push(response.status);
      if (attempt === 1) {
        await new Promise(resolve => release = resolve);
        throw new TypeError('Synthetic response loss after commit');
      }
      return response;
    };
    window.__wizardUploadLoss = Object.freeze({
      calls: () => calls,
      statuses: () => statuses.slice(),
      release: () => release?.()
    });
  });
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.evaluate(() => openNewProjectModal());
  await page.locator('#np-name').fill('Wizard retry');
  await selectWizardArchive(page, origin, zip);
  try {
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    await expect.poll(() => page.evaluate(() => __wizardUploadLoss.statuses().length)).toBe(1);
    expect(await page.evaluate(() => __wizardUploadLoss.statuses())).toEqual([201]);
    await page.evaluate(() => wizardNext());
    expect(await page.evaluate(() => __wizardUploadLoss.calls())).toBe(1);
    const token = await page.evaluate(() => createWizardDraftStore().read().uploadId);
    expect(token).toMatch(/^[a-f0-9]{32}$/);
    await page.evaluate(() => __wizardUploadLoss.release());
    await expect(page.locator('#np-btn-next')).toBeEnabled();
    await submitWizardArchive(page, origin, 200);
    expect(await page.evaluate(() => __wizardUploadLoss.statuses())).toEqual([201, 200]);
    expect(await page.evaluate(() => __wizardUploadLoss.calls())).toBe(2);
    const draft = await page.evaluate(() => createWizardDraftStore().read());
    expect(draft.uploadId).toBe(token);
    expect(draft.projectId).toBeTruthy();
    const projects = (await (await page.request.get(origin + '/api/v1/projects?limit=100')).json()).items;
    expect(projects.filter(p => p.id === draft.projectId)).toHaveLength(1);
    expect(projects.find(p => p.id === draft.projectId)).toMatchObject({name:'Wizard retry',folder:draft.folder});
    await page.evaluate(() => closeNewProjectWizard());
    await page.reload();
    await page.waitForFunction(() => window.__projectsCache);
    await page.evaluate(() => openNewProjectModal(true));
    await expect(page.locator('#np-step-2')).toBeVisible();
    await page.locator('#np-btn-back').click();
    await expect(page.locator('#np-step-10')).toBeVisible();
    // The inline scan replaces its progress panel and moves the footer.
    // The project name is already disabled before the scan has settled.
    await page.waitForFunction(() => {
      const library = document.getElementById('np-game-library');
      return library?.dataset.inline !== 'true' || library.hidden ||
        !!document.getElementById('np-library-count')?.textContent.trim();
    });
    await expect(page.locator('#np-name')).toBeDisabled();
    expect(await page.evaluate(() => createWizardDraftStore().read().folder)).toBe(draft.folder);
    const [resumed] = await Promise.all([
      page.waitForResponse(r => r.request().method() === 'GET' && r.url() === origin + '/api/v1/projects/' + draft.projectId),
      page.locator('#np-btn-next').click()
    ]);
    expect(resumed.status()).toBe(200);
    await continueWizardCollections(page);
    await expect(page.locator('#np-step-2')).toBeVisible();
    expect(await page.evaluate(() => __wizardUploadLoss.calls())).toBe(0);
  } finally {
    await page.evaluate(() => __wizardUploadLoss.release()).catch(() => {});
  }
});
test('wizard historical recovery is explicit and strips unverified project and command identity', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  let imports = 0;
  await page.route('**/api/v1/projects/imports', route => {
    imports++;
    return route.continue();
  });
  const legacy = JSON.stringify({
    name: 'Recovered text',
    folder: 'DoNotGuess',
    wizFolder: 'Fixture',
    projectId: 'a'.repeat(32),
    uploadId: 'b'.repeat(32),
    configurationRevision: 'old',
    step: 6,
    prompt: 'Recovered prompt',
    template: 'fixture',
    files: ['dialogue.json']
  });
  await page.evaluate(raw => localStorage.setItem('gtr_wizard_draft', raw), legacy);
  await page.evaluate(() => openNewProjectModal());
  await expect(page.locator('#np-name')).toHaveValue('');
  await expect(page.locator('#np-recover-draft')).toBeVisible();
  await page.locator('#np-recover-draft').click();
  await expect(page.locator('#np-name')).toHaveValue('Recovered text');
  const draft = await page.evaluate(() => createWizardDraftStore().read());
  expect(draft).toMatchObject({
    stage: 'start',
    projectId: '',
    uploadId: '',
    configurationRevision: '',
    files: [],
    prompt: 'Recovered prompt',
    mode: 'manual',
    access: 'private',
    members: []
  });
  expect(await page.evaluate(() => localStorage.getItem('gtr_wizard_draft'))).toBe(legacy);
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);
  expect(imports).toBe(0);
});
test('wizard refuses to upload without durable command storage', async ({
  page
}) => {
  await start(page);
  const messages = [];
  await handleDialogs(page, d => {
    messages.push(d.message());
    return d.accept();
  });
  await page.evaluate(() => openNewProjectModal());
  await page.locator('#np-name').fill('Storage failure');
  await selectWizardArchive(page, origin, zip);
  let imports = 0;
  await page.route('**/api/v1/projects/imports', r => {
    imports++;
    return r.continue();
  });
  // Finish ZIP detection and its draft save before failing the upload-intent write.
  await expect(page.locator('#np-zip-filename')).toHaveClass(/selected/);
  await expect(page.locator('#np-btn-next')).toBeEnabled();
  await page.evaluate(() => {
    window.originalStorageSet = Storage.prototype.setItem;
    Storage.prototype.setItem = function (k, v) {
      if (k.startsWith('scriptneko:wizard:')) throw new DOMException('Full', 'QuotaExceededError');
      return originalStorageSet.call(this, k, v);
    };
  });
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);
  await expect(page.locator('#np-btn-next')).toBeEnabled();
  expect(imports).toBe(0);
  const feedback = page.locator('#np-feedback[role="alert"]');
  await expect(feedback).toBeVisible();
  await expect(feedback).toHaveText('Cannot save the draft in this browser. Free storage or allow site storage, then retry.');
  expect(messages).toEqual([]);
  expect(await page.evaluate(() => createWizardDraftStore().read())).toMatchObject({stage:'files',uploadIntent:null,projectId:''});
  await page.evaluate(() => {
    Storage.prototype.setItem = originalStorageSet;
  });
  await submitWizardArchive(page, origin);
  expect(imports).toBe(1);
});
test('wizard account and installation switches cannot replay another scope on the same origin', async ({
  page
}) => {
  await start(page);
  const original = await page.evaluate(async () => {
    const owner = ScriptNekoBrowserScope.account(document),
      store = createWizardDraftStore();
    store.read();
    await store.write({
      ...ScriptNekoWizardDrafts.empty(),
      name: 'Private draft',
      uploadId: 'a'.repeat(32)
    });
    return owner;
  });
  for (const [selector, value] of [['scriptneko-user-id', '999'], ['scriptneko-installation-id', 'different-installation']]) {
    await page.evaluate(({
      selector,
      value
    }) => document.querySelector(`meta[name="${selector}"]`).content = value, {
      selector,
      value
    });
    await page.evaluate(() => openNewProjectModal(true));
    await expect(page.locator('#np-name')).toHaveValue('');
    expect(await page.evaluate(() => wizardUploadId)).toBe('');
    await page.evaluate(() => closeNewProjectWizard());
    await page.evaluate(([installation, user]) => {
      document.querySelector('meta[name="scriptneko-user-id"]').content = user;
      document.querySelector('meta[name="scriptneko-installation-id"]').content = installation;
    }, original);
  }
  await page.evaluate(() => openNewProjectModal(true));
  await expect(page.locator('#np-name')).toHaveValue('Private draft');
  expect(await page.evaluate(() => wizardUploadId)).toBe('a'.repeat(32));
});
test('wizard writes use an exclusive browser lock and a second tab cannot replace the first draft', async ({
  page,
  context
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.evaluate(() => openNewProjectModal());
  const other = await context.newPage();
  await handleDialogs(other, d => d.accept());
  try {
    await other.goto(origin + '/');
    await other.waitForFunction(() => window.__projectsCache);
    await other.evaluate(() => openNewProjectModal());
    await page.locator('#np-name').fill('First tab');
    await other.locator('#np-name').fill('Second tab');
    await page.evaluate(() => closeNewProjectWizard());
    await other.evaluate(() => closeNewProjectWizard());
    await expect(other.locator('#new-project-wizard')).toHaveClass(/active/);
    expect((await other.evaluate(() => createWizardDraftStore().read())).name).toBe('First tab');
  } finally {
    await other.close();
  }
});
test('wizard keeps failed configuration in draft and finalizes only after saving literal fields', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.locator('.btn-new-project[onclick="openNewProjectModal()"]').click();
  await page.locator('#np-mode-ai').check();
  await page.locator('#np-name').fill('Wizard save failure');
  await selectWizardArchive(page, origin, zip);
  await submitWizardArchive(page, origin);
  await page.locator('#np-template input[value="fixture"]').check();
  const literal = '\"/><img src=x onerror=alert(1)>';
  await seedWizardContext(page,{glossary:[{term:literal,trans:literal}],characters:[{name:literal,gender:'F',desc:literal,aliases:[],speakers:[],external_refs:[]}]});
  await expect(page.locator('#np-chars-table,#np-glossary-table')).toHaveCount(0);
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-6')).toBeVisible();await page.locator('#np-prompt').fill('Literal instructions '+literal);
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-3')).toBeVisible();
  await page.locator('#np-engine').selectOption('deepseek');
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-5')).toBeVisible();
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
  let finalizations = 0;
  await page.route('**/api/v1/projects/*/finalize', r => {
    finalizations++;
    return r.continue();
  });
  await page.route('**/api/v1/projects/*/configuration', r => r.request().method() === 'PATCH' ? r.fulfill({
    status: 503,
    json: {
      error: 'Retry configuration'
    }
  }) : r.continue());
  await page.locator('#np-btn-finish').click();
  await expect(page.locator('#np-btn-finish')).toBeEnabled();
  expect(finalizations).toBe(0);
  await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
  const draft = await page.evaluate(() => createWizardDraftStore().read());
  expect(draft.glossary[0].term).toBe(literal);
  expect((await (await page.request.get(origin + '/api/v1/projects/' + draft.projectId)).json()).status).toBe('draft');
  await page.unroute('**/api/v1/projects/*/configuration');
  await page.locator('#np-btn-finish').click();
  await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
  expect(finalizations).toBe(1);
  const saved = await page.evaluate(id => readProjectConfiguration(id), draft.projectId);
  expect(saved.glossary[0]).toEqual({
    term: literal,
    trans: literal
  });
  expect(saved.characters[0].name).toBe(literal);
  expect((await (await page.request.get(origin + '/api/v1/projects/' + draft.projectId)).json()).status).toBe('active');
});
test('wizard keeps its configuration revision across conflict and reloads saved fields explicitly', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.locator('.btn-new-project[onclick="openNewProjectModal()"]').click();
  await page.locator('#np-mode-ai').check();
  await page.locator('#np-name').fill('Wizard conflict');
  await selectWizardArchive(page, origin, zip);
  await submitWizardArchive(page, origin);
  await page.locator('#np-template input[value="fixture"]').check();
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-6')).toBeVisible();
  await page.locator('#np-prompt').fill('My draft');
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-3')).toBeVisible();
  await page.locator('#np-engine').selectOption('deepseek');
  await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
  const uploaded = await page.evaluate(() => createWizardDraftStore().read());
  await writeProjectConfiguration(page, uploaded.folder, {
    templates: ['fixture'],
    engine: 'workbench',
    prompt: 'Other saved configuration',
    prompt_mode: 'custom'
  });
  clearDialogHandlers(page);
  await handleDialogs(page, d => d.dismiss());
  await page.locator('#np-btn-finish').click();
  await expect(page.locator('#np-btn-finish')).toBeEnabled();
  await expect(page.locator('#np-prompt')).toHaveValue('My draft');
  await expect(page.locator('#np-engine')).toHaveValue('deepseek');
  const draft = await page.evaluate(() => createWizardDraftStore().read());
  expect(draft.configurationRevision).toBe(uploaded.configurationRevision);
  await expect(page.locator('#np-step-4')).toBeVisible();
  expect((await (await page.request.get(origin + '/api/v1/projects/' + draft.projectId)).json()).status).toBe('draft');
  expect((await page.evaluate(id => readProjectConfiguration(id), draft.projectId)).prompt).toBe('Other saved configuration');
  clearDialogHandlers(page);
  await handleDialogs(page, d => d.accept());
  await page.locator('#np-btn-finish').click();
  await expect(page.locator('#np-prompt')).toHaveValue('Other saved configuration');
  await expect(page.locator('#np-engine')).toHaveValue('workbench');
  await page.locator('#np-btn-finish').click();
  await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
});
test('draft wizard opens real raw sample and saves explicit Windows encoding on mobile', async ({
  page
}, testInfo) => {
  await start(page, 360);
  await handleDialogs(page, d => d.accept());
  await page.locator('.btn-new-project[onclick="openNewProjectModal()"]').click();
  await page.locator('#np-name').fill('Encoded source');
  await selectWizardArchive(page, origin, Buffer.from('UEsDBBQAAAAAAO9NOl3EGF00KgAAACoAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiWmG/87PmIn1dfVBLAQIUABQAAAAAAO9NOl3EGF00KgAAACoAAAANAAAAAAAAAAAAAACAAQAAAABkaWFsb2d1ZS5qc29uUEsFBgAAAAABAAEAOwAAAFUAAAAAAA==', 'base64'), 'encoded.zip');
  await submitWizardArchive(page, origin);
  await page.locator('[onclick="openTemplateEditorWithServerFiles()"]').click();
  await expect(page.locator('#editor-project-list option:checked')).toHaveText('Encoded source');
  const sourceDraft = await page.evaluate(() => createWizardDraftStore().read());
  expect(sourceDraft.projectId).toMatch(/^[a-f0-9]{32}$/);
  await expect(page.locator('#editor-project-list')).toHaveValue(sourceDraft.projectId);
  await expect(page.locator('#editor-file-list')).toBeEnabled();
  await page.locator('#editor-file-list').selectOption('dialogue.json');
  await page.locator('#recipe-load-source').click();
  await expect(page.locator('#template-editor-alert')).toContainText('Cannot decode sample');
  await expect(page.locator('#editor-step-1')).toBeVisible();
  await page.locator('#recipe-source-encoding').selectOption('cp1250');
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('recipe-source-mobile.png'),
    animations: 'disabled'
  });
  await page.evaluate(() => {
    if (document.documentElement.dataset.theme !== 'dark') toggleTheme();
  });
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('recipe-source-mobile-dark.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-load-source').click();
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Zażółć');
  await (await recipeField(page, '#recipe-id_field')).fill("/id");
  await (await recipeField(page, '#recipe-text_field')).fill("/text");
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-name').fill('Encoded sample recipe');
  await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const recipe = (await (await page.request.get(origin + '/api/v1/recipes/item?name=Encoded%20sample%20recipe')).json()).template;
  expect(recipe.config.encoding).toBe('cp1250');
  expect(recipe.sample_content).toContain('Zażółć');
});
test('wizard generates safe unique folders for Windows reserved names without listing storage folders', async ({
  page, context
}) => {
  await start(page);
  await handleDialogs(page, d => d.dismiss());
  let folderReads=0;
  const observe=request=>{if(new URL(request.url()).pathname==='/api/v1/projects/storage-folders')folderReads++;};
  page.on('request',observe);
  await page.evaluate(() => openNewProjectModal());
  await expect(page.locator('#np-folder')).toBeHidden();
  await page.locator('#np-name').fill('CON');
  const first=await page.locator('#np-folder').inputValue();
  expect(first).toMatch(/^project-CON-[a-f0-9]{12}$/);
  const other=await context.newPage();
  try {
    other.on('request',observe);
    await other.goto(origin+'/');await other.waitForFunction(()=>window.__projectsCache);
    await other.evaluate(()=>openNewProjectModal());
    await other.locator('#np-name').fill('CON');
    const second=await other.locator('#np-folder').inputValue();
    expect(second).toMatch(/^project-CON-[a-f0-9]{12}$/);expect(second).not.toBe(first);
    expect(await page.locator('#np-folder').inputValue()).toBe(first);
  } finally {await other.close();}
  await page.bringToFront();
  await page.keyboard.press('Escape');
  // Closing saves under a cross-tab lock before removing the active class.
  await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
  const draft=await page.evaluate(()=>createWizardDraftStore().read());
  expect(draft).toMatchObject({name:'CON',folder:first});
  await page.evaluate(()=>openNewProjectModal(true));
  await expect(page.locator('#np-name')).toHaveValue('CON');
  expect(await page.locator('#np-folder').inputValue()).toBe(first);
  expect(folderReads).toBe(0);
});
test('changing sample encoding during file listing does not strand the selector', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => openTemplateEditor());
  await expect(page.locator('#editor-project-list')).toContainText('Fixture');
  let release;
  const pending = new Promise(resolve => release = resolve);
  let entered;
  const reading = new Promise(resolve => entered = resolve);
  await page.route('**/api/v1/projects/*/recipe-sources', async route => {
    const response = await route.fetch();
    entered();
    await pending;
    await route.fulfill({
      response
    });
  });
  await page.locator('#editor-project-list').selectOption({
    label: 'Fixture'
  });
  await reading;
  await page.locator('#recipe-source-encoding').selectOption('cp1250');
  release();
  await expect(page.locator('#editor-file-list')).toBeEnabled();
  await page.locator('#editor-file-list').selectOption('dialogue.json');
  await page.locator('#recipe-load-source').click();
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Hot outside');
});
test('late wizard project lookup cannot reopen the recipe editor after closing', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.evaluate(() => openNewProjectModal());
  await page.locator('#np-name').fill('Late recipe');
  await selectWizardArchive(page, origin, zip);
  await submitWizardArchive(page, origin);
  const id=await page.evaluate(()=>createWizardDraftStore().read().projectId);
  const project = await (await page.request.get(origin+'/api/v1/projects/'+id)).json();
  let release;
  const pending = new Promise(resolve => release = resolve);
  let entered;
  const reading = new Promise(resolve => entered = resolve);
  await page.route('**/api/v1/projects/' + project.id, async route => {
    const response = await route.fetch();
    entered();
    await pending;
    await route.fulfill({
      response
    });
  });
  await page.evaluate(() => {
    const original = openTemplateEditorWithServerFiles;
    window.openTemplateEditorWithServerFiles = async () => {
      try {
        await original();
      } finally {
        window.__sourceLookupDone = true;
      }
    };
  });
  await page.locator('[onclick="openTemplateEditorWithServerFiles()"]').click();
  await reading;
  await page.keyboard.press('Escape');
  release();
  await page.waitForFunction(() => window.__sourceLookupDone === true);
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
});
for (const sampleCase of [{
  page: '/',
  encoding: 'cp1250',
  bytes: 'W3siaWQiOiJvbmUiLCJ0ZXh0IjoiWmG/87PmIn1d'
}, {
  page: '/translator/Fixture',
  encoding: 'utf-32-be',
  bytes: 'AAD+/wAAAFsAAAB7AAAAIgAAAGkAAABkAAAAIgAAADoAAAAiAAAAbwAAAG4AAABlAAAAIgAAACwAAAAiAAAAdAAAAGUAAAB4AAAAdAAAACIAAAA6AAAAIgAAAFoAAABhAAABfAAAAPMAAAFCAAABBwAAACIAAAB9AAAAXQ=='
}]) test(`local ${sampleCase.encoding} sample is decoded and saved on ${sampleCase.page}`, async ({
  page
}, testInfo) => {
  await start(page, 360);
  await handleDialogs(page, d => d.accept());
  if (sampleCase.page !== '/') await page.goto(origin + sampleCase.page);
  await page.evaluate(() => openTemplateEditor());
  await page.locator('#sample-file-input').setInputFiles({
    name: 'local.json',
    mimeType: 'application/json',
    buffer: Buffer.from(sampleCase.bytes, 'base64')
  });
  if (sampleCase.encoding === 'cp1250') {
    await expect(page.locator('#template-editor-alert')).toContainText('Cannot decode sample');
    await page.locator('#recipe-source-encoding').selectOption('cp1250');
  }
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Zażółć');
  await (await recipeField(page, '#recipe-id_field')).fill("/id");
  await (await recipeField(page, '#recipe-text_field')).fill("/text");
  await recipePane(page, 'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Zażółć');
  await fits(page.locator('#template-editor-modal .modal').first());
  await page.screenshot({
    path: testInfo.outputPath('local-sample.png'),
    animations: 'disabled'
  });
  await page.locator('#recipe-review').click();
  const name = 'Local ' + sampleCase.encoding;
  // A successful save may take longer than the default visibility assertion.
  // Keep the actual server write, deliberately delay its ACK, and await it.
  await page.route('**/api/v1/recipes', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    const response = await route.fetch();
    await new Promise(resolve => setTimeout(resolve, 5500));
    await route.fulfill({
      response
    });
  });
  const confirmation = page.waitForResponse(response => response.url() === origin + '/api/v1/recipes' && response.request().method() === 'POST');
  await page.locator('#recipe-name').fill(name);
  await page.locator('#recipe-save').click();
  const response = await confirmation;
  expect(response.status()).toBe(200);
  expect((await response.json()).name).toBe(name);
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(name))).json()).template;
  expect(saved.config.encoding).toBe(sampleCase.encoding);
  expect(saved.sample_content).toContain('Zażółć');
});
test('late local sample cannot replace content in a reopened recipe form', async ({
  page
}) => {
  // request-security binds fetch when the document loads. Install before
  // that binding, but observe only this test's two file selections.
  await page.addInitScript(() => {
    // WebKit does not expose a File request body to route.fetch(). Keep the
    // browser's real POST and hold only delivery of the first decoded result.
    const transport = window.fetch, reads = [];
    let release;
    const pending = new Promise(resolve => release = resolve);
    window.fetch = async (input, init) => {
      if (!window.__localSamples.active) return transport.call(window, input, init);
      const request = input instanceof Request ? input : null;
      const url = new URL(request ? request.url : input, location.href);
      const method = (init?.method || request?.method || 'GET').toUpperCase();
      const response = await transport.call(window, input, init);
      if (url.origin === location.origin && url.pathname === '/api/v1/recipes/samples/decode' && method === 'POST') {
        const {size,content} = await response.clone().json();
        reads.push({status:response.status,size,content});
        if (reads.length === 1) await pending;
      }
      return response;
    };
    window.__localSamples = {reads, active:false, release() {
      this.active = false;
      window.fetch = transport;
      release();
    }};
  });
  await start(page);
  await page.evaluate(() => openTemplateEditor());
  // Existing author themes may omit the optional encoding selector.
  await page.locator('#recipe-source-encoding').evaluate(el => el.remove());
  await page.evaluate(() => {
    const original = analyzeSampleFile;
    window.__localSamples.active = true;
    window.__localSamples.restore = () => { window.analyzeSampleFile = original; };
    window.analyzeSampleFile = async () => {
      try {
        return await original();
      } finally {
        window.__localSamplesDone = (window.__localSamplesDone || 0) + 1;
      }
    };
  });
  const expected = [];
  async function sample(name, content) {
    const buffer = Buffer.from(content);
    await page.locator('#sample-file-input').setInputFiles({name, mimeType:'application/json', buffer});
    expected.push({status:200,size:buffer.length,content});
    await expect.poll(() => page.evaluate(() => __localSamples.reads)).toEqual(expected);
  }
  try {
    await sample('old.json', '[{"id":"old","text":"Old local"}]');
    await page.keyboard.press('Escape');
    await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
    await page.evaluate(() => openTemplateEditor());
    await sample('fresh.json', '[{"id":"fresh","text":"Fresh local"}]');
    await recipePane(page, 'source');
    await expect(page.locator('#file-structure-tree')).toContainText('Fresh local');
    await expect.poll(() => page.evaluate(() => window.__localSamplesDone)).toBe(1);
  } finally {
    await page.evaluate(() => {
      __localSamples.release();
      __localSamples.restore();
    });
  }
  await page.waitForFunction(() => window.__localSamplesDone === 2);
  await recipePane(page, 'source');
  await expect(page.locator('#file-structure-tree')).toContainText('Fresh local');
  await expect(page.locator('#file-structure-tree')).not.toContainText('Old local');
});
test('oversized local sample is rejected before any upload', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => openTemplateEditor());
  let uploads = 0;
  page.on('request', request => {
    if (request.url().includes('/api/v1/recipes/samples/decode')) uploads++;
  });
  await page.locator('#sample-file-input').setInputFiles({
    name: 'large.json',
    mimeType: 'application/json',
    buffer: Buffer.alloc(8 * 1024 * 1024 + 1, 32)
  });
  await expect(page.locator('#template-editor-alert')).toContainText('8 MiB');
  expect(uploads).toBe(0);
  await expect(page.locator('#editor-step-1')).toBeVisible();
});
test('recipe conflict keeps the draft and a stale delete cannot remove newer work', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'fixture'
  });
  await row.locator('button').first().click();
  await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-description').fill('My unfinished draft');
  const newer = await page.evaluate(async () => {
    const current = await scriptNekoApi.request('/api/v1/recipes/item?name=fixture');
    return scriptNekoApi.request('/api/v1/recipes', {
      json: {
        operation_id: scriptNekoApi.operationId(),
        revision: current.revision,
        recipe: {
          ...current.template,
          description: 'Other window saved'
        }
      }
    });
  });
  const saving = page.waitForResponse(r => r.url().endsWith('/api/v1/recipes') && r.request().method() === 'POST');
  await page.locator('#recipe-save').click();
  expect((await saving).status()).toBe(409);
  await expect(page.locator('#recipe-description')).toHaveValue('My unfinished draft');
  await expect(page.locator('#recipe-description')).toBeEnabled();
  await expect(page.locator('#template-editor-modal')).toHaveClass(/active/);
  const stale = await page.evaluate(async revision => scriptNekoApi.result('/api/v1/recipes/item', {
    method: 'DELETE',
    json: {
      name: 'fixture',
      revision,
      operation_id: scriptNekoApi.operationId()
    }
  }), await page.evaluate(() => editorState.loadedRevision));
  expect(stale.code).toBe('conflict');
  const current = await (await page.request.get(origin + '/api/v1/recipes/item?name=fixture')).json();
  expect(current.revision).toBe(newer.revision);
  expect(current.template.description).toBe('Other window saved');
});
for (const invalidAck of [false, true]) test(`recipe save retries the identical command after ${invalidAck ? 'an invalid acknowledgment' : 'a lost response'}`, async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await settings(page, 'templates');
  await page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'fixture'
  }).locator('button').first().click();
  await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await page.locator('#recipe-review').click();
  await page.locator('#recipe-description').fill('Committed once');
  const commands = [];
  let committed;
  await page.route('**/api/v1/recipes', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    commands.push(route.request().postDataJSON());
    if (commands.length === 1) {
      const response = await route.fetch();
      committed = await response.json();
      return invalidAck ? route.fulfill({
        json: {
          success: true
        }
      }) : route.abort('failed');
    }
    await route.continue();
  });
  const button = page.locator('#recipe-save');
  await button.click();
  await expect(page.locator('#template-editor-alert')).toContainText(invalidAck ? 'The server did not confirm the recipe command.' : 'Could not reach the server');
  await expect(page.locator('#recipe-description')).toBeDisabled();
  await expect(button).toBeEnabled();
  await button.click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  const saved = await (await page.request.get(origin + '/api/v1/recipes/item?name=fixture')).json();
  expect(saved.revision).toBe(committed.revision);
  expect(saved.template.description).toBe('Committed once');
});
test('recipe deletion retries its durable receipt after a lost response', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.evaluate(async () => {
    const current = await scriptNekoApi.request('/api/v1/recipes/item?name=fixture');
    await scriptNekoApi.request('/api/v1/recipes', {
      json: {
        recipe: {
          ...current.template,
          name: 'Deletion receipt'
        },
        revision: null,
        operation_id: scriptNekoApi.operationId()
      }
    });
  });
  await settings(page, 'templates');
  const row = page.locator('#templates-management-list .template-assoc-item').filter({
    hasText: 'Deletion receipt'
  });
  const commands = [];
  await page.route('**/api/v1/recipes/item', async route => {
    if (route.request().method() !== 'DELETE') return route.continue();
    commands.push(route.request().postDataJSON());
    if (commands.length === 1) {
      await route.fetch();
      return route.abort('failed');
    }
    await route.continue();
  });
  await row.locator('button').last().click();
  await expect.poll(() => commands.length).toBe(1);
  await expect.poll(() => page.evaluate(() => recipeDeletions.get('Deletion receipt')?.saving)).toBe(false);
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect((await page.request.get(origin + '/api/v1/recipes/item?name=Deletion%20receipt')).status()).toBe(404);
});
async function recipeKeyboardEntry(page) {
  if (!await page.locator('#settings-modal').isVisible()) {
    const launcher=page.locator('[onclick="openSettings()"]:visible');
    if(await launcher.count())await launcher.first().focus();
    else{await openWorkspaceNavigation(page);await page.locator('.v3-nav [data-v3-tab="settings"]').focus();}
    await page.keyboard.press('Enter');
  }
  const chooser=page.locator('#global-settings-section');
  if(await chooser.isVisible())await chooser.selectOption('templates');
  else{await page.locator('#settings-modal [data-global-settings-tab="templates"]').focus();await page.keyboard.press('Enter');}
  await page.locator('#settings-templates [onclick="openTemplateEditor()"]').focus();
  await page.keyboard.press('Enter');
  // The format workspace starts with its Sample tab before the close button.
  await expect(page.locator('#step-indicator-1')).toBeFocused();
}
async function recipeKeyboardSample(page) {
  const upload = page.locator('#template-editor-modal .upload-zone');
  await expect(upload).toHaveRole('button');
  await expect(upload).toHaveAccessibleName(/.+/);
  await page.bringToFront();
  await upload.focus();
  await expect(upload).toBeFocused();
  await expect(page.locator('#sample-file-input')).toBeEnabled();
  await page.screenshot({
    path: test.info().outputPath('recipe-upload.png'),
    animations: 'disabled'
  });
  const choosing = page.waitForEvent('filechooser', {
    timeout: 10000
  });
  await upload.press('Enter');
  await (await choosing).setFiles({
    name: 'keyboard.json',
    mimeType: 'application/json',
    buffer: Buffer.from('[{"id":"one","text":"Keyboard sample"}]')
  });
  await expect(page.locator('#editor-step-2')).toBeVisible();
  for (const field of ['id', 'text']) {
    await (await recipeField(page, '#recipe-' + field + '_field')).focus();
    await page.keyboard.press('ControlOrMeta+A');
    await page.keyboard.type('/'+field);
  }
  await page.locator('#recipe-review').focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#editor-step-3')).toBeVisible();
  await expect(page.locator('#recipe-name')).toBeFocused();
  for (const id of ['recipe-name', 'recipe-description', 'recipe-extension']) await expect(page.locator('#' + id)).toHaveAccessibleName(/.+/);
}
for (const entry of ['global', 'translator']) for (const width of [390, 1280]) test(`recipe keyboard: validation and save retry ${entry} ${width}`, async ({
  page
}) => {
  await start(page, width);
  await handleDialogs(page, d => d.accept());
  if (entry === 'translator') await page.goto(origin + '/translator/Fixture/');
  await page.bringToFront();
  await recipeKeyboardEntry(page);
  await recipeKeyboardSample(page);
  const save = page.locator('#recipe-save');
  let calls = 0;
  await page.route('**/api/v1/recipes', r => {
    if (r.request().method() !== 'POST') return r.continue();
    calls++;
    return calls === 1 ? r.fulfill({
      status: 503,
      json: {
        error: 'Temporary recipe failure'
      }
    }) : r.continue();
  });
  await save.focus();
  await page.keyboard.press('Enter');
  expect(calls).toBe(0);
  await expect(page.locator('#recipe-name')).toBeFocused();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  const name = 'Keyboard-' + entry + '-' + width + '-' + Date.now();
  await page.locator('#recipe-name').focus();
  await page.keyboard.type(name);
  await page.keyboard.press('Tab');
  await expect(page.locator('#recipe-description')).toBeFocused();
  await page.keyboard.type('Keyboard description');
  await page.keyboard.press('Tab');
  await expect(page.locator('#recipe-extension')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('.sn-format-review-details > summary')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('#recipe-back')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(save).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#template-editor-alert')).toContainText('Temporary recipe failure');
  await expect(save).toBeFocused();
  await expect(page.locator('#recipe-name')).toHaveValue(name);
  const acknowledged = page.waitForResponse(response => response.url().endsWith('/api/v1/recipes') && response.request().method() === 'POST');
  await page.keyboard.press('Enter');
  const response = await acknowledged;
  expect(response.ok()).toBe(true);
  const receipt = await response.json();
  expect(receipt.success).toBe(true);
  expect(receipt.name).toBe(name);
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect(calls).toBe(2);
  const saved = (await (await page.request.get(origin + '/api/v1/recipes/item?name=' + encodeURIComponent(name))).json()).template;
  expect(saved.description).toBe('Keyboard description');
  expect(saved.template_type).toBe('json');
  const back = entry === 'global' ? page.locator('#settings-templates [onclick="openTemplateEditor()"]') : page.locator('[onclick="openSettings()"]');
  await expect(back).toBeFocused();
  if (entry === 'global') {
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
    await expect(page.locator('#settings-modal')).toBeVisible();
  }
});
test('recipe keyboard: Escape restores its launcher and retains the global Settings page', async ({
  page
}) => {
  await start(page);
  await page.bringToFront();
  await recipeKeyboardEntry(page);
  await page.keyboard.press('Escape');
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
  await expect(page.locator('#settings-modal')).toBeVisible();
  await expect(page.locator('#settings-templates [onclick="openTemplateEditor()"]')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
  await expect(page.locator('#settings-modal')).toBeVisible();
  await expect(page.locator('#settings-templates [onclick="openTemplateEditor()"]')).toBeFocused();
  await page.locator('#settings-modal [data-v3-tab="projects"]').focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'projects');
  await expect(page.locator('#settings-modal')).toBeHidden();
  await expect(page.locator('.v3-page-heading h1')).toBeFocused();
});
test('recipe keyboard: a late save cannot focus a newly opened form', async ({
  page
}) => {
  await start(page);
  await handleDialogs(page, d => d.accept());
  await page.bringToFront();
  await recipeKeyboardEntry(page);
  await recipeKeyboardSample(page);
  await page.locator('#recipe-name').fill('LateKeyboard-' + Date.now());
  let release,
    held = false;
  await page.evaluate(() => {
    const save = window.saveAndCloseEditor;
    window.saveAndCloseEditor = async () => {
      try {
        return await save();
      } finally {
        window.keyboardRecipeSettled = true;
      }
    };
  });
  try {
    await page.route('**/api/v1/recipes', async r => {
      if (r.request().method() !== 'POST') return r.continue();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        status: 503,
        json: {
          error: 'Old recipe failure'
        }
      });
    });
    await page.locator('#recipe-save').focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await page.keyboard.press('Escape');
    await recipeKeyboardEntry(page);
    const next = page.locator('#recipe-source-encoding');
    await next.focus();
    release();
    await page.waitForFunction(() => window.keyboardRecipeSettled);
    await expect(next).toBeFocused();
    await expect(page.locator('#template-editor-alert')).not.toContainText('Old recipe failure');
  } finally {
    release?.();
  }
});

test('closing a wizard cancels its old project read before a blocked durable save completes', async ({page}) => {
    await page.setViewportSize({width:390, height:844});
    await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
    await page.goto(origin + '/__fixture_login');
    await page.goto(origin + '/');
    await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
    await handleDialogs(page, dialog => dialog.accept());
    await page.locator('.btn-new-project[onclick="openNewProjectModal()"]').click();
    await page.locator('#np-name').fill('Pending close probe');
    await selectWizardArchive(page, origin, zip);
    const project = (await (await submitWizardArchive(page, origin)).json()).project;
    const lock = await page.evaluate(() => ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document), 'wizard', 1));
    expect(typeof lock).toBe('string');
    await page.evaluate(async name => {
        let ready;
        const acquired = new Promise(resolve => ready = resolve);
        window.__wizardProbeHeld = navigator.locks.request(name, () => {
            ready();
            return new Promise(resolve => window.__wizardProbeRelease = resolve);
        });
        await acquired;
    }, lock);
    let releaseRead, entered;
    const pendingRead = new Promise(resolve => releaseRead = resolve);
    const reading = new Promise(resolve => entered = resolve);
    try {
        await page.route('**/api/v1/projects/' + project.id, async route => {
            const response = await route.fetch();
            expect(response.status()).toBe(200);
            entered();
            await pendingRead;
            await route.fulfill({response});
        }, {times:1});
        await page.evaluate(() => {
            const original = openTemplateEditorWithServerFiles;
            window.openTemplateEditorWithServerFiles = async () => {
                try { await original(); }
                finally { window.__wizardProbeLookupDone = true; }
            };
        });
        await page.locator('[onclick="openTemplateEditorWithServerFiles()"]').click();
        await reading;
        await page.keyboard.press('Escape');
        await expect.poll(() => page.evaluate(async name => (await navigator.locks.query()).pending.filter(item => item.name === name).length, lock)).toBe(1);
        await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
        releaseRead();
        await page.waitForFunction(() => window.__wizardProbeLookupDone === true);
        await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
        await page.evaluate(() => window.__wizardProbeRelease());
        await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        await page.locator('.btn-new-project[onclick="openNewProjectModal()"]').click();
        await expect(page.locator('#np-name')).toHaveValue('Pending close probe');
    } finally {
        releaseRead();
        await page.evaluate(() => window.__wizardProbeRelease?.()).catch(() => {});
        await page.unrouteAll({behavior:'wait'});
    }
});
