"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136',
  base = '/api/v1/operations/';
const old = 'a'.repeat(32),
  fresh = 'b'.repeat(32);
const snapshot = (id = old, ready = true) => ({
  instance_id: id,
  ready,
  restart_available: true,
  restart: null
});
async function restartRecord(page) {
  return page.evaluate(() => JSON.parse(sessionStorage.getItem(ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document), 'process-restart', 1))));
}
async function start(page) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + '/');
  await page.evaluate(async () => {
    await I18N.setLang('pl');
    openSettings();
  });
  await handleDialogs(page, d => d.accept());
  // General is the initially visible section; translation defaults load lazily.
  await expect(page.locator('#server-port')).toBeEnabled();
}
test('external supervisor rejection is visible and does not navigate or send a restart', async ({
  page
}) => {
  await start(page);
  let posts = 0;
  await page.route('**' + base + 'process', r => r.fulfill({
    json: {
      ...snapshot(),
      restart_available: false
    }
  }));
  await page.route('**' + base + 'restart', r => {
    posts++;
    return r.fulfill({
      status: 409,
      json: {
        success: false
      }
    });
  });
  await page.locator('#btn-restart-server').click();
  await expect(page.locator('#restart-status')).toContainText('zewnętrznym programie');
  await expect(page.locator('#settings-modal')).toHaveClass(/active/);
  await expect(page.locator('#btn-restart-server')).toBeEnabled();
  expect(posts).toBe(0);
});
test('double click and closed modal cannot schedule twice or confirm the old process', async ({
  page
}) => {
  await start(page);
  let posts = 0,
    reads = 0,
    newProcess = false;
  await page.route('**' + base + 'process', r => {
    reads++;
    return r.fulfill({
      json: snapshot(newProcess ? fresh : old)
    });
  });
  await page.route('**' + base + 'restart', r => {
    posts++;
    return r.fulfill({
      json: {
        success: true,
        ...r.request().postDataJSON(),
        replayed: false,
        state: 'accepted'
      }
    });
  });
  await page.evaluate(() => {
    restartServer();
    restartServer();
    closeSettings();
    openSettings();
  });
  await expect.poll(() => reads).toBeGreaterThan(2);
  expect(posts).toBe(1);
  await expect(page.locator('#settings-modal')).toHaveClass(/active/);
  await expect(page.locator('#restart-status')).not.toContainText('zrestartowany');
  newProcess = true;
  await page.waitForEvent('domcontentloaded');
  expect(posts).toBe(1);
});
for (const kind of ['lost', 'malformed']) test(`${kind} restart acknowledgement confirms only a new ready process`, async ({
  page
}) => {
  await start(page);
  let posts = 0,
    reads = 0;
  await page.route('**' + base + 'process', r => {
    reads++;
    return r.fulfill({
      json: snapshot(posts && reads > 2 ? fresh : old, reads !== 3)
    });
  });
  await page.route('**' + base + 'restart', r => {
    posts++;
    return kind === 'lost' ? r.abort() : r.fulfill({
      json: {
        success: true,
        operation_id: 'wrong'
      }
    });
  });
  const navigation = page.waitForEvent('domcontentloaded');
  await page.evaluate(() => restartServer());
  await navigation;
  expect(posts).toBe(1);
  expect(reads).toBeGreaterThanOrEqual(4);
});
test('reload retains restart identity and can resolve completion without a second command', async ({
  page
}) => {
  await start(page);
  let posts = 0;
  await page.route('**' + base + 'process', r => r.fulfill({
    json: snapshot()
  }));
  await page.route('**' + base + 'restart', r => {
    posts++;
    return r.abort();
  });
  await page.evaluate(() => {
    restartServer();
  });
  await expect.poll(() => posts).toBe(1);
  const pending = await restartRecord(page);
  expect(pending.records.restart.command.instance_id).toBe(old);
  await page.reload();
  await page.evaluate(() => openSettings());
  await page.unroute('**' + base + 'process');
  await page.route('**' + base + 'process', r => r.fulfill({
    json: snapshot(fresh)
  }));
  const navigation = page.waitForEvent('domcontentloaded');
  await page.evaluate(() => restartServer());
  await navigation;
  expect(posts).toBe(1);
  expect((await restartRecord(page)).records).toEqual({});
});
for (const kind of ['foreign', 'invalid']) test(`${kind} restart envelope is preserved and cannot send a command`, async ({
  page
}) => {
  await start(page);
  let posts = 0;
  const evidence = await page.evaluate(kind => {
    const scope = ScriptNekoBrowserScope.account(document);
    const key = ScriptNekoBrowserScope.key(scope, 'process-restart', 1);
    const value = JSON.stringify({
      version: 1,
      scope: kind === 'foreign' ? ['another-installation', scope[1]] : scope,
      records: {
        restart: {
          kind: 'process-restart',
          command: {
            instance_id: 'a'.repeat(32),
            operation_id: kind === 'invalid' ? 'bad' : 'c'.repeat(32)
          }
        }
      }
    });
    sessionStorage.setItem(key, value);
    return {
      key,
      value
    };
  }, kind);
  await page.route('**' + base + 'restart', r => {
    posts++;
    return r.abort();
  });
  await page.locator('#btn-restart-server').click();
  await expect(page.locator('#restart-status')).toContainText('pamię');
  expect(posts).toBe(0);
  expect(await page.evaluate(key => sessionStorage.getItem(key), evidence.key)).toBe(evidence.value);
});
test('legacy restart key remains evidence while a new operation uses the current owner', async ({
  page
}) => {
  await start(page);
  const legacy = JSON.stringify({
    instance_id: old,
    operation_id: 'c'.repeat(32)
  });
  await page.evaluate(value => sessionStorage.setItem('scriptneko-restart:1', value), legacy);
  let command;
  await page.route('**' + base + 'process', r => r.fulfill({
    json: snapshot(command ? fresh : old)
  }));
  await page.route('**' + base + 'restart', r => {
    command = r.request().postDataJSON();
    return r.fulfill({
      json: {
        success: true,
        ...command,
        state: 'accepted',
        replayed: false
      }
    });
  });
  const navigation = page.waitForEvent('domcontentloaded');
  await page.locator('#btn-restart-server').click();
  await navigation;
  expect(command.operation_id).not.toBe('c'.repeat(32));
  expect(await page.evaluate(() => sessionStorage.getItem('scriptneko-restart:1'))).toBe(legacy);
  expect((await restartRecord(page)).scope).toEqual(await page.evaluate(() => ScriptNekoBrowserScope.account(document)));
});
test('quota blocks restart transport and recovered storage retries the same intent', async ({
  page
}) => {
  await start(page);
  let command;
  await page.route('**' + base + 'process', r => r.fulfill({
    json: snapshot(command ? fresh : old)
  }));
  await page.route('**' + base + 'restart', r => {
    command = r.request().postDataJSON();
    return r.fulfill({
      json: {
        success: true,
        ...command,
        state: 'accepted',
        replayed: false
      }
    });
  });
  await page.evaluate(() => {
    window.fixtureRestartSetItem = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('scriptneko:process-restart:')) throw new DOMException('Fixture quota', 'QuotaExceededError');
      return window.fixtureRestartSetItem.call(this, key, value);
    };
  });
  await page.locator('#btn-restart-server').click();
  await expect(page.locator('#restart-status')).toContainText('pamię');
  expect(command).toBeUndefined();
  const intent = await page.evaluate(() => processRestartClient.pending());
  await page.evaluate(() => {
    Storage.prototype.setItem = window.fixtureRestartSetItem;
    delete window.fixtureRestartSetItem;
  });
  const navigation = page.waitForEvent('domcontentloaded');
  await page.locator('#btn-restart-server').click();
  await navigation;
  expect(command).toEqual(intent);
  expect((await restartRecord(page)).records).toEqual({});
});
test('launcher failure remains visible on mobile in both themes', async ({
  page
}, info) => {
  await start(page);
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  await page.route('**' + base + 'process', r => r.fulfill({
    json: snapshot()
  }));
  await page.route('**' + base + 'restart', r => r.fulfill({
    json: {
      success: true,
      ...r.request().postDataJSON(),
      state: 'failed',
      replayed: false
    }
  }));
  await page.locator('#btn-restart-server').click();
  await expect(page.locator('#restart-status')).toContainText('Nie udało się zastąpić procesu');
  for (const mode of ['light', 'dark']) {
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    expect(await page.locator('#settings-modal').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await page.locator('#restart-status').scrollIntoViewIfNeeded();
    await page.screenshot({
      path: info.outputPath(`restart-${mode}.png`),
      animations: 'disabled'
    });
  }
});
