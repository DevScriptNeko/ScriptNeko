"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136',
  base = '/api/v1/operations/diagnostic-files';
async function start(page, surface = '/') {
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin + '/__fixture_login');
  const fixture = await page.evaluate(() => scriptNekoApi.request('/__fixture_diagnostics', {
    method: 'POST',
    json: {}
  }));
  await page.goto(origin + surface);
  await page.evaluate(() => I18N.setLang('pl'));
  await page.evaluate(() => fetchStatusSnapshot());
  await page.evaluate(key => openLogsModal(key), fixture.file_key);
  await expect(page.locator('#translation-logs .log-list details')).toHaveCount(20);
  return fixture;
}
async function diagnostics(page) {
  await page.locator('[data-log-tab="errors"]').click();
  await expect(page.locator('#error-logs')).toContainText('Diagnostyka całej instalacji');
}
for (const surface of ['/', '/translator/Fixture/']) test(`server history beyond 100 attempts and diagnostic scope fit mobile on ${surface}`, async ({
  page
}, info) => {
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  await start(page, surface);
  for (let i = 0; i < 6; i++) await page.locator('#translation-logs .log-pagination button').last().click();
  await expect(page.locator('#translation-logs details')).toHaveCount(4);
  await expect(page.locator('#translation-logs .log-pagination')).toContainText('7 / 7');
  await page.locator('#translation-logs .filter-btn').nth(1).click();
  await expect(page.locator('#translation-logs .log-toolbar')).toContainText('62');
  await page.locator('#translation-logs details summary').first().click();
  await expect(page.locator('#translation-logs details[open] .log-body')).toBeVisible();
  await expect(page.locator('#logs-modal')).not.toContainText('PRIVATE');
  for (const theme of ['light', 'dark']) {
    await page.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
    const palette=await page.evaluate(()=>{const probe=document.createElement('span');probe.style.backgroundColor='var(--surface-2)';probe.style.color='var(--text)';document.body.append(probe);const style=getComputedStyle(probe);const result={background:style.backgroundColor,color:style.color};probe.remove();return result;});
    await expect(page.locator('#translation-logs .log-pagination button').last()).toHaveCSS('background-color',palette.background);
    await expect(page.locator('#translation-logs .log-pagination button').last()).toHaveCSS('color',palette.color);
    expect(await page.locator('#logs-modal .modal').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await page.screenshot({
      path: info.outputPath(`history-${theme}.png`),
      animations: 'disabled'
    });
    await diagnostics(page);
    await expect(page.locator('#error-logs')).toContainText('historia prób');
    expect(await page.locator('#logs-modal .modal').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await page.screenshot({
      path: info.outputPath(`diagnostics-${theme}.png`),
      animations: 'disabled'
    });
    await page.locator('[data-log-tab="translation"]').click();
    await expect(page.locator('#translation-logs details')).toHaveCount(20);
  }
});
test('late history reads cannot replace the new file; errors retry and IDs remain literal', async ({
  page
}) => {
  const fixture = await start(page);
  let release,
    started = false,
    fail = true;
  await page.route('**/translation-attempts?**', async route => {
    const url = new URL(route.request().url()),
      file = url.searchParams.get('file_key');
    if (file === 'old.json') {
      started = true;
      await new Promise(resolve => release = resolve);
    } else if (fail) {
      fail = false;
      return route.fulfill({
        status: 503,
        json: {
          success: false,
          error: 'PRIVATE'
        }
      });
    }
    return route.fulfill({
      json: {
        project_id: fixture.project_id,
        file_key: file,
        page: 1,
        per_page: 20,
        filter: 'all',
        total: 1,
        items: [{
          id: file === 'old.json' ? 'obsolete' : '<img src=x onerror=alert(1)>',
          job_id: '<b>literal</b>',
          number: 1,
          batch_position: 0,
          state: 'received',
          started_at: 100
        }]
      }
    });
  });
  await page.evaluate(() => openLogsModal('Fixture/old.json'));
  await expect.poll(() => started).toBe(true);
  await page.evaluate(() => openLogsModal('Fixture/new.json'));
  await expect(page.locator('#translation-logs')).toContainText('Nie udało się pobrać');
  await expect(page.locator('#translation-logs')).not.toContainText('PRIVATE');
  await page.locator('#translation-logs button').click();
  await expect(page.locator('#translation-logs details')).toHaveCount(1);
  release();
  await page.locator('#translation-logs summary').click();
  await expect(page.locator('#translation-logs')).toContainText('<img src=x onerror=alert(1)>');
  await expect(page.locator('#translation-logs img')).toHaveCount(0);
  await expect(page.locator('#translation-logs')).not.toContainText('obsolete');
});
test('lost clear acknowledgement survives reload and retries without deleting history', async ({
  page
}) => {
  const fixture = await start(page);
  await diagnostics(page);
  const commands = [];
  await page.route('**' + base + '/clear', async route => {
    commands.push(route.request().postDataJSON());
    if (commands.length === 1) {
      expect((await route.fetch()).status()).toBe(200);
      return route.abort();
    }
    return route.continue();
  });
  await page.locator('#error-logs button').first().click();
  await Promise.all([
    page.waitForEvent('requestfailed', r => r.method() === 'POST' && r.url() === origin + base + '/clear'),
    answerConfirmation(page, 'Potwierdź')
  ]);
  await expect(page.locator('#error-logs')).toContainText('Wynik nie został potwierdzony');
  await page.reload();
  await page.evaluate(() => fetchStatusSnapshot());
  await page.evaluate(key => openLogsModal(key), fixture.file_key);
  await diagnostics(page);
  await clearAndReload(page, () => page.locator('#error-logs button').first().click());
  await expect(page.locator('.diagnostics-result')).toContainText('Oba aktywne');
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  await page.locator('[data-log-tab="translation"]').click();
  await expect(page.locator('#translation-logs .log-toolbar')).toContainText('124');
});
test('partial clear remains explicit after double invocation and modal reopening', async ({
  page
}) => {
  await start(page);
  await diagnostics(page);
  await handleDialogs(page, d => d.accept());
  let release,
    posts = 0;
  await page.route('**' + base + '/clear', async route => {
    posts++;
    await new Promise(resolve => release = resolve);
    const command = route.request().postDataJSON();
    return route.fulfill({
      json: {
        success: true,
        previous_revision: command.revision,
        revision: 'd'.repeat(32),
        operation_id: command.operation_id,
        replayed: false,
        outcome: 'partial',
        files: [{
          name: 'api',
          state: 'cleared'
        }, {
          name: 'errors',
          state: 'failed'
        }]
      }
    });
  });
  await page.evaluate(() => {
    translationDiagnostics.clear();
    translationDiagnostics.clear();
  });
  await expect.poll(() => posts).toBe(1);
  // The command is approved through the actual host dialog before the view is
  // replaced; its held response still exercises receipt ownership on reopen.
  await page.evaluate(() => {closeLogsModal();openLogsModal('Fixture/dialogue.json');});
  release();
  await diagnostics(page);
  await expect(page.locator('#error-logs')).toContainText('Czyszczenie udało się tylko częściowo');
  await expect(page.locator('#error-logs')).toContainText('Log błędów: błąd');
  expect(posts).toBe(1);
  await page.locator('#error-logs button').first().click();
  await expect.poll(() => posts).toBe(2);
  await expect(page.locator('#error-logs .diagnostics-result')).toHaveCount(0);
  release();
  await expect(page.locator('#error-logs')).toContainText('Czyszczenie udało się tylko częściowo');
});
test('stale clear requires explicit discard and fresh read before a new command', async ({
  page
}) => {
  await start(page);
  await diagnostics(page);
  let posts = 0;
  await page.route('**' + base + '/clear', r => {
    posts++;
    return r.fulfill({
      status: 409,
      json: {
        success: false,
        code: 'conflict'
      }
    });
  });
  await page.locator('#error-logs button').first().click();
  await Promise.all([
    diagnosticResponse(page, 'POST', base + '/clear', 409),
    answerConfirmation(page, 'Potwierdź')
  ]);
  await expect(page.locator('#error-logs')).toContainText('Rewizja diagnostyki zmieniła');
  await page.getByRole('button', {
    name: 'Odrzuć oczekujące polecenie'
  }).click();
  await Promise.all([
    diagnosticResponse(page, 'GET', base),
    answerConfirmation(page, 'Potwierdź')
  ]);
  await expect(page.getByRole('button', {
    name: 'Wyczyść aktywne pliki logów'
  })).toBeEnabled();
  expect(posts).toBe(1);
});
test('diagnostic clear ignores legacy commands and retains foreign malformed envelopes', async ({
  page
}) => {
  const fixture = await start(page);
  let posts = 0;
  await page.route('**' + base + '/clear', r => {
    posts++;
    return r.continue();
  });
  const legacy = JSON.stringify({
    revision: 'a'.repeat(32),
    operation_id: 'legacy-unknown-owner'
  });
  await page.evaluate(legacy => sessionStorage.setItem('scriptneko-diagnostic-clear:1', legacy), legacy);
  await page.reload();
  await page.evaluate(() => fetchStatusSnapshot());
  await page.evaluate(key => openLogsModal(key), fixture.file_key);
  await diagnostics(page);
  await expect(page.getByRole('button', {
    name: 'Wyczyść aktywne pliki logów',
    exact: true
  })).toBeEnabled();
  await expect(page.getByRole('button', {
    name: 'Ponów to samo czyszczenie',
    exact: true
  })).toHaveCount(0);
  for (const variant of ['owner', 'version', 'nested']) {
    const record = await page.evaluate(variant => {
      const scope = ScriptNekoBrowserScope.account(document),
        key = ScriptNekoBrowserScope.key(scope, 'diagnostic-clear', 1);
      const command = {
        revision: 'a'.repeat(32),
        operation_id: 'synthetic-operation'
      };
      if (variant === 'nested') command.extra = true;
      const raw = JSON.stringify({
        version: variant === 'version' ? 2 : 1,
        scope: variant === 'owner' ? ['another-installation', scope[1]] : scope,
        records: {
          pending: {
            kind: 'diagnostic-clear',
            command
          }
        }
      });
      sessionStorage.setItem(key, raw);
      return {
        key,
        raw
      };
    }, variant);
    await page.reload();
    await page.evaluate(() => fetchStatusSnapshot());
    await page.evaluate(key => openLogsModal(key), fixture.file_key);
    await diagnostics(page);
    await expect(page.locator('#error-logs')).toContainText('Pamięć przeglądarki');
    await expect(page.locator('#error-logs button')).toHaveCount(0);
    expect(await page.evaluate(key => sessionStorage.getItem(key), record.key)).toBe(record.raw);
  }
  expect(posts).toBe(0);
  expect(await page.evaluate(() => sessionStorage.getItem('scriptneko-diagnostic-clear:1'))).toBe(legacy);
});
for (const surface of ['/', '/translator/Fixture/']) for (const width of [390, 1280]) test(`diagnostic keyboard keeps focus through pages refresh and retry on ${surface} at ${width}px`, async ({
  page
}) => {
  await page.setViewportSize({
    width,
    height: 844
  });
  const fixture = await start(page, surface);
  const history = page.locator('#translation-logs');
  const query = new URLSearchParams({
    file_key: fixture.file_key.slice('Fixture/'.length), page: '2', per_page: '20', filter: 'all'
  });
  const secondPage = (status = 200) => diagnosticResponse(page, 'GET',
    `/api/v1/projects/${fixture.project_id}/translation-attempts?${query}`, status);
  const next = history.getByRole('button', {
    name: 'Następna strona',
    exact: true
  });
  await expect(next).toBeVisible();
  await next.focus();
  await Promise.all([secondPage(), page.keyboard.press('Enter')]);
  await expect(history.locator('.log-pagination')).toContainText('2 / 7');
  await expect(next).toBeFocused();
  const summary = history.locator('summary').first();
  await summary.focus();
  await page.keyboard.press('Enter');
  await expect(history.locator('details').first()).toHaveAttribute('open', '');
  const previousSummary = await summary.elementHandle();
  await page.evaluate(key => translationDiagnostics.refresh(key), fixture.file_key);
  await expect.poll(() => previousSummary.evaluate(el => el.isConnected)).toBe(false);
  await expect(summary).toBeFocused();
  await expect(history.locator('details').first()).toHaveAttribute('open', '');
  await page.keyboard.press('Space');
  await expect(history.locator('details').first()).not.toHaveAttribute('open', '');
  const refresh = history.getByRole('button', {
    name: 'Odśwież',
    exact: true
  });
  await page.route('**/translation-attempts?**', r => r.fulfill({
    status: 503,
    json: {
      success: false
    }
  }), {
    times: 1
  });
  await refresh.focus();
  await Promise.all([secondPage(503), page.keyboard.press('Enter')]);
  const retry = history.getByRole('button', {
    name: 'Ponów',
    exact: true
  });
  await expect(retry).toBeFocused();
  await Promise.all([secondPage(), page.keyboard.press('Enter')]);
  await expect(history.locator('details')).toHaveCount(20);
  expect(await history.evaluate(el => el.contains(document.activeElement))).toBe(true);
  const tab = page.locator('[data-log-tab="errors"]');
  let release,
    held = false;
  try {
    await page.route('**/translation-attempts?**', async r => {
      const response = await r.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await refresh.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await tab.focus();
    await Promise.all([secondPage(), release()]);
    await expect(refresh).toBeVisible();
    await expect(tab).toBeFocused();
  } finally {
    release?.();
  }
  await page.keyboard.press('Enter');
  const clear = page.getByRole('button', {
    name: 'Wyczyść aktywne pliki logów',
    exact: true
  });
  await expect(clear).toBeEnabled();
  let posts = 0;
  page.on('request', r => {
    if (r.url().endsWith(base + '/clear')) posts++;
  });
  await clear.focus();
  await page.keyboard.press('Enter');
  await answerConfirmation(page, 'Anuluj');
  await expect(clear).toBeFocused();
  expect(posts).toBe(0);
  await page.keyboard.press('Enter');
  await clearAndReload(page, () => answerConfirmation(page, 'Potwierdź'));
  await expect(page.locator('.diagnostics-result')).toContainText('Oba aktywne');
  await expect(clear).toBeFocused();
  expect(posts).toBe(1);
  await page.keyboard.press('Escape');
  await expect(page.locator('#logs-modal')).toBeHidden();
  // Use the real file-list launcher as well; its fixture file has no attempts.
  if (surface === '/') await page.goto(origin+'/translator/Fixture/');
  const launcher = page.locator('tr[data-file="Fixture/dialogue.json"] button[data-i18n="translatorView.logs"]');
  await launcher.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#logs-modal')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(launcher).toBeFocused();
});

async function answerConfirmation(page, label) {
  const dialog = page.locator('.sn-confirm-dialog[open]');
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', {name: label, exact: true}).press('Enter');
  await expect(dialog).toHaveCount(0);
}

async function diagnosticResponse(page, method, path, status = 200) {
  const response = await page.waitForResponse(r => r.url() === origin + path && r.request().method() === method);
  expect(response.status()).toBe(status);
  expect(await response.finished()).toBeNull();
}

async function clearAndReload(page, action) {
  // The receipt is rendered by the fresh diagnostics read after the clear.
  await Promise.all([
    diagnosticResponse(page, 'POST', base + '/clear'),
    diagnosticResponse(page, 'GET', base),
    action()
  ]);
}
