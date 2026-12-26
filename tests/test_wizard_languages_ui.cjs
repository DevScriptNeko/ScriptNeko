'use strict';
const {test,expect}=require('@playwright/test');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {continueWizardCollections,selectWizardArchive,reloadAndResumeDraft}=require('./wizard_context_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
let sequence=0;
async function durableDraft(page) {
    return page.evaluate(()=>{
        const owner=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(owner,'wizard',1),raw=localStorage.getItem(key);
        return raw ? JSON.parse(raw).draft : null;
    });
}
async function configuration(page,id) {
    const response=await page.request.get(origin+'/api/v1/projects/'+id+'/configuration');
    expect(response.ok()).toBe(true);return await response.json();
}
async function start(page,{mobile=false,beforeOpen=null}={}) {
    if(mobile)await page.setViewportSize({width:320,height:844});
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await handleDialogs(page,dialog=>dialog.accept());
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/');
    if(beforeOpen)await beforeOpen();
    await page.locator('.btn-new-project').first().click();
    await page.locator('#np-mode-ai').check();
    await page.locator('#np-name').fill('WizardLanguages-'+Date.now()+'-'+(++sequence));
    await selectWizardArchive(page,origin,zip,'dialogue.zip');
    const [imported]=await Promise.all([
        page.waitForResponse(r=>r.request().method()==='POST'&&r.url()===origin+'/api/v1/projects/imports'),
        page.locator('#np-btn-next').click()
    ]);
    expect(imported.status()).toBe(201);
    // The upload acknowledgement precedes the project's configuration reads.
    await page.locator('#new-project-wizard[aria-busy="false"]').waitFor({state:'visible'});
    await continueWizardCollections(page);
    await expect(page.locator('#np-step-2')).toBeVisible();
    await expect(page.locator('#np-btn-next')).toBeEnabled();
    await page.locator('#np-template input[value="fixture"]').check();
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    await expect(page.locator('#np-step-6')).toBeVisible();
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    await expect(page.locator('#np-step-3')).toBeVisible();
    await basics(page);
    return (await durableDraft(page)).projectId;
}
async function basics(page) {
    for(let count=0;count<8 && !(await page.locator('#np-step-1').isVisible());count++)
        await page.locator('#np-btn-back').click();
    await expect(page.locator('#np-step-1')).toBeVisible();
}
async function ai(page,prompt='') {
    for(let count=0;count<8 && !(await page.locator('#np-step-6').isVisible());count++) {
        await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    }
    await expect(page.locator('#np-step-6')).toBeVisible();
    if(prompt)await page.locator('#np-prompt').fill(prompt);
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);
    await expect(page.locator('#np-step-3')).toBeVisible();
}
async function choose(page,role,query,tag) {
    const picker=page.locator('[data-language-for="np-'+role+'-locale"]');
    const input=picker.getByRole('combobox');await input.fill(query);
    await picker.locator('[role="option"][data-language-tag="'+tag+'"]').click();
    await expect(page.locator('#np-'+role+'-locale')).toHaveValue(tag);
}
async function review(page,prompt='') {
    await ai(page,prompt);
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
}
async function closeAndResume(page) {
    await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();
    await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
    await reloadAndResumeDraft(page,page.locator('.btn-new-project').first());
}
async function cleanup(page,id) {
    await page.unrouteAll({behavior:'wait'});
    if(id)await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',responseType:'empty',json:{delete_folder:true}}),id);
}

test('source and target search includes uncommon languages for every provider and survives reopening',async({page},info)=>{
    const commands=[];page.on('request',request=>{if(request.method()!=='GET')commands.push(new URL(request.url()).pathname);});
    const id=await start(page,{mobile:true});
    try {
        await expect(page.locator('#np-source-locale')).toHaveValue('en');await expect(page.locator('#np-target-locale')).toHaveValue('pl');
        await expect(page.locator('#np-step-1').getByRole('combobox',{name:'Source language',exact:true})).toBeVisible();
        await choose(page,'source','Japanese','ja');await choose(page,'target','Hawaiian','haw');
        await ai(page);await page.locator('#np-engine').selectOption('workbench');await basics(page);
        await choose(page,'target','ace','ace');
        await ai(page);await page.locator('#np-engine').selectOption('');await basics(page);
        await expect(page.locator('#np-target-locale')).toHaveValue('ace');
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath('wizard-language-pair-mobile.png')});
        const targetPicker=page.locator('[data-language-for="np-target-locale"]');
        await targetPicker.getByRole('combobox').fill('');
        const more=targetPicker.getByRole('button',{name:'Show more languages',exact:true});await expect(more).toBeVisible();
        const panel=await targetPicker.locator('.sn-language-panel').boundingBox();expect(panel.y).toBeGreaterThanOrEqual(0);expect(panel.y+panel.height).toBeLessThanOrEqual(844);
        await page.screenshot({path:info.outputPath('wizard-language-list-mobile.png')});
        const count=await targetPicker.getByRole('option').count();
        await more.click({delay:100});
        await expect(targetPicker.getByRole('combobox')).toBeFocused();
        expect(await targetPicker.getByRole('option').count()).toBeGreaterThan(count);
        await expect(page.locator('#np-target-locale')).toHaveValue('ace');
        await targetPicker.getByRole('combobox').fill('Hawaiian');
        await expect(page.locator('[data-language-for="np-target-locale"] [data-language-tag="haw"]')).toBeVisible();
        await page.screenshot({path:info.outputPath('wizard-language-search-mobile.png')});await page.keyboard.press('Escape');
        await page.setViewportSize({width:1440,height:1000});
        await page.screenshot({path:info.outputPath('wizard-language-pair-desktop.png')});
        await closeAndResume(page);await expect(page.locator('#np-step-1')).toBeVisible();
        await expect(page.locator('#np-source-locale')).toHaveValue('ja');await expect(page.locator('#np-target-locale')).toHaveValue('ace');
        expect((await durableDraft(page)).source_locale).toBe('ja');expect((await durableDraft(page)).target_locale).toBe('ace');
        await choose(page,'target','pt-BR','pt-BR');await review(page);
        await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        const saved=await configuration(page,id);expect(saved.source_locale).toBe('ja');expect(saved.target_locale).toBe('pt-BR');
        expect(commands.filter(url=>url==='/api/v1/projects/imports')).toHaveLength(1);
        expect(commands.some(url=>/jobs|queue-start|translation-attempt|chat/.test(url))).toBe(false);
    } finally {await cleanup(page,id);}
});

test('a committed configuration with a lost reply retries the frozen language intent once',async({page})=>{
    const id=await start(page);let patches=0,dropped=false;
    try {
        await choose(page,'source','Japanese','ja');await choose(page,'target','German','de');await review(page);
        await page.route('**/api/v1/projects/'+id+'/configuration',async route=>{
            if(route.request().method()!=='PATCH')return route.continue();
            patches++;
            if(!dropped){dropped=true;await route.fetch();return route.abort('failed');}
            return route.continue();
        });
        await page.locator('#np-btn-finish').click();
        await expect(page.locator('#np-btn-finish')).toBeEnabled();await expect(page.locator('#np-finish-status')).toBeVisible();
        const pending=await durableDraft(page);expect(pending.finalization.configuration.source_locale).toBe('ja');expect(pending.finalization.configuration.target_locale).toBe('de');
        await expect(page.locator('#np-source-locale')).toBeDisabled();await expect(page.locator('#np-target-locale')).toBeDisabled();
        await closeAndResume(page);await expect(page.locator('#np-step-4')).toBeVisible();
        await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        expect(patches).toBe(1);const saved=await configuration(page,id);expect(saved.source_locale).toBe('ja');expect(saved.target_locale).toBe('de');
    } finally {await cleanup(page,id);}
});

test('recovering a version seven pending command keeps local text and reviews saved language configuration',async({page})=>{
    const id=await start(page);let writes=0;
    try {
        await review(page,'Retain these local instructions');await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();
        await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        await page.evaluate(()=>{
            const owner=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(owner,'wizard',1),record=JSON.parse(localStorage.getItem(key));
            const {source_locale,target_locale,importKinds,graphicsCount,dialogueCount,automation,videoSelection,...draft}=record.draft;
            record.draft=draft;record.version=7;
            if(draft.uploadIntent){const {name,folder,sha256}=draft.uploadIntent;draft.uploadIntent={name,folder,sha256};}
            // The ordinary import also persists the disabled native picker.
            // Version seven predates its schema-three import scope fields.
            if(draft.pluginDrafts.game_assets?.data){
                const {import_kinds,...native}=draft.pluginDrafts.game_assets.data;
                draft.pluginDrafts.game_assets.data={...native,schema_version:2};
            }
            draft.finalization={stage:'configuration',revision:draft.configurationRevision,members:[],accessPlan:{mode:'private',linkDays:30,tunnelRequested:false},
                configuration:{templates:draft.templates,engine:'',prompt:'Obsolete command',prompt_mode:'custom',glossary:[],characters:[],story_context:''}};
            localStorage.setItem(key,JSON.stringify(record));
        });
        page.on('request',request=>{if(request.method()==='PATCH'&&request.url().endsWith('/configuration'))writes++;});
        await reloadAndResumeDraft(page,page.locator('.btn-new-project').first());
        await expect(page.locator('#np-migration-review')).toBeVisible();
        expect((await durableDraft(page)).prompt).toBe('Retain these local instructions');expect(writes).toBe(0);
        await page.locator('#np-review-migration').click();await expect(page.locator('#np-migration-review')).toBeHidden();
        expect((await durableDraft(page)).finalization).toBeNull();expect(writes).toBe(0);
        await expect(page.locator('#np-source-locale')).toHaveValue('en');await expect(page.locator('#np-target-locale')).toHaveValue('pl');
    } finally {await cleanup(page,id);}
});

test('a server draft restores its saved language pair after the browser draft is removed',async({page})=>{
    const id=await start(page),name=(await durableDraft(page)).name;
    try {
        await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();
        await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        await page.evaluate(async id=>{
            const path='/api/v1/projects/'+id+'/configuration',saved=await scriptNekoApi.request(path);
            await scriptNekoApi.request(path,{method:'PATCH',json:{revision:saved.revision,templates:['fixture'],source_locale:'sr-Latn',target_locale:'haw'}});
            const owner=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(owner,'wizard',1);localStorage.removeItem(key);
        },id);
        await page.reload();
        const [configurationRead]=await Promise.all([
            page.waitForResponse(r=>r.request().method()==='GET'&&r.url()===origin+'/api/v1/projects/'+id+'/configuration'),
            page.locator('.draft-section').filter({hasText:name}).locator('[data-project-action="resume-draft"]').click()
        ]);
        expect(configurationRead.status()).toBe(200);
        expect(await configurationRead.json()).toMatchObject({id,source_locale:'sr-Latn',target_locale:'haw'});
        await page.locator('#new-project-wizard[aria-busy="false"]').waitFor({state:'visible'});
        await expect(page.locator('#np-step-2')).toBeVisible();
        await expect(page.locator('#np-source-locale')).toHaveValue('sr-Latn');await expect(page.locator('#np-target-locale')).toHaveValue('haw');
        const restored=await durableDraft(page);expect(restored.source_locale).toBe('sr-Latn');expect(restored.target_locale).toBe('haw');
    } finally {await cleanup(page,id);}
});

test('a catalogue failure retains the language pair and retry supports keyboard selection',async({page})=>{
    let catalogueRequests=0,allowCatalogue=false;
    const id=await start(page,{beforeOpen:()=>page.route('**/static/data/translation-languages.json',route=>{
        catalogueRequests++;
        return allowCatalogue ? route.continue() : route.fulfill({status:503,contentType:'application/json',body:'{}'});
    })});
    try {
        const source=page.locator('[data-language-for="np-source-locale"]'),input=source.getByRole('combobox');
        await input.fill('Japanese');
        await expect(source.getByRole('button',{name:'Try again',exact:true})).toBeVisible();
        await expect(source.getByRole('option')).toHaveCount(0);
        await expect(page.locator('#np-source-locale')).toHaveValue('en');await expect(page.locator('#np-target-locale')).toHaveValue('pl');
        const failedAttempts=catalogueRequests;allowCatalogue=true;
        const [catalogue]=await Promise.all([
            page.waitForResponse(r=>r.request().method()==='GET'&&r.url()===origin+'/static/data/translation-languages.json'),
            source.getByRole('button',{name:'Try again',exact:true}).click({delay:100})
        ]);
        expect(catalogue.status()).toBe(200);
        // The picker indexes the catalogue in batches and hides its list while loading.
        await source.getByRole('listbox').waitFor({state:'visible'});
        await expect(source.locator('[role="option"][data-language-tag="ja"]')).toBeVisible();
        await expect(input).toBeFocused();
        await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
        await expect(page.locator('#np-source-locale')).toHaveValue('ja');await expect(input).toHaveAttribute('aria-expanded','false');
        const target=page.locator('[data-language-for="np-target-locale"]').getByRole('combobox');
        await target.fill('pt-BR');
        await expect(page.locator('[data-language-for="np-target-locale"] [role="option"][data-language-tag="pt-BR"]')).toBeVisible();
        await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
        await expect(page.locator('#np-target-locale')).toHaveValue('pt-BR');expect(catalogueRequests).toBe(failedAttempts+1);
        await target.focus();await page.keyboard.press('ArrowDown');await expect(target).toHaveAttribute('aria-expanded','true');await page.keyboard.press('Escape');
        await expect(target).toHaveAttribute('aria-expanded','false');await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
        await page.keyboard.press('Escape');await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        const saved=await durableDraft(page);expect(saved.source_locale).toBe('ja');expect(saved.target_locale).toBe('pt-BR');
    } finally {await cleanup(page,id);}
});

test('an editable version seven browser draft keeps the saved project pair and local instructions',async({page})=>{
    const id=await start(page);
    try {
        await review(page,'Keep legacy local instructions');
        await page.locator('#new-project-wizard > .sn-project-wizard .modal-close').click();
        await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        await page.evaluate(async id=>{
            const path='/api/v1/projects/'+id+'/configuration',current=await scriptNekoApi.request(path);
            const saved=await scriptNekoApi.request(path,{method:'PATCH',json:{revision:current.revision,templates:['fixture'],source_locale:'sr-Latn',target_locale:'haw'}});
            const owner=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(owner,'wizard',1),record=JSON.parse(localStorage.getItem(key));
            const {source_locale,target_locale,importKinds,graphicsCount,dialogueCount,automation,videoSelection,...draft}=record.draft;
            record.draft=draft;record.version=7;
            if(draft.uploadIntent){const {name,folder,sha256}=draft.uploadIntent;draft.uploadIntent={name,folder,sha256};}
            if(draft.pluginDrafts.game_assets?.data){
                const {import_kinds,...native}=draft.pluginDrafts.game_assets.data;
                draft.pluginDrafts.game_assets.data={...native,schema_version:2};
            }
            record.draft.configurationRevision=saved.revision;localStorage.setItem(key,JSON.stringify(record));
        },id);
        await reloadAndResumeDraft(page,page.locator('.btn-new-project').first());
        await expect(page.locator('#np-step-4')).toBeVisible();await expect(page.locator('#np-migration-review')).toBeHidden();
        await expect(page.locator('#np-source-locale')).toHaveValue('sr-Latn');await expect(page.locator('#np-target-locale')).toHaveValue('haw');
        await expect(page.locator('#np-prompt')).toHaveValue('Keep legacy local instructions');
        await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        const saved=await configuration(page,id);expect(saved.source_locale).toBe('sr-Latn');expect(saved.target_locale).toBe('haw');expect(saved.prompt).toBe('Keep legacy local instructions');
    } finally {await cleanup(page,id);}
});
