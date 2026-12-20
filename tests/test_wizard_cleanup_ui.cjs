'use strict';
// Real disposable host, synthetic source files only. No game reads or paid calls.
const {test,expect}=require('./editor_ui_public.cjs');
const {randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const sample={name:'dialogue.json',mimeType:'application/json',buffer:Buffer.from('{"entries":[{"id":"one","text":"A new story begins."}]}')};
async function start(page,language='en'){
 const errors=[],dialogs=[],requests=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('dialog',async d=>{dialogs.push(d.message());await d.dismiss();});
 await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
 await page.request.get(origin+'/__fixture_login',{maxRedirects:0});await page.goto(origin+'/');
 page.on('request',r=>{if(['POST','PUT','PATCH','DELETE'].includes(r.method())){let body=null;try{body=r.postDataJSON();}catch{}requests.push({method:r.method(),path:new URL(r.url()).pathname,body});}});
 await expect(page.locator('.btn-new-project').first()).toBeVisible();
 return {errors,dialogs,requests};
}
async function next(page){const before=await page.locator('#new-project-wizard .editor-step.active').getAttribute('id');await page.locator('#np-btn-next').click();await expect.poll(()=>page.locator('#new-project-wizard .editor-step.active').getAttribute('id')).not.toBe(before);}
async function begin(page,ai=false){
 await page.locator('.btn-new-project').first().click();await page.locator('#np-name').fill('Wizard cleanup '+randomUUID());
 if(ai)await page.locator('#np-mode-ai').check();
 await next(page);await expect(page.locator('#np-step-10')).toBeVisible();
}
async function manualImport(page){
 await page.locator('#np-source-manual').click();await page.locator('#np-import-files').setInputFiles(sample);
 await expect(page.locator('#np-zip-filename')).toHaveClass(/selected/);await next(page);
 await expect(page.locator('#np-step-2')).toBeVisible();await page.locator('#np-template input[value="fixture"]').check();await next(page);
}
async function finish(page){
 for(let i=0;i<10 && !(await page.locator('#np-step-4').isVisible());i++)await next(page);
 await expect(page.locator('#np-step-4')).toBeVisible();await page.locator('#np-btn-finish').click();
 await expect(page.locator('#np-result-dialog')).toBeVisible();
 await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
 return page.evaluate(()=>wizardProjectId);
}

test('source switch preserves selection and uses one compact panel in both themes',async({page},info)=>{
 const {errors,dialogs,requests}=await start(page,'pl');await begin(page);
 await expect(page.locator('.sn-wizard-brand')).toHaveCount(0);
 await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(3);
 await page.setViewportSize({width:1366,height:768});
 expect(await page.locator('#np-library-list').evaluate(list=>list.querySelector('.sn-game-library-game:last-child').getBoundingClientRect().bottom<=list.getBoundingClientRect().bottom+1)).toBe(true);
 await expect(page.locator('#np-game-library')).toBeVisible();await expect(page.locator('#np-manual-source')).toBeHidden();
 await page.locator('#np-source-manual').click();await expect(page.locator('#np-game-library')).toBeHidden();
 await expect(page.locator('#np-manual-source')).toBeVisible();
 await page.locator('#np-import-files').setInputFiles(sample);await expect(page.locator('#np-zip-filename')).toHaveClass(/selected/);
 const selected=await page.locator('#np-zip-filename').textContent();
 await page.locator('#np-source-library').click();await expect(page.locator('#np-zip-filename')).toHaveText(selected);
 await page.locator('#np-source-manual').click();await expect(page.locator('#np-zip-filename')).toHaveText(selected);
 expect(requests.filter(r=>r.method==='POST' && /\/imports$/.test(r.path))).toHaveLength(0);
 for(const viewport of [{width:1366,height:768},{width:390,height:844}])for(const theme of ['light','dark']){
  await page.setViewportSize(viewport);await page.evaluate(async theme=>{document.documentElement.dataset.theme=theme;await document.fonts.ready;},theme);
  for(const source of ['library','manual']){
   await page.locator('#np-source-'+source).click();
   const geometry=await page.locator('.sn-project-wizard').evaluate(modal=>{const footer=modal.querySelector('.sn-project-wizard-footer').getBoundingClientRect(),body=modal.querySelector('.sn-project-wizard-body');return {right:modal.getBoundingClientRect().right,bottom:footer.bottom,overflow:body.scrollWidth>body.clientWidth+1,page:document.documentElement.scrollWidth>innerWidth+1};});
   expect(geometry.right).toBeLessThanOrEqual(viewport.width+1);expect(geometry.bottom).toBeLessThanOrEqual(viewport.height+1);expect(geometry.overflow||geometry.page).toBe(false);
   await page.screenshot({path:info.outputPath(source+'-'+theme+'-'+viewport.width+'.png'),animations:'disabled'});
  }
 }
 expect(errors).toEqual([]);expect(dialogs).toEqual([]);
});

test('blank instructions inherit global defaults; no provider remains explicitly deferred and creates no AI requests',async({page},info)=>{
 const {errors,dialogs,requests}=await start(page);
 const instruction='Shared default: preserve meaning and terminology.';
 await page.evaluate(async instruction=>{const p='/api/v1/settings/global',v=await scriptNekoApi.request(p);await scriptNekoApi.request(p,{method:'PATCH',json:{revision:v.revision,operation_id:scriptNekoApi.operationId(),values:{default_project_prompt:instruction}}});},instruction);
 await begin(page,true);await manualImport(page);await expect(page.locator('#np-step-6')).toBeVisible();
 await expect(page.locator('#np-prompt')).toHaveValue('');await expect(page.locator('#np-preset-select')).toHaveValue('');
 await next(page);await expect(page.locator('#np-step-3')).toBeVisible();await expect(page.locator('#np-engine')).toHaveValue('');
 await expect(page.locator('#np-ai-deferred')).toBeVisible();
 const id=await finish(page);await expect(page.locator('#np-result-ai-deferred')).toBeVisible();
 await expect(page.locator('#np-result-open')).toHaveAttribute('href',new RegExp('project_id='+id+'$'));
 const configuration=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
 expect(configuration.prompt_mode).toBe('default');expect(configuration.prompt).toBe('');expect(configuration.default_project_prompt).toBe(instruction);expect(configuration.engine).toBe('');
 expect(requests.some(r=>r.method==='POST' && /\/ai-|\/translation\/jobs|\/translate/.test(r.path))).toBe(false);
 expect(requests.some(r=>r.method==='POST' && /\/share-link$/.test(r.path))).toBe(false);
 await page.screenshot({path:info.outputPath('project-created.png'),animations:'disabled'});
 expect(errors).toEqual([]);expect(dialogs).toEqual([]);
});

test('custom instructions are preserved; success opens the created project',async({page})=>{
 const {errors,dialogs}=await start(page);await begin(page,true);await manualImport(page);
 await page.locator('#np-prompt').fill('Use concise, natural dialogue and keep item names consistent.');
 const id=await finish(page);const config=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
 expect(config.prompt_mode).toBe('custom');expect(config.prompt).toBe('Use concise, natural dialogue and keep item names consistent.');
 await page.locator('#np-result-open').click();await expect(page).toHaveURL(new RegExp('project_id='+id));
 await page.waitForFunction(()=>document.documentElement.dataset.editorReady==='true');
 expect(errors).toEqual([]);expect(dialogs).toEqual([]);
});

test('administrator can cancel or confirm project deletion without activating its editor link',async({page})=>{
 const {errors,dialogs,requests}=await start(page);await begin(page);await manualImport(page);
 const id=await finish(page);await page.locator('#np-result-close').click();
 const card=page.locator('.project-section[data-project-id="'+id+'"]');await expect(card).toBeVisible();
 await card.locator('[data-project-action="delete"]').click();await expect(page.locator('.sn-confirm-dialog[open]')).toBeVisible();
 await page.locator('.sn-confirm-dialog[open] .sn-dialog-actions button').first().click();
 expect(requests.filter(r=>r.method==='DELETE' && r.path==='/api/v1/projects/'+id)).toHaveLength(0);await expect(card).toBeVisible();
 await card.locator('[data-project-action="delete"]').click();
 const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/projects/'+id && r.request().method()==='DELETE');
 await page.locator('.sn-confirm-dialog[open] .sn-dialog-actions button').last().click();expect((await response).status()).toBe(204);
 await expect(card).toHaveCount(0);expect(new URL(page.url()).pathname).toBe('/');
 expect(requests.find(r=>r.method==='DELETE' && r.path==='/api/v1/projects/'+id).body).toEqual({delete_folder:false});
 expect(errors).toEqual([]);expect(dialogs).toEqual([]);
});

test('general settings has no redundant shortcut cards and the basics card has no gradient',async({page})=>{
 const {errors}=await start(page);
 await page.evaluate(()=>{openSettings();switchSettingsTab(null,'general');});
 await expect(page.locator('.sn-settings-shortcuts')).toHaveCount(0);
 await page.evaluate(()=>closeSettings());await page.locator('.btn-new-project').first().click();
 expect(await page.locator('.sn-wizard-basics-card').evaluate(el=>getComputedStyle(el).backgroundImage)).toBe('none');
 expect(errors).toEqual([]);
});
