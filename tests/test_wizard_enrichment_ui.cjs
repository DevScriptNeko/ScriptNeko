'use strict';
const {continueWizardCollections,enterWizardFiles}=require('./wizard_context_helpers.cjs');
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
async function start(page,{ai=false,mobile=false}={}) {
    if(mobile) await page.setViewportSize({width:390,height:844});
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    // No public API, CDN or other external network in these lifecycle tests.
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await handleDialogs(page,dialog=>dialog.accept());
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
    await page.locator('.btn-new-project').first().click();
    const name='WizardEnrichment-'+Date.now();
    await page.locator('#np-name').fill(name);
    if(ai) await page.locator('#np-mode-ai').check();
    await enterWizardFiles(page);
    await page.locator('#np-import-files').setInputFiles({name:'dialogue.zip',mimeType:'application/zip',buffer:zip});
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-2')).toBeVisible();
    await page.locator('#np-template input[value="fixture"]').check();
    return page.evaluate(()=>wizardProjectId);
}
async function cleanup(page,id) {
    await page.unrouteAll({behavior:'wait'});
    if(id) await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',responseType:'empty',json:{delete_folder:true}}),id);
}
test('wizard applies imported canonical context without a context form and preserves identities through creation',async({page})=>{
    const id=await start(page,{ai:true,mobile:true});
    const rows=[{id:'a'.repeat(32),name:'Alice',gender:'F',desc:'Approved character context',aliases:['アリス'],speakers:['Alice source','  spaced source  '],external_refs:[{namespace:'vndb',id:'c1'}]},
                {id:'b'.repeat(32),name:'',gender:'N',desc:'Narrator context',aliases:[],speakers:[''],external_refs:[]}];
    try {
        await page.evaluate(()=>document.getElementById('np-prompt').value='Locally chosen instructions');
        const approved=await page.evaluate(id=>document.dispatchEvent(new CustomEvent('project:enrichment-before-apply',{cancelable:true,detail:{projectId:id}})),id);
        expect(approved).toBe(true);
        await page.evaluate(id=>document.dispatchEvent(new CustomEvent('project:enrichment-apply-state',{detail:{projectId:id,busy:true}})),id);
        await expect(page.locator('#np-btn-next')).toBeDisabled();
        const saved=await page.evaluate(async({id,rows})=>{
            const current=await scriptNekoApi.request('/api/v1/projects/'+id+'/configuration');
            const saved=await scriptNekoApi.request('/api/v1/projects/'+id+'/configuration',{method:'PATCH',json:{revision:current.revision,templates:['fixture'],characters:rows,story_context:'Approved story background',glossary:[{term:'Guild',trans:'Gildia'}]}});
            document.dispatchEvent(new CustomEvent('project:enriched',{detail:{project_id:id,revision:'enrichment-resource-revision',configuration_revision:saved.revision,characters:rows,story_context:saved.story_context}}));
            document.dispatchEvent(new CustomEvent('project:enrichment-apply-state',{detail:{projectId:id,busy:false}}));
            return saved;
        },{id,rows});
        await expect.poll(()=>page.evaluate(()=>createWizardDraftStore().read().configurationRevision)).toBe(saved.revision);
        await expect(page.locator('#np-story-context,#np-chars-table,#np-glossary-table')).toHaveCount(0);
        expect(await page.evaluate(()=>_collectWizardDraft().storyContext)).toBe('Approved story background');
        expect(await page.evaluate(()=>_collectWizardDraft().characters)).toEqual(rows);
        await page.setViewportSize({width:320,height:844});
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-6')).toBeVisible();
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-3')).toBeVisible();
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-5')).toBeVisible();
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        const config=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
        expect(config.characters).toEqual(rows);
        expect(config.story_context).toBe('Approved story background');expect(config.prompt).toBe('Locally chosen instructions');
        expect(config.glossary).toEqual([{term:'Guild',trans:'Gildia'}]);expect(config.templates).toEqual(['fixture']);
    } finally {await cleanup(page,id);}
});
test('wizard refuses enrichment over unsaved context while permitting unrelated prompt drafts',async({page})=>{
    const id=await start(page);
    try {
        await page.evaluate(()=>document.getElementById('np-prompt').value='Unrelated local instruction');
        expect(await page.evaluate(id=>document.dispatchEvent(new CustomEvent('project:enrichment-before-apply',{cancelable:true,detail:{projectId:id}})),id)).toBe(true);
        await page.evaluate(()=>{wizardContext.storyContext='My unsaved story context';publishWizardProjectState();});
        expect(await page.evaluate(id=>document.dispatchEvent(new CustomEvent('project:enrichment-before-apply',{cancelable:true,detail:{projectId:id}})),id)).toBe(false);
        expect(await page.evaluate(()=>_collectWizardDraft().storyContext)).toBe('My unsaved story context');
        await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();
        await page.locator('.btn-new-project').first().click();await expect(page.locator('#np-step-2')).toBeVisible();
            expect(await page.evaluate(()=>_collectWizardDraft().storyContext)).toBe('My unsaved story context');
        expect(await page.evaluate(id=>document.dispatchEvent(new CustomEvent('project:enrichment-before-apply',{cancelable:true,detail:{projectId:id}})),id)).toBe(false);
    } finally {await cleanup(page,id);}
});

test('stale enrichment receipt never adopts a later external configuration without explicit reload',async({page})=>{
    const id=await start(page,{ai:true});
    try {
        const before=await page.evaluate(async()=>{
            document.getElementById('np-prompt').value='Keep local instructions';
            document.getElementById('np-engine').value='deepseek';
            await saveWizardDraft();return _collectWizardDraft();
        });
        const external=await page.evaluate(async id=>{
            const url='/api/v1/projects/'+id+'/configuration',current=await scriptNekoApi.request(url);
            const own=await scriptNekoApi.request(url,{method:'PATCH',json:{revision:current.revision,templates:['fixture'],story_context:'Own enrichment context'}});
            const newer=await scriptNekoApi.request(url,{method:'PATCH',json:{revision:own.revision,prompt:'Other administrator instructions',prompt_mode:'custom',engine:'workbench'}});
            document.dispatchEvent(new CustomEvent('project:enriched',{detail:{project_id:id,revision:'own-resource-revision',configuration_revision:own.revision}}));
            await wizardAdoption;return newer;
        },id);
        const retained=await page.evaluate(()=>_collectWizardDraft());
        expect(retained.configurationRevision).toBe(before.configurationRevision);
        expect(retained.storyContext).toBe(before.storyContext);
        expect(retained.prompt).toBe('Keep local instructions');expect(retained.engine).toBe('deepseek');
        expect(await page.evaluate(()=>wizardConfigurationNeedsRefresh)).toBe(true);
        clearDialogHandlers(page);await handleDialogs(page,dialog=>dialog.dismiss());
        expect(await page.evaluate(()=>runWizardSetup())).toBe(false);
        expect((await page.evaluate(()=>_collectWizardDraft())).configurationRevision).toBe(before.configurationRevision);
        expect((await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id)).revision).toBe(external.revision);
        clearDialogHandlers(page);await handleDialogs(page,dialog=>dialog.accept());
        expect(await page.evaluate(()=>runWizardSetup())).toBe(false);
        const reloaded=await page.evaluate(()=>createWizardDraftStore().read());
        expect(reloaded.configurationRevision).toBe(external.revision);
        expect(reloaded.prompt).toBe(external.prompt);expect(reloaded.engine).toBe(external.engine);
        expect(reloaded.storyContext).toBe('Own enrichment context');
        expect(await page.evaluate(()=>wizardConfigurationNeedsRefresh)).toBe(false);
    } finally {await cleanup(page,id);}
});
test('saving wizard context explicitly clears its import guard while preserving local AI and access choices',async({page})=>{
    const id=await start(page,{ai:true});
    try {
        const previous=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
        await page.evaluate(()=>{document.getElementById('np-prompt').value='Keep my prompt';document.getElementById('np-engine').value='workbench';});
        await page.evaluate(()=>{wizardContext.storyContext='Explicitly saved background';publishWizardProjectState();});
        expect(await page.evaluate(id=>document.dispatchEvent(new CustomEvent('project:enrichment-before-apply',{cancelable:true,detail:{projectId:id}})),id)).toBe(false);
        expect(await page.evaluate(()=>saveWizardContext())).toBe(true);
        expect(await page.evaluate(id=>document.dispatchEvent(new CustomEvent('project:enrichment-before-apply',{cancelable:true,detail:{projectId:id}})),id)).toBe(true);
        const stored=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
        expect(stored.story_context).toBe('Explicitly saved background');expect(stored.templates).toEqual(['fixture']);
        expect(stored.prompt).toBe(previous.prompt);expect(stored.engine).toBe(previous.engine);
        const local=await page.evaluate(()=>createWizardDraftStore().read());
        expect(local.prompt).toBe('Keep my prompt');expect(local.engine).toBe('workbench');expect(local.access).toBe('private');
        expect(local.configurationRevision).toBe(stored.revision);
    } finally {await cleanup(page,id);}
});

test('uncertain context save preserves local drafts instead of rebasing a later AI settings edit',async({page})=>{
    const id=await start(page,{ai:true});
    try {
        const before=await page.evaluate(async()=>{
            document.getElementById('np-prompt').value='Keep local prompt';
            document.getElementById('np-engine').value='deepseek';
            wizardContext.storyContext='My context save';
            await saveWizardDraft();return _collectWizardDraft();
        });
        clearDialogHandlers(page);await handleDialogs(page,dialog=>dialog.dismiss());
        let lose=true,external;
        await page.route('**/api/v1/projects/'+id+'/configuration',async route=>{
            if(route.request().method()!=='PATCH' || !lose)return route.continue();
            lose=false;
            const response=await route.fetch();expect(response.status()).toBe(200);
            const saved=await response.json();
            external=await page.evaluate(async({id,revision})=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration',{method:'PATCH',json:{revision,prompt:'Other administrator prompt',prompt_mode:'custom',engine:'workbench'}}),{id,revision:saved.revision});
            await route.fulfill({status:503,json:{error:'Acknowledgement lost after commit'}});
        });
        expect(await page.evaluate(()=>saveWizardContext())).toBe(false);
        const retained=await page.evaluate(()=>createWizardDraftStore().read());
        expect(retained.configurationRevision).toBe(before.configurationRevision);
        expect(retained.prompt).toBe('Keep local prompt');expect(retained.engine).toBe('deepseek');
        expect(retained.storyContext).toBe('My context save');
        const current=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
        expect(current.revision).toBe(external.revision);expect(current.prompt).toBe(external.prompt);
        clearDialogHandlers(page);await handleDialogs(page,dialog=>dialog.accept());
        expect(await page.evaluate(()=>saveWizardContext())).toBe(false);
        const reloaded=await page.evaluate(()=>createWizardDraftStore().read());
        expect(reloaded.configurationRevision).toBe(external.revision);
        expect(reloaded.prompt).toBe(external.prompt);expect(reloaded.engine).toBe(external.engine);
        expect(reloaded.storyContext).toBe('My context save');
    } finally {await cleanup(page,id);}
});

test('stale no-op context acknowledgement cannot rebase unrelated AI fields',async({page})=>{
    const id=await start(page,{ai:true});
    try {
        expect(await page.evaluate(()=>saveWizardContext())).toBe(true);
        const before=await page.evaluate(async()=>{
            document.getElementById('np-prompt').value='Keep local instructions';
            document.getElementById('np-engine').value='deepseek';
            await saveWizardDraft();return _collectWizardDraft();
        });
        clearDialogHandlers(page);await handleDialogs(page,dialog=>dialog.dismiss());
        let first=true,external;
        await page.route('**/api/v1/projects/'+id+'/configuration',async route=>{
            if(route.request().method()!=='PATCH' || !first)return route.continue();
            first=false;
            external=await page.evaluate(async id=>{
                const url='/api/v1/projects/'+id+'/configuration',current=await scriptNekoApi.request(url);
                return scriptNekoApi.request(url,{method:'PATCH',json:{revision:current.revision,prompt:'Concurrent administrator instructions',prompt_mode:'custom',engine:'workbench'}});
            },id);
            const response=await route.fetch();expect(response.status()).toBe(200);
            await route.fulfill({response});
        });
        expect(await page.evaluate(()=>saveWizardContext())).toBe(false);
        const retained=await page.evaluate(()=>createWizardDraftStore().read());
        expect(retained.configurationRevision).toBe(before.configurationRevision);
        expect(retained.prompt).toBe('Keep local instructions');expect(retained.engine).toBe('deepseek');
        expect((await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id)).revision).toBe(external.revision);
    } finally {await cleanup(page,id);}
});
test('legacy pending draft requires explicit configuration review and does not replay its old command',async({page})=>{
    const id=await start(page);
    try {
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();
        const migrated=await page.evaluate(id=>{
            const owner=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(owner,'wizard',1);
            const record=JSON.parse(localStorage.getItem(key));record.version=2;
            const keys=['name','folder','wizFolder','projectId','uploadId','configurationRevision','prompt','engine','files','templates','glossary','characters','mode','access','members','uploadIntent','finalization'];
            const draft=record.draft=Object.fromEntries(keys.map(key=>[key,record.draft[key]]));draft.step=3;
            if(draft.uploadIntent){const {name,folder,sha256}=draft.uploadIntent;draft.uploadIntent={name,folder,sha256};}
            draft.characters=[{name:'Pending old text',gender:'N',desc:'Retained before review'}];
            draft.finalization={stage:'configuration',revision:draft.configurationRevision,members:[],configuration:{templates:['fixture'],engine:'',prompt:'',prompt_mode:'default',glossary:[],characters:draft.characters}};
            localStorage.setItem(key,JSON.stringify(record));
            return createWizardDraftStore().read();
        },id);
        expect(migrated.migrationReview).toBe(true);expect(migrated.finalization).toBeNull();
        await page.reload();let patches=0;page.on('request',request=>{if(request.method()==='PATCH'&&request.url().endsWith('/configuration'))patches++;});
        await page.locator('.btn-new-project').first().click();await expect(page.locator('#np-migration-review')).toBeVisible();
        expect(await page.evaluate(()=>_collectWizardDraft().characters[0].desc)).toBe('Retained before review');
        await page.locator('#np-review-migration').click();await expect(page.locator('#np-migration-review')).toBeHidden();
        expect(patches).toBe(0);expect(await page.evaluate(()=>createWizardDraftStore().read().finalization)).toBeNull();
        await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
    } finally {await cleanup(page,id);}
});
