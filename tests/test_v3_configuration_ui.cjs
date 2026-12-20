'use strict';
const {languageControl,chooseProjectLanguage}=require('./project_language_ui_helpers.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');

const {projectTab,projectSettingsSection,projectCharactersSection}=require('./editor_ui_public.cjs');
const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20237';
const configurationPattern='**/api/v1/projects/*/configuration';
const fields=['templates','engine','source_locale','target_locale','prompt_mode','prompt','story_context','characters'];
const values=config=>Object.fromEntries(fields.map(key=>[key,config[key]]));
const tab=projectTab;
async function start(page,user=1) {
    await page.setViewportSize({width:390,height:844});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login?user='+user);await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('pl'));
    return page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
}
async function request(page,id,suffix,method='GET',json=null) {
    return page.evaluate(({id,suffix,method,json})=>scriptNekoApi.result('/api/v1/projects/'+id+suffix,{method,...(json===null?{}:{json})}),{id,suffix,method,json});
}
async function openSettings(page) {await tab(page,'settings');await projectSettingsSection(page,'translation');await expect(page.locator('#v3-config-reload')).toBeEnabled();}
async function read(page,id) {const config=await request(page,id,'/configuration');expect(config.revision).toMatch(/^[a-f0-9]{64}$/);return config;}
async function patch(page,id,changes) {const current=await read(page,id);const result=await request(page,id,'/configuration','PATCH',{...values(current),...changes,revision:current.revision});expect(result.id).toBe(id);return result;}
async function restore(page,id,baseline) {await page.unroute(configurationPattern);await patch(page,id,values(baseline));}
async function customPrompt(page,prompt) {await page.locator('#v3-config-preset').selectOption('custom');await page.locator('#v3-config-prompt').fill(prompt);}
async function save(page,id) {
    const acknowledgement=page.waitForResponse(response=>response.url().endsWith('/api/v1/projects/'+id+'/configuration')&&response.request().method()==='PATCH');
    await page.locator(await page.locator('body').getAttribute('data-v3-tab')==='characters'?'#v3-characters-save':'#v3-config-save').click();return acknowledgement;
}

test('project language pickers share the wizard catalogue, preserve saved tags and restore only selected language drafts',async({page},info)=>{
    const errors=editorPageErrors(page,origin);
    await start(page);
    const folder='SettingsLanguages-'+Date.now();
    const project=await page.evaluate(({folder})=>scriptNekoApi.request('/api/v1/projects',{method:'POST',json:{folder,name:folder,templates:['fixture'],source_locale:'qaa-Latn',target_locale:'haw'}}),{folder});
    let writes=0,catalogueReads=0;
    try{
        page.on('request',request=>{if(request.method()==='PATCH'&&request.url().endsWith('/projects/'+project.id+'/configuration'))writes++;if(request.url().endsWith('/static/data/translation-languages.json'))catalogueReads++;});
        await page.goto(origin+'/editor/'+folder+'/?project_id='+project.id+'#tab=settings');await page.evaluate(()=>scriptNekoTestDOM.ready());
        await expect(languageControl(page,'source')).toBeEnabled();await expect(page.locator('#v3-config-source')).toHaveValue('qaa-Latn');
        await expect(languageControl(page,'source')).toHaveValue(/qaa-Latn/);await expect(page.locator('#v3-config-target')).toHaveValue('haw');
        await expect(page.locator('#v3-config-source')).toBeHidden();await expect(page.locator('#v3-config-target')).toBeHidden();
        const baseline=await read(page,project.id);
        await languageControl(page,'source').fill('Japanese');
        await expect(page.locator('[data-language-for="v3-config-source"] [data-language-tag="ja"]')).toBeVisible();
        await page.keyboard.press('Escape');await expect(page.locator('#v3-config-source')).toHaveValue('qaa-Latn');
        expect((await read(page,project.id)).revision).toBe(baseline.revision);expect(writes).toBe(0);expect(catalogueReads).toBe(1);
        await chooseProjectLanguage(page,'source','Japanese','ja');await chooseProjectLanguage(page,'target','pt-BR','pt-BR',{keyboard:true});
        for(const width of [1280,320])for(const theme of ['light','dark']){
            await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await expect(languageControl(page,'source')).toBeVisible();await expect(languageControl(page,'target')).toBeVisible();
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await languageControl(page,'target').fill('Hawaiian');await expect(page.locator('[data-language-for="v3-config-target"] [data-language-tag="haw"]')).toBeVisible();
            const panel=await page.locator('[data-language-for="v3-config-target"] .sn-language-panel').boundingBox();expect(panel.y).toBeGreaterThanOrEqual(0);expect(panel.y+panel.height).toBeLessThanOrEqual(844);
            await page.screenshot({path:info.outputPath('project-languages-'+width+'-'+theme+'.png'),animations:'disabled'});await page.keyboard.press('Escape');
            await expect(page.locator('#v3-config-target')).toHaveValue('pt-BR');
        }
        await tab(page,'editor');await tab(page,'settings');await expect(page.locator('#v3-config-source')).toHaveValue('ja');
        await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await expect(languageControl(page,'target')).toBeEnabled();
        await expect(page.locator('#v3-config-source')).toHaveValue('ja');await expect(page.locator('#v3-config-target')).toHaveValue('pt-BR');
        const acknowledged=await save(page,project.id);expect(acknowledged.status()).toBe(200);
        expect(acknowledged.request().postDataJSON()).toMatchObject({revision:baseline.revision,source_locale:'ja',target_locale:'pt-BR'});
        expect(await read(page,project.id)).toMatchObject({source_locale:'ja',target_locale:'pt-BR'});expect(writes).toBe(1);expect(errors).toEqual([]);
    }finally{await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',responseType:'empty',json:{delete_folder:true}}),project.id);}
});

test('project settings save a real CAS revision, language normalization, recipes and literal character context',async({page})=>{
    const id=await start(page),baseline=await read(page,id),prompt='V3 literal prompt <instruction> & "quotes"';
    try {
        await openSettings(page);await customPrompt(page,prompt);await projectSettingsSection(page,'general');
        await chooseProjectLanguage(page,'source',baseline.source_locale.toUpperCase(),baseline.source_locale);
        await chooseProjectLanguage(page,'target',baseline.target_locale.toUpperCase(),baseline.target_locale);
        const recipe=page.locator('#v3-config-recipes [data-recipe="fixture"]');await recipe.uncheck();await recipe.check();
        await projectCharactersSection(page,'list');await page.locator('#v3-config-character-add').click();const character=page.locator('.v3-character-row').last();
        await character.locator('[data-character="name"]').fill('<Alice>');await character.locator('[data-character="gender"]').selectOption('F');await character.locator('[data-character="desc"]').fill('Literal <text>, "voice" & style');
        await tab(page,'editor');await openSettings(page);await expect(page.locator('#v3-config-prompt')).toHaveValue(prompt);
        await projectCharactersSection(page,'list');await expect(character.locator('[data-character="name"]')).toHaveValue('<Alice>');
        const response=await save(page,id);expect(response.status()).toBe(200);const command=response.request().postDataJSON();
        expect(Object.keys(command).sort()).toEqual([...fields,'revision'].sort());expect(command.revision).toBe(baseline.revision);expect(command.templates).toContain('fixture');
        const saved=await response.json();expect(saved.revision).not.toBe(baseline.revision);expect(saved.prompt).toBe(prompt);expect(saved.source_locale).toBe(baseline.source_locale);expect(saved.target_locale).toBe(baseline.target_locale);expect(saved.glossary).toEqual(baseline.glossary);
        expect(saved.characters.at(-1)).toMatchObject({name:'<Alice>',gender:'F',desc:'Literal <text>, "voice" & style',aliases:[],speakers:[],external_refs:[]});expect(saved.characters.at(-1).id).toMatch(/^[a-f0-9]{32}$/);
        await expect(page.locator('#v3-config-save')).toBeEnabled();await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
        await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);await expect(page.locator('#v3-config-prompt')).toHaveValue(prompt);await expect(page.locator('#v3-config-retry')).toBeHidden();
        expect(await read(page,id)).toMatchObject({revision:saved.revision,prompt});
    } finally {await restore(page,id,baseline);}
});

test('lost acknowledgement retries the exact persisted command after reload and retains a newer draft',async({page})=>{
    const id=await start(page),baseline=await read(page,id),writes=[];let committed;
    try {
        await openSettings(page);await customPrompt(page,'V3 lost acknowledgement command');
        await page.route(configurationPattern,async route=>{
            if(route.request().method()!=='PATCH')return route.fallback();writes.push(route.request().postDataJSON());
            if(writes.length===1){const result=await route.fetch();expect(result.status()).toBe(200);committed=await result.json();return route.abort('failed');}
            return route.continue();
        });
        await page.locator('#v3-config-save').click();await expect(page.locator('#v3-config-retry')).toBeVisible();await expect(page.locator('#v3-config-retry')).toBeEnabled();
        expect(writes).toHaveLength(1);expect((await read(page,id)).prompt).toBe('V3 lost acknowledgement command');
        await page.locator('#v3-config-prompt').fill('V3 newer unsent draft');await tab(page,'editor');await openSettings(page);await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
        await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);await expect(page.locator('#v3-config-prompt')).toHaveValue('V3 newer unsent draft');await expect(page.locator('#v3-config-save')).toBeDisabled();
        await page.locator('#v3-config-retry').click();await expect(page.locator('#v3-config-retry')).toBeHidden();await expect(page.locator('#v3-config-save')).toBeEnabled();
        expect(writes).toHaveLength(2);expect(writes[1]).toEqual(writes[0]);expect(writes[1].revision).toBe(baseline.revision);
        await expect(page.locator('#v3-config-prompt')).toHaveValue('V3 newer unsent draft');expect((await read(page,id)).revision).toBe(committed.revision);
        const acknowledgement=await save(page,id);expect(acknowledgement.status()).toBe(200);expect(writes[2].revision).toBe(committed.revision);expect((await read(page,id)).prompt).toBe('V3 newer unsent draft');
    } finally {await restore(page,id,baseline);}
});

test('a concurrent CAS conflict preserves the local form until an explicit reload',async({page})=>{
    const id=await start(page),baseline=await read(page,id),writes=[];
    try {
        await openSettings(page);await customPrompt(page,'V3 local conflict draft');
        const remote=await patch(page,id,{prompt:'V3 remote committed configuration',prompt_mode:'custom'});
        await page.route(configurationPattern,route=>{if(route.request().method()==='PATCH')writes.push(route.request().postDataJSON());return route.continue();});
        const rejected=await save(page,id);expect(rejected.status()).toBe(409);await expect(page.locator('#v3-config-retry')).toBeEnabled();
        await expect(page.locator('#v3-config-prompt')).toHaveValue('V3 local conflict draft');expect((await read(page,id)).revision).toBe(remote.revision);
        await tab(page,'editor');await openSettings(page);await expect(page.locator('#v3-config-prompt')).toHaveValue('V3 local conflict draft');
        const repeated=page.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/configuration'));await page.locator('#v3-config-retry').click();expect((await repeated).status()).toBe(409);
        await expect(page.locator('#v3-config-retry')).toBeEnabled();expect(writes).toHaveLength(2);expect(writes[1]).toEqual(writes[0]);expect(writes[0].revision).toBe(baseline.revision);
        await handleDialogs(page, dialog=>dialog.accept(), {once:true});await page.locator('#v3-config-reload').click();await expect(page.locator('#v3-config-prompt')).toHaveValue('V3 remote committed configuration');await expect(page.locator('#v3-config-retry')).toBeHidden();
        expect(writes).toHaveLength(2);expect((await read(page,id)).revision).toBe(remote.revision);
    } finally {await restore(page,id,baseline);}
});

test('preview reads a real sample and uses one local HTTP mock without modifying dialogues',async({page})=>{
    const id=await start(page);await page.evaluate(()=>ScriptNekoEditor.actions.openFile('dialogue.json'));await expect(page.locator('#tgt-ta')).toBeVisible();
    const before=await page.evaluate(()=>scriptNekoTestHTTP.entries()),baseline=await read(page,id);let calls=0,command;
    await openSettings(page);await customPrompt(page,'V3 unsaved preview context');
    await page.locator('#v3-preview-key').fill('54.660');await page.locator('#v3-preview-sample').click();await expect(page.locator('#v3-preview-source')).toHaveValue('Hot outside');
    // Fulfillment is entirely inside the local test browser; this test never
    // forwards the POST to the application or any external model provider.
    await page.route('**/api/v1/projects/*/translation-previews',route=>{
        calls++;command=route.request().postDataJSON();return route.fulfill({json:{success:true,project_id:id,request_id:command.request_id,configuration_revision:command.revision,source_id:command.line.id,provider:command.provider || baseline.engine || 'local-fixture',source_locale:command.source_locale,target_locale:command.target_locale,translation:'<literal> Offline fixture result & text'}});
    });
    await page.locator('#v3-preview-translate').click();await expect(page.locator('#v3-preview-result')).toHaveValue('<literal> Offline fixture result & text');
    expect(calls).toBe(1);expect(command.revision).toBe(baseline.revision);expect(command.prompt).toBe('V3 unsaved preview context');expect(command.line).toMatchObject({id:'54.660',text:'Hot outside'});
    expect((await read(page,id)).revision).toBe(baseline.revision);expect(await page.evaluate(()=>scriptNekoTestHTTP.entries())).toEqual(before);
});

test('member roles use desired-state writes and a member sees configuration without administrative controls',async({page,browser})=>{
    const id=await start(page),baselineRoles=await request(page,id,'/members/2/roles'),membership=await request(page,id,'/members'),contexts=[];expect(Array.isArray(baselineRoles.roles)).toBe(true);expect(Array.isArray(membership.items)).toBe(true);
    try {
        await openSettings(page);await projectSettingsSection(page,'team');const member=page.locator('.v3-member-row[data-user-id="2"]');
        if(!membership.items.some(member=>member.id===2)){await expect(page.locator('#v3-members-user option[value="2"]')).toHaveCount(1);await page.locator('#v3-members-user').selectOption('2');await page.locator('#v3-members-add').click();}
        await expect(member.locator('[data-role="translator"]')).toBeEnabled();
        await member.locator('[data-role="translator"]').check();await member.locator('[data-role="editor"]').check();await member.locator('[data-role="proofreader"]').check();
        const refreshedMembers=page.waitForResponse(response=>response.request().method()==='GET'&&response.url().endsWith('/workflow/members'));
        const acknowledgement=page.waitForResponse(response=>response.request().method()==='PUT'&&response.url().endsWith('/members/2/roles'));await member.locator('[data-save-member="2"]').click();const response=await acknowledgement;
        expect(response.status()).toBe(200);expect(response.request().postDataJSON()).toEqual({roles:['translator','editor','proofreader']});expect((await request(page,id,'/members/2/roles')).roles).toEqual(['editor','proofreader','translator']);
        expect((await refreshedMembers).status()).toBe(200);
        await tab(page,'tasks');await page.locator('#tasks-new-btn').click();await expect(page.locator('#tasks-new-assignee option[value="2"]')).toHaveCount(1);await page.evaluate(()=>ScriptNekoEditor.actions.closeNewTaskForm());await tab(page,'settings');
        const context=await browser.newContext({viewport:{width:390,height:844}});contexts.push(context);const visitor=await context.newPage();await start(visitor,2);await tab(visitor,'settings');
        await expect(visitor.locator('#v3-config-fields')).toHaveJSProperty('disabled',true);await expect(visitor.locator('#v3-config-source')).toBeDisabled();await expect(languageControl(visitor,'source')).toBeDisabled();await expect(languageControl(visitor,'target')).toBeDisabled();await expect(visitor.locator('#v3-config-source')).toHaveValue((await read(page,id)).source_locale);await expect(visitor.locator('#v3-config-save')).toBeDisabled();await expect(visitor.locator('#v3-preview-translate')).toBeDisabled();await expect(visitor.locator('#v3-members-list')).toHaveCount(0);
        const config=await read(visitor,id);expect((await request(visitor,id,'/configuration','PATCH',{...values(config),revision:config.revision})).code).toBe('forbidden');expect((await request(visitor,id,'/members/2/roles','PUT',{roles:['editor']})).code).toBe('forbidden');
        const removedMembers=page.waitForResponse(response=>response.request().method()==='GET'&&response.url().endsWith('/workflow/members'));
        await handleDialogs(page, dialog=>dialog.accept(), {once:true});await member.locator('[data-remove-member="2"]').click();await expect(member).toHaveCount(0);expect((await request(visitor,id,'/configuration')).code).toBe('not_found');
        expect((await removedMembers).status()).toBe(200);await tab(page,'tasks');await page.locator('#tasks-new-btn').click();await expect(page.locator('#tasks-new-assignee option[value="2"]')).toHaveCount(0);
    } finally {for(const context of contexts)await context.close().catch(()=>{});expect((await request(page,id,'/members/2/roles','PUT',{roles:baselineRoles.roles})).roles).toEqual([...baselineRoles.roles].sort());}
});

test('character CSV imports quoted comma and semicolon dialects atomically and persists through the real CAS owner',async({page})=>{
    const id=await start(page),baseline=await read(page,id);let writes=0;
    try {
        await projectCharactersSection(page,'list');
        await page.route(configurationPattern,route=>{if(route.request().method()==='PATCH')writes++;return route.continue();});
        const input=page.locator('#v3-config-characters-import');
        // setInputFiles can populate a disabled input; a person cannot open it
        // before the canonical configuration base has enabled the control.
        await expect(input).toBeEnabled();
        const characters=page.locator('#v3-config-characters .v3-character-row');
        const originalCount=await characters.count();
        const upload=source=>input.setInputFiles({name:'characters.csv',mimeType:'text/csv',buffer:Buffer.from(source,'utf8')});
        await upload('"Alice;;;;;literal",F,"comma, voice ""calm""\r\nZażółć 你好"\r\n');
        await expect(characters).toHaveCount(originalCount+1);
        await expect(characters.last().locator('[data-character="name"]')).toHaveValue('Alice;;;;;literal');
        await expect(characters.last().locator('[data-character="desc"]')).toHaveValue('comma, voice "calm"\nZażółć 你好');
        await upload('"Bob,,,,,";M;"semicolon; voice"\n');await expect(characters).toHaveCount(originalCount+2);
        await expect(characters.last().locator('[data-character="name"]')).toHaveValue('Bob,,,,,');
        const imported=await page.evaluate(()=>[...document.querySelectorAll('.v3-character-row')].map(row=>Object.fromEntries(
            [...row.querySelectorAll('[data-character]')].map(field=>[field.dataset.character,field.value]))));
        await upload('Charlie,N,Valid first row\n"Broken,F,Unclosed');
        await expect(page.locator('#v3-characters-status')).toContainText('CSV');
        await expect(characters).toHaveCount(originalCount+2);
        await upload('A,M,N;F;Calm');await expect(page.locator('#v3-characters-status')).toContainText('CSV');
        await expect(characters).toHaveCount(originalCount+2);expect(writes).toBe(0);
        const current=await read(page,id);expect(current.revision).toBe(baseline.revision);expect(current.characters).toEqual(baseline.characters);
        const acknowledgement=await save(page,id);expect(acknowledgement.status()).toBe(200);
        const committed=await acknowledgement.json();expect(committed.revision).not.toBe(baseline.revision);
        expect(acknowledgement.request().postDataJSON().revision).toBe(baseline.revision);
        expect(committed.characters.map(({name,gender,desc})=>({name,gender,desc}))).toEqual(imported.map(({name,gender,desc})=>({name,gender,desc})));expect(committed.characters.every(character=>/^[a-f0-9]{32}$/.test(character.id))).toBe(true);expect(writes).toBe(1);
        await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
        await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
        expect((await read(page,id)).characters).toEqual(committed.characters);
        await expect(page.locator('#v3-config-characters .v3-character-row').last().locator('[data-character="desc"]')).toHaveValue('semicolon; voice');
    } finally {await restore(page,id,baseline);}
});

test('character import stays disabled until the initial canonical configuration read completes',async({page})=>{
    const id=await start(page),baseline=await read(page,id);
    let release,held=false;
    try {
        await page.route(configurationPattern,async route=>{
            if(route.request().method()!=='GET')return route.fallback();
            held=true;await new Promise(resolve=>release=resolve);return route.continue();
        });
        await projectCharactersSection(page,'list');await expect.poll(()=>held).toBe(true);
        for(const selector of ['#v3-config-characters-import','#v3-config-character-add','#v3-characters-save'])await expect(page.locator(selector)).toBeDisabled();
        await expect(page.locator('#v3-config-characters .v3-character-row')).toHaveCount(0);
        release();await expect(page.locator('#v3-config-characters-import')).toBeEnabled();
        await expect(page.locator('#v3-config-character-add')).toBeEnabled();
        await expect(page.locator('#v3-characters-save')).toBeEnabled();
        await expect(page.locator('#v3-config-characters .v3-character-row')).toHaveCount(baseline.characters.length);
        await page.unroute(configurationPattern);expect((await read(page,id)).revision).toBe(baseline.revision);
    } finally {release?.();}
});

test('a canonical preset named __global__ remains distinct from global instructions and saves the selected intent',async({page})=>{
    const id=await start(page),baseline=await read(page,id);
    const globalPath='/api/v1/settings/global';
    const globalRead=()=>page.evaluate(path=>scriptNekoApi.request(path),globalPath);
    const globalWrite=values=>page.evaluate(async({path,values})=>{
        const current=await scriptNekoApi.request(path);
        return scriptNekoApi.request(path,{method:'PATCH',json:{revision:current.revision,operation_id:scriptNekoApi.operationId(),values}});
    },{path:globalPath,values});
    const originalGlobal=await globalRead(),presetPrompt='Actual saved __global__ preset intent',globalPrompt='Separate global instructions';
    try {
        await globalWrite({default_project_prompt:globalPrompt,PROMPT_PRESETS:[{id:'__global__',name:'Reserved-looking canonical ID',prompt:presetPrompt}]});
        await openSettings(page);
        const chooser=page.locator('#v3-config-preset-source'),apply=page.locator('#v3-config-preset-apply');
        await expect(chooser).toBeEnabled();
        await expect(chooser.locator('option[value="global:instructions"]')).toHaveCount(1);
        await expect(chooser.locator('option[value="preset:__global__"]')).toHaveCount(1);
        await expect(chooser.locator('option[value="__global__"]')).toHaveCount(0);
        await chooser.selectOption('preset:__global__');await handleDialogs(page, dialog=>dialog.accept(), {once:true});await apply.click();
        await expect(page.locator('#v3-config-prompt')).toHaveValue(presetPrompt);
        await chooser.selectOption('global:instructions');await handleDialogs(page, dialog=>dialog.accept(), {once:true});await apply.click();
        await expect(page.locator('#v3-config-prompt')).toHaveValue(globalPrompt);
        await chooser.selectOption('preset:__global__');await handleDialogs(page, dialog=>dialog.accept(), {once:true});await apply.click();
        const acknowledgement=await save(page,id);expect(acknowledgement.status()).toBe(200);
        expect(acknowledgement.request().postDataJSON()).toMatchObject({prompt:presetPrompt,prompt_mode:'custom'});
        expect((await read(page,id)).prompt).toBe(presetPrompt);
        expect((await globalRead()).values.PROMPT_PRESETS).toEqual([{id:'__global__',name:'Reserved-looking canonical ID',prompt:presetPrompt}]);
    } finally {
        await restore(page,id,baseline);
        await globalWrite({default_project_prompt:originalGlobal.values.default_project_prompt,PROMPT_PRESETS:originalGlobal.values.PROMPT_PRESETS});
    }
});
