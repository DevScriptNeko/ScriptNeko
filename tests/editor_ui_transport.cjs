"use strict";

// Fault injection observes only Socket.IO envelopes and ACKs. It has no editor/controller reference.
const base = require("./editor_ui_public.cjs");
const {
  installStorageProbe
} = require('./editor_ui_storage.cjs');
function instrumentTransport() {
  let factory,
    current = null;
  let join = null;
  const delivered = new Map(),
    emitted = new Map();
  Object.defineProperty(window, 'io', {
    configurable: true,
    get: () => factory,
    set(value) {
      factory = (...args) => {
        const socket = value(...args);
        current = socket;
        const emit = socket.emit;
        socket.emit = function (event, ...payload) {
          emitted.set(event, (emitted.get(event) || 0) + 1);
          if (event === 'presence.v1.join') {
            const callback = payload.at(-1);
            payload[payload.length - 1] = (...ack) => {
              join = ack[0] ? null : structuredClone(ack[1]);
              callback(...ack);
            };
          }
          return emit.call(this, event, ...payload);
        };
        socket.on('disconnect', () => {
          join = null;
        });
        for (const event of ['presence.v1.snapshot', 'presence.v1.wave']) socket.on(event, payload => {
          delivered.set(event, {
            count: (delivered.get(event)?.count || 0) + 1,
            payload: structuredClone(payload)
          });
        });
        return socket;
      };
      Object.assign(factory, value);
    }
  });
  window.scriptNekoTransportProbe = Object.freeze({
    socket: () => current,
    join: () => join ? structuredClone(join) : null,
    delivered: event => structuredClone(delivered.get(event) || {
      count: 0,
      payload: null
    }),
    emitted: event => emitted.get(event) || 0,
    inject: (event, payload) => {
      if (!current) throw new Error('No test transport');
      for (const listener of current.listeners(event)) listener(structuredClone(payload));
    }
  });
}
async function installTransport(surface) {
  await surface.addInitScript(instrumentTransport);
  await surface.addInitScript(installStorageProbe);
}
const test = base.test.extend({
  page: async ({
    page
  }, use) => {
    await installTransport(page);
    await use(page);
  },
  browser: async ({
    browser
  }, use) => {
    const proxy = new Proxy(browser, {
      get(target, key) {
        if (key === 'newPage' || key === 'newContext') return async (...args) => {
          const surface = await target[key](...args);
          await installTransport(surface);
          return surface;
        };
        const value = Reflect.get(target, key);
        return typeof value === 'function' ? value.bind(target) : value;
      }
    });
    await use(proxy);
  }
});
module.exports = {
  test,
  expect: base.expect,
  installTransport
};
