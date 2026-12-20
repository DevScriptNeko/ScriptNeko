'use strict';
const {test, expect, projectTab} = require('./editor_ui_public.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

test.beforeEach(async({page})=>{
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await page.route('**/*', route=>new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
});

test('both glossary transfers have usable commands and can be closed at small widths', async({page})=>{
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await projectTab(page,'glossary');
    for (const width of [1366,390]) {
        await page.setViewportSize({width,height:768});
        for (const kind of ['import','export']) {
            const dialog = page.locator('#gls-'+kind+'-dialog');
            await page.locator('#gls-open-'+kind+'-btn').click();
            await expect(dialog).toBeVisible();
            await expect(dialog.locator('#gls-'+kind+'-btn')).toBeInViewport({ratio:1});
            await expect(dialog.locator('[data-gls-close-transfer] svg')).toBeVisible();
            await dialog.locator('[data-gls-close-transfer]').click();
            await expect(dialog).toBeHidden();
        }
    }
});

test('catalogue and entry failures provide working retries in the editor',async({page})=>{
    const files='**/api/v1/projects/*/files*', entries='**/api/v1/projects/*/documents/*/entries?**';
    await page.route(files,route=>route.abort('failed'));
    await page.goto(origin+'/__fixture_login');
    const placeholder=page.locator('#placeholder-area');
    await expect(placeholder.locator('button')).toBeVisible();
    await expect(placeholder).not.toContainText('Loading');
    await page.unroute(files);
    await page.route(entries,route=>route.abort('failed'));
    await placeholder.locator('button').click();
    await expect(placeholder.locator('strong')).toBeVisible();
    await page.unroute(entries);
    await placeholder.locator('button').click();
    await expect(page.locator('#tgt-ta')).toBeVisible();
});

test('a failed save keeps the draft until an explicit retry succeeds',async({page})=>{
    const path='**/api/v1/projects/*/documents/*/entries/*';
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.route(path,route=>route.request().method()==='PATCH' ? route.abort('failed') : route.continue());
    const text='Szkic do ponownego zapisu '+Date.now(), target=page.locator('#tgt-ta');
    await target.fill(text);
    const status=page.locator('#save-indicator');
    await expect(status.locator('button')).toHaveText('Ponów');
    await expect(status).not.toContainText('Could not reach');
    await expect(target).toHaveValue(text);
    await page.unroute(path);
    await status.locator('button').click();
    await expect(status).toContainText('Zapisano');
    await page.reload();
    await expect(target).toHaveValue(text);
});
