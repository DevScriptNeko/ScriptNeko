'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20379';
const reply=page=>page.locator('#tasks-comment-input');
const send=page=>page.locator('#tasks-detail-view .comment-form .btn-editor-primary');
async function start(page){
    await page.setViewportSize({width:1280,height:900});
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_batch',{method:'POST',json:{}}));
    await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    const ids=[];
    for(const title of ['Reply draft A','Reply draft B']){
        const created=await page.evaluate(title=>scriptNekoTestHTTP.request('/tasks','POST',{
            command_version:2,title,body:'Reply draft regression fixture',operation_id:scriptNekoApi.operationId()
        }),title);
        expect(created.success).toBe(true);ids.push(created.task_id);
    }
    await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
    return ids;
}
async function open(page,title){
    await page.locator('#tasks-list-body .task-card').filter({hasText:title}).locator('.sn-task-title-button').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);await expect(reply(page)).toBeVisible();
}
async function leave(page){
    await page.locator('[onclick="ScriptNekoEditor.actions.closeTaskDetail()"]').click();
    await expect(page.locator('#tasks-list-view')).toBeVisible();
}

test('reply drafts stay with their task through list navigation and clear only after a confirmed send',async({page})=>{
    await start(page);
    await open(page,'Reply draft A');await reply(page).fill('  Unsent A with spaces  ');await leave(page);
    await open(page,'Reply draft B');await expect(reply(page)).toHaveValue('');await reply(page).fill('Unsent B');await leave(page);
    await open(page,'Reply draft A');await expect(reply(page)).toHaveValue('  Unsent A with spaces  ');
    await send(page).click();await expect(reply(page)).toHaveValue('');await leave(page);
    await open(page,'Reply draft B');await expect(reply(page)).toHaveValue('Unsent B');await leave(page);
    await open(page,'Reply draft A');await expect(reply(page)).toHaveValue('');
    await reply(page).fill('Controller-only draft');await leave(page);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.locator('.v3-nav [data-v3-tab="tasks"]').click();
    await open(page,'Reply draft A');await expect(reply(page)).toHaveValue('');
});

test('a late reply ACK preserves newer typing including the same text after navigation to another task',async({page})=>{
    const [id]=await start(page);let release,held=false;
    await page.route('**/tasks/'+id+'/comments',async route=>{
        if(route.request().method()!=='POST')return route.fallback();
        const response=await route.fetch();expect(response.status()).toBe(200);held=true;
        await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try{
        await open(page,'Reply draft A');await reply(page).fill('Accepted original');await send(page).click();
        await expect.poll(()=>held).toBe(true);await leave(page);
        await open(page,'Reply draft B');await reply(page).fill('Separate B draft');await leave(page);
        await open(page,'Reply draft A');await expect(reply(page)).toHaveValue('Accepted original');
        await reply(page).fill('Newer edit');await reply(page).fill('Accepted original');
        release();await expect(send(page)).toBeEnabled();await expect(reply(page)).toHaveValue('Accepted original');
        await expect(page.locator('#tasks-comments-list .comment-card')).toHaveCount(1);
        await leave(page);await open(page,'Reply draft B');await expect(reply(page)).toHaveValue('Separate B draft');
        await leave(page);await open(page,'Reply draft A');await expect(reply(page)).toHaveValue('Accepted original');
    }finally{release?.();await page.unrouteAll({behavior:'wait'});}
});

test('an accepted reply clears its old task draft while another task draft stays intact',async({page})=>{
    const [id]=await start(page);let release,held=false;
    await page.route('**/tasks/'+id+'/comments',async route=>{
        if(route.request().method()!=='POST')return route.fallback();
        const response=await route.fetch();expect(response.status()).toBe(200);held=true;
        await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try{
        await open(page,'Reply draft A');await reply(page).fill('Accepted original');await send(page).click();
        await expect.poll(()=>held).toBe(true);await leave(page);
        await open(page,'Reply draft B');await reply(page).fill('Separate B draft');release();
        await expect.poll(()=>page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id+'/comments?limit=20&offset=last').then(result=>result.comments.length),id)).toBe(1);
        await page.unrouteAll({behavior:'wait'});
        await expect(reply(page)).toHaveValue('Separate B draft');await leave(page);
        await open(page,'Reply draft A');await expect(reply(page)).toHaveValue('');
        await leave(page);await open(page,'Reply draft B');await expect(reply(page)).toHaveValue('Separate B draft');
    }finally{release?.();await page.unrouteAll({behavior:'wait'});}
});
