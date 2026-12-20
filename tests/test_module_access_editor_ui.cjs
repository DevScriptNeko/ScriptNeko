'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20418';
const codes=['dialogues','tasks','translation','characters','glossary','statistics','graphics','movies','chat','ai_chat','notes'];
const all=()=>Object.fromEntries(codes.map(code=>[code,true]));
async function start(page){
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.context().route(/\/(local-devices|local-overlay-windows|tunnel)(\/|$)/,route=>route.abort());
    await page.goto(origin+'/__fixture_login?user=1');await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    const config=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent));return {id:config.PROJECT_ID,errors};
}
async function policy(page,id,modules){
    return page.evaluate(async({id,modules})=>{const path='/api/v1/settings/module-access/projects/'+id,before=await scriptNekoApi.request(path);return scriptNekoApi.request(path,{method:'PATCH',json:{operation_id:scriptNekoApi.operationId(),revision:before.revision,modules}});},{id,modules});
}
test('tasks-only access opens the task module without fetching dialogue, glossary, chat, avatar, or note data',async({page})=>{
    const {id,errors}=await start(page);await policy(page,id,Object.fromEntries(codes.map(code=>[code,code==='tasks'])));
    const reads=[];page.on('request',request=>{const url=new URL(request.url());if(url.pathname.startsWith('/api/v1/')&&!request.headers()['x-scriptneko-test-observation'])reads.push(url.pathname);});
    try{
        await page.goto(origin+'/editor/Fixture/?project_id='+id+'#tab=editor');await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','tasks');await expect(page.locator('#tasks-search')).toBeVisible();
        const config=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent));expect(config.MODULE_ACCESS.dialogues).toBe(false);
        expect(new URLSearchParams(new URL(page.url()).hash.slice(1)).get('tab')).toBe('tasks');
        await page.evaluate(()=>{ScriptNekoEditor.actions.openFile('dialogue.json');ScriptNekoEditor.actions.openGlossary();ScriptNekoEditor.actions.openChat();ScriptNekoEditor.actions.toggleStickyNotes();});
        expect(reads.filter(path=>/\/(files|documents|hook-index|groups|glossary|characters|info)(\/|$)/.test(path)||/\/chat\//.test(path))).toEqual([]);
        await expect(page.locator('#chat-toggle')).toBeHidden();await expect(page.locator('#sticky-notes-panel')).toBeHidden();expect(errors).toEqual([]);
    }finally{await policy(page,id,all());}
});
test('disabled task and glossary deep links fall back to an available module',async({page})=>{
    const {id,errors}=await start(page);await policy(page,id,{...all(),tasks:false,glossary:false,translation:false});
    try{
        await page.goto(origin+'/editor/Fixture/?project_id='+id+'&task=999#tab=tasks&task=999');await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');expect(new URL(page.url()).searchParams.has('task')).toBe(false);
        await expect(page.locator('#v2-tab-glossary')).toBeHidden();await expect(page.locator('#v2-tab-ai')).toBeHidden();await expect(page.locator('.sn-editor-task')).toBeHidden();
        await page.evaluate(()=>document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'glossary'}})));await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');expect(errors).toEqual([]);
    }finally{await policy(page,id,all());}
});
test('a module change pauses the current editor without navigating or replacing the open translation',async({page})=>{
    const {id,errors}=await start(page);
    const field=page.locator('#tgt-ta');await expect(field).toBeVisible();const text='Unsent local module access draft';await field.fill(text);
    await page.evaluate(id=>window.dispatchEvent(new CustomEvent('module-access:changed',{detail:{kind:'project',subject_id:id}})),id);
    await expect(page.locator('#module-access-reload-notice')).toBeVisible();await expect(field).toHaveValue(text);await expect(page.locator('main.v3-main')).toHaveAttribute('inert','');
    await page.evaluate(()=>ScriptNekoEditor.actions.nextDialogue());await expect(field).toHaveValue(text);expect(errors).toEqual([]);
});
