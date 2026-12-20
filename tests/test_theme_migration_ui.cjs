"use strict";
const {openGlobalSettings,globalSection}=require('./settings_ui_public.cjs');

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
test('unavailable theme explains migration on mobile without changing the saved selection', async ({
  page
}, info) => {
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto('http://127.0.0.1:20136/__fixture_login');
  let writes = 0;
  const error = 'Unsupported web theme API; migrate the package to api_version: 4 (docs/APPEARANCE.md)';
  const longDirectory = 'old_' + 'theme'.repeat(12);
  await page.route('**/api/v1/settings/appearance', async route => {
    if (route.request().method() !== 'GET') {
      writes++;
      return route.continue();
    }
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({
      json: {
        ...body,
        selected: 'neko',
        configured: 'old_theme',
        errors: [{
          directory: '<old_theme>',
          error
        }, {
          directory: longDirectory,
          error
        }]
      }
    });
  });
  await page.goto('http://127.0.0.1:20136/');
  await openGlobalSettings(page);
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
  await expect(page.locator('#settings-modal')).not.toHaveAttribute('aria-modal', 'true');
  await globalSection(page,'appearance');
  const status = page.locator('#appearance-status');
  await expect(status).toContainText('<old_theme>: ' + error);
  await expect(status).toContainText(longDirectory);
  await expect(status.locator('old_theme')).toHaveCount(0);
  await expect(page.locator('#appearance-select')).toHaveValue('neko');
  for (const theme of ['dark', 'light']) {
    await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
    expect(await page.locator('#settings-appearance').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await page.screenshot({
      path: info.outputPath('theme-migration-' + theme + '.png'),
      animations: 'disabled'
    });
  }
  await expect(status).toContainText('<old_theme>: ' + error);
  await page.locator('#settings-modal [data-v3-tab="projects"]').click();
  await expect(page.locator('#settings-modal')).toBeHidden();
  expect(writes).toBe(0);
});
