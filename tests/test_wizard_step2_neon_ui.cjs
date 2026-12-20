'use strict';
// Fresh HTTP fixture: tiny synthetic installations and files, no provider calls.
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {randomUUID,createHash}=require('node:crypto'),fs=require('node:fs/promises'),path=require('node:path');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN,BASE='/api/v1/local-game-library';
const json={name:'dialogue.json',mimeType:'application/json',buffer:Buffer.from('{"entries":[{"id":"one","text":"Hello"}]}')};
const zip={name:'dialogue.zip',mimeType:'application/zip',buffer:Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64')};
async function start(page,{language='en',empty=false,unavailable=false,unverified=false,needsLanguageChoice=false}={}){
 const errors=[],commands=[],dialogs=[];page.on('pageerror',error=>errors.push(error.message));
 await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
 if(empty)await page.route('**'+BASE+'/scan',route=>route.fulfill({json:{success:true,items:[],diagnostics:[]}}));
 if(unavailable)await page.route('**'+BASE+'/capabilities',route=>route.fulfill({json:{success:true,available:false,stores:[]}}));
 if(unverified||needsLanguageChoice)await page.route('**/api/v1/game-assets/profiles',async route=>{const response=await route.fetch(),body=await response.json();
  if(unverified)body.items=body.items.map(item=>({...item,sources:item.sources.map(source=>({...source,sha256:null}))}));
  // A verified multilingual recipe waits for a compatible source language before auto-import.
  if(needsLanguageChoice)body.items.find(item=>item.profile_id==='fixture:library').source_locales=['ja','fr'];
  await route.fulfill({response,json:body});});
 await handleDialogs(page,dialog=>{dialogs.push(dialog.message());return dialog.accept();});
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
 page.on('request',request=>{if(['POST','PUT','PATCH','DELETE'].includes(request.method()))commands.push({method:request.method(),path:new URL(request.url()).pathname});});
 await page.locator('.btn-new-project').first().click();await page.locator('#np-name').fill('Neon-'+randomUUID());
 await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-10')).toBeVisible();
 await expect(page.locator('#np-choose-input')).toBeEnabled();
 if(unavailable || empty)await expect(page.locator('#np-library-status')).toContainText(unavailable?'unavailable':'No installed');
 else await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(3);
 return {errors,commands,dialogs};
}
async function settled(page){await expect(page.locator('#np-input-controls')).toHaveAttribute('aria-busy','false');await expect(page.locator('#np-btn-next')).toBeEnabled();}
async function selectInstalled(page){
 await page.locator('#np-library-list').getByRole('button',{name:/Fixture library game/}).click();
 await expect(page.locator('#np-game-enabled')).toBeChecked();
}
async function selectManualFile(page){
 await page.locator('#np-source-manual').click();
 await expect(page.locator('#np-source-manual')).toHaveAttribute('aria-pressed','true');
 await page.locator('#np-import-files').setInputFiles(json);await settled(page);
 await expect(page.locator('#np-zip-filename')).toHaveText('Selected source files: 1 · Skipped: 0');
}
async function numbers(page){return page.locator('.sn-project-wizard-progress .step:not([hidden]) .step-icon').allTextContents();}
function imports(commands){return commands.filter(item=>item.method==='POST'&&(item.path===BASE+'/imports'||item.path==='/api/v1/projects/imports'));}

test('confirmed installed recipe skips formats, renumbers progress and revisits Files without a duplicate import',async({page},info)=>{
 const {errors,commands,dialogs}=await start(page);await expect(page.locator('#np-step-indicator-2')).toBeVisible();
 const [imported]=await Promise.all([
  page.waitForResponse(response=>new URL(response.url()).pathname===BASE+'/imports'&&response.request().method()==='POST'),
  selectInstalled(page)
 ]);
 expect([200,202]).toContain(imported.status());
 expect(imported.request().postDataJSON().selection_id).toMatch(/^[a-f0-9]{32}$/);
 expect(await imported.json()).toMatchObject({source_transport:'library',requires_upload:false});
 await expect(page.locator('#np-step-8')).toBeVisible({timeout:20000});await expect(page.locator('#np-step-indicator-2')).toBeHidden();
 await settled(page);expect(await numbers(page)).toEqual(['1','2','3','4']);
 await expect(page.locator('#np-step-indicator-8 .step-icon')).toHaveText('3');
 const evidence=await page.evaluate(async()=>{const base='/api/v1/projects/'+wizardProjectId;return {id:wizardProjectId,configuration:await scriptNekoApi.request(base+'/configuration'),files:await scriptNekoApi.request(base+'/files'),graphics:await scriptNekoApi.request(base+'/graphics')};});
 expect(evidence.configuration.templates.length).toBeGreaterThan(0);expect(evidence.files.files).toHaveLength(1);expect(evidence.graphics.total).toBe(1);
 await page.locator('#np-btn-back').click();await expect(page.locator('#np-step-10')).toBeVisible();
 await expect(page.locator('#np-step-label')).toContainText('Step 2');await expect(page.locator('#np-input-clear')).toBeDisabled();
 await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-8')).toBeVisible();
 expect(imports(commands)).toHaveLength(1);expect(dialogs).toEqual([]);expect(errors).toEqual([]);
 await fs.writeFile(info.outputPath('recognized-import-proof.json'),JSON.stringify({project_id:evidence.id,templates:evidence.configuration.templates,dialogue_files:evidence.files.files.length,graphics:evidence.graphics.total,imports:imports(commands)},null,2));
});

test('clearing a confirmed selection restores formats and a manual source replaces the old game safely',async({page})=>{
 const {errors,commands}=await start(page,{needsLanguageChoice:true});await selectInstalled(page);await settled(page);
 await expect(page.locator('#np-library-list [aria-pressed="true"]')).toHaveCount(1);
 await expect(page.locator('#np-step-indicator-2')).toBeHidden();
 await page.locator('#np-input-clear').click();await expect(page.locator('#np-game-enabled')).not.toBeChecked();
 await expect(page.locator('#np-step-indicator-2')).toBeVisible();await expect(page.locator('#np-input-clear')).toBeHidden();
 await expect(page.locator('#np-library-list [aria-pressed="true"]')).toHaveCount(0);
 await selectManualFile(page);await expect(page.locator('#np-step-indicator-2')).toBeVisible();
 expect(imports(commands)).toEqual([]);expect(errors).toEqual([]);
});

test('a tentative unverified recipe keeps formats visible and does not import without an explicit choice',async({page})=>{
 const {errors,commands,dialogs}=await start(page,{unverified:true});
 await page.locator('#np-import-files').setInputFiles([{name:'scene.int',mimeType:'application/octet-stream',buffer:Buffer.from('scene')},{name:'image.int',mimeType:'application/octet-stream',buffer:Buffer.from('image')}]);await settled(page);
 await expect(page.locator('#np-game-detection-status')).toContainText('not confirmed');await expect(page.locator('#np-game-enabled')).not.toBeChecked();
 await expect(page.locator('#np-step-indicator-2')).toBeVisible();await page.locator('#np-btn-next').click();
 await expect(page.locator('#np-step-10')).toBeVisible();expect(imports(commands)).toEqual([]);await expect(page.locator('#np-feedback[role=alert]')).toBeVisible();expect(dialogs).toEqual([]);expect(errors).toEqual([]);
});

for(const kind of ['plain','zip','folder'])test('manual '+kind+' imports preserve source bytes and keep the format step',async({page},info)=>{
 const {errors,commands,dialogs}=await start(page);
 await page.locator('#np-source-manual').click();
 await expect(page.locator('#np-input-picker button:visible')).toHaveCount(2);
 await expect(page.locator('#np-game-file-list')).toBeHidden();
 let source=kind==='zip'?zip:json;
 if(kind==='folder'){source=info.outputPath('Synthetic Game');await fs.mkdir(source,{recursive:true});await fs.writeFile(path.join(source,'dialogue.json'),json.buffer);}
 const chooser=page.waitForEvent('filechooser');await page.locator(kind==='folder'?'#np-input-pick-directory':'#np-input-pick-files').click();await (await chooser).setFiles(source);await settled(page);
 await expect(page.locator('#np-step-indicator-2')).toBeVisible();
 const response=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/projects/imports'&&response.request().method()==='POST');
 await page.locator('#np-btn-next').click();const result=await response,receipt=await result.json();expect(result.status()).toBe(201);
 await expect(page.locator('#np-step-2')).toBeVisible();expect(receipt.files).toEqual(['dialogue.json']);
 await page.locator('#np-template input[value="fixture"]').check();await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-8')).toBeVisible();
 await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-4')).toBeVisible();await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
 const evidence=await page.evaluate(async id=>{const base='/api/v1/projects/'+id,sources=await scriptNekoApi.request(base+'/recipe-sources'),sample=await scriptNekoApi.request(base+'/recipe-sources/content?source_key=dialogue.json');
  const synced=await scriptNekoApi.request(base+'/document-sync',{method:'POST',json:{sources:[{source_key:'dialogue.json'}]}}),file=await scriptNekoApi.request(base+'/files');
  const entries=await scriptNekoApi.request(base+'/documents/'+synced.results[0].document_id+'/entries?limit=10&offset=0');return {sources,sample,synced,file,entries};},receipt.project.id);
 expect(evidence.sources.files).toEqual(['dialogue.json']);expect(evidence.sample.sha256).toBe(createHash('sha256').update(json.buffer).digest('hex'));
 expect(evidence.synced.results[0]).toEqual(expect.objectContaining({status:'synchronized',count:1}));expect(evidence.file.files).toHaveLength(1);
 expect(evidence.entries.dialogues).toHaveLength(1);expect(evidence.entries.dialogues[0].source_text).toBe('Hello');
 await fs.writeFile(info.outputPath('manual-import-proof.json'),JSON.stringify({kind,project_id:receipt.project.id,source_files:evidence.sources.files,source_sha256:evidence.sample.sha256,parsed_files:evidence.file.files.length,parsed_dialogues:evidence.entries.dialogues.length,text:evidence.entries.dialogues[0].source_text},null,2));
 expect(imports(commands)).toHaveLength(1);expect(commands.some(item=>item.path===BASE+'/imports')).toBe(false);
 await expect(page.locator('#np-result-dialog')).toBeVisible();expect(dialogs).toEqual([]);expect(errors).toEqual([]);
});

test('inline search, store filtering and scan remain functional; empty and unavailable states permit manual intake',async({page})=>{
 const {errors}=await start(page);await page.locator('#np-library-store').selectOption('steam');await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(1);
 await page.locator('#np-library-search').fill('missing title');await expect(page.locator('#np-library-status')).toContainText('No games match');
 await page.locator('#np-library-search').fill('');await page.locator('#np-library-store').selectOption('all');
 await page.locator('#np-library-refresh').click();await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(3);
 await expect(page.locator('.sn-game-library-cover.has-image')).toHaveCount(2);expect(errors).toEqual([]);
});
test('Escape cancels a late library detection while keeping the parent wizard and manual intake available',async({page})=>{
 const {errors,commands}=await start(page);let release,accept;
 const gate=new Promise(resolve=>release=resolve),accepted=new Promise(resolve=>accept=resolve);
 await page.route('**'+BASE+'/detections',async route=>{const response=await route.fetch();accept(await response.json());await gate;await route.fulfill({response});});
 await page.locator('#np-library-list').getByRole('button',{name:/Fixture library game/}).click();const begun=await accepted;
 await page.keyboard.press('Escape');await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
 await expect(page.locator('#np-library-list')).toBeVisible();await expect(page.locator('#np-choose-input')).toBeEnabled();
 const cancelled=page.waitForResponse(response=>new URL(response.url()).pathname===BASE+'/detections/'+begun.detection_id&&response.request().method()==='DELETE');release();expect((await cancelled).status()).toBe(200);
 await expect(page.locator('#np-game-enabled')).not.toBeChecked();expect(imports(commands)).toEqual([]);expect(errors).toEqual([]);
});
for(const condition of ['empty','unavailable'])test(condition+' library does not invent games or block manual files',async({page})=>{
 const {errors}=await start(page,{[condition]:true});await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(0);
 await selectManualFile(page);expect(errors).toEqual([]);
});

test('one selected source panel fits laptop layouts and both themes without horizontal overflow',async({page},info)=>{
 const {errors}=await start(page,{language:'pl'});const measurements=[];
 for(const viewport of [{width:1366,height:768},{width:1440,height:1000},{width:390,height:844},{width:320,height:740}])for(const theme of ['dark','light']){
  await page.setViewportSize(viewport);await page.evaluate(async theme=>{document.documentElement.dataset.theme=theme;await document.fonts.ready;},theme);
  await page.locator('.sn-project-wizard-body').evaluate(node=>node.scrollTop=0);
  const value=await page.locator('#np-step-10').evaluate(step=>{const rect=node=>{const r=node.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height};};
   const body=step.closest('.sn-project-wizard-body');return {viewport:{width:innerWidth,height:innerHeight},theme:document.documentElement.dataset.theme,
    library:rect(step.querySelector('#np-game-library')),manual:rect(step.querySelector('.sn-wizard-manual-panel')),footer:rect(document.querySelector('.sn-project-wizard-footer')),
    body:{...rect(body),scrollWidth:body.scrollWidth,clientWidth:body.clientWidth,scrollHeight:body.scrollHeight,clientHeight:body.clientHeight},pageOverflow:document.documentElement.scrollWidth>innerWidth+1};});
  measurements.push(value);await fs.writeFile(info.outputPath('layout-measurements.json'),JSON.stringify(measurements,null,2));expect(value.pageOverflow).toBe(false);expect(value.body.scrollWidth).toBeLessThanOrEqual(value.body.clientWidth+1);expect(value.footer.bottom).toBeLessThanOrEqual(viewport.height+1);
  expect(value.library.width).toBeGreaterThan(0);expect(value.manual.width).toBe(0);
  if(viewport.width>900)expect(value.body.scrollHeight).toBeLessThanOrEqual(value.body.clientHeight+1);
  await expect(page.locator('#np-game-file-list')).toBeHidden();await page.screenshot({path:info.outputPath('step2-'+viewport.width+'-'+theme+'.png'),animations:'disabled'});
 }
 await fs.writeFile(info.outputPath('layout-measurements.json'),JSON.stringify(measurements,null,2));expect(errors).toEqual([]);
});
