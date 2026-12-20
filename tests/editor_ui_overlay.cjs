"use strict";

const {
  expect
} = require("./editor_ui_public.cjs");

// Replace only the browser's PiP API; its returned document is a real same-origin popup.
// It has no editor/controller reference and never starts a native window integration.
async function installPiPDocument(page) {
  await page.context().route('**/__fixture_pip_document', route => route.fulfill({
    contentType: 'text/html',
    body: '<!doctype html><html><head><meta charset="utf-8"></head><body></body></html>'
  }));
}
function simulatePiP() {
  let hold = false;
  const pending = [],
    windows = [];
  Object.defineProperty(window, 'documentPictureInPicture', {
    configurable: true,
    value: {
      requestWindow(options) {
        const popup = window.open(new URL('/__fixture_pip_document', location.href).href, '_blank', `popup=yes,width=${options.width},height=${options.height}`);
        windows.push(popup);
        return hold ? new Promise(resolve => pending.push(() => resolve(popup))) : Promise.resolve(popup);
      }
    }
  });
  window.scriptNekoPiPProbe = Object.freeze({
    hold: on => {
      hold = on;
    },
    release: () => pending.shift()?.(),
    count: () => windows.length
  });
}
function observeOverlayIntervals() {
  const native = window.setInterval,
    clear = window.clearInterval,
    intervals = new Map();
  window.setInterval = (callback, delay, ...args) => {
    const id = native(callback, delay, ...args);
    intervals.set(id, delay);
    return id;
  };
  window.clearInterval = id => {
    intervals.delete(id);
    return clear(id);
  };
  window.scriptNekoOverlayResourceProbe = () => [...intervals.values()].filter(delay => delay === 500).length;
}
async function start(page) {
  await installPiPDocument(page);
  await page.setViewportSize({
    width: 1280,
    height: 900
  });
  // Local requests must reach later context routes, including the OS-command
  // simulator; continue() would bypass them.
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.fallback() : route.abort());
  await page.context().route('**/local-overlay-windows{,/**}', route => {
    const body = route.request().postDataJSON(),
      window_id = 'c'.repeat(32);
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
  const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136';
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).toBeVisible();
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_hook', {
    method: 'POST',
    json: {}
  }));
  expect(fixture.folder).toMatch(/^HookFixture/);
  await page.goto(`${origin}/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).toBeVisible();
  return fixture;
}
async function openPiP(page) {
  // Document PiP resolves with a ready document; window.open may still finish
  // its initial navigation and replace nodes inserted before that load.
  await page.evaluate(() => scriptNekoPiPProbe.hold(true));
  const opening = page.waitForEvent('popup');
  await page.locator('#overlay-quick-btn').click();
  await page.locator('#overlay-toggle-btn').click();
  const popup = await opening;
  await popup.waitForLoadState('load');
  await page.evaluate(() => scriptNekoPiPProbe.release());
  await expect(popup.locator('#ov-tgt')).toBeVisible();
  return popup;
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
async function readEntries(page) {
  const result = await page.evaluate(async () => {
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    const path = `/api/v1/projects/${encodeURIComponent(config.PROJECT_ID)}`;
    const key = document.querySelector('#file-list [data-file-key][aria-pressed="true"]')?.getAttribute('data-file-key');
    const catalog = await scriptNekoApi.result(path + '/files'),
      file = catalog.files?.find(row => row.file_key === key);
    if (!catalog.success || !file) return {
      success: false
    };
    return ScriptNekoDialogueQueries.collect(path => scriptNekoApi.result(path), `${path}/documents/${file.document_id}/entries`, 'dialogues');
  });
  expect(result.success).toBe(true);
  return result.dialogues;
}
async function selectedEntry(page) {
  const bound = (await page.locator('#ov-tgt').count()) ? Number(await page.locator('#ov-tgt').getAttribute('data-entry-id')) : null;
  const unit = bound === null ? await page.locator('#meta-key').textContent() : null;
  const entry = (await readEntries(page)).find(row => bound === null ? String(row.unit_id) === unit : row.id === bound);
  expect(entry?.id).toBeGreaterThan(0);
  return entry;
}
async function remoteEdit(page, entry, text) {
  const result = await page.evaluate(({
    entry,
    text
  }) => scriptNekoApi.result(`/api/v1/projects/${entry.project_id}/documents/${entry.document_id}/entries/${entry.id}`, {
    method: 'PATCH',
    json: {
      changes: {
        target_text: text
      },
      expected_revision: entry.revision,
      operation_id: scriptNekoApi.operationId()
    }
  }), {
    entry,
    text
  });
  expect(result.success).toBe(true);
  return result.entries[0];
}
async function draftRecords(page) {
  return page.evaluate(() => {
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    const scope = ScriptNekoBrowserScope.editor(document, config.PROJECT_ID),
      key = ScriptNekoBrowserScope.key(scope, 'editor-drafts', 1);
    const standalone = config.LOCAL_OVERLAY_ALLOWED && new URLSearchParams(location.search).get('standalone_overlay') === '1';
    let storage = sessionStorage;
    if (standalone && window.opener && !window.opener.closed && window.opener.location.origin === location.origin) storage = window.opener.sessionStorage;
    const raw = storage.getItem((standalone ? 'scriptneko-overlay-recovery:' : '') + key);
    return raw ? JSON.parse(raw).records : {};
  });
}
module.exports = {
  start,
  openPiP,
  simulatePiP,
  installPiPDocument,
  observeOverlayIntervals,
  transition,
  readEntries,
  selectedEntry,
  remoteEdit,
  draftRecords
};
