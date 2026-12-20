'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const fs=require('node:fs/promises');
const {installPiPDocument,simulatePiP}=require('./editor_ui_overlay.cjs');
const {installSyntheticTLSProxy}=require('./proxy_ui_helpers.cjs');
// Finish HTTP relays, including the last Socket.IO polling request, before
// Playwright tears the context down and starts the next overlay scenario.
test.afterEach(async ({context}) => {
    await context.unrouteAll({behavior: 'wait'});
});
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20421';
const installation='**/api/v1/projects/*/local-devices/luna-installation';
const absent={success:true,supported:true,installed:false,state:'not_installed',folder_name:null};
const installed={success:true,supported:true,installed:true,state:'installed',folder_name:'FixtureLuna',executable_path:'C:\\FixtureLuna\\LunaTranslator.exe'};
const polishDark=process.env.SCRIPTNEKO_TEST_LUNA_POLISH_DARK==='1';

async function start(page,{width=1440,height=width===390?844:900,remote=false,suffix=''}={}) {
    const errors=[],native=[];
    page.on('pageerror',error=>errors.push(error.message));
    page.on('request',request=>{
        if(/\/(native-launch|local-overlay-windows)(\/|$)/.test(new URL(request.url()).pathname))native.push(request.url());
    });
    await page.setViewportSize({width,height});
    await installSyntheticTLSProxy(page.context(),origin);
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    if(remote)await page.context().setExtraHTTPHeaders({'X-Forwarded-For':'192.0.2.34','X-Forwarded-Proto':'https'});
    await page.goto(origin+'/editor/Fixture/'+suffix);
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    await expect(page.locator('#tgt-ta')).toBeVisible();
    if(polishDark) {
        await page.evaluate(async()=>{await I18N.setLang('pl');document.documentElement.dataset.theme='dark';});
        await expect(page.locator('html')).toHaveAttribute('lang','pl');
        await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
    }
    return {errors,native};
}
async function openLuna(page) {
    await page.evaluate(()=>ScriptNekoEditor.actions.openHookSettings());
    await expect(page.locator('#hook-settings-modal')).toBeVisible();
    await expect(page.locator('#hook-settings-modal [role="dialog"]')).toHaveAccessibleName('Luna');
    await expect(page.locator('#hook-settings-modal .sn-luna-symbol,#hook-settings-modal .sn-luna-heading')).toHaveCount(0);
}
async function closeLuna(page) {
    await page.locator('#hook-settings-modal .modal-close').click();
    await expect(page.locator('#hook-settings-modal')).toBeHidden();
}
function deferred() {
    let release;
    const held=new Promise(resolve=>release=resolve),timer=setTimeout(()=>release(),20000);
    return {held,release:()=>{clearTimeout(timer);release();}};
}

for(const [width,height] of [[1280,720],[1366,768],[1440,900],[390,844]])test(`installed Polish Luna keeps collapsed sections and Save on one screen at ${width}x${height}`,async({page},info)=>{
    await page.route(installation,route=>route.fulfill({json:installed}));
    const sockets=[];
    await page.routeWebSocket('ws://127.0.0.1:2333/api/ws/text/origin',socket=>sockets.push(socket));
    const {errors,native}=await start(page,{width,height});
    await page.evaluate(async()=>{await I18N.setLang('pl');document.documentElement.dataset.theme='dark';});
    await openLuna(page);await expect(page.locator('#luna-live-options')).toBeVisible();
    async function assertCollapsedFits(stage) {
        const metrics=await page.locator('#hook-settings-modal').evaluate(modal=>{
            const box=node=>node.getBoundingClientRect().toJSON(),body=modal.querySelector('.modal-body');
            return {viewport:{width:innerWidth,height:innerHeight},dialog:box(modal.querySelector('.sn-hook-dialog')),
                body:{...box(body),scrollTop:body.scrollTop,scrollHeight:body.scrollHeight,clientHeight:body.clientHeight},
                summaries:['hook-launcher','luna-manual-setup'].map(id=>{const node=document.getElementById(id);return{id,open:node.open,rect:box(node.querySelector('summary'))};}),
                save:box(modal.querySelector('[onclick="ScriptNekoEditor.actions.saveLunaHookSettings()"]')),
                preview:{rect:box(document.getElementById('hook-last-text')),scrollHeight:document.getElementById('hook-last-text').scrollHeight,clientHeight:document.getElementById('hook-last-text').clientHeight}};
        });
        expect(metrics.body.scrollTop).toBe(0);
        expect(metrics.body.scrollHeight).toBeLessThanOrEqual(metrics.body.clientHeight+1);
        for(const summary of metrics.summaries)expect(summary.open).toBe(false);
        for(const box of [metrics.dialog,metrics.save,...metrics.summaries.map(item=>item.rect)]) {
            expect(box.top).toBeGreaterThanOrEqual(0);expect(box.bottom).toBeLessThanOrEqual(height+1);
            expect(box.left).toBeGreaterThanOrEqual(0);expect(box.right).toBeLessThanOrEqual(width+1);
        }
        await fs.writeFile(info.outputPath(`${stage}-metrics.json`),JSON.stringify(metrics,null,2));
        return metrics;
    }
    await assertCollapsedFits('rest');
    await page.locator('#hook-settings-modal .sn-luna-sync').click();
    await expect(page.locator('#hook-enabled-toggle')).toBeChecked();await expect.poll(()=>sockets.length).toBe(1);
    const text='文\n'.repeat(100)+'Synthetic long received line';
    sockets[0].send(text);
    await expect.poll(()=>page.locator('#hook-last-text').textContent()).toBe(text.slice(0,120)+'…');
    const metrics=await assertCollapsedFits('received');
    expect(metrics.preview.clientHeight).toBeGreaterThan(0);
    expect(metrics.preview.rect.height).toBeLessThanOrEqual(31);
    await page.screenshot({path:info.outputPath(`luna-collapsed-${width}x${height}.png`),animations:'disabled'});
    await closeLuna(page);await openLuna(page);await assertCollapsedFits('reopened');
    expect(native).toEqual([]);expect(errors).toEqual([]);
});

for(const width of [1440,390])test(`Luna starts with compact folder setup and separate overlay menu at ${width}px`,async({page},info)=>{
    await page.route(installation,route=>route.fulfill({json:absent}));
    const {errors,native}=await start(page,{width});
    await openLuna(page);
    await expect(page.locator('#luna-select-folder')).toBeVisible();
    await expect(page.locator('#luna-live-options')).toBeHidden();
    await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveLunaHookSettings()"]')).toBeHidden();
    await expect(page.locator('#hook-launcher')).not.toHaveAttribute('open','');
    await expect(page.locator('#luna-manual-setup')).not.toHaveAttribute('open','');
    expect(await page.locator('#hook-settings-modal #overlay-toggle-btn').count()).toBe(0);
    expect(await page.locator('#hook-settings-modal [data-i18n="hook.desc"],#hook-settings-modal [data-i18n="v3.design.hook.connection"]').count()).toBe(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.screenshot({path:info.outputPath('luna-setup-'+width+'.png'),animations:'disabled'});
    await closeLuna(page);
    if(width<=1024) {
        await page.locator('#mobile-options-toggle').click();
        await page.locator('#editor-options-dialog button[onclick*="openOverlaySettings"]').click();
    } else await page.locator('#overlay-quick-btn').click();
    await expect(page.locator('#overlay-settings-menu')).toBeVisible();
    await expect(page.locator('#overlay-quick-btn')).toHaveAttribute('aria-expanded','true');
    await expect(page.locator('#overlay-settings-menu #overlay-toggle-btn')).toBeVisible();
    await expect(page.locator('#overlay-settings-menu .sn-overlay-menu-options > button')).toHaveCount(2);
    expect(await page.locator('#overlay-settings-menu .sn-overlay-menu-options > button').evaluateAll(nodes=>nodes.map(node=>node.id))).toEqual(['overlay-native-btn','overlay-toggle-btn']);
    await expect(page.locator('#overlay-native-btn')).toBeVisible();
    expect(await page.locator('#overlay-standalone-btn').count()).toBe(0);
    await expect(page.locator('#settings-spellcheck-toggle')).toBeVisible();
    const box=await page.locator('#overlay-settings-menu').boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width+1);
    expect(box.y).toBeGreaterThanOrEqual(0);expect(box.y+box.height).toBeLessThanOrEqual(page.viewportSize().height+1);
    await page.screenshot({path:info.outputPath('overlay-menu-'+width+'.png'),animations:'disabled'});
    await page.keyboard.press('Escape');
    await expect(page.locator('#overlay-settings-menu')).toBeHidden();
    await expect(page.locator('#overlay-quick-btn')).toHaveAttribute('aria-expanded','false');
    expect(native).toEqual([]);expect(errors).toEqual([]);
});

for(const width of [1440,390])test(`folder installation waits for verified receipt and reopening reuses its executable without installing again at ${width}px`,async({page},info)=>{
    const gate=deferred();let reached=false,posts=0,reads=0,state=absent;
    await page.route(installation,async route=>{
        if(route.request().method()==='GET'){reads++;return route.fulfill({json:state});}
        posts++;expect(route.request().method()).toBe('POST');expect(route.request().postDataJSON()).toEqual({});
        expect(route.request().headers()['x-csrf-token']).toBeTruthy();reached=true;
        await gate.held;state=installed;return route.fulfill({json:{...installed,installed_now:true}});
    });
    const {errors,native}=await start(page,{width});
    try {
        await openLuna(page);await expect.poll(()=>reads).toBeGreaterThan(0);
        await page.locator('#luna-select-folder').click();await expect.poll(()=>reached).toBe(true);
        await expect(page.locator('#luna-select-folder')).toBeDisabled();
        await expect(page.locator('#luna-live-options')).toBeHidden();
        gate.release();await expect(page.locator('#luna-live-options')).toBeVisible();
        await expect(page.locator('#luna-folder-path')).toContainText('FixtureLuna');
        await expect(page.locator('#hook-launcher')).not.toHaveAttribute('open','');
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
        const metrics=await page.locator('#hook-settings-modal .sn-hook-dialog').evaluate(node=>({
            dialog:node.getBoundingClientRect().toJSON(),scrollWidth:node.scrollWidth,clientWidth:node.clientWidth,
            headerHeight:node.querySelector('.sn-luna-header').getBoundingClientRect().height,
            viewport:{width:innerWidth,height:innerHeight}
        }));
        expect(metrics.dialog.x).toBeGreaterThanOrEqual(0);expect(metrics.dialog.right).toBeLessThanOrEqual(width+1);
        expect(metrics.dialog.y).toBeGreaterThanOrEqual(0);expect(metrics.dialog.bottom).toBeLessThanOrEqual(metrics.viewport.height+1);
        expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth+1);
        expect(metrics.headerHeight).toBeLessThanOrEqual(width===390?56:46);
        await fs.writeFile(info.outputPath('luna-installed-'+width+'-metrics.json'),JSON.stringify(metrics,null,2));
        await page.screenshot({path:info.outputPath('luna-installed-'+width+'.png'),animations:'disabled'});
        await page.locator('#hook-launcher > summary').click();
        await expect(page.locator('#launch-luna-path')).toHaveValue(installed.executable_path);
        await page.locator('#launch-luna-exec').fill('1785603066.5248275_88c8');
        for(const id of ['launch-open-overlay','launch-open-native-overlay'])await page.locator('#'+id).uncheck();
        async function assertAutomaticLauncher() {
            const downloading=page.waitForEvent('download');
            await page.locator('button[onclick="ScriptNekoEditor.actions.downloadGameLauncher()"] ').click();
            const download=await downloading;
            expect(download.suggestedFilename()).toBe('play-Fixture.bat');
            const bat=await fs.readFile(await download.path(),'utf8');
            expect(bat).toContain('set "LUNA='+installed.executable_path+'"');
            expect(bat).toContain('set "LUNAEXEC=1785603066.5248275_88c8"');
            expect(bat).toContain('start "" "%LUNA%" --Exec "%LUNAEXEC%"');
        }
        // Generate through the visible CTA without manually supplying a Luna
        // executable. The verified picker receipt is the only source of it.
        await assertAutomaticLauncher();
        await closeLuna(page);await openLuna(page);
        await expect(page.locator('#luna-live-options')).toBeVisible();expect(posts).toBe(1);
        await expect(page.locator('#hook-launcher')).not.toHaveAttribute('open','');
        await page.locator('#hook-launcher > summary').click();
        await expect(page.locator('#launch-luna-path')).toHaveValue(installed.executable_path);
        await expect(page.locator('#launch-luna-exec')).toHaveValue('1785603066.5248275_88c8');
        await assertAutomaticLauncher();
        expect(native).toEqual([]);expect(errors).toEqual([]);
    } finally {gate.release();await page.unrouteAll({behavior:'wait'});}
});

const launchToken='synthetic-luna-launch-credential';
const nativeToken='synthetic-native-launcher-credential';
async function launcherCredentials(page) {
    const scopes=[];
    await page.route('**/api/v1/projects/*/local-devices/credentials',route=>{
        const request=route.request(),body=request.postDataJSON();
        expect(request.method()).toBe('POST');
        expect(request.headers()['x-csrf-token']).toBeTruthy();
        expect(['luna-launch','native']).toContain(body.scope);
        expect(body).toEqual({scope:body.scope});
        scopes.push(body.scope);
        return route.fulfill({json:{success:true,token:body.scope==='native'?nativeToken:launchToken}});
    });
    return scopes;
}
async function downloadBat(page) {
    const [download]=await Promise.all([
        page.waitForEvent('download'),
        page.locator('button[onclick="ScriptNekoEditor.actions.downloadGameLauncher()"]').click()
    ]);
    return fs.readFile(await download.path(),'utf8');
}

for(const width of [1440,390])test(`launcher keeps native and browser modes distinct and bottom Save persists connection at ${width}px`,async({page},info)=>{
    const scopes=await launcherCredentials(page);
    await page.route(installation,route=>route.fulfill({json:installed}));
    const {errors,native}=await start(page,{width});await openLuna(page);
    await expect(page.locator('#luna-live-options')).toBeVisible();
    await page.locator('#hook-launcher > summary').click();
    expect(await page.locator('#hook-launcher input[type="checkbox"]').count()).toBe(2);
    expect(await page.locator('#launch-open-standalone-overlay').count()).toBe(0);
    await page.locator('#launch-luna-exec').fill('1785603066.5248275_88c8');
    const browser=page.locator('#launch-open-overlay'),nativeChoice=page.locator('#launch-open-native-overlay');
    await nativeChoice.check();await expect(browser).not.toBeChecked();
    const nativeBat=await downloadBat(page);
    expect(scopes).toEqual(['luna-launch','native']);
    expect(nativeBat).toContain('#luna_launch='+launchToken+'"');
    expect(nativeBat).toContain('native_overlay.py');expect(nativeBat).toContain('set "SCRIPTNEKO_DEVICE_TOKEN='+nativeToken+'"');
    expect(nativeBat).not.toContain('overlay=1');expect(nativeBat).not.toContain('standalone_overlay');
    expect(nativeBat).not.toContain('OVERLAY_URL');expect(nativeBat).not.toContain('EncodedCommand');
    expect(nativeBat).not.toContain('AppActivate');expect(nativeBat).not.toContain('SendKeys');
    await closeLuna(page);await openLuna(page);await page.locator('#hook-launcher > summary').click();
    await expect(nativeChoice).toBeChecked();await expect(browser).not.toBeChecked();
    await browser.check();await expect(nativeChoice).not.toBeChecked();
    const browserBat=await downloadBat(page);
    expect(scopes).toEqual(['luna-launch','native','luna-launch']);
    expect(browserBat).toContain('&overlay=1#luna_launch='+launchToken+'"');expect(browserBat).not.toContain('native_overlay.py');
    expect(browserBat).not.toContain('SCRIPTNEKO_DEVICE_TOKEN');expect(browserBat).not.toContain(nativeToken);
    expect(browserBat).not.toContain('standalone_overlay');expect(browserBat).not.toContain('OVERLAY_URL');
    expect(browserBat).not.toContain('EncodedCommand');
    await closeLuna(page);await openLuna(page);await page.locator('#hook-launcher > summary').click();
    await expect(browser).toBeChecked();await expect(nativeChoice).not.toBeChecked();
    await browser.uncheck();await expect(browser).not.toBeChecked();await expect(nativeChoice).not.toBeChecked();
    await closeLuna(page);await openLuna(page);await page.locator('#hook-launcher > summary').click();
    await expect(browser).not.toBeChecked();await expect(nativeChoice).not.toBeChecked();
    await page.locator('#luna-manual-setup > summary').click();
    const save=page.locator('[onclick="ScriptNekoEditor.actions.saveLunaHookSettings()"]');
    await expect(save).toHaveCount(1);
    expect(await save.evaluate(node=>{
        const manual=document.getElementById('luna-manual-setup'),launcher=document.getElementById('hook-launcher');
        const body=document.querySelector('#hook-settings-modal .modal-body'),footer=node.closest('footer');
        return Boolean(manual.compareDocumentPosition(node)&Node.DOCUMENT_POSITION_FOLLOWING)
            &&Boolean(launcher.compareDocumentPosition(node)&Node.DOCUMENT_POSITION_FOLLOWING)
            &&footer.parentElement===body.parentElement&&footer===body.parentElement.lastElementChild
            &&footer.getBoundingClientRect().top>=body.getBoundingClientRect().bottom-1;
    })).toBe(true);
    await page.locator('#hook-host').fill('192.0.2.77');await page.locator('#hook-port').fill('2444');
    await save.scrollIntoViewIfNeeded();await expect(save).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.screenshot({path:info.outputPath('launcher-choices-save-'+width+'.png'),animations:'disabled'});
    await save.click();await closeLuna(page);await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');await openLuna(page);
    await expect(page.locator('#hook-host')).toHaveValue('192.0.2.77');await expect(page.locator('#hook-port')).toHaveValue('2444');
    expect(native).toEqual([]);expect(errors).toEqual([]);
});

test('former standalone launcher preference migrates to browser without a native credential',async({page})=>{
    const scopes=await launcherCredentials(page);
    await page.route(installation,route=>route.fulfill({json:installed}));
    const {errors,native}=await start(page);
    const preferenceKey=await page.evaluate(()=>{
        const config=scriptNekoTestHTTP.config(),scope=ScriptNekoBrowserScope.editor(document,config.PROJECT_ID);
        const key=ScriptNekoBrowserScope.key(scope,'editor-preferences',1)+':';
        localStorage.setItem(key+'launch_standalone_overlay','1');localStorage.setItem(key+'launch_native_overlay','0');localStorage.setItem(key+'launch_overlay','0');
        return key;
    });
    await openLuna(page);await expect(page.locator('#luna-live-options')).toBeVisible();await page.locator('#hook-launcher > summary').click();
    await expect(page.locator('#launch-open-overlay')).toBeChecked();await expect(page.locator('#launch-open-native-overlay')).not.toBeChecked();
    expect(await page.evaluate(key=>localStorage.getItem(key+'launch_standalone_overlay'),preferenceKey)).not.toBe('1');
    await page.locator('#launch-luna-exec').fill('legacy-game');
    const bat=await downloadBat(page);
    expect(bat).toContain('&overlay=1#luna_launch='+launchToken+'"');
    expect(bat).not.toContain('standalone_overlay');expect(bat).not.toContain('native_overlay.py');
    expect(bat).not.toContain('SCRIPTNEKO_DEVICE_TOKEN');expect(bat).not.toContain(nativeToken);
    expect(scopes).toEqual(['luna-launch']);expect(native).toEqual([]);expect(errors).toEqual([]);
});

test('cancelled or failed folder selection keeps live controls hidden and offers retry',async({page})=>{
    let posts=0;
    await page.route(installation,route=>{
        if(route.request().method()==='GET')return route.fulfill({json:absent});
        posts++;
        return posts===1?route.fulfill({json:{...absent,cancelled:true}})
            :route.fulfill({status:400,json:{success:false,error:'Synthetic missing userconfig'}});
    });
    const {errors,native}=await start(page);await openLuna(page);
    for(let attempt=1;attempt<=2;attempt++) {
        await page.locator('#luna-select-folder').click();await expect.poll(()=>posts).toBe(attempt);
        await expect(page.locator('#luna-select-folder')).toBeEnabled();await expect(page.locator('#luna-live-options')).toBeHidden();
    }
    expect(native).toEqual([]);expect(errors).toEqual([]);
});

test('verified installation reveals live controls without writing files',async({page})=>{
    let posts=0;
    await page.route(installation,route=>{
        if(route.request().method()!=='GET')posts++;
        return route.fulfill({json:installed});
    });
    const {errors,native}=await start(page);await openLuna(page);
    await expect(page.locator('#luna-live-options')).toBeVisible();await expect(page.locator('#hook-enabled-toggle')).toBeVisible();
    await expect(page.locator('#luna-folder-path')).toContainText('FixtureLuna');
    expect(posts).toBe(0);expect(native).toEqual([]);expect(errors).toEqual([]);
});

test('late installation receipt cannot activate the suspended view or replay its picker on resume',async({page})=>{
    const gate=deferred();let reached=false,completed=false,posts=0;
    await page.route(installation,async route=>{
        if(route.request().method()==='GET')return route.fulfill({json:absent});
        posts++;reached=true;await gate.held;
        try {await route.fulfill({json:{...installed,installed_now:true}});} finally {completed=true;}
    });
    const {errors,native}=await start(page);
    try {
        await openLuna(page);await page.locator('#luna-select-folder').click();await expect.poll(()=>reached).toBe(true);
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
        gate.release();await expect.poll(()=>completed).toBe(true);
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
        await page.evaluate(()=>ScriptNekoEditor.actions.openHookSettings());
        await expect(page.locator('#luna-select-folder')).toBeEnabled();
        await expect(page.locator('#luna-live-options')).toBeHidden();
        expect(posts).toBe(1);expect(native).toEqual([]);expect(errors).toEqual([]);
    } finally {gate.release();await page.unrouteAll({behavior:'wait'});}
});

test('remote browser keeps overlay access before Luna setup and never invokes native controls',async({page})=>{
    await installPiPDocument(page);await page.addInitScript(simulatePiP);
    await page.route(installation,route=>route.fulfill({json:{...absent,supported:false,state:'unavailable'}}));
    const {errors,native}=await start(page,{remote:true});
    await openLuna(page);await expect(page.locator('#luna-live-options')).toBeHidden();
    await page.locator('#luna-manual-setup > summary').click();
    await expect(page.locator('[onclick="ScriptNekoEditor.actions.downloadSelfbuildSnippet()"]')).toBeVisible();
    await closeLuna(page);await page.locator('#overlay-quick-btn').click();
    await expect(page.locator('#overlay-native-btn')).toBeHidden();expect(await page.locator('#overlay-standalone-btn').count()).toBe(0);
    expect(await page.locator('#overlay-settings-menu .sn-overlay-menu-options > button:visible').evaluateAll(nodes=>nodes.map(node=>node.id))).toEqual(['overlay-toggle-btn']);
    await page.evaluate(()=>scriptNekoPiPProbe.hold(true));
    const opening=page.waitForEvent('popup');await page.locator('#overlay-toggle-btn').click();const popup=await opening;
    await popup.waitForLoadState('load');await page.evaluate(()=>scriptNekoPiPProbe.release());
    await expect(popup.locator('#ov-tgt')).toBeVisible();await popup.close();
    // Let the synthetic TLS proxy finish forwarding the startup sync before
    // Playwright closes this remote context and starts the next local test.
    await expect(page.locator('#sync-btn')).toHaveAttribute('aria-busy','false');
    expect(native).toEqual([]);expect(errors).toEqual([]);
});

test('browser overlay launcher focuses its own CTA without opening Luna setup',async({page})=>{
    await installPiPDocument(page);await page.addInitScript(simulatePiP);
    await page.route(installation,route=>route.fulfill({json:absent}));
    const {errors,native}=await start(page,{suffix:'?overlay=1'});
    await expect(page.locator('#hook-settings-modal')).toBeHidden();
    await expect(page.locator('#overlay-settings-menu')).toBeVisible();
    await expect(page.locator('#overlay-toggle-btn')).toBeFocused();
    await page.evaluate(()=>scriptNekoPiPProbe.hold(true));
    const opening=page.waitForEvent('popup');await page.keyboard.press('Enter');const popup=await opening;
    await popup.waitForLoadState('load');await page.evaluate(()=>scriptNekoPiPProbe.release());
    await expect(popup.locator('#ov-tgt')).toBeVisible();await popup.close();
    expect(native).toEqual([]);expect(errors).toEqual([]);
});

