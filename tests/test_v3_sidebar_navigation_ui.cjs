'use strict';
const {test,expect,projectTab,openWorkspaceNavigation}=require('./editor_ui_public.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20238';
const projectTabs=['editor','tasks','translator','characters','glossary','statistics','graphics','movies','settings'];
async function start(page,{mobile=false,user=1,dashboard=false}={}) {
    await page.setViewportSize(mobile?{width:390,height:844}:{width:1440,height:1000});
    const errors=editorPageErrors(page,origin);
    await page.context().route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.context().route(/\/(local-devices|local-overlay-windows|tunnel)(\/|$)/,route=>route.abort());
    const login=origin+'/__fixture_login?user='+user;
    if(dashboard) {
        // The dashboard is the first surface under test. Avoid starting an
        // editor and synchronizing the shared catalogue just to log in.
        expect((await page.request.get(login,{maxRedirects:0})).status()).toBe(302);
        await openDashboard(page,()=>page.goto(origin+'/'));
    } else {
        await page.goto(login);await ready(page);
    }
    await page.evaluate(()=>I18N.setLang('pl'));return errors;
}
// Link clicks may finish at navigation commit, before the editor has loaded.
const ready=page=>expect(page.locator('html')).toHaveAttribute('data-editor-ready','true',{timeout:20000});
const projectId=page=>page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
async function openDashboard(page,navigate) {
    const [response]=await Promise.all([page.waitForResponse(origin+'/api/v1/dashboard'),navigate()]);
    expect(response.status()).toBe(200);
    expect(await response.finished()).toBeNull();
}
// The settings form enables independently of the team's role reads. Its
// pagination controls are installed only after the visible rows have settled.
const memberRolesReady=page=>expect(page.locator('#v3-members-pagination [data-member-page]')).toHaveCount(2);
const tabs=page=>page.locator('.v3-nav [data-v3-tab]').evaluateAll(links=>links.map(link=>link.dataset.v3Tab));
const request=(page,path,method='GET',json=null,responseType)=>page.evaluate(({path,method,json,responseType})=>scriptNekoApi.result('/api/v1'+path,{method,
    ...(json===null?{}:{json}),...(responseType?{responseType}:{})}),{path,method,json,responseType});
async function active(page,tab) {
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab',tab);
    await expect(page.locator('.v3-nav [aria-current="page"]')).toHaveCount(1);
    await expect(page.locator('.v3-nav [data-v3-tab="'+tab+'"]')).toHaveAttribute('aria-current','page');
    await expect(page.locator('[data-v3-panel="'+tab+'"]')).toBeVisible();
}
async function released(page) {
    await expect(page.locator('body')).not.toHaveClass(/\bv3-navigation-open\b/);
    await expect(page.locator('.v3-main')).not.toHaveAttribute('inert','');
    await expect(page.locator('.v3-menu-toggle')).toHaveAttribute('aria-expanded','false');
    expect(await page.evaluate(()=>{const el=document.activeElement;return !!el?.isConnected&&!el.closest('#v3-sidebar,[hidden],[inert]')&&el.getClientRects().length>0;})).toBe(true);
}

test('desktop sidebar replaces the global menu and preserves edits, project identity, Back and refresh',async({page,browserName})=>{
    // This round trip includes repeated editor starts, a popup, Back and a
    // reload, plus restoring the original dialogue after the assertions.
    if(browserName==='webkit')test.setTimeout(120000);
    const errors=await start(page,{dashboard:true});
    const card=page.locator('.project-section[data-folder="Fixture"]');
    await expect(card.locator('.v3-project-link')).toBeVisible();
    const id=await card.getAttribute('data-project-id');let baseline;
    try {
        expect(await tabs(page)).toEqual(['projects','settings']);
        await expect(page.locator('.v3-nav [data-i18n="v3.shell.profile"]')).toHaveCount(0);
        await card.locator('.v3-project-link').click();await ready(page);
        expect(await projectId(page)).toBe(id);
        expect(await tabs(page)).toEqual(projectTabs);await expect(page.locator('.v3-project-tabs')).toHaveCount(0);
        await expect(page.locator('#v3-sidebar .v3-session,#v3-sidebar [data-account-open]')).toHaveCount(0);
        await page.goto(origin+'/editor/Fixture/?keep=native#tab=editor&note=literal');await ready(page);
        const tasksLink=page.locator('.v3-nav [data-v3-tab="tasks"]'),destination=new URL(await tasksLink.getAttribute('href'));
        expect(Object.fromEntries(destination.searchParams)).toEqual({keep:'native',project_id:id});
        expect(Object.fromEntries(new URLSearchParams(destination.hash.slice(1)))).toEqual({tab:'tasks',note:'literal'});
        const opening=page.context().waitForEvent('page');await tasksLink.click({modifiers:['ControlOrMeta']});
        const popup=await opening;
        try {await popup.waitForLoadState();await ready(popup);await active(popup,'tasks');expect(await projectId(popup)).toBe(id);expect(new URL(popup.url()).searchParams.get('keep')).toBe('native');}
        finally {await popup.close();await page.bringToFront();}
        await page.goto(origin+'/editor/Fixture/?project_id='+id+'&keep=sidebar#tab=editor');await ready(page);await chooseFile(page,'dialogue.json');
        baseline=await page.evaluate(()=>scriptNekoTestHTTP.current());
        const text='Sidebar navigation '+Date.now();await page.locator('#tgt-ta').fill(text);
        await projectTab(page,'glossary');await active(page,'glossary');
        await projectTab(page,'statistics');await active(page,'statistics');
        await page.goBack();await active(page,'glossary');
        await projectTab(page,'editor',{keyboard:true});await active(page,'editor');await expect(page.locator('#tgt-ta')).toHaveValue(text);
        await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.current().then(row=>row.target_text))).toBe(text);
        await projectTab(page,'settings');await active(page,'settings');
        await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);await memberRolesReady(page);
        await page.reload();await ready(page);await active(page,'settings');
        expect(await page.evaluate(()=>Object.fromEntries(new URL(location.href).searchParams))).toEqual({project_id:id,keep:'sidebar'});
        await projectTab(page,'tasks');await active(page,'tasks');await expect(page.locator('#tasks-search')).toBeVisible();
        await projectTab(page,'editor');await expect(page.locator('#tgt-ta')).toHaveValue(text);
        await openDashboard(page,()=>page.locator('.editor-breadcrumb a').first().click());
        await expect(card).toBeVisible();await expect(card).toHaveAttribute('data-project-id',id);
        expect(await tabs(page)).toEqual(['projects','settings']);expect(errors).toEqual([]);
    } finally {
        if(baseline) {
            const path='/projects/'+id+'/documents/'+baseline.document_id+'/entries',rows=await request(page,path),entry=rows.dialogues.find(row=>row.id===baseline.id);
            expect((await request(page,path+'/'+entry.id,'PATCH',{changes:{target_text:baseline.target_text,entry_status:baseline.entry_status},expected_revision:entry.revision,
                operation_id:await page.evaluate(()=>scriptNekoApi.operationId())})).success).toBe(true);
        }
    }
});

test('mobile sidebar routes a real task deep link, keeps its draft and releases focus and inert state',async({page},info)=>{
    const prepared=page.waitForEvent('requestfailed',r=>r.method()==='POST'&&r.url().endsWith('/local-devices/native-prepare'));
    const errors=await start(page,{mobile:true}),id=await projectId(page),title='Sidebar task <literal> '+Date.now();let taskId;
    try {
        const result=await request(page,'/projects/'+id+'/tasks','POST',{command_version:2,title,body:'Task opened from its captured link',operation_id:await page.evaluate(()=>scriptNekoApi.operationId())});
        expect(result.success).toBe(true);taskId=result.task_id;
        expect((await prepared).url()).toBe(origin+'/api/v1/projects/'+id+'/local-devices/native-prepare');
        await page.goto(origin+'/editor/Fixture/?project_id='+id+'&task='+taskId+'&keep=mobile#tab=tasks&task='+taskId);await ready(page);await active(page,'tasks');
        await expect(page.locator('#tasks-detail-title')).toHaveText(title);
        await page.locator('#tasks-comment-input').fill('Unsent reply retained across sidebar visits');
        const detailURL=page.url();
        for(const theme of ['light','dark']) {
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await openWorkspaceNavigation(page);await expect(page.locator('.v3-main')).toHaveAttribute('inert','');
            expect(await tabs(page)).toEqual(projectTabs);
            await page.locator('.v3-brand').focus();await page.keyboard.press('Shift+Tab');await expect(page.locator('.v3-nav [data-v3-tab="settings"]')).toBeFocused();
            await page.keyboard.press('Tab');await expect(page.locator('.v3-brand')).toBeFocused();
            await page.screenshot({path:info.outputPath('project-sidebar-'+theme+'-mobile.png'),animations:'disabled'});
            const historyLength=await page.evaluate(()=>history.length);
            const detailSelected=new URL(page.url()).searchParams.has('task')||new URLSearchParams(new URL(page.url()).hash.slice(1)).has('task');
            await projectTab(page,'tasks',{keyboard:true});await released(page);
            expect(await page.evaluate(()=>history.length)).toBe(historyLength+(detailSelected?1:0));
            await expect(page.locator('#tasks-list-view')).toBeVisible();
            expect(new URL(page.url()).searchParams.has('task')).toBe(false);
            expect(new URLSearchParams(new URL(page.url()).hash.slice(1)).has('task')).toBe(false);
            await expect(page.locator('#tasks-comment-input')).toHaveValue('Unsent reply retained across sidebar visits');
            const listHistoryLength=await page.evaluate(()=>history.length);
            await projectTab(page,'tasks',{keyboard:true});await released(page);
            expect(await page.evaluate(()=>history.length)).toBe(listHistoryLength);
            await page.goBack();await expect(page).toHaveURL(detailURL);
            await expect(page.locator('#tasks-detail-view')).toBeVisible();
            await expect(page.locator('#tasks-comment-input')).toHaveValue('Unsent reply retained across sidebar visits');
            if(theme==='light'){await page.goForward();await expect(page.locator('#tasks-list-view')).toBeVisible();}
        }
        await projectTab(page,'editor',{keyboard:true});await released(page);
        await projectTab(page,'glossary',{keyboard:true});await released(page);
        await page.goBack();await active(page,'editor');
        // A retained title and draft can appear before the restored task has been read.
        const detail=page.waitForResponse(origin+'/api/v1/projects/'+id+'/tasks/'+taskId);
        await page.goBack();await active(page,'tasks');
        expect((await detail).status()).toBe(200);
        // Detail controls unlock after the comments, activity and attachments have settled.
        await expect(page.locator('#tasks-detail-delete-btn')).toBeEnabled();
        await expect(page.locator('#tasks-detail-title')).toHaveText(title);await expect(page.locator('#tasks-comment-input')).toHaveValue('Unsent reply retained across sidebar visits');
        await page.reload();await ready(page);await active(page,'tasks');await expect(page.locator('#tasks-detail-title')).toHaveText(title);
        expect(await page.evaluate(()=>new URL(location.href).searchParams.get('project_id'))).toBe(id);
        expect(await page.evaluate(()=>new URL(location.href).searchParams.get('keep'))).toBe('mobile');
        await page.setViewportSize({width:360,height:600});await openWorkspaceNavigation(page);
        await expect(page.locator('.v3-nav [data-v3-tab="settings"]')).toBeInViewport();
        await page.keyboard.press('Escape');await expect(page.locator('.v3-menu-toggle')).toBeFocused();await released(page);
        await openWorkspaceNavigation(page);await page.setViewportSize({width:1440,height:1000});
        await expect(page.locator('.v3-main')).not.toHaveAttribute('inert','');expect(errors).toEqual([]);
    } finally {
        if(taskId){const task=await request(page,'/projects/'+id+'/tasks/'+taskId);expect((await request(page,'/projects/'+id+'/tasks/'+taskId,'DELETE',{
            expected_revision:task.task.revision,operation_id:await page.evaluate(()=>scriptNekoApi.operationId())})).success).toBe(true);}
    }
});

test('member sidebar exposes read-only project Settings and preserves the server authorization boundary',async({page,browser})=>{
    await start(page);const id=await projectId(page),rolesPath='/projects/'+id+'/members/2/roles',baseline=await request(page,rolesPath);
    let context;
    try {
        expect((await request(page,rolesPath,'PUT',{roles:['translator']})).roles).toEqual(['translator']);
        context=await browser.newContext();const member=await context.newPage(),errors=await start(member,{mobile:true,user:2});
        expect(await tabs(member)).toEqual(projectTabs);
        await expect(member.locator('.v3-nav [data-v3-tab="graphics"]')).toBeHidden();
        await projectTab(member,'settings',{keyboard:true});await released(member);
        const configuration=await request(member,'/projects/'+id+'/configuration');
        await expect(member.locator('#v3-config-engine')).toHaveValue(configuration.engine);
        await expect(member.locator('#v3-config-fields')).toHaveJSProperty('disabled',true);await expect(member.locator('#v3-config-source')).toHaveValue(configuration.source_locale);
        await expect(member.locator('#v3-config-save')).toBeDisabled();await expect(member.locator('#v3-members-list')).toHaveCount(0);
        const values=Object.fromEntries(['templates','engine','source_locale','target_locale','prompt_mode','prompt','characters'].map(key=>[key,configuration[key]]));
        expect((await request(member,'/projects/'+id+'/configuration','PATCH',{...values,revision:configuration.revision})).code).toBe('forbidden');
        await projectTab(member,'editor');await expect(member.locator('#tgt-ta')).toBeVisible();expect(errors).toEqual([]);
    } finally {if(context)await context.close();expect((await request(page,rolesPath,'PUT',{roles:baseline.roles})).roles).toEqual([...baseline.roles].sort());}
});

test('guest sidebar has only available project views and cannot navigate to administrative Settings',async({page,browser})=>{
    await start(page);expect((await page.evaluate(()=>scriptNekoApi.result('/__fixture_guest',{json:{}}))).fixture).toBe(true);
    const context=await browser.newContext({viewport:{width:390,height:844}});let id;
    try {
        const guest=await context.newPage();await guest.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
        await guest.goto(origin+'/editor/GuestFixture/');await expect(guest.locator('#access-form')).toBeVisible();
        id=await guest.evaluate(()=>JSON.parse(document.getElementById('page-bootstrap').textContent).projectId);
        await guest.locator('#password-input').fill('fixture-guest-password');await guest.locator('#submit-btn').click();
        await guest.waitForURL(origin+'/editor/GuestFixture/?project_id='+id);await ready(guest);
        expect(await projectId(guest)).toBe(id);expect(await tabs(guest)).toEqual(projectTabs.filter(tab=>!['translator','characters','graphics','movies','settings'].includes(tab)));
        await expect(guest.locator('#v3-sidebar [data-account-open],.v3-nav [data-v3-tab="settings"],.v3-nav button')).toHaveCount(0);
        await guest.goto(origin+'/editor/GuestFixture/?project_id='+id+'#tab=settings');await ready(guest);await active(guest,'editor');
        const rejected=guest.waitForResponse(response=>response.url().endsWith('/projects/'+id+'/configuration'));
        const result=await request(guest,'/projects/'+id+'/configuration');
        expect((await rejected).status()).toBe(401);expect(result.success).toBe(false);
        expect(result).not.toHaveProperty('prompt');expect(result).not.toHaveProperty('characters');
        await chooseFile(guest,'a.json');await expect(guest.locator('#tgt-ta')).toHaveJSProperty('readOnly',false);
        await projectTab(guest,'glossary',{keyboard:true});await released(guest);
    // GuestFixture is the shared, idempotent setup used by the other guest
    // cases. Retiring its registered folder would make the next setup invalid.
    } finally {await context.close();}
});

test('compact sidebar keeps accessible translated navigation and reloads the canonical Translator view',async({page},info)=>{
    const errors=await start(page),id=await projectId(page);
    const button=page.locator('#v3-sidebar-collapse'),width=()=>page.locator('#v3-sidebar').evaluate(node=>Math.round(node.getBoundingClientRect().width));
        await expect(button).toHaveAttribute('aria-expanded','true');const before=await width();expect(before).toBeGreaterThan(72);
        await button.focus();await page.keyboard.press('Enter');await expect(button).toHaveAttribute('aria-expanded','false');await expect(button).toBeFocused();
        await expect.poll(width).toBe(72);
        await expect(page.locator('.v3-main')).toHaveCSS('margin-left','72px');
        await expect(page.getByRole('link',{name:'Edytor',exact:true})).toBeVisible();
        await expect(page.locator('.v3-nav [data-v3-tab="translator"]')).toHaveAttribute('title','Tłumacz');
        await page.evaluate(()=>I18N.setLang('en'));await expect(button).toHaveAccessibleName('Expand sidebar');
        await page.evaluate(()=>I18N.setLang('ko'));await expect(button).toHaveAccessibleName('사이드바 펼치기');await page.evaluate(()=>I18N.setLang('pl'));
        await projectTab(page,'translator',{keyboard:true});await active(page,'translator');
        expect(new URL(page.url()).searchParams.get('project_id')).toBe(id);
        await page.reload();await ready(page);await active(page,'translator');await expect.poll(width).toBe(72);
        await page.screenshot({path:info.outputPath('compact-sidebar.png'),animations:'disabled'});
        expect(errors).toEqual([]);
});

test('compact sidebar preserves its preference across projects and Back/Forward',async({page})=>{
    // Do not tear down a live editor during its startup refresh. The fixture
    // deliberately rejects local-device requests, including the deferred POST.
    const prepared=page.waitForEvent('requestfailed',r=>r.method()==='POST'&&r.url().endsWith('/local-devices/native-prepare'));
    await page.addInitScript(()=>document.addEventListener('editor:file-selected',event=>{
        if(event.detail.background)window.sidebarStartupRefreshed=true;
    }));
    const errors=await start(page),folder='V3CompactSidebar-'+Date.now();let created;
    const button=page.locator('#v3-sidebar-collapse'),width=()=>page.locator('#v3-sidebar').evaluate(node=>Math.round(node.getBoundingClientRect().width));
    try {
        await button.click();await expect(button).toHaveAttribute('aria-expanded','false');
        await page.waitForFunction(()=>window.sidebarStartupRefreshed===true);
        expect((await prepared).url()).toBe(origin+'/api/v1/projects/'+await projectId(page)+'/local-devices/native-prepare');
        await openDashboard(page,()=>page.goto(origin+'/'));await expect(button).toHaveAttribute('aria-expanded','false');await expect.poll(width).toBe(72);
        created=await request(page,'/projects','POST',{folder,name:'Sidebar preference scope',templates:['fixture'],engine:'workbench'});expect(created.id).toMatch(/^[a-f0-9]{32}$/);
        await page.evaluate(()=>fetchStatusSnapshot());
        const secondPreparation=page.waitForEvent('requestfailed',r=>r.method()==='POST'&&r.url()===origin+'/api/v1/projects/'+created.id+'/local-devices/native-prepare');
        await page.goto(origin+'/editor/'+folder+'/?project_id='+created.id+'#tab=tasks');await ready(page);await active(page,'tasks');await expect.poll(width).toBe(72);
        await secondPreparation;
        await button.click();await expect(button).toHaveAttribute('aria-expanded','true');
        await page.goBack();await expect(page).toHaveURL(origin+'/');await expect(button).toHaveAttribute('aria-expanded','true');
        await button.click();await expect(button).toHaveAttribute('aria-expanded','false');
        await page.evaluate(()=>fetchStatusSnapshot());
        await page.goForward();await ready(page);await active(page,'tasks');await expect(button).toHaveAttribute('aria-expanded','false');await expect.poll(width).toBe(72);
        expect(errors).toEqual([]);
    } finally {
        if(created?.id)expect(await request(page,'/projects/'+created.id,'DELETE',{delete_folder:true},'empty')).toBeNull();
    }
});

test('compact sidebar preferences isolate accounts at the same origin',async({page})=>{
    // The local-device route is deliberately blocked. Let it finish before changing the session.
    const prepared=page.waitForEvent('requestfailed',r=>r.method()==='POST'&&r.url().endsWith('/local-devices/native-prepare'));
    await page.addInitScript(()=>document.addEventListener('editor:file-selected',event=>{
        if(event.detail.background)window.sidebarStartupRefreshed=true;
    }));
    const errors=await start(page),button=page.locator('#v3-sidebar-collapse'),width=()=>page.locator('#v3-sidebar').evaluate(node=>Math.round(node.getBoundingClientRect().width));
        await button.click();await expect(button).toHaveAttribute('aria-expanded','false');
        // Cookies change accounts while origin storage remains the same.
        await page.waitForFunction(()=>window.sidebarStartupRefreshed===true);
        expect((await prepared).url()).toBe(origin+'/api/v1/projects/'+await projectId(page)+'/local-devices/native-prepare');
        expect((await page.request.get(origin+'/__fixture_login?user=2',{maxRedirects:0})).status()).toBe(302);
        await page.goto(origin+'/');
        await expect(button).toHaveAttribute('aria-expanded','true');expect(await width()).toBeGreaterThan(72);
        await page.goto(origin+'/__fixture_login?user=1');await ready(page);await expect(button).toHaveAttribute('aria-expanded','false');await expect.poll(width).toBe(72);
        expect(errors).toEqual([]);
});

test('compact sidebar presentation remains independent of the mobile drawer',async({page})=>{
    const errors=await start(page),button=page.locator('#v3-sidebar-collapse'),width=()=>page.locator('#v3-sidebar').evaluate(node=>Math.round(node.getBoundingClientRect().width));
        await button.click();await expect(button).toHaveAttribute('aria-expanded','false');
        await page.setViewportSize({width:390,height:844});await expect(button).toBeHidden();await openWorkspaceNavigation(page);
        expect(await width()).toBeGreaterThan(200);await expect(page.locator('.v3-nav [data-v3-tab="translator"] [data-i18n]')).toBeVisible();
        await projectTab(page,'tasks',{keyboard:true});await released(page);
        await page.setViewportSize({width:1440,height:1000});await expect.poll(width).toBe(72);await expect(button).toHaveAttribute('aria-expanded','false');
        await button.focus();await page.keyboard.press('Space');await expect(button).toHaveAttribute('aria-expanded','true');await expect(button).toBeFocused();
        expect(await width()).toBeGreaterThan(72);expect(errors).toEqual([]);
});

test('compact sidebar remains functional when its scoped browser storage cannot be read or written',async({page})=>{
    await page.addInitScript(()=>{
        const read=Storage.prototype.getItem,write=Storage.prototype.setItem;
        Storage.prototype.getItem=function(key){if(String(key).startsWith('scriptneko:workspace-sidebar:'))throw new DOMException('Synthetic denied sidebar storage','SecurityError');return read.call(this,key);};
        Storage.prototype.setItem=function(key,value){if(String(key).startsWith('scriptneko:workspace-sidebar:'))throw new DOMException('Synthetic full sidebar storage','QuotaExceededError');return write.call(this,key,value);};
    });
    const errors=await start(page),button=page.locator('#v3-sidebar-collapse');
    await button.click();await expect(button).toHaveAttribute('aria-expanded','false');await expect(page.locator('html')).toHaveClass(/\bv3-sidebar-collapsed\b/);
    await projectTab(page,'settings');await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
    await memberRolesReady(page);
    await page.reload();await ready(page);await expect(button).toHaveAttribute('aria-expanded','true');
    await button.click();await expect(button).toHaveAttribute('aria-expanded','false');await button.click();await expect(button).toHaveAttribute('aria-expanded','true');
    expect(errors).toEqual([]);
});

for(const mobile of [false,true])test((mobile?'mobile':'desktop')+' focus keeps the selected resource tab and real navigation without hiding other project modules',async({page},info)=>{
    const errors=await start(page,{mobile}),id=await projectId(page);let baseline;
    const suggestions='**/api/v1/projects/'+id+'/translation-memory/suggestions',text='Focus TM <literal> '+Date.now();
    const memory=route=>route.fulfill({json:{success:true,suggestions:[{source_text:route.request().postDataJSON().source,target_text:text,usage_count:4,similarity:1,match_type:'exact'}]}});
    await page.route(suggestions,memory);
    try {
        await chooseFile(page,'dialogue.json');baseline=await page.evaluate(()=>scriptNekoTestHTTP.current());
        await page.locator('#v2-tab-comments').click();await expect(page.locator('#v2-pane-comments')).toHaveClass(/\bactive\b/);
        await page.locator('#btn-focus-mode').click();await expect(page.locator('body')).toHaveClass(/\bfocus-mode\b/);
        await expect(page.locator('#v3-sidebar')).toBeHidden();await expect(page.locator('#btn-next')).toBeVisible();await expect(page.locator('#btn-prev')).toBeVisible();
        await expect(page.locator('#tgt-ta')).toBeFocused();await expect(page.locator('#v2-pane-comments')).toHaveClass(/\bactive\b/);await expect(page.locator('#v2-pane-comments')).toBeVisible();
        await expect(page.locator('#v2-pane-tm')).toBeHidden();await expect(page.locator('#focus-exit-btn')).toBeVisible();
        await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('54.661');
        await expect(page.locator('#v2-pane-comments')).toHaveClass(/\bactive\b/);
        await page.locator('#btn-prev').click();await expect(page.locator('#meta-key')).toHaveText('54.660');
        await page.locator('#v2-tab-tm').click();await expect(page.locator('#v2-pane-tm')).toBeVisible();
        await expect(page.locator('#tm-inline .tm-card')).toHaveCount(1);await expect(page.locator('#tm-inline .tm-tgt')).toHaveText(text);
        await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('54.661');
        await expect(page.locator('#tm-inline .tm-src')).toHaveText('Hello');await page.locator('#btn-prev').click();await expect(page.locator('#meta-key')).toHaveText('54.660');
        const card=page.locator('#tm-inline .tm-card');await expect(card).toBeVisible();await card.focus();await page.keyboard.press('Enter');
        await expect(page.locator('#tgt-ta')).toHaveValue(text);await expect(page.locator('#tgt-ta')).toBeFocused();
        await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.current().then(row=>row.target_text))).toBe(text);
        await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);
        await page.screenshot({path:info.outputPath('focus-real-tm-'+(mobile?'mobile':'desktop')+'.png'),animations:'disabled'});
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.locator('#tgt-ta').press('Escape');await expect(page.locator('body')).not.toHaveClass(/\bfocus-mode\b/);
        await expect(page.locator('#v2-pane-tm')).toHaveClass(/\bactive\b/);await expect(page.locator('#focus-exit-btn')).toBeHidden();
        await page.locator('#btn-focus-mode').click();await expect(page.locator('body')).toHaveClass(/\bfocus-mode\b/);
        // A URL opened outside this focused presentation still has normal
        // navigation. Its saved focus preference applies only upon visiting Editor.
        await page.goto(origin+'/editor/Fixture/?project_id='+id+'&keep=focus#tab=settings');await ready(page);
        await expect(page.locator('body')).not.toHaveClass(/\bfocus-mode\b/);await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
        await projectTab(page,'tasks',{keyboard:true});await active(page,'tasks');
        await projectTab(page,'editor',{keyboard:true});await expect(page.locator('body')).toHaveClass(/\bfocus-mode\b/);
        await expect(page.locator('#v2-pane-tm')).toBeVisible();await expect(page.locator('#btn-prev')).toBeVisible();await expect(page.locator('#btn-next')).toBeVisible();
        await page.locator('#focus-exit-btn').click();await expect(page.locator('body')).not.toHaveClass(/\bfocus-mode\b/);await expect(page.locator('#btn-focus-mode')).toBeFocused();
        expect(new URL(page.url()).searchParams.get('keep')).toBe('focus');expect(errors).toEqual([]);
    } finally {
        await page.unroute(suggestions,memory);
        if(baseline){
            const path='/projects/'+id+'/documents/'+baseline.document_id+'/entries',rows=await request(page,path),current=rows.dialogues.find(row=>row.id===baseline.id);
            expect((await request(page,path+'/'+current.id,'PATCH',{changes:{target_text:baseline.target_text,entry_status:baseline.entry_status},expected_revision:current.revision,
                operation_id:await page.evaluate(()=>scriptNekoApi.operationId())})).success).toBe(true);
        }
    }
});
