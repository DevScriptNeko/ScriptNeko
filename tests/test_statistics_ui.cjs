"use strict";
const {captureStatistics,refreshStatistics}=require("./statistics_ui_controller.cjs");

const {
  selectTheme
} = require('./appearance_helpers.cjs');
const {
  test,
  expect,projectSettingsSection
} = require("./editor_ui_public.cjs");
async function start(page) {
  await captureStatistics(page);
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  // Follow the login redirect only in the request context. Starting the Fixture
  // editor here would interrupt its file reads when navigating to StatsFixture.
  const login = await page.request.get('http://127.0.0.1:20136/__fixture_login');
  expect(login.status()).toBe(200);
  const token = (await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const prepared = await page.request.post('http://127.0.0.1:20136/__fixture_stats', {
    headers: {'X-CSRF-Token': token}, data: {}
  });
  expect(prepared.status()).toBe(200);
  expect((await prepared.json()).fixture).toBe(true);
}
test('statistics count canonical files and independent dialogue stages, render offline on mobile, and handle empty projects', async ({
  page
}, info) => {
  const removedAvatarRequests = [];
  page.on('request', request => {
    if (/\/editor\/[^/]+\/avatar\//.test(request.url())) removedAvatarRequests.push(request.url());
  });
  await start(page);
  await page.goto('http://127.0.0.1:20136/editor/StatsFixture/stats');
  await expect(page.locator('.prog-pct')).toHaveText('25.0%');
  await expect(page.locator('.prog-sub')).toHaveText('3 of 12 files marked complete');
  await expect(page.locator('#pipeline-tiles .ps-count-main')).toHaveText(['300', '300', '300', '300']);
  await page.locator('[data-mode="files"]').click();
  await expect(page.locator('#pipeline-tiles .ps-count-main')).toHaveText(['0', '9', '0', '3']);
  await expect(page.locator('#activity-chart svg rect')).toHaveCount(30);
  await page.locator('[data-days="7"]').click();
  await expect(page.locator('#activity-chart svg rect')).toHaveCount(7);
  await expect(page.locator('#activity-chart title').last()).toContainText(': 30');
  await expect(page.locator('.lb-row')).toHaveCount(2);
  await expect.poll(() => page.locator('.lb-avatar').evaluateAll(images => images.every(image => image.complete && image.naturalWidth > 0))).toBe(true);
  expect(removedAvatarRequests).toEqual([]);
  for (const [width, height, theme] of [[360, 800, 'dark'], [390, 844, 'light'], [844, 390, 'dark']]) {
    await page.setViewportSize({
      width,
      height
    });
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    if (width === 390) await page.screenshot({
      animations: 'disabled',
      path: info.outputPath('statistics-mobile-light.png'),
      fullPage: true
    });
  }
  await page.goto('http://127.0.0.1:20136/editor/StatsEmpty/stats');
  await expect(page.locator('.prog-pct')).toHaveText('0.0%');
  await expect(page.locator('#pipeline-tiles .ps-count-main')).toHaveText(['0', '0', '0', '0']);
});
test('statistics page retries errors and discards a delayed response after a newer load', async ({
  page
}) => {
  await start(page);
  await page.route('**/api/v1/projects/*/statistics/page', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic stats failure'
    }
  }), {
    times: 1
  });
  await page.goto('http://127.0.0.1:20136/editor/StatsFixture/stats');
  await expect(page.locator('#sp-body-wrap')).toContainText('Synthetic stats failure');
  await page.locator('[data-stats-retry="page"]').click();
  await expect(page.locator('.prog-pct')).toHaveText('25.0%');
  let held, release;
  await page.route('**/api/v1/projects/*/statistics/page', async route => {
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Stale error'
      }
    });
  }, {
    times: 1
  });
  await refreshStatistics(page);
  await expect.poll(() => held).toBe(true);
  await refreshStatistics(page);
  await expect(page.locator('.prog-pct')).toHaveText('25.0%');
  release();
  await page.unrouteAll({behavior:'wait'});
  await expect(page.locator('.prog-pct')).toHaveText('25.0%');
  await expect(page.locator('#sp-body-wrap')).not.toContainText('Stale error');
});
test('statistics workspace retries and ignores errors from an earlier opening', async ({
  page
}) => {
  await start(page);
  await page.goto('http://127.0.0.1:20136/editor/StatsFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.route('**/api/v1/projects/*/statistics/summary', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic modal failure'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => ScriptNekoEditor.actions.openStatsModal());
  await expect(page.locator('#stats-modal-body')).toContainText('Synthetic modal failure');
  await page.locator('[data-stats-retry="summary"]').click();
  await expect(page.locator('.stats-progress-label')).toContainText('50.0%');
  await expect(page.locator('#stats-modal-body')).toContainText("Bob's <literal>");
  let held, release;
  await page.route('**/api/v1/projects/*/statistics/summary', async route => {
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Stale error'
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeStatsModal();
    ScriptNekoEditor.actions.openStatsModal();
  });
  await expect.poll(() => held).toBe(true);
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeStatsModal();
    ScriptNekoEditor.actions.openStatsModal();
  });
  await expect(page.locator('.stats-progress-label')).toContainText('50.0%');
  release();
  await page.unrouteAll({
    behavior: 'wait'
  });
  await expect(page.locator('#stats-modal-body')).not.toContainText('Stale error');
});
test('publication toggle rejects failed writes and stale reads; disabling removes anonymous access', async ({
  page,
  browser
}) => {
  await start(page);
  await page.goto('http://127.0.0.1:20136/editor/StatsFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => ScriptNekoEditor.actions.openSettingsModal());
  await projectSettingsSection(page,'access');
  await expect(page.locator('#stats-public-toggle')).toBeEnabled();
  await expect(page.locator('#stats-public-toggle')).not.toBeChecked();
  await page.route('**/api/v1/projects/*/features', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic publication failure'
    }
  }), {
    times: 1
  });
  await page.locator('#stats-public-toggle').check();
  await expect(page.locator('#project-features-status')).toContainText('Synthetic publication failure');
  await expect(page.locator('#stats-public-toggle')).toBeDisabled();
  await page.locator('#project-features-status button').first().click();
  await expect(page.locator('#stats-public-toggle')).toBeEnabled();
  let held, release;
  await page.route('**/api/v1/projects/*/features', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect.poll(() => held).toBe(true);
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeSettingsModal();
    ScriptNekoEditor.actions.openSettingsModal();
  });
  await expect(page.locator('#stats-public-toggle')).toBeEnabled();
  release();
  await page.unrouteAll({
    behavior: 'wait'
  });
  await expect(page.locator('#stats-public-toggle')).toBeChecked();
  const guest = await browser.newPage();
  await captureStatistics(guest);
  try {
    await guest.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
    await guest.goto('http://127.0.0.1:20136/editor/StatsFixture/stats');
    await expect(guest.locator('.prog-pct')).toHaveText('25.0%');
    await expect(guest.locator('.ach-welcome')).toHaveCount(0);
    await page.locator('#stats-public-toggle').uncheck();
    await expect(page.locator('#stats-public-toggle')).toBeEnabled();
    await refreshStatistics(guest);
    await expect(guest.locator('#v3-statistics-analytics .sp-err')).toBeVisible();
    await expect(guest.locator('.prog-pct')).toHaveCount(0);
  } finally {
    await guest.context().close();
  }
});
test('Neko and Plum statistics share stable project ID bootstrap and versioned requests', async ({
  page
}) => {
  await start(page);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  // selectTheme uses the API client of the current page.
  await page.goto('http://127.0.0.1:20136/editor/StatsFixture/stats');
  await expect(page.locator('.prog-pct')).toHaveText('25.0%');
  try {
    for (const theme of ['neko', 'plum']) {
      await selectTheme(page, theme);
      const response = page.waitForResponse(r => r.url().includes('/statistics/page'));
      await page.goto('http://127.0.0.1:20136/editor/StatsFixture/stats');
      const data = await (await response).json();
      const bootstrap = await page.locator('#page-bootstrap').textContent().then(JSON.parse);
      expect(data.project_id).toBe(bootstrap.projectId);
      expect(bootstrap.projectId).not.toBe('StatsFixture');
      await expect(page.locator('.prog-pct')).toHaveText('25.0%');
      await expect(page.locator(`link[href*="/${theme}/theme.css"]`)).toHaveCount(1);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
    expect(errors).toEqual([]);
  } finally {
    await selectTheme(page, 'neko');
  }
});
for (const width of [390, 1280]) test(`statistics keyboard exposes selected filters and keeps focus after retry at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.goto('http://127.0.0.1:20136/editor/StatsFixture/stats');
  const files = page.getByRole('button', {
    name: 'By files',
    exact: true
  });
  const dialogues = page.getByRole('button', {
    name: 'By dialogues',
    exact: true
  });
  const week = page.locator('[data-days="7"]');
  await expect(dialogues).toHaveAttribute('aria-pressed', 'true');
  await files.focus();
  await page.keyboard.press('Enter');
  await expect(files).toHaveAttribute('aria-pressed', 'true');
  await expect(dialogues).toHaveAttribute('aria-pressed', 'false');
  await expect(files).toBeFocused();
  await week.focus();
  await page.keyboard.press('Space');
  await expect(week).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('[data-days="30"]')).toHaveAttribute('aria-pressed', 'false');
  await expect(page.locator('#activity-chart rect')).toHaveCount(7);
  await refreshStatistics(page);
  await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-busy', 'false');
  await expect(week).toBeFocused();
  await expect(files).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('#activity-chart rect')).toHaveCount(7);
  let failedReads = 0;
  await page.route('**/statistics/page', r => {
    failedReads++;
    return r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Keyboard stats failure'
      }
    });
  }, {
    times: 2
  });
  await refreshStatistics(page);
  const retry = page.locator('[data-stats-retry="page"]');
  await expect(retry).toBeFocused();
  expect(failedReads).toBe(1);
  await page.keyboard.press('Enter');
  await expect.poll(() => failedReads).toBe(2);
  await expect(retry).toBeEnabled();
  await expect(retry).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('.prog-pct')).toHaveText('25.0%');
  await expect(week).toBeFocused();
  await expect(files).toHaveAttribute('aria-pressed', 'true');
  await expect(week).toHaveAttribute('aria-pressed', 'true');
  let release,
    held = false;
  try {
    await page.route('**/statistics/page', async r => {
      const response = await r.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        response
      });
    }, {
      times: 1
    });
    await refreshStatistics(page);
    await expect.poll(() => held).toBe(true);
    await dialogues.focus();
    release();
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-busy', 'false');
    await expect(dialogues).toBeFocused();
  } finally {
    release?.();
  }
});
