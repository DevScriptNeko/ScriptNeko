"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
// Closing a browser context can skip pagehide. Release this test's polling
// connection before the next test signs in as the same fixture account.
test.afterEach(async ({page}) => {
  if (!page.isClosed()) await page.evaluate(() => { window.scriptNekoTransportProbe?.socket()?.disconnect(); });
});
async function start(page, isolated = false) {
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    // WebKit also routes object URLs used by the drawing editor.
    const localBlob = url.protocol === 'blob:' && url.origin === origin;
    return url.hostname === '127.0.0.1' || localBlob ? route.continue() : route.abort();
  });
  await page.goto(origin+'/__fixture_login');
  await page.waitForFunction(async () => typeof document.body !== 'undefined' && (await scriptNekoTestHTTP.current()));
  await page.evaluate(() => scriptNekoTestDOM.ready());
  if (isolated) {
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));
    await page.goto(`${origin}/editor/${fixture.folder}/`);
    await page.evaluate(()=>scriptNekoTestDOM.ready());
  }
}
async function fits(locator) {
  expect(await locator.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
}
const tinyAttachment = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=', 'base64');
async function clearAttachments(page) {
  await page.evaluate(async () => {
    const path = `/entries/${(await scriptNekoTestHTTP.current()).id}/attachments`;
    const r = await scriptNekoTestHTTP.request(path);
    for (const row of r.attachments) {
      const removed = await scriptNekoTestHTTP.request(`${path}/${row.id}`, 'DELETE', {
        operation_id: scriptNekoApi.operationId()
      });
      if (!removed.success) throw new Error('Fixture attachment cleanup failed');
    }
    await ScriptNekoEditor.actions.refreshAttachments((await scriptNekoTestHTTP.current()).id);
  });
}
async function attachmentDraft(page) {
  await clearAttachments(page);
  await page.evaluate(async () => {
    ScriptNekoEditor.actions.switchV2Tab('attach');
    await ScriptNekoEditor.actions.refreshAttachments((await scriptNekoTestHTTP.current()).id);
  });
  await page.locator('#attach-file-input').setInputFiles({
    name: 'image.png',
    mimeType: 'image/png',
    buffer: tinyAttachment
  });
  await expect(page.locator('#draw-modal')).toBeVisible();
}
for (const failure of ['lost', 'malformed']) test(`attachment ${failure} upload acknowledgement retries the same operation`, async ({
  page
}) => {
  // Send binary FormData through the browser. WebKit's intercepted request
  // representation can corrupt PNG bytes when replayed with route.fetch().
  // Fault only the first acknowledgement after the real server has responded.
  await page.addInitScript(failure => {
    const fetch = window.fetch.bind(window);
    window.attachmentUploadProbe = {
      operations: [],
      statuses: []
    };
    window.fetch = async (input, options) => {
      if (options?.method !== 'POST' || !String(input).endsWith('/attachments')) return fetch(input, options);
      const probe = window.attachmentUploadProbe;
      probe.operations.push(options.body.get('operation_id'));
      const response = await fetch(input, options);
      probe.statuses.push(response.status);
      if (probe.operations.length !== 1 || !response.ok) return response;
      if (failure === 'lost') throw new TypeError('Synthetic lost upload acknowledgement');
      return new Response(JSON.stringify({
        unexpected: true
      }), {
        status: 200,
        headers: {
          'Content-Type': 'application/json'
        }
      });
    };
  }, failure);
  await start(page);
  await attachmentDraft(page);
  await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]')).toHaveText('Retry upload');
  await expect(page.locator('#draw-modal')).toBeVisible();
  await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
  await expect(page.locator('#draw-modal')).toBeHidden();
  const {
    operations,
    statuses
  } = await page.evaluate(() => window.attachmentUploadProbe);
  expect(statuses).toEqual([200, 200]);
  expect(operations).toHaveLength(2);
  expect(operations[0]).toBeTruthy();
  expect(operations[0]).toBe(operations[1]);
  await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(1);
});
test('attachment upload is bound to the original dialogue and ignores duplicate submissions', async ({
  page
}) => {
  // Earlier files in the full suite may create a one-entry document which
  // sorts before Fixture's initial file. This scenario needs two real entries.
  await start(page, true);
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(1));
  await page.locator('#tgt-ta').fill('Keep other dialogue draft');
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(0));
  await attachmentDraft(page);
  let release,
    held,
    posts = 0;
  const entry = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
  try {
    await page.route('**/entries/*/attachments', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      posts++;
      held = true;
      await new Promise(resolve => release = resolve);
      return route.continue();
    });
    await page.evaluate(() => {
      void ScriptNekoEditor.actions.saveDrawing();
      void ScriptNekoEditor.actions.saveDrawing();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => scriptNekoTestDOM.selectIndex(1));
    await expect(page.locator('#tgt-ta')).toHaveValue('Keep other dialogue draft');
    release();
    await expect(page.locator('#draw-modal')).toBeHidden();
    expect(posts).toBe(1);
    await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(0);
    await expect(page.locator('#tgt-ta')).toHaveValue('Keep other dialogue draft');
    expect((await page.evaluate(id => scriptNekoTestHTTP.request(`/entries/${id}/attachments`), entry)).attachments).toHaveLength(1);
  } finally {
    release?.();
  }
});
test('attachment delete acknowledgement can be retried without a second delete', async ({
  page
}) => {
  await start(page);
  await attachmentDraft(page);
  await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
  await expect(page.locator('#draw-modal')).toBeHidden();
  await expect(page.locator('.attach-thumb-del')).toHaveCount(1);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  const commands = [];
  await page.route('**/entries/*/attachments/*', async route => {
    if (route.request().method() !== 'DELETE') return route.continue();
    commands.push(route.request().postDataJSON());
    if (commands.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    return route.continue();
  });
  await handleDialogs(page, d => d.accept(), {once:true});
  await page.locator('.attach-thumb-del').click();
  await expect(page.locator('.attach-thumb-del')).toBeEnabled();
  await handleDialogs(page, d => d.accept(), {once:true});
  await page.locator('.attach-thumb-del').click();
  await expect(page.locator('.attach-thumb-del')).toHaveCount(0);
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
});
test('attachment load failure offers retry instead of an empty gallery', async ({
  page
}) => {
  await start(page);
  await clearAttachments(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await page.route('**/entries/*/attachments', r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic attachment failure'
    }
  }), {
    times: 1
  });
  await page.evaluate(async () => {
    ScriptNekoEditor.actions.switchV2Tab('attach');
    await ScriptNekoEditor.actions.refreshAttachments((await scriptNekoTestHTTP.current()).id);
  });
  await expect(page.locator('#attach-list')).toContainText('Synthetic attachment failure');
  await page.locator('#attach-list button').click();
  await expect(page.locator('#attach-list')).toContainText('No images attached');
});
test('group chat create, send, rename and delete fits portrait and landscape', async ({
  page
}, testInfo) => {
  test.setTimeout(120000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await start(page);
  for (const [width, height] of [[360, 800], [390, 844], [844, 390], [1280, 900]]) {
    for (const theme of ['light', 'dark']) {
      await page.setViewportSize({
        width,
        height
      });
      await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
      await page.evaluate(() => ScriptNekoEditor.actions.openChat());
      await page.locator('#chatw-newgroup-btn').click();
      const name = `QA ${width} ${theme} <literal>`;
      await page.locator('#newgroup-name').fill(name);
      await page.locator('[onclick="ScriptNekoEditor.actions.submitNewGroup()"]').click();
      await page.locator('#chat-users .chat-user').filter({
        hasText: name
      }).click();
      await expect(page.locator('.sn-chat-window[data-active="true"] .sn-chat-window-name')).toHaveText(name);
      const message = 'Hello <img src=x onerror=alert(1)>';
      await page.locator('.sn-chat-window[data-active="true"] textarea').fill(message);
      await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
      await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg-body').last()).toHaveText(message);
      await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .pending')).toHaveCount(0);
      expect(await page.locator('.sn-chat-window[data-active="true"] .chat-messages img').count()).toBe(0);
      await fits(page.locator('#chat-widget'));
      await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
      await page.locator('#managegroup-name').fill(name + ' updated');
      await page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]').click();
      await page.locator('#chat-users .chat-user').filter({
        hasText: name + ' updated'
      }).click();
      await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).toContainText(message);
      if (width === 390 && theme === 'dark') await page.screenshot({
        animations: 'disabled',
        path: testInfo.outputPath('chat-mobile-dark.png')
      });
      await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
      await handleDialogs(page, dialog => dialog.accept(), {once:true});
      await page.locator('#managegroup-delete-btn').click();
      await expect(page.locator('#chat-users')).not.toContainText(name);
      await page.locator('[onclick="ScriptNekoEditor.actions.closeChat()"]').click();
    }
  }
  expect(errors).toEqual([]);
});
test('attachment drawing, upload, gallery and deletion fit mobile', async ({
  page
}, testInfo) => {
  test.setTimeout(90000);
  await start(page);
  const png = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 240;
    canvas.height = 120;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#857de9';
    ctx.fillRect(0, 0, 240, 120);
    return canvas.toDataURL('image/png').split(',')[1];
  });
  for (const [width, height] of [[360, 800], [390, 844], [844, 390]]) for (const theme of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height
    });
    await page.evaluate(theme => {
      document.documentElement.setAttribute('data-theme', theme);
      ScriptNekoEditor.actions.switchV2Tab('attach');
    }, theme);
    await page.locator('#attach-file-input').setInputFiles({
      name: 'synthetic.png',
      mimeType: 'image/png',
      buffer: Buffer.from(png, 'base64')
    });
    await expect(page.locator('#draw-modal')).toBeVisible();
    await fits(page.locator('.draw-modal-box'));
    const canvas = page.locator('#draw-canvas');
    const box = await canvas.boundingBox();
    await page.mouse.move(box.x + 10, box.y + 10);
    await page.mouse.down();
    await page.mouse.move(box.x + 40, box.y + 30, {
      steps: 4
    });
    await page.mouse.up();
    await page.locator('[onclick="ScriptNekoEditor.actions.undoDraw()"]').click();
    const pixel = await canvas.evaluate(el => Array.from(el.getContext('2d').getImageData(15, 15, 1, 1).data));
    expect(pixel).toEqual([133, 125, 233, 255]);
    await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
    await expect(page.locator('#draw-modal')).toBeHidden();
    await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(1);
    await page.locator('#attach-list img').click();
    await expect(page.locator('#attach-gallery-modal')).toBeVisible();
    await expect.poll(() => page.locator('#attach-gallery-img').evaluate(el => el.complete && el.naturalWidth)).toBe(240);
    await fits(page.locator('.attach-gallery-box'));
    if (width === 390 && theme === 'dark') await page.screenshot({
      animations: 'disabled',
      path: testInfo.outputPath('gallery-mobile-dark.png')
    });
    await page.keyboard.press('Escape');
    await expect(page.locator('#attach-gallery-modal')).toBeHidden();
    await handleDialogs(page, dialog => dialog.accept(), {once:true});
    await page.locator('.attach-thumb-del').click();
    await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(0);
  }
});
test('late group details preserve typed name and block premature membership saves', async ({
  page
}) => {
  await start(page);
  const groupName = 'Delayed group';
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  await page.locator('#chatw-newgroup-btn').click();
  await page.locator('#newgroup-name').fill(groupName);
  await page.locator('[onclick="ScriptNekoEditor.actions.submitNewGroup()"]').click();
  await page.locator('#chat-users .chat-user').filter({
    hasText: groupName
  }).click();
  let release;
  const blocked = new Promise(resolve => release = resolve);
  let entered;
  const requested = new Promise(resolve => entered = resolve);
  let responseFinished;
  const finished = new Promise(resolve => responseFinished = resolve);
  let first = true;
  await page.route('**/chat/groups', async route => {
    if (route.request().method() !== 'GET' || !first) return route.continue();
    first = false;
    const response = await route.fetch();
    entered();
    await blocked;
    await route.fulfill({
      response
    });
    responseFinished();
  });
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
  await requested;
  const save = page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]');
  await expect(save).toBeDisabled();
  const remove = page.locator('#managegroup-delete-btn');
  await expect(remove).toBeDisabled();
  await page.locator('#managegroup-name').fill('Typed before response');
  release();
  await finished;
  await expect(save).toBeEnabled();
  await expect(remove).toBeEnabled();
  await expect(page.locator('#managegroup-name')).toHaveValue('Typed before response');
  await save.click();
  await page.locator('#chat-users .chat-user').filter({
    hasText: 'Typed before response'
  }).click();
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
  await expect(save).toBeEnabled();
  await handleDialogs(page, dialog => dialog.accept(), {once:true});
  await page.locator('#managegroup-delete-btn').click();
  await expect(page.locator('#chat-users')).not.toContainText('Typed before response');
});
test('delayed chat history preserves incoming messages and ignores a closed conversation', async ({
  page
}) => {
  await start(page);
  const group = await page.evaluate(() => scriptNekoTestHTTP.request('/chat/groups', 'POST', {
    name: 'Slow history',
    member_ids: [],
    operation_id: scriptNekoApi.operationId()
  }));
  expect(group.success).toBe(true);
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  let release, entered;
  const blocked = new Promise(resolve => release = resolve);
  const requested = new Promise(resolve => entered = resolve);
  let first = true;
  const history = `**/chat/groups/${group.group_id}/messages`;
  await page.route(history, async route => {
    if (!first) return route.continue();
    first = false;
    const response = await route.fetch();
    entered();
    await blocked;
    await route.fulfill({
      response
    });
  });
  await page.locator('#chat-users .chat-user').filter({
    hasText: 'Slow history'
  }).click();
  await requested;
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeDisabled();
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Typed while loading');
  // Deliver a controlled Socket.IO payload while the real HTTP snapshot is held.
  await page.evaluate(id => {
    const foreign = {
      project_id: 'f'.repeat(32),
      group_id: id,
      message: {
        id: 99997,
        from_user_id: 2,
        body: 'Foreign project history',
        created_at: '2026-09-22 08:00:00'
      }
    };
    for (const listener of scriptNekoTransportProbe.socket().listeners('chat_group_message')) listener(foreign);
    const payload = {
      project_id: scriptNekoTestHTTP.config().PROJECT_ID,
      group_id: id,
      message: {
        id: 99999,
        from_user_id: 2,
        body: 'Live during history',
        created_at: '2026-09-22 08:00:00'
      }
    };
    for (const listener of scriptNekoTransportProbe.socket().listeners('chat_group_message')) listener(payload);
  }, group.group_id);
  release();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).toContainText('Live during history');
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).not.toContainText('Foreign project history');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Typed while loading');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .pending')).toHaveCount(0);
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).toContainText('Typed while loading');
  await page.unroute(history);
  let releaseOld, oldEntered, delivered;
  const oldBlocked = new Promise(resolve => releaseOld = resolve);
  const oldRequested = new Promise(resolve => oldEntered = resolve);
  const oldDelivered = new Promise(resolve => delivered = resolve);
  first = true;
  await page.route(history, async route => {
    if (!first) return route.continue();
    first = false;
    const response = await route.fetch();
    const data = await response.json();
    data.messages = [{
      id: 99998,
      from_user_id: 2,
      body: 'Obsolete response',
      created_at: '2026-09-22 08:00:00'
    }];
    oldEntered();
    await oldBlocked;
    await route.fulfill({
      response,
      json: data
    });
    delivered();
  });
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="close"]').click();
  await page.evaluate(() => ScriptNekoEditor.actions.chatShowList());
  await page.locator('#chat-users .chat-user').filter({
    hasText: 'Slow history'
  }).click();
  await oldRequested;
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="close"]').click();
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  await page.locator('#chat-users .chat-user').filter({
    hasText: 'Slow history'
  }).click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
  releaseOld();
  await oldDelivered;
  // A round trip through the event loop lets the released response finish rendering.
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).not.toContainText('Obsolete response');
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).toContainText('Typed while loading');
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
  await handleDialogs(page, dialog => dialog.accept(), {once:true});
  await page.locator('#managegroup-delete-btn').click();
  await expect(page.locator('#chat-users')).not.toContainText('Slow history');
});
async function chatGroup(page, name) {
  const result = await page.evaluate(name => scriptNekoTestHTTP.request('/chat/groups', 'POST', {
    name,
    member_ids: [],
    operation_id: scriptNekoApi.operationId()
  }), name);
  expect(result.success).toBe(true);
  return result.group_id;
}
async function openGroup(page, id, name) {
  await page.evaluate(async ({
    id,
    name
  }) => {
    await ScriptNekoEditor.actions.openChat();
    await ScriptNekoEditor.actions.selectChatGroup(id, name);
  }, {
    id,
    name
  });
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
}
test('Space sends only after held chat history enables the focused button', async ({
  page
}) => {
  await start(page);
  const id = await chatGroup(page, 'Held keyboard history');
  const history = `**/chat/groups/${id}/messages`;
  let release, entered;
  const requested = new Promise(resolve => entered = resolve);
  const blocked = new Promise(resolve => release = resolve);
  try {
    await page.route(history, async route => {
      const response = await route.fetch();
      entered();
      await blocked;
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.evaluate(id => {
      void ScriptNekoEditor.actions.openChat().then(() => ScriptNekoEditor.actions.selectChatGroup(id, 'Held keyboard history'));
    }, id);
    await requested;
    const input = page.locator('.sn-chat-window[data-active="true"] textarea'),
      send = page.locator('.sn-chat-window[data-active="true"] .chatw-send');
    await input.fill('Held keyboard message');
    await expect(send).toBeDisabled();
    await expect(input).toBeFocused();
    release();
    await expect(send).toBeEnabled();
    await send.focus();
    await expect(send).toBeFocused();
    await page.keyboard.press('Space');
    await expect(input).toHaveValue('');
    await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(1);
    const messages = await page.evaluate(id => scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`), id);
    expect(messages.messages.map(message => message.body)).toEqual(['Held keyboard message']);
  } finally {
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
for (const failure of ['lost', 'malformed']) test(`chat ${failure} send receipt survives reload and retries without a duplicate`, async ({
  page
}) => {
  await start(page);
  const id = await chatGroup(page, 'Retry ' + failure);
  await openGroup(page, id, 'Retry ' + failure);
  const commands = [];
  await page.route(`**/chat/groups/${id}/messages`, async route => {
    if (route.request().method() !== 'POST') return route.continue();
    commands.push(route.request().postDataJSON());
    if (commands.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return failure === 'lost' ? route.abort() : route.fulfill({
        status: 200,
        json: {
          success: true,
          operation_id: commands[0].operation_id,
          message: {
            id: 123
          }
        }
      });
    }
    return route.continue();
  });
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('One durable message');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toHaveAttribute('title', 'Retry the same message');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('One durable message');
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await openGroup(page, id, 'Retry ' + failure);
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('One durable message');
  await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(1);
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
  const messages = await page.evaluate(id => scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`), id);
  expect(messages.messages).toHaveLength(1);
});
test('late send acknowledgement preserves another draft and unlocks a reopened conversation', async ({
  page
}) => {
  await start(page);
  const a = await chatGroup(page, 'Delayed send'),
    b = await chatGroup(page, 'Other draft');
  await openGroup(page, a, 'Delayed send');
  let release, held;
  try {
    await page.route(`**/chat/groups/${a}/messages`, async route => {
      if (route.request().method() !== 'POST') return route.continue();
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      return route.fulfill({
        response
      });
    });
    await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Delayed receipt');
    await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
    await expect.poll(() => held).toBe(true);
    await page.evaluate(({
      id
    }) => ScriptNekoEditor.actions.selectChatGroup(id, 'Other draft'), {
      id: b
    });
    await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Keep this draft');
    await page.evaluate(id => ScriptNekoEditor.actions.selectChatGroup(id, 'Delayed send'), a);
    await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeDisabled();
    release();
    await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
    await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
    await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(1);
    await page.evaluate(id => ScriptNekoEditor.actions.selectChatGroup(id, 'Other draft'), b);
    await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Keep this draft');
  } finally {
    release?.();
  }
});
test('lost group creation receipt survives reload without a second group', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  await page.locator('#chatw-newgroup-btn').click();
  const commands = [];
  await page.route('**/chat/groups', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    commands.push(route.request().postDataJSON());
    if (commands.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    return route.continue();
  });
  await page.locator('#newgroup-name').fill('Persistent creation');
  await page.locator('[onclick="ScriptNekoEditor.actions.submitNewGroup()"]').click();
  await expect(page.locator('#newgroup-name')).toBeDisabled();
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.submitNewGroup()"]')).toBeEnabled();
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  await page.locator('#chatw-newgroup-btn').click();
  await expect(page.locator('#newgroup-name')).toHaveValue('Persistent creation');
  await page.locator('[onclick="ScriptNekoEditor.actions.submitNewGroup()"]').click();
  await expect(page.locator('#chatw-newgroup')).toBeHidden();
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
  const groups = await page.evaluate(() => scriptNekoTestHTTP.request('/chat/groups'));
  expect(groups.groups.filter(g => g.name === 'Persistent creation')).toHaveLength(1);
});
test('concurrent group changes require reload before saving a new revision', async ({
  page
}) => {
  await start(page);
  const id = await chatGroup(page, 'Revision test');
  await openGroup(page, id, 'Revision test');
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]')).toBeEnabled();
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  const result = await page.evaluate(id => scriptNekoTestHTTP.request('/chat/groups/' + id, 'PATCH', {
    name: 'Another admin',
    member_ids: [],
    expected_revision: 0,
    operation_id: scriptNekoApi.operationId()
  }), id);
  expect(result.success).toBe(true);
  await page.locator('#managegroup-name').fill('Stale form');
  await page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]').click();
  await expect(page.locator('.chat-reload')).toBeVisible();
  await expect(page.locator('#managegroup-name')).toHaveValue('Stale form');
  await handleDialogs(page, dialog => {
    expect(dialog.message()).toContain('does not undo');
    dialog.accept();
  }, {once:true});
  await page.locator('.chat-reload').click();
  await expect(page.locator('#managegroup-name')).toHaveValue('Another admin');
  await page.locator('#managegroup-name').fill('Reviewed change');
  await page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]').click();
  await expect(page.locator('#chatw-managegroup')).toBeHidden();
  const groups = await page.evaluate(() => scriptNekoTestHTTP.request('/chat/groups'));
  expect(groups.groups.find(g => g.id === id).revision).toBe(2);
});
test('chat history pages and repeated realtime messages remain ordered and unique', async ({
  page
}) => {
  await start(page);
  const id = await chatGroup(page, 'Paged history');
  await page.evaluate(async id => {
    for (let i = 0; i < 105; i++) await scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`, 'POST', {
      body: 'Page ' + i,
      operation_id: scriptNekoApi.operationId()
    });
  }, id);
  await openGroup(page, id, 'Paged history');
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(100);
  await page.locator('.sn-chat-window[data-active="true"] .chat-messages > button').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(105);
  const state = await page.evaluate(async id => {
    const data = await scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`);
    for (const listener of scriptNekoTransportProbe.socket().listeners('chat_group_message')) for (let i = 0; i < 2; i++) listener({
      group_id: id,
      message: data.messages.at(-1)
    });
    return data;
  }, id);
  expect(state.messages.at(-1).body).toBe('Page 104');
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(105);
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg-body').first()).toHaveText('Page 0');
});
test('lost group deletion receipt is recoverable from the contact list after reload', async ({
  page
}) => {
  await start(page);
  const id = await chatGroup(page, 'Delete retry');
  await openGroup(page, id, 'Delete retry');
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]')).toBeEnabled();
  const commands = [];
  await page.route(`**/chat/groups/${id}`, async route => {
    if (route.request().method() !== 'DELETE') return route.continue();
    commands.push(route.request().postDataJSON());
    if (commands.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    return route.continue();
  });
  await handleDialogs(page, d => d.accept(), {once:true});
  await page.locator('#managegroup-delete-btn').click();
  await expect.poll(() => commands.length).toBe(1);
  await expect(page.locator('#chat-users > button').filter({
    hasText: /Retry group removal|usunięcie grupy/
  })).toBeEnabled();
  expect(await page.evaluate(() => Object.values(scriptNekoTestStorage.chat().records).some(command => command.method === 'DELETE'))).toBe(true);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  await page.locator('#chat-users > button').filter({
    hasText: /Retry group removal|usunięcie grupy/
  }).click();
  await expect(page.locator('#chat-users > button').filter({
    hasText: /Retry group removal|usunięcie grupy/
  })).toHaveCount(0);
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
});
test('reconnecting chat refreshes missed history while preserving the draft', async ({
  page
}) => {
  await start(page);
  const id = await chatGroup(page, 'Reconnect history');
  await openGroup(page, id, 'Reconnect history');
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Unsent draft');
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await page.evaluate(id => scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`, 'POST', {
    body: 'While disconnected',
    operation_id: scriptNekoApi.operationId()
  }), id);
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg')).toHaveCount(0);
  await page.evaluate(() => scriptNekoTransportProbe.socket().connect());
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages .chat-msg-body')).toHaveText('While disconnected');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Unsent draft');
});
for (const width of [390, 1280]) test(`attachment gallery keyboard opens exact image and preserves dialogue at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  await attachmentDraft(page);
  await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
  await expect(page.locator('#draw-modal')).toBeHidden();
  await expect(page.locator('.attach-thumb-item')).toHaveCount(1);
  await page.locator('#attach-file-input').setInputFiles({
    name: 'second.png',
    mimeType: 'image/png',
    buffer: tinyAttachment
  });
  await expect(page.locator('#draw-modal')).toBeVisible();
  await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
  await expect(page.locator('#draw-modal')).toBeHidden();
  await expect(page.locator('.attach-thumb-item')).toHaveCount(2);
  await page.locator('#tgt-ta').fill('Gallery keyboard draft');
  const before = await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
  // Each gallery thumbnail announces its exact position; the editor's
  // separate preview uses the generic 'View attached images' label.
  const imageLabel=await page.evaluate(()=>I18N.t('attachments.viewNumber',{index:2,total:2}));
  const trigger = page.locator('.attach-thumb-item').last().getByRole('button', {
    name: imageLabel, exact: true
  });
  await expect(trigger).toBeVisible();
  await trigger.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#attach-gallery-counter')).toHaveText('2 / 2');
  await expect(page.locator('#attach-gallery-img')).toHaveJSProperty('naturalWidth', 1);
  await expect(page.locator('#attach-gallery-modal').getByRole('button', {
    name: 'Previous image'
  })).toBeVisible();
  await expect(page.locator('#attach-gallery-modal').getByRole('button', {
    name: 'Next image'
  })).toBeVisible();
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('#attach-gallery-counter')).toHaveText('1 / 2');
  await page.keyboard.press('ArrowLeft');
  await expect(page.locator('#attach-gallery-counter')).toHaveText('2 / 2');
  await page.evaluate(async () => ScriptNekoEditor.actions.refreshAttachments((await scriptNekoTestHTTP.current()).id));
  await expect(page.locator('#attach-gallery-counter')).toHaveText('2 / 2');
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(before);
  await page.keyboard.press('Escape');
  await expect(page.locator('#attach-gallery-modal')).toBeHidden();
  await expect(trigger).toBeFocused();
  await expect(page.locator('#tgt-ta')).toHaveValue('Gallery keyboard draft');
  await trigger.press('Space');
  await expect(page.locator('#attach-gallery-counter')).toHaveText('2 / 2');
  await page.keyboard.press('Escape');
  const preview = page.locator('#entry-attach-thumb');
  await preview.focus();
  await expect(preview).toBeFocused();
  await page.keyboard.press('Enter');
  const selected=await page.evaluate(async()=>{
    const current=await scriptNekoTestHTTP.current();
    const result=await scriptNekoTestHTTP.request(`/entries/${current.id}/attachments`);
    return {projectId:scriptNekoTestHTTP.config().PROJECT_ID,entryId:current.id,attachmentId:result.attachments.at(-1).id};
  });
  const attachmentPath=`/api/v1/projects/${selected.projectId}/entries/${selected.entryId}/attachments/${selected.attachmentId}`;
  // The lightbox loads full content while its opener keeps a thumbnail.
  // Both URLs must identify the same latest attachment in the same dialogue.
  expect(new URL(await page.locator('#attach-gallery-img').getAttribute('src'),origin).pathname).toBe(attachmentPath+'/content');
  expect(new URL(await preview.getAttribute('src'),origin).pathname).toBe(attachmentPath+'/thumbnail');
  await expect(page.locator('#attach-gallery-counter')).toHaveText('2 / 2');
  await page.keyboard.press('Escape');
  await expect(preview).toBeFocused();
});
for (const width of [390, 1280]) test(`chat keyboard preserves contact focus and returns from group forms at ${width}px`, async ({
  page
}) => {
  await page.setViewportSize({
    width,
    height: 844
  });
  await start(page);
  await page.evaluate(() => scriptNekoApi.request(`/api/v1/projects/${scriptNekoTestHTTP.config().PROJECT_ID}/members/2`, {
    method: 'PUT',
    responseType: 'empty'
  }));
  const name = 'Keyboard group ' + width;
  await chatGroup(page, name);
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  const contact = page.locator('#chat-users .chat-user').filter({
    hasText: name
  });
  await contact.focus();
  await page.evaluate(() => new Promise(resolve => {
    const box = document.getElementById('chat-users');
    const changed = new MutationObserver(() => {
      changed.disconnect();
      resolve();
    });
    changed.observe(box, {
      childList: true
    });
    scriptNekoTransportProbe.inject('chat_group_created', {
      project_id: scriptNekoTestHTTP.config().PROJECT_ID
    });
  }));
  await expect(contact).toBeFocused();
  await contact.press('Enter');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toBeFocused();
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveAccessibleName(/Type a message|Napisz wiadomość/);
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Keyboard message ' + width);
  const send = page.locator('.sn-chat-window[data-active="true"] .chatw-send');
  // The textarea accepts a draft while history is still loading. Locator.press
  // does not wait for a disabled button to become focusable and otherwise
  // sends Space to the textarea that still owns focus.
  await expect(send).toBeEnabled();
  await send.focus();
  await expect(send).toBeFocused();
  await page.keyboard.press('Space');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toBeFocused();
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').press('Enter');
  await expect(page.locator('#managegroup-name')).toBeFocused();
  await expect(page.locator('#managegroup-name')).toHaveAccessibleName(/Group name|Nazwa grupy/);
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]')).toBeEnabled();
  await page.locator('#chatw-managegroup [onclick="ScriptNekoEditor.actions.chatShowList()"]').press('Space');
  await expect(contact).toBeFocused();
  await page.locator('#chatw-newgroup-btn').press('Enter');
  await expect(page.locator('#newgroup-name')).toBeFocused();
  await expect(page.locator('#newgroup-name')).toHaveAccessibleName(/Group name|Nazwa grupy/);
  await page.locator('#chatw-newgroup [onclick="ScriptNekoEditor.actions.chatShowList()"]').press('Enter');
  await expect(page.locator('#chatw-newgroup-btn')).toBeFocused();
  await contact.press('Space');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toBeFocused();
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Keep unsent draft');
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="contacts"]').press('Enter');
  await expect(contact).toBeFocused();
  await contact.press('Enter');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('Keep unsent draft');
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="contacts"]').press('Enter');
  const person = page.locator('#chat-users [id^="chat-contact-user-"]').first();
  await person.press('Space');
  await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toBeFocused();
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="contacts"]').press('Enter');
  await expect(person).toBeFocused();
});
for (const width of [390, 1280]) test(`chat delayed history preserves the chosen control at ${width}px`, async ({
  page
}) => {
  await page.setViewportSize({
    width,
    height: 844
  });
  await start(page);
  const name = 'Focus history ' + width,
    id = await chatGroup(page, name);
  await page.evaluate(() => ScriptNekoEditor.actions.openChat());
  let held, release;
  try {
    await page.route(`**/chat/groups/${id}/messages`, async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.locator('#chat-users .chat-user').filter({
      hasText: name
    }).press('Enter');
    await expect.poll(() => held).toBe(true);
    const back = page.locator('.sn-chat-window[data-active="true"] [data-chat-action="contacts"]');
    await back.focus();
    release();
    await expect(page.locator('.sn-chat-window[data-active="true"] .chatw-send')).toBeEnabled();
    await expect(back).toBeFocused();
    // Sending deliberately moves focus immediately, never after a late receipt.
    held = false;
    await page.route(`**/chat/groups/${id}/messages`, async route => {
      if (route.request().method() !== 'POST') return route.continue();
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Delayed keyboard send');
    await page.locator('.sn-chat-window[data-active="true"] .chatw-send').press('Space');
    await expect.poll(() => held).toBe(true);
    await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toBeFocused();
    await back.focus();
    release();
    await expect(page.locator('.sn-chat-window[data-active="true"] textarea')).toHaveValue('');
    await expect(back).toBeFocused();
    await back.press('Enter');
    held = false;
    await page.route('**/chat/contacts', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.locator('#chat-users .chat-user').filter({
      hasText: name
    }).focus();
    await page.evaluate(() => {
      window.chatFocusRefresh = new Promise(resolve => {
        const box = document.getElementById('chat-users');
        const changed = new MutationObserver(() => {
          changed.disconnect();
          resolve();
        });
        changed.observe(box, {
          childList: true
        });
        scriptNekoTransportProbe.inject('chat_group_created', {
          project_id: scriptNekoTestHTTP.config().PROJECT_ID
        });
      });
    });
    await expect.poll(() => held).toBe(true);
    const create = page.locator('#chatw-newgroup-btn');
    await create.focus();
    release();
    await page.evaluate(() => window.chatFocusRefresh);
    await expect(page.locator('#chat-users .chat-user').filter({
      hasText: name
    })).toBeVisible();
    await expect(create).toBeFocused();
  } finally {
    release?.();
  }
});
