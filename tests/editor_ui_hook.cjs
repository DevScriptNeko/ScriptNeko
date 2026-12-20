"use strict";
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

const {
  expect
} = require("./editor_ui_public.cjs");
const {
  chooseFile
} = require('./editor_ui_files.cjs');

// Raw browser socket observation only. No owner, controller or matcher is exposed.
function observeHookSockets() {
  const Native = window.WebSocket,
    sockets = [],
    captured = [],
    events = [];
  window.WebSocket = class extends Native {
    constructor(...args) {
      super(...args);
      if (this.url.endsWith('/api/ws/text/origin')) {
        const index = sockets.length;
        sockets.push(this);
        for (const type of ['open', 'message', 'error', 'close']) this.addEventListener(type, event => {
          events.push({index, type, time: Date.now(), text: type === 'message' ? event.data : undefined});
        });
      }
    }
  };
  window.scriptNekoHookSocketProbe = Object.freeze({
    events: () => events.map(event => ({...event})),
    state: () => sockets.map(socket => ({
      readyState: socket.readyState,
      callbacks: [socket.onopen, socket.onmessage, socket.onerror, socket.onclose].filter(Boolean).length
    })),
    capture: index => {
      const socket = sockets[index];
      captured[index] = {
        open: socket.onopen,
        message: socket.onmessage,
        error: socket.onerror,
        close: socket.onclose
      };
    },
    replay: (index, text) => {
      const callbacks = captured[index];
      callbacks.open?.(new Event('open'));
      callbacks.message?.(new MessageEvent('message', {
        data: text
      }));
      callbacks.error?.(new Event('error'));
      callbacks.close?.(new CloseEvent('close'));
    }
  });
}
async function indexRead(page, status = 200) {
  const response = await page.waitForResponse(response => response.url().includes('/hook-index?') && response.status() === status);
  const data = await response.json();
  if (status === 200) {
    expect(data.success).toBe(true);
    expect(data.entries).toHaveLength(29);
  }
  return data;
}
async function settings(page) {
  await page.locator('#hook-toolbar-badge').click();
}
async function closeSettings(page) {
  await page.locator('[onclick="ScriptNekoEditor.actions.closeHookSettings()"] ').first().click();
}
async function enabled(page, on) {
  await settings(page);
  const read = on ? indexRead(page) : null;
  await page.locator('#hook-enabled-toggle').setChecked(on);
  if (read) await read;
  await closeSettings(page);
}
// Exercise native controls and the browser's WebSocket with a synthetic text endpoint.
async function start(page, {
  observeSockets = false
} = {}) {
  await page.setViewportSize({
    width: 1280,
    height: 900
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  // Matching tests model an already verified local installation. They never
  // invoke the native folder picker or write a Luna installation on this PC.
  await page.route('**/local-devices/luna-installation', route => route.request().method() === 'GET'
    ? route.fulfill({json:{success:true,supported:true,installed:true,state:'installed',folder_name:'FixtureLuna',executable_path:'C:\\FixtureLuna\\LunaTranslator.exe'}})
    : route.abort());
  const connections = [];
  await page.routeWebSocket(/^ws:\/\/127\.0\.0\.1:233[34]\/api\/ws\/text\/origin$/, socket => {
    const connection = {
      socket,
      url: socket.url(),
      closed: false
    };
    connections.push(connection);
    socket.onClose(() => {
      connection.closed = true;
    });
  });
  if (observeSockets) await page.route('**/static/editor-hook.js', async route => {
    const response = await route.fetch();
    // Playwright's routeWebSocket init also replaces the constructor. Install
    // our raw observer after those init scripts, before the bootstrap runs.
    await route.fulfill({
      response,
      body: `(${observeHookSockets.toString()})();\n${await response.text()}`
    });
  });
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_hook', {
    method: 'POST',
    json: {}
  }));
  expect(fixture.folder).toMatch(/^HookFixture/);
  await page.goto(`${origin}/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await enabled(page, true);
  await expect(page.locator('#hook-status-text')).toHaveText('Connected');
  return {
    connections,
    send: text => connections.at(-1).socket.send(text)
  };
}
async function transition(page, name, persisted = true) {
  await page.evaluate(({
    name,
    persisted
  }) => window.dispatchEvent(new PageTransitionEvent(name, {
    persisted
  })), {
    name,
    persisted
  });
}
module.exports = {
  start,
  transition,
  settings,
  closeSettings,
  enabled,
  indexRead,
  observeHookSockets
};
