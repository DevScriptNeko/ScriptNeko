'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {seedWizardContext,enterWizardFiles}=require('./wizard_context_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20330';
const zip=Buffer.from('UEsDBBQAAAAAAI9uSF1KlaRhfQAAAH0AAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6IFt7ImlkIjogIm9uZSIsICJ0ZXh0IjogIkhlbGxvIEFsaWNlIiwgInNwZWFrZXIiOiAiQWxpY2UifSwgeyJpZCI6ICJ0d28iLCAidGV4dCI6ICJIZWxsbyBCb2IiLCAic3BlYWtlciI6ICJCb2IifV19UEsBAhQAFAAAAAAAj25IXUqVpGF9AAAAfQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAqAAAAAAA','base64');
let sequence=0;
const freshName=label=>'Wizard-collections-'+label+'-'+Date.now()+'-'+(++sequence);
async function start(page,name,{ai=false}={}) {
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await handleDialogs(page,dialog=>dialog.accept());
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
    await page.waitForFunction(()=>Object.values(window.__projectsCache || {}).some(project=>project.folder==='Fixture'));
    await page.locator('.btn-new-project').first().click();
    if(ai)await page.locator('#np-mode-ai').check();
    await page.locator('#np-name').fill(name);
    await enterWizardFiles(page);
    await page.locator('#np-import-files').setInputFiles({name:'dialogue.zip',mimeType:'application/zip',buffer:zip});
    await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-2')).toBeVisible();
    await page.locator('#np-template input[value="fixture"]').check();
    await next(page,ai?6:8);
}
async function context(page) {return page.evaluate(()=>JSON.parse(JSON.stringify(wizardContext)));}
async function draft(page) {return page.evaluate(()=>createWizardDraftStore().read());}
async function cleanup(page,name) {
    if(page.isClosed())return;
    await page.unrouteAll({behavior:'wait'});await page.goto(origin+'/');
    const project=await page.evaluate(async name=>(await scriptNekoApi.request('/api/v1/projects?limit=100')).items.find(project=>project.name===name),name);
    if(project)await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',responseType:'empty',json:{delete_folder:true}}),project.id);
}
async function csv(page,kind,text) {
    await page.locator('#np-'+kind+'-import').setInputFiles({name:kind+'.csv',mimeType:'text/csv',buffer:Buffer.isBuffer(text)?text:Buffer.from(text,'utf8')});
    await expect(page.locator('#np-btn-next')).toBeEnabled();
}
async function next(page,panel) {
    await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-'+panel)).toBeVisible();
}

test('manual glossary is editable, imports atomically and persists in the completed project',async({page})=>{
    const name=freshName('manual');await start(page,name);
    try {
        await expect(page.locator('#np-step-indicator-7')).toBeHidden();await expect(page.locator('#np-step-label')).toHaveText(/4.*5/);
        await page.locator('#np-glossary-add').click();
        const first=page.locator('#np-glossary-entries [data-wizard-entry="0"]');
        await first.locator('[data-wizard-field="term"]').fill('Shrine <literal>');await first.locator('[data-wizard-field="trans"]').fill('Temple');
        await csv(page,'glossary','Guild;Gildia\n');await expect(page.locator('#np-glossary-import-status')).toContainText('Added 1');
        await csv(page,'glossary','Guild,Duplicate\n');await expect(page.locator('#np-glossary-import-status')).toContainText('Duplicate');
        expect((await context(page)).glossary).toEqual([{term:'Shrine <literal>',trans:'Temple'},{term:'Guild',trans:'Gildia'}]);
        await first.locator('[data-wizard-field="trans"]').fill('Sanktuarium');
        await page.locator('#np-glossary-search').fill('Guild');await expect(page.locator('#np-glossary-entries [data-wizard-entry]')).toHaveCount(1);
        await page.locator('#np-glossary-entries [data-wizard-remove]').click();await page.locator('#np-glossary-search').fill('');
        await next(page,4);const id=(await draft(page)).projectId;
        await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
        expect(saved.glossary).toEqual([{term:'Shrine <literal>',trans:'Sanktuarium'}]);expect(saved.engine).toBe('');expect(saved.prompt).toBe('');expect(saved.characters).toEqual([]);
    } finally {await cleanup(page,name);}
});

test('AI characters preserve enriched identities, accept the shared CSV format and recover before mapping',async({page},info)=>{
    const name=freshName('characters'),existingId='b'.repeat(32);await start(page,name,{ai:true});
    try {
        await seedWizardContext(page,{storyContext:'Approved visual novel context',characters:[{id:existingId,name:'VNDB Alice',gender:'F',desc:'Calm and formal.',aliases:['Alice'],speakers:['Alice'],external_refs:[{namespace:'vndb',id:'c123'}]}]});
        await page.locator('#np-prompt').fill('Use the character tone and glossary.');
        await next(page,3);await page.locator('#np-engine').selectOption('workbench');
        await next(page,7);await expect(page.locator('#np-characters-entries [data-character-id="'+existingId+'"]')).toContainText('VNDB');
        await csv(page,'characters','name;gender;description\nBob;M;"Warm tone; short sentences"\nNarrator;N;Neutral narration\n');
        await expect(page.locator('#np-characters-import-status')).toContainText('Added 2');
        let records=(await context(page)).characters;
        expect(records[0]).toEqual({id:existingId,name:'VNDB Alice',gender:'F',desc:'Calm and formal.',aliases:['Alice'],speakers:['Alice'],external_refs:[{namespace:'vndb',id:'c123'}]});
        const bob=records.find(row=>row.name==='Bob');expect(bob).toEqual(expect.objectContaining({gender:'M',desc:'Warm tone; short sentences',aliases:[],speakers:[],external_refs:[]}));expect(bob.id).toMatch(/^[a-f0-9]{32}$/);
        await csv(page,'characters','Wrong,X,Bad gender\n');await expect(page.locator('#np-characters-import-status')).toContainText('M/F/N');
        expect((await context(page)).characters).toEqual(records);
        await csv(page,'characters',Buffer.from([0xff,0xfe]));await expect(page.locator('#np-characters-import-status')).toContainText('UTF-8');
        expect((await context(page)).characters).toEqual(records);
        await page.locator('#np-characters-add').click();await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-7')).toBeVisible();await expect(page.locator('#np-characters-import-status')).toContainText('name');
        const added=page.locator('#np-characters-entries [data-wizard-entry="0"]');
        await added.locator('[data-wizard-field="name"]').fill('Carla');await added.locator('[data-wizard-field="gender"]').selectOption('F');await added.locator('[data-wizard-field="desc"]').fill('Direct, confident speech.');
        await expect(page.locator('#np-characters-import-status')).toBeEmpty();
        for(const width of [1440,390,320])for(const theme of ['light','dark']) {
            await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await page.locator('.sn-project-wizard-body').evaluate(body=>body.scrollTop=0);
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await page.screenshot({path:info.outputPath('characters-'+width+'-'+theme+'.png'),animations:'disabled'});
        }
        await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();await page.reload();await page.locator('.btn-new-project').first().click();await expect(page.locator('#np-step-7')).toBeVisible();
        records=(await context(page)).characters;expect(records.find(row=>row.name==='Carla')).toEqual(expect.objectContaining({gender:'F',desc:'Direct, confident speech.'}));expect(records.find(row=>row.id===existingId).speakers).toEqual(['Alice']);
        await next(page,5);const board=page.locator('#np-character-mapping');
        const bobButton=board.locator('[data-mapping-action="character"][data-character-id="'+bob.id+'"]');await bobButton.click();
        await board.locator('.sn-cm-speaker').filter({has:page.locator('.sn-cm-speaker-connect strong').filter({hasText:/^Bob$/})}).locator('[data-mapping-action="speaker"]').click();
        await next(page,8);await next(page,4);
        const id=(await draft(page)).projectId;await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
        expect(saved.characters.find(row=>row.id===existingId)).toEqual(records.find(row=>row.id===existingId));
        expect(saved.characters.find(row=>row.id===bob.id).speakers).toEqual(['Bob']);expect(saved.characters.find(row=>row.name==='Carla').gender).toBe('F');expect(saved.story_context).toBe('Approved visual novel context');expect(saved.prompt).toBe('Use the character tone and glossary.');
    } finally {await cleanup(page,name);}
});

test('glossary pagination stays bounded, filters the entire collection and restores import data',async({page},info)=>{
    const name=freshName('pagination');await start(page,name);
    try {
        await csv(page,'glossary',Array.from({length:25},(_,index)=>'Term '+index+',Translation '+index).join('\n'));
        await expect(page.locator('#np-glossary-entries [data-wizard-entry]')).toHaveCount(20);
        const previous=page.locator('#np-glossary-pages button').nth(0),following=page.locator('#np-glossary-pages button').nth(1);
        await expect(previous).toBeDisabled();await expect(following).toBeEnabled();await following.click();
        await expect(page.locator('#np-glossary-entries [data-wizard-entry]')).toHaveCount(5);await expect(following).toBeDisabled();await expect(previous).toBeEnabled();
        await page.locator('#np-glossary-search').fill('Term 24');await expect(page.locator('#np-glossary-entries [data-wizard-entry]')).toHaveCount(1);await expect(page.locator('#np-glossary-entries [data-wizard-field="term"]')).toHaveValue('Term 24');
        await page.locator('#np-glossary-search').fill('');
        for(const width of [1440,390,320])for(const theme of ['light','dark']) {
            await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await page.locator('.sn-project-wizard-body').evaluate(body=>body.scrollTop=0);
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await page.screenshot({path:info.outputPath('glossary-'+width+'-'+theme+'.png'),animations:'disabled'});
        }
        await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();await page.reload();await page.locator('.btn-new-project').first().click();await expect(page.locator('#np-step-8')).toBeVisible();
        expect((await context(page)).glossary).toHaveLength(25);await expect(page.locator('#np-glossary-entries [data-wizard-entry]')).toHaveCount(20);
    } finally {await cleanup(page,name);}
});

test('a delayed CSV read never appends to newer approved project context',async({page})=>{
    const name=freshName('late-import');await start(page,name);
    try {
        await page.evaluate(()=>{
            const original=File.prototype.arrayBuffer;
            File.prototype.arrayBuffer=function(){return new Promise(resolve=>window.__releaseWizardCsv=async()=>resolve(await original.call(this)));};
        });
        await page.locator('#np-glossary-import').setInputFiles({name:'delayed.csv',mimeType:'text/csv',buffer:Buffer.from('Stale,Obsolete\n')});
        await expect(page.locator('#np-btn-next')).toBeDisabled();
        await seedWizardContext(page,{glossary:[{term:'Approved',trans:'Current context'}]});
        await page.evaluate(()=>window.__releaseWizardCsv());
        await expect(page.locator('#np-btn-next')).toBeEnabled();
        await expect(page.locator('#np-glossary-import-status')).toContainText('changed during import');
        expect((await context(page)).glossary).toEqual([{term:'Approved',trans:'Current context'}]);
        expect((await draft(page)).glossary).toEqual([{term:'Approved',trans:'Current context'}]);
    } finally {await cleanup(page,name);}
});
