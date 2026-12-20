'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {seedWizardContext,continueWizardCollections,applyWizardPeople,enterWizardFiles,selectWizardArchive}=require('./wizard_context_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20326';
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
let sequence=0;
const freshName=label=>'Wizard-'+label+'-'+Date.now()+'-'+(++sequence);
async function start(page,{mobile=false,language='en',autoConfirm=true}={}) {
    if (mobile) await page.setViewportSize({width:390,height:844});
    await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
    await page.route(url=>url.origin!==origin,route=>route.abort());
    // This suite covers ordinary project creation and durable commands; native
    // profile discovery has its own integration suite and is irrelevant here.
    await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:[]}}));
    if(autoConfirm)await handleDialogs(page,dialog=>dialog.accept());
    // Avoid starting the editor and its project reads just to navigate away.
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/');
    await page.waitForFunction(()=>Object.values(window.__projectsCache || {}).some(project=>project.folder==='Fixture'));
    await page.locator('.btn-new-project').first().click();await expect(page.locator('#np-step-1')).toBeVisible();
}
function damagedZip() {
    // The local media scan reads the ZIP index. Keep it intact and corrupt a
    // stored dialogue byte so only the server's CRC check rejects the upload.
    const damaged=Buffer.from(zip),offset=damaged.indexOf('Hello');
    expect(offset).toBeGreaterThan(-1);
    damaged[offset]^=1;
    return damaged;
}
async function waitForWizardIdle(page) {
    await page.locator('#new-project-wizard[aria-busy="false"]').waitFor({state:'visible'});
}
async function selectArchive(page,name='dialogue.zip',buffer=zip) {
    await enterWizardFiles(page);
    // Files can already be visible while the installed library is scanning.
    await waitForWizardIdle(page);
    await selectWizardArchive(page,origin,buffer,name);
}
async function submitArchive(page,status) {
    const [response]=await Promise.all([
        page.waitForResponse(r=>r.request().method()==='POST' && r.url()===origin+'/api/v1/projects/imports'),
        page.locator('#np-btn-next').click()
    ]);
    expect(response.status()).toBe(status);
    // Successful imports still read the project and configuration. Failed
    // attempts release the same lock but must stay on the Files step.
    await waitForWizardIdle(page);
}
async function uploadToFormats(page,status=201) {
    await selectArchive(page);
    await submitArchive(page,status);
    await expect(page.locator('#np-step-2')).toBeVisible();
    await expect(page.locator('#np-btn-next')).toBeEnabled();
}
async function upload(page,name,{ai=false}={}) {
    if (ai) await page.locator('#np-mode-ai').check();
    await page.locator('#np-name').fill(name);
    await uploadToFormats(page);
    await page.locator('#np-template input[value="fixture"]').check();
}
async function projectByName(page,name) {
    return page.evaluate(async name=>{
        let offset=0;
        while(true) {
            const response=await scriptNekoApi.request('/api/v1/projects?limit=100&offset='+offset);
            const project=response.items.find(project=>project.name===name);
            if(project)return project;
            offset+=response.items.length;
            if(!response.items.length || offset>=response.total)return undefined;
        }
    },name);
}
async function configuration(page,id) {return page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);}
async function members(page,id) {return page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members'),id);}
async function draft(page) {return page.evaluate(()=>createWizardDraftStore().read());}
async function finish(page) {await applyWizardPeople(page);await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/,{timeout:15000});}
async function remove(page,name) {
    await page.unrouteAll({behavior:'wait'});
    await page.goto(origin+'/');const project=await projectByName(page,name);
    if(project) await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',responseType:'empty',json:{delete_folder:true}}),project.id);
}

test('manual is the default five step path and creates a private project without AI setup',async({page,browser})=>{
    const name=freshName('manual'),requests=[];
    await start(page,{mobile:true,language:'pl'});
    page.on('request',request=>{if(request.method()!=='GET')requests.push({url:new URL(request.url()).pathname,body:request.postDataJSON?.bind(request)});});
    try {
        await expect(page.locator('#np-mode-manual')).toBeChecked();await expect(page.locator('#np-step-indicator-3')).toBeHidden();
        await expect(page.locator('#np-step-label')).toHaveText(/1.*5/);
        await upload(page,name);await expect(page.locator('#np-optional-context,#np-chars-table,#np-glossary-table,#np-story-context')).toHaveCount(0);
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
        await expect(page.locator('#np-engine')).toBeHidden();await expect(page.locator('#np-prompt')).toBeHidden();
        await expect(page.locator('[onclick="openWizardProviderSettings()"]')).toBeHidden();
        await expect(page.locator('#np-access-private')).toBeChecked();await expect(page.locator('#np-step-label')).toHaveText(/5.*5/);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await finish(page);const project=await projectByName(page,name),config=await configuration(page,project.id);
        expect(project.status).toBe('active');expect(config.engine).toBe('');expect(config.prompt).toBe('');
        expect(config.templates).toEqual(['fixture']);expect(config.characters).toEqual([]);expect(config.glossary).toEqual([]);
        expect((await members(page,project.id)).items).toEqual([]);
        expect(requests.some(request=>/jobs|queue-start|translation-attempt|members\/\d/.test(request.url))).toBe(false);
        const other=await browser.newPage();try {await other.goto(origin+'/__fixture_login?user=2');expect((await other.request.get(origin+'/api/v1/projects/'+project.id)).status()).toBe(404);}finally{await other.close();}
        expect(await draft(page)).toBeNull();
    } finally {await remove(page,name);}
});

test('AI provider and instructions are separate steps and resume the same project',async({page})=>{
    const name=freshName('ai');await start(page,{mobile:true,language:'pl'});
    try {
        await upload(page,name,{ai:true});await expect(page.locator('#np-step-indicator-3')).toBeVisible();
        await seedWizardContext(page,{glossary:[{term:'Hello <literal>',trans:'Cześć'}],characters:[{name:'Alice',gender:'F',desc:'Narrator <context>',aliases:[],speakers:[],external_refs:[]}]});
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-6')).toBeVisible();
        await page.locator('#np-prompt').fill('V3 literal translation instructions <context>');
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-3')).toBeVisible();
        await page.locator('#np-engine').selectOption('workbench');await expect(page.locator('#np-prompt')).toBeHidden();
        const id=(await draft(page)).projectId;
        await page.locator('[onclick="openWizardProviderSettings()"]').click();await expect(page.locator('#settings-translation-providers')).toBeVisible();
        await page.locator('#settings-modal [data-v3-tab="projects"]').click();await page.locator('.btn-new-project').first().click();
        await expect(page.locator('#np-step-3')).toBeVisible();await expect(page.locator('#np-engine')).toHaveValue('workbench');
        expect((await draft(page)).projectId).toBe(id);await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-5')).toBeVisible();
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
        await finish(page);const config=await configuration(page,id);
        expect(config.engine).toBe('workbench');expect(config.prompt).toBe('V3 literal translation instructions <context>');
        expect(config.glossary).toContainEqual({term:'Hello <literal>',trans:'Cześć'});expect(config.characters).toContainEqual(expect.objectContaining({name:'Alice',gender:'F',desc:'Narrator <context>'}));
        await expect(page.locator('#np-result-name')).toHaveText(name);
        await page.locator('#np-result-close').click();await expect(page.locator('#np-result-dialog')).toBeHidden();
        await page.locator('.v3-project-link').filter({hasText:name}).click();await page.evaluate(()=>scriptNekoTestDOM.ready());
        await projectTab(page,'settings');await page.locator('#project-settings-section-select').selectOption('translation');
        await expect(page.locator('#v3-config-engine')).toHaveValue('workbench');await expect(page.locator('#v3-config-prompt')).toHaveValue(config.prompt);
    } finally {await remove(page,name);}
});

test('selected collaborators receive only explicit roles and access survives a reload',async({page,browser})=>{
    const name=freshName('team');await start(page,{autoConfirm:false});
    try {
        await upload(page,name);await page.locator('#np-btn-next').click();await continueWizardCollections(page);await page.locator('#np-access-team').check();
        await expect(page.locator('#np-members [data-member-select="2"]')).toBeVisible();
        await page.locator('#np-members [data-member-select="2"]').check();
        await page.locator('#np-members [data-member-role="2"][value="proofreader"]').check();
        await page.locator('#np-members [data-member-role="2"][value="translator"]').uncheck();
        const id=(await draft(page)).projectId;expect((await members(page,id)).items).toEqual([]);
        await applyWizardPeople(page);await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();
        await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        await page.reload();await page.locator('.btn-new-project').first().click();
        const resume=page.locator('.sn-confirm-dialog[open]');
        await expect(resume.locator('#sn-confirm-message')).toContainText(name);
        await resume.getByRole('button',{name:'Confirm',exact:true}).click();
        await expect(page.locator('#np-step-4')).toBeVisible();await expect(page.locator('#np-access-team')).toBeChecked();
        await page.locator('#np-members-open').click();
        await expect(page.locator('#np-members [data-member-select="2"]')).toBeChecked();
        await expect(page.locator('#np-members [data-member-role="2"][value="proofreader"]')).toBeChecked();
        await finish(page);expect((await members(page,id)).items.map(member=>member.id)).toEqual([2]);
        expect(await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/2/roles'),id)).toEqual({roles:['proofreader']});
        const other=await browser.newPage();try{await other.goto(origin+'/__fixture_login?user=2');expect((await other.request.get(origin+'/api/v1/projects/'+id)).status()).toBe(200);}finally{await other.close();}
    } finally {await remove(page,name);}
});

async function accessWithNewUser(page,name,{mobile=false}={}) {
    await start(page,{mobile});await upload(page,name);await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    await page.locator('#np-access-team').check();
    await expect(page.locator('#np-members [data-member-select="2"]')).toBeVisible();
    await page.locator('#np-new-user-panel > summary').click();
}
test('wizard creates an ordinary account once and grants only the selected project roles at completion',async({page},info)=>{
    const name=freshName('new-user'),username=freshName('account');
    await accessWithNewUser(page,name,{mobile:true});await page.setViewportSize({width:320,height:844});
    let userId=null;
    try {
        const commands=[];
        page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname==='/api/v1/users')commands.push(request.postDataJSON());});
        await page.locator('#np-new-user-name').fill(username);await page.locator('#np-new-user-password').fill('private-fixture-password');
        await page.locator('[name="np-new-user-role"][value="proofreader"]').check();await page.locator('[name="np-new-user-role"][value="translator"]').uncheck();
        for(const width of [1440,390,320])for(const theme of ['light','dark']) {
            await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await page.locator('#np-new-user-form').scrollIntoViewIfNeeded();
            await page.screenshot({path:info.outputPath('create-user-'+width+'-'+theme+'.png'),animations:'disabled'});
        }
        await page.evaluate(()=>{const form=document.getElementById('np-new-user-form');form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));});
        await expect(page.locator('#np-new-user-status')).toContainText('created and selected');
        await expect(page.locator('#np-btn-finish')).toBeEnabled();
        const saved=await draft(page);userId=saved.members[0].id;
        expect(commands).toEqual([{username,password:'private-fixture-password',role:'translator'}]);
        expect(saved.members).toEqual([{id:userId,roles:['proofreader']}]);expect(JSON.stringify(saved)).not.toContain('private-fixture-password');
        expect((await members(page,saved.projectId)).items).toEqual([]);await expect(page.locator('#np-new-user-password')).toHaveValue('');
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await applyWizardPeople(page);await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();await page.reload();await page.locator('.btn-new-project').first().click();
        await page.locator('#np-members-open').click();await expect(page.locator('#np-new-user-password')).toHaveValue('');await expect(page.locator('#np-members [data-member-select="'+userId+'"]')).toBeChecked();
        await finish(page);expect(await page.evaluate(id=>scriptNekoApi.request('/api/v1/users/'+id),userId)).toEqual(expect.objectContaining({username,role:'translator',is_active:true}));
        expect(await page.evaluate(({id,userId})=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/'+userId+'/roles'),{id:saved.projectId,userId})).toEqual({roles:['proofreader']});
    } finally {await remove(page,name);}
});
test('duplicate account creation remains correctable and an uncertain creation requires explicit account selection',async({page})=>{
    const name=freshName('uncertain-user'),username=freshName('account');await accessWithNewUser(page,name);
    let userId=null,creates=0;
    try {
        await page.locator('#np-new-user-name').fill('fixture-admin');await page.locator('#np-new-user-password').fill('fixture-password');
        await page.locator('#np-new-user-submit').click();await expect(page.locator('#np-new-user-status')).toContainText('already exists');
        expect((await draft(page)).members).toEqual([]);await expect(page.locator('#np-new-user-submit')).toBeEnabled();
        await page.route(origin+'/api/v1/users',async route=>{
            if(route.request().method()==='POST') {creates++;const response=await route.fetch();expect(response.status()).toBe(201);userId=(await response.json()).id;await route.abort('failed');}
            else await route.continue();
        });
        await page.locator('#np-new-user-name').fill(username);await page.locator('#np-new-user-submit').click();
        await expect(page.locator('#np-new-user-status')).toContainText('could not be confirmed');
        await expect(page.locator('#np-new-user-password')).toHaveValue('');await expect(page.locator('#np-new-user-submit')).toBeDisabled();
        expect((await draft(page)).members).toEqual([]);expect(creates).toBe(1);
        await page.locator('#np-new-user-refresh').click();await expect(page.locator('#np-members [data-member-select="'+userId+'"]')).not.toBeChecked();
        expect(creates).toBe(1);await page.locator('#np-members [data-member-select="'+userId+'"]').check();
        await finish(page);expect(creates).toBe(1);
    } finally {await remove(page,name);}
});
test('new account roles are required and non-admin accounts cannot access account creation',async({page,browser})=>{
    const name=freshName('roles-required');await accessWithNewUser(page,name);
    try {
        let creates=0;page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname==='/api/v1/users')creates++;});
        await page.locator('#np-new-user-name').fill('valid-fixture-name');await page.locator('#np-new-user-password').fill('fixture-password');
        await page.locator('[name="np-new-user-role"][value="translator"]').uncheck();await page.locator('#np-new-user-submit').click();
        await expect(page.locator('#np-new-user-status')).toContainText('at least one role');expect(creates).toBe(0);
        const other=await browser.newPage();try {await other.goto(origin+'/__fixture_login?user=2');await other.goto(origin+'/');await expect(other.locator('#np-new-user-form')).toHaveCount(0);expect((await other.request.post(origin+'/api/v1/users',{data:{username:'forbidden-user',password:'fixture-password',role:'translator'}})).status()).toBe(403);}finally{await other.close();}
        await page.locator('#np-members [data-member-select="2"]').check();await finish(page);
        await expect(page.locator('#np-new-user-password')).toHaveValue('');expect(creates).toBe(0);
    } finally {await remove(page,name);}
});

test('partial collaborator failure retains the draft and retry skips access already committed',async({page})=>{
    const name=freshName('access-failure');await start(page);
    try {
        const extra=await page.evaluate(name=>scriptNekoApi.request('/api/v1/users',{method:'POST',json:{username:name,password:'fixture-passphrase',role:'translator'}}),freshName('collaborator'));
        await upload(page,name);await page.locator('#np-btn-next').click();await continueWizardCollections(page);await page.locator('#np-access-team').check();
        await expect(page.locator('#np-members [data-member-select="'+extra.id+'"]')).toBeVisible();
        await page.locator('#np-members [data-member-select="2"]').check();await page.locator('#np-members [data-member-select="'+extra.id+'"]').check();
        const id=(await draft(page)).projectId,base=origin+'/api/v1/projects/'+id;
        let firstWrites=0,configWrites=0,finalizes=0,fail=true;
        page.on('request',request=>{if(request.method()==='PUT'&&request.url()===base+'/members/2/roles')firstWrites++;if(request.method()==='PATCH'&&request.url()===base+'/configuration')configWrites++;if(request.url()===base+'/finalize')finalizes++;});
        await page.route(base+'/members/'+extra.id+'/roles',route=>route.request().method()==='PUT'&&fail?route.fulfill({status:503,json:{success:false,code:'unavailable',error:'Synthetic access failure'}}):route.continue());
        await applyWizardPeople(page);await page.locator('#np-btn-finish').click();await expect(page.locator('#np-btn-finish')).toBeEnabled();
        await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);await expect(page.locator('#np-finish-status')).toBeVisible();
        expect((await draft(page)).finalization.stage).toBe('access');expect((await projectByName(page,name)).status).toBe('draft');
        expect((await members(page,id)).items.map(member=>member.id)).toEqual([2]);expect(finalizes).toBe(0);
        await expect(page.locator('#np-access-private')).toBeDisabled();await expect(page.locator('#np-btn-back')).toBeDisabled();
        await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();await page.reload();await page.locator('.btn-new-project').first().click();
        await expect(page.locator('#np-step-4')).toBeVisible();expect((await draft(page)).finalization.stage).toBe('access');
        fail=false;await finish(page);
        expect(firstWrites).toBe(1);expect(configWrites).toBe(1);expect(finalizes).toBe(1);
        expect((await members(page,id)).items.map(member=>member.id)).toEqual([2,extra.id]);expect(await draft(page)).toBeNull();
    } finally {await remove(page,name);}
});

test('an uncertain upload locks its identity and rejects another archive before retrying',async({page})=>{
    const name=freshName('upload-retry');
    await page.addInitScript(()=>{
        const transport=window.fetch.bind(window);let calls=0;const statuses=[];
        window.fetch=async(input,init)=>{
            const request=input instanceof Request ? input : null,url=new URL(request ? request.url : input,location.href);
            if(url.pathname!=='/api/v1/projects/imports')return transport(input,init);
            const attempt=++calls,response=await transport(input,init);statuses.push(response.status);
            // Keep the browser's FormData transport intact. route.fetch proxies
            // multipart incorrectly in WebKit; lose only the committed response.
            if(attempt===1)throw new TypeError('Synthetic upload acknowledgement loss');
            return response;
        };
        window.__wizardUploadProbe=Object.freeze({calls:()=>calls,statuses:()=>statuses.slice()});
    });
    await start(page);const writes=()=>page.evaluate(()=>__wizardUploadProbe.calls());
    try {
        await page.locator('#np-name').fill(name);
        await selectArchive(page);
        await submitArchive(page,201);await expect(page.locator('#np-btn-next')).toBeEnabled();
        expect(await page.evaluate(()=>__wizardUploadProbe.statuses())).toEqual([201]);
        await expect(page.locator('#np-name')).toBeDisabled();await expect(page.locator('#np-folder')).toBeDisabled();
        const before=await draft(page);expect(before.uploadIntent.sha256).toMatch(/^[a-f0-9]{64}$/);
        await selectArchive(page,'different.zip',damagedZip());
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-btn-next')).toBeEnabled();expect(await writes()).toBe(1);
        expect((await draft(page)).uploadId).toBe(before.uploadId);
        await uploadToFormats(page,200);expect(await writes()).toBe(2);
        expect(await page.evaluate(()=>__wizardUploadProbe.statuses())).toEqual([201,200]);
        expect((await draft(page)).uploadId).toBe(before.uploadId);expect((await projectByName(page,name)).status).toBe('draft');
    } finally {await remove(page,name);}
});

test('AI setup can be deferred and creation never starts an AI job',async({page})=>{
    const name=freshName('ai-deferred'),commands=[];await start(page);
    try {
        page.on('request',request=>{if(request.method()!=='GET')commands.push(new URL(request.url()).pathname);});
        await upload(page,name,{ai:true});await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-6')).toBeVisible();
        await expect(page.locator('#np-prompt')).toHaveValue('');
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-3')).toBeVisible();
        await expect(page.locator('#np-engine')).toHaveValue('');await page.locator('#np-btn-next').click();await continueWizardCollections(page);await finish(page);
        const config=await configuration(page,(await projectByName(page,name)).id);expect(config.engine).toBe('');expect(config.prompt).toBe('');
        expect(commands.some(path=>/jobs|queue-start|translation-attempt/.test(path))).toBe(false);
    } finally {await remove(page,name);}
});

test('a lost configuration response resumes the committed intent without another patch or duplicate grant',async({page})=>{
    const name=freshName('configuration-receipt');await start(page);
    try {
        await upload(page,name,{ai:true});
        await seedWizardContext(page,{characters:[{name:'Literal <name>',gender:'N',desc:'Literal <description>',aliases:[],speakers:[],external_refs:[]}]});
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-6')).toBeVisible();
        await page.locator('#np-prompt').fill('Keep this exact <prompt> after a lost response.');
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-3')).toBeVisible();await page.locator('#np-engine').selectOption('workbench');
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-5')).toBeVisible();
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await page.locator('#np-access-team').check();
        await page.locator('#np-members [data-member-select="2"]').check();
        const id=(await draft(page)).projectId,base=origin+'/api/v1/projects/'+id;
        let writes=0,grants=0,lose=true;
        page.on('request',request=>{if(request.method()==='PUT'&&request.url()===base+'/members/2/roles')grants++;});
        await page.route(base+'/configuration',async route=>{
            if(route.request().method()==='PATCH'){writes++;if(lose){const response=await route.fetch();expect(response.status()).toBe(200);lose=false;await route.abort('failed');return;}}
            await route.continue();
        });
        await applyWizardPeople(page);await page.locator('#np-btn-finish').click();await expect(page.locator('#np-btn-finish')).toBeEnabled();
        expect((await draft(page)).finalization.stage).toBe('configuration');expect(grants).toBe(0);
        expect((await configuration(page,id)).prompt).toBe('Keep this exact <prompt> after a lost response.');
        await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();await page.reload();await page.locator('.btn-new-project').first().click();
        await expect(page.locator('#np-step-4')).toBeVisible();await finish(page);
        expect(writes).toBe(1);expect(grants).toBe(1);expect((await projectByName(page,name)).id).toBe(id);
        expect((await configuration(page,id)).characters).toContainEqual(expect.objectContaining({name:'Literal <name>',gender:'N',desc:'Literal <description>'}));
        expect(await draft(page)).toBeNull();
    } finally {await remove(page,name);}
});

test('a definitively rejected archive can be corrected with a new upload intent',async({page})=>{
    const name=freshName('invalid-archive'),statuses=[];await start(page);
    try {
        page.on('response',response=>{if(new URL(response.url()).pathname==='/api/v1/projects/imports')statuses.push(response.status());});
        await page.locator('#np-name').fill(name);
        await selectArchive(page,'invalid.zip',damagedZip());
        await submitArchive(page,400);await expect(page.locator('#np-btn-next')).toBeEnabled();
        expect(statuses).toEqual([400]);await expect(page.locator('#np-name')).toBeEnabled();await expect(page.locator('#np-folder')).toBeEnabled();
        expect((await draft(page)).uploadId).toBe('');expect((await draft(page)).uploadIntent).toBeNull();
        expect(await projectByName(page,name)).toBeUndefined();
        await uploadToFormats(page);
        expect(statuses).toEqual([400,201]);expect((await draft(page)).projectId).toBeTruthy();
        expect((await draft(page)).uploadIntent.sha256).toMatch(/^[a-f0-9]{64}$/);
        expect((await projectByName(page,name)).status).toBe('draft');
    } finally {await remove(page,name);}
});

test('lost guest-link acknowledgement preserves the completed project and requires explicit link rotation',async({page,browser})=>{
    const name=freshName('link-receipt');await start(page);
    try {
        await upload(page,name);await page.locator('#np-btn-next').click();await continueWizardCollections(page);
        await page.locator('#np-access-link').check();await page.locator('#np-link-days').selectOption('7');
        // The access change and expiry change queue separate, lock-protected draft writes.
        await expect(page.locator('#np-link-days')).toHaveValue('7');
        await expect.poll(async()=>(await draft(page))?.linkDays).toBe(7);
        const before=await draft(page),id=before.projectId,base=origin+'/api/v1/projects/'+id;
        expect(before).toMatchObject({access:'link',linkDays:7,tunnelRequested:false});
        let finalizes=0,creates=0,lostToken='',lostRevision='';
        page.on('request',request=>{if(request.method()==='POST'&&request.url()===base+'/finalize')finalizes++;});
        await page.route(base+'/guest-link',async route=>{
            if(route.request().method()!=='POST')return route.continue();
            creates++;
            if(creates===1){const response=await route.fetch();expect(response.status()).toBe(200);const ack=await response.json();lostToken=ack.token;lostRevision=ack.revision;return route.abort('failed');}
            expect(route.request().postDataJSON().revision).toBe(lostRevision);return route.continue();
        });
        await finish(page);await expect(page.locator('#np-result-dialog')).toBeVisible();
        await expect(page.locator('#np-result-link-retry')).toBeVisible();await expect(page.locator('#np-result-link')).toHaveValue('');
        expect(finalizes).toBe(1);expect(creates).toBe(1);expect((await projectByName(page,name)).status).toBe('active');expect(await draft(page)).toBeNull();
        expect(await page.evaluate(token=>JSON.stringify({...localStorage,...sessionStorage}).includes(token),lostToken)).toBe(false);
        await page.locator('#np-result-link-retry').click();await expect(page.locator('#np-result-link')).toHaveValue(/#token=/);
        const shared=await page.locator('#np-result-link').inputValue(),token=new URL(shared).hash.slice('#token='.length);
        expect(token).not.toBe(lostToken);expect(finalizes).toBe(1);expect(creates).toBe(2);
        const guest=await browser.newContext();try {
            await guest.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
            const visitor=await guest.newPage();
            await visitor.goto(shared.replace(token,lostToken));await expect(visitor.locator('#error-msg')).toContainText(/link/i);
            await visitor.goto(shared);await visitor.waitForURL(url=>url.pathname.endsWith('/')&&!url.hash);await visitor.evaluate(()=>scriptNekoTestDOM.ready());
            await expect(visitor.locator('#tgt-ta')).toBeEditable();
        } finally {await guest.close();}
        expect(await page.evaluate(token=>JSON.stringify({...localStorage,...sessionStorage}).includes(token),token)).toBe(false);
        await page.locator('#np-result-close').click();await expect(page.locator('#np-result-link')).toHaveValue('');
        expect(await page.evaluate(()=>wizardResult)).toBeNull();expect(finalizes).toBe(1);expect(creates).toBe(2);
    } finally {await remove(page,name);}
});

test('tunnel failure keeps the local editing link and explicit retry never finalizes or mints it again',async({page})=>{
    const name=freshName('tunnel-retry');await start(page);
    try {
        await upload(page,name);await page.locator('#np-btn-next').click();await continueWizardCollections(page);
        await expect(page.locator('#np-non-guest-help')).toBeVisible();
        await page.locator('#np-access-link').check();await page.locator('#np-tunnel-requested').check();
        await expect(page.locator('#np-non-guest-help')).toBeHidden();
        const id=(await draft(page)).projectId,base=origin+'/api/v1/projects/'+id,commands=[];
        let starts=0;
        page.on('request',request=>{if(request.method()==='POST'&&[base+'/finalize',base+'/guest-link'].includes(request.url()))commands.push(new URL(request.url()).pathname.split('/').pop());});
        await page.route('**/api/v1/plugins/cloudflare_quick_tunnel/actions/*',async route=>{
            expect(commands).toEqual(['finalize','guest-link']);
            const action=new URL(route.request().url()).pathname.split('/').pop();
            if(action==='start'&&++starts===1)return route.fulfill({status:503,json:{success:false,code:'unavailable',error:'Synthetic tunnel failure'}});
            return route.fulfill({json:{success:true,result:{status:action==='start'?'starting':'running',url:action==='start'?null:'https://wizard-fixture.trycloudflare.com',error:null}}});
        });
        await finish(page);await expect(page.locator('#np-result-tunnel-retry')).toBeVisible();
        const local=await page.locator('#np-result-link').inputValue();expect(new URL(local).origin).toBe(origin);expect(new URL(local).hash).toMatch(/^#token=/);
        await expect(page.locator('#np-result-link-panel')).toBeVisible();expect(commands).toEqual(['finalize','guest-link']);expect(starts).toBe(1);
        await page.locator('#np-result-tunnel-retry').click();await expect(page.locator('#np-result-link')).toHaveValue(/^https:\/\/wizard-fixture\.trycloudflare\.com\//);
        await expect(page.locator('#np-result-status')).toBeHidden();
        const remote=await page.locator('#np-result-link').inputValue();expect(new URL(remote).hash).toBe(new URL(local).hash);
        expect(commands).toEqual(['finalize','guest-link']);expect(starts).toBe(2);expect(await draft(page)).toBeNull();
        await page.keyboard.press('Escape');await expect(page.locator('#np-result-dialog')).not.toBeVisible();await expect(page.locator('#np-result-link')).toHaveValue('');
    } finally {await remove(page,name);}
});
