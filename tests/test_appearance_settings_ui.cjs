const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const {globalSection}=require('./settings_ui_public.cjs');
"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const {
  selectTheme
} = require('./appearance_helpers.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page) {
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await selectTheme(page, 'neko');
  await page.goto(origin + '/');
  await page.evaluate(() => openSettings());
  await globalSection(page,'appearance');
  await expect(page.locator('#appearance-select')).toBeEnabled();
}
const save = page => page.locator('#appearance-form button[type=submit]');
test('theme lost ACK retries the same selection and applies its CSS after reload', async ({
  page
}) => {
  await start(page);
  await page.locator('#appearance-select').selectOption('plum');
  const commands = [];
  await page.route('**/api/v1/settings/appearance', async route => {
    if (route.request().method() === 'GET') return route.continue();
    commands.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (commands.length === 1) await route.abort();else await route.fulfill({
      response
    });
  });
  await save(page).click();
  await expect(save(page)).toHaveText('Ponów wybór szablonu');
  await expect(save(page)).toBeEnabled();
  await expect(page.locator('#appearance-select')).toBeDisabled();
  await save(page).click();
  await expect(page.locator('#appearance-status')).toContainText('Zapisano.');
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
  await page.reload();
  await expect(page.locator('link[href*="/plum/theme.css"]')).toHaveCount(1);
  await selectTheme(page, 'neko');
});
test('stale theme choice keeps draft across tab reopen and requires explicit reload', async ({
  page
}) => {
  await start(page);
  await page.locator('#appearance-select').selectOption('plum');
  await selectTheme(page, 'author_mint');
  await save(page).click();
  await expect(page.locator('#appearance-status')).toContainText('changed');
  await expect(page.locator('#appearance-select')).toHaveValue('plum');
  await expect(save(page)).toBeDisabled();
  await page.evaluate(()=>closeSettings());
  await expect(page.locator('#settings-modal')).toBeHidden();
  await page.evaluate(()=>openSettings());
  await expect(page).toHaveURL(origin + '/#tab=settings');
  await globalSection(page,'appearance');
  await expect(page.locator('#appearance-select')).toHaveValue('plum');
  await handleDialogs(page, d => d.accept(), {once:true});
  await page.getByRole('button', {
    name: 'Wczytaj aktualne szablony',
    exact: true
  }).click();
  await expect(page.locator('#appearance-select')).toHaveValue('author_mint');
  await expect(save(page)).toBeEnabled();
  await selectTheme(page, 'neko');
});
test('failed theme reload preserves uncertain command and locks writes while reading', async ({
  page
}) => {
  await start(page);
  await page.locator('#appearance-select').selectOption('plum');
  let release,
    failRead = false;
  const commands = [];
  const hold = new Promise(r => release = r);
  await page.route('**/api/v1/settings/appearance', async route => {
    if (route.request().method() === 'GET') {
      if (failRead) {
        await hold;
        return route.abort();
      }
      return route.continue();
    }
    commands.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (commands.length === 1) await route.abort();else await route.fulfill({
      response
    });
  });
  await save(page).click();
  await expect(save(page)).toHaveText('Ponów wybór szablonu');
  await expect(save(page)).toBeEnabled();
  failRead = true;
  await handleDialogs(page, d => d.accept(), {once:true});
  await page.getByRole('button', {
    name: 'Wczytaj aktualne szablony',
    exact: true
  }).click();
  await expect(save(page)).toBeDisabled();
  release();
  await expect(save(page)).toBeEnabled();
  await expect(page.locator('#appearance-select')).toHaveValue('plum');
  await save(page).click();
  await expect(page.locator('#appearance-status')).toContainText('Zapisano.');
  expect(commands[0]).toEqual(commands[1]);
  failRead = false;
  await selectTheme(page, 'neko');
});
