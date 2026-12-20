'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {createDialogueProject,removeDialogueProject}=require('./editor_ui_dialogue_project.cjs');
const {installPiPDocument,simulatePiP}=require('./editor_ui_overlay.cjs');
const {installSyntheticTLSProxy}=require('./proxy_ui_helpers.cjs');
test.afterEach(removeDialogueProject);
// Finish HTTP relays, including the last Socket.IO polling request, before
// Playwright tears the context down and starts the next overlay scenario.
test.afterEach(async ({context}) => {
    await context.unrouteAll({behavior: 'wait'});
});
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20247';
async function editor(page,width=1440,height=900,remote=false,suffix='') {
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.setViewportSize({width,height});
    await installSyntheticTLSProxy(page.context(),origin);
    let editorUrl=origin+'/editor/Fixture/';
    if(remote) {
        // The shared Fixture gains files in other suites. Keep the remote
        // startup relay to one sync batch, including in the real popup.
        editorUrl=(await createDialogueProject(page,origin)).editor;
        await page.setExtraHTTPHeaders({'X-Forwarded-For':'192.0.2.34','X-Forwarded-Proto':'https'});
    } else {
        expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    }
    await page.goto(editorUrl+suffix);
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    await expect(page.locator('#tgt-ta')).toBeVisible();
    // The remote fixture relays every startup sync batch through route.fetch.
    // Finish that work before the opener can be closed or navigated elsewhere.
    if(remote)await expect(page.locator('#sync-btn')).toHaveAttribute('aria-busy','false');
    return errors;
}
test('desktop editor fills actual remaining viewport with expanded, compact and focus navigation',async({page},info)=>{
    const errors=await editor(page);
    for(const theme of ['light','dark']) {
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        for(const state of ['expanded','compact','focus']) {
            if(state==='compact')await page.locator('#v3-sidebar-collapse').click();
            if(state==='focus')await page.locator('#btn-focus-mode').click();
            const box=await page.locator('.editor-shell').boundingBox();
            const insets=await page.locator('.sn-editor-workspace').evaluate(node=>({workspace:parseFloat(getComputedStyle(node).paddingBottom),main:parseFloat(getComputedStyle(node.closest('main')).paddingBottom)}));
            expect(Math.abs(box.y+box.height-(900-insets.workspace-insets.main))).toBeLessThanOrEqual(2);
            await expect(page.locator('#tgt-ta')).toBeVisible();
            await expect(page.locator('#btn-next')).toBeVisible();
            await page.screenshot({path:info.outputPath('editor-'+theme+'-'+state+'.png'),animations:'disabled'});
        }
        await page.locator('#focus-exit-btn').click();
        await page.locator('#v3-sidebar-collapse').click();
    }
    await page.setViewportSize({width:1280,height:600});
    const short=await page.locator('.editor-shell').boundingBox();
    expect(short.y+short.height).toBeLessThanOrEqual(585);
    await projectTab(page,'settings');
    expect(await page.locator('.v3-main').evaluate(node=>getComputedStyle(node).display)).not.toBe('flex');
    expect(errors).toEqual([]);
});
test('mobile editor retains natural document scrolling and reachable navigation',async({page},info)=>{
    const errors=await editor(page,360,780);
    for(const width of [360,768]) {
        await page.setViewportSize({width,height:780});
        await expect(page.locator('#tgt-ta')).toBeVisible();
        await expect(page.locator('#btn-next')).toBeVisible();
        await expect(page.locator('.editor-shell')).toHaveCSS('display','block');
        const memory=page.locator('#editor-resources');
        await memory.scrollIntoViewIfNeeded();
        const box=await memory.boundingBox();
        expect(box.y).toBeLessThan(780);expect(box.y+box.height).toBeGreaterThan(0);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
        await page.screenshot({path:info.outputPath('editor-mobile-'+width+'.png'),animations:'disabled'});
    }
    expect(errors).toEqual([]);
});
test('local overlay menu opens native independently of launcher choice and blocks duplicate launch',async({page})=>{
    const errors=await editor(page);
    await page.locator('#hook-toolbar-badge').click();
    await page.locator('#hook-launcher > summary').click();
    await page.locator('#launch-open-overlay').check();
    await page.locator('[onclick="ScriptNekoEditor.actions.closeHookSettings()"] ').first().click();
    let release,reached,calls=0;
    const held=new Promise(resolve=>release=resolve),entered=new Promise(resolve=>reached=resolve);
    // The OS process boundary is intercepted; the UI still sends its real
    // canonical HTTP command. Separate backend tests exercise launch policy.
    await page.route('**/api/v1/projects/*/local-devices/native-launch',async route=>{
        calls++;expect(route.request().method()).toBe('POST');expect(route.request().postDataJSON()).toEqual({language:await page.locator('html').getAttribute('lang')});
        reached();await held;await route.fulfill({json:{success:true}});
    });
    await page.locator('#overlay-quick-btn').click();await page.locator('#overlay-native-btn').click();await entered;
    await expect(page.locator('#overlay-native-btn')).toBeDisabled();
    await page.evaluate(()=>ScriptNekoEditor.actions.openSelectedOverlay());expect(calls).toBe(1);
    release();await expect(page.locator('#overlay-native-btn')).toBeEnabled();
    expect(errors).toEqual([]);
});
test('remote overlay menu uses browser overlay without any native request',async({page})=>{
    await installPiPDocument(page);await page.addInitScript(simulatePiP);
    const nativeRequests=[];page.on('request',request=>{if(request.url().endsWith('/native-launch'))nativeRequests.push(request.url());});
    const errors=await editor(page,1440,900,true);
    expect(await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).LOCAL_OVERLAY_ALLOWED)).toBe(false);
    await page.evaluate(()=>scriptNekoPiPProbe.hold(true));
    const opening=page.waitForEvent('popup');await page.locator('#overlay-quick-btn').click();await page.locator('#overlay-toggle-btn').click();
    const popup=await opening;await popup.waitForLoadState('load');await page.evaluate(()=>scriptNekoPiPProbe.release());
    await expect(popup.locator('#ov-tgt')).toBeVisible();await popup.close();
    expect(nativeRequests).toEqual([]);expect(errors).toEqual([]);
});
test('an explicit browser launcher keeps PiP after native becomes the quick default',async({page})=>{
    await installPiPDocument(page);await page.addInitScript(simulatePiP);
    const errors=await editor(page,1440,900,false,'?overlay=1');
    await expect(page.locator('#overlay-toggle-btn')).toBeFocused();
    await page.evaluate(()=>scriptNekoPiPProbe.hold(true));
    const opening=page.waitForEvent('popup');await page.keyboard.press('Enter');
    const popup=await opening;await popup.waitForLoadState('load');await page.evaluate(()=>scriptNekoPiPProbe.release());
    await expect(popup.locator('#ov-tgt')).toBeVisible();await popup.close();expect(errors).toEqual([]);
});
test('a remote browser without PiP opens the selected entry in a real browser popup without OS controls',async({page})=>{
    const commands=[];page.context().on('request',request=>{
        if(/\/(native-launch|local-overlay-windows)(\/|$)/.test(new URL(request.url()).pathname))commands.push(request.url());
    });
    // The forwarded header reaches both the opener and its real popup, as a
    // remote connection would. No PiP simulator or native adapter is installed.
    const errors=await editor(page,1440,900,true);
    await page.context().setExtraHTTPHeaders({'X-Forwarded-For':'192.0.2.34','X-Forwarded-Proto':'https'});
    await page.evaluate(()=>Object.defineProperty(window,'documentPictureInPicture',{value:undefined,configurable:true}));
    await chooseFile(page,'dialogue.json');
    await expect(page.locator('#meta-key')).toHaveText('54.660');
    await expect(page.locator('#btn-next')).toBeEnabled();
    await page.locator('#btn-next').click();
    await expect(page.locator('#meta-key')).toHaveText('54.661');
    const entry=await page.evaluate(()=>scriptNekoTestHTTP.current());
    const expectedText=await page.locator('#tgt-ta').inputValue();
    const opening=page.waitForEvent('popup');await page.locator('#overlay-quick-btn').click();await page.locator('#overlay-toggle-btn').click();const popup=await opening;
    popup.on('pageerror',error=>errors.push(error.message));
    // The popup event can arrive before its deferred application scripts load.
    // Start the UI assertion after parsing; do not wait for optional enrichment.
    await popup.waitForLoadState('domcontentloaded');
    await expect(popup.locator('#ov-tgt')).toHaveValue(expectedText);
    await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-entry-id',String(entry.id));
    expect(await popup.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).LOCAL_OVERLAY_ALLOWED)).toBe(false);
    await popup.locator('#ov-gear').click();await expect(popup.locator('#ov-set-frameless')).toBeHidden();
    await expect(popup.locator('#sync-btn')).toHaveAttribute('aria-busy','false');
    expect(commands).toEqual([]);await popup.close();expect(errors).toEqual([]);
});

test('standalone dialogue opens before delayed resource reads and retains later glossary and character enrichment',async({page})=>{
    // Seed via HTTP so opening the project never interrupts an unrelated
    // editor's first notification read. Keep the remote proxy and popup.
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.setViewportSize({width:1440,height:900});
    await installSyntheticTLSProxy(page.context(),origin);
    const login=await page.request.get(origin+'/__fixture_login');
    expect(login.status()).toBe(200);
    const token=(await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
    const folder='AvatarFixture-'+require('node:crypto').randomUUID().replaceAll('-','');
    const prepared=await page.request.post(origin+'/__fixture_avatars',{headers:{'X-CSRF-Token':token},data:{folder}});
    expect((await prepared.json()).fixture).toBe(true);
    await page.setExtraHTTPHeaders({'X-Forwarded-For':'192.0.2.34','X-Forwarded-Proto':'https'});
    await page.goto(origin+'/editor/'+folder+'/');
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    const fixture=await page.evaluate(async()=>{
        const entries=await scriptNekoTestHTTP.entries(),configuration=await scriptNekoTestHTTP.request('/configuration');
        const character={id:crypto.randomUUID().replaceAll('-',''),name:'Delayed character',gender:'N',desc:'Delayed profile <literal>',aliases:[],speakers:[entries[1].speaker],external_refs:[]};
        const saved=await scriptNekoTestHTTP.request('/configuration','PATCH',{
            revision:configuration.revision,characters:[character],glossary:[{term:'Hello',trans:'Delayed greeting'}]
        });
        if(saved.id!==scriptNekoTestHTTP.config().PROJECT_ID || saved.revision===configuration.revision)
            throw Error(saved.error || 'Fixture configuration did not save');
        await scriptNekoTestDOM.selectIndex(0);
        return {projectId:scriptNekoTestHTTP.config().PROJECT_ID,entries};
    });
    await page.evaluate(()=>Object.defineProperty(window,'documentPictureInPicture',{value:undefined,configurable:true}));
    const pattern=new RegExp('/api/v1/projects/'+fixture.projectId+'/(glossary|speakers|characters|workflow/members|file-groups|tasks)(\\?|$)');
    const paths=new Set(),handlers=[];
    let release,popup=null;
    const held=new Promise(resolve=>release=resolve);
    const handler=route=>{
        if(route.request().frame().page()===page || route.request().method()!=='GET')return route.fallback();
        const handled=(async()=>{
            const response=await route.fetch();expect(response.status()).toBe(200);
            paths.add(new URL(route.request().url()).pathname.split('/'+fixture.projectId+'/')[1]);
            await held;await route.fulfill({response});
        })();handlers.push(handled);return handled;
    };
    await page.context().route(pattern,handler);
    try {
        const opening=page.waitForEvent('popup');await page.locator('#overlay-quick-btn').click();await page.locator('#overlay-toggle-btn').click();popup=await opening;
        popup.on('pageerror',error=>errors.push(error.message));
        await popup.waitForLoadState('domcontentloaded');
        await expect.poll(()=>['glossary','speakers','characters','workflow/members','file-groups','tasks'].every(path=>paths.has(path))).toBe(true);
        // Reads remain held until after actual overlay navigation and typing.
        // Waiting for any of these resources before mounting fails this assertion.
        await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-entry-id',String(fixture.entries[0].id));
        await expect(popup.locator('#ov-tgt')).toBeVisible();
        expect(await popup.locator('html').getAttribute('data-editor-ready')).toBeNull();
        await popup.evaluate(()=>{
            window.standaloneStartupReady=0;
            document.addEventListener('editor:ready',()=>window.standaloneStartupReady++);
        });
        await popup.locator('#ov-next').click();
        await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-entry-id',String(fixture.entries[1].id));
        await expect(popup.locator('#ov-speaker')).toHaveText(fixture.entries[1].speaker);
        const draft='Standalone draft before delayed resources';
        await popup.locator('#ov-tgt').fill(draft);
        await expect(popup.locator('#src-ta .gls-hl')).toHaveCount(0);
        expect(await popup.locator('#dlg-avatar').getAttribute('role')).toBeNull();
        release();
        await expect(popup.locator('html')).toHaveAttribute('data-editor-ready','true');
        await expect.poll(()=>popup.evaluate(()=>window.standaloneStartupReady)).toBe(1);
        await expect(popup.locator('#src-ta .gls-hl')).toHaveText('Hello');
        await expect(popup.locator('#inline-glossary-list')).toContainText('Delayed greeting');
        await expect(popup.locator('#dlg-avatar')).toHaveAttribute('aria-label',/Delayed character/);
        await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-entry-id',String(fixture.entries[1].id));
        await expect(popup.locator('#ov-tgt')).toHaveValue(draft);
        expect(errors).toEqual([]);
    } finally {
        release();await Promise.allSettled(handlers);await page.context().unroute(pattern,handler);
        if(popup&&!popup.isClosed())await popup.close();
    }
});
