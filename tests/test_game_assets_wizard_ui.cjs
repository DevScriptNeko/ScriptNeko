'use strict';
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
const {test,expect}=require('@playwright/test');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const path=require('node:path');
const origin=process.env.SCRIPTNEKO_GAME_ASSETS_UI_ORIGIN;
// Invented JSON/hex archive, decoded by the fixture's public-SDK plugin. The
// whole native workflow remains real; no game installation is a prerequisite.
const archive=Buffer.from(JSON.stringify(Object.fromEntries(Array.from({length:271},(_,index)=>[
 index===0?'BAD_01.cst':'SCENE_'+String(index).padStart(3,'0')+'.cst',
 Buffer.from(JSON.stringify([{speaker:'Synthetic narrator',text:'Synthetic dialogue '+index,command:7}])).toString('hex'),
]))));
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
async function start(page,dialogs=[]) {
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 await handleDialogs(page,dialog=>{dialogs.push(dialog.message());return dialog.accept();});
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
 await page.locator('.btn-new-project').first().click();
 await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
}

test('wizard shows the required source locale and blocks an incompatible dialogue before upload',async({page})=>{
 const dialogs=[];await start(page,dialogs);
 await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({status:200,json:{items:[{
  profile_id:'wizard_native:scene',version:'1.0.0',name:'Russian fixture',engine:'Synthetic',edition:'Owned',source_locales:['ru'],
  sources:[{name:'scene.int',archive:{codec_id:'wizard_native:archive',version:'1.0.0'},rules:[]}],availability:{read:true,write:true}
 }]}}));
 await page.evaluate(()=>window.ScriptNekoGameAssets.reset());
 await page.locator('#np-name').fill('LanguageGuard-'+Date.now());await enterWizardFiles(page);
 await page.locator('#np-source-manual').click();
 await expect(page.locator('#np-game-assets')).toBeVisible({timeout:30000});
 await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').check();
 await expect(page.locator('#np-game-profile option[value="wizard_native:scene"]')).toHaveCount(1,{timeout:30000});
 await page.locator('#np-game-profile').selectOption('wizard_native:scene');
 await expect(page.locator('#np-game-profile-help')).toContainText('ru');
 await page.locator('#np-game-files').setInputFiles({name:'scene.int',mimeType:'application/octet-stream',buffer:archive});
 const requests=[];page.on('request',request=>{if(request.method()==='POST' && new URL(request.url()).pathname==='/api/v1/game-assets/imports')requests.push(request);});
 await page.locator('#np-btn-next').click();const warning=page.locator('#np-feedback[role=alert]');
 await expect(warning).toBeVisible();await expect(warning).toContainText('ru');
 await expect(warning).toContainText(/language/i);expect(dialogs).toEqual([]);expect(requests).toHaveLength(0);
});
test('native exFAT refusal is localized and leaves no published project',async({page})=>{
 const dialogs=[];await start(page,dialogs);
 await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({status:200,json:{items:[{
  profile_id:'wizard_native:scene',version:'1.0.0',name:'Synthetic fixture',engine:'Synthetic',edition:'Owned',
  sources:[{name:'scene.int',archive:{codec_id:'wizard_native:archive',version:'1.0.0'},rules:[]}],availability:{read:true,write:true}
 }]}}));
 await page.route('**/api/v1/game-assets/imports',route=>route.request().method()==='POST'
  ?route.fulfill({status:409,json:{success:false,code:'unsupported_filesystem',error:'backend diagnostic'}}):route.continue());
 await page.evaluate(()=>window.ScriptNekoGameAssets.reset());
 await page.locator('#np-name').fill('ExfatGuard-'+Date.now());await enterWizardFiles(page);
 await page.locator('#np-source-manual').click();await page.locator('#np-game-assets > summary').click();
 await page.locator('#np-game-enabled').check();
 await expect(page.locator('#np-game-profile option[value="wizard_native:scene"]')).toHaveCount(1,{timeout:30000});
 await page.locator('#np-game-profile').selectOption('wizard_native:scene');
 await page.locator('#np-game-files').setInputFiles({name:'scene.int',mimeType:'application/octet-stream',buffer:archive});
 await page.locator('#np-btn-next').click();
 const warning=page.locator('#np-feedback[role=alert]');
 await expect(warning).toBeVisible({timeout:30000});await expect(warning).toContainText('exFAT');
 await expect(warning).toContainText('NTFS/ext4');await expect(warning).not.toContainText('backend diagnostic');expect(dialogs).toEqual([]);
});
async function draft(page) {
 return page.evaluate(()=>{
  const owner=ScriptNekoBrowserScope.account(document),key=ScriptNekoBrowserScope.key(owner,'wizard',1);
  return JSON.parse(localStorage.getItem(key)).draft;
 });
}

async function expectNativeGlossary(page,ready) {
 // A ready native import supplies its own recipe and skips manual file formats.
 await expect(page.locator('#np-step-8')).toBeVisible({timeout:10000});
 await expect(page.locator('#np-step-indicator-8')).toHaveAttribute('aria-current','step');
 await expect(page.locator('#np-step-indicator-2')).toBeHidden();
 await expect(page.locator('#np-btn-next')).toBeEnabled();
 await expect(page.locator('#np-mode-manual')).toBeChecked();
 await expect(page.locator('#np-template input:checked')).toHaveCount(1);
 for(const [role,locale] of [['source','ja'],['target','pl']]){
  const field=page.locator('#np-'+role+'-locale');
  await expect(field).toHaveValue(locale);await expect(field).toBeDisabled();
 }
 await expect.poll(async()=>(await draft(page)).stage).toBe('glossary');
 const saved=await draft(page);
 expect(saved.projectId).toBe(ready.project.id);
 expect(saved.templates).toEqual(ready.templates);
 expect(saved.files).toEqual(ready.files);
 expect(saved.pluginDrafts.game_assets.data).toMatchObject({
  state:'ready',import_id:ready.import_id,source_locale:'ja',target_locale:'pl'
 });
 return saved;
}

test('real native scene import advances the full wizard, restores and opens the native editor',async({page},info)=>{
 await start(page);
 await expect(page.locator('#np-step-1 [data-language-for="np-source-locale"]')).toBeVisible();
 await page.locator('[data-language-for="np-source-locale"]').getByRole('combobox').fill('Japanese');
 await page.locator('[data-language-for="np-source-locale"] [data-language-tag="ja"]').click();
 await page.locator('#np-name').fill('NativeWizard-'+Date.now());
 await enterWizardFiles(page);
 await page.locator('#np-source-manual').click();
 await expect(page.locator('#np-source-manual')).toHaveAttribute('aria-pressed','true');
 // The disposable server initializes every installed plugin on its first
 // catalogue request; wait for that metadata before selecting a recipe.
 await expect(page.locator('#np-game-assets')).toBeVisible({timeout:30000});
 await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').check();
 await expect(page.locator('#np-game-profile option[value="wizard_native:scene"]')).toHaveCount(1,{timeout:30000});
 await page.locator('#np-game-profile').selectOption('wizard_native:scene');
 await page.locator('#np-game-files').setInputFiles({name:'scene.int',mimeType:'application/octet-stream',buffer:archive});
 await expect(page.locator('#np-game-file-list')).toContainText('scene.int');
 const requests=[],parts=[],seals=[];page.on('request',request=>{
  const pathname=new URL(request.url()).pathname;
  if(request.method()==='POST' && pathname==='/api/v1/game-assets/imports')requests.push(request);
  if(request.method()==='PUT' && /\/sources\/scene.int\/parts\/\d+$/.test(pathname))parts.push(request);
  if(request.method()==='POST' && pathname.endsWith('/seal'))seals.push(request);
 });
 const responsePromise=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/game-assets/imports' && response.request().method()==='POST');
 await page.locator('#np-btn-next').click();
 const response=await responsePromise,receipt=await response.json();
 expect(response.status(),JSON.stringify(receipt)).toBeLessThan(300);
 expect(requests[0].headers()['content-type']).toContain('application/json');
 expect(requests[0].postDataJSON().files).toEqual([{name:'scene.int',size:archive.byteLength}]);
 expect(requests[0].postDataJSON().source_locale).toBe('ja');
 expect(requests[0].postDataJSON().target_locale).toBe('pl');
 let ready;
 await expect.poll(async()=>{
  const status=await (await page.request.get(origin+'/api/v1/game-assets/imports/'+receipt.import_id)).json();
  if(status.state==='ready')ready=status;
  return status.state==='failed'?'failed: '+JSON.stringify(status.error):status.state;
 },{timeout:120000,intervals:[1000,2000,5000,10000]}).toBe('ready');
 expect(ready.import_id).toBe(receipt.import_id);expect(ready.project.id).toMatch(/^[a-f0-9]{32}$/);
 expect(ready.templates).toHaveLength(1);expect(ready.files).toHaveLength(271);
 const saved=await expectNativeGlossary(page,ready);
 expect(parts).toHaveLength(1);expect(parts[0].postDataBuffer().byteLength).toBeLessThanOrEqual(8388608);
 expect(parts[0].headers()['x-part-sha256']).toMatch(/^[a-f0-9]{64}$/);expect(seals).toHaveLength(1);
 // Native publication binds its language pair even before lazy editor import.
 // The server must reject the entire conflicting write without changing state.
 const bound=await page.evaluate(async projectId=>{
  const base='/api/v1/projects/'+projectId+'/configuration',current=await scriptNekoApi.request(base);
  let rejected=null;
  try{await scriptNekoApi.request(base,{method:'PATCH',json:{revision:current.revision,source_locale:'en',target_locale:'pl',story_context:'Rejected pair must roll back'}});}
  catch(error){rejected={status:error.status,code:error.code};}
  return {before:current,rejected,after:await scriptNekoApi.request(base)};
 },saved.projectId);
 expect(bound.rejected).toEqual({status:409,code:'native_language_bound'});
 expect(bound.after).toEqual(bound.before);
 // A valid concurrent context edit still exercises the actual wizard CAS:
 // setup must stop and reload, rather than silently acknowledging that write.
 const external=await page.evaluate(async projectId=>{
  const base='/api/v1/projects/'+projectId+'/configuration',current=await scriptNekoApi.request(base);
  return scriptNekoApi.request(base,{method:'PATCH',json:{revision:current.revision,story_context:'Other administrator native context'}});
 },saved.projectId);
 expect(external.revision).not.toBe(bound.before.revision);
 expect(await page.evaluate(()=>runWizardSetup())).toBe(false);
 expect(await page.evaluate(projectId=>scriptNekoApi.request('/api/v1/projects/'+projectId+'/configuration'),saved.projectId)).toEqual(external);
 expect((await draft(page)).configurationRevision).toBe(external.revision);
 expect(external.source_locale).toBe('ja');expect(external.target_locale).toBe('pl');
 await expect(page.locator('#np-template input:checked')).toHaveCount(1);
 await page.locator('#new-project-wizard > .sn-project-wizard > .modal-header .modal-close').click();
 await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
 await page.reload();await page.locator('.btn-new-project').first().click();
 const restored=await expectNativeGlossary(page,ready);
 expect(restored.configurationRevision).toBe(external.revision);
 expect(restored.storyContext).toBe(external.story_context);
 expect(requests).toHaveLength(1);
 await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-4')).toBeVisible();
 await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/,{timeout:60000});
 const project=await (await page.request.get(origin+'/api/v1/projects/'+saved.projectId)).json();expect(project.status).toBe('active');
 expect(project.source_locale).toBe('ja');expect(project.target_locale).toBe('pl');
 await page.goto(origin+'/editor/'+encodeURIComponent(project.folder)+'/?project_id='+saved.projectId+'#tab=editor');
 await expect(page.locator('#file-list')).toContainText('BAD_01.cst',{timeout:20000});
 await expect(page).toHaveTitle(project.name+' — ScriptNeko V3');
 const inventory=await (await page.request.get(origin+'/api/v1/projects/'+saved.projectId+'/files')).json();
 expect(inventory.files).toHaveLength(271);expect(inventory.files.every(file=>!file.missing)).toBe(true);
 for(const [width,theme] of [[1366,'dark'],[1366,'light'],[390,'dark']]) {
  await page.setViewportSize({width,height:width<600?844:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath('native-editor-'+theme+'-'+width+'.png'),animations:'disabled'});
 }
});

test('ordinary ZIP import uses its existing endpoint and AI mode remains a separate choice',async({page})=>{
 await start(page);await page.locator('#np-name').fill('ZipWizard-'+Date.now());
 await page.locator('#np-mode-ai').check();await enterWizardFiles(page);await page.locator('#np-import-files').setInputFiles({name:'dialogue.zip',mimeType:'application/zip',buffer:zip});
 const uploads=[];page.on('request',request=>{if(request.method()==='POST' && new URL(request.url()).pathname.endsWith('/imports'))uploads.push(new URL(request.url()).pathname);});
 await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-2')).toBeVisible();
 expect(uploads).toEqual(['/api/v1/projects/imports']);expect((await draft(page)).mode).toBe('ai');
 await expect(page.locator('#np-game-enabled')).not.toBeChecked();
});
