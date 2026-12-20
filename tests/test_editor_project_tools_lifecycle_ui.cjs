const {test,expect} = require('./editor_ui_transport.cjs');
const {projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
async function api(page,path,method='GET',json) {
    const result=await page.evaluate(({path,method,json})=> {
        const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        return scriptNekoApi.result(`/api/v1/projects/${config.PROJECT_ID}${path}`,{method,...(json ? {json} : {})});
    },{path,method,json});
    expect(result.success).toBe(true);return result;
}
async function start(page) {
    await page.setViewportSize({width:1280,height:900});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1' ? route.continue() : route.abort());
    await page.goto('http://127.0.0.1:20136/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());await chooseFile(page,'dialogue.json');await expect(page.locator('#tgt-ta')).toBeVisible();
    await expect.poll(()=>page.evaluate(()=>scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
}
async function settings(page) {
    await projectTab(page,'settings');await projectSettingsSection(page,'access');
    await expect(page.locator('#guest-edit-toggle')).toBeEnabled();await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
}
async function info(page) {
    await projectTab(page,'settings');await projectSettingsSection(page,'info');
    await expect(page.locator('#project-info-ta')).toBeEnabled();
}
async function transition(page,name) {await page.evaluate(name=>window.dispatchEvent(new PageTransitionEvent(name,{persisted:true})),name);}

test('resumed policy keeps an uncertain attempt and retries the exact desired state once',async({page})=>{
    await start(page);const state=await api(page,'/features');
    await api(page,'/features','PATCH',{revision:state.revision,allow_chat:true,allow_user_uploads:state.allow_user_uploads,stats_public:state.stats_public,allow_graphics:state.allow_graphics});
    await settings(page);const bodies=[];let release,held=false;
    await page.route('**/features',async route=>{
        if(route.request().method()!=='PATCH')return route.continue();
        bodies.push(route.request().postDataJSON());const response=await route.fetch();expect(response.status()).toBe(200);
        if(bodies.length!==1)return route.fulfill({response});
        held=true;await new Promise(resolve=>release=resolve);await route.abort();
    });
    try {
        await page.locator('#chat-enabled-toggle').uncheck();await expect.poll(()=>held).toBe(true);
        const saved=await api(page,'/features');
        await transition(page,'pagehide');await transition(page,'pageshow');release();
        await expect(page.locator('#project-features-status')).toContainText('Could not reach the server');
        await expect(page.locator('#chat-enabled-toggle')).toBeDisabled();expect(bodies).toHaveLength(1);
        await page.locator('#project-features-status button').first().click();
        await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();await expect(page.locator('#chat-enabled-toggle')).not.toBeChecked();
        expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);expect((await api(page,'/features')).revision).toBe(saved.revision);
    } finally {
        release?.();await page.unrouteAll({behavior:'wait'});
        const current=await api(page,'/features');
        await api(page,'/features','PATCH',{revision:current.revision,allow_chat:state.allow_chat,allow_user_uploads:state.allow_user_uploads,stats_public:state.stats_public,allow_graphics:state.allow_graphics});
    }
});

for(const newerDraft of [false,true]) test(`password receipt settled during suspension ${newerDraft ? 'preserves newer typing' : 'clears only its original form draft'} without a replay`,async({page})=>{
    await start(page);const state=await api(page,'/guest-access');
    await api(page,'/guest-access','PATCH',{revision:state.revision,allow_guest_edit:false,download_allow_user:true,download_allow_guest:false,password:''});
    await settings(page);let release,held=false,patches=0;
    await page.route('**/guest-access',async route=>{
        if(route.request().method()!=='PATCH')return route.continue();
        patches++;const response=await route.fetch();expect(response.status()).toBe(200);held=true;
        await new Promise(resolve=>release=resolve);await route.fulfill({response});
    });
    try {
        await page.locator('#guest-password-input').fill('Synthetic original password');
        await page.locator('[onclick="ScriptNekoEditor.actions.setGuestPassword()"] ').click();await expect.poll(()=>held).toBe(true);
        if(newerDraft)await page.locator('#guest-password-input').fill('Synthetic newer password');
        await transition(page,'pagehide');release();await page.unrouteAll({behavior:'wait'});
        await transition(page,'pageshow');await expect(page.locator('#guest-edit-toggle')).toBeEnabled();
        await expect(page.locator('#guest-password-input')).toHaveValue(newerDraft ? 'Synthetic newer password' : '');
        await expect(page.locator('#guest-password-status')).toHaveText(await page.evaluate(() => I18N.t('editor.guestPasswordProtected')));
        expect(patches).toBe(1);expect((await api(page,'/guest-access')).has_password).toBe(true);
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

test('resumed project info keeps its draft and original revision until the user resolves a conflict',async({page})=>{
    await start(page);await info(page);const original=await api(page,'/info');
    await page.locator('#project-info-ta').fill('My retained info draft');
    const remote=await api(page,'/info','PATCH',{revision:original.revision,info_text:'New canonical info from another editor'});
    await transition(page,'pagehide');await transition(page,'pageshow');
    await expect(page.locator('#project-info-ta')).toBeEnabled();await expect(page.locator('#project-info-ta')).toHaveValue('My retained info draft');
    const bodies=[];page.on('request',request=>{if(request.method()==='PATCH'&&request.url().endsWith('/info'))bodies.push(request.postDataJSON());});
    await page.locator('#settings-pane-info').getByRole('button',{name:'Save',exact:true}).click();
    await expect(page.locator('#project-info-status')).toContainText('Project info changed');
    expect(bodies).toEqual([{revision:original.revision,info_text:'My retained info draft'}]);
    await expect(page.locator('#project-info-ta')).toHaveValue('My retained info draft');expect((await api(page,'/info')).revision).toBe(remote.revision);
    await page.locator('#project-info-status button').click();await expect(page.locator('#project-info-ta')).toHaveValue(remote.info_text);
    await page.locator('#project-info-ta').fill('Explicitly reviewed merge');await page.locator('#settings-pane-info').getByRole('button',{name:'Save',exact:true}).click();
    await expect(page.locator('#sidebar-info-body')).toHaveText('Explicitly reviewed merge');
    expect(bodies[1]).toEqual({revision:remote.revision,info_text:'Explicitly reviewed merge'});
});

test('resumed activity rejects a delayed feed from the suspended view',async({page})=>{
    await start(page);let release,held=false;
    await page.route('**/activity?*',async route=>{
        held=true;await new Promise(resolve=>release=resolve);
        await route.fulfill({json:{success:true,total:1,edits:[{id:999999,kind:'comment',entry_id:1,file_key:'foreign.json',unit_id:'one',comment_text:'Stale suspended activity'}]}});
    },{times:1});
    try {
        await page.locator('#project-activity-btn').click();
        await expect.poll(()=>held).toBe(true);await transition(page,'pagehide');await transition(page,'pageshow');
        await expect(page.locator('#history-loading-indicator')).toBeHidden();
        const current=await page.locator('#history-edits-list').textContent();release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#history-edits-list')).toHaveText(current);await expect(page.locator('#history-panel')).toBeVisible();
        await expect(page.locator('#history-edits-list')).not.toContainText('Stale suspended activity');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});
