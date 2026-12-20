"use strict";

const {
  chooseFile
} = require('./editor_ui_files.cjs');
const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function ready(page, url) {
  await page.goto(origin + url);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).toBeVisible();
}
test.beforeEach(async ({
  page
}) => {
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
});
test('editor preferences isolate accounts and projects and never adopt folder keys', async ({
  page
}) => {
  await ready(page, '/__fixture_login');
  const first = await page.evaluate(() => scriptNekoTestHTTP.config().PROJECT_ID);
  await page.evaluate(async () => {
    localStorage.setItem('editor_fontsize_Fixture', '22');
    localStorage.setItem('gtr_char_limit', '999');
    await scriptNekoApi.request('/__fixture_queries', {
      method: 'POST',
      json: {}
    });
  });
  await ready(page, '/editor/Fixture/');
  expect(await page.evaluate(() => parseInt(getComputedStyle(document.documentElement).getPropertyValue('--ed-font-size'), 10))).toBe(18);
  await expect(page.locator('#char-limit-input')).toHaveValue('');
  await page.locator('#char-limit-input').fill('124');
  await page.evaluate(() => ScriptNekoEditor.actions.changeFontSize(6));
  await ready(page, '/editor/QueryFixture/');
  expect(await page.evaluate(() => scriptNekoTestHTTP.config().PROJECT_ID)).not.toBe(first);
  expect(await page.evaluate(() => parseInt(getComputedStyle(document.documentElement).getPropertyValue('--ed-font-size'), 10))).toBe(18);
  await expect(page.locator('#char-limit-input')).toHaveValue('');
  await page.locator('#char-limit-input').fill('93');
  await page.evaluate(() => ScriptNekoEditor.actions.changeFontSize(3));
  await ready(page, '/editor/Fixture/');
  expect(await page.evaluate(() => parseInt(getComputedStyle(document.documentElement).getPropertyValue('--ed-font-size'), 10))).toBe(22);
  await expect(page.locator('#char-limit-input')).toHaveValue('124');
  await page.evaluate(id => scriptNekoApi.request(`/api/v1/projects/${id}/members/2`, {
    method: 'PUT',
    responseType: 'empty'
  }), first);
  await ready(page, '/__fixture_login?user=2');
  expect(await page.evaluate(() => parseInt(getComputedStyle(document.documentElement).getPropertyValue('--ed-font-size'), 10))).toBe(18);
  await expect(page.locator('#char-limit-input')).toHaveValue('');
  await page.locator('#char-limit-input').fill('64');
  await page.evaluate(() => ScriptNekoEditor.actions.changeFontSize(2));
  await ready(page, '/__fixture_login');
  expect(await page.evaluate(() => parseInt(getComputedStyle(document.documentElement).getPropertyValue('--ed-font-size'), 10))).toBe(22);
  await expect(page.locator('#char-limit-input')).toHaveValue('124');
  expect(await page.evaluate(() => localStorage.getItem('editor_fontsize_Fixture'))).toBe('22');
  expect(await page.evaluate(() => localStorage.getItem('gtr_char_limit'))).toBe('999');
});
test('navigation restores the entry ID after entry order changes', async ({
  page
}) => {
  await ready(page, '/__fixture_login');
  await chooseFile(page, 'dialogue.json');
  await page.locator('#btn-next').click();
  const destination = await page.evaluate(async () => ({
    document: (await scriptNekoTestHTTP.file()).document_id,
    entry: (await scriptNekoTestHTTP.current()).id
  }));
  await page.route(`**/documents/${destination.document}/entries?*`, async route => {
    const response = await route.fetch(),
      data = await response.json();
    data.dialogues.reverse();
    return route.fulfill({
      json: data
    });
  });
  await ready(page, '/editor/Fixture/');
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.file()).document_id)).toBe(destination.document);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.current()).id)).toBe(destination.entry);
  expect(await page.evaluate(() => scriptNekoTestHTTP.index())).toBe(0);
});
