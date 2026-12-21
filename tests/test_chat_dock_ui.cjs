'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
async function start(page){
    await page.context().route('**/*',r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>scriptNekoApi.result('/__fixture_relay',{method:'POST',json:{}}));
    await page.goto(origin+'/editor/RelayFixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));await page.setViewportSize({width:1440,height:900});
}
async function group(page,name){
    const result=await page.evaluate(name=>scriptNekoTestHTTP.request('/chat/groups','POST',{name,member_ids:[],operation_id:scriptNekoApi.operationId()}),name);
    expect(result.success).toBe(true);return result.group_id;
}
const windowFor=(page,kind,id)=>page.locator(`.sn-chat-window[data-chat-key="${kind}:${id}"]`);
async function openGroup(page,id,name){await page.evaluate(({id,name})=>ScriptNekoEditor.actions.selectChatGroup(id,name),{id,name});const win=windowFor(page,'group',id);await expect(win.locator('.chatw-send')).toBeEnabled();return win;}

test('chat and comments open the exact dotted key, never its integer prefix',async({page})=>{
    await page.context().route('**/*',r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>scriptNekoTestDOM.selectIndex(1));
    const key=()=>page.evaluate(async()=>(await scriptNekoTestHTTP.current())?.unit_id);
    await expect.poll(key).toBe('54.661');
    const name='Reference check '+Date.now();
    const win=await openGroup(page,await group(page,name),name);
    await win.locator('textarea').fill('Missing #1.09, then #54.660. Ignore #2words.');
    await win.locator('.chatw-send').click();
    const links=win.locator('.chat-messages [data-dialogue-ref]');
    await expect(links).toHaveText(['#1.09','#54.660']);
    await links.first().click();
    expect(await key()).toBe('54.661');
    await links.last().click();
    await expect.poll(key).toBe('54.660');
    await win.locator('[data-chat-action="close"]').click();
    await page.locator('#v2-tab-comments').click();
    await page.locator('#comment-input').fill('Read #54.661. Keep #2 for the second row.');
    await page.evaluate(()=>ScriptNekoEditor.actions.postComment());
    const comment=page.locator('#comments-list .comment-body').filter({hasText:'Read #54.661.'}).last();
    await expect(comment.locator('[data-dialogue-ref]')).toHaveText(['#54.661','#2']);
    await comment.locator('[data-dialogue-ref="54.661"]').press('Enter');
    await expect.poll(key).toBe('54.661');
});

test('independent dock windows retain drafts, real sends and workspace interaction',async({page},info)=>{
    await start(page);const errors=[];page.on('pageerror',error=>errors.push(error.message));
    const a=await group(page,'Dock A'),b=await group(page,'Dock B'),c=await group(page,'Dock C');
    const winA=await openGroup(page,a,'Dock A');await winA.locator('textarea').fill('Draft A');
    const winB=await openGroup(page,b,'Dock B');await winB.locator('textarea').fill('Message B <img>');
    const winC=await openGroup(page,c,'Dock C');
    await expect(page.locator('.sn-chat-window:visible')).toHaveCount(3);
    await winB.locator('.chatw-send').click();await expect(winB.locator('.chat-messages')).toContainText('Message B <img>');
    await expect(winA.locator('textarea')).toHaveValue('Draft A');await expect(winC.locator('.chat-messages')).not.toContainText('Message B');
    await expect(winB.locator('.chat-messages img')).toHaveCount(0);
    await projectTab(page,'tasks');await expect(winA).toBeVisible();await expect(winB).toBeVisible();
    await winC.locator('[data-chat-action="minimize"]').click();await expect(winC).toBeHidden();
    await page.locator(`.sn-chat-switcher-item[data-chat-key="group:${c}"]`).click();await expect(winC).toBeVisible();
    await winB.locator('[data-chat-action="close"]').click();await expect(winB).toHaveCount(0);await expect(winA.locator('textarea')).toHaveValue('Draft A');
    await page.screenshot({path:info.outputPath('desktop-dock.png'),animations:'disabled'});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);expect(errors).toEqual([]);
    await winA.locator('textarea').focus();await page.keyboard.press('Escape');await expect(winA).toHaveCount(0);await expect(winC).toBeVisible();
});

test('refreshing contacts during a press keeps the intended conversation clickable',async({page})=>{
    await start(page);
    await page.setViewportSize({width:390,height:844});
    const id=await group(page,'Refresh during press');
    await page.evaluate(()=>ScriptNekoEditor.actions.openChat());
    const contact=page.locator(`#chat-contact-group-${id}`);
    await expect(contact).toBeVisible();
    await contact.hover();
    await page.mouse.down();
    try {
        await page.evaluate(id=>scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`,'POST',{
            body:'Message during press',operation_id:scriptNekoApi.operationId()
        }),id);
        await page.evaluate(()=>ScriptNekoEditor.actions.openChat());
        await expect(contact).toContainText('Message during press');
    } finally { await page.mouse.up(); }
    await expect(windowFor(page,'group',id).locator('.sn-chat-window-name')).toHaveText('Refresh during press');
});

test('contacts show bounded one-line latest previews and own group sends never become unread',async({page})=>{
    await start(page);const id=await group(page,'Preview group'),win=await openGroup(page,id,'Preview group');
    const body='Latest preview <img src=x> '+ 'Long snippet '.repeat(30);
    await win.locator('textarea').fill(body);await win.locator('.chatw-send').click();
    await expect(win.locator('.chat-messages')).toContainText(body);
    await win.locator('[data-chat-action="minimize"]').click();
    await page.evaluate(()=>ScriptNekoEditor.actions.openChat());
    const preview=page.locator(`#chat-contact-group-${id} .sn-chat-last-message`);
    await expect(preview).toContainText('You: Latest preview <img src=x>');
    expect((await preview.textContent()).length).toBeLessThanOrEqual(165);
    expect(await preview.evaluate(node=>getComputedStyle(node).textOverflow)).toBe('ellipsis');
    await expect(page.locator(`#chat-contact-group-${id} .chat-user-unread`)).toHaveCount(0);
    await expect(page.locator('#chat-badge')).toBeHidden();
    await expect(page.locator('#chat-users img')).toHaveCount(0);
    for(const width of [1440,390,320]){
        await page.setViewportSize({width,height:844});
        expect(await page.locator('#chat-widget').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
    }
});

test('message tones use a real gesture, shared toggle and never play own, repeated or reconnect history',async({browser})=>{
    const admin=await browser.newPage(),member=await browser.newPage();
    try{
        await admin.addInitScript(()=>{
            const NativeAudioContext=AudioContext;
            window.chatToneProbe={starts:0,contexts:[]};
            window.AudioContext=class extends NativeAudioContext{
                constructor(...args){super(...args);window.chatToneProbe.contexts.push(this);}
                createOscillator(){const oscillator=super.createOscillator(),start=oscillator.start.bind(oscillator);oscillator.start=(...args)=>{window.chatToneProbe.starts++;return start(...args);};return oscillator;}
            };
        });
        await start(admin);
        const created=await admin.evaluate(()=>scriptNekoTestHTTP.request('/chat/groups','POST',{name:'Sound group',member_ids:[2],operation_id:scriptNekoApi.operationId()}));
        const id=created.group_id;
        await member.context().route('**/*',r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
        await member.goto(origin+'/__fixture_relay_login');await member.evaluate(()=>scriptNekoTestDOM.ready());
        await member.evaluate(()=>I18N.setLang('en'));
        await admin.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
        await member.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
        const mine=await openGroup(admin,id,'Sound group'),theirs=await openGroup(member,id,'Sound group');
        const toggle=mine.locator('[data-chat-action="sound"]');
        // Loading history/creating windows is not a browser gesture and produces no tone.
        expect(await admin.evaluate(()=>chatToneProbe.starts)).toBe(0);
        await toggle.click();await expect(toggle).toHaveAttribute('aria-pressed','false');
        await toggle.click();await expect(toggle).toHaveAttribute('aria-pressed','true');
        await expect.poll(()=>admin.evaluate(()=>chatToneProbe.contexts.some(context=>context.state==='running'))).toBe(true);
        await mine.locator('textarea').fill('My own message');await mine.locator('.chatw-send').click();
        await expect(mine.locator('.chat-messages')).toContainText('My own message');
        expect(await admin.evaluate(()=>chatToneProbe.starts)).toBe(0);
        await mine.locator('[data-chat-action="minimize"]').click();
        await theirs.locator('textarea').fill('One genuine incoming tone');await theirs.locator('.chatw-send').click();
        await expect.poll(()=>admin.evaluate(()=>chatToneProbe.starts)).toBe(1);
        const result=await member.evaluate(id=>scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`),id),row=result.messages.at(-1);
        await admin.evaluate(({id,row})=>scriptNekoTransportProbe.inject('chat_group_message',{project_id:scriptNekoTestHTTP.config().PROJECT_ID,group_id:id,message:row}),{id,row});
        expect(await admin.evaluate(()=>chatToneProbe.starts)).toBe(1);
        await admin.locator(`.sn-chat-switcher-item[data-chat-key="group:${id}"]`).click();
        await toggle.click();await expect(toggle).toHaveAttribute('aria-pressed','false');
        await theirs.locator('textarea').fill('Muted incoming');await theirs.locator('.chatw-send').click();
        await expect(mine.locator('.chat-messages')).toContainText('Muted incoming');
        expect(await admin.evaluate(()=>chatToneProbe.starts)).toBe(1);
        await admin.reload();await admin.evaluate(()=>scriptNekoTestDOM.ready());
        await admin.evaluate(()=>ScriptNekoEditor.actions.openChat());
        await expect(admin.locator('#chat-widget [data-chat-action="sound"]')).toHaveAttribute('aria-pressed','false');
        expect(await admin.evaluate(()=>chatToneProbe.starts)).toBe(0);
        await openGroup(admin,id,'Sound group');
        await expect(admin.locator(`.sn-chat-window[data-chat-key="group:${id}"] [data-chat-action="sound"]`)).toHaveAttribute('aria-pressed','false');
        expect(await admin.evaluate(()=>chatToneProbe.starts)).toBe(0);
    }finally{await admin.context().close();await member.context().close();}
});

test('mobile shows one conversation, switches retained drafts and never overflows',async({page},info)=>{
    await start(page);const a=await group(page,'Mobile A'),b=await group(page,'Mobile B');
    const winA=await openGroup(page,a,'Mobile A');await winA.locator('textarea').fill('Retained mobile draft');
    const winB=await openGroup(page,b,'Mobile B');
    for(const width of [390,320])for(const theme of ['light','dark']){
        await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await expect(page.locator('.sn-chat-window:visible')).toHaveCount(1);
        await expect(winB).toBeVisible();
        expect(await winB.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath(`mobile-${width}-${theme}.png`),animations:'disabled'});
    }
    await page.locator(`.sn-chat-switcher-item[data-chat-key="group:${a}"]`).click();await expect(winA).toBeVisible();await expect(winB).toBeHidden();
    await expect(winA.locator('textarea')).toHaveValue('Retained mobile draft');
    await page.setViewportSize({width:390,height:300});
    const switcher=page.locator('.sn-chat-switcher-item');
    expect(await switcher.first().evaluate(node=>node.getBoundingClientRect().top)).toBeGreaterThanOrEqual(0);
    expect(await winA.evaluate(node=>node.getBoundingClientRect().bottom)).toBeLessThanOrEqual(300);
    await page.screenshot({path:info.outputPath('mobile-keyboard-height.png'),animations:'disabled'});
    await winA.locator('[data-chat-action="contacts"]').click();await expect(page.locator('#chat-widget')).toBeVisible();await expect(winA).toBeHidden();
    await page.locator(`#chat-contact-group-${b}`).click();await expect(winB).toBeVisible();await expect(page.locator('#chat-widget')).toBeHidden();
});

test('lost receipt retries the same command independently from another window',async({page})=>{
    await start(page);const a=await group(page,'Retry A'),b=await group(page,'Retry B');
    const winA=await openGroup(page,a,'Retry A'),winB=await openGroup(page,b,'Retry B'),bodies=[];
    await page.route(`**/chat/groups/${a}/messages`,async route=>{
        if(route.request().method()!=='POST')return route.fallback();
        bodies.push(route.request().postDataJSON());const response=await route.fetch();expect(response.status()).toBe(200);
        if(bodies.length===1)return route.abort();return route.fulfill({response});
    });
    await winA.locator('textarea').fill('Exactly once A');await winA.locator('.chatw-send').click();
    await expect(winA.locator('textarea')).toHaveJSProperty('readOnly',true);
    await expect(winA.locator('.chatw-send')).toHaveAttribute('title','Retry the same message');
    await winB.locator('textarea').fill('Independent B');await winB.locator('.chatw-send').click();await expect(winB.locator('.chat-messages')).toContainText('Independent B');
    await winA.locator('.chatw-send').click();await expect(winA.locator('textarea')).toHaveValue('');
    expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
    const result=await page.evaluate(id=>scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`),a);expect(result.messages.filter(row=>row.body==='Exactly once A')).toHaveLength(1);
});

test('group manage forms save and close the removed conversation only',async({page})=>{
    await start(page);const a=await group(page,'Managed A'),b=await group(page,'Retained B');
    const winA=await openGroup(page,a,'Managed A'),winB=await openGroup(page,b,'Retained B');
    await winA.locator('[data-chat-action="manage"]').click();await expect(page.locator('#managegroup-name')).toHaveValue('Managed A');
    await page.locator('#managegroup-name').fill('Managed A edited');await page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]').click();
    await expect(page.locator('#chat-users')).toContainText('Managed A edited');
    await expect(winA.locator('.sn-chat-window-name')).toHaveText('Managed A edited');
    await winA.locator('[data-chat-action="manage"]').click();await page.locator('#managegroup-delete-btn').click();
    await page.locator('.sn-confirm-dialog .sn-dialog-actions button:last-child').click();
    await expect(winA).toHaveCount(0);await expect(winB).toBeVisible();
});

test('real direct messages remain unread while minimized and mark only the restored conversation read',async({browser})=>{
    const admin=await browser.newPage(),member=await browser.newPage();
    try{
        await start(admin);
        await member.context().route('**/*',r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
        await member.goto(origin+'/__fixture_relay_login');await member.evaluate(()=>scriptNekoTestDOM.ready());
        await member.evaluate(()=>I18N.setLang('en'));await member.setViewportSize({width:1280,height:900});
        await admin.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
        await member.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
        await admin.evaluate(()=>ScriptNekoEditor.actions.selectChatUser(2,'fixture-member'));
        await member.evaluate(()=>ScriptNekoEditor.actions.selectChatUser(1,'fixture-admin'));
        const outgoing=windowFor(admin,'user',2),incoming=windowFor(member,'user',1);
        await expect(outgoing.locator('.chatw-send')).toBeEnabled();await expect(incoming.locator('.chatw-send')).toBeEnabled();
        await incoming.locator('[data-chat-action="minimize"]').click();
        const reads=[];member.on('request',request=>{if(request.url().endsWith('/chat/users/1/read-state'))reads.push(request.postDataJSON());});
        await outgoing.locator('textarea').fill('Live direct A');await outgoing.locator('.chatw-send').click();
        await expect(incoming.locator('.chat-messages')).toContainText('Live direct A');
        await expect(member.locator('#chat-badge')).toHaveText('1');
        await outgoing.locator('textarea').fill('Live direct B');await outgoing.locator('.chatw-send').click();
        await expect(member.locator('#chat-badge')).toHaveText('2');expect(reads).toHaveLength(0);
        await member.locator('.sn-chat-switcher-item[data-chat-key="user:1"]').click();
        await expect(incoming).toBeVisible();await expect(incoming.locator('.chat-messages')).toContainText('Live direct B');
        await expect(member.locator('#chat-badge')).toBeHidden();expect(reads.length).toBeGreaterThan(0);
        const unread=await member.evaluate(()=>scriptNekoApi.result('/api/v1/chat/unread'));expect(unread.count).toBe(0);
        for(const barrier of ['dialog','aria-modal','inert']){
            reads.length=0;
            await member.evaluate(barrier=>{
                if(barrier==='inert'){document.querySelector('.sn-chat-window').inert=true;return;}
                const node=document.createElement(barrier==='dialog'?'dialog':'div');node.id='chat-test-barrier';
                document.body.append(node);
                if(barrier==='dialog')node.showModal();else {node.setAttribute('role','dialog');node.setAttribute('aria-modal','true');node.style.cssText='position:fixed;inset:0;z-index:9000;background:#222';}
            },barrier);
            await outgoing.locator('textarea').fill('Behind '+barrier);await outgoing.locator('.chatw-send').click();
            await expect(incoming.locator('.chat-messages')).toContainText('Behind '+barrier);await expect(member.locator('#chat-badge')).toHaveText('1');expect(reads).toHaveLength(0);
            await member.evaluate(barrier=>{if(barrier==='inert')document.querySelector('.sn-chat-window').inert=false;else document.getElementById('chat-test-barrier').remove();},barrier);
            await expect(member.locator('#chat-badge')).toBeHidden();expect(reads.length).toBeGreaterThan(0);
        }
        await incoming.locator('[data-chat-action="minimize"]').click();
        await outgoing.locator('textarea').fill('Contacts boundary race');await outgoing.locator('.chatw-send').click();
        await expect(member.locator('#chat-badge')).toHaveText('1');
        let held=false,release;
        await member.route('**/chat/contacts',async route=>{
            const response=await route.fetch();held=true;
            await new Promise(resolve=>release=resolve);await route.fulfill({response});
        },{times:1});
        try{
            await member.evaluate(()=>{void ScriptNekoEditor.actions.openChat();});
            await expect.poll(()=>held).toBe(true);
            await member.locator('.sn-chat-switcher-item[data-chat-key="user:1"]').click();
            await expect(member.locator('#chat-badge')).toBeHidden();
            release();
            await expect(member.locator('#chat-contact-user-1 .sn-chat-last-message')).toContainText('Contacts boundary race');
            await expect(member.locator('#chat-contact-user-1 .chat-user-unread')).toHaveCount(0);
        }finally{release?.();await member.unrouteAll({behavior:'wait'});}
    }finally{await admin.context().close();await member.context().close();}
});

test('mobile history loaded in a hidden conversation scrolls to its latest message on restore',async({page})=>{
    await start(page);const a=await group(page,'Late mobile A'),b=await group(page,'Late mobile B');
    await page.evaluate(async id=>{for(let index=0;index<30;index++)await scriptNekoTestHTTP.request(`/chat/groups/${id}/messages`,'POST',{body:'History row '+index,operation_id:scriptNekoApi.operationId()});},a);
    await page.setViewportSize({width:390,height:844});let held,release;
    await page.route(`**/chat/groups/${a}/messages`,async route=>{const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});},{times:1});
    await page.evaluate(id=>{void ScriptNekoEditor.actions.selectChatGroup(id,'Late mobile A');},a);await expect.poll(()=>held).toBe(true);
    await openGroup(page,b,'Late mobile B');release();const winA=windowFor(page,'group',a);
    await expect(winA.locator('.chatw-send')).toBeEnabled();await expect(winA).toBeHidden();
    await page.locator(`.sn-chat-switcher-item[data-chat-key="group:${a}"]`).click();await expect(winA).toBeVisible();
    expect(await winA.locator('.chat-messages').evaluate(node=>node.scrollHeight-node.scrollTop-node.clientHeight)).toBeLessThan(48);
    await expect(winA.locator('.chat-msg-body').last()).toHaveText('History row 29');
});

test('late history merges live events, ignores a closed window and BFCache preserves settled sends',async({page})=>{
    await start(page);const id=await group(page,'Held history');let release,held;
    await page.route(`**/chat/groups/${id}/messages`,async route=>{
        if(route.request().method()!=='GET')return route.fallback();
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    await page.evaluate(id=>{void ScriptNekoEditor.actions.selectChatGroup(id,'Held history');},id);
    const win=windowFor(page,'group',id);await expect.poll(()=>held).toBe(true);
    await win.locator('textarea').fill('Draft while history loads');
    await page.evaluate(id=>scriptNekoTransportProbe.inject('chat_group_message',{project_id:scriptNekoTestHTTP.config().PROJECT_ID,group_id:id,message:{id:99999,from_user_id:2,body:'Live while GET held',created_at:'2026-10-11 10:00:00'}}),id);
    release();await expect(win.locator('.chatw-send')).toBeEnabled();await expect(win.locator('.chat-messages')).toContainText('Live while GET held');
    await expect(win.locator('textarea')).toHaveValue('Draft while history loads');
    await page.unrouteAll({behavior:'wait'});
    await win.locator('[data-chat-action="close"]').click();
    let oldRelease,oldHeld;await page.route(`**/chat/groups/${id}/messages`,async route=>{
        if(route.request().method()!=='GET')return route.fallback();const response=await route.fetch(),data=await response.json();
        data.messages=[{id:99998,from_user_id:2,body:'Obsolete closed-window snapshot',created_at:'2026-10-11 10:00:00'}];
        oldHeld=true;await new Promise(resolve=>oldRelease=resolve);await route.fulfill({response,json:data});
    },{times:1});
    await page.evaluate(id=>{void ScriptNekoEditor.actions.selectChatGroup(id,'Held history');},id);await expect.poll(()=>oldHeld).toBe(true);
    await win.locator('[data-chat-action="close"]').click();await openGroup(page,id,'Held history');
    oldRelease();await page.unrouteAll({behavior:'wait'});
    await expect(win.locator('.chat-messages')).not.toContainText('Obsolete closed-window snapshot');
    let sendRelease,sendHeld;await page.route(`**/chat/groups/${id}/messages`,async route=>{
        if(route.request().method()!=='POST')return route.fallback();const response=await route.fetch();sendHeld=true;await new Promise(resolve=>sendRelease=resolve);await route.fulfill({response});
    },{times:1});
    await win.locator('textarea').fill('Settled during BFCache');await win.locator('.chatw-send').click();await expect.poll(()=>sendHeld).toBe(true);
    await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
    sendRelease();await expect.poll(()=>page.evaluate(()=>Object.keys(scriptNekoTestStorage.chat().records).length)).toBe(0);
    await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
    await expect(win.locator('.chatw-send')).toBeEnabled();await expect(win.locator('textarea')).toHaveValue('');
    await expect(win.locator('.chat-messages')).toContainText('Settled during BFCache');
});
