'use strict';
const {projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {test,expect}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {createDialogueProject,removeDialogueProject,request}=require('./editor_ui_dialogue_project.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20237';
const tab=projectTab;
const sameOrigin=route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort();
const fixturePages=new WeakMap();
test.afterEach(async({page})=>{
    const home=fixturePages.get(page);
    if(!home)return;
    try {await removeDialogueProject({page:home});}
    finally {await home.close();}
});
async function prepareProject(editorPage,errors) {
    // Home polls even after its first reads settle. Keep the fixture owner
    // separate so navigating the editor cannot interrupt a new dashboard read.
    const page=await editorPage.context().newPage();
    fixturePages.set(editorPage,page);
    await page.route('**/*',sameOrigin);
    page.on('pageerror',error=>errors.push(error.message));
    const reads=[];
    const track=request=>{
        if(request.method()==='GET'&&request.url()===origin+'/api/v1/dashboard')reads.push(request);
    };
    page.on('request',track);
    try {
        const project=await createDialogueProject(page,origin);
        await page.locator('#projects-container[aria-busy="false"]').waitFor({state:'attached'});
        for(const request of reads) {
            const response=await request.response();
            expect(response?.status()).toBe(200);
            await response.finished();
            await renderedTurn(page);
        }
        return project;
    } finally {page.off('request',track);}
}
async function observeEditor(page,errors,mobile) {
    await page.setViewportSize(mobile?{width:390,height:844}:{width:1440,height:1000});
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>{
        window.v3StartupObservation={ready:0,tabs:[],backgroundFiles:0,foregroundFiles:0};
        document.addEventListener('editor:ready',()=>window.v3StartupObservation.ready++);
        document.addEventListener('v3:tab-changed',event=>window.v3StartupObservation.tabs.push(event.detail.tab));
        document.addEventListener('editor:file-selected',event=>{if(event.detail.background)window.v3StartupObservation.backgroundFiles++;else window.v3StartupObservation.foregroundFiles++;});
    });
    // Keep interception on the editor page while one-shot routes expire.
    // Firefox can otherwise release the held PATCH when the sync route finishes.
    await page.route('**/*',sameOrigin);
}
async function install(page,{mobile=false}={}) {
    const errors=[];
    await observeEditor(page,errors,mobile);
    await page.context().route(/\/(local-devices|local-overlay-windows|tunnel)(\/|$)/,route=>route.abort());
    const {id,editor,documentId}=await prepareProject(page,errors);
    await page.bringToFront();
    return {errors,id,editor,documentId,home:fixturePages.get(page)};
}

// Keep the default-start assertions in their own test. Opening a throwaway
// editor before each deep link also starts polling, localization and catalogue
// reads in a document unrelated to the startup under test.
test('ordinary editor startup settles one background selection and opens the first dialogue',async({page})=>{
    const {errors,id,editor}=await install(page);
    const prepared=page.waitForEvent('requestfailed',r=>r.method()==='POST'&&r.url()===origin+'/api/v1/projects/'+id+'/local-devices/native-prepare');
    await page.goto(editor);await ready(page);await prepared;
    expect(await projectId(page)).toBe(id);
    await expect.poll(()=>page.evaluate(()=>window.v3StartupObservation.backgroundFiles)).toBe(1);
    await chooseFile(page,'dialogue.json');
    await page.evaluate(()=>scriptNekoTestDOM.selectIndex(0));
    await expect(page.locator('#meta-key')).toHaveText('54.660');
    expect(errors).toEqual([]);
});
async function linkTarget(home,id,documentId) {
    const {dialogues}=await request(home,'/projects/'+id+'/documents/'+documentId+'/entries');
    expect(dialogues.map(row=>row.unit_id)).toEqual(['54.660','54.661']);
    const entry=dialogues[1];
    expect(entry).toMatchObject({document_id:documentId,file_key:'dialogue.json'});
    return entry;
}
async function ready(page) {
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(1);
}
async function createTask(page,id,title) {
    const result=await request(page,'/projects/'+id+'/tasks','POST',{command_version:2,title,body:'V3 startup literal <context>',operation_id:await page.evaluate(()=>scriptNekoApi.operationId())});
    expect(result.success).toBe(true);return result.task_id;
}
async function removeTask(page,id,taskId) {
    if(!taskId)return;
    const task=await request(page,'/projects/'+id+'/tasks/'+taskId);expect(task.success).toBe(true);
    const removed=await request(page,'/projects/'+id+'/tasks/'+taskId,'DELETE',{expected_revision:task.task.revision,operation_id:await page.evaluate(()=>scriptNekoApi.operationId())});
    expect(removed.success).toBe(true);
}
const projectId=page=>page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
const location=page=>page.evaluate(()=>({query:Object.fromEntries(new URL(location.href).searchParams),hash:location.hash}));

// Hold the real registry response; the production catalog and readiness promise remain intact.
async function holdStartupLanguage(page) {
    await page.context().addCookies([{name:'scriptneko_ui_language',value:'en',url:origin}]);
    // Both pages share storage. The new editor may still be about:blank.
    await fixturePages.get(page).evaluate(()=>localStorage.setItem('gtr_lang','pl'));
    let release,reached=0,finished=0;
    const held=new Promise(resolve=>release=resolve),pending=[],pattern='**/api/v1/localization?language=pl';
    const handler=route=>{
        const owned=(async()=>{
            const response=await route.fetch();expect(response.status()).toBe(200);
            expect((await response.json()).language).toBe('pl');reached++;
            await held;await route.fulfill({response});finished++;
        })();pending.push(owned);return owned;
    };
    await page.route(pattern,handler);
    return {release,wait:()=>expect.poll(()=>reached).toBe(1),
        async settle(){release();await expect.poll(()=>finished).toBe(1);await page.evaluate(()=>I18N.ready);},
        async english(){await page.evaluate(()=>I18N.setLang('en'));},
        async dispose(){release();await Promise.allSettled(pending);await page.unroute(pattern,handler);}};
}
async function pageTransition(page,persisted,restore=false) {
    await page.evaluate(({persisted,restore})=>{
        window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted}));
        if(restore)window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
    },{persisted,restore});
}
async function renderedTurn(page) {
    // A delivered response and two real render opportunities settle its fetch continuations.
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
}

test('an actual empty project initializes and saves Settings, opens a task deep link and preserves Back navigation',async({page})=>{
    // Create the empty project on the fixture owner. The first page opened
    // in the test tab must be the one whose startup we are measuring.
    const {errors,home}=await install(page,{mobile:true}),folder='V3EmptyStartup-'+Date.now();let id,language;
    try {
        const created=await request(home,'/projects','POST',{folder,name:'V3 empty startup',templates:['fixture'],engine:'workbench'});
        expect(created.id).toMatch(/^[a-f0-9]{32}$/);id=created.id;
        language=await holdStartupLanguage(page);
        await page.goto(origin+'/editor/'+folder+'/?startup=empty#tab=settings');await language.wait();
        expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(0);
        await pageTransition(page,true,true);
        expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(0);
        await language.settle();await ready(page);await language.english();
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
        await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
        await expect(page.locator('#v3-config-engine')).toHaveValue('workbench');
        expect((await request(page,'/projects/'+id+'/files')).files).toEqual([]);
        await expect(page.locator('#file-list')).toContainText('No project files found');
        await projectSettingsSection(page,'translation');
        await page.locator('#v3-config-preset').selectOption('custom');await page.locator('#v3-config-prompt').fill('Empty project is configurable <literal>');
        const saved=page.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/projects/'+id+'/configuration'));
        await page.locator('#v3-config-save').click();expect((await saved).status()).toBe(200);
        expect((await request(page,'/projects/'+id+'/configuration')).prompt).toBe('Empty project is configurable <literal>');
        const taskId=await createTask(home,id,'V3 empty project deep link');
        // A shared task URL must work in a fresh tab without state inherited
        // from Settings. Keep both tabs observed through the Back transition.
        const taskPage=await page.context().newPage();
        await observeEditor(taskPage,errors,true);
        await taskPage.goto(origin+'/editor/'+folder+'/?task='+taskId+'&startup=empty-task#tab=tasks&task='+taskId);await ready(taskPage);
        await expect(taskPage.locator('#tasks-detail-title')).toHaveText('V3 empty project deep link');
        await expect(taskPage.locator('body')).toHaveAttribute('data-v3-tab','tasks');
        expect((await location(taskPage)).query.startup).toBe('empty-task');
        await tab(taskPage,'settings');await expect(taskPage.locator('#v3-config-prompt')).toHaveValue('Empty project is configurable <literal>');
        await taskPage.goBack();await expect(taskPage.locator('body')).toHaveAttribute('data-v3-tab','tasks');
        await expect(taskPage.locator('#tasks-detail-title')).toHaveText('V3 empty project deep link');await ready(taskPage);
        expect(errors).toEqual([]);
        await taskPage.close();
    } finally {
        if(language)await language.dispose();
        if(id)expect(await request(home,'/projects/'+id,'DELETE',{delete_folder:true},'empty')).toBeNull();
    }
});

test('a delayed file deep link consumes only its parameters and retains the latest tab, hash and unrelated query',async({page})=>{
    const {errors,id,documentId,editor,home}=await install(page);
    const entry=await linkTarget(home,id,documentId);
    let release,heldCount=0;const held=new Promise(resolve=>release=resolve),pattern='**/api/v1/projects/'+id+'/files';
    const handler=async route=>{const response=await route.fetch();expect(response.status()).toBe(200);heldCount++;await held;await route.fulfill({response});};
    let releaseOld,releaseRestored,entryReads=0,entryReplies=0;
    const oldRead=new Promise(resolve=>releaseOld=resolve),restoredRead=new Promise(resolve=>releaseRestored=resolve),entryPending=[];
    const entryPattern=url=>url.pathname==='/api/v1/projects/'+id+'/documents/'+entry.document_id+'/entries';
    const entryHandler=route=>{
        const owned=(async()=>{const response=await route.fetch();expect(response.status()).toBe(200);
            const number=++entryReads;await(number===1?oldRead:restoredRead);await route.fulfill({response});entryReplies++;
        })();entryPending.push(owned);return owned;
    };
    await page.route(pattern,handler);await page.route(entryPattern,entryHandler);
    try {
        await page.goto(editor+'?file='+encodeURIComponent(entry.file_key)+'&entry='+entry.id+'&keep=original#tab=editor');
        await expect.poll(()=>heldCount).toBeGreaterThan(0);
        await tab(page,'settings');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
        await page.evaluate(()=>{const url=new URL(location.href);url.searchParams.set('keep','latest');url.searchParams.set('added','literal & value');history.replaceState(history.state,'',url);});
        release();await expect.poll(()=>entryReads).toBe(1);
        expect((await location(page)).query.file).toBe(entry.file_key);
        expect((await location(page)).query.entry).toBe(String(entry.id));
        await pageTransition(page,true,true);await expect.poll(()=>entryReads).toBe(2);
        releaseOld();await expect.poll(()=>entryReplies).toBe(1);await renderedTurn(page);
        expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(0);
        expect((await location(page)).query.file).toBe(entry.file_key);
        expect((await location(page)).query.entry).toBe(String(entry.id));
        releaseRestored();await ready(page);await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
        const current=await location(page);expect(current.query).toEqual({keep:'latest',added:'literal & value',project_id:id});expect(current.hash).toBe('#tab=settings');
        await expect(page.locator('#meta-key')).toHaveText('54.661');
        await tab(page,'editor');await tab(page,'statistics');await page.goBack();
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');await expect(page.locator('#meta-key')).toHaveText('54.661');
        await page.goBack();await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
        expect((await location(page)).query).toEqual({keep:'latest',added:'literal & value',project_id:id});await ready(page);expect(errors).toEqual([]);
        expect(await projectId(page)).toBe(id);
    } finally {release();releaseOld();releaseRestored();await Promise.allSettled(entryPending);
        await page.unroute(pattern,handler);await page.unroute(entryPattern,entryHandler);}
});

test('catalogue failure publishes readiness once and a late successful retry cannot reopen an old task or replace a newer tab',async({page})=>{
    // Seed on the fixture owner. Opening an editor to create the task would
    // interrupt its live task refresh when navigating to the deep link.
    const {errors,id,editor,home}=await install(page);
    const taskId=await createTask(home,id,'V3 delayed startup task');
    let releaseFailure,releaseSuccess,requests=0,successes=0,mode='failure';
    const failure=new Promise(resolve=>releaseFailure=resolve),success=new Promise(resolve=>releaseSuccess=resolve);
    const pattern='**/api/v1/projects/'+id+'/files';
    const handler=async route=>{
        if(mode==='failure'){requests++;await failure;return route.fulfill({status:503,json:{success:false,code:'unavailable',error:'V3 synthetic catalogue unavailable'}});}
        const response=await route.fetch();expect(response.status()).toBe(200);
        successes++;await success;await route.fulfill({response});
    };
    await page.route(pattern,handler);
    try {
        const prepared=page.waitForEvent('requestfailed',r=>r.method()==='POST'&&r.url()===origin+'/api/v1/projects/'+id+'/local-devices/native-prepare');
        await page.goto(editor+'?task='+taskId+'&keep=failure#tab=tasks&task='+taskId);
        await expect.poll(()=>requests).toBeGreaterThan(0);await expect(page.locator('#tasks-detail-title')).toHaveText('V3 delayed startup task');
        await expect(page.locator('#tasks-detail-delete-btn')).toBeEnabled();
        await tab(page,'settings');releaseFailure();await ready(page);
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
        await expect(page.locator('#project-link-create')).toBeEnabled();
        await tab(page,'editor');await expect(page.locator('#file-list-status')).toContainText('V3 synthetic catalogue unavailable');
        mode='success';await page.locator('#file-list-status button').click();await expect.poll(()=>successes).toBeGreaterThan(0);
        await tab(page,'glossary');await page.evaluate(()=>{const url=new URL(location.href);url.searchParams.set('keep','retry-latest');history.replaceState(history.state,'',url);});
        releaseSuccess();await expect(page.locator('#file-list [data-file-key]').first()).toBeAttached();await expect(page.locator('#meta-key')).not.toHaveText('');
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','glossary');expect((await location(page)).hash).toBe('#tab=glossary');
        expect((await location(page)).query.keep).toBe('retry-latest');await ready(page);
        await page.goBack();await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');await ready(page);expect(errors).toEqual([]);
        await prepared;
        expect(errors).toEqual([]);
    } finally {releaseFailure();releaseSuccess();await page.unroute(pattern,handler);await removeTask(home,id,taskId);}
});

test('a late successful catalogue read after pagehide cannot publish readiness',async({page})=>{
    const {errors,id,editor}=await install(page);
    let releaseCancelled,cancelledReads=0,heldResponses=0,cancelledReplies=0;
    const cancelled=new Promise(resolve=>releaseCancelled=resolve);
    const pattern='**/api/v1/projects/'+id+'/files';
    const handler=async route=>{
        // Count requests at interception, even while the server is still
        // preparing another response for the departing document.
        cancelledReads++;
        const response=await route.fetch();expect(response.status()).toBe(200);
        heldResponses++;await cancelled;await route.fulfill({response});cancelledReplies++;
    };
    await page.route(pattern,handler);
    try {
        await page.goto(editor+'?keep=departing#tab=editor');
        await expect.poll(()=>heldResponses).toBeGreaterThan(0);
        expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(0);
        await pageTransition(page,false);releaseCancelled();
        await expect.poll(()=>cancelledReads-cancelledReplies).toBe(0);
        await renderedTurn(page);
        expect(cancelledReplies).toBe(cancelledReads);
        expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(0);
        await expect(page.locator('html')).not.toHaveAttribute('data-editor-ready','true');expect(errors).toEqual([]);
    } finally {releaseCancelled();await page.unroute(pattern,handler);}
});

for(const mode of ['desktop default','mobile deep link']) {
    test(mode+' becomes ready before a held sync receipt and its late refresh retains the newer dialog, draft and navigation',async({page})=>{
        const mobile=mode.startsWith('mobile'),{errors,id,editor,documentId,home}=await install(page,{mobile});
        const linked=await linkTarget(home,id,documentId);
        const configuration=await request(home,'/projects/'+id+'/configuration');
        let releaseSync,releaseSave,syncRequests=0,heldSave=null,baseline;
        const syncHeld=new Promise(resolve=>releaseSync=resolve),saveHeld=new Promise(resolve=>releaseSave=resolve);
        const handlers=[],syncPattern='**/api/v1/projects/'+id+'/document-sync',savePattern='**/api/v1/projects/'+id+'/documents/*/entries/*';
        const syncHandler=route=>{
            const handled=(async()=>{
                expect(route.request().method()).toBe('POST');
                const response=await route.fetch();expect(response.status()).toBe(200);syncRequests++;
                await syncHeld;await route.fulfill({response});
            })();handlers.push(handled);return handled;
        };
        const saveHandler=route=>{
            if(route.request().method()!=='PATCH'||typeof route.request().postDataJSON().changes?.target_text!=='string')return route.fallback();
            const handled=(async()=>{
                const response=await route.fetch();expect(response.status()).toBe(200);heldSave=await response.json();
                await saveHeld;await route.fulfill({response});
            })();handlers.push(handled);return handled;
        };
        await page.route(syncPattern,syncHandler,{times:1});await page.route(savePattern,saveHandler,{times:1});
        try {
            const query=new URLSearchParams({project_id:id,keep:'initial'});
            if(mobile){query.set('file',linked.file_key);query.set('entry',String(linked.id));query.set('overlay','1');}
            await page.goto(editor+'?'+query+'#tab=editor&note=literal');
            await expect.poll(()=>syncRequests).toBe(1);
            // This assertion fails while the entire project sync owns readiness.
            // The receipt stays held until after the real sidebar/form interactions.
            await ready(page);await expect(page.locator('#sync-btn')).toHaveAttribute('aria-busy','true');
            expect(await page.evaluate(()=>window.v3StartupObservation.backgroundFiles)).toBe(0);
            // The overlay deep-link opens its own real browser action menu.
            // Dismiss it before continuing with the underlying editor controls.
            const overlaySettings=page.locator('#overlay-settings-menu');
            if(await overlaySettings.isVisible()){
                await page.keyboard.press('Escape');await expect(overlaySettings).toBeHidden();
            }
            if(!mobile){await expect(page.locator('#meta-key')).toHaveText('54.660');await page.locator('#btn-next').click();}
            await expect(page.locator('#meta-key')).toHaveText('54.661');baseline=await page.evaluate(()=>scriptNekoTestHTTP.current());
            const text='Startup held sync '+Date.now()+' <literal>',newer=text+' newer intent';
            await page.locator('#tgt-ta').fill(text);await expect.poll(()=>heldSave?.entries?.[0]?.target_text).toBe(text);
            await page.locator('#tgt-ta').fill(newer);
            await tab(page,'tasks');await expect(page.locator('#tasks-search')).toBeVisible();
            await tab(page,'glossary');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','glossary');
            await tab(page,'statistics');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','statistics');
            await tab(page,'settings');await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
            await expect(page.locator('#v3-config-engine')).toHaveValue(configuration.engine);
            await page.evaluate(()=>{const url=new URL(location.href);url.searchParams.set('keep','latest');url.searchParams.set('added','literal & value');history.replaceState(history.state,'',url);});
            const current=await location(page);
            expect(current.query).toEqual({project_id:id,keep:'latest',added:'literal & value'});
            expect(current.hash).toBe('#tab=settings&note=literal');await ready(page);
            releaseSync();
            await expect.poll(()=>page.evaluate(()=>window.v3StartupObservation.backgroundFiles)).toBe(1);
            await expect(page.locator('#sync-btn')).toHaveAttribute('aria-busy','false');
            await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');expect(await location(page)).toEqual(current);
            await tab(page,'editor');await expect(page.locator('#meta-key')).toHaveText('54.661');await expect(page.locator('#tgt-ta')).toHaveValue(newer);
            await expect(page.locator('#edit-conflict-dialog')).toHaveCount(0);await ready(page);
            releaseSave();await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.current().then(row=>row.target_text))).toBe(newer);
            await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);await expect(page.locator('#tgt-ta')).not.toHaveClass(/\bdirty\b/);
            await page.goBack();await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
            expect(await location(page)).toEqual(current);await ready(page);expect(errors).toEqual([]);
        } finally {
            releaseSync();releaseSave();await Promise.allSettled(handlers);
            await page.unroute(syncPattern,syncHandler);await page.unroute(savePattern,saveHandler);
            if(baseline&&heldSave){
                // Settle any real queued text command before the separate cleanup
                // CAS. A released ACK can start the newer draft's save immediately.
                await page.evaluate(()=>scriptNekoTestDOM.flush());
                await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);
                await expect(page.locator('#tgt-ta')).not.toHaveClass(/\bdirty\b/);
                const path='/projects/'+id+'/documents/'+baseline.document_id+'/entries',result=await request(page,path),current=result.dialogues.find(row=>row.id===baseline.id);
                expect((await request(page,path+'/'+current.id,'PATCH',{changes:{target_text:baseline.target_text,entry_status:baseline.entry_status},expected_revision:current.revision,
                    operation_id:await page.evaluate(()=>scriptNekoApi.operationId())})).success).toBe(true);
            }
        }
    });
}

test('a fast sync cannot interrupt an unfinished deep link or replace the newer manually selected dialog',async({page})=>{
    const {errors,id,editor,documentId,home}=await install(page);
    const linked=await linkTarget(home,id,documentId);
    let release,reads=0,syncResponses=0,releaseManual=()=>{},manualHandler=null,manualPattern=null;
    const manualPending=[];
    const held=new Promise(resolve=>release=resolve),pattern='**/api/v1/projects/'+id+'/documents/'+linked.document_id+'/entries*';
    const observer=response=>{if(response.url().endsWith('/projects/'+id+'/document-sync')&&response.request().method()==='POST'&&response.status()===200)syncResponses++;};
    const handler=async route=>{
        const response=await route.fetch();expect(response.status()).toBe(200);reads++;
        await held;await route.fulfill({response});
    };
    page.on('response',observer);await page.route(pattern,handler,{times:1});
    const language=await holdStartupLanguage(page);
    try {
        await page.goto(editor+'?project_id='+id+'&file='+encodeURIComponent(linked.file_key)+'&entry='+linked.id+'&keep=fast#tab=editor');
        await language.wait();expect(reads).toBe(0);expect(syncResponses).toBe(0);
        await pageTransition(page,true);await language.settle();
        expect(reads).toBe(0);expect(syncResponses).toBe(0);
        expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(0);
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
        await expect.poll(()=>reads).toBe(1);await expect.poll(()=>syncResponses).toBe(1);await language.english();
        await expect(page.locator('#sync-btn')).toHaveAttribute('aria-busy','false');
        expect(await page.evaluate(()=>window.v3StartupObservation.ready)).toBe(0);
        expect(await page.evaluate(()=>window.v3StartupObservation.backgroundFiles)).toBe(0);
        // The initial entry request is still held. A real file selection owns a
        // newer generation and can already show a different dialog meanwhile.
        await chooseFile(page,linked.file_key);await expect(page.locator('#meta-key')).toHaveText('54.660');
        // A committed manual choice retires the old pair before a later restore/refresh.
        expect((await location(page)).query).toEqual({project_id:id,keep:'fast'});
        await tab(page,'settings');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
        release();await ready(page);await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
        await expect.poll(()=>page.evaluate(()=>window.v3StartupObservation.backgroundFiles)).toBe(1);
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
        expect((await location(page)).query).toEqual({project_id:id,keep:'fast'});
        await tab(page,'editor');await expect(page.locator('#meta-key')).toHaveText('54.660');await ready(page);expect(errors).toEqual([]);
        // All original current-epoch assertions are settled above. Now start a
        // real manual file-row read and suspend before its selection can commit.
        let manualReads=0,manualReplies=0;
        const manualHeld=new Promise(resolve=>releaseManual=resolve);
        const foregroundBefore=await page.evaluate(()=>window.v3StartupObservation.foregroundFiles);
        manualHandler=route=>{
            const owned=(async()=>{const response=await route.fetch();expect(response.status()).toBe(200);
                manualReads++;await manualHeld;await route.fulfill({response});manualReplies++;
            })();manualPending.push(owned);return owned;
        };
        manualPattern=url=>url.pathname==='/api/v1/projects/'+id+'/documents/'+linked.document_id+'/entries';
        await page.route(manualPattern,manualHandler,{times:1});
        await page.locator('#file-list').getByRole('button',{name:linked.file_key,exact:true}).click();
        await expect.poll(()=>manualReads).toBe(1);
        await expect(page.locator('#dialogue-view')).toBeHidden();await expect(page.locator('#placeholder-area')).toBeVisible();
        expect(await page.evaluate(()=>window.v3StartupObservation.foregroundFiles)).toBe(foregroundBefore);
        const restoredRead=page.waitForResponse(response=>response.request().method()==='GET'&&new URL(response.url()).pathname==='/api/v1/projects/'+id+'/documents/'+linked.document_id+'/entries');
        await pageTransition(page,true,true);
        const restoredResponse=await restoredRead;expect(restoredResponse.status()).toBe(200);await restoredResponse.finished();await renderedTurn(page);
        await expect(page.locator('#dialogue-view')).toBeVisible();await expect(page.locator('#placeholder-area')).toBeHidden();
        await expect(page.locator('#meta-key')).toHaveText('54.660');await ready(page);
        await expect.poll(()=>page.evaluate(()=>window.v3StartupObservation.foregroundFiles)).toBe(foregroundBefore+1);
        releaseManual();await expect.poll(()=>manualReplies).toBe(1);await renderedTurn(page);
        expect(await page.evaluate(()=>window.v3StartupObservation.foregroundFiles)).toBe(foregroundBefore+1);
        await expect(page.locator('#meta-key')).toHaveText('54.660');await ready(page);
        expect((await location(page)).query).toEqual({project_id:id,keep:'fast'});expect(errors).toEqual([]);
    } finally {release();releaseManual();await Promise.allSettled(manualPending);if(manualHandler)await page.unroute(manualPattern,manualHandler);
        await language.dispose();page.off('response',observer);await page.unroute(pattern,handler);}
});
