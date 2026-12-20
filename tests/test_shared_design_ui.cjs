'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {installPiPDocument,simulatePiP}=require('./editor_ui_overlay.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
async function editor(page,width,theme) {
    await page.setViewportSize({width,height:900});
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(async theme=>{await I18N.setLang('en');document.documentElement.dataset.theme=theme;},theme);
}
async function fits(locator) {
    const measured=await locator.evaluate(node=>({width:node.scrollWidth,client:node.clientWidth,box:node.getBoundingClientRect().toJSON(),viewport:innerWidth}));
    expect(measured.width).toBeLessThanOrEqual(measured.client+2);
    expect(measured.box.x).toBeGreaterThanOrEqual(0);
    expect(measured.box.right).toBeLessThanOrEqual(measured.viewport+2);
}
for(const width of [1440,390,320])for(const theme of ['light','dark']) {
    test(`shared confirmation is literal, cancellable and queued ${width} ${theme}`,async({page},info)=>{
        await editor(page,width,theme);
        await page.locator('#btn-next').focus();
        await page.evaluate(()=>{
            window.__confirmationResults=[];
            ScriptNekoDialogs.confirmWithOptions('<img src=x onerror=alert(1)>',{tone:'danger',option:{label:'Delete project files',help:'This option must be explicit.'}}).then(value=>__confirmationResults.push(value));
            ScriptNekoDialogs.confirm('Second action').then(value=>__confirmationResults.push(value));
        });
        const dialog=page.locator('.sn-confirm-dialog');
        await expect(dialog).toBeVisible();await fits(dialog);
        await expect(dialog.locator('img')).toHaveCount(0);
        await expect(dialog.locator('input')).not.toBeChecked();
        await expect(dialog.locator('button').first()).toBeFocused();
        await dialog.locator('input').check();
        await page.screenshot({path:info.outputPath('confirmation.png')});
        await dialog.locator('.btn-danger').click();
        await expect(dialog).toContainText('Second action');
        await page.keyboard.press('Escape');
        await expect(dialog).toHaveCount(0);
        expect(await page.evaluate(()=>__confirmationResults)).toEqual([{confirmed:true,checked:true},false]);
        await expect(page.locator('#btn-next')).toBeFocused();
    });
    test(`Hook and explicit draft recovery fit ${width} ${theme}`,async({page},info)=>{
        await editor(page,width,theme);
        await page.evaluate(()=>ScriptNekoEditor.actions.openHookSettings());
        const hook=page.locator('#hook-settings-modal .modal-box');
        await expect(hook).toBeVisible();await fits(hook);
        await expect(hook.locator('#luna-select-folder')).toBeVisible();
        await expect(hook.locator('#luna-live-options')).toBeHidden();
        await expect(hook.locator('#hook-launcher')).not.toHaveAttribute('open','');
        await expect(hook.locator('#hook-host')).toHaveAttribute('placeholder','127.0.0.1');
        await page.screenshot({path:info.outputPath('hook.png')});
        await hook.locator('.modal-close').click();
        await page.evaluate(()=>ScriptNekoDraftRecovery.open({document,sources:{items:[{label:'Fixture / text',text:'Recovered text'}],failures:[]},destination:'Fixture',t:key=>I18N.t(key),apply:text=>{window.__recoveredText=text;return true;}}));
        const recovery=page.locator('#draft-recovery-dialog');
        await expect(recovery).toBeVisible();await fits(recovery);
        await expect(recovery.locator('textarea')).toHaveValue('Recovered text');
        await page.screenshot({path:info.outputPath('recovery.png')});
        await recovery.locator('.btn-primary').click();
        expect(await page.evaluate(()=>__recoveredText)).toBe('Recovered text');
        await expect(recovery).toHaveCount(0);
    });
}
test('browser overlay groups only supported settings and follows palette without resetting a draft',async({page},info)=>{
    await editor(page,1440,'dark');
    await installPiPDocument(page);await page.evaluate(simulatePiP);
    await page.evaluate(()=>scriptNekoPiPProbe.hold(true));
    const popupPromise=page.waitForEvent('popup');
    await page.evaluate(()=>{void ScriptNekoEditor.actions.toggleOverlay();});
    const popup=await popupPromise;
    await popup.waitForLoadState('load');
    await page.evaluate(()=>scriptNekoPiPProbe.release());
    await expect(popup.locator('#ov-tgt')).toBeVisible();
    await popup.setViewportSize({width:360,height:700});
    await popup.locator('#ov-gear').click();
    await expect(popup.locator('.ov-settings-card:visible')).toHaveCount(2);
    await fits(popup.locator('#ov-settings'));
    await popup.locator('#ov-set-src').uncheck();
    await popup.locator('#ov-set-fs').fill('17');
    await popup.locator('#ov-set-fs').dispatchEvent('input');
    await expect(popup.locator('#ov-set-fs-val')).toHaveText('17px');
    await page.evaluate(()=>document.documentElement.dataset.theme='light');
    await expect(popup.locator('html')).toHaveAttribute('data-theme','light');
    await expect(popup.locator('#ov-set-fs')).toHaveValue('17');
    await expect(popup.locator('#ov-set-src')).not.toBeChecked();
    await popup.screenshot({path:info.outputPath('browser-overlay-settings.png')});
    await popup.locator('#ov-settings-close').click();
    await expect(popup.locator('#ov-settings')).not.toBeVisible();
    await popup.close();
});

test('global settings keeps the mobile workspace navigation available',async({page},info)=>{
    await page.goto(origin+'/__fixture_login');
    for(const width of [390,320])for(const theme of ['light','dark']) {
        await page.setViewportSize({width,height:900});
        await page.goto(origin+'/');
        await page.evaluate(async theme=>{await I18N.setLang('en');document.documentElement.dataset.theme=theme;},theme);
        await page.locator('.v3-menu-toggle:visible').click();
        await page.locator('.v3-nav [data-v3-tab="settings"]').click();
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
        const settings=page.locator('[data-v3-panel="settings"]');
        await fits(settings.locator('.sn-settings-heading'));
        await expect(settings.locator('.v3-menu-toggle')).toBeVisible();
        await page.screenshot({path:info.outputPath(`settings-navigation-${width}-${theme}.png`)});
        await settings.locator('.v3-menu-toggle').click();
        await expect(page.locator('.v3-nav')).toBeVisible();
        const workspace=page.locator('main.v3-main');
        await expect(workspace).toHaveJSProperty('inert',true);
        await page.locator('.v3-nav [data-v3-tab="projects"]').click();
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','projects');
        await expect(workspace).toHaveJSProperty('inert',false);
        // A closed automation dialog must not expose another main landmark.
        await expect(page.getByRole('main')).toHaveClass(/\bv3-main\b/);
    }
});
