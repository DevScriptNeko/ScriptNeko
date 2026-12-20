'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;

async function start(page){
    await page.setViewportSize({width:1280,height:900});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await handleDialogs(page,dialog=>dialog.accept());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_batch',{method:'POST',json:{}}));
    await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await chooseFile(page,'a.json');await expect(page.locator('#tgt-ta')).toBeVisible();
    await expect.poll(()=>page.evaluate(()=>scriptNekoTransportProbe.socket()?.connected)).toBe(true);
    return page.evaluate(()=>scriptNekoTestHTTP.current());
}
async function create(page,entry,title){
    const result=await page.evaluate(({entry,title})=>scriptNekoTestHTTP.request('/tasks','POST',{
        command_version:2,title,body:'Original content retained',document_id:entry.document_id,entry_id:entry.id,
        operation_id:scriptNekoApi.operationId()}),{entry,title});
    expect(result.success).toBe(true);return result.task_id;
}
async function event(page,name,id){await page.evaluate(({name,id})=>scriptNekoTransportProbe.inject(name,{task_id:id,project_id:scriptNekoTestHTTP.config().PROJECT_ID}),{name,id});}
async function returnToEntry(page,entry){await projectTab(page,'editor');await page.evaluate(entry=>ScriptNekoEditor.actions.navigateToEntry(entry.file_key,entry.id),entry);}

test('dialogue-created tasks remain marked after resolution and disappear after deletion',async({page})=>{
    const entry=await start(page);await expect(page.locator('#entry-tasks')).toBeHidden();
    await page.locator('[onclick="ScriptNekoEditor.actions.openTaskFromEntry()"]').click();
    await page.locator('#tasks-new-title').fill('Review this dialogue');await page.locator('#tasks-new-body').fill('Original content retained');
    await page.locator('#tasks-new-view .btn-editor-primary').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('Review this dialogue');
    await returnToEntry(page,entry);await expect(page.locator('#entry-tasks-count')).toHaveText('1');
    await page.locator('#entry-tasks summary').click();await expect(page.locator('#entry-tasks-list button')).toHaveCount(1);
    await page.locator('#entry-tasks-list button').click();await expect(page.locator('#tasks-detail-title')).toHaveText('Review this dialogue');
    await expect(page.locator('#tasks-detail-body')).toContainText('Original content retained');
    await page.locator('#tasks-detail-status').selectOption('resolved');
    await returnToEntry(page,entry);await expect(page.locator('#entry-tasks-count')).toHaveText('1');
    await page.locator('#entry-tasks summary').click();await expect(page.locator('#entry-tasks-list .task-status-badge')).toHaveClass(/resolved/);
    await page.locator('#entry-tasks-list button').click();await expect(page.locator('#tasks-detail-title')).toHaveText('Review this dialogue');await page.locator('#tasks-detail-delete-btn').click();
    await expect(page.locator('#tasks-list-view')).toBeVisible();await returnToEntry(page,entry);await expect(page.locator('#entry-tasks')).toBeHidden();
});

test('dialogue task count is independent of the global page and paginates five records',async({page})=>{
    const entry=await start(page);
    const ids=[];for(let index=0;index<7;index++)ids.push(await create(page,entry,'Linked '+index));
    await event(page,'task_created',ids.at(-1));await expect(page.locator('#entry-tasks-count')).toHaveText('7');
    await page.locator('#entry-tasks summary').click();await expect(page.locator('#entry-tasks-list button')).toHaveCount(5);
    await expect(page.locator('#entry-tasks-pages')).toContainText('1–5 / 7');
    await page.locator('#entry-tasks-pages button').last().click();await expect(page.locator('#entry-tasks-list button')).toHaveCount(2);
    await expect(page.locator('#entry-tasks-pages')).toContainText('6–7 / 7');
    await page.keyboard.press('Escape');await expect(page.locator('#entry-tasks')).not.toHaveAttribute('open','');
    await page.locator('#btn-next').click();await expect(page.locator('#entry-tasks')).toBeHidden();
    await page.locator('#btn-prev').click();await expect(page.locator('#entry-tasks-count')).toHaveText('7');
});

test('late linked-task reads and suspended events cannot mark a replacement dialogue',async({page})=>{
    const entry=await start(page),id=await create(page,entry,'Only the first dialogue');
    const projectId=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
    const pattern=url=>url.pathname==='/api/v1/projects/'+projectId+'/tasks'&&url.searchParams.get('entry_id')===String(entry.id);
    let release,request,response,pending;
    const hold=new Promise(resolve=>release=resolve);
    const handler=route=>{
        request=route.request();
        pending=(async()=>{
            response=await route.fetch();
            await hold;
            await route.fulfill({response});
        })();
        return pending;
    };
    await page.route(pattern,handler,{times:1});
    try{
        await event(page,'task_created',id);
        await expect.poll(()=>response?.status()).toBe(200);
        expect((await response.json()).tasks.map(task=>task.id)).toContain(id);
        await page.locator('#btn-next').click();await expect(page.locator('#entry-tasks')).toBeHidden();
    }finally{
        release();
        await page.unroute(pattern,handler);
        await pending;
    }
    // Let the browser receive the actual late payload before suspending the page.
    const delivered=await request.response();
    expect(delivered?.status()).toBe(200);
    expect(await delivered.finished()).toBeNull();
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await expect(page.locator('#entry-tasks')).toBeHidden();
    await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
    await event(page,'task_created',id);
    await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
    await page.locator('#btn-prev').click();await expect(page.locator('#entry-tasks-count')).toHaveText('1');
});

test('failed linked-task reads show uncertainty and retry recovers the original task',async({page})=>{
    const entry=await start(page);let failing=true;
    await page.route('**/tasks?*',route=>new URL(route.request().url()).searchParams.get('entry_id')===String(entry.id)&&failing?
        route.fulfill({status:503,json:{success:false,code:'temporarily_unavailable',error:'Synthetic read failure'}}):route.continue());
    const id=await create(page,entry,'Recovered linked task');await event(page,'task_created',id);
    await expect(page.locator('#entry-tasks-count')).toHaveText('?');await page.locator('#entry-tasks summary').click();
    await expect(page.locator('#entry-tasks-status')).toContainText('Could not load linked tasks');
    failing=false;await page.locator('#entry-tasks-pages button').click();await expect(page.locator('#entry-tasks-count')).toHaveText('1');
    await expect(page.locator('#entry-tasks-list button')).toContainText('Recovered linked task');
});

for(const theme of ['light','dark'])test('linked task menu fits desktop and mobile in '+theme,async({page})=>{
    const entry=await start(page),id=await create(page,entry,'Long linked task title that remains compact and readable');await event(page,'task_created',id);
    await expect(page.locator('#entry-tasks-count')).toHaveText('1');
    await page.evaluate(theme=>document.documentElement.setAttribute('data-theme',theme),theme);
    for(const viewport of [{width:1280,height:720},{width:390,height:844},{width:320,height:720}]){
        await page.setViewportSize(viewport);await page.locator('#entry-tasks summary').click();
        const geometry=await page.locator('#entry-tasks-panel').evaluate(node=>{const rect=node.getBoundingClientRect();return {left:rect.left,right:rect.right,width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth};});
        expect(geometry.left).toBeGreaterThanOrEqual(0);expect(geometry.right).toBeLessThanOrEqual(geometry.width);expect(geometry.overflow).toBe(false);
        const content=await page.locator('#entry-tasks-list').evaluate(node=>{const badge=node.querySelector('.task-status-badge').getBoundingClientRect(),row=node.querySelector('button').getBoundingClientRect();return {overflow:node.scrollWidth>node.clientWidth,badgeRight:badge.right,rowRight:row.right};});
        expect(content.overflow).toBe(false);expect(content.badgeRight).toBeLessThan(content.rowRight);
        await page.screenshot({path:'.artifacts/dialogue-linked-tasks/'+theme+'-'+viewport.width+'.png'});await page.keyboard.press('Escape');
    }
});
