'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {openGlobalSettings,globalSection,translationSection}=require('./settings_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20422';
async function start(page,user=1){
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login?user='+user);
    if(user===1)await selectTheme(page,'neko');
    await page.goto(origin+'/');await page.evaluate(()=>I18N.setLang('pl'));
    await openGlobalSettings(page);
}
async function contained(page){
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    expect(await page.locator('#settings-modal').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
}
test('global section rail and mobile chooser keep every permitted Polish section reachable',async({page},info)=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await start(page);
    const names=await page.locator('[data-global-settings-tab]').evaluateAll(nodes=>nodes.map(node=>node.dataset.globalSettingsTab));
    expect(names.length).toBeGreaterThanOrEqual(10);
    for(const width of [1920,1440,1024,768,390,320]){
        await page.setViewportSize({width,height:900});
        for(const theme of ['dark','light']){
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            for(const name of names){await globalSection(page,name);await contained(page);}
            await globalSection(page,'general');
            if(width>700){
                const rail=page.locator('#settings-modal .sn-settings-tabs');
                expect(await rail.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
                const first=page.locator('[data-global-settings-tab="general"]');
                await first.focus();await page.keyboard.press('End');
                await expect(page.locator('[data-global-settings-tab="'+names.at(-1)+'"]')).toBeFocused();
                await page.keyboard.press('Home');await expect(first).toBeFocused();
                const lastBounds=await page.locator('[data-global-settings-tab="'+names.at(-1)+'"]').boundingBox();
                expect(lastBounds.y+lastBounds.height).toBeLessThanOrEqual(900);
            }else{
                await expect(page.locator('#global-settings-section option')).toHaveCount(names.length);
            }
            await page.screenshot({path:info.outputPath('general-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
    }
    await page.setViewportSize({width:1440,height:900});
    await expect(page.locator('#settings-general .sn-settings-shortcut')).toHaveCount(0);
    await expect(page.locator('[data-global-settings-tab="translation"]')).toHaveAttribute('aria-controls','settings-translation');
    await globalSection(page,'translation');
    await globalSection(page,'general');await expect(page.locator('#server-port')).toBeEnabled();
    await expect(page.locator('#settings-general form')).toHaveCount(1);
    expect(errors).toEqual([]);
});
test('AI chat settings retain clear insets, form controls and one save action',async({page},info)=>{
    await start(page);await translationSection(page,'ai-assistant');
    for(const width of [1920,1440,1024,390,320])for(const theme of ['dark','light']){
        await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await contained(page);
        const cards=page.locator('#ai-chat-settings-form>.sn-settings-card');
        const first=await cards.nth(0).boundingBox(),second=await cards.nth(1).boundingBox();
        if(width>=1400){expect(Math.abs(first.y-second.y)).toBeLessThanOrEqual(1);expect(second.x-first.x-first.width).toBeGreaterThanOrEqual(14);}
        else expect(second.y-first.y-first.height).toBeGreaterThanOrEqual(14);
        for(const card of await cards.all()){
            const inset=await card.evaluate(node=>{const parent=node.getBoundingClientRect(),child=node.firstElementChild.getBoundingClientRect();return {start:child.left-parent.left,end:parent.right-child.right,top:child.top-parent.top};});
            expect(inset.start).toBeGreaterThanOrEqual(15);expect(inset.end).toBeGreaterThanOrEqual(15);expect(inset.top).toBeGreaterThanOrEqual(15);
        }
        await expect(page.locator('#ai-chat-settings-form button[type="submit"]')).toHaveCount(1);
        await expect(page.locator('#ai-chat-enabled')).toBeEnabled();
        await page.screenshot({path:info.outputPath('ai-chat-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
    }
});
test('modal settings keep the rail and body scrollable and save only the existing server field',async({page})=>{
    await start(page);await page.goto(origin+'/translator/Fixture/');await openGlobalSettings(page);
    for(const width of [1280,768,390]){
        await page.setViewportSize({width,height:720});await globalSection(page,'translation');await contained(page);
        const body=page.locator('#settings-modal .sn-settings-body');
        expect(await body.evaluate(node=>node.getBoundingClientRect().bottom<=innerHeight+1)).toBe(true);
        await globalSection(page,'general');
    }
    const before=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/global'));
    await expect(page.locator('#server-port')).toBeEnabled();
    await page.locator('#server-port').fill(String(before.values.SERVER_PORT===20135?20136:20135));
    const command=page.waitForRequest(request=>request.method()==='PATCH'&&request.url().endsWith('/api/v1/settings/global'));
    await page.locator('#settings-general form button[type="submit"]').click();
    expect(Object.keys((await command).postDataJSON().values)).toEqual(['SERVER_PORT']);
    await expect(page.locator('#global-settings-status')).toContainText('Zapisano.');
});
test('non-admin General does not expose administration shortcuts or controls',async({page})=>{
    await start(page,2);await globalSection(page,'general');
    await expect(page.locator('#settings-general #server-port,#settings-general form')).toHaveCount(0);
    await expect(page.locator('#settings-general .sn-settings-shortcut')).toHaveCount(0);
    const permitted=['general','spellcheck','mcp'];
    const tabs=page.locator('#settings-modal [data-global-settings-tab]');
    expect(await tabs.evaluateAll(nodes=>nodes.map(node=>node.dataset.globalSettingsTab))).toEqual(permitted);
    expect(await page.locator('#global-settings-section option').evaluateAll(nodes=>nodes.map(node=>node.value))).toEqual(permitted);
    await expect(page.locator('[data-global-settings-tab="spellcheck"]')).toHaveAttribute('aria-controls','settings-spellcheck');
    for(const width of [1440,390]){
        await page.setViewportSize({width,height:900});await contained(page);
        await globalSection(page,'spellcheck');await expect(page.locator('#spelling-form')).toBeVisible();
        await globalSection(page,'general');
    }
});
test('Neko login no longer renders the decorative art block',async({page},info)=>{
    await start(page);
    await page.context().clearCookies();await page.goto(origin+'/login');
    await expect(page.locator('.sn-auth-art')).toHaveCount(0);
    await expect(page.locator('#login-username,#login-password')).toHaveCount(2);
    for(const width of [1440,390]){await page.setViewportSize({width,height:900});await expect(page.locator('#login-username')).toBeVisible();await page.screenshot({path:info.outputPath('login-'+width+'.png'),animations:'disabled',fullPage:true});}
});
