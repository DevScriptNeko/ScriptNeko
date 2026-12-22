'use strict';
// Isolated HTTP/UI acceptance. All game sources and raster pixels are synthetic;
// no real game, executable, API key, external service or user project is read.
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
const {randomUUID,createHash}=require('node:crypto');
const fs=require('node:fs/promises'),path=require('node:path');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const profile={profile_id:'fixture:unrelated',version:'1.0.0',name:'Unrelated inert profile',engine:'Inert fixture',edition:'Browser only',
 sources:[{name:'native-scene.int',sha256:'f'.repeat(64)}],availability:{read:true,write:true}};

async function api(page,path){return page.evaluate(path=>scriptNekoApi.request(path),path);}
async function settled(page){await expect(page.locator('#np-btn-next')).toBeEnabled();await expect.poll(()=>page.evaluate(()=>wizardInputBusy)).toBe(false);}
async function start(page,{language='en'}={}){
 const errors=[],commands=[];page.on('pageerror',error=>errors.push(error.message));
 page.on('request',request=>{if(request.method()!=='GET')commands.push(new URL(request.url()).pathname);});
 await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
 await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:[profile]}}));
 await handleDialogs(page,dialog=>dialog.accept());
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
 await page.locator('.btn-new-project').first().click();await expect(page.locator('#np-step-1')).toBeVisible();
 await expect.poll(()=>page.evaluate(()=>ScriptNekoGameAssets.load().then(items=>items.length))).toBe(1);
 await expect(page.locator('#np-import-dialogue')).toBeChecked();await expect(page.locator('#np-import-image')).toBeChecked();
 return {errors,commands};
}
async function chooseScope(page,scope){
 await enterWizardFiles(page);
 if(!scope.includes('dialogue'))await page.locator('#np-import-dialogue').uncheck();
 if(!scope.includes('image'))await page.locator('#np-import-image').uncheck();
 await settled(page);
}
async function assertScope(page,scope){
 await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
 for(const kind of ['dialogue','image']){
  if(scope.includes(kind))await expect(page.locator('#np-import-'+kind)).toBeChecked();
  else await expect(page.locator('#np-import-'+kind)).not.toBeChecked();
 }
}
async function sources(page,info,{imagesOnly=false}={}){
 const raster=await page.evaluate(()=>{
  const canvas=document.createElement('canvas');canvas.width=16;canvas.height=8;
  const context=canvas.getContext('2d');context.fillStyle='#8a60ce';context.fillRect(0,0,16,8);
  context.fillStyle='#ffe5a8';context.fillRect(2,2,4,3);
  return {png:canvas.toDataURL('image/png').split(',')[1],jpeg:canvas.toDataURL('image/jpeg',0.9).split(',')[1]};
 });
 const content={...(imagesOnly?{}:{'scenes/dialogue.json':Buffer.from('{"entries":[{"id":"one","text":"Hello Alice","speaker":"Alice"}]}')}),
  'ui/menu.png':Buffer.from(raster.png,'base64'),'backgrounds/title.jpeg':Buffer.from(raster.jpeg,'base64'),
  'Game.exe':Buffer.from('MZ inert fixture bytes; never executed')};
 const directory=info.outputPath('SyntheticGame');
 for(const [name,bytes] of Object.entries(content)){const destination=path.join(directory,...name.split('/'));await fs.mkdir(path.dirname(destination),{recursive:true});await fs.writeFile(destination,bytes);}
 return {directory,content};
}

for(const {scope,imagesOnly=false} of [{scope:['dialogue','image']},{scope:['dialogue']},{scope:['image']},{scope:['dialogue','image'],imagesOnly:true}])test('folder import publishes only '+scope.join('+')+(imagesOnly?' from a graphics-only folder':'')+' and preserves selected scope',async({page},info)=>{
 const {errors,commands}=await start(page),name='ImportKinds-'+scope.join('-')+'-'+randomUUID();
 await page.locator('#np-name').fill(name);
 await page.locator('[data-language-for="np-source-locale"]').getByRole('combobox').fill('Japanese');
 await page.locator('[data-language-for="np-source-locale"] [data-language-tag="ja"]').click();
 await chooseScope(page,scope);
 const {directory,content}=await sources(page,info,{imagesOnly});
 await page.locator('#np-import-directory').setInputFiles(directory);await settled(page);
 await assertScope(page,scope);
 // Selection handles intentionally do not survive reload. The accepted scope,
 // language pair and project name must survive without changing the defaults.
 await page.locator('#new-project-wizard > .sn-project-wizard > .modal-header .modal-close').click();
 await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
 await page.locator('.btn-new-project').first().click();await assertScope(page,scope);
 await page.locator('#new-project-wizard > .sn-project-wizard > .modal-header .modal-close').click();
 await page.reload();await page.locator('.btn-new-project').first().click();await assertScope(page,scope);
 await expect(page.locator('#np-source-locale')).toHaveValue('ja');await expect(page.locator('#np-name')).toHaveValue(name);
 await page.locator('#np-import-directory').setInputFiles(directory);await settled(page);
 const uploaded=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/projects/imports' && response.request().method()==='POST');
 await page.locator('#np-btn-next').click();const response=await uploaded,receipt=await response.json();
 expect(response.status(),JSON.stringify(receipt)).toBe(201);expect(receipt.import_kinds).toEqual(scope);
 const expectedFiles=scope.includes('dialogue')&&!imagesOnly?['scenes/dialogue.json']:[],expectedGraphics=scope.includes('image')?2:0;
 expect(receipt.files).toEqual(expectedFiles);expect(receipt.dialogue_count).toBe(expectedFiles.length);expect(receipt.graphics_count).toBe(expectedGraphics);
 const id=receipt.project.id,base='/api/v1/projects/'+id;
 const project=await api(page,base),features=await api(page,base+'/features'),graphics=await api(page,base+'/graphics');
 expect(project.import_kinds).toEqual(scope);expect(project.dialogue_count).toBe(expectedFiles.length);expect(project.graphics_count).toBe(expectedGraphics);expect(features.allow_graphics).toBe(true);
 expect(graphics.total).toBe(expectedGraphics);expect(graphics.graphics).toHaveLength(expectedGraphics);
 expect((await api(page,base+'/recipe-sources')).files).toEqual(expectedFiles);
 if(expectedGraphics)expect(graphics.graphics.map(item=>item.game_path).sort()).toEqual(['backgrounds/title.jpeg','ui/menu.png']);
 for(const graphic of graphics.graphics){
  expect(graphic.source.locale).toBe('ja');
  const download=await page.request.get(origin+base+'/graphics/'+graphic.id+'/versions/'+graphic.current_source_version_id+'/download');
  expect(download.status()).toBe(200);expect(await download.body()).toEqual(content[graphic.game_path]);
  expect(graphic.source.sha256).toBe(createHash('sha256').update(content[graphic.game_path]).digest('hex'));
 }
 for(const selector of ['#np-import-dialogue','#np-import-image'])await expect(page.locator(selector)).toBeDisabled();
 if(expectedFiles.length){
  await expect(page.locator('#np-step-2')).toBeVisible();await page.locator('#np-template input[value="fixture"]').check();await page.locator('#np-btn-next').click();
 }else{
  await expect(page.locator('#np-step-indicator-2')).toBeHidden();expect((await api(page,base+'/configuration')).templates).toEqual([]);
 }
 await expect(page.locator('#np-step-8')).toBeVisible();
 if(!expectedFiles.length){
  await page.locator('#np-glossary-add').click();const term=page.locator('#np-glossary-entries [data-wizard-entry="0"]');
  await term.locator('[data-wizard-field="term"]').fill('Menu');await term.locator('[data-wizard-field="trans"]').fill('Localized menu');
 }
 const savedContext=!expectedFiles.length?page.waitForResponse(response=>new URL(response.url()).pathname===base+'/configuration' && response.request().method()==='PATCH'):null;
 await page.locator('#np-btn-next').click();
 if(savedContext){const saved=await savedContext;expect(saved.status(),await saved.text()).toBe(200);}
 await expect(page.locator('#np-step-4')).toBeVisible();
 await page.locator('#np-btn-finish').click();await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
 const completed=await api(page,base),configuration=await api(page,base+'/configuration');
 expect(completed.status).toBe('active');expect(configuration.templates).toEqual(expectedFiles.length?['fixture']:[]);
 if(!expectedFiles.length)expect(configuration.glossary).toEqual([{term:'Menu',trans:'Localized menu'}]);
 expect(commands.filter(value=>/\/game-assets\/imports(?:\/|$)/.test(value))).toEqual([]);expect(errors).toEqual([]);
 await fs.writeFile(info.outputPath('import-proof.json'),JSON.stringify({scope,project_id:id,files:receipt.files,dialogue_count:receipt.dialogue_count,graphics_count:receipt.graphics_count,templates:configuration.templates,status:completed.status},null,2));
});

test('an empty content choice is restored and sends no import command',async({page})=>{
 const {commands,errors}=await start(page);await page.locator('#np-name').fill('Empty-kind-'+randomUUID());
 await enterWizardFiles(page);
 await page.locator('#np-import-dialogue').uncheck();await settled(page);await page.locator('#np-import-image').click();await settled(page);
 await assertScope(page,['image']);await page.locator('#np-btn-next').click();await settled(page);
 expect(commands.filter(value=>/\/game-assets\/imports(?:\/|$)|\/projects\/imports$/.test(value))).toEqual([]);expect(errors).toEqual([]);
});

test('Escape cannot close the wizard while the import scope is being persisted',async({page})=>{
 const {commands,errors}=await start(page);await page.locator('#np-name').fill('Pending-scope-'+randomUUID());
 await enterWizardFiles(page);
 await page.evaluate(()=>{
  const original=window.ScriptNekoGameAssets;
  const gate=new Promise(resolve=>{window.__releaseImportScope=resolve;});
  window.ScriptNekoGameAssets={...original,setImportKinds:(...args)=>{
   // Execute the real validation/persistence before root updates busy controls.
   const pending=original.setImportKinds(...args);
   return pending.then(async value=>{await gate;return value;});
  }};
 });
 await page.locator('#np-import-dialogue').uncheck();
 await expect(page.locator('#np-btn-next')).toBeDisabled();
 await expect.poll(()=>page.evaluate(()=>wizardScopeBusy)).toBe(true);
 expect(await page.evaluate(()=>wizardInputBusy)).toBe(false);
 await page.keyboard.press('Escape');await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
 await page.evaluate(()=>closeNewProjectWizard());await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
 await expect(page.locator('#np-btn-next')).toBeDisabled();
 await page.evaluate(()=>window.__releaseImportScope());await settled(page);
 await expect.poll(()=>page.evaluate(()=>wizardScopeBusy)).toBe(false);
 expect(await page.evaluate(()=>_collectWizardDraft().importKinds)).toEqual(['image']);
 await assertScope(page,['image']);
 await page.evaluate(()=>closeNewProjectWizard());await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
 await page.locator('.btn-new-project').first().click();await assertScope(page,['image']);await settled(page);
 expect(commands.filter(value=>/\/game-assets\/imports(?:\/|$)|\/projects\/imports$/.test(value))).toEqual([]);expect(errors).toEqual([]);
});

for(const source of ['library','manual'])test('the files step including all three content checkboxes fits desktop and mobile light and dark: '+source,async({page},info)=>{
 const {errors}=await start(page,{language:'pl'});await page.locator('#np-name').fill('Przykładowy projekt');
 await enterWizardFiles(page);
 await page.locator('#np-source-'+source).click();
 await expect(page.locator(source==='manual'?'#np-manual-source':'#np-game-library')).toBeVisible();
 await expect(page.locator('#np-import-kinds input[type=checkbox]')).toHaveCount(3);
 await expect(page.locator('#np-import-video')).toBeVisible();
 await expect(page.locator('#np-import-video')).toBeDisabled();
 const measurements=[];
 for(const viewport of [{width:1366,height:768},{width:390,height:844}])for(const theme of ['light','dark']){
  await page.setViewportSize(viewport);await page.evaluate(async theme=>{document.documentElement.dataset.theme=theme;await document.fonts.ready;},theme);
  await page.locator('.sn-project-wizard-body').evaluate(element=>element.scrollTop=0);
  const geometry=await page.locator('#new-project-wizard').evaluate(overlay=>{
   const body=overlay.querySelector('.sn-project-wizard-body');
   const rect=element=>{const box=element.getBoundingClientRect();return {x:box.x,y:box.y,right:box.right,bottom:box.bottom,width:box.width,height:box.height};};
   return {viewport:{width:innerWidth,height:innerHeight},theme:document.documentElement.dataset.theme,
    modal:rect(overlay.querySelector('.sn-project-wizard')),body:{...rect(body),scrollHeight:body.scrollHeight,clientHeight:body.clientHeight,scrollWidth:body.scrollWidth,clientWidth:body.clientWidth},
    footer:rect(overlay.querySelector('.sn-project-wizard-footer')),kinds:rect(overlay.querySelector('#np-import-kinds')),
    pageOverflow:document.documentElement.scrollWidth>innerWidth+1};
  });
  measurements.push(geometry);await page.screenshot({path:info.outputPath('basic-kinds-'+viewport.width+'x'+viewport.height+'-'+theme+'.png'),animations:'disabled'});
 }
 await fs.writeFile(info.outputPath('layout-measurements.json'),JSON.stringify(measurements,null,2));
 for(const facts of measurements){
  expect(facts.pageOverflow,JSON.stringify(facts)).toBe(false);
  expect(facts.body.scrollHeight,JSON.stringify(facts)).toBeLessThanOrEqual(facts.body.clientHeight+1);
  expect(facts.body.scrollWidth,JSON.stringify(facts)).toBeLessThanOrEqual(facts.body.clientWidth+1);
  expect(facts.modal.y).toBeGreaterThanOrEqual(0);expect(facts.modal.bottom).toBeLessThanOrEqual(facts.viewport.height+1);
  expect(facts.footer.bottom).toBeLessThanOrEqual(facts.viewport.height+1);expect(facts.kinds.bottom).toBeLessThanOrEqual(facts.body.bottom+1);
 }
 expect(errors).toEqual([]);
});
