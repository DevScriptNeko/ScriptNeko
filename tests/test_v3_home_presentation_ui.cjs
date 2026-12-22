'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20242';
async function dashboardReady(page){
    // The search field is present before the first dashboard response.
    await expect(page.locator('#projects-container')).toHaveAttribute('aria-busy','false',{timeout:20000});
    await expect(page.locator('#projects-status')).toBeHidden();
}
async function adminCardActions(cards,count=1){
    await expect(cards).toHaveCount(count);
    await expect(cards.locator('.v3-project-actions,.project-files-grid,.project-filters')).toHaveCount(0);
    for(let i=0;i<count;i++){
        const card=cards.nth(i);
        // The entire bar opens the editor. Only the separate admin delete
        // button may accompany it. No translation or job actions belong here.
        await expect(card.locator('[data-project-action]')).toHaveCount(2);
        await expect(card.locator('a[data-card-entry] .v3-project-open[data-project-action="editor"]')).toBeVisible();
        await expect(card.locator(':scope > button.v3-project-delete[data-project-action="delete"]')).toBeVisible();
    }
}
async function projectActionNames(page,open,remove,resumeDraft,removeDraft){
    const card=page.locator('.project-section[data-folder="completed"]');
    await expect(card.locator('a[data-card-entry]')).toHaveAccessibleName('completed · '+open);
    await expect(card.locator('.v3-project-open [data-i18n="v3.projects.openProject"]')).toHaveText(open);
    const deleteButton=card.locator('button[data-project-action="delete"]');
    await expect(deleteButton).toHaveAccessibleName(remove);
    await expect(deleteButton).toHaveAttribute('aria-label',remove);
    await expect(deleteButton).toHaveAttribute('title',remove);
    const draft=page.locator('.draft-section[data-folder="draft"]');
    await expect(draft.locator('button[data-project-action="resume-draft"]')).toHaveAccessibleName(resumeDraft);
    await expect(draft.locator('button[data-project-action="delete-draft"]')).toHaveAccessibleName(removeDraft);
}
async function home(page,user=1){
    const errors=editorPageErrors(page,origin);
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    // Seed the fixture session without starting an editor unrelated to this view.
    expect((await page.request.get(origin+'/__fixture_login?user='+user,{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/');
    await expect(page.locator('#project-search')).toBeVisible();
    if(user===1)await dashboardReady(page);
    return errors;
}
test('home follows the compact reference with left search and a single primary project action',async({page},info)=>{
    await page.setViewportSize({width:1440,height:1000});const errors=await home(page);
    const card=page.locator('.project-section[data-folder="Fixture"]');await expect(card).toBeVisible();
    for(const selector of ['.v3-topbar .btn-new-project','.v3-topbar .sn-project-import']) {
        const style=await page.locator(selector).evaluate(node=>({radius:getComputedStyle(node).borderRadius,background:getComputedStyle(node).backgroundImage}));
        expect(style.radius).toBe('11px');expect(style.background).toContain('linear-gradient');
    }
    await expect(page.locator('.v3-operations,#active-tasks-container')).toHaveCount(0);
    const geometry=await page.locator('.v3-page-panel[data-v3-panel="projects"]').evaluate(panel=>{
        const search=panel.querySelector('#project-search').getBoundingClientRect();
        const button=panel.querySelector('.btn-new-project').getBoundingClientRect();
        const row=panel.querySelector('.project-bar').getBoundingClientRect();
        return {panel:panel.clientWidth,offset:search.left-panel.getBoundingClientRect().left,gutter:parseFloat(getComputedStyle(panel.querySelector('.v3-topbar')).paddingLeft),align:Math.abs(search.top+search.height/2-button.top-button.height/2),row:row.height};
    });
    expect(geometry.panel).toBeLessThanOrEqual(1064);expect(geometry.offset).toBeCloseTo(geometry.gutter,0);
    expect(geometry.align).toBeLessThanOrEqual(1);expect(geometry.row).toBeLessThanOrEqual(160);
    const meters=await card.locator('[data-project-meter]').evaluateAll(nodes=>nodes.map(node=>{
        const box=node.getBoundingClientRect();return {left:box.left,top:box.top,width:box.width};
    }));
    expect(meters).toHaveLength(3);
    expect(Math.max(...meters.map(box=>box.top))-Math.min(...meters.map(box=>box.top))).toBeLessThanOrEqual(1);
    expect(meters[0].left+meters[0].width).toBeLessThanOrEqual(meters[1].left);
    expect(meters[1].left+meters[1].width).toBeLessThanOrEqual(meters[2].left);
    await expect(card.locator('.v3-project-open')).toContainText('Otwórz projekt');
    await expect(card.locator('[data-project-meter]')).toHaveCount(3);
    await adminCardActions(card);
    await expect(card.locator('[data-card-entry]')).toHaveAttribute('href',/\/editor\/Fixture\/\?project_id=[a-f0-9]{32}$/);
    await page.locator('.btn-new-project').click();await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
    await page.keyboard.press('Escape');await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
    for(const theme of ['light','dark']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await captureHome(page,info,'home-desktop-'+theme);
    }
    await page.setViewportSize({width:1920,height:1080});
    expect(await page.locator('#v3-projects-panel').evaluate(node=>node.clientWidth)).toBeLessThanOrEqual(1064);
    expect(errors).toEqual([]);
});
test('home cards show canonical dashboard states and completion without direct AI controls',async({page})=>{
    await page.setViewportSize({width:1440,height:1000});
    // Reuse the real dashboard response for all polls, including the last one during teardown.
    const [response]=await Promise.all([page.waitForResponse(origin+'/api/v1/dashboard'),home(page)]);
    expect(response.ok()).toBe(true);
    const data=await response.json(),original=Object.values(data.projects)[0];
    const file=Object.values(original.files)[0],variants={};
    for(const [index,state] of ['pending','processing','paused','completed','draft'].entries()){
        const id=String(index+1).repeat(32);
        variants[id]={...original,id,name:state,folder:state,status:['paused','draft'].includes(state)?state:'active',progress:{...original.progress,tasks:{done:state==='completed'?1:0,total:1,percent:state==='completed'?100:0},translation:{done:state==='completed'?1:0,total:1,percent:state==='completed'?100:0,status:state==='draft'?'pending':state}},files:{'dialogue.json':{...file,status:state==='draft'?'pending':state,progress:state==='completed'?100:0,job:null}}};
    }
    await page.route('**/api/v1/dashboard',route=>route.fulfill({json:{...data,projects:variants,unassigned:{},is_processing:true}}));
    try {
        await checkDashboardStates(page);
    } finally {
        await page.unrouteAll({behavior:'wait'});
    }
});
async function checkDashboardStates(page){
    await page.reload();await dashboardReady(page);
    for(const state of ['pending','processing','paused','completed'])
        await expect(page.locator('.project-section[data-folder="'+state+'"]')).toHaveAttribute('data-project-status',state);
    const cards=page.locator('.project-section:not(.draft-section)');
    await adminCardActions(cards,4);
    // Check the initial render before a language change can relabel existing nodes.
    const polish=['Otwórz projekt','Usuń','Dokończ tworzenie w kreatorze','Usuń szkic'];
    await projectActionNames(page,...polish);
    await page.evaluate(()=>I18N.setLang('en'));
    await projectActionNames(page,'Open project','Delete','Finish creating in the wizard','Delete draft');
    await page.evaluate(()=>I18N.setLang('pl'));
    await projectActionNames(page,...polish);
    await expect(page.locator('.project-section[data-folder="completed"] [data-project-meter="translation"] .project-progress-text')).toHaveText('100%');
    await expect(page.locator('.project-section[data-folder="draft"] [data-project-action="start"]')).toHaveCount(0);
    await expect(page.locator('[data-project-count="all"]')).toHaveText('5');
    await expect(page.locator('[data-project-filter-count="all"]')).toHaveText('5');
    await expect(page.locator('[data-project-filter-count="tasks"]')).toHaveText('3');
    await expect(page.locator('[data-project-filter-count="drafts"]')).toHaveText('1');
    await page.locator('[data-project-filter="tasks"]').click();
    await expect(page.locator('.project-section:visible')).toHaveCount(3);
    await expect(page.locator('.project-section[data-folder="completed"]')).toBeHidden();
    await page.locator('[data-project-filter="drafts"]').click();
    await expect(page.locator('.project-section:visible')).toHaveCount(1);
    await expect(page.locator('.draft-section')).toBeVisible();
    await page.locator('[data-project-filter="all"]').click();
    await expect(page.locator('.project-section:visible')).toHaveCount(5);
}

test('recent projects follow real visits and stay separate between accounts',async({page})=>{
    await page.setViewportSize({width:1440,height:900});const errors=await home(page);
    await page.locator('[data-project-filter="recent"]').click();
    await expect(page.locator('#projects-search-status')).toContainText('Nie otwierano');
    await expect(page.locator('#v3-project-sort')).toHaveValue('recent');
    await page.locator('[data-project-filter="all"]').click();
    await expect(page.locator('#v3-project-sort')).toHaveValue('name');
    const card=page.locator('.project-section[data-folder="Fixture"]'),id=await card.getAttribute('data-project-id');
    // The visit is recorded before the editor finishes subscribing and refreshing.
    // Wait for this project's startup work before tearing down the document in WebKit.
    await require('./editor_ui_transport.cjs').installTransport(page);
    const prepared=page.waitForResponse(response=>response.request().method()==='POST' &&
        response.url()===origin+'/api/v1/projects/'+id+'/local-devices/native-prepare');
    await card.locator('.v3-project-open').click();
    // History belongs to the new editor. Give its startup a separate budget
    // before checking that the visit is actually recorded.
    await expect(page).toHaveURL(origin+'/editor/Fixture/?project_id='+id);
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true',{timeout:20000});
    await expect.poll(()=>page.evaluate(id=>typeof ScriptNekoProjectHistory!=='undefined' && !!ScriptNekoProjectHistory.read()[id],id)).toBe(true).catch(async error=>{
        await test.info().attach('recent-project-history-diagnostic', {contentType:'application/json',body:JSON.stringify(await page.evaluate(id=>({
            id,now:Date.now(),url:location.href,ready:document.documentElement.dataset.editorReady,
            scope:document.body.dataset.v3Scope,sidebarProjectId:document.querySelector('#v3-sidebar')?.dataset.projectId,
            metadata:[...document.querySelectorAll('meta[name^="scriptneko-"]')].map(node=>[node.name,node.content]),
            history:typeof ScriptNekoProjectHistory==='undefined'?null:ScriptNekoProjectHistory.read(),
            storage:Object.fromEntries(Object.keys(localStorage).filter(key=>key.includes('recent-projects')).map(key=>[key,localStorage.getItem(key)])),
        }),id),null,2)});
        throw error;
    });
    await page.waitForFunction(id=>{
        const probe=window.scriptNekoTransportProbe;
        return probe?.socket()?.connected && probe.join()?.success && probe.join().project_id===id;
    },id,{timeout:15000});
    const response=await prepared;
    // The native helper is unavailable on Linux.
    expect([200,503]).toContain(response.status());
    expect(await response.finished()).toBeNull();
    await page.goto(origin+'/');await dashboardReady(page);
    await page.locator('[data-project-filter="recent"]').click();
    await expect(page.locator('.project-section:visible')).toHaveCount(1);
    await expect(page.locator('.project-section:visible')).toHaveAttribute('data-project-id',id);
    await home(page,2);
    await page.locator('[data-project-filter="recent"]').click();
    await expect(page.locator('[data-project-filter-count="recent"]')).toHaveText('0');
    expect(await page.evaluate(()=>ScriptNekoProjectHistory.read())).toEqual({});
    await home(page);
    await page.locator('[data-project-filter="recent"]').click();
    await expect(page.locator('[data-project-filter-count="recent"]')).toHaveText('1');
    await expect(page.locator('.project-section:visible')).toHaveAttribute('data-project-id',id);
    expect(errors).toEqual([]);
});
test('mobile home keeps cards compact and account accessible without translation operations in both themes',async({page},info)=>{
    await page.setViewportSize({width:360,height:800});const errors=await home(page);
    for(const theme of ['light','dark']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        for(const width of [320,360,390]){
            await page.setViewportSize({width,height:844});
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            const card=page.locator('.project-section[data-folder="Fixture"]');await expect(card).toBeVisible();
            expect((await card.locator('.project-bar').boundingBox()).height).toBeLessThanOrEqual(290);
            await adminCardActions(card);
            const primary=await card.locator('.v3-project-open').boundingBox();expect(primary.x).toBeGreaterThanOrEqual(0);expect(primary.x+primary.width).toBeLessThanOrEqual(width+1);
            await captureHome(page,info,'home-mobile-'+width+'-'+theme);
        }
    }
    await page.locator('.v3-account-menu summary').click();await page.locator('[data-account-open]').click();
    await expect(page.locator('#self-account-dialog')).toBeVisible();await page.keyboard.press('Escape');
    await expect(page.locator('.v3-translation-tools,#global-start-stop-btn')).toHaveCount(0);
    expect(errors).toEqual([]);
});
test('member project home uses the same sidebar, search and account header; translator controls remain styled',async({page})=>{
    await page.setViewportSize({width:1440,height:1000});const errors=await home(page,2);
    await expect(page.locator('html')).toHaveClass(/neko-workspace/);
    await expect(page.locator('.v3-nav [data-v3-tab="projects"]')).toBeVisible();
    await expect(page.locator('.btn-new-project')).toHaveCount(0);
    await expect(page.locator('.project-section [data-project-action="delete"]')).toHaveCount(0);
    await page.locator('.v3-account-menu summary').click();await expect(page.locator('.v3-account-menu [data-ui-language-select]')).toBeVisible();
    await page.locator('[data-account-open]').click();await expect(page.locator('#self-account-dialog')).toBeVisible();await page.keyboard.press('Escape');
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/translator/Fixture/');
    const primary=page.locator('.v3-project-open');await expect(primary).toBeVisible();await expect(primary).not.toContainText('v3.');
    const style=await primary.evaluate(node=>({height:node.getBoundingClientRect().height,width:node.getBoundingClientRect().width,background:getComputedStyle(node).backgroundColor}));
    expect(style.height).toBeGreaterThanOrEqual(42);expect(style.width).toBeGreaterThanOrEqual(104);expect(style.background).not.toBe('rgba(0, 0, 0, 0)');
    await expect(page.locator('#active-tasks-container,#overall-pct')).toHaveCount(0);expect(errors).toEqual([]);
});

async function captureHome(page,info,name){
    // Firefox and WebKit limit screenshots to 32767 physical pixels per side.
    const {width,height,limit}=await page.evaluate(async()=>{
        await document.fonts.ready;
        const root=document.documentElement;
        return {width:Math.max(root.scrollWidth,document.body.scrollWidth),height:Math.max(root.scrollHeight,document.body.scrollHeight),limit:Math.floor(32767/devicePixelRatio)};
    });
    const options={fullPage:true,animations:'disabled'};
    if(height<=limit)return page.screenshot({...options,path:info.outputPath(name+'.png')});
    const partHeight=Math.ceil(height/Math.ceil(height/limit));
    for(let y=0,part=1;y<height;y+=partHeight,part++){
        const clip={x:0,y,width,height:Math.min(partHeight,height-y)};
        await page.screenshot({...options,clip,path:info.outputPath(name+'-part-'+part+'.png')});
    }
}
