"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');

const {
  chooseFile
} = require('./editor_ui_files.cjs');
const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => scriptNekoApi.result('/__fixture_relay', {
    method: 'POST',
    json: {}
  }));
  await page.goto(origin + '/editor/RelayFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
}
async function open(page) {
  if (!(await page.locator('#sticky-notes-panel').evaluate(e => e.classList.contains('open')))) await page.locator('#mobile-notes-toggle').click();
}
async function savedNote(page,text) {
  await expect.poll(()=>page.evaluate(()=>{
    const key=ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.editor(document,scriptNekoTestHTTP.config().PROJECT_ID),'notes',1);
    return JSON.parse(localStorage.getItem(key)||'null')?.content;
  })).toBe(text);
  await expect(page.locator('#sticky-ft')).toBeHidden();
}
test('notes survive immediate reload and decimal dialogue references navigate exactly', async ({
  page
}) => {
  await start(page);
  await page.goto(origin + '/editor/Fixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await Promise.all([page.waitForEvent('load'), page.evaluate(() => {
    const el = document.getElementById('sticky-ta');
    el.value = "Note <literal> #54.661";
    el.dispatchEvent(new Event('input'));
    location.reload();
  })]);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('Note <literal> #54.661');
  // References are scoped to the selected file; other suites may add earlier filenames.
  await page.keyboard.press('Escape');
  await chooseFile(page, 'dialogue.json');
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.file()).file_key)).toBe('dialogue.json');
  await open(page);
  await page.locator('#sticky-links').getByText('#54.661', {
    exact: true
  }).click();
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.current()).unit_id)).toBe('54.661');
});
test('accounts on the same browser retain separate notes and legacy text is not silently assigned', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => localStorage.setItem('editor_notes_RelayFixture', 'Unowned legacy'));
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await page.locator('#sticky-ta').fill('Admin private');
  await page.goto(origin + '/__fixture_relay_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await page.locator('#sticky-ta').fill('Member private');
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + '/editor/RelayFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('Admin private');
  expect(await page.evaluate(() => localStorage.getItem('editor_notes_RelayFixture'))).toBe('Unowned legacy');
});
test('blocked note storage keeps text with explicit retry and does not break panel controls', async ({
  page
}) => {
  await start(page);
  await open(page);
  await page.evaluate(() => {
    window.storageSet = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.includes('notes')) throw new DOMException('Synthetic quota', 'QuotaExceededError');
      return window.storageSet.call(this, key, value);
    };
  });
  await page.locator('#sticky-ta').fill('Keep this draft');
  await expect(page.locator('#sticky-ft')).toContainText(/not saved|nie zapisano/i);
  await page.setViewportSize({width:390,height:360});
  await page.locator('#sticky-notes-panel').evaluate(async panel=>{
    await Promise.all(panel.getAnimations({subtree:true}).map(animation=>animation.finished.catch(()=>{})));
  });
  await expect(page.locator('#sticky-ft')).toBeVisible();
  for(const selector of ['#sticky-clear','#sticky-maximize-btn','#sticky-close','#sticky-done','#sticky-ft button']) {
    const control=page.locator(selector);
    await expect(control).toBeVisible();
    const box=await control.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(391);
    expect(box.y+box.height).toBeLessThanOrEqual(361);
  }
  expect((await page.locator('#sticky-ta').boundingBox()).height).toBeGreaterThanOrEqual(64);
  await page.setViewportSize({
    width: 1280,
    height: 900
  });
  await page.locator('#sticky-maximize-btn').click();
  await expect(page.locator('#sticky-notes-panel')).toHaveClass(/maximized/);
  await page.keyboard.press('Escape');
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.evaluate(() => Storage.prototype.setItem = window.storageSet);
  await open(page);
  await page.locator('#sticky-ft button').click();
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('Keep this draft');
});
test('legacy import is explicit, keeps original and is unavailable to a member', async ({
  page
}, info) => {
  await start(page);
  await page.evaluate(() => localStorage.setItem('editor_notes_RelayFixture', "Legacy's <text>"));
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await page.getByRole('button', {
    name: 'Import older browser notes',
    exact: true
  }).click();
  await expect(page.locator('#draft-recovery-dialog textarea')).toHaveValue("Legacy's <text>");
  await page.locator('#draft-recovery-dialog').getByRole('button', {
    name: 'Cancel',
    exact: true
  }).click();
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await page.getByRole('button', {
    name: 'Import older browser notes',
    exact: true
  }).click();
  await page.getByRole('button', {
    name: 'Copy text to my notes',
    exact: true
  }).click();
  await expect(page.locator('#sticky-ta')).toHaveValue("Legacy's <text>");
  expect(await page.evaluate(() => localStorage.getItem('editor_notes_RelayFixture'))).toBe("Legacy's <text>");
  for (const theme of ['dark', 'light']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.screenshot({
    path: info.outputPath('notes-light.png')
  });
  await page.goto(origin + '/__fixture_relay_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await expect(page.getByRole('button', {
    name: 'Import older browser notes',
    exact: true
  })).toHaveCount(0);
});
test('two tabs preserve a failed draft and require explicit resolution after another write', async ({
  page
}) => {
  await start(page);
  await open(page);
  await page.locator('#sticky-ta').fill('Base');
  const other = await page.context().newPage();
  try {
    await other.goto(origin + '/editor/RelayFixture/');
    await other.evaluate(() => scriptNekoTestDOM.ready());
    await other.setViewportSize({
      width: 390,
      height: 844
    });
    await open(other);
    await expect(other.locator('#sticky-ta')).toHaveValue('Base');
    await other.evaluate(() => {
      window.originalSet = Storage.prototype.setItem;
      Storage.prototype.setItem = function (k, v) {
        if (k.startsWith('scriptneko:notes:v1:')) throw new Error('Synthetic quota');
        return window.originalSet.call(this, k, v);
      };
    });
    await other.locator('#sticky-ta').fill('Unsaved B');
    await expect(other.locator('#sticky-ft')).toContainText('Not saved');
    await page.locator('#sticky-ta').fill('Saved A');
    await expect(other.locator('#sticky-ft')).toContainText('Another tab');
    await expect(other.locator('#sticky-ta')).toHaveValue('Unsaved B');
    await other.evaluate(() => Storage.prototype.setItem = window.originalSet);
    await handleDialogs(other, d => d.accept());
    await other.getByRole('button', {
      name: 'Save my version',
      exact: true
    }).click();
    await expect(page.locator('#sticky-ta')).toHaveValue('Unsaved B');
    await other.reload();
    await other.evaluate(() => scriptNekoTestDOM.ready());
    await open(other);
    await expect(other.locator('#sticky-ta')).toHaveValue('Unsaved B');
  } finally {
    await other.close();
  }
});
test('guest notes survive tab reload and do not enter account storage', async ({
  page,
  browser
}) => {
  await start(page);
  expect((await page.evaluate(() => scriptNekoTestHTTP.request('/guest-access').then(s => scriptNekoTestHTTP.request('/guest-access', 'PATCH', {
    revision: s.revision,
    allow_guest_edit: true,
    download_allow_user: s.download_allow_user,
    download_allow_guest: s.download_allow_guest
  })))).success).toBe(true);
  const context = await browser.newContext({
      viewport: {
        width: 390,
        height: 844
      }
    }),
    guest = await context.newPage();
  try {
    await guest.goto(origin + '/editor/RelayFixture/');
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    await open(guest);
    await guest.locator('#sticky-ta').fill('Guest only');
    await expect(guest.locator('#sticky-ft')).toHaveAttribute('data-state','session');
    await expect(guest.locator('#sticky-ft')).toBeHidden();
    await guest.reload();
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    await open(guest);
    await expect(guest.locator('#sticky-ta')).toHaveValue('Guest only');
    expect(await guest.evaluate(() => Object.keys(localStorage).filter(k => k.startsWith('scriptneko:notes:v1:')))).toEqual([]);
    await guest.goto(origin + '/__fixture_relay_login');
    await guest.evaluate(() => scriptNekoTestDOM.ready());
    await open(guest);
    await expect(guest.locator('#sticky-ta')).toHaveValue('');
  } finally {
    await context.close();
    await page.evaluate(() => scriptNekoTestHTTP.request('/guest-access').then(s => scriptNekoTestHTTP.request('/guest-access', 'PATCH', {
      revision: s.revision,
      allow_guest_edit: false,
      download_allow_user: s.download_allow_user,
      download_allow_guest: s.download_allow_guest
    })));
  }
});
test('unreadable storage does not overwrite existing notes and keeps the editable draft', async ({
  page
}) => {
  await start(page);
  await open(page);
  await page.locator('#sticky-ta').fill('Existing');
  await page.addInitScript(() => {
    const get = Storage.prototype.getItem;
    Storage.prototype.getItem = function (k) {
      if (k.startsWith('scriptneko:notes:v1:')) throw new Error('Synthetic denial');
      return get.call(this, k);
    };
    window.restoreNoteRead = () => Storage.prototype.getItem = get;
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ft')).toContainText('Not saved');
  await page.locator('#sticky-ta').fill('New local draft');
  await page.evaluate(() => restoreNoteRead());
  await page.locator('#sticky-ft button').click();
  await expect(page.locator('#sticky-ft')).toContainText('Another tab');
  await expect(page.locator('#sticky-ta')).toHaveValue('New local draft');
  await handleDialogs(page, d => d.accept());
  await page.getByRole('button', {
    name: 'Load saved version',
    exact: true
  }).click();
  await expect(page.locator('#sticky-ta')).toHaveValue('Existing');
});
test('explicit overwrite can clear an unreadable saved note without editing first', async ({
  page
}) => {
  await start(page);
  await open(page);
  await page.locator('#sticky-ta').fill('Existing to clear');
  await page.addInitScript(() => {
    const get = Storage.prototype.getItem;
    Storage.prototype.getItem = function (k) {
      if (k.startsWith('scriptneko:notes:v1:')) throw new Error('Synthetic denial');
      return get.call(this, k);
    };
    window.restoreNoteRead = () => Storage.prototype.getItem = get;
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await page.evaluate(() => restoreNoteRead());
  await page.locator('#sticky-ft button').click();
  await expect(page.locator('#sticky-ft')).toContainText('Another tab');
  await handleDialogs(page, d => d.accept());
  await page.getByRole('button', {
    name: 'Save my version',
    exact: true
  }).click();
  await expect(page.locator('#sticky-ft')).not.toContainText('Another tab');
  expect(await page.evaluate(() => Object.entries(localStorage).filter(([key]) => key.startsWith('scriptneko:notes:v1:') && !key.endsWith(':open')).map(([, value]) => JSON.parse(value).content))).toEqual(['']);
});
for (const width of [390, 1280]) test(`notes keyboard keeps focus through retry conflict and collapse at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  const launcher = page.locator(width === 390 ? '#mobile-notes-toggle' : '#sticky-tab');
  await launcher.focus();
  await page.keyboard.press('Enter');
  const field = page.locator('#sticky-ta');
  await expect(field).toBeFocused();
  await field.fill('Saved base');
  await page.evaluate(() => {
    window.noteSet = Storage.prototype.setItem;
    Storage.prototype.setItem = function (k, v) {
      if (k.startsWith('scriptneko:notes:v1:') && !k.endsWith(':open')) throw Error('Synthetic quota');
      return window.noteSet.call(this, k, v);
    };
  });
  await field.fill('Keyboard draft');
  const retry = page.locator('#sticky-ft').getByRole('button', {
    name: 'Retry',
    exact: true
  });
  await retry.focus();
  await page.keyboard.press('Enter');
  await expect(retry).toBeFocused();
  await expect(field).toHaveValue('Keyboard draft');
  await page.evaluate(() => Storage.prototype.setItem = window.noteSet);
  await page.keyboard.press('Enter');
  await expect(field).toBeFocused();
  // A real second tab changes the shared note while this tab has a failed draft.
  const other = await page.context().newPage();
  try {
    await other.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
    await other.goto(origin + '/editor/RelayFixture/');
    await other.evaluate(() => scriptNekoTestDOM.ready());
    await other.setViewportSize({
      width: 390,
      height: 844
    });
    await open(other);
    await page.evaluate(() => {
      Storage.prototype.setItem = function (k, v) {
        if (k.startsWith('scriptneko:notes:v1:') && !k.endsWith(':open')) throw Error('Synthetic quota');
        return window.noteSet.call(this, k, v);
      };
    });
    await field.fill('Unsaved keyboard draft');
    await other.locator('#sticky-ta').fill('Other tab version');
    const load = page.getByRole('button', {
      name: 'Load saved version',
      exact: true
    });
    await expect(load).toBeVisible();
    await load.focus();
    await handleDialogs(page, d => d.dismiss(), {once:true});
    await page.keyboard.press('Enter');
    await expect(field).toHaveValue('Unsaved keyboard draft');
    await expect(load).toBeFocused();
    await page.evaluate(() => Storage.prototype.setItem = window.noteSet);
    await handleDialogs(page, d => d.accept(), {once:true});
    await page.keyboard.press('Space');
    await expect(field).toHaveValue('Other tab version');
    await expect(field).toBeFocused();
  } finally {
    await other.close();
  }
  const close = page.locator('#sticky-notes-panel').getByRole('button', {
    name: 'Collapse',
    exact: true
  });
  await expect(close).toBeVisible();
  await close.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#sticky-notes-panel')).not.toHaveClass(/open/);
  await expect(launcher).toBeFocused();
  await page.evaluate(() => I18N.setLang('pl'));
  await launcher.press('Enter');
  await expect(field).toBeFocused();
  const polishClose = page.locator('#sticky-notes-panel').getByRole('button', {
    name: 'Zwiń',
    exact: true
  });
  await expect(polishClose).toBeVisible();
  await polishClose.press('Space');
  await expect(launcher).toBeFocused();
});
test('different installation at the same origin cannot claim notes and restoring the identity restores them', async ({
  page
}) => {
  await start(page);
  await open(page);
  await page.locator('#sticky-ta').fill('Original installation');
  await savedNote(page,'Original installation');
  const routePattern = '**/editor/RelayFixture/';
  await page.route(routePattern, async route => {
    const response = await route.fetch();
    const body = (await response.text()).replace(/(<meta name="scriptneko-installation-id" content=")[^"]+/, '$1synthetic-other-installation');
    await route.fulfill({
      response,
      body
    });
  });
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await page.locator('#sticky-ta').fill('Other installation');
  await savedNote(page,'Other installation');
  await page.unroute(routePattern);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('Original installation');
});
test('v2 note recovery selects historical text explicitly without adopting folder or username ownership', async ({
  page
}) => {
  await start(page);
  const oldKey = 'scriptneko.notes.v2:' + JSON.stringify(['Different folder', 'account', 999, 'Old name']);
  await page.evaluate(key => localStorage.setItem(key, 'Historical v2 text'), oldKey);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('');
  await page.getByRole('button', {
    name: 'Import older browser notes',
    exact: true
  }).click();
  await expect(page.locator('#draft-recovery-dialog textarea')).toHaveValue('Historical v2 text');
  await page.getByRole('button', {
    name: 'Copy text to my notes',
    exact: true
  }).click();
  await expect(page.locator('#sticky-ta')).toHaveValue('Historical v2 text');
  await savedNote(page,'Historical v2 text');
  expect(await page.evaluate(key => localStorage.getItem(key), oldKey)).toBe('Historical v2 text');
});
test('corrupt current note is preserved while newly typed text remains available for copying', async ({
  page
}) => {
  await start(page);
  const key = await page.evaluate(() => ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.editor(document, scriptNekoTestHTTP.config().PROJECT_ID), 'notes', 1));
  await page.evaluate(key => localStorage.setItem(key, '{broken record'), key);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ft')).toContainText('Not saved');
  await page.locator('#sticky-ta').fill('Editable rescue');
  await page.locator('#sticky-ft').getByRole('button', {
    name: 'Retry',
    exact: true
  }).click();
  await expect(page.locator('#sticky-ta')).toHaveValue('Editable rescue');
  expect(await page.evaluate(key => localStorage.getItem(key), key)).toBe('{broken record');
  await expect(page.getByRole('button', {
    name: 'Save my version',
    exact: true
  })).toHaveCount(0);
});
// Login, synthetic project preparation and opening three tabs have a separate
// bounded setup budget. The concurrency/reload assertions retain the core 60 s.
const noteConcurrencyTest = test.extend({
  concurrentNotes: [async ({page}, use) => {
    await start(page);
    await open(page);
    const other = await page.context().newPage(),
      coordinator = await page.context().newPage();
    try {
      await other.goto(origin + '/editor/RelayFixture/');
      await other.evaluate(() => scriptNekoTestDOM.ready());
      await other.setViewportSize({
        width: 390,
        height: 844
      });
      await open(other);
      await coordinator.goto(origin + '/editor/RelayFixture/');
      await coordinator.evaluate(() => scriptNekoTestDOM.ready());
      await use({other, coordinator});
    } finally {
      await coordinator.close();
      await other.close();
    }
  }, {timeout: 60000}]
});
noteConcurrencyTest('actual shared lock prevents simultaneous tabs from losing either note', async ({
  page, concurrentNotes: {other, coordinator}
}) => {
  const key = await coordinator.evaluate(() =>
    ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.editor(document, scriptNekoTestHTTP.config().PROJECT_ID), 'notes', 1));
  await coordinator.evaluate(key => {
    window.notesBarrier = navigator.locks.request(key, async () => {
      window.notesLockHeld = true;
      await new Promise(resolve => window.releaseNotesLock = resolve);
    });
  }, key);
  await expect.poll(() => coordinator.evaluate(() => window.notesLockHeld)).toBe(true);
  const tabs = [page, other], texts = ['First simultaneous draft', 'Second simultaneous draft'];
  await Promise.all(tabs.map((tab, i) => tab.locator('#sticky-ta').fill(texts[i])));
  // Both writers must actually wait for the held browser lock.
  await expect.poll(() => coordinator.evaluate(async key =>
    (await navigator.locks.query()).pending.filter(lock => lock.name === key).length, key)).toBe(2);
  // Both independent journals must already contain the typed text while
  // the shared write is still blocked.
  for (const [i, tab] of tabs.entries()) {
    expect(await tab.evaluate(key => JSON.parse(sessionStorage.getItem(key + ':draft'))?.content, key)).toBe(texts[i]);
  }
  // Queue behind both writers. The lock orders their callbacks, but WebKit
  // can still expose different localStorage snapshots in different tabs.
  await coordinator.evaluate(async key => {
    const drained = navigator.locks.request(key, () => {});
    releaseNotesLock();
    await window.notesBarrier;
    await drained;
  }, key);
  // Identify the winner only when all three tabs agree and the displaced
  // writer has recovered its own text in its private journal.
  let saved;
  await expect(async () => {
    const snapshots = await Promise.all([...tabs, coordinator].map(tab => tab.evaluate(key => ({
      shared: JSON.parse(localStorage.getItem(key))?.content,
      draft: JSON.parse(sessionStorage.getItem(key + ':draft'))?.content ?? null,
      text: document.getElementById('sticky-ta').value
    }), key)));
    const shared = snapshots[2].shared;
    expect(texts).toContain(shared);
    for (const [i, text] of texts.entries()) {
      expect(snapshots[i]).toEqual({shared, draft: text === shared ? null : text, text});
    }
    saved = shared;
  }).toPass({timeout: 10000});
  expect(texts).toContain(saved);
  const winner = texts.indexOf(saved), loser = 1 - winner;
  const verify = async i => {
    const tab = tabs[i], footer = tab.locator('#sticky-ft');
    await expect(tab.locator('#sticky-ta')).toHaveValue(texts[i]);
    await expect(footer).toHaveAttribute('data-state', i === winner ? 'saved' : 'conflict');
    if (i === loser) await expect(footer).toContainText('Another tab');
    else await expect(footer).toBeHidden();
    expect(await tab.evaluate(key => ({
      shared: JSON.parse(localStorage.getItem(key))?.content,
      draft: JSON.parse(sessionStorage.getItem(key + ':draft'))?.content ?? null
    }), key)).toEqual({shared: saved, draft: i === loser ? texts[i] : null});
  };
  await Promise.all(tabs.map((_, i) => verify(i)));
  for (const i of [loser, winner]) {
    await tabs[i].reload();
    await tabs[i].evaluate(() => scriptNekoTestDOM.ready());
    await open(tabs[i]);
    await verify(i);
  }
});
test('unavailable Web Locks preserves a tab draft and never reports it as shared saved notes', async ({
  page
}) => {
  await start(page);
  await page.addInitScript(() => Object.defineProperty(navigator, 'locks', {
    value: undefined
  }));
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await page.locator('#sticky-ta').fill('Retained tab draft');
  await expect(page.locator('#sticky-ft')).toContainText('requires HTTPS or localhost and Web Locks');
  expect(await page.evaluate(() => Object.keys(localStorage).filter(key => key.startsWith('scriptneko:notes:v1:') && !key.endsWith(':open')))).toEqual([]);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await open(page);
  await expect(page.locator('#sticky-ta')).toHaveValue('Retained tab draft');
  await expect(page.locator('#sticky-ft')).toContainText('requires HTTPS or localhost and Web Locks');
});
