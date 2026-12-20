'use strict';
const {languageControl}=require('./project_language_ui_helpers.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {test,expect,projectTab,projectSettingsSection,projectCharactersSection}=require('./editor_ui_public.cjs');
const {randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20244';
const configKeys=['templates','engine','source_locale','target_locale','prompt_mode','prompt','story_context','characters'];
const values=config=>Object.fromEntries(configKeys.map(key=>[key,config[key]]));
const sections={general:'#v3-settings-general',translation:'#v3-settings-translation',team:'#v3-config-members',access:'#settings-pane-access',tools:'#v3-settings-tools',info:'#settings-pane-info',transfer:'#settings-pane-transfer'};
async function start(page,user=1,folder=null){
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    if(folder) {
        await page.request.get(origin+'/__fixture_login?user='+user);
        await page.goto(origin+'/editor/'+encodeURIComponent(folder)+'/');
    } else await page.goto(origin+'/__fixture_login?user='+user);
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    const id=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
    return {id,errors};
}
async function request(page,id,path,method='GET',json=null){
    return page.evaluate(({id,path,method,json})=>scriptNekoApi.result('/api/v1/projects/'+id+path,{method,...(json===null?{}:{json})}),{id,path,method,json});
}
async function open(page){
    await projectTab(page,'settings');
    await expect(page.locator('#v3-config-reload')).toBeEnabled();
    await expect(page.locator('#v3-config-source')).not.toHaveValue('');
}
async function section(page,name){
    const tab=page.locator('[data-project-settings-tab="'+name+'"]');await projectSettingsSection(page,name);
    await expect(tab).toHaveAttribute('aria-selected','true');
    await expect(page.locator(sections[name])).toBeVisible();
    await expect(page.locator('#settings-modal [role="tab"][aria-selected="true"]')).toHaveCount(1);
    const panels=page.locator('#settings-modal [role="tabpanel"]:visible');
    // The graphics module panel is administrative; members retain General only.
    const graphicsPanels=name==='general'?await page.locator('#project-graphics-settings[role="tabpanel"]').count():0;
    await expect(panels).toHaveCount(1+graphicsPanels);
    for(const panel of await panels.all())await expect(panel).toHaveAttribute('aria-labelledby','project-settings-tab-'+name);
}
async function characters(page){await projectCharactersSection(page,'list');await expect(page.locator('#v3-characters-reload')).toBeEnabled();}
async function read(page,id){const result=await request(page,id,'/configuration');expect(result.id).toBe(id);expect(result.revision).toMatch(/^[a-f0-9]{64}$/);return result;}
async function restore(page,id,baseline){
    await page.unroute('**/api/v1/projects/*/configuration');
    const current=await read(page,id);const result=await request(page,id,'/configuration','PATCH',{...values(baseline),revision:current.revision});expect(result.id).toBe(id);expect(result.revision).toMatch(/^[a-f0-9]{64}$/);expect(values(result)).toEqual(values(baseline));
}
async function save(page,id){
    const response=page.waitForResponse(response=>response.url()===origin+'/api/v1/projects/'+id+'/configuration'&&response.request().method()==='PATCH');
    await page.locator(await page.locator('body').getAttribute('data-v3-tab')==='characters'?'#v3-characters-save':'#v3-config-save').click();return response;
}
async function prompt(page,text){await section(page,'translation');await page.locator('#v3-config-preset').selectOption('custom');await page.locator('#v3-config-prompt').fill(text);}
async function containment(page){
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    expect(await page.locator('#settings-modal').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
}

test('Settings layout has one section navigation and one active section in desktop light and dark',async({page},info)=>{
    await page.setViewportSize({width:1440,height:1000});const {id,errors}=await start(page);await open(page);
    const baseline=await read(page,id);await expect(page.locator('#settings-modal .settings-tabs')).toHaveCount(1);
    await expect(page.locator('#settings-modal')).toHaveAttribute('role','region');
    await expect(page.locator('#settings-modal')).toHaveAttribute('aria-label','Ustawienia');
    await expect(page.locator('#settings-modal .modal-hd')).toHaveCount(0);
    await expect(page.locator('#settings-modal .sn-settings-heading')).toHaveCount(0);
    await expect(page.locator('#settings-modal .sn-settings-tabs')).toBeVisible();
    await expect(page.locator('#project-settings-section-select')).toBeHidden();
    await expect(page.locator('[data-project-settings-tab]')).toHaveCount(Object.keys(sections).length);
    const duplicateIds=await page.locator('#settings-modal').evaluate(host=>{const ids=[...host.querySelectorAll('[id]')].map(node=>node.id);return ids.filter((id,index)=>ids.indexOf(id)!==index);});expect(duplicateIds).toEqual([]);
    for(const theme of ['light','dark']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        for(const name of Object.keys(sections)){
            await section(page,name);await containment(page);
            if(['general','translation','tools'].includes(name))await page.screenshot({path:info.outputPath('settings-desktop-'+name+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
        const general=page.locator('[data-project-settings-tab="general"]');await general.focus();await page.keyboard.press('Home');
        await expect(general).toBeFocused();await expect(page.locator('#v3-settings-general')).toBeVisible();
        await page.keyboard.press('ArrowRight');await expect(page.locator('[data-project-settings-tab="translation"]')).toBeFocused();await expect(page.locator('#v3-preview-sample')).toBeVisible();
        await page.keyboard.press('End');await expect(page.locator('#settings-pane-transfer')).toBeVisible();
        await page.keyboard.press('ArrowRight');await expect(page.locator('#v3-settings-general')).toBeVisible();
    }
    expect((await read(page,id)).revision).toBe(baseline.revision);expect(errors).toEqual([]);
});

test('Settings mobile chooser wraps content and preserves the active section',async({page,browserName},info)=>{
    // WebKit can take a minute for all four width/theme combinations,
    // including the section changes, return visits and full-page screenshots.
    if(browserName==='webkit')test.setTimeout(90000);
    await page.setViewportSize({width:390,height:844});const {errors}=await start(page);await open(page);
    for(const theme of ['light','dark']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        for(const width of [320,390]){
            await page.setViewportSize({width,height:844});
            const chooser=page.locator('#project-settings-section-select');await expect(chooser).toBeVisible();
            await expect(page.locator('#settings-modal .sn-settings-tabs')).toBeHidden();
            expect((await chooser.boundingBox()).height).toBeGreaterThanOrEqual(44);
            for(const name of Object.keys(sections)){await section(page,name);await containment(page);}
            await section(page,'translation');await expect(chooser).toHaveValue('translation');
            await expect(page.locator('#v3-preview-sample')).toBeVisible();
            await page.screenshot({path:info.outputPath('settings-mobile-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
            await projectTab(page,'editor');await projectTab(page,'settings');await expect(chooser).toHaveValue('translation');
            await expect(page.locator('[data-project-settings-tab="translation"]')).toHaveAttribute('aria-selected','true');
            await expect(page.locator('#v3-settings-translation')).toBeVisible();
        }
    }
    expect(errors).toEqual([]);
});

test('Settings sections retain the configuration draft and validate then save all fields with the original CAS revision',async({page})=>{
    const {id,errors}=await start(page);const baseline=await read(page,id);let writes=0;
    await page.route('**/api/v1/projects/*/configuration',route=>{if(route.request().method()==='PATCH')writes++;return route.continue();});
    try{
        await open(page);await prompt(page,'Settings section <literal> instructions & context');
        await characters(page);await page.locator('#v3-config-character-add').click();const row=page.locator('.v3-character-row').last();
        await row.locator('[data-character="name"]').fill('<Neko>');await row.locator('[data-character="gender"]').selectOption('F');await row.locator('[data-character="desc"]').fill('Literal <voice> & calm');
        await projectTab(page,'settings');for(const name of ['team','access','tools','info','translation','general'])await section(page,name);
        expect(writes).toBe(0);await expect(page.locator('#v3-config-prompt')).toHaveValue('Settings section <literal> instructions & context');
        await languageControl(page,'source').fill('??');await page.keyboard.press('Escape');
        await expect(page.locator('#v3-config-source')).toHaveValue(baseline.source_locale);expect(writes).toBe(0);
        await projectTab(page,'editor');await open(page);await characters(page);
        await expect(row.locator('[data-character="desc"]')).toHaveValue('Literal <voice> & calm');
        const response=await save(page,id);expect(response.status()).toBe(200);const command=response.request().postDataJSON(),saved=await response.json();
        expect(command.revision).toBe(baseline.revision);expect(saved.revision).not.toBe(baseline.revision);expect(saved.prompt).toBe('Settings section <literal> instructions & context');
        expect(saved.characters.at(-1)).toMatchObject({name:'<Neko>',gender:'F',desc:'Literal <voice> & calm',aliases:[],speakers:[],external_refs:[]});expect(saved.characters.at(-1).id).toMatch(/^[a-f0-9]{32}$/);expect(saved.glossary).toEqual(baseline.glossary);expect(writes).toBe(1);
        await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await open(page);await projectTab(page,'settings');await section(page,'translation');await expect(page.locator('#v3-config-prompt')).toHaveValue(saved.prompt);
        expect(errors).toEqual([]);
    }finally{await restore(page,id,baseline);}
});

test('Settings subnavigation retains an exact uncertain command and a newer draft through retry and conflict',async({page})=>{
    const {id}=await start(page),baseline=await read(page,id),commands=[];let committed;
    try{
        await open(page);await prompt(page,'Settings original uncertain draft');
        await page.route('**/api/v1/projects/*/configuration',async route=>{
            if(route.request().method()!=='PATCH')return route.fallback();commands.push(route.request().postDataJSON());
            if(commands.length===1){const response=await route.fetch();expect(response.status()).toBe(200);committed=await response.json();return route.abort('connectionfailed');}
            return route.continue();
        });
        await page.locator('#v3-config-save').click();await expect(page.locator('#v3-config-retry')).toBeVisible();
        await page.locator('#v3-config-prompt').fill('Settings newer unsent draft');await section(page,'tools');await characters(page);
        await expect(page.locator('#v3-characters-save')).toBeDisabled();await page.locator('#v3-characters-retry').click();
        await expect(page.locator('#v3-characters-retry')).toBeHidden();expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);expect(commands[0].revision).toBe(baseline.revision);
        expect((await read(page,id)).revision).toBe(committed.revision);await projectTab(page,'settings');await section(page,'translation');await expect(page.locator('#v3-config-prompt')).toHaveValue('Settings newer unsent draft');
        const remote=await request(page,id,'/configuration','PATCH',{...values(committed),prompt:'Settings remote canonical prompt',revision:committed.revision});expect(remote.id).toBe(id);expect(remote.revision).not.toBe(committed.revision);expect(remote.prompt).toBe('Settings remote canonical prompt');
        await characters(page);const conflict=await save(page,id);expect(conflict.status()).toBe(409);await projectTab(page,'settings');await section(page,'translation');await expect(page.locator('#v3-config-prompt')).toHaveValue('Settings newer unsent draft');
        expect(commands.at(-1).revision).toBe(committed.revision);await handleDialogs(page, dialog=>dialog.accept(), {once:true});await page.locator('#v3-config-reload').click();
        await expect(page.locator('#v3-config-prompt')).toHaveValue('Settings remote canonical prompt');await expect(page.locator('#v3-config-retry')).toBeHidden();
    }finally{await restore(page,id,baseline);}
});

test('Settings Translation uses its unsaved instruction for a local AI sample without changing canonical dialogues',async({page})=>{
    const {id}=await start(page),baseline=await read(page,id);await open(page);await prompt(page,'Unsaved section sample <literal>');
    const before=await page.evaluate(()=>scriptNekoTestHTTP.entries());let calls=0,command;
    await page.locator('#v3-preview-key').fill('54.660');await page.locator('#v3-preview-sample').click();await expect(page.locator('#v3-preview-source')).toHaveValue('Hot outside');
    await section(page,'general');await section(page,'translation');await expect(page.locator('#v3-preview-source')).toHaveValue('Hot outside');
    await page.route('**/api/v1/projects/*/translation-previews',route=>{
        calls++;command=route.request().postDataJSON();return route.fulfill({json:{success:true,project_id:id,request_id:command.request_id,configuration_revision:command.revision,source_id:command.line.id,provider:command.provider||baseline.engine||'local-fixture',source_locale:command.source_locale,target_locale:command.target_locale,translation:'Offline <literal> result & text'}});
    });
    await page.locator('#v3-preview-translate').click();await expect(page.locator('#v3-preview-result')).toHaveValue('Offline <literal> result & text');
    expect(calls).toBe(1);expect(command.revision).toBe(baseline.revision);expect(command.prompt).toBe('Unsaved section sample <literal>');
    expect((await read(page,id)).revision).toBe(baseline.revision);expect(await page.evaluate(()=>scriptNekoTestHTTP.entries())).toEqual(before);
});

test('Settings Team and member sections preserve role commands and the server authorization boundary',async({page,browser})=>{
    const {id}=await start(page),baseline=await request(page,id,'/members/2/roles'),membership=await request(page,id,'/members');let context;
    expect(Array.isArray(membership.items)).toBe(true);
    try{
        await open(page);await section(page,'team');const row=page.locator('.v3-member-row').filter({has:page.locator('[data-save-member="2"]')});
        // An existing member can legitimately have no pipeline roles. The Add
        // dropdown excludes that member regardless of the empty roles array.
        if(!membership.items.some(member=>member.id===2)){await page.locator('#v3-members-user').selectOption('2');await page.locator('#v3-members-add').click();}
        await expect(row).toBeVisible();await row.locator('[data-role="editor"]').check();
        const receipt=page.waitForResponse(response=>response.request().method()==='PUT'&&response.url().endsWith('/members/2/roles'));
        await row.locator('[data-save-member="2"]').click();expect((await receipt).status()).toBe(200);expect((await request(page,id,'/members/2/roles')).roles).toContain('editor');
        context=await browser.newContext();const member=await context.newPage();const {errors}=await start(member,2);await open(member);
        await expect(member.locator('[data-project-settings-tab]')).toHaveCount(3);await expect(member.locator('#v3-config-fields')).toHaveJSProperty('disabled',true);
        for(const name of ['general','translation'])await section(member,name);await characters(member);
        await expect(member.locator('#v3-config-context-fields')).toHaveJSProperty('disabled',true);
        await expect(member.locator('#v3-config-character-search')).toBeEnabled();
        await expect(member.locator('#v3-config-character-add')).toBeDisabled();await expect(member.locator('#v3-config-characters-import')).toBeDisabled();
        await expect(member.locator('#v3-preview-translate')).toBeDisabled();await expect(member.locator('#v3-characters-save')).toBeDisabled();
        await expect(member.locator('#settings-pane-access,#settings-pane-avatars,#v3-config-members,#settings-pane-bulk')).toHaveCount(0);
        const current=await read(member,id);expect((await request(member,id,'/configuration','PATCH',{...values(current),revision:current.revision})).code).toBe('forbidden');
        expect((await request(member,id,'/members/2/roles','PUT',{roles:['editor']})).code).toBe('forbidden');expect(errors).toEqual([]);
    }finally{if(context)await context.close();expect((await request(page,id,'/members/2/roles','PUT',{roles:baseline.roles})).roles).toEqual([...baseline.roles].sort());}
});

test('Settings Access, Tools and Info keep real policy, group, batch-preview and literal-info actions',async({page})=>{
    const {id,errors}=await start(page),features=await request(page,id,'/features'),info=await request(page,id,'/info');let groupId;
    try{
        await open(page);await section(page,'access');await expect(page.locator('#chat-enabled-toggle')).toBeEnabled();
        const policyReceipt=page.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/features'));
        await page.locator('#chat-enabled-toggle').setChecked(!features.allow_chat);const response=await policyReceipt;expect(response.status()).toBe(200);expect(response.request().postDataJSON().revision).toBe(features.revision);
        expect((await request(page,id,'/features')).allow_chat).toBe(!features.allow_chat);
        await section(page,'info');await expect(page.locator('#project-info-ta')).toBeEnabled();await page.locator('#project-info-ta').fill('Section info <literal> & text');
        await expect(page.locator('#project-info-preview')).toHaveText('Section info <literal> & text');await expect(page.locator('#project-info-preview literal')).toHaveCount(0);
        const infoReceipt=page.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/info'));
        await page.locator('[onclick="ScriptNekoEditor.actions.saveProjectInfo()"]').click();expect((await infoReceipt).status()).toBe(200);expect((await request(page,id,'/info')).info_text).toBe('Section info <literal> & text');
        await section(page,'tools');const files=page.locator('#group-file-selector input[type="checkbox"]');await expect(files.first()).toBeEnabled();await files.first().check();
        await page.locator('#new-group-name').fill('Settings layout group');const groupReceipt=page.waitForResponse(response=>response.request().method()==='POST'&&response.url().endsWith('/file-groups'));
        await page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]').click();const savedGroup=await (await groupReceipt).json();expect(savedGroup.success).toBe(true);groupId=savedGroup.group.id;
        await expect(page.locator('#groups-settings-list')).toContainText('Settings layout group');
        await page.locator('#bulk-find').fill('Cold');await page.locator('#bulk-replace').fill('Warm');const entriesBefore=await page.evaluate(()=>scriptNekoTestHTTP.entries());
        await page.locator('[data-settings-tool="copy"]').click();await expect(page.locator('#copy-src-only-empty')).toBeVisible();await expect(page.locator('#bulk-find')).toBeHidden();
        await page.locator('[data-settings-tool="replace"]').click();await expect(page.locator('#bulk-find')).toHaveValue('Cold');await expect(page.locator('#bulk-replace')).toHaveValue('Warm');
        const preview=page.waitForResponse(response=>response.url().endsWith('/batch-edits/replace/preview'));await page.locator('[onclick="ScriptNekoEditor.actions.previewBulkReplace()"]').click();
        expect((await preview).status()).toBe(200);await expect(page.locator('#bulk-result')).not.toBeEmpty();expect(await page.evaluate(()=>scriptNekoTestHTTP.entries())).toEqual(entriesBefore);
        expect(errors).toEqual([]);
    }finally{
        const featureNow=await request(page,id,'/features');expect((await request(page,id,'/features','PATCH',{revision:featureNow.revision,allow_chat:features.allow_chat,allow_user_uploads:features.allow_user_uploads,stats_public:features.stats_public,allow_graphics:features.allow_graphics})).success).toBe(true);
        const infoNow=await request(page,id,'/info');expect((await request(page,id,'/info','PATCH',{revision:infoNow.revision,info_text:info.info_text})).success).toBe(true);
        if(groupId){const current=await request(page,id,'/file-groups');const group=current.groups.find(group=>group.id===groupId);expect((await request(page,id,'/file-groups/'+groupId,'DELETE',{operation_id:randomUUID(),revision:group.revision})).success).toBe(true);expect((await request(page,id,'/file-groups')).groups.some(group=>group.id===groupId)).toBe(false);}
    }
});

test('Characters browses source speakers without implicit contexts and uploads only saved canonical portraits',async({page,browser})=>{
    // Other avatar scenarios intentionally save canonical mappings. This case
    // owns a fresh source-only project instead of clearing their persisted data.
    const folder='AvatarFixture-'+randomUUID().replaceAll('-','');
    const login=await page.request.get(origin+'/__fixture_login');
    const token=(await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
    const prepared=await page.request.post(origin+'/__fixture_avatars',{headers:{'X-CSRF-Token':token},data:{folder}});
    expect((await prepared.json()).fixture).toBe(true);
    const {id,errors}=await start(page,1,folder),baseline=await read(page,id);await characters(page);
    const bobName='Bob\'s "<literal>"';
    const selection=page.locator('#v3-dialogue-character-list button').filter({has:page.getByText(bobName,{exact:true})});await selection.click();
    await expect(selection).toHaveAttribute('aria-selected','true');await expect(page.locator('#v3-config-character-undefined')).toBeVisible();
    await expect(page.locator('#v3-config-characters .v3-character-row')).toHaveCount(baseline.characters.length);expect(await read(page,id)).toEqual(baseline);
    await page.locator('.sn-characters-portrait-tools > summary').click();await expect(page.locator('#avatar-list .avatar-row:visible')).toHaveCount(0);
    await expect(page.locator('#avatar-list .sn-character-avatar-empty[role="status"]')).toBeVisible();
    await page.locator('#v3-config-character-define').click();await projectCharactersSection(page,'mapping');
    await expect(page.locator('#v3-character-mapping .sn-cm-speaker')).toHaveCount(3);await characters(page);
    const committed=await (await save(page,id)).json();
    const character=committed.characters.find(character=>character.name===bobName);expect(character.speakers).toEqual([bobName]);
    const row=page.locator('.avatar-row[data-character-id="'+character.id+'"]');await expect(row).toBeVisible();
    const uploaded=page.waitForResponse(response=>response.request().method()==='PUT'&&/\/characters\/[a-f0-9]{32}\/portrait$/.test(response.url()));
    await row.locator('input[type="file"]').setInputFiles({name:'avatar.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNAAAAEElEQVR4nGP8zwAFTDAGAwATKQED8NgHhAAAAABJRU5ErkJggg==','base64')});
    expect((await uploaded).status()).toBe(200);await projectTab(page,'settings');await section(page,'general');await characters(page);
    expect((await request(page,id,'/characters')).characters.find(record=>record.id===character.id).portrait).not.toBeNull();
    expect(await read(page,id)).toEqual(committed);expect(await page.locator('#v3-characters-workspace').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);expect(errors).toEqual([]);
    const context=await browser.newContext();
    try {
        const member=await context.newPage();const memberStart=await start(member,2,folder);
        for(const viewport of [{width:1440,height:1000},{width:390,height:844}]) {
            await member.setViewportSize(viewport);await characters(member);
            await expect(member.locator('#v3-config-context-fields')).toHaveJSProperty('disabled',true);await expect(member.locator('#v3-dialogue-character-search')).toBeEnabled();
            const bob=member.locator('#v3-dialogue-character-list button').filter({has:member.getByText(bobName,{exact:true})});await bob.click();
            await expect(bob).toHaveAttribute('aria-selected','true');await expect(member.locator('#v3-config-character-title')).toHaveText(bobName);
            await expect(member.locator('#v3-config-character-define')).toBeDisabled();await expect(member.locator('#v3-config-character-add')).toBeDisabled();await expect(member.locator('#v3-characters-save')).toBeDisabled();
            await member.locator('#v3-dialogue-character-search').fill('日本語');const japanese=member.locator('#v3-dialogue-character-list button');await expect(japanese).toHaveCount(1);await japanese.click();
            await expect(member.locator('#v3-config-character-title')).toHaveText('日本語');await member.locator('#v3-dialogue-character-search').fill('');
            expect(await member.locator('#v3-characters-workspace').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        }
        expect(await read(member,id)).toEqual(committed);expect(memberStart.errors).toEqual([]);
    }finally{await context.close();await restore(page,id,baseline);}
});
