"use strict";

const {
  chooseFile
} = require('./editor_ui_files.cjs');
const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function isolated(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
}
async function disconnectFixtureSocket(page) {
  const sid = await page.evaluate(() => {
    const socket = scriptNekoTransportProbe.socket();
    return socket?.connected ? socket.io.engine.id : null;
  });
  if (!sid) return;
  // Closing a browser context can cancel its final polling POST. Reused fixture
  // accounts would then retain a second live SID until transport timeout.
  // Observe this exact SID's namespace-disconnect packet, not an arbitrary poll.
  const acknowledgement = page.waitForResponse(response => {
    const request = response.request(), url = new URL(request.url());
    return url.pathname === '/socket.io/' && url.searchParams.get('sid') === sid
      && request.method() === 'POST' && request.postData()?.split('\x1e').includes('41');
  });
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  expect((await acknowledgement).status()).toBe(200);
}
async function pair(browser) {
  const admin = await browser.newPage(),
    member = await browser.newPage();
  await isolated(admin);
  await isolated(member);
  await admin.goto(origin + '/__fixture_login');
  await admin.evaluate(() => scriptNekoTestDOM.ready());
  const setup = await admin.evaluate(() => scriptNekoApi.result('/__fixture_relay', {
    method: 'POST',
    json: {}
  }));
  expect(setup.fixture).toBe(true);
  await admin.goto(origin + '/editor/RelayFixture/');
  await admin.evaluate(() => scriptNekoTestDOM.ready());
  await member.goto(origin + '/__fixture_relay_login');
  await member.evaluate(() => scriptNekoTestDOM.ready());
  await member.waitForFunction(() => scriptNekoTransportProbe.socket()?.connected);
  await admin.waitForFunction(() => scriptNekoTransportProbe.socket()?.connected);
  return {
    admin,
    member,
    entry: setup.entries[1],
    close: async () => {
      try {
        await Promise.all([disconnectFixtureSocket(admin), disconnectFixtureSocket(member)]);
      } finally {
        await Promise.all([admin.context().close(), member.context().close()]);
      }
    }
  };
}
async function mention(admin, entry, text) {
  expect((await admin.evaluate(({
    entry,
    text
  }) => scriptNekoTestHTTP.request('/entries/' + entry.id + '/comments', 'POST', {
    text,
    operation_id: scriptNekoApi.operationId()
  }), {
    entry,
    text
  })).success).toBe(true);
}
async function open(page) {
  if ((await page.locator('#mobile-tools-toggle').getAttribute('aria-expanded')) !== 'true') await page.locator('#mobile-tools-toggle').click();
  await page.locator('#notif-bell').click();
}
test('literal notification opens the quoted file and exact dialogue by keyboard', async ({
  browser
}, info) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  try {
    const errors = [];
    member.on('pageerror', e => errors.push(e.message));
    await mention(admin, entry, "@all Bob's <literal> translation");
    await open(member);
    const row = member.locator('#notif-list .notif-item').first();
    await expect(row).toContainText("Bob's <literal>");
    await expect(row.locator('literal')).toHaveCount(0);
    await row.click();
    await expect.poll(() => member.evaluate(async () => (await scriptNekoTestHTTP.current())?.id)).toBe(entry.id);
    await expect(member.locator('#notif-dropdown')).toBeHidden();
    await mention(admin, entry, "@all keyboard's message");
    await open(member);
    await member.locator('#notif-list .notif-item').first().focus();
    await member.keyboard.press('Enter');
    await expect(member.locator('#notif-dropdown')).toBeHidden();
    expect(errors).toEqual([]);
    await open(member);
    await member.evaluate(() => document.documentElement.setAttribute('data-theme', 'light'));
    expect(await member.locator('#notif-dropdown').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await expect(member.locator('#ed-toast')).not.toHaveClass(/show/);
    await member.screenshot({
      animations: 'disabled',
      path: info.outputPath('notifications-mobile-light.png')
    });
  } finally {
    await p.close();
  }
});
test('failed read and read-all keep the panel and dialogue; load failure has retry', async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  try {
    await mention(admin, entry, '@all Error fixture');
    // Let the account push reconcile before injecting a failure into the explicit open.
    await expect(member.locator('#notif-badge')).toHaveText('1');
    await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy', 'false');
    await member.route('**/api/v1/notifications', r => r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic read failure'
      }
    }));
    await open(member);
    await expect(member.locator('#notif-list')).toContainText('Synthetic read failure');
    await member.unroute('**/api/v1/notifications');
    await member.locator('#notif-list button').click();
    await expect(member.locator('#notif-list .notif-item')).toHaveCount(1);
    const before = await member.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
    await member.route('**/api/v1/notifications/*/read-state', r => r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic write failure'
      }
    }), {
      times: 1
    });
    await member.locator('#notif-list .notif-item').click();
    await expect(member.locator('#ed-toast')).toContainText('Synthetic write failure');
    expect(await member.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(before);
    await expect(member.locator('#notif-dropdown')).toBeVisible();
    await member.route('**/api/v1/notifications/read-state', r => r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic all failure'
      }
    }), {
      times: 1
    });
    await member.locator('.notif-mark-all').click();
    await expect(member.locator('#ed-toast')).toContainText('Synthetic all failure');
    await expect(member.locator('#notif-dropdown')).toBeVisible();
    await member.locator('.notif-mark-all').click();
    await expect(member.locator('#notif-dropdown')).toBeHidden();
    await expect(member.locator('#notif-badge')).toBeHidden();
  } finally {
    await p.close();
  }
});
test('late notification read cannot replace reopened panel or resurrect the unread count', async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  try {
    await mention(admin, entry, '@all First');
    await open(member);
    await expect(member.locator('#notif-list .notif-item')).toHaveCount(1);
    let release, held;
    await member.route('**/api/v1/notifications', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await member.evaluate(() => {
      window.oldNotifications = ScriptNekoEditor.actions.refreshNotifications();
    });
    await expect.poll(() => held).toBe(true);
    await member.keyboard.press('Escape');
    await mention(admin, entry, '@all Second');
    await open(member);
    // One account read queue: the old response must finish before the new read starts.
    release();
    await member.evaluate(() => window.oldNotifications);
    await expect(member.locator('#notif-list .notif-item')).toHaveCount(2);
    held = false;
    await member.route('**/api/v1/notifications', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await member.evaluate(() => {
      window.oldNotifications = ScriptNekoEditor.actions.refreshNotifications();
    });
    await expect.poll(() => held).toBe(true);
    await member.locator('.notif-mark-all').click();
    release();
    await member.evaluate(() => window.oldNotifications);
    await expect(member.locator('#notif-badge')).toBeHidden();
  } finally {
    await p.close();
  }
});
test('late notification acknowledgement cannot navigate or close a newer panel and duplicate writes are blocked', async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  let release;
  try {
    await mention(admin, entry, '@all Held acknowledgement');
    await open(member);
    await expect(member.locator('#notif-list .notif-item')).toHaveCount(1);
    let held,
      requests = 0;
    await member.route('**/api/v1/notifications/*/read-state', async route => {
      requests++;
      const response = await route.fetch();
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    const notification = (await member.evaluate(() => scriptNekoApi.result('/api/v1/notifications'))).notifications[0];
    await member.evaluate(n => {
      window.oldOpen = ScriptNekoEditor.actions.openNotification(n);
    }, notification);
    await expect.poll(() => held).toBe(true);
    await member.locator('#notif-list .notif-item').dispatchEvent('click');
    expect(requests).toBe(1);
    await member.keyboard.press('Escape');
    if ((await member.locator('#mobile-tools-toggle').getAttribute('aria-expanded')) === 'true') await member.keyboard.press('Escape');
    await chooseFile(member, 'a.json');
    const shown = await member.evaluate(async () => (await scriptNekoTestHTTP.current()).id);
    await open(member);
    release();
    await member.evaluate(() => window.oldOpen);
    await expect(member.locator('#notif-dropdown')).toBeVisible();
    await expect(member.locator('#notif-list .notif-item')).toHaveCount(1);
    expect(await member.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(shown);
  } finally {
    release?.();
    await member.unrouteAll({
      behavior: 'wait'
    });
    await p.close();
  }
});
test('two sessions share presence and waves, restore entry and notifications after reconnect, and enforce revocation', async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  try {
    for (const page of [admin, member]) await page.evaluate(entry => ScriptNekoEditor.actions.navigateToEntry(entry.file_key, entry.id), entry);
    await expect(admin.locator('#entry-editing-badge')).toContainText('fixture-member');
    await expect(admin.locator('#entry-editing-badge')).toContainText('fixture-member');
    await admin.locator('#mobile-tools-toggle').click();
    await admin.locator('.presence-avatar[title="fixture-member"]').click();
    await admin.locator('[onclick="ScriptNekoEditor.actions.presenceMenuWave()"]').click();
    await expect(member.locator('#ed-toast')).toContainText('fixture-admin');
    await member.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
    await expect(member.locator('#presence-avatars .presence-avatar')).toHaveCount(0);
    await expect(admin.locator('.presence-avatar[title="fixture-member"]')).toHaveCount(0);
    await mention(admin, entry, '@all Missed while offline');
    await member.evaluate(() => scriptNekoTransportProbe.socket().connect());
    await expect(admin.locator('#entry-editing-badge')).toContainText('fixture-member');
    await expect(member.locator('#notif-badge')).toHaveText('1');
    await expect(member.locator('#entry-editing-badge')).toContainText('fixture-admin');
    await admin.evaluate(() => scriptNekoApi.request(`/api/v1/projects/${scriptNekoTestHTTP.config().PROJECT_ID}/members/2`, {
      method: 'DELETE',
      responseType: 'empty'
    }));
    await member.evaluate(() => ScriptNekoEditor.actions.refreshNotifications());
    await expect(member.locator('#notif-badge')).toBeHidden();
    expect((await member.evaluate(() => scriptNekoTestHTTP.readDocument({
      file_key: 'a.json'
    }))).success).toBe(false);
    await admin.evaluate(()=>{const index=scriptNekoTestHTTP.index();scriptNekoTestDOM.selectIndex(index===0?1:0);scriptNekoTestDOM.selectIndex(index);});
    await expect(admin.locator('.presence-avatar[title="fixture-member"]')).toHaveCount(0);
    await admin.evaluate(() => {
      window.receivedWave = false;
      scriptNekoTransportProbe.socket().once('presence.v1.wave', () => window.receivedWave = true);
    });
    await member.evaluate(() => new Promise(resolve => scriptNekoTransportProbe.socket().emit('presence.v1.wave', {
      project_id: scriptNekoTestHTTP.config().PROJECT_ID,
      subscription_id: scriptNekoTransportProbe.join()?.subscription_id,
      to_participant_id: 'user:1'
    }, resolve)));
    expect(await admin.evaluate(() => window.receivedWave)).toBe(false);
  } finally {
    await p.close();
  }
});
test('a participant changing files during a mobile click keeps their actions available', async ({browser}) => {
  const p = await pair(browser);
  const {admin} = p;
  try {
    await admin.locator('#mobile-tools-toggle').click();
    const avatar = admin.locator('.presence-avatar[title="fixture-member"]');
    await expect(avatar).toBeVisible();
    await admin.evaluate(() => {
      document.addEventListener('mousedown', () => {
        const probe = scriptNekoTransportProbe;
        const snapshot = probe.delivered('presence.v1.snapshot').payload || probe.join().snapshot;
        const users = snapshot.users.map(user => user.name === 'fixture-member'
          ? {...user, file_key: 'another.json', entry_id: null} : user);
        probe.inject('presence.v1.snapshot', {...snapshot, revision: snapshot.revision + 100, users});
      }, {capture: true, once: true});
    });
    await avatar.click();
    const menu = admin.locator('#presence-menu');
    await expect(menu).toBeVisible();
    await expect(menu).toHaveAccessibleName('fixture-member');
    await expect(menu.locator('#presence-menu-location')).toHaveText('another.json');
    await expect(menu.locator('[onclick="ScriptNekoEditor.actions.presenceMenuWave()"]')).toBeVisible();
    await admin.keyboard.press('Escape');
    await expect(avatar).toBeFocused();
  } finally {
    await p.close();
  }
});
test('delayed presence snapshot cannot undo newer selection and reconnect accepts a fresh stream', async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  try {
    for (const page of [admin, member]) await page.evaluate(entry => ScriptNekoEditor.actions.navigateToEntry(entry.file_key, entry.id), entry);
    await expect(admin.locator('#entry-editing-badge')).toContainText('fixture-member');
    await admin.evaluate(id => {
      const listeners = scriptNekoTransportProbe.socket().listeners('presence.v1.snapshot');
      const snapshot = scriptNekoTransportProbe.delivered('presence.v1.snapshot').payload;
      const revision = snapshot.revision + 100;
      window.injectedPresenceRevision = revision;
      const users = snapshot.users.map(u => ({
        ...u
      }));
      const newer = {
        project_id: scriptNekoTestHTTP.config().PROJECT_ID,
        stream_id: snapshot.stream_id,
        subscription_id: snapshot.subscription_id,
        revision: revision + 1,
        users
      };
      const older = {
        ...newer,
        revision,
        users: users.map(u => u.name === 'fixture-member' ? {
          ...u,
          file_key: 'old.json',
          entry_id: null
        } : u)
      };
      // Delivery can be reordered by concurrent server publishers.
      for (const event of [newer, older]) for (const listener of listeners) listener(event);
      if (!document.getElementById('entry-editing-badge').textContent.includes('fixture-member')) throw new Error('Old snapshot replaced current selection');
    }, entry.id);
    await expect(admin.locator('#entry-editing-badge')).toContainText('fixture-member');
    await admin.evaluate(() => {
      scriptNekoTransportProbe.socket().disconnect();
      scriptNekoTransportProbe.socket().connect();
    });
    await expect.poll(() => admin.evaluate(() => scriptNekoTransportProbe.join()?.snapshot?.revision >= 0 && scriptNekoTransportProbe.join().snapshot.revision < window.injectedPresenceRevision)).toBe(true);
    await expect(admin.locator('#entry-editing-badge')).toContainText('fixture-member');
  } finally {
    await p.close();
  }
});
test('malformed join acknowledgement blocks selection until a verified reconnect', async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    member
  } = p;
  try {
    await expect.poll(() => member.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
    await member.evaluate(() => {
      scriptNekoTransportProbe.socket().disconnect();
      window.originalPresenceEmit = scriptNekoTransportProbe.socket().emit;
      window.presenceSelections = 0;
      scriptNekoTransportProbe.socket().emit = function (event, ...args) {
        if (event === 'presence.v1.join') {
          args.at(-1)(null, {
            success: true
          });
          return this;
        }
        if (event === 'presence.v1.select') window.presenceSelections++;
        return window.originalPresenceEmit.call(this, event, ...args);
      };
      scriptNekoTransportProbe.socket().connect();
    });
    await expect(member.locator('#ed-toast')).toContainText('Could not join project presence');
    await member.evaluate(()=>{const index=scriptNekoTestHTTP.index();scriptNekoTestDOM.selectIndex(index===0?1:0);scriptNekoTestDOM.selectIndex(index);});
    expect(await member.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toBeUndefined();
    await expect(member.locator('#presence-avatars .presence-avatar')).toHaveCount(0);
    expect(await member.evaluate(() => window.presenceSelections)).toBe(0);
    await member.evaluate(() => {
      scriptNekoTransportProbe.socket().disconnect();
      scriptNekoTransportProbe.socket().emit = window.originalPresenceEmit;
      scriptNekoTransportProbe.socket().connect();
    });
    await expect.poll(() => member.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
  } finally {
    await p.close();
  }
});
for (const failure of ['lost response', 'malformed acknowledgement']) {
  test(`mark-all ${failure} retries its original snapshot after reopen and preserves new arrivals`, async ({
    browser
  }) => {
    const p = await pair(browser);
    const {
      admin,
      member,
      entry
    } = p;
    try {
      await mention(admin, entry, '@all Before mark-all');
      await open(member);
      await expect(member.locator('#notif-list .notif-item')).toHaveCount(1);
      const commands = [];
      member.on('request', request => {
        if (request.url().endsWith('/api/v1/notifications/read-state') && request.method() === 'PUT') commands.push(request.postDataJSON());
      });
      await member.route('**/api/v1/notifications/read-state', async route => {
        await route.fetch();
        if (failure === 'lost response') await route.abort();else await route.fulfill({
          json: {
            unexpected: 'body'
          }
        });
      }, {
        times: 1
      });
      await member.locator('.notif-mark-all').click();
      await expect(member.locator('#notif-dropdown')).toBeVisible();
      await expect(member.locator('.notif-mark-all')).toContainText(/Retry|Ponów/);
      await mention(admin, entry, '@all Arrived after the original command');
      await member.keyboard.press('Escape');
      await open(member);
      await expect(member.locator('#notif-list .notif-item')).toHaveCount(2);
      await member.locator('.notif-mark-all').click();
      await expect(member.locator('#notif-dropdown')).toBeHidden();
      await expect(member.locator('#notif-badge')).toHaveText('1');
      expect(commands).toHaveLength(2);
      expect(commands[1]).toEqual(commands[0]);
      const state = await member.evaluate(() => scriptNekoApi.result('/api/v1/notifications'));
      expect(state.notifications.filter(n => !n.is_read).map(n => n.message)).toEqual(['@all Arrived after the original command']);
      await open(member);
      await expect(member.locator('.notif-mark-all')).toBeEnabled();
      await member.locator('.notif-mark-all').click();
      await expect(member.locator('#notif-badge')).toBeHidden();
      expect(commands).toHaveLength(3);
      expect(commands[2]).not.toEqual(commands[0]);
    } finally {
      await p.close();
    }
  });
}
test('mark-all waits for a valid snapshot after malformed initial feed', async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  try {
    await mention(admin, entry, '@all Keep unread');
    await expect(member.locator('#notif-badge')).toHaveText('1');
    await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy', 'false');
    await member.evaluate(() => scriptNekoTransportProbe.socket()?.disconnect());
    await member.route('**/api/v1/notifications', r => r.fulfill({
      json: {
        success: true,
        notifications: [],
        unread: 0
      }
    }));
    await open(member);
    await expect(member.locator('#notif-list')).toContainText('Invalid notifications response');
    await expect(member.locator('.notif-mark-all')).toBeDisabled();
    await member.unroute('**/api/v1/notifications');
    await member.locator('#notif-list button').click();
    await expect(member.locator('#notif-list .notif-item')).toHaveCount(1);
    await expect(member.locator('.notif-mark-all')).toBeEnabled();
  } finally {
    await p.close();
  }
});
for (const width of [390, 1280]) test(`presence keyboard opens actions and restores the avatar at ${width}px`, async ({
  browser
}, info) => {
  const p = await pair(browser);
  const {
    admin,
    member
  } = p;
  try {
    await admin.setViewportSize({
      width,
      height: 844
    });
    const avatar = admin.locator('.presence-avatar[title="fixture-member"]');
    if (width < 1025) await admin.locator('#mobile-tools-toggle').click();
    await expect(avatar).toBeVisible();
    await avatar.focus();
    await expect(avatar).toHaveAccessibleName('fixture-member');
    await avatar.press('Enter');
    const menu = admin.locator('#presence-menu'),
      wave = menu.locator('[onclick="ScriptNekoEditor.actions.presenceMenuWave()"]');
    await expect(menu).toBeVisible();
    await expect(menu).toHaveAttribute('role', 'dialog');
    await expect(menu).toHaveAccessibleName('fixture-member');
    await expect(wave).toBeFocused();
    await admin.screenshot({
      path: info.outputPath('presence-keyboard.png'),
      animations: 'disabled'
    });
    await admin.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await expect(avatar).toBeFocused();
    await expect(avatar).toHaveAttribute('aria-expanded', 'false');
    await avatar.press('Space');
    await expect(avatar).toHaveAttribute('aria-expanded', 'true');
    await wave.press('Enter');
    await expect(member.locator('#ed-toast')).toContainText('fixture-admin');
    await expect(menu).toBeHidden();
    await expect(avatar).toBeFocused();
    await avatar.press('Enter');
    await admin.keyboard.press('Tab');
    await expect(admin.locator('#presence-menu-chat')).toBeFocused();
    await admin.keyboard.press('Enter');
    const conversation = admin.locator('.sn-chat-window[data-chat-key="user:2"]');
    await expect(conversation).toBeVisible();
    await expect(conversation.locator('.sn-chat-window-name')).toHaveText('fixture-member');
    await expect(conversation.locator('textarea')).toBeFocused();
    await expect(conversation.locator('.chatw-send')).toBeEnabled();
  } finally {
    await p.close();
  }
});
for (const width of [390, 1280]) test(`presence snapshots preserve avatar and action focus at ${width}px`, async ({
  browser
}) => {
  const p = await pair(browser);
  const {
    admin,
    member,
    entry
  } = p;
  try {
    await admin.setViewportSize({
      width,
      height: 844
    });
    if (width < 1025) await admin.locator('#mobile-tools-toggle').click();
    const avatar = admin.locator('.presence-avatar[title="fixture-member"]');
    await expect(avatar).toBeVisible();
    await avatar.focus();
    await member.evaluate(entry => ScriptNekoEditor.actions.navigateToEntry(entry.file_key, entry.id), entry);
    await expect(admin.locator('#entry-editing-badge')).toContainText('fixture-member');
    await expect(avatar).toBeFocused();
    await avatar.press('Enter');
    const chat = admin.locator('#presence-menu-chat');
    await chat.focus();
    const before = await admin.evaluate(() => scriptNekoTransportProbe.delivered('presence.v1.snapshot').count);
    await member.evaluate(() => scriptNekoTestDOM.selectIndex(0));
    await expect.poll(() => admin.evaluate(() => scriptNekoTransportProbe.delivered('presence.v1.snapshot').count)).toBeGreaterThan(before);
    await expect(chat).toBeFocused();
    await expect(avatar).toHaveAttribute('aria-expanded', 'true');
    await admin.keyboard.press('Escape');
    await expect(admin.locator('#presence-menu')).toBeHidden();
    await expect(avatar).toBeFocused();
  } finally {
    await p.close();
  }
});
