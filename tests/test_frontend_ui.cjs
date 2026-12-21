"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const {projectTab,projectTools}=require('./editor_ui_public.cjs');
const {globalSection}=require('./settings_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const pluginFixtureOrigin=process.env.SCRIPTNEKO_PLUGIN_UI_ORIGIN || 'http://127.0.0.1:20135';

const {
  test,
  expect,
  installTransport
} = require('./editor_ui_transport.cjs');
const {
  chooseFile,
  readCatalog
} = require('./editor_ui_files.cjs');
const {
  simulatePiP,
  openPiP,
  installPiPDocument,
  readEntries,
  selectedEntry,
  remoteEdit,
  draftRecords
} = require('./editor_ui_overlay.cjs');
test('plugin UI fixture composes the real localization bootstrap and read API',async({request})=>{
  for(const path of ['/', '/editor/MobileTest/', '/translator/MobileTest/']) {
    const response=await request.get(pluginFixtureOrigin+path);expect(response.status()).toBe(200);
    const html=await response.text();
    const bootstrap=html.match(/<script[^>]*id="scriptneko-localization-bootstrap"[^>]*>([\s\S]*?)<\/script>/);
    expect(bootstrap).not.toBeNull();
    const data=JSON.parse(bootstrap[1]);expect(typeof data.catalogs.en['common.close']).toBe('string');
  }
  const catalogue=await request.get(pluginFixtureOrigin+'/api/v1/localization?language=pl');
  expect(catalogue.status()).toBe(200);expect(catalogue.headers()['cache-control']).toBe('no-store');
  const data=await catalogue.json();expect(typeof data.catalogs.en['common.close']).toBe('string');expect(typeof data.catalogs.pl['common.close']).toBe('string');
  expect((await request.get(pluginFixtureOrigin+'/api/v1/localization?language=../../private')).status()).toBe(400);
});
// The fixture reuses one account across cases. Let the namespace disconnect
// drain before Playwright destroys the context and cancels in-flight polling.
test.afterEach(async ({ context }) => {
  for (const page of context.pages()) {
    await page.evaluate(async () => {
      const socket = window.scriptNekoTransportProbe?.socket();
      if (!socket?.connected) return;
      const closed = new Promise(resolve => socket.io.engine.once('close', resolve));
      socket.disconnect();
      await closed;
    });
  }
});
async function isolated(page, width = 390) {
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.fallback() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.waitForFunction(async () => typeof document.body !== 'undefined' && (await scriptNekoTestHTTP.current()));
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'dialogue.json');
}
async function fits(locator) {
  expect(await locator.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
}
async function durableChatGroup(page, name) {
  const result = await page.evaluate(name => scriptNekoTestHTTP.request('/chat/groups', 'POST', {
    name,
    member_ids: [],
    operation_id: scriptNekoApi.operationId()
  }), name);
  expect(result.success).toBe(true);
  await page.evaluate(async ({
    id,
    name
  }) => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatGroup(id, name);
  }, {
    id: result.group_id,
    name
  });
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  return result.group_id;
}
for (const action of ['message', 'create', 'patch', 'delete']) test(`K06d chat ${action} storage failure blocks its real transport and preserves retry`, async ({
  page
}) => {
  await isolated(page);
  if (action === 'create') {
    await page.evaluate(() => ScriptNekoEditor.actions.openChat());
    await page.locator('#chatw-newgroup-btn').click();
    await page.locator('#newgroup-name').fill('K06d durable creation');
  } else {
    await durableChatGroup(page, 'K06d storage ' + action);
    if (action === 'message') await page.locator('.sn-chat-window[data-active="true"] textarea').fill('K06d exact message');else {
      await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
      await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]')).toBeEnabled();
      if (action === 'patch') await page.locator('#managegroup-name').fill('K06d durable rename');
    }
  }
  const commands = [];
  await page.route('**/chat/**', route => {
    if (['POST', 'PATCH', 'DELETE'].includes(route.request().method())) commands.push({
      path: new URL(route.request().url()).pathname,
      method: route.request().method(),
      body: route.request().postDataJSON()
    });
    return route.continue();
  });
  await page.evaluate(() => {
    window.chatStorageAttempts = [];
    window.originalChatSetItem = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('scriptneko:chat-commands:')) {
        window.chatStorageAttempts.push(JSON.parse(value));
        throw Error('Fixture quota');
      }
      return window.originalChatSetItem.call(this, key, value);
    };
  });
  await handleDialogs(page, dialog => dialog.accept());
  const submit = page.locator(action === 'message' ? '.sn-chat-window[data-active="true"] .chatw-send' : action === 'create' ? '[onclick="ScriptNekoEditor.actions.submitNewGroup()"]' : action === 'patch' ? '[onclick="ScriptNekoEditor.actions.saveManageGroup()"]' : '#managegroup-delete-btn');
  await submit.click();
  const warning = page.locator(action === 'message'
    ? '.sn-chat-window[data-active="true"] .sn-chat-send-error[role="alert"]' : '#ed-toast');
  await expect(warning).toBeVisible();
  await expect(warning).toContainText('Keep this tab open');
  expect(commands).toHaveLength(0);
  const retained = await page.evaluate(() => Object.values(window.chatStorageAttempts.at(-1).records)[0]);
  await page.evaluate(() => {
    Storage.prototype.setItem = window.originalChatSetItem;
  });
  await submit.click();
  await expect.poll(() => commands.length).toBe(1);
  expect(commands[0]).toEqual({
    path: retained.path,
    method: retained.method,
    body: retained.body
  });
  await expect.poll(() => page.evaluate(() => Object.keys(scriptNekoTestStorage.chat().records).length)).toBe(0);
});
for (const defect of ['json', 'owner', 'version', 'nested']) test(`K06d chat ${defect} record is preserved and blocks the real send UI`, async ({
  page
}) => {
  await isolated(page);
  const group = await durableChatGroup(page, 'K06d invalid ' + defect);
  const evidence = await page.evaluate(({
    defect,
    group
  }) => {
    const key = ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document), 'chat-commands', 1);
    const saved = {
      version: 1,
      scope: ScriptNekoBrowserScope.account(document),
      records: {
        ['group:' + group]: {
          path: `/api/v1/projects/${scriptNekoTestHTTP.config().PROJECT_ID}/chat/groups/${group}/messages`,
          method: 'POST',
          body: {
            body: 'Protected original',
            operation_id: scriptNekoApi.operationId()
          }
        }
      }
    };
    if (defect === 'owner') saved.scope = ['different-installation', ScriptNekoBrowserScope.account(document)[1]];
    if (defect === 'version') saved.version = 9;
    if (defect === 'nested') saved.records['group:' + group].body.body = 123;
    const raw = defect === 'json' ? '{damaged' : JSON.stringify(saved);
    sessionStorage.setItem(key, raw);
    return {
      key,
      raw
    };
  }, {
    defect,
    group
  });
  const commands = [];
  await page.route('**/chat/**', route => {
    if (route.request().method() === 'POST') commands.push(route.request().postDataJSON());
    return route.continue();
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(async id => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatGroup(id, 'K06d invalid');
  }, group);
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('New message');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  const activeChat = page.locator('.sn-chat-window[data-active="true"]');
  await expect(activeChat.locator('.sn-chat-send-error[role="alert"]:visible')).toContainText('Keep this tab open');
  await expect(activeChat.locator('textarea')).toHaveValue('New message');
  expect(commands).toHaveLength(0);
  expect(await page.evaluate(key => sessionStorage.getItem(key), evidence.key)).toBe(evidence.raw);
});
test('K06d global DM retry survives a project change with the original HTTP intent', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoApi.result('/__fixture_relay', {
    method: 'POST',
    json: {}
  }));
  await page.evaluate(() => scriptNekoApi.request(`/api/v1/projects/${scriptNekoTestHTTP.config().PROJECT_ID}/members/2`, {
    method: 'PUT',
    responseType: 'empty'
  }));
  await page.evaluate(async () => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatUser(2, 'Fixture recipient');
  });
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  const commands = [];
  await page.route('**/chat/users/2/messages', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    commands.push({
      path: new URL(route.request().url()).pathname,
      body: route.request().postDataJSON()
    });
    if (commands.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    return route.continue();
  });
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('K06d global message');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toHaveAttribute('title', /Retry|Ponów/);
  const original = await page.evaluate(() => ({
    scope: ScriptNekoBrowserScope.account(document),
    project: scriptNekoTestHTTP.config().PROJECT_ID,
    key: ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document), 'chat-commands', 1)
  }));
  expect(original.scope).toHaveLength(2);
  await page.goto(origin+'/editor/RelayFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  expect(await page.evaluate(() => scriptNekoTestHTTP.config().PROJECT_ID)).not.toBe(original.project);
  await page.evaluate(async () => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatUser(2, 'Fixture recipient');
  });
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('K06d global message');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(await page.evaluate(() => ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document), 'chat-commands', 1))).toBe(original.key);
});
test('K06d historical chat commands stay untouched and are never replayed or assigned new IDs', async ({
  page
}) => {
  await isolated(page);
  const group = await durableChatGroup(page, 'K06d historical');
  const evidence = await page.evaluate(id => {
    const key = `scriptneko-chat:${scriptNekoTestHTTP.config().USER_ID}:${scriptNekoTestHTTP.config().PROJECT_ID}`;
    const raw = JSON.stringify({
      ['group:' + id]: {
        path: `/chat/groups/${id}/messages`,
        method: 'POST',
        body: {
          body: 'Historical message',
          operation_id: 'historical-operation'
        }
      }
    });
    sessionStorage.setItem(key, raw);
    return {
      key,
      raw
    };
  }, group);
  const sent = [];
  await page.route('**/chat/**', route => {
    if (route.request().method() === 'POST') sent.push(route.request().postDataJSON());
    return route.continue();
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(async id => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatGroup(id, 'K06d historical');
  }, group);
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
  expect(await page.evaluate(() => Object.keys(scriptNekoTestStorage.chat().records).length)).toBe(0);
  expect(sent).toHaveLength(0);
  expect(await page.evaluate(key => sessionStorage.getItem(key), evidence.key)).toBe(evidence.raw);
});
test('K06d chat lost ACK and auth denial retain the exact intent for receipt recovery', async ({
  page
}) => {
  await isolated(page);
  const id = await durableChatGroup(page, 'K06d denied retry'),
    sent = [];
  await page.route(`**/chat/groups/${id}/messages`, async route => {
    if (route.request().method() !== 'POST') return route.continue();
    sent.push(route.request().postDataJSON());
    if (sent.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    if (sent.length === 2) return route.fulfill({
      status: 403,
      json: {
        success: false,
        code: 'forbidden',
        error: 'Fixture chat access denied'
      }
    });
    return route.continue();
  });
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('K06d denied original');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toHaveAttribute('title', /Retry|Ponów/);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(async id => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatGroup(id, 'K06d denied retry');
  }, id);
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .sn-chat-send-error[role="alert"]:visible'))
    .toContainText('Fixture chat access denied');
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toHaveAttribute('title', /Retry|Ponów/);
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveJSProperty('readOnly', true);
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
  expect(sent).toHaveLength(3);
  expect(sent[1]).toEqual(sent[0]);
  expect(sent[2]).toEqual(sent[0]);
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(1);
});
test('K06d chat explicit discard preserves the text and requires confirmation about possible server effects', async ({
  page
}) => {
  await isolated(page);
  const id = await durableChatGroup(page, 'K06d explicit discard');
  await page.route(`**/chat/groups/${id}/messages`, route => route.request().method() === 'POST' ? route.fulfill({
    status: 409,
    json: {
      success: false,
      code: 'conflict',
      error: 'Fixture rejection'
    }
  }) : route.continue());
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Keep rejected message');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toHaveAttribute('title', /Retry|Ponów/);
  await handleDialogs(page, dialog => {
    expect(dialog.message()).toContain('does not undo');
    dialog.accept();
  }, {once:true});
  await page.locator('.sn-chat-window[data-active="true"] .chat-discard').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveJSProperty('readOnly', false);
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Keep rejected message');
  expect(await page.evaluate(() => Object.keys(scriptNekoTestStorage.chat().records).length)).toBe(0);
});
test('K06d chat account rotation keeps the former owner command without importing or replaying it', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoApi.result('/__fixture_relay', {
    method: 'POST',
    json: {}
  }));
  await page.evaluate(() => scriptNekoApi.request(`/api/v1/projects/${scriptNekoTestHTTP.config().PROJECT_ID}/members/2`, {
    method: 'PUT',
    responseType: 'empty'
  }));
  await page.evaluate(async () => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatUser(2, 'Recipient');
  });
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  const sent = [];
  await page.route('**/chat/users/*/messages', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    return route.abort();
  });
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Former owner command');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toHaveAttribute('title', /Retry|Ponów/);
  const original = await page.evaluate(() => {
    const key = ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document), 'chat-commands', 1);
    return {
      key,
      raw: sessionStorage.getItem(key),
      scope: ScriptNekoBrowserScope.account(document)
    };
  });
  await page.goto(origin+'/__fixture_relay_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(async () => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatUser(1, 'Administrator');
  });
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
  expect(await page.evaluate(() => Object.keys(scriptNekoTestStorage.chat().records).length)).toBe(0);
  expect(await page.evaluate(() => ScriptNekoBrowserScope.account(document)[1])).not.toBe(original.scope[1]);
  expect(await page.evaluate(key => sessionStorage.getItem(key), original.key)).toBe(original.raw);
  expect(sent).toHaveLength(1);
});
test('K06d chat late ACK cannot clear a newer captured draft or replace the pending intent', async ({
  page
}) => {
  await isolated(page);
  const id = await durableChatGroup(page, 'K06d newer draft');
  let held, release;
  const sent = [];
  await page.route(`**/chat/groups/${id}/messages`, async route => {
    if (route.request().method() !== 'POST') return route.continue();
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    held = true;
    await new Promise(resolve => release = resolve);
    return route.fulfill({
      response
    });
  });
  try {
    await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Original pending message');
    await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => {
      const input = document.querySelector('.sn-chat-window[data-active="true"] textarea');
      input.value = 'Newer captured draft';
      input.dispatchEvent(new Event('input', {
        bubbles: true
      }));
      ScriptNekoEditor.actions.insertChatEmoji('😀');
    });
    await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Newer captured draft');
    expect(await page.evaluate(id => scriptNekoTestStorage.chat().records['group:' + id].body.body, id)).toBe('Original pending message');
    release();
    await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
    await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Newer captured draft');
    expect(sent).toHaveLength(1);
    expect(sent[0].body).toBe('Original pending message');
    await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="close"]').click();
    await page.evaluate(id => ScriptNekoEditor.actions.selectChatGroup(id, 'K06d newer draft'), id);
    await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Newer captured draft');
  } finally {
    release?.();
  }
});
test('tasks, glossary, file drawer and settings retain keyboard and mobile layouts', async ({
  page
}, testInfo) => {
  test.setTimeout(120000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await isolated(page);
  for (const width of [360, 390, 1280]) for (const theme of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    if (width < 1024) {
      await page.locator('#mobile-files-toggle').click();
      await expect(page.locator('#editor-files')).toHaveAttribute('aria-modal', 'true');
      await fits(page.locator('#editor-files'));
      await page.keyboard.press('Escape');
      await expect(page.locator('#mobile-files-toggle')).toHaveAttribute('aria-expanded', 'false');
    }
    await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
    await page.locator('#tasks-new-btn').click();
    const title = `Task ${width} ${theme} ${testInfo.project.name} ${Date.now()}`;
    await page.locator('#tasks-new-title').fill(title);
    await page.locator('#tasks-new-body').fill('Literal <tag> '.repeat(40));
    await page.locator('#tasks-new-category').selectOption('typo');
    await fits(page.locator('#tasks-new-view'));
    await page.locator('[onclick="ScriptNekoEditor.actions.submitNewTask()"]').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    await page.locator('#tasks-detail-view .tasks-back-btn').click();
    await page.locator('#tasks-search').fill(title);
    // Compact desktop rows contain inline status/category controls. Open the
    // actual title action rather than clicking the row's geometric centre.
    await page.locator('.task-card').filter({
      hasText: title
    }).locator('.sn-task-title-button').click();
    await expect(page.locator('#tasks-detail-view')).toBeVisible();
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    await page.locator('#tasks-comment-input').fill('Reply <literal>');
    await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await expect(page.locator('#tasks-comments-list')).toContainText('Reply <literal>');
    await page.locator('#tasks-detail-status').selectOption('in_progress');
    await expect(page.locator('#tasks-detail-status')).toHaveValue('in_progress');
    await page.screenshot({
      path: testInfo.outputPath(`tasks-${width}-${theme}.png`)
    });
    await page.locator('#tasks-detail-view .tasks-back-btn').click();
    await expect(page.locator('#tasks-search')).toBeVisible();
    await projectTab(page,'editor',{keyboard:true});
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
    await expect(page.locator('#tasks-modal')).toBeHidden();
    await page.evaluate(() => ScriptNekoEditor.actions.openGlossary());
    await page.locator('#gls-term').fill(`Term ${width} ${theme}`);
    await page.locator('#gls-trans').fill('Translation <literal>');
    await expect(page.locator('#gls-term')).toHaveValue(`Term ${width} ${theme}`);
    await page.locator('#gls-submit-btn').click();
    await expect(page.locator('#glossary-list')).toContainText(`Term ${width} ${theme}`);
    const term = page.locator('.gls-item').filter({
      hasText: `Term ${width} ${theme}`
    });
    await term.locator('.gls-action-btn').first().click();
    await page.locator('#gls-trans').fill('Updated translation');
    await page.locator('#gls-submit-btn').click();
    await expect(term).toContainText('Updated translation');
    await handleDialogs(page, dialog => dialog.accept(), {once:true});
    await term.locator('.gls-action-del').click();
    await expect(term).toHaveCount(0);
    await fits(page.locator('#glossary-modal .modal-box'));
    await projectTab(page,'editor',{keyboard:true});
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
    await expect(page.locator('#glossary-modal')).toBeHidden();
  }
  await page.goto(origin + '/');
  for (const width of [360, 390, 1280]) for (const theme of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(theme => {
      document.documentElement.setAttribute('data-theme', theme);
      openSettings();
    }, theme);
    const modal = page.locator('#settings-modal');
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
    await expect(modal).toBeVisible();
    await expect(modal).not.toHaveAttribute('aria-modal', 'true');
    await globalSection(page,'plugins');
    await expect(modal.locator('#plugin-settings-list .sn-plugin-row').first()).toBeVisible();
    await fits(modal.locator('.modal').first());
    await page.screenshot({
      path: testInfo.outputPath(`settings-${width}-${theme}.png`)
    });
    const last = modal.locator('a[href]:visible, button:enabled:visible, input:enabled:visible, select:enabled:visible, textarea:enabled:visible, [tabindex="0"]:visible').last();
    // A settings page must let Tab leave its section. Headless Firefox
    // stays on the last control if the document has no next tab stop.
    const outside = await modal.evaluateHandle(el => {
      const after = document.createElement('button');
      after.type = 'button';
      after.textContent = 'After settings';
      el.after(after);
      return after;
    });
    try {
      await last.focus();
      await expect(last).toBeFocused();
      await page.keyboard.press('Tab');
      expect(await modal.evaluate(el => el.contains(document.activeElement))).toBe(false);
      expect(await outside.evaluate(el => el === document.activeElement)).toBe(true);
    } finally {
      await outside.evaluate(el => el.remove());
      await outside.dispose();
    }
    await modal.locator('button[data-v3-tab="projects"]').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'projects');
    await expect(modal).toBeHidden();
  }
  for (const [open, id] of [['openLogsModal', 'logs-modal'], ['openTemplateEditor', 'template-editor-modal']]) {
    await page.evaluate(open => window[open]('Fixture/dialogue.json'), open);
    await expect(page.locator('#' + id)).toHaveAttribute('aria-modal', 'true');
    await page.keyboard.press('Escape');
    await expect(page.locator('#' + id)).toBeHidden();
    await expect.poll(() => page.evaluate(() => document.body.style.overflow)).not.toBe('hidden');
  }
  expect(errors).toEqual([]);
});
test('switching mobile tabs releases inert before the next rendering frame', async ({
  page
}) => {
  await isolated(page, 390);
  await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'tasks');
  await expect(page.locator('#tasks-modal')).toBeVisible();
  await expect(page.locator('#tasks-modal')).not.toHaveAttribute('aria-modal', 'true');
  const state = await page.evaluate(async () => {
    const raf = window.requestAnimationFrame;
    window.requestAnimationFrame = () => 0;
    try {
      ScriptNekoEditor.actions.closeTasks();
      ScriptNekoEditor.actions.openGlossary();
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
      const input = document.getElementById('gls-term');
      input.focus();
      return {
        inert: !!input.closest('[inert]'),
        focused: document.activeElement === input
      };
    } finally {
      window.requestAnimationFrame = raf;
    }
  });
  expect(state).toEqual({
    inert: false,
    focused: true
  });
});
test('reopened desktop task tab preserves its creation draft and visible focus', async ({
  page
}) => {
  await isolated(page, 1280);
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
  const editorURL = page.url();
  await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'tasks');
  const tasksURL = page.url();
  await page.locator('#tasks-new-btn').click();
  await page.locator('#tasks-new-title').fill('Preserved task draft');
  await page.locator('#tasks-new-title').focus();
  await expect(page.locator('#tasks-new-title')).toBeFocused();
  // The current creation form is a real modal, so the sidebar is intentionally
  // inert. Browser history is the public route that can suspend this draft.
  await page.goBack();
  await expect(page).toHaveURL(editorURL);
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
  await expect(page.locator('#tasks-new-view')).toBeHidden();
  await page.goForward();
  await expect(page).toHaveURL(tasksURL);
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'tasks');
  await expect(page.locator('#tasks-new-view')).toBeVisible();
  await expect(page.locator('#tasks-new-title')).toHaveValue('Preserved task draft');
  expect(await page.evaluate(() => {
    const active = document.activeElement;
    return !!active?.isConnected && !active.closest('[hidden], [inert]') && active.getClientRects().length > 0;
  })).toBe(true);
});
test('AI and entry details discard late responses; file failure and empty file are usable', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket()?.disconnect());
  let finishAI;
  await page.route('**/api/v1/projects/*/translation-suggestions', route => new Promise(resolve => {
    finishAI = async () => {
      await route.fulfill({
        json: {
          success: true,
          translated: 'STALE AI'
        }
      });
      resolve();
    };
  }));
  await page.evaluate(() => {
    ScriptNekoEditor.actions.aiTranslate();
  });
  await expect.poll(() => !!finishAI).toBe(true);
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(1));
  await finishAI();
  await expect(page.locator('#ai-ta')).toHaveValue('');
  await expect(page.locator('#btn-ai-copy')).toBeDisabled();
  await expect(page.locator('#btn-ai-translate')).toBeEnabled();
  const file = await page.evaluate(async () => await scriptNekoTestHTTP.file());
  await page.route('**/documents/*/entries?*', route => route.abort());
  await page.evaluate(file => ScriptNekoEditor.actions.openFile(file.file_key), file);
  const placeholder = page.locator('#placeholder-area');
  await expect(placeholder.locator('strong')).toHaveText(file.file_key);
  await expect(placeholder).toContainText('Could not load this file.');
  const retry = placeholder.getByRole('button', {name: 'Retry', exact: true});
  await expect(retry).toBeEnabled();
  await expect(page.locator('#dialogue-view')).toBeHidden();
  await page.unroute('**/documents/*/entries?*');
  await page.route('**/documents/*/entries?*', route => route.fulfill({
    json: {
      success: true,
      dialogues: [],
      total: 0,
      snapshot: 'a'.repeat(64),
      offset: 0,
      next_offset: null
    }
  }));
  await retry.click();
  await expect(page.locator('#placeholder-area')).toContainText('No entries found');
  await page.unroute('**/documents/*/entries?*');
  await page.evaluate(file => ScriptNekoEditor.actions.openFile(file.file_key), file);
  await expect(page.locator('#dialogue-view')).toBeVisible();
});
test('translation backdrop keeps text geometry and scrolling at mobile widths', async ({
  page
}) => {
  await isolated(page);
  for (const width of [360, 390, 1280]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.locator('#tgt-ta').fill(('Long text [tag] {name} and words '.repeat(8) + '\n').repeat(8));
    await page.evaluate(() => {
      const ta = document.getElementById('tgt-ta');
      ta.scrollTop = 120;
      ta.dispatchEvent(new Event('scroll'));
    });
    const geometry = await page.evaluate(() => {
      const ta = document.getElementById('tgt-ta'),
        bd = document.getElementById('tgt-backdrop');
      const a = getComputedStyle(ta),
        b = getComputedStyle(bd);
      return {
        position: ta.scrollTop,
        scroll: Math.abs(ta.scrollTop - bd.scrollTop),
        font: a.fontSize === b.fontSize,
        line: a.lineHeight === b.lineHeight,
        spacing: a.letterSpacing === b.letterSpacing,
        width: Math.abs(ta.getBoundingClientRect().width - bd.getBoundingClientRect().width)
      };
    });
    // Firefox can quantize textarea and backdrop scroll offsets differently.
    // They must agree to within half a CSS pixel.
    const {position, scroll, ...dimensions} = geometry;
    expect(position).toBeGreaterThan(0);
    expect(scroll).toBeLessThan(0.5);
    expect(dimensions).toEqual({
      font: true,
      line: true,
      spacing: true,
      width: 0
    });
  }
});
test('browser overlay closes promptly offline and restores its unsaved draft', async ({
  page
}) => {
  await installPiPDocument(page);
  await page.addInitScript(simulatePiP);
  await isolated(page, 1280);
  await page.evaluate(() => scriptNekoTransportProbe.socket()?.disconnect());
  await page.route('**/api/v1/projects/*/documents/*/entries/*', route => route.abort());
  const open = () => openPiP(page);
  const popup = await open();
  await popup.locator('#ov-tgt').fill('Offline overlay draft');
  // PiP uses its browser caption; the HTML close button belongs to frameless standalone windows.
  await popup.close();
  await expect(page.locator('#tgt-ta')).toHaveValue('Offline overlay draft');
  expect(await page.evaluate(() => Object.values(scriptNekoTestStorage.editor().records)[0].content)).toBe('Offline overlay draft');
  const reopened = await open();
  await expect(reopened.locator('#ov-tgt')).toHaveValue('Offline overlay draft');
  await reopened.close();
});
async function overlayEditing(page, { live = false } = {}) {
  await installPiPDocument(page);
  await page.addInitScript(simulatePiP);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.context().on('page', popup => popup.on('pageerror', error => errors.push(error.message)));
  // No HWND discovery or OS command is allowed in these browser tests.
  await page.context().route('**/local-overlay-windows{,/**}', route => {
    const body = route.request().postDataJSON(),
      window_id = 'a'.repeat(32);
    return route.fulfill({
      json: body.action ? {
        success: true,
        window_id,
        ...body
      } : {
        success: true,
        window_id,
        title: `ScriptNeko Overlay [${window_id}]`
      }
    });
  });
  await isolated(page, 1280);
  if (live) await installTransport(page.context());
  while (await page.locator('#btn-prev').isEnabled()) await page.locator('#btn-prev').click();
  async function open() {
    const opening = page.waitForEvent('popup', {
      timeout: 10000
    });
    // The compact overlay chooser exposes native and browser modes only.
    // Keep the dedicated browser-window lifecycle covered through its public
    // compatibility action, which is also used by the browser fallback.
    await page.evaluate(() => ScriptNekoEditor.actions.openStandaloneOverlayWindow());
    const popup = await opening;
    await popup.waitForLoadState('load');
    await popup.waitForFunction(() => document.getElementById('ov-tgt')?.dataset.entryId);
    await expect(popup.locator('#ov-tgt')).toBeVisible();
    await expect(popup.locator('#ov-counter')).toHaveText('1 / 2');
    await popup.locator('#ov-gear').click();
    await popup.locator('#ov-set-frameless').check();
    await popup.locator('#ov-settings-close').click();
    await expect(popup.locator('#ov-gear')).toHaveAttribute('aria-expanded', 'false');
    await expect(popup.locator('#ov-settings')).toBeHidden();
    if (live) {
      // A rendered entry does not imply that entry_updated is subscribed yet.
      for (const windowPage of [page, popup]) {
        await expect.poll(() => windowPage.evaluate(() =>
          scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
      }
    }
    return popup;
  }
  return {
    open,
    errors
  };
}
async function closeOverlayByButton(popup) {
  // Firefox can destroy the popup before acknowledging the pointer action.
  // Verify a real button click in the surviving opener as well as the close.
  const opener = await popup.opener();
  const button = popup.locator('#ov-close');
  await opener.evaluate(() => { delete window.overlayCloseClicked; });
  await button.evaluate(node => node.addEventListener('click', event => {
    if (event.isTrusted) window.opener.overlayCloseClicked = true;
  }, {capture:true,once:true}));
  await Promise.all([
    popup.waitForEvent('close', {timeout: 5000}),
    button.click({noWaitAfter:true}).catch(error => {
      if (!popup.isClosed() || !error.message.includes('Target page, context or browser has been closed')) throw error;
    })
  ]);
  expect(await opener.evaluate(() => window.overlayCloseClicked)).toBe(true);
}
test('overlay editing: standalone offline draft survives closing and reopening without changing parent draft', async ({
  page
}) => {
  const {
    open,
    errors
  } = await overlayEditing(page);
  const parent = 'Independent parent draft ' + Date.now();
  const entryId = (await selectedEntry(page)).id;
  await page.evaluate(entry_id => scriptNekoApi.request('/__fixture_edit_outage', {
    json: {
      entry_id,
      enabled: true
    }
  }), entryId);
  await page.context().route('**/api/v1/projects/*/documents/*/entries/*', route => route.request().method() === 'PATCH' ? route.abort() : route.continue());
  let popup;
  try {
    popup = await open();
    const count = page.context().pages().length;
    await page.evaluate(() => ScriptNekoEditor.actions.openStandaloneOverlayWindow());
    expect(page.context().pages()).toHaveLength(count);
    // Type in the parent after opening: these are two independently owned drafts.
    await page.bringToFront();
    await page.locator('#tgt-ta').fill(parent);
    // Include real offline behavior; the server fixture also rejects any unload
    // keepalive queued until after reconnection or sent outside browser routing.
    await page.context().setOffline(true);
    const draft = 'Standalone offline draft ' + Date.now();
    await popup.bringToFront();
    await popup.locator('#ov-tgt').fill(draft);
    expect(Number(await popup.locator('#ov-tgt').getAttribute('data-entry-id'))).toBe(entryId);
    expect((await draftRecords(popup))[entryId]?.content).toBe(draft);
    await popup.locator('#ov-tgt').press('Control+Enter');
    await expect.poll(async () => (await draftRecords(popup))[entryId]?.request?.operation_id).toMatch(/^[a-f0-9]{32}$/);
    const attempt = (await draftRecords(popup))[entryId].request.operation_id;
    await closeOverlayByButton(popup);
    await expect(page.locator('#tgt-ta')).toHaveValue(parent);
    await page.context().setOffline(false);
    popup = await open();
    await expect(popup.locator('#ov-tgt')).toHaveValue(draft);
    expect((await draftRecords(popup))[entryId].request.operation_id).toBe(attempt);
    expect((await draftRecords(page))[entryId].content).toBe(parent);
    await page.evaluate(entry_id => scriptNekoApi.request('/__fixture_edit_outage', {
      json: {
        entry_id,
        enabled: false
      }
    }), entryId);
    await page.context().unroute('**/api/v1/projects/*/documents/*/entries/*');
    await popup.bringToFront();
    const target = popup.locator('#ov-tgt');
    await target.focus();
    await expect(target).toBeFocused();
    const saved = popup.waitForResponse(response => response.request().method() === 'PATCH'
      && new URL(response.url()).pathname.endsWith('/entries/' + entryId));
    await target.press('Control+Enter');
    expect((await saved).status()).toBe(200);
    await expect(target).toHaveAttribute('data-dirty', '0');
    await expect(page.locator('#tgt-ta')).toHaveValue(parent);
    await test.step('close the acknowledged popup', () => closeOverlayByButton(popup));
    popup = await test.step('open after acknowledged close', () => open());
    await expect(popup.locator('#ov-tgt')).toHaveValue(draft);
    expect((await draftRecords(popup))[entryId]).toBeUndefined();
    expect(errors).toEqual([]);
  } finally {
    if (popup && !popup.isClosed()) await popup.close();
    await page.context().setOffline(false);
    if (!page.isClosed()) await page.evaluate(entry_id => scriptNekoApi.request('/__fixture_edit_outage', {
      json: {
        entry_id,
        enabled: false
      }
    }), entryId);
  }
});
test('overlay editing: standalone save and navigation keep each translation bound to its own entry', async ({
  page
}) => {
  const {
    open,
    errors
  } = await overlayEditing(page, { live: true });
  // A superseded refresh can finish without publishing editor:file-selected.
  // Track actual popup reads from startup, before open() returns the window.
  const context = page.context(), reads = new Set();
  const observe = request => {
    if (request.method() === 'GET' && /\/(files|entries)$/.test(new URL(request.url()).pathname) &&
        request.frame().page() !== page) reads.add(request);
  };
  const settle = request => reads.delete(request);
  context.on('request', observe);
  context.on('requestfinished', settle);
  context.on('requestfailed', settle);
  let popup;
  const first = 'Overlay first ' + Date.now(),
    second = 'Overlay second ' + Date.now();
  try {
    popup = await open();
    await popup.bringToFront();
    await popup.locator('#ov-tgt').fill(first);
    await popup.locator('#ov-tgt').press('Control+Enter');
    await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-dirty', '0');
    await expect(page.locator('#tgt-ta')).toHaveValue(first, {
      timeout: 10000
    });
    await popup.locator('#ov-next').click();
    await expect(popup.locator('#ov-counter')).toHaveText('2 / 2');
    await popup.bringToFront();
    await popup.locator('#ov-tgt').fill(second);
    await popup.locator('#ov-prev').click();
    await expect(popup.locator('#ov-tgt')).toHaveValue(first);
    await expect.poll(async () => (await readEntries(popup))[1].target_text).toBe(second);
    await popup.waitForFunction(() => document.documentElement.dataset.editorReady === 'true' &&
      document.getElementById('sync-btn')?.getAttribute('aria-busy') === 'false');
    await expect.poll(() => reads.size).toBe(0);
    await popup.reload();
    await popup.waitForFunction(() => document.getElementById('ov-tgt')?.dataset.entryId);
    await expect(popup.locator('#ov-tgt')).toHaveValue(first);
    await popup.locator('#ov-next').click();
    await expect(popup.locator('#ov-tgt')).toHaveValue(second);
    expect(errors).toEqual([]);
  } finally {
    context.off('request', observe);
    context.off('requestfinished', settle);
    context.off('requestfailed', settle);
    if (popup) await popup.close();
  }
});
test('overlay editing: committed parent changes update a focused clean popup and preserve its independent draft', async ({
  page
}) => {
  const {
    open,
    errors
  } = await overlayEditing(page, { live: true });
  const popup = await open();
  try {
    const entryId = Number(await popup.locator('#ov-tgt').getAttribute('data-entry-id'));
    const saved = 'Parent saved ' + Date.now();
    await page.bringToFront();
    await page.locator('#tgt-ta').fill(saved);
    expect((await draftRecords(page))[entryId]?.content).toBe(saved);
    await popup.bringToFront();
    await popup.locator('#ov-tgt').focus();
    await expect(page.locator('#save-indicator')).toHaveClass('save-indicator saved');
    await expect(popup.locator('#ov-tgt')).toHaveValue(saved, {
      timeout: 10000
    });
    await popup.route('**/api/v1/projects/*/documents/*/entries/*', route => route.abort());
    await popup.bringToFront();
    await popup.locator('#ov-tgt').fill('Independent popup draft');
    await page.bringToFront();
    await page.locator('#tgt-ta').fill('New committed parent value');
    await expect(page.locator('#save-indicator')).toHaveClass('save-indicator saved');
    await expect.poll(async () => (await draftRecords(popup))[entryId]?.remote?.target_text).toBe('New committed parent value');
    await expect(popup.locator('#ov-tgt')).toHaveValue('Independent popup draft');
    expect((await draftRecords(popup))[entryId].content).toBe('Independent popup draft');
    expect(errors).toEqual([]);
  } finally {
    await popup.close();
  }
});
test('overlay editing: failed save is visible and a late reply does not change the next entry', async ({
  page
}) => {
  const {
    open,
    errors
  } = await overlayEditing(page);
  const popup = await open();
  let release,
    held = false;
  try {
    const entryId = Number(await popup.locator('#ov-tgt').getAttribute('data-entry-id'));
    await popup.route('**/api/v1/projects/*/documents/*/entries/*', route => route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Fixture save unavailable',
        code: 'unavailable'
      }
    }), {
      times: 1
    });
    await popup.locator('#ov-tgt').fill('Retained after error');
    await popup.locator('#ov-tgt').press('Control+Enter');
    await expect(popup.locator('#ov-status')).toContainText(/failed|nie.*zapis/i);
    await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-dirty', '1');
    await popup.route('**/api/v1/projects/*/documents/*/entries/*', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await popup.locator('#ov-tgt').press('Control+Enter');
    await expect.poll(() => held).toBe(true);
    await popup.locator('#ov-tgt').fill('Newer first-entry draft');
    await popup.locator('#ov-next').click();
    const next = await popup.locator('#ov-tgt').inputValue();
    const nextId = await popup.locator('#ov-tgt').getAttribute('data-entry-id');
    release();
    await popup.unrouteAll({
      behavior: 'wait'
    });
    await expect(popup.locator('#ov-tgt')).toHaveValue(next);
    await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-entry-id', nextId);
    await expect.poll(async () => (await readEntries(popup)).find(row => row.id === entryId)?.target_text).toBe('Newer first-entry draft');
    await popup.locator('#ov-prev').click();
    await expect(popup.locator('#ov-tgt')).toHaveValue('Newer first-entry draft');
    expect(errors).toEqual([]);
  } finally {
    release?.();
    await popup.close();
  }
});
test('overlay keyboard settings: low popup scrolls controls and restores focus without losing translation', async ({
  page
}, info) => {
  const {
    open,
    errors
  } = await overlayEditing(page);
  const popup = await open();
  try {
    await popup.setViewportSize({
      width: 320,
      height: 240
    });
    await popup.bringToFront();
    const gear = popup.locator('#ov-gear');
    await gear.focus();
    await popup.keyboard.press('Enter');
    await expect(gear).toHaveAttribute('aria-expanded', 'true');
    await popup.keyboard.press('Tab');
    await expect(popup.locator('#ov-close')).toBeFocused();
    await popup.keyboard.press('Tab');
    // Firefox also puts the scrollable settings container in the tab order.
    if (await popup.locator('#ov-settings').evaluate(el => el === document.activeElement)) await popup.keyboard.press('Tab');
    await expect(popup.locator('#ov-settings-close')).toBeFocused();
    await popup.keyboard.press('Tab');
    await expect(popup.locator('#ov-set-speaker')).toBeFocused();
    await popup.keyboard.press('Space');
    await expect(popup.locator('#ov-set-speaker')).not.toBeChecked();
    // Reach the last option with real tab navigation, including the sliders.
    for (let i = 0; i < 8; i++) await popup.keyboard.press('Tab');
    await expect(popup.locator('#ov-set-collapse-header')).toBeFocused();
    expect(await popup.locator('#ov-set-collapse-header').evaluate(el => {
      const r = el.getBoundingClientRect();
      return r.top >= 0 && r.bottom <= innerHeight;
    })).toBe(true);
    await popup.keyboard.press('Space');
    await popup.keyboard.press('Escape');
    await expect(gear).toBeFocused();
    await expect(gear).toHaveAttribute('aria-expanded', 'false');
    await expect(popup.locator('#ov-settings')).toBeHidden();
    await popup.locator('#ov-next').focus();
    await popup.keyboard.press('Space');
    await expect(popup.locator('#ov-counter')).toHaveText('2 / 2');
    await popup.locator('#ov-prev').focus();
    await popup.keyboard.press('Enter');
    await expect(popup.locator('#ov-counter')).toHaveText('1 / 2');
    const target = popup.getByRole('textbox', {
      name: /Translation|Tłumaczenie/
    });
    await target.fill('Keyboard overlay ' + Date.now());
    await popup.keyboard.press('Control+Enter');
    await expect(target).toHaveAttribute('data-dirty', '0');
    await expect(target).toBeFocused();
    await popup.screenshot({
      path: info.outputPath('overlay-keyboard-low.png')
    });
    expect(errors).toEqual([]);
  } finally {
    await popup.close();
  }
});
for (const standalone of [true, false]) test(`overlay conflict keyboard: real rejection and all resolutions standalone=${standalone}`, async ({
  page
}, info) => {
  await page.context().addInitScript(() => {
    const show = HTMLDialogElement.prototype.showModal;
    let count = 0;
    window.scriptNekoOverlayDialogProbe = () => count;
    HTMLDialogElement.prototype.showModal = function () {
      if (this.id === 'edit-conflict-dialog') ++count;
      return show.call(this);
    };
  });
  const {
    open,
    errors
  } = await overlayEditing(page);
  let popup;
  if (standalone) popup = await open();else {
    await page.locator('#hook-toolbar-badge').click();
    if(!await page.locator('#hook-launcher').evaluate(node=>node.open))await page.locator('#hook-launcher > summary').click();
    await page.locator('#launch-open-overlay').check();
    await page.locator('[onclick="ScriptNekoEditor.actions.closeHookSettings()"] ').first().click();
    popup = await openPiP(page);
  }
  const owner = standalone ? popup : page;
  try {
    await popup.setViewportSize({
      width: 360,
      height: 240
    });
    await popup.bringToFront();
    await owner.evaluate(() => scriptNekoTransportProbe.socket()?.disconnect());
    // Pause this page's debounce only; the remote command and browser input
    // still use their real HTTP/DOM contracts. No private autosave cancellation.
    const fixtureClock = new Date('2026-01-01T00:00:00Z');
    await owner.clock.install({
      time: fixtureClock
    });
    await owner.clock.pauseAt(new Date(fixtureClock.getTime() + 1000));
    let entry = await selectedEntry(owner);
    const local = 'Local <literal> ' + 'long-unbroken-text'.repeat(18),
      remote = 'Remote <literal> ' + Date.now();
    await popup.locator('#ov-tgt').fill(local);
    entry = await remoteEdit(owner, entry, remote);
    await popup.locator('#ov-tgt').press('Control+Enter');
    const dialog = popup.locator('#edit-conflict-dialog');
    await expect(dialog).toBeVisible();
    expect(await popup.evaluate(() => scriptNekoOverlayDialogProbe())).toBe(1);
    await expect(dialog).toHaveAccessibleName(/Save conflict/);
    await expect(dialog.locator('pre').first()).toHaveText(local);
    await expect(dialog.locator('pre').last()).toHaveText(remote);
    await popup.screenshot({
      path: info.outputPath(`overlay-conflict-open-${standalone}.png`)
    });
    await expect.poll(() => popup.evaluate(() => document.styleSheets.length)).toBeGreaterThan(0);
    await fits(dialog);
    expect(await dialog.evaluate(el => {
      const r = el.getBoundingClientRect();
      return r.top >= 0 && r.bottom <= innerHeight;
    })).toBe(true);
    const back = dialog.getByRole('button', {
      name: 'Continue editing',
      exact: true
    });
    await expect(back).toBeFocused();
    await popup.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(popup.locator('#ov-tgt')).toBeFocused();
    await expect(popup.locator('#ov-tgt')).toHaveValue(local);
    await popup.keyboard.press('Control+Enter');
    await expect(back).toBeFocused();
    await back.press('Enter');
    await expect(popup.locator('#ov-tgt')).toBeFocused();
    await popup.keyboard.press('Control+Enter');
    await expect(back).toBeFocused();
    await popup.keyboard.press('Shift+Tab');
    await expect(dialog.getByRole('button', {
      name: 'Load server version',
      exact: true
    })).toBeFocused();
    await popup.keyboard.press('Space');
    await expect(dialog).toHaveCount(0);
    await expect(popup.locator('#ov-tgt')).toHaveValue(remote);
    await expect(popup.locator('#ov-tgt')).toBeFocused();
    await popup.locator('#ov-tgt').fill('Explicit local resolution');
    await remoteEdit(owner, entry, 'Second remote');
    await popup.keyboard.press('Control+Enter');
    await expect(back).toBeFocused();
    await popup.keyboard.press('Shift+Tab');
    await popup.keyboard.press('Shift+Tab');
    await expect(dialog.getByRole('button', {
      name: 'Keep my text and retry the save',
      exact: true
    })).toBeFocused();
    await popup.screenshot({
      path: info.outputPath(`overlay-conflict-${standalone}.png`)
    });
    await popup.keyboard.press('Enter');
    await expect(dialog).toHaveCount(0);
    await expect(popup.locator('#ov-tgt')).toBeFocused();
    await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-dirty', '0');
    expect((await readEntries(owner)).find(row => row.id === entry.id).target_text).toBe('Explicit local resolution');
    expect(await popup.evaluate(() => scriptNekoOverlayDialogProbe())).toBe(4);
    if (!standalone) {
      // Main-editor saves still own their conflict even with PiP open.
      entry = await selectedEntry(page);
      await page.bringToFront();
      await page.locator('#tgt-ta').fill('Main editor independent attempt');
      await remoteEdit(page, entry, 'Third remote');
      await page.clock.runFor(1000);
      await expect(page.locator('#edit-conflict-dialog')).toBeVisible();
      await expect(popup.locator('#edit-conflict-dialog')).toHaveCount(0);
      await page.keyboard.press('Escape');
      await expect(page.locator('#tgt-ta')).toBeFocused();
    }
    expect(errors).toEqual([]);
  } finally {
    await popup.close();
  }
});
test('theme action bindings remain available after extracting host modules', async ({
  page
}) => {
  await isolated(page, 1280);
  for (const url of ['/editor/Fixture/', '/', '/translator/Fixture/']) {
    await page.goto((process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136') + url);
    if (url.startsWith('/editor/')) await page.evaluate(() => scriptNekoTestDOM.ready());
    const missing = await page.evaluate(() => {
      const names = new Set();
      for (const element of document.querySelectorAll('*')) for (const attribute of element.attributes) {
        if (!attribute.name.startsWith('on')) continue;
        for (const match of attribute.value.matchAll(/(?<![.\w])([A-Za-z_$][\w$]*)\s*\(/g)) {
          if (!['if', 'for', 'while', 'switch', 'function', 'catch'].includes(match[1])) names.add(match[1]);
        }
      }
      return [...names].filter(name => {
        try {
          return typeof eval(name) !== 'function';
        } catch {
          return true;
        }
      });
    });
    expect(missing, url).toEqual([]);
  }
});
async function fileGroupSettings(page) {
  await projectTools(page);
  await expect(page.locator('#new-group-name')).toBeEnabled();
}
test('file groups create, rename preserving ID, cancel and delete across mobile themes', async ({
  page
}, testInfo) => {
  test.setTimeout(120000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await isolated(page);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  for (const [width, height, theme] of [[360, 800, 'dark'], [390, 844, 'light'], [844, 390, 'dark'], [1280, 900, 'light']]) {
    await page.setViewportSize({
      width,
      height
    });
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    await fileGroupSettings(page);
    const name = `QA ${width} "Bob's" <img src=x onerror=alert(1)> ` + 'LongName'.repeat(8);
    await page.locator('#new-group-name').fill(name);
    await page.locator('#group-file-selector input[value="dialogue.json"]').check();
    await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
    const row = page.locator('.group-row').filter({
      hasText: name
    });
    await expect(row).toHaveCount(1);
    const identity = await row.getAttribute('data-group-id');
    await expect(row.locator('img')).toHaveCount(0);
    await row.locator('button').first().click();
    await expect(page.locator('#new-group-name')).toHaveValue(name);
    await expect(page.locator('#group-file-selector input[value="dialogue.json"]')).toBeChecked();
    await page.locator('#group-cancel-edit').click();
    await expect(page.locator('#new-group-name')).toHaveValue('');
    await row.locator('button').first().click();
    await page.locator('#new-group-name').fill(name + ' renamed');
    await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
    const updated = page.locator(`.group-row[data-group-id="${identity}"]`);
    await expect(updated.locator('.group-row-name')).toHaveText(name + ' renamed');
    await fits(page.locator('#settings-pane-groups'));
    await fits(updated);
    if (width === 390) await page.screenshot({
      animations: 'disabled',
      path: testInfo.outputPath('file-groups-mobile-light.png')
    });
    await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
    if (width < 960) await page.locator('#mobile-files-toggle').click();
    const header = page.locator(`#ghd-${identity}`);
    await header.focus();
    await page.keyboard.press('Enter');
    await expect(header).toHaveAttribute('aria-expanded', 'true');
    await page.evaluate(() => ScriptNekoEditor.actions.refreshFileGroups());
    await expect(header).toHaveAttribute('aria-expanded', 'true');
    await page.locator(`#gfiles-${identity} .file-item`).click();
    await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.file()).file_key)).toBe('dialogue.json');
    if (width < 960) await page.keyboard.press('Escape');
    await fileGroupSettings(page);
    await updated.locator('button').last().click();
    await expect(updated).toHaveCount(0);
    await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
  }
  expect(errors).toEqual([]);
});
test('file group stale reads, failures and late writes cannot own a reopened form', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  let releaseRead;
  let heldRead;
  await page.route('**/file-groups', async route => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch();
    heldRead = true;
    await new Promise(resolve => releaseRead = resolve);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    ScriptNekoEditor.actions.openSettingsModal();
    if (document.getElementById('settings-pane-groups').hidden) document.querySelector('[data-project-settings-tab="tools"]').click();
  });
  await expect.poll(() => heldRead).toBe(true);
  await expect(page.locator('#new-group-name')).toBeDisabled();
  await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
  await fileGroupSettings(page);
  await page.locator('#new-group-name').fill('New draft');
  const staleRead=page.waitForResponse(response=>response.url().endsWith('/file-groups')&&response.request().method()==='GET');
  releaseRead();
  await (await staleRead).finished();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await expect(page.locator('#new-group-name')).toHaveValue('New draft');
  let releaseSave;
  let heldSave;
  await page.route('**/file-groups', async route => {
    const response = await route.fetch();
    heldSave = true;
    await new Promise(resolve => releaseSave = resolve);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.locator('#group-file-selector input[value="dialogue.json"]').check();
  await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
  await expect.poll(() => heldSave).toBe(true);
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]')).toBeDisabled();
  await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
  await fileGroupSettings(page);
  await page.locator('#new-group-name').fill('Keep this later draft');
  const written = page.waitForResponse(response => response.url().endsWith('/file-groups') && response.request().method() === 'POST');
  releaseSave();
  await written;
  await expect(page.locator('.group-row').filter({hasText:'New draft'})).toHaveCount(1);
  await expect(page.locator('#new-group-name')).toHaveValue('Keep this later draft');
  await page.locator('.group-row').filter({
    hasText: 'New draft'
  }).locator('button').last().click();
  await expect(page.locator('.group-row').filter({
    hasText: 'New draft'
  })).toHaveCount(0);
  await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
  await page.route('**/file-groups', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic load failure'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => {
    ScriptNekoEditor.actions.openSettingsModal();
    if (document.getElementById('settings-pane-groups').hidden) document.querySelector('[data-project-settings-tab="tools"]').click();
  });
  await expect(page.locator('#groups-settings-list')).toContainText('Synthetic load failure');
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]')).toBeDisabled();
  await page.locator('#groups-settings-list button').click();
  await expect(page.locator('#new-group-name')).toBeEnabled();
  await page.locator('#new-group-name').fill('Keep after failed save');
  await page.route('**/file-groups', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic save failure'
    }
  }), {
    times: 1
  });
  await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
  await expect(page.locator('#new-group-name')).toBeEnabled();
  await expect(page.locator('#new-group-name')).toHaveValue('Keep after failed save');
});
test('file group missing and quoted paths remain literal and retain their click target', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  // Document keys must be portable Windows/Linux paths; < and > are reserved.
  const key = "Bob's & literal.json";
  const result = await page.evaluate(key => scriptNekoTestHTTP.request('/file-groups', 'POST', {
    name: 'Quoted path',
    file_keys: [key],
    operation_id: scriptNekoApi.operationId()
  }), key);
  expect(result.success, result.error).toBe(true);
  await fileGroupSettings(page);
  await page.locator('.group-row').filter({
    hasText: 'Quoted path'
  }).locator('button').first().click();
  await expect(page.locator('#group-file-selector input:checked')).toHaveValue(key);
  await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
  await expect(page.locator('#new-group-name')).toHaveValue('');
  await page.evaluate(() => ScriptNekoEditor.actions.closeSettingsModal());
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFileGroups());
  await page.locator('#mobile-files-toggle').click();
  await page.locator(`#ghd-${result.group_id}`).click();
  const file = (await readCatalog(page)).find(file => file.file_key === key);
  const expectedPath = file?.document_id ? `/documents/${file.document_id}/entries` : '/workflow/resolve';
  const resolution = page.waitForRequest(request => new URL(request.url()).pathname.endsWith(expectedPath) && request.method() === (file?.document_id ? 'GET' : 'POST'));
  await page.locator(`#gfiles-${result.group_id} .file-item`).click();
  const request = await resolution;
  if (!file?.document_id) expect(request.postDataJSON()).toEqual({
    file_key: key
  });
  await expect(page.locator('#mobile-current-file')).toHaveText(key);
  await page.evaluate(id => scriptNekoTestHTTP.request(`/file-groups/${id}`, 'DELETE', {
    revision: 1,
    operation_id: scriptNekoApi.operationId()
  }), result.group_id);
});
test('file group sidebar discards a late snapshot after a newer read', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  let release;
  let waiting;
  await page.route('**/file-groups', async route => {
    waiting = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      json: {
        success: true,
        groups: [{
          id: 999999,
          group_name: 'Stale snapshot',
          file_keys: []
        }]
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldSidebarRead = ScriptNekoEditor.actions.refreshFileGroups();
  });
  await expect.poll(() => waiting).toBe(true);
  const saved = await page.evaluate(() => scriptNekoTestHTTP.request('/file-groups', 'POST', {
    name: 'Current snapshot',
    file_keys: ['dialogue.json'],
    operation_id: scriptNekoApi.operationId()
  }));
  expect(saved.success).toBe(true);
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFileGroups());
  await expect(page.locator('#groups-sidebar')).toContainText('Current snapshot');
  release();
  await page.evaluate(() => window.oldSidebarRead);
  await expect(page.locator('#groups-sidebar')).toContainText('Current snapshot');
  await expect(page.locator('#groups-sidebar')).not.toContainText('Stale snapshot');
  await page.evaluate(id => scriptNekoTestHTTP.request(`/file-groups/${id}`, 'DELETE', {
    revision: 0,
    operation_id: scriptNekoApi.operationId()
  }), saved.group_id);
});
test('file list and assignment actions preserve literal quoted file keys', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => scriptNekoApi.request(`/api/v1/projects/${scriptNekoTestHTTP.config().PROJECT_ID}/members/1`, {
    method: 'PUT',
    responseType: 'empty'
  }));
  await page.evaluate(() => ScriptNekoEditor.actions.refreshProjectUsers());
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const key = "Bob's & literal.json";
  const file = {
    file_key: key,
    entry_count: 0,
    translated_count: 0,
    pipeline_status: 'untranslated',
    status: 'incomplete'
  };
  // Exercise literal source resolution and ID-based assignment without private disk writes.
  await page.route('**/workflow/resolve', route => {
    expect(route.request().postDataJSON()).toEqual({
      file_key: key
    });
    return route.fulfill({
      json: {
        success: true,
        workflow: {
          document_id: 'd'.repeat(32),
          file_key: key,
          pipeline_status: 'untranslated',
          assigned_to: null,
          revision: 0
        },
        users: [{
          id: 1,
          username: 'fixture-admin',
          role: 'admin',
          is_active: 1,
          effective_roles: []
        }]
      }
    });
  });
  await page.route('**/documents/' + 'd'.repeat(32) + '/workflow', route => route.fulfill({
    json: {
      success: true,
      workflow: {
        document_id: 'd'.repeat(32),
        file_key: key,
        pipeline_status: 'untranslated',
        assigned_to: {
          user_id: 1,
          username: 'fixture-admin'
        },
        revision: 1
      }
    }
  }));
  await page.route('**/api/v1/projects/*/files', route => route.fulfill({
    json: {
      success: true,
      files: [file]
    }
  }));
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
  await page.locator('#mobile-files-toggle').click();
  await expect(page.locator('#file-list .file-name')).toContainText(key);
  await expect(page.locator('#file-list literal')).toHaveCount(0);
  await page.locator('#file-list .fl-menu-btn').click();
  await expect(page.locator('#assign-dropdown')).toHaveClass(/show/);
  const assigned = page.waitForRequest(request => request.url().endsWith('/documents/' + 'd'.repeat(32) + '/workflow') && request.method() === 'PATCH');
  const option = page.locator('#assign-dropdown .assign-opt[role="button"]').first();
  await option.focus();
  await page.keyboard.press('Enter');
  expect((await assigned).postDataJSON().user_id).toBe(1);
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
  await page.route('**/documents/' + 'd'.repeat(32) + '/entries?*', route => route.fulfill({
    json: {
      success: true,
      dialogues: [],
      total: 0,
      snapshot: 'a'.repeat(64),
      offset: 0,
      next_offset: null
    }
  }));
  const selected = page.waitForRequest(request => request.url().includes('/documents/' + 'd'.repeat(32) + '/entries?'));
  await page.locator('#file-list .file-item').click();
  await selected;
  await expect(page.locator('#placeholder-area')).toContainText('No entries found');
  expect(errors).toEqual([]);
});
test('file group editor supports themes without the new optional form IDs', async ({
  page
}) => {
  await isolated(page);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => {
    document.getElementById('group-cancel-edit').remove();
    document.getElementById('group-form-title').removeAttribute('id');
  });
  await fileGroupSettings(page);
  await page.locator('#new-group-name').fill('Compatible form');
  await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
  const row = page.locator('.group-row').filter({
    hasText: 'Compatible form'
  });
  await row.locator('button').first().click();
  await expect(page.locator('#group-cancel-edit')).toBeVisible();
  await page.locator('#group-cancel-edit').click();
  await expect(page.locator('#new-group-name')).toHaveValue('');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
test('file group retries after lost acknowledgements create update and delete exactly once', async ({
  page
}) => {
  await isolated(page);
  await fileGroupSettings(page);
  const save = page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]');
  await page.locator('#new-group-name').fill('Uncertain group');
  let identity;
  for (const method of ['POST', 'PUT', 'DELETE']) {
    if (method === 'PUT') {
      const row = page.locator(`.group-row[data-group-id="${identity}"]`);
      await row.locator('button').first().click();
      await page.locator('#new-group-name').fill('Uncertain renamed');
    }
    const action = method === 'DELETE' ? page.locator(`.group-row[data-group-id="${identity}"] button`).last() : save;
    let firstBody;
    let committed = false;
    const pattern = '**/file-groups' + (method === 'POST' ? '' : '/*');
    await page.route(pattern, async route => {
      if (route.request().method() !== method) return route.fallback();
      firstBody = route.request().postDataJSON();
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      committed = true;
      await route.abort('failed');
    }, {
      times: 1
    });
    await action.click();
    await expect.poll(() => committed).toBe(true);
    await expect(page.locator('#group-write-error')).toBeVisible();
    await expect(action).toBeEnabled();
    if (method !== 'DELETE') await expect(page.locator('#new-group-name')).toHaveValue(method === 'POST' ? 'Uncertain group' : 'Uncertain renamed');
    const retry = page.waitForRequest(request => request.url().includes('/file-groups') && request.method() === method);
    await action.click();
    expect((await retry).postDataJSON()).toEqual(firstBody);
    await expect(page.locator('#group-write-error')).toHaveCount(0);
    await expect(save).toBeEnabled();
    const rows = await page.evaluate(() => scriptNekoTestHTTP.request('/file-groups'));
    if (method === 'DELETE') expect(rows.groups.filter(g => g.id === identity)).toHaveLength(0);else {
      const matching = rows.groups.filter(g => g.group_name === (method === 'POST' ? 'Uncertain group' : 'Uncertain renamed'));
      expect(matching).toHaveLength(1);
      identity = matching[0].id;
      expect(matching[0].revision).toBe(method === 'POST' ? 0 : 1);
    }
  }
});
test('file group stale update and delete preserve concurrent changes until explicit reload', async ({
  page
}) => {
  await isolated(page);
  const created = await page.evaluate(() => scriptNekoTestHTTP.request('/file-groups', 'POST', {
    name: 'Concurrent form',
    file_keys: [],
    operation_id: scriptNekoApi.operationId()
  }));
  expect(created.success).toBe(true);
  await fileGroupSettings(page);
  const row = page.locator(`.group-row[data-group-id="${created.group_id}"]`);
  await row.locator('button').first().click();
  await page.locator('#new-group-name').fill('Keep my stale draft');
  const changed = await page.evaluate(id => scriptNekoTestHTTP.request(`/file-groups/${id}`, 'PUT', {
    name: 'Other administrator',
    file_keys: ['missing.json'],
    revision: 0,
    operation_id: scriptNekoApi.operationId()
  }), created.group_id);
  expect(changed.success).toBe(true);
  await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
  await expect(page.locator('#group-write-error')).toBeVisible();
  await expect(page.locator('#new-group-name')).toHaveValue('Keep my stale draft');
  await row.locator('button').last().click();
  await expect(page.locator('#new-group-name')).toBeEnabled();
  const unchanged = await page.evaluate(() => scriptNekoTestHTTP.request('/file-groups'));
  expect(unchanged.groups.find(g => g.id === created.group_id)).toEqual(changed.group);
  await page.locator('#group-write-error button').click();
  await expect(page.locator('#new-group-name')).toHaveValue('');
  await expect(row).toContainText('Other administrator');
  await row.locator('button').first().click();
  await expect(page.locator('#group-file-selector input:checked')).toHaveValue('missing.json');
  await page.locator('#new-group-name').fill('Resolved with current revision');
  await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();
  await expect(row).toContainText('Resolved with current revision');
  await expect(page.locator('#new-group-name')).toHaveValue('');
  await row.locator('button').last().click();
  await expect(row).toHaveCount(0);
});
