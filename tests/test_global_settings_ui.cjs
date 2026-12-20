
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {openGlobalSettings,closeGlobalSettings,globalSection,translationSection}=require('./settings_ui_public.cjs');
"use strict";
const {projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const endpoint = '/api/v1/settings/global';
async function start(page, path = '/') {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  // Share the fixture session without starting editor reads on a page about to be replaced.
  const login = await page.request.get(origin + '/__fixture_login', {maxRedirects: 0});
  expect(login.status()).toBe(302);
  await page.goto(origin + path);
  await page.evaluate(() => I18N.setLang('pl'));
  // Opening Settings refreshes the catalogue and rewrites the tab labels.
  // Let that render finish before WebKit presses and releases the first tab.
  const labels = await page.evaluateHandle(() => {
    const state = {ready: false};
    document.addEventListener('i18n:changed', () => { state.ready = true; }, {once: true});
    return state;
  });
  try {
    await openGlobalSettings(page);
    await expect.poll(() => labels.evaluate(state => state.ready)).toBe(true);
  } finally {
    await labels.dispose();
  }
  await translationSection(page,'defaults');
  await expect(page.locator('#max-retries')).toBeEnabled();
}
async function projectConfiguration(page, beforeOpen = () => Promise.resolve()) {
  await page.goto(origin + '/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  const card = page.locator('.project-section[data-folder="Fixture"]');
  await expect(card).toBeVisible();
  await beforeOpen();
  const configuration = page.waitForResponse(response => /\/api\/v1\/projects\/[^/]+\/configuration$/.test(new URL(response.url()).pathname) && response.request().method() === 'GET' && response.status() === 200);
  await card.locator('.v3-project-open').click();
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  await projectTab(page,'settings');
  await projectSettingsSection(page,'translation');
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  await configuration;
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
}
const read = page => page.evaluate(url => scriptNekoApi.request(url), endpoint);
const update = (page, values) => page.evaluate(async ({
  url,
  values
}) => {
  const snapshot = await scriptNekoApi.request(url);
  return scriptNekoApi.request(url, {
    method: 'PATCH',
    json: {
      revision: snapshot.revision,
      operation_id: scriptNekoApi.operationId(),
      values
    }
  });
}, {
  url: endpoint,
  values
});
async function save(page) {
  await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
  await expect(page.locator('#translation-settings-status')).toContainText('Zapisano.');
}
async function presets(page) {
  await translationSection(page,'presets');
  await expect(page.locator('#settings-presets [onclick="openPresetForm()"]')).toBeEnabled();
}
for (const path of ['/', '/translator/Fixture/']) test(`settings ${path} preserves zero and drafts across modal reopen on mobile and desktop`, async ({
  page
}, info) => {
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await start(page, path);
  await page.locator('#max-retries').fill('0');
  await page.locator('#batch-delay').fill('0');
  await save(page);
  expect((await read(page)).values.MAX_RETRIES).toBe(0);
  await page.locator('#default-project-prompt').fill('Synthetic draft without save');
  await closeGlobalSettings(page);
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Synthetic draft without save');
  for (const width of [320, 390, 1280]) for (const mode of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    if (path === '/') {
      const toggle = page.locator('#settings-modal .v3-menu-toggle');
      await expect(toggle).toHaveCount(1);
      if (width <= 900) await expect(toggle).toBeVisible();
      else await expect(toggle).toBeHidden();
    }
    expect(await page.locator('#settings-modal').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await page.screenshot({
      path: info.outputPath(`settings-${width}-${mode}.png`),
      animations: 'disabled'
    });
  }
  if (path === '/') {
    const toggle = page.locator('#settings-modal .v3-menu-toggle');
    // Linux WebKit excludes the classic scrollbar from CSS media widths.
    // Measure it with the drawer closed, since opening it locks body scrolling.
    await page.setViewportSize({width: 900, height: 844});
    const gutter = await page.evaluate(() => matchMedia('(width: 900px)').matches
      ? 0 : innerWidth - document.documentElement.clientWidth);
    await expect.poll(() => page.evaluate(() => matchMedia('(max-width: 900px)').matches)).toBe(true);
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(page.locator('.v3-nav')).toBeVisible();
    // Wait for the drawer transition at 900px before crossing the breakpoint.
    await page.locator('#v3-sidebar').evaluate(async el => {
      await Promise.allSettled(el.getAnimations().map(animation => animation.finished));
    });
    await expect.poll(() => page.evaluate(() => matchMedia('(width: 900px)').matches)).toBe(true);
    await page.setViewportSize({width: 901 + gutter, height: 844});
    await expect.poll(() => page.evaluate(() => matchMedia('(width: 901px)').matches)).toBe(true);
    await expect(toggle).toBeHidden();
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(page.locator('.v3-nav')).toBeVisible();
  }
  expect(errors).toEqual([]);
});
test('two panels cannot overwrite each other and conflict retains the draft', async ({
  page,
  context
}) => {
  await start(page);
  const other = await context.newPage();
  await other.goto(origin + '/');
  await other.evaluate(() => I18N.setLang('pl'));
  await openGlobalSettings(other);
  await translationSection(other,'defaults');
  await expect(other.locator('#max-retries')).toBeEnabled();
  await page.locator('#default-project-prompt').fill('Winner');
  await save(page);
  await other.locator('#default-project-prompt').fill('Retained losing draft');
  await other.locator('#settings-translation form.settings-form button[type="submit"]').click();
  await expect(other.locator('#translation-settings-status')).toContainText('Settings changed');
  await expect(other.locator('#default-project-prompt')).toHaveValue('Retained losing draft');
  expect((await read(page)).values.default_project_prompt).toBe('Winner');
  await handleDialogs(other, d => d.accept());
  await other.locator('#translation-settings-status button').filter({
    hasText: 'Wczytaj ponownie'
  }).click();
  await expect(other.locator('#default-project-prompt')).toHaveValue('Winner');
  await translationSection(other,'defaults');
  await expect(other.locator('#max-retries')).toBeEnabled();
  await other.close();
});
test('lost save acknowledgement survives reload and replays exactly once with duplicate submit suppressed', async ({
  page
}) => {
  await start(page);
  const commands = [];
  let committed;
  await page.route('**' + endpoint, async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    commands.push(route.request().postDataJSON());
    const response = await route.fetch();
    committed = await response.json();
    await route.abort('failed');
  });
  await page.locator('#default-project-prompt').fill('Lost acknowledgement draft');
  await page.locator('#settings-translation form.settings-form button[type="submit"]').click({clickCount:2});
  await expect(page.locator('#translation-settings-status')).toContainText('niepewny');
  expect(commands).toHaveLength(1);
  expect(committed.success).toBe(true);
  await page.unroute('**' + endpoint);
  await page.reload();
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  await expect(page.locator('#translation-settings-status')).toContainText('nie ma potwierdzenia');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Lost acknowledgement draft');
  const response = page.waitForResponse(r => r.url().endsWith(endpoint) && r.request().method() === 'PATCH');
  await page.locator('#translation-settings-status button').filter({
    hasText: 'Ponów ten sam zapis'
  }).click();
  const replay = await (await response).json();
  expect(replay.replayed).toBe(true);
  expect(replay.revision).toBe(committed.revision);
  await expect(page.locator('#translation-settings-status')).toContainText('Zapisano.');
});
test('presets create edit delete and project dropdown render literal text', async ({
  page
}, info) => {
  await start(page);
  await presets(page);
  const name = "QA <literal> 'preset'";
  await page.locator('#settings-presets [onclick="openPresetForm()"]').click();
  await page.locator('#preset-name').fill(name);
  await page.locator('#preset-prompt').fill('Preset body');
  await page.locator('[onclick="savePreset()"]').click();
  await expect(page.locator('#preset-settings-status')).toContainText('Zapisano.');
  let row = page.locator('#presets-management-list .sn-settings-preset-card').filter({
    hasText: name
  });
  await expect(row).toBeVisible();
  await expect(row.locator('literal')).toHaveCount(0);
  await row.getByRole('button', {
    name: 'Edytuj',
    exact: true
  }).click();
  await page.locator('#preset-prompt').fill('Edited preset body');
  await page.locator('[onclick="savePreset()"]').click();
  await expect(page.locator('#presets-form-view')).toBeHidden();
  const record = (await read(page)).values.PROMPT_PRESETS.find(p => p.name === name);
  await projectConfiguration(page);
  await expect(page.locator('#v3-config-preset-source')).toBeEnabled();
  await page.locator('#v3-config-preset-source').selectOption('preset:'+record.id);
  await handleDialogs(page, dialog => dialog.accept(), {once:true});
  await page.locator('#v3-config-preset-apply').click();
  await expect(page.locator('#v3-config-prompt')).toHaveValue('Edited preset body');
  await expect(page.locator('#v3-config-preset')).toHaveValue('custom');
  await page.goto(origin + '/');
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  await presets(page);
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  expect(await page.locator('#settings-modal').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await page.screenshot({
    path: info.outputPath('preset-mobile.png'),
    animations: 'disabled'
  });
  await handleDialogs(page, d => d.accept());
  row = page.locator('#presets-management-list .sn-settings-preset-card').filter({
    hasText: name
  });
  // Wait for this real revision-bound write before measuring its rendered
  // result; the case's original total budget remains unchanged.
  const deletion=page.waitForResponse(response=>response.request().method()==='PATCH'
    &&new URL(response.url()).pathname===endpoint
    &&Array.isArray(response.request().postDataJSON().values?.PROMPT_PRESETS)
    &&!response.request().postDataJSON().values.PROMPT_PRESETS.some(p=>p.id===record.id));
  await row.getByRole('button', {
    name: 'Usuń',
    exact: true
  }).click();
  const deleted=await deletion;expect(deleted.status()).toBe(200);
  expect((await deleted.json()).values.PROMPT_PRESETS.some(p=>p.id===record.id)).toBe(false);
  await expect(row).toHaveCount(0);
  expect((await read(page)).values.PROMPT_PRESETS.some(p => p.id === record.id)).toBe(false);
});
test('catalog refresh during preset editing cannot silently rebase a stale list', async ({
  page
}) => {
  await start(page);
  await presets(page);
  await page.locator('#settings-presets [onclick="openPresetForm()"]').click();
  await page.locator('#preset-name').fill('Retained preset draft');
  await page.locator('#preset-prompt').fill('Retained content');
  const before = await read(page);
  await update(page, {
    PROMPT_PRESETS: [...before.values.PROMPT_PRESETS, {
      id: crypto.randomUUID(),
      name: 'Remote preset',
      prompt: 'remote'
    }]
  });
  await page.evaluate(() => loadPromptPresets());
  await page.locator('[onclick="savePreset()"]').click();
  await expect(page.locator('#preset-settings-status')).toContainText('Settings changed');
  await expect(page.locator('#preset-name')).toHaveValue('Retained preset draft');
  expect((await read(page)).values.PROMPT_PRESETS.some(p => p.name === 'Retained preset draft')).toBe(false);
});
test('failed catalog read disables preset selection without erasing project prompt', async ({
  page
}) => {
  await start(page);
  await projectConfiguration(page);
  await expect(page.locator('#v3-config-preset-source')).toBeEnabled();
  await page.locator('#v3-config-preset').selectOption('custom');
  await page.locator('#v3-config-prompt').fill('Keep this project draft');
  await projectTab(page,'editor');
  await page.route('**' + endpoint, route => route.abort(), {times: 1});
  await projectTab(page,'settings');
  await expect(page.locator('#v3-config-preset-source')).toBeDisabled();
  await expect(page.locator('#v3-config-presets-status')).toContainText('Szablony instrukcji są niedostępne');
  await expect(page.locator('#v3-config-prompt')).toHaveValue('Keep this project draft');
  await projectTab(page,'editor');
  await projectTab(page,'settings');
  await expect(page.locator('#v3-config-preset-source')).toBeEnabled();
  await expect(page.locator('#v3-config-prompt')).toHaveValue('Keep this project draft');
});
test('storage failure blocks publication and retains form contents', async ({
  page
}) => {
  await start(page);
  let requests = 0;
  await page.route('**' + endpoint, route => {
    if (route.request().method() === 'PATCH') requests++;
    return route.continue();
  });
  await page.evaluate(() => {
    Storage.prototype.setItem = function () {
      throw new Error('Synthetic storage failure');
    };
  });
  await page.locator('#default-project-prompt').fill('Keep this draft');
  await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
  await expect(page.locator('#translation-settings-status')).toContainText('Pamięć przeglądarki');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Keep this draft');
  expect(requests).toBe(0);
});
for (const field of ['operation_id', 'revision']) test(`malformed save acknowledgement ${field} retains the command until a verified replay`, async ({
  page
}) => {
  await start(page);
  let committed;
  await page.route('**' + endpoint, async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    const response = await route.fetch();
    committed = await response.json();
    await route.fulfill({
      response,
      json: {
        ...committed,
        [field]: field === 'revision' ? route.request().postDataJSON().revision : 'wrong-operation-id'
      }
    });
  });
  await page.locator('#default-project-prompt').fill('Malformed acknowledgement draft');
  await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
  await expect(page.locator('#translation-settings-status')).toContainText('niepewny');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Malformed acknowledgement draft');
  await page.unroute('**' + endpoint);
  const response = page.waitForResponse(r => r.url().endsWith(endpoint) && r.request().method() === 'PATCH');
  await page.locator('#translation-settings-status button').filter({
    hasText: 'Ponów ten sam zapis'
  }).click();
  const result = await (await response).json();
  expect(result.replayed).toBe(true);
  expect(result.revision).toBe(committed.revision);
  await expect(page.locator('#translation-settings-status')).toContainText('Zapisano.');
});
test('failed initial settings read leaves fields disabled until explicit reload', async ({
  page
}) => {
  await start(page);
  await page.route('**' + endpoint, route => route.abort());
  const failedRead = page.waitForEvent('requestfailed', {
    predicate: request => request.url() === origin + endpoint && request.method() === 'GET'
  });
  // Reload restores the Settings tab and starts its initial read immediately.
  await page.reload();
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  expect((await failedRead).failure()).not.toBeNull();
  await expect(page.locator('#translation-settings-status')).toContainText('Could not reach');
  await expect(page.locator('#max-retries')).toBeDisabled();
  await page.unroute('**' + endpoint);
  await handleDialogs(page, d => d.accept());
  const reloaded = page.waitForResponse(response => response.url() === origin + endpoint && response.request().method() === 'GET');
  await page.locator('#translation-settings-status button').click();
  expect((await reloaded).status()).toBe(200);
  await expect(page.locator('#max-retries')).toBeEnabled();
});
test('scoped pending save preserves newer translation and preset drafts through retry and reload', async ({
  page
}) => {
  await start(page);
  const commands = [];
  await page.route('**' + endpoint, async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    commands.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (commands.length === 1) return route.abort();
    return route.fulfill({
      response
    });
  });
  await page.locator('#default-project-prompt').fill('Confirmed old intent');
  await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
  await expect(page.locator('#translation-settings-status')).toContainText('niepewny');
  await page.locator('#default-project-prompt').fill('Newer unsent translation draft');
  const saved = await page.evaluate(() => {
    const scope = ScriptNekoBrowserScope.account(document),
      key = ScriptNekoBrowserScope.key(scope, 'global-settings-translation', 2);
    return JSON.parse(sessionStorage.getItem(key));
  });
  expect(saved.version).toBe(1);
  expect(saved.records.pending.kind).toBe('global-settings');
  expect(saved.records.pending.command).toEqual(commands[0]);
  expect(saved.records.draft.default_project_prompt).toBe('Newer unsent translation draft');
  await page.reload();
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Newer unsent translation draft');
  await page.locator('#translation-settings-status').getByRole('button', {
    name: 'Ponów ten sam zapis',
    exact: true
  }).click();
  await expect(page.locator('#translation-settings-status')).toContainText('Zapisano.');
  expect(commands[1]).toEqual(commands[0]);
  await expect(page.locator('#default-project-prompt')).toHaveValue('Newer unsent translation draft');
  expect((await read(page)).values.default_project_prompt).toBe('Confirmed old intent');
  await page.unroute('**' + endpoint);
  await presets(page);
  await page.locator('#settings-presets [onclick="openPresetForm()"]').click();
  await page.locator('#preset-name').fill('Original preset intent');
  await page.locator('#preset-prompt').fill('Original preset body');
  const presetCommands = [];
  await page.route('**' + endpoint, async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    presetCommands.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (presetCommands.length === 1) return route.abort();
    return route.fulfill({
      response
    });
  });
  await page.locator('[onclick="savePreset()"]').click();
  await expect(page.locator('#preset-settings-status')).toContainText('niepewny');
  await page.locator('#preset-name').fill('Newer preset draft');
  await page.locator('#preset-prompt').fill('Newer preset body');
  await page.reload();
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  await translationSection(page,'presets');
  await expect(page.locator('#preset-name')).toHaveValue('Newer preset draft');
  await page.locator('#preset-settings-status').getByRole('button', {
    name: 'Ponów ten sam zapis',
    exact: true
  }).click();
  await expect(page.locator('#preset-settings-status')).toContainText('Zapisano.');
  expect(presetCommands[1]).toEqual(presetCommands[0]);
  await expect(page.locator('#presets-form-view')).toBeVisible();
  await expect(page.locator('#preset-prompt')).toHaveValue('Newer preset body');
  const confirmedId = await page.locator('#preset-edit-id').inputValue();
  expect(confirmedId).not.toBe('');
  await page.unroute('**' + endpoint);
  await page.locator('[onclick="savePreset()"]').click();
  await expect(page.locator('#preset-settings-status')).toContainText('Zapisano.');
  const persisted = (await read(page)).values.PROMPT_PRESETS;
  expect(persisted).toHaveLength(presetCommands[0].values.PROMPT_PRESETS.length);
  expect(persisted.find(p => p.id === confirmedId)).toMatchObject({
    name: 'Newer preset draft',
    prompt: 'Newer preset body'
  });
});
test('settings ignore legacy commands and block foreign malformed nested envelopes without erasing them', async ({
  page
}) => {
  await start(page);
  const snapshot = await read(page);
  let posts = 0;
  await page.route('**' + endpoint, route => {
    if (route.request().method() === 'PATCH') posts++;
    return route.continue();
  });
  const legacy = JSON.stringify({
    command: {
      revision: snapshot.revision,
      operation_id: 'legacy-unknown-owner',
      values: {
        ...snapshot.values,
        default_project_prompt: 'Legacy intent'
      }
    }
  });
  await page.evaluate(legacy => sessionStorage.setItem('scriptneko-global-settings:1:general', legacy), legacy);
  await page.reload();
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  await expect(page.locator('#max-retries')).toBeEnabled();
  await expect(page.locator('#default-project-prompt')).not.toHaveValue('Legacy intent');
  for (const variant of ['owner', 'version', 'nested']) {
    const record = await page.evaluate(({
      snapshot,
      variant
    }) => {
      const scope = ScriptNekoBrowserScope.account(document),
        key = ScriptNekoBrowserScope.key(scope, 'global-settings-general', 1);
      const values = {
        ...snapshot.values
      };
      delete values.PROMPT_PRESETS;
      const pending = {
        kind: 'global-settings',
        section: 'general',
        editId: null,
        command: {
          revision: snapshot.revision,
          operation_id: 'synthetic-operation-1234',
          values
        }
      };
      if (variant === 'nested') pending.command.values.MAX_RETRIES = true;
      const raw = JSON.stringify({
        version: variant === 'version' ? 2 : 1,
        scope: variant === 'owner' ? ['another-installation', scope[1]] : scope,
        records: {
          pending,
          draft: null
        }
      });
      sessionStorage.setItem(key, raw);
      return {
        key,
        raw
      };
    }, {
      snapshot,
      variant
    });
    await page.reload();
    await openGlobalSettings(page);
  await translationSection(page,'defaults');
    await expect(page.locator('#global-settings-status')).toContainText('danych odzyskiwania poprzednich ustawień');
    await globalSection(page,'general');
    await expect(page.locator('#settings-general button[type="submit"]')).toBeDisabled();
    await expect(page.locator('#global-settings-status button')).toHaveCount(0);
    expect(await page.evaluate(key => sessionStorage.getItem(key), record.key)).toBe(record.raw);
  }
  expect(posts).toBe(0);
  expect(await page.evaluate(() => sessionStorage.getItem('scriptneko-global-settings:1:general'))).toBe(legacy);
});
test('newer draft typed during confirmed rejection keeps the journal across reload until explicit replacement', async ({
  page
}) => {
  await start(page);
  let release, command;
  await page.route('**' + endpoint, async route => {
    if (route.request().method() !== 'PATCH') return route.continue();
    command = route.request().postDataJSON();
    await new Promise(resolve => release = resolve);
    return route.fulfill({
      status: 409,
      json: {
        success: false,
        code: 'conflict',
        error: 'Synthetic settings conflict'
      }
    });
  });
  await page.locator('#default-project-prompt').fill('Rejected intent');
  await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
  await expect.poll(() => !!release).toBe(true);
  await page.locator('#default-project-prompt').fill('Newer draft during rejection');
  release();
  await expect(page.locator('#translation-settings-status')).toContainText('Synthetic settings conflict');
  const saved = await page.evaluate(() => JSON.parse(sessionStorage.getItem(ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document), 'global-settings-translation', 2))));
  expect(saved.records.pending.command).toEqual(command);
  expect(saved.records.draft.default_project_prompt).toBe('Newer draft during rejection');
  await page.unroute('**' + endpoint);
  await page.reload();
  await openGlobalSettings(page);
  await translationSection(page,'defaults');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Newer draft during rejection');
  await expect(page.locator('#translation-settings-status')).toContainText('nie ma potwierdzenia');
  await handleDialogs(page, d => d.accept());
  await page.locator('#translation-settings-status').getByRole('button', {
    name: 'Wczytaj ponownie',
    exact: true
  }).click();
  await expect(page.locator('#default-project-prompt')).not.toHaveValue('Newer draft during rejection');
});

test('General publishes only the port and preserves the dirty Translation CAS revision and draft',async({page})=>{
  await start(page);
  const before=await read(page),port=before.values.SERVER_PORT===65535?65534:before.values.SERVER_PORT+1;
  await globalSection(page,'general');await page.locator('#server-port').fill(String(port));
  await translationSection(page,'defaults');await page.locator('#default-project-prompt').fill('Dirty translation before port save');
  await globalSection(page,'general');
  const saved=page.waitForResponse(response=>response.url().endsWith(endpoint)&&response.request().method()==='PATCH');
  await page.locator('#settings-general button[type="submit"]').click();
  const receipt=await saved;expect(receipt.status()).toBe(200);
  expect(receipt.request().postDataJSON()).toMatchObject({revision:before.revision,values:{SERVER_PORT:port}});
  expect(Object.keys(receipt.request().postDataJSON().values)).toEqual(['SERVER_PORT']);
  await expect(page.locator('#global-settings-status')).toContainText('Zapisano.');
  const after=await read(page);expect(after.values.default_project_prompt).toBe(before.values.default_project_prompt);
  await translationSection(page,'defaults');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Dirty translation before port save');
  const conflict=page.waitForResponse(response=>response.url().endsWith(endpoint)&&response.request().method()==='PATCH');
  await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
  const rejected=await conflict;expect(rejected.status()).toBe(409);
  expect(rejected.request().postDataJSON().revision).toBe(before.revision);
  expect(Object.keys(rejected.request().postDataJSON().values).sort()).toEqual(['BATCH_DELAY','BATCH_SIZE','MAX_RETRIES','TIMEOUT_SECONDS','max_parallel','technical_prompt','default_project_prompt'].sort());
  await expect(page.locator('#translation-settings-status')).toContainText('Settings changed');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Dirty translation before port save');
  expect((await read(page)).revision).toBe(after.revision);
});

test('General v2 exact retry retains its newer port and the independent Translation v1 draft',async({page})=>{
  await start(page);const before=await read(page);
  const port=before.values.SERVER_PORT<65533?before.values.SERVER_PORT+1:65530,newer=port+1;
  await page.locator('#default-project-prompt').fill('Independent Translation draft');
  await globalSection(page,'general');await page.locator('#server-port').fill(String(port));
  const commands=[];let committed;
  await page.route('**'+endpoint,async route=>{
    if(route.request().method()!=='PATCH')return route.continue();
    commands.push(route.request().postDataJSON());const response=await route.fetch();
    committed=await response.json();
    if(commands.length===1)return route.abort();return route.fulfill({response});
  });
  await page.locator('#settings-general button[type="submit"]').click();
  await expect(page.locator('#global-settings-status')).toContainText('niepewny');
  await page.locator('#server-port').fill(String(newer));
  await translationSection(page,'defaults');
  await expect(page.locator('#settings-translation form.settings-form button[type="submit"]')).toBeDisabled();
  await page.locator('#default-project-prompt').fill('Newer independent Translation draft');
  await page.reload();await openGlobalSettings(page);await globalSection(page,'general');
  await expect(page.locator('#server-port')).toHaveValue(String(newer));
  await page.locator('#global-settings-status').getByRole('button',{name:'Ponów ten sam zapis',exact:true}).click();
  await expect(page.locator('#global-settings-status')).toContainText('Zapisano.');
  expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);expect(committed.replayed).toBe(true);
  await expect(page.locator('#server-port')).toHaveValue(String(newer));
  await translationSection(page,'defaults');
  await expect(page.locator('#default-project-prompt')).toHaveValue('Newer independent Translation draft');
  const journals=await page.evaluate(()=>{
    const scope=ScriptNekoBrowserScope.account(document);
    return Object.fromEntries([['general',2],['translation',2]].map(([owner,version])=>[owner,JSON.parse(sessionStorage.getItem(ScriptNekoBrowserScope.key(scope,'global-settings-'+owner,version)))]));
  });
  expect(journals.general.records.pending).toBeNull();
  expect(journals.general.records.draft).toEqual({SERVER_PORT:String(newer)});
  expect(journals.translation.records.draft.default_project_prompt).toBe('Newer independent Translation draft');
  expect(journals.translation.records.draft).not.toHaveProperty('SERVER_PORT');
  expect((await read(page)).values.SERVER_PORT).toBe(port);
});

test('the previous combined General v1 operation replays unchanged and migrates newer drafts once',async({page})=>{
  await start(page);
  const seeded=await page.evaluate(async endpoint=>{
    const snapshot=await scriptNekoApi.request(endpoint);
    const fields=['SERVER_PORT','max_parallel','BATCH_SIZE','MAX_RETRIES','TIMEOUT_SECONDS','BATCH_DELAY','technical_prompt','default_project_prompt'];
    const values=Object.fromEntries(fields.map(key=>[key,snapshot.values[key]]));
    values.default_project_prompt='Combined v1 confirmed intent';
    const command={revision:snapshot.revision,operation_id:scriptNekoApi.operationId(),values};
    const committed=await scriptNekoApi.request(endpoint,{method:'PATCH',json:command});
    const draft=Object.fromEntries(Object.entries(values).map(([key,value])=>[key,String(value)]));
    draft.default_project_prompt='Recovered newer Translation draft';draft.SERVER_PORT=String(values.SERVER_PORT<65535?values.SERVER_PORT+1:65534);
    const scope=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(scope,'global-settings-general',1);
    sessionStorage.setItem(key,JSON.stringify({version:1,scope,records:{pending:{kind:'global-settings',section:'general',editId:null,command},draft}}));
    return {command,committed,draft,key};
  },endpoint);
  const commands=[];await page.route('**'+endpoint,route=>{if(route.request().method()==='PATCH')commands.push(route.request().postDataJSON());return route.continue();});
  await page.reload();await openGlobalSettings(page);await globalSection(page,'general');
  await expect(page.locator('#server-port')).toHaveValue(seeded.draft.SERVER_PORT);
  await expect(page.locator('#settings-general button[type="submit"]')).toBeDisabled();
  await translationSection(page,'defaults');
  await expect(page.locator('#default-project-prompt')).toHaveValue(seeded.draft.default_project_prompt);
  await expect(page.locator('#settings-translation form.settings-form button[type="submit"]')).toBeDisabled();
  await globalSection(page,'general');
  const replay=page.waitForResponse(response=>response.url().endsWith(endpoint)&&response.request().method()==='PATCH');
  await page.locator('#global-settings-status').getByRole('button',{name:'Ponów ten sam zapis',exact:true}).click();
  const receipt=await(await replay).json();expect(receipt.replayed).toBe(true);expect(receipt.revision).toBe(seeded.committed.revision);
  expect(commands).toEqual([seeded.command]);
  await expect(page.locator('#global-settings-status')).toContainText('Zapisano.');
  const old=await page.evaluate(key=>JSON.parse(sessionStorage.getItem(key)),seeded.key);expect(old.records).toEqual({pending:null,draft:null});
  await page.reload();await openGlobalSettings(page);await globalSection(page,'general');
  await expect(page.locator('#server-port')).toHaveValue(seeded.draft.SERVER_PORT);
  await translationSection(page,'defaults');await expect(page.locator('#default-project-prompt')).toHaveValue(seeded.draft.default_project_prompt);
  expect(commands).toHaveLength(1);
});
