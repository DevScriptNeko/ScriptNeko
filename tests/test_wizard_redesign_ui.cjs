'use strict';
// Real disposable HTTP imports of a tiny synthetic JSON; never open game files,
// call a model, or change the running installation and its settings.
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {randomUUID}=require('node:crypto');
const fs=require('node:fs/promises');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const json={name:'dialogue.json',mimeType:'application/json',
    buffer:Buffer.from(JSON.stringify({entries:[{id:'one',text:'Hello, Alice!'}]}))};
const panel=id=>'#np-step-'+id;
async function draft(page){
    return page.evaluate(()=>{
        const owner=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(owner,'wizard',1);
        const raw=localStorage.getItem(key);return raw?JSON.parse(raw).draft:null;
    });
}
async function start(page,{language='en',ai=false,emptyFormats=false}={}){
    const errors=[],commands=[],dialogs=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    // No profile is required for an ordinary JSON import. Keep engine code and
    // unrelated game discovery outside this UI acceptance scenario.
    await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:[]}}));
    if(emptyFormats)await page.route('**/api/v1/recipes',route=>route.fulfill({json:{success:true,templates:[]}}));
    await handleDialogs(page,async dialog=>{dialogs.push(dialog.message());await dialog.accept();});
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
    page.on('request',request=>{
        const path=new URL(request.url()).pathname;
        // The inline library reads local inventory with POST; it does not
        // create/import a project or dispatch a provider request.
        if(path.startsWith('/api/v1/') && path!=='/api/v1/local-game-library/scan' && !['GET','HEAD','OPTIONS'].includes(request.method()))
            commands.push({method:request.method(),path});
    });
    await page.locator('.btn-new-project').first().click();
    await expect(page.locator(panel(1))).toBeVisible();await expect(page.locator('#np-btn-next')).toBeEnabled();
    if(ai)await page.locator('#np-mode-ai').check();
    return {errors,commands,dialogs};
}
async function next(page,id){
    await expect(page.locator('#np-btn-next')).toBeEnabled();await page.locator('#np-btn-next').click();
    await expect(page.locator(panel(id))).toBeVisible();
    await expect(page.locator('.sn-project-wizard-progress [aria-current="step"]')).toHaveCount(1);
    await expect(page.locator('#np-step-indicator-'+id)).toHaveAttribute('aria-current','step');
}
async function files(page,name){
    await page.locator('#np-name').fill(name);await next(page,10);
    await page.locator('#np-import-files').setInputFiles(json);
    await expect(page.locator('#np-zip-filename')).toHaveClass(/selected/);
    await expect(page.locator('#np-btn-next')).toBeEnabled();
}
async function importJson(page){
    const imported=page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname==='/api/v1/projects/imports');
    await next(page,2);const response=await imported,receipt=await response.json();
    expect(response.status(),JSON.stringify(receipt)).toBe(201);
    expect(receipt.files).toEqual(['dialogue.json']);
    await page.locator('#np-template input[value="fixture"]').check();return receipt;
}
async function configure(page,id){return page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);}
async function finish(page){await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/,{timeout:15000});}
function assertNoModels(commands){expect(commands.filter(item=>/jobs|queue-start|translation-attempt|chat|ai-team.*runs/.test(item.path))).toEqual([]);}

test('an empty profile list leads straight to the sample editor',async({page})=>{
    const {errors,commands,dialogs}=await start(page,{language:'pl',emptyFormats:true});
    await files(page,'Wizard-format-'+randomUUID());
    await next(page,2);
    await expect(page.locator('#np-template [data-empty-format]')).toBeVisible();
    await expect(page.locator('#np-btn-next')).toHaveText('Utwórz format z pliku');
    await page.locator('#np-btn-next').click();
    await expect(page.locator('#template-editor-modal #editor-step-1')).toBeVisible();
    await expect(page.locator('#editor-file-list option')).toHaveCount(2);
    expect(dialogs).toEqual([]);expect(errors).toEqual([]);assertNoModels(commands);
});

test('format save and rejected deletion keep feedback in the settings panel',async({page})=>{
    const dialogs=[];
    page.on('dialog',async dialog=>{dialogs.push(dialog.message());await dialog.dismiss();});
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
    await page.locator('.v3-nav [data-v3-tab=settings]').click();
    await page.locator('#settings-tab-templates').click();
    await page.locator('#settings-templates [onclick="openTemplateEditor()"]').click();
    const sample={name:'dialog.json',mimeType:'application/json',buffer:Buffer.from('[{"id":1,"text":"Hello"}]')};
    await page.locator('#sample-file-input').setInputFiles(sample);
    await page.locator('#recipe-json-id-mode').selectOption('field');
    await page.locator('#recipe-id_field').fill('/id');
    await page.locator('#recipe-text_field').fill('/text');
    await page.locator('#recipe-validate').click();
    await page.locator('#recipe-review').click();
    const name='Synthetic-'+randomUUID();
    await page.locator('#recipe-name').fill(name);
    await page.locator('#recipe-save').click();
    await expect(page.locator('#formats-feedback[role="status"]')).toHaveText('Zapisano format pliku.');
    const item=page.locator('#templates-management-list .template-assoc-item').filter({hasText:name});
    await page.route('**/api/v1/recipes/item',route=>route.request().method()==='DELETE'?
        route.fulfill({status:409,json:{success:false,error:'Nie można usunąć używanego formatu.'}}):route.continue());
    await item.locator('button').last().click();
    await page.locator('.sn-confirm-dialog[open] .sn-dialog-actions button').last().click();
    await expect(page.locator('#formats-feedback[role="alert"]')).toContainText('Nie można usunąć używanego formatu.');
    await expect(item).toBeVisible();
    expect(dialogs).toEqual([]);
});

test('missing format selection leaves visible feedback until a selection is made',async({page})=>{
    const {errors,dialogs}=await start(page,{language:'pl'});
    await files(page,'Wizard-feedback-'+randomUUID());
    await next(page,2);
    await page.locator('#np-btn-next').click();
    await expect(page.locator('#np-feedback[role="alert"]')).toContainText('Zaznacz co najmniej jeden format');
    await page.locator('#np-template input[value="fixture"]').check();
    await expect(page.locator('#np-feedback')).toBeHidden();
    expect(dialogs).toEqual([]);expect(errors).toEqual([]);
});

test('Start validates basics and reaches a separate Files screen without importing or creating a project',async({page})=>{
    const {errors,commands,dialogs}=await start(page);
    await expect(page.locator('#np-mode-manual')).toBeChecked();
    await expect(page.locator('#np-step-1 #np-input-controls')).toHaveCount(0);
    await expect(page.locator('#np-step-1 #np-game-assets')).toHaveCount(0);
    await expect(page.locator('#np-step-10 #np-input-controls')).toHaveCount(1);
    await expect(page.locator('#np-step-10 #np-game-assets')).toHaveCount(1);
    await page.locator('#np-btn-next').click();await expect(page.locator(panel(1))).toBeVisible();
    await expect(page.locator('#np-name-error')).toBeVisible();
    await expect(page.locator('#np-name')).toHaveAttribute('aria-invalid','true');
    await expect(page.locator('#np-name')).toBeFocused();
    expect(dialogs).toEqual([]);expect(commands).toEqual([]);
    const name='Wizard-redesign-start-'+randomUUID();await page.locator('#np-name').fill(name);
    const source=page.locator('[data-language-for="np-source-locale"]');
    await source.getByRole('combobox').fill('Japanese');await source.locator('[data-language-tag="ja"]').click();
    const target=page.locator('[data-language-for="np-target-locale"]');
    await target.getByRole('combobox').fill('French');await target.locator('[data-language-tag="fr"]').click();
    await next(page,10);expect(commands).toEqual([]);
    await expect.poll(async()=>(await draft(page))?.stage).toBe('files');
    expect(await draft(page)).toEqual(expect.objectContaining({name,source_locale:'ja',target_locale:'fr',projectId:''}));
    await page.locator('#np-btn-next').click();await expect(page.locator(panel(10))).toBeVisible();
    await expect(page.locator('#np-feedback[role=alert]')).toBeVisible();
    await expect(page.locator('#np-feedback')).toContainText(/folder|zip/i);
    expect(dialogs).toEqual([]);expect(commands).toEqual([]);expect(errors).toEqual([]);
});

test('Back preserves selected files and basics; reload restores Files without replaying an import',async({page},info)=>{
    const {errors,commands}=await start(page),name='Wizard-redesign-recovery-'+randomUUID();
    await files(page,name);const selected=await page.locator('#np-zip-filename').textContent();
    await page.locator('#np-import-image').uncheck();await expect(page.locator('#np-btn-next')).toBeEnabled();
    await page.locator('#np-btn-back').click();await expect(page.locator(panel(1))).toBeVisible();
    await expect(page.locator('#np-name')).toHaveValue(name);
    await next(page,10);await expect(page.locator('#np-zip-filename')).toHaveText(selected);
    await expect(page.locator('#np-import-image')).not.toBeChecked();
    expect(await page.locator('#np-import-files').evaluate(input=>input.files.length)).toBe(1);
    expect(commands).toEqual([]);
    await page.locator('#new-project-wizard > .sn-project-wizard > .modal-header .modal-close').click();
    await page.reload();await page.locator('.btn-new-project').first().click();
    await expect(page.locator(panel(10))).toBeVisible();await expect(page.locator('#np-name')).toHaveValue(name);
    await expect(page.locator('#np-import-image')).not.toBeChecked();
    expect(await page.locator('#np-import-files').evaluate(input=>input.files.length)).toBe(0);
    await expect.poll(async()=>(await draft(page))?.stage).toBe('files');
    expect(commands).toEqual([]);expect(errors).toEqual([]);
    await fs.writeFile(info.outputPath('files-recovery-proof.json'),JSON.stringify({stage:(await draft(page)).stage,import_commands:commands,selected_scope:(await draft(page)).importKinds},null,2));
});

for(const ai of [false,true])test((ai?'AI':'manual')+' path keeps Files before formats and completes without running translation',async({page},info)=>{
    const {errors,commands}=await start(page,{ai}),name='Wizard-redesign-'+(ai?'AI':'manual')+'-'+randomUUID();
    await files(page,name);expect(commands).toEqual([]);const receipt=await importJson(page),id=receipt.project.id;
    if(ai){
        await next(page,6);
        await page.locator('#np-prompt').fill('Preserve the meaning and use the project glossary.');
        await next(page,3);
        await page.locator('#np-engine').selectOption('workbench');
        await next(page,7);
    }
    await next(page,8);
    await page.locator('#np-glossary-add').click();
    const term=page.locator('#np-glossary-entries [data-wizard-entry="0"]');
    await term.locator('[data-wizard-field="term"]').fill('Alice');
    await term.locator('[data-wizard-field="trans"]').fill('Alicja');
    if(!ai){
        await expect(page.locator('#np-step-indicator-7')).toBeHidden();await expect(page.locator('#np-step-indicator-3')).toBeHidden();
    }
    await next(page,4);
    await expect(page.locator('#np-access-private')).toBeChecked();await finish(page);
    const saved=await configure(page,id),project=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id),id);
    expect(project.status).toBe('active');expect(saved.templates).toEqual(['fixture']);
    expect(saved.glossary).toEqual([{term:'Alice',trans:'Alicja'}]);expect(saved.engine).toBe(ai?'workbench':'');
    expect(saved.prompt).toBe(ai?'Preserve the meaning and use the project glossary.':'');
    expect(commands.filter(item=>item.path==='/api/v1/projects/imports')).toHaveLength(1);
    assertNoModels(commands);expect(errors).toEqual([]);
    await fs.writeFile(info.outputPath('flow-proof.json'),JSON.stringify({mode:ai?'ai':'manual',project_id:id,status:project.status,templates:saved.templates,glossary:saved.glossary,commands},null,2));
});

test('Start and Files stay inside laptop and mobile viewports with readable active steps in both themes',async({page},info)=>{
    const {errors,commands}=await start(page,{language:'pl'});await page.locator('#np-name').fill('Przykładowy projekt');
    const measurements=[];
    for(const viewport of [{width:1366,height:768},{width:390,height:844},{width:320,height:740}])for(const theme of ['light','dark']){
        await page.setViewportSize(viewport);await page.evaluate(async theme=>{document.documentElement.dataset.theme=theme;await document.fonts.ready;},theme);
        for(const stage of [1,10]){
            if(stage===10)await next(page,10);
            const body=page.locator('.sn-project-wizard-body');await body.evaluate(element=>element.scrollTop=0);
            const geometry=await page.locator('#new-project-wizard').evaluate((overlay,stage)=>{
                const rect=element=>{const r=element.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height};};
                const body=overlay.querySelector('.sn-project-wizard-body'),active=overlay.querySelector('.sn-project-wizard-progress [aria-current="step"]');
                const cards=[...overlay.querySelectorAll('#np-step-1 .sn-wizard-choice')].filter(node=>node.checkVisibility()).map(rect);
                const name=overlay.querySelector('#np-name'),nameStyle=getComputedStyle(name),nameIcon=name.closest('.sn-wizard-input-wrap').querySelector('svg');
                return {stage,viewport:{width:innerWidth,height:innerHeight},theme:document.documentElement.dataset.theme,
                    modal:rect(overlay.querySelector('.sn-project-wizard')),footer:rect(overlay.querySelector('.sn-project-wizard-footer')),
                    body:{...rect(body),scrollHeight:body.scrollHeight,clientHeight:body.clientHeight,scrollWidth:body.scrollWidth,clientWidth:body.clientWidth},
                    active:rect(active),cards,nameTextStart:name.getBoundingClientRect().left+parseFloat(nameStyle.paddingLeft)+parseFloat(nameStyle.borderLeftWidth),
                    nameIconRight:nameIcon.getBoundingClientRect().right,pageOverflow:document.documentElement.scrollWidth>innerWidth+1};
            },stage);
            measurements.push(geometry);
            expect(geometry.pageOverflow,JSON.stringify(geometry)).toBe(false);
            expect(geometry.body.scrollWidth,JSON.stringify(geometry)).toBeLessThanOrEqual(geometry.body.clientWidth+1);
            expect(geometry.modal.y).toBeGreaterThanOrEqual(0);expect(geometry.modal.bottom).toBeLessThanOrEqual(viewport.height+1);
            expect(geometry.footer.bottom).toBeLessThanOrEqual(viewport.height+1);
            expect(geometry.active.width).toBeGreaterThan(0);expect(geometry.active.x).toBeGreaterThanOrEqual(-1);
            expect(geometry.active.right).toBeLessThanOrEqual(viewport.width+1);
            if(stage===1){
                expect(geometry.cards).toHaveLength(2);
                expect(geometry.body.scrollHeight,JSON.stringify(geometry)).toBeLessThanOrEqual(geometry.body.clientHeight+1);
                expect(geometry.nameTextStart,JSON.stringify(geometry)).toBeGreaterThanOrEqual(geometry.nameIconRight+4);
                for(const card of geometry.cards){expect(card.width).toBeGreaterThan(100);expect(card.height).toBeGreaterThanOrEqual(56);}
            }
            await page.screenshot({path:info.outputPath('wizard-'+stage+'-'+viewport.width+'-'+theme+'.png'),animations:'disabled'});
            if(stage===10){await page.locator('#np-btn-back').click();await expect(page.locator(panel(1))).toBeVisible();}
        }
    }
    expect(commands).toEqual([]);expect(errors).toEqual([]);
    await fs.writeFile(info.outputPath('layout-measurements.json'),JSON.stringify(measurements,null,2));
});
