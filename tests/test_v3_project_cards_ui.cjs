'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');
const {randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20237';

// Record the trusted, bubbling event after the app's handlers. Session storage
// keeps that evidence available even if a native middle click navigates here.
async function middleClick(page,link,destination,mode){
    const key='middle-click-'+randomUUID(),before=page.url(),opened=[];
    await link.evaluate((anchor,key)=>{
        window.addEventListener('auxclick',event=>{
            sessionStorage.setItem(key,JSON.stringify({
                link:event.target.closest('a')===anchor,button:event.button,
                trusted:event.isTrusted,prevented:event.defaultPrevented,
            }));
        },{once:true});
    },key);
    const onPage=popup=>opened.push(popup);
    page.context().on('page',onPage);
    try {
        await link.click({position:{x:5,y:5},button:'middle'});
        // Only the isolated plain link may determine the browser's behavior.
        if(!mode){
            await expect.poll(()=>opened.length>0||page.url()===destination).toBe(true);
            mode=opened.length?'popup':'current';
        }
        if(mode==='popup'){
            await expect.poll(()=>opened.length).toBe(1);
            await expect(opened[0]).toHaveURL(destination);
            await expect(page).toHaveURL(before);
        }else{
            await expect(page).toHaveURL(destination);
            expect(opened).toHaveLength(0);
        }
        const event=await page.evaluate(key=>{
            const value=sessionStorage.getItem(key);sessionStorage.removeItem(key);return JSON.parse(value);
        },key);
        expect(event).toEqual({link:true,button:1,trusted:true,prevented:false});
        return mode;
    } finally {
        page.context().off('page',onPage);
        for(const popup of opened)await popup.close();
        await page.bringToFront();
    }
}

// A foreground dashboard polls every five seconds, including after a popup
// closes. Navigate just after a completed poll, not during its response body.
async function waitForDashboardPoll(page){
    const response=await page.waitForResponse(r=>r.url()===origin+'/api/v1/dashboard'&&
        r.request().method()==='GET',{timeout:15000});
    expect(response.status()).toBe(200);
    expect(await response.finished()).toBeNull();
}

async function nativeWebKitMiddleClick(browser){
    // Windows WebKit can open a plain link in the current tab. Qualify the
    // same browser using two isolated documents without contacting a server.
    const context=await browser.newContext();
    try {
        const source=origin+'/native-link',destination=origin+'/native-target';
        await context.route('**/*',route=>route.fulfill({contentType:'text/html',
            body:route.request().url()===source?'<a href="/native-target">Native link</a>':'Target'}));
        const page=await context.newPage();await page.goto(source);
        return await middleClick(page,page.locator('a'),destination);
    } finally {await context.close();}
}

test('project cards share real progress, preserve filters and layouts, and expose only authorized actions',async({page,browser,browserName},info)=>{
    // Include both real editor visits and the member session in WebKit.
    if(browserName==='webkit')test.setTimeout(120000);
    const middleMode=browserName==='webkit'?await nativeWebKitMiddleClick(browser):'popup';
    const errors=editorPageErrors(page,origin);
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await page.request.get(origin+'/__fixture_login',{maxRedirects:0});await page.goto(origin+'/');
    await page.waitForFunction(()=>Object.keys(window.__projectsCache||{}).length>0);
    let projectId,longProject,member;const tasks=[];
    try {
        await page.evaluate(()=>scriptNekoApi.request('/__fixture_stats',{method:'POST',json:{}}));
        await page.evaluate(()=>fetchStatusSnapshot());
        projectId=await page.evaluate(()=>Object.values(__projectsCache).find(project=>project.folder==='StatsFixture').id);
        longProject=await page.evaluate(({folder,name})=>scriptNekoApi.request('/api/v1/projects',{method:'POST',json:{folder,name,templates:['fixture']}}),
            {folder:'CardLayout-'+randomUUID(),name:'Project <literal> 日本語 '+('Very long project name ').repeat(7)});
        for(let index=0;index<3;index++) {
            const created=await page.evaluate(({projectId,index})=>scriptNekoApi.request('/api/v1/projects/'+projectId+'/tasks',{
                method:'POST',json:{command_version:2,title:'Card progress '+index,operation_id:scriptNekoApi.operationId()}}),{projectId,index});
            tasks.push(created.task_id);
        }
        await page.evaluate(async({projectId,id})=>{
            const path='/api/v1/projects/'+projectId+'/tasks/'+id,latest=await scriptNekoApi.request(path);
            await scriptNekoApi.request(path,{method:'PATCH',json:{status:'resolved',progress:100,expected_revision:latest.task.revision,operation_id:scriptNekoApi.operationId()}});
            await scriptNekoApi.request('/api/v1/projects/'+projectId+'/members/2/roles',{method:'PUT',json:{roles:['translator']}});
            await fetchStatusSnapshot();
        },{projectId,id:tasks[0]});
        const card=page.locator('.project-section[data-project-id="'+projectId+'"]');
        await expect(card.locator('[data-project-meter]')).toHaveCount(3);
        await expect(card.locator('[data-project-meter="translation"] .v3-project-meter-count')).toHaveText(/dialogues$/);
        await expect(card.locator('[data-project-meter="review"] .project-progress-text')).toHaveText('50%');
        await expect(card.locator('[data-project-meter="review"] .v3-project-meter-count')).toHaveText('600 / 1,200 dialogues');
        await expect(card.locator('[data-project-meter="tasks"] .project-progress-text')).toHaveText('33%');
        await expect(card.locator('[data-project-meter="tasks"] .v3-project-meter-count')).toHaveText('1 / 3');
        await expect(card.locator('[data-project-action="delete"]')).toHaveCount(1);
        await expect(card.locator('.v3-project-actions,[data-project-action]:not([data-project-action="editor"]):not([data-project-action="delete"]),.project-files-grid,.project-filters')).toHaveCount(0);
        await expect(card.locator('.v3-project-open')).toHaveText('Open project→');
        const longCard=page.locator('.project-section[data-project-id="'+longProject.id+'"]');
        await expect(longCard.locator('.project-name')).toHaveText(longProject.name);
        await expect(longCard.locator('literal')).toHaveCount(0);
        for(const theme of ['light','dark']) for(const width of [320,390,844,1440,1780]) {
            await page.setViewportSize({width,height:960});
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            for(const inspected of [card,longCard]) {
                expect(await inspected.locator('.project-bar').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
                expect(await inspected.locator('.v3-project-meters').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
            }
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            if([390,1780].includes(width)) await card.screenshot({path:info.outputPath('card-'+theme+'-'+width+'.png'),animations:'disabled'});
        }
        await page.locator('[data-project-layout="grid"]:visible').click();
        await expect(page.locator('#projects-container')).toHaveAttribute('data-layout','grid');
        expect(await card.locator('.project-bar').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        await page.locator('[data-project-layout="list"]:visible').click();
        await page.locator('#project-search').fill('StatsFixture');
        await expect(card).toBeVisible();await expect(longCard).toBeHidden();
        await page.locator('#v3-project-sort').selectOption('progress');await page.evaluate(()=>fetchStatusSnapshot());
        await expect(longCard).toBeHidden();
        await page.locator('#project-search').fill('');
        await page.evaluate(async id=>{await scriptNekoApi.request('/api/v1/projects/'+id+'/status',{method:'PATCH',json:{status:'paused'}});await fetchStatusSnapshot();},longProject.id);
        await page.locator('[data-project-filter="tasks"]').click();
        await expect(card).toBeVisible();await expect(longCard).toBeHidden();
        await page.evaluate(()=>I18N.setLang('pl'));await page.evaluate(()=>fetchStatusSnapshot());
        await expect(longCard).toBeHidden();await expect(card).toBeVisible();
        await expect(longCard.locator('[data-card-status]')).toHaveText('Wstrzymany');
        await page.locator('[data-project-filter="all"]').click();
        await expect(card.locator('.v3-project-open')).toHaveText('Otwórz projekt→');
        await expect(card.locator('[data-project-meter="review"] .v3-project-meter-count')).toHaveText(/600 \/ 1\s?200 dialogów/);
        await expect(card.locator('.v3-project-actions,.project-files-grid,.project-filters')).toHaveCount(0);
        await page.locator('#project-search').fill('No matching card');
        await expect(page.locator('#projects-search-status')).toBeVisible();await page.evaluate(()=>fetchStatusSnapshot());
        await expect(page.locator('#projects-search-status')).toBeVisible();await page.locator('#project-search').fill('');
        const entry=card.locator('a[data-card-entry]');
        await expect(entry).toHaveAttribute('href','/editor/StatsFixture/?project_id='+projectId);
        await expect(entry.locator('a,button,input,select,textarea')).toHaveCount(0);
        // A free point of the bar is a native link, including modified clicks.
        const destination=origin+'/editor/StatsFixture/?project_id='+projectId;
        const opening=page.context().waitForEvent('page');
        await entry.click({position:{x:5,y:5},modifiers:['ControlOrMeta']});
        const popup=await opening;
        try {await expect(popup).toHaveURL(destination);}
        finally {await popup.close();await page.bringToFront();}
        if(middleMode==='current'){
            // The editor schedules a local overlay preparation after ready.
            // Finish that real request before navigating away from this visit.
            const prepareUrl=origin+'/api/v1/projects/'+projectId+'/local-devices/native-prepare';
            let preparation;
            const observe=response=>{
                if(response.url()===prepareUrl&&response.request().method()==='POST')preparation=response;
            };
            page.on('response',observe);
            try {
                await waitForDashboardPoll(page);
                await middleClick(page,entry,destination,middleMode);
                await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true',{timeout:20000});
                const prepares=await page.evaluate(()=>{
                    const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
                    return config.LOCAL_OVERLAY_ALLOWED&&config.isLoggedIn&&!config.guestLinkOnly&&
                        (config.MODULE_ACCESS===undefined||config.MODULE_ACCESS?.dialogues===true);
                });
                if(prepares){
                    await expect.poll(()=>preparation?.status(),{timeout:10000}).toBe(200);
                    await preparation.finished();
                }
            } finally {page.off('response',observe);}
            await page.goto(origin+'/');
            await expect(entry).toHaveAttribute('href','/editor/StatsFixture/?project_id='+projectId);
        }else await middleClick(page,entry,destination,middleMode);
        await waitForDashboardPoll(page);
        await entry.click({position:{x:5,y:5}});
        await expect(page).toHaveURL(origin+'/editor/StatsFixture/?project_id='+projectId);
        await expect(page.locator('.v3-nav [data-v3-tab="editor"]')).toHaveAttribute('aria-current','page');
        member=await browser.newPage({viewport:{width:390,height:844}});
        await member.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
        await member.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
        await member.request.get(origin+'/__fixture_login?user=2',{maxRedirects:0});await member.goto(origin+'/');
        const memberCard=member.locator('.project-section[data-project-id="'+projectId+'"]');
        await expect(memberCard.locator('[data-project-meter="review"] .project-progress-text')).toHaveText('50%');
        await expect(memberCard.locator('[data-project-meter="tasks"] .project-progress-text')).toHaveText('33%');
        await expect(memberCard.locator('.v3-project-actions,[data-project-action]:not([data-project-action="editor"])')).toHaveCount(0);
        await expect(member.locator('.project-section[data-project-id="'+longProject.id+'"]')).toHaveCount(0);
        await expect(member.locator('[data-project-filter-count="all"]')).not.toHaveText('0');
        await member.locator('[data-project-layout="grid"]:visible').click();await expect(member.locator('#projects-container')).toHaveAttribute('data-layout','grid');
        expect(await memberCard.locator('.project-bar').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        await memberCard.locator('a[data-card-entry]').click({position:{x:5,y:5}});
        await expect(member).toHaveURL(origin+'/editor/StatsFixture/?project_id='+projectId);
        await member.waitForFunction(()=>document.documentElement.dataset.editorReady==='true');
        await projectTab(member,'tasks');
        await expect(member).toHaveURL(origin+'/editor/StatsFixture/?project_id='+projectId+'#tab=tasks');
        expect(errors).toEqual([]);
    } finally {
        await member?.close();await page.goto(origin+'/');
        if(projectId) await page.evaluate(async({projectId,tasks})=>{
            for(const id of tasks){const path='/api/v1/projects/'+projectId+'/tasks/'+id,latest=await scriptNekoApi.request(path);await scriptNekoApi.request(path,{method:'DELETE',json:{expected_revision:latest.task.revision,operation_id:scriptNekoApi.operationId()}});}
            await scriptNekoApi.request('/api/v1/projects/'+projectId+'/members/2',{method:'DELETE',responseType:'empty'});
        },{projectId,tasks});
        if(longProject) await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',json:{delete_folder:true},responseType:'empty'}),longProject.id);
    }
});
