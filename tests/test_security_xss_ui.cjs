'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const attack=name=>`<img src=x onerror="window.__auditExecuted.push('${name}')">`;
async function start(page,user=1){
    await page.addInitScript(()=>{window.__auditExecuted=[];});
    await page.context().route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.goto(origin+'/__audit_login?user='+user);await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));
    const response=await page.request.get(origin+'/__audit_state');return response.json();
}
async function safe(page,region='body'){
    await page.waitForTimeout(100);
    expect(await page.evaluate(()=>window.__auditExecuted),'No attacker marker executes').toEqual([]);
    await expect(page.locator(region).locator('[onerror*="__auditExecuted"],[onload*="__auditExecuted"],a[href^="javascript:"],iframe[srcdoc]')).toHaveCount(0);
}
test('project metadata and JSON bootstrap remain text on real dashboard/editor pages',async({page})=>{
    await start(page);await expect(page.locator('.editor-project-name')).toHaveCount(0);
    expect(await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_NAME)).toContain(attack('project'));
    await safe(page);
    await page.goto(origin+'/');await expect(page.locator('[data-project-id]').first()).toBeVisible();
    await expect(page.locator('body')).toContainText('Project '+attack('project'));
    await safe(page);
});
test('source translation speaker tooltip personal notes comments and edit history cannot execute HTML',async({page})=>{
    const data=await start(page);
    await expect(page.locator('#src-ta')).toContainText(attack('source'));
    await expect(page.locator('#tgt-ta')).toHaveValue(data.target);
    await page.locator('#dlg-avatar').hover();await expect(page.locator('#dlg-character-tooltip')).toContainText(attack('description'));
    await page.evaluate(()=>ScriptNekoEditor.actions.toggleStickyNotes());await page.locator('#sticky-ta').fill('Notes #1 '+attack('private-notes'));
    await page.locator('#sticky-done').click();
    await page.locator('#v2-tab-comments').click();await expect(page.locator('#comments-list')).toContainText(attack('comment'));
    await page.locator('#v2-tab-history').click();
    await expect(page.locator('#history-list')).toContainText(attack('translation'));
    await page.evaluate(()=>ScriptNekoEditor.actions.toggleNotifDropdown());await expect(page.locator('#notif-list')).toContainText(attack('notification'));
    await expect(page.locator('#notif-list')).toContainText(attack('notification-sender'));
    await safe(page);
    for(const width of [1440,390]){await page.setViewportSize({width,height:900});await safe(page);}
});
test('glossary list inline detail and source tooltip keep every field escaped',async({page})=>{
    await start(page);await expect(page.locator('#src-ta .gls-hl')).toHaveCount(1);
    await page.locator('#src-ta .gls-hl').hover();await expect(page.locator('#gls-tooltip')).toContainText(attack('term-notes'));
    await page.locator('#v2-tab-glossary').click();
    await page.locator('[data-inline-glossary-id]').first().click();await expect(page.locator('#inline-glossary-detail')).toContainText(attack('term'));
    await safe(page);
    await projectTab(page,'glossary');await expect(page.locator('#glossary-list')).toContainText(attack('term'));
    await safe(page);
});
test('task root reply attachment filenames and reaction nicknames stay inert',async({page})=>{
    const data=await start(page);await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),data.task_id);
    await expect(page.locator('#tasks-detail-title')).toContainText(attack('task-title'));
    await expect(page.locator('#tasks-detail-body')).toContainText(attack('task-body'));
    await expect(page.locator('#tasks-comments-list')).toContainText(attack('reply'));
    await page.locator('#tasks-root-reactions [data-reaction-names]').click();await expect(page.locator('[data-reaction-users]:visible')).toContainText(attack('reaction'));
    const command={command_version:2,title:'Attachment '+attack('attachment-title'),body:'Body '+attack('attachment-body'),labels:['<svg/onload=__auditExecuted.push(1)>'],operation_id:crypto.randomUUID()};
    const uploaded=await page.evaluate(async({command,filename})=>{const form=new FormData();form.append('command',JSON.stringify(command));form.append('files',new File(['Opaque document'],filename,{type:'text/html'}));return scriptNekoTestHTTP.request('/tasks','POST',null,{body:form});},{command,filename:'File '+attack('filename')+'.zip'});
    expect(uploaded.success,JSON.stringify(uploaded)).toBe(true);await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),uploaded.task_id);
    await expect(page.locator('#tasks-root-attachments')).toContainText('File ');
    await safe(page);
    for(const width of [1440,390]){await page.setViewportSize({width,height:900});await safe(page);}
});
test('real chat group messages contact names and declarative locale loading are escaped',async({page})=>{
    await start(page);
    const group=await page.evaluate(name=>scriptNekoTestHTTP.request('/chat/groups','POST',{name,member_ids:[],operation_id:scriptNekoApi.operationId()}),'Chat '+attack('group'));
    expect(group.success).toBe(true);
    await page.evaluate(({id,name})=>ScriptNekoEditor.actions.selectChatGroup(id,name),{id:group.group_id,name:'Chat '+attack('group')});
    const win=page.locator(`.sn-chat-window[data-chat-key="group:${group.group_id}"]`);
    await expect(win.locator('.chatw-send')).toBeEnabled();await win.locator('textarea').fill(attack('chat-message'));await win.locator('.chatw-send').click();
    await expect(win.locator('.chat-messages')).toContainText(attack('chat-message'));await safe(page);
    await win.locator('[data-chat-action="manage"]').click();
    await expect(page.locator('#chatw-managegroup')).toBeVisible();await safe(page);
});
test('presence translated labels are inert alongside hostile user nicknames',async({page,browser})=>{
    await start(page);const member=await browser.newPage();
    try{
        await start(member,2);await page.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
        await member.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
        await expect(page.locator('#entry-editing-badge')).toBeVisible();
        await expect(page.locator('#entry-editing-badge')).toContainText(attack('locale-presence'));
        await safe(page);await safe(member);
    }finally{await member.context().close();}
});
test('real Engine.IO polling rejects foreign Origin and oversized message frames',async({page})=>{
    await start(page);
    const rejected=await page.request.get(origin+'/socket.io/?EIO=4&transport=polling',{headers:{Origin:'https://attacker.invalid'}});
    expect(rejected.status()).toBe(403);
    const handshake=await page.request.get(origin+'/socket.io/?EIO=4&transport=polling');expect(handshake.status()).toBe(200);
    const opened=JSON.parse((await handshake.text()).slice(1));expect(opened.maxPayload).toBe(64*1024);
    const oversized=await page.request.post(origin+'/socket.io/?EIO=4&transport=polling&sid='+opened.sid,{data:'4'+('x'.repeat(64*1024)),headers:{'Content-Type':'text/plain'},timeout:5000});
    expect(oversized.status()).toBe(413);
    for(const data of ['garbage','2','3','']){
        const fresh=await page.request.get(origin+'/socket.io/?EIO=4&transport=polling');const sid=JSON.parse((await fresh.text()).slice(1)).sid;
        const invalid=await page.request.post(origin+'/socket.io/?EIO=4&transport=polling&sid='+sid,{data,headers:{'Content-Type':'text/plain'},timeout:5000});expect(invalid.status()).toBe(400);
    }
});

test('supported polling transport preserves current join authority and callbacks',async({page})=>{
    const data=await start(page);
    const result=await page.evaluate(async project_id=>{
        const socket=io({autoConnect:false,transports:['polling']});
        try{
            await new Promise((resolve,reject)=>{socket.once('connect',resolve);socket.once('connect_error',reject);socket.connect();});
            const ack=await new Promise((resolve,reject)=>socket.timeout(5000).emit('presence.v1.join',{project_id},(error,value)=>error?reject(error):resolve(value)));
            return {transport:socket.io.engine.transport.name,success:ack.success};
        }finally{socket.disconnect();}
    },data.project_id);
    expect(result).toEqual({transport:'polling',success:true});
    const unsupported=await page.request.get(origin+'/socket.io/?EIO=4&transport=websocket');
    expect(unsupported.status()).toBe(400);await safe(page);
});
