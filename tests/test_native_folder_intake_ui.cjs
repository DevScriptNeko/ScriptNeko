'use strict';
const {test,expect}=require('@playwright/test'),{createHash,randomUUID}=require('node:crypto');
const fs=require('node:fs'),path=require('node:path');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
const origin=process.env.SCRIPTNEKO_NATIVE_FOLDER_INTAKE_ORIGIN;
const hash=value=>createHash('sha256').update(value).digest('hex');
const recipe=(id='first',source='scene.int',sha256=hash('scene'))=>({profile_id:'fixture:'+id,version:'1.0.0',
 name:'Synthetic '+id,engine:'Inert fixture',edition:'Browser intake only',sources:[{name:source,sha256}],availability:{read:true,write:true}});
function inputs(name,files){
 const directory=path.resolve(__dirname,'../.artifacts/native-folder-intake-ui/inputs',randomUUID(),name);
 fs.mkdirSync(directory,{recursive:true});
 for(const [name,content] of Object.entries(files)){const destination=path.join(directory,name);fs.mkdirSync(path.dirname(destination),{recursive:true});fs.writeFileSync(destination,content);}
 return directory;
}
async function start(page,profiles,offers=[]){
 const errors=[],commands=[];page.on('pageerror',error=>errors.push(error.message));
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
 await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:profiles}}));
 await page.route('**/api/v1/game-assets/profiles/resolve',route=>route.fulfill({json:{success:true,
  suppressed:route.request().postDataJSON().groups.map(()=>[])}}));
 await page.route('**/api/v1/game-assets/profiles?discover=1',route=>route.fulfill({json:{success:true,
  items:offers.map(({profile_id,version,sources})=>({profile_id,version,anchor:sources[0].name}))}}));
 if(offers.length){
  await page.route('**/api/v1/game-assets/profiles/candidates',route=>route.fulfill({json:{success:true,
   items:offers.filter(p=>route.request().postDataJSON().profile_ids.includes(p.profile_id))
     .map(profile=>({...profile,auto_enable:profile.availability.read && profile.availability.write,sources:profile.sources.map(({rules,...source})=>source)}))}}));
  await page.route('**/api/v1/game-assets/profiles/activate',route=>route.fulfill({json:{success:true,items:[...profiles,...offers]}}));
 }
 page.on('request',request=>{if(['POST','PUT','PATCH','DELETE'].includes(request.method()))commands.push(new URL(request.url()).pathname);});
 await handleDialogs(page,dialog=>dialog.accept());
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
 expect(await page.evaluate(()=>typeof window.createGameProgress)).toBe('function');
 await page.locator('.btn-new-project').first().click();
 await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
 await page.locator('#np-name').fill('Folder intake '+randomUUID());
 await enterWizardFiles(page);
 await expect.poll(()=>page.evaluate(()=>window.ScriptNekoGameAssets?.load().then(value=>value.length))).toBe(profiles.length);
 return {errors,commands};
}
async function settle(page){await expect.poll(()=>page.evaluate(()=>wizardInputBusy)).toBe(false);}

test('ordinary game folder activates an exact edition, keeps dialogue-only scope and never falls back to license text',async({page})=>{
 const profile={...recipe('trusted'),source_locales:['ja'],sources:[
  {name:'Data/Scene.pck',sha256:hash('scene'),rules:[{kind:'dialogue'}]},
  {name:'image.bin',sha256:hash('art'),rules:[{kind:'image'}]}]};
 const {errors,commands}=await start(page,[],[profile]);
 const target=await page.locator('#np-target-locale').inputValue();
 await page.locator('#np-import-image').uncheck();
 await expect.poll(()=>page.evaluate(()=>wizardScopeBusy)).toBe(false);
 const files={'Data/Scene.pck':'scene','image.bin':'art','license.txt':'not dialogue'};
 await page.locator('#np-import-directory').setInputFiles(inputs('Trial',files));await settle(page);
 await expect(page.locator('#np-game-enabled')).toBeChecked();
 await expect(page.locator('#np-game-detection-status')).toContainText('Synthetic trusted');
 await expect(page.locator('#np-source-locale')).toHaveValue('ja');await expect(page.locator('#np-target-locale')).toHaveValue(target);
 await expect(page.locator('#np-import-dialogue')).toBeChecked();await expect(page.locator('#np-import-image')).not.toBeChecked();
 await expect(page.locator('#np-count-dialogue')).toHaveText('1');await expect(page.locator('#np-count-image')).toHaveText('1');
 expect(await page.evaluate(()=>ScriptNekoGameAssets.readDraft().import_kinds)).toEqual(['dialogue']);
 expect(await page.evaluate(()=>wizardInputSelection)).toBeNull();
 expect(commands.filter(name=>name.startsWith('/api/v1/game-assets/profiles/'))).toEqual([
  '/api/v1/game-assets/profiles/candidates','/api/v1/game-assets/profiles/activate']);
 await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').uncheck();
 await page.locator('#np-import-image').check();await expect.poll(()=>page.evaluate(()=>wizardScopeBusy)).toBe(false);
 expect(await page.evaluate(()=>[wizardInputSelection,wizardInputNeedsChoice])).toEqual([null,true]);
 await page.locator('#np-btn-next').click();
 await page.locator('#np-import-directory').setInputFiles(inputs('Other edition',{...files,'image.bin':'other'}));await settle(page);
 expect(await page.evaluate(()=>[wizardInputSelection,wizardInputNeedsChoice,ScriptNekoGameAssets.getDetection().status])).toEqual([null,true,'no_match']);
 await page.locator('#np-btn-next').click();
 expect(commands.filter(name=>name.endsWith('/profiles/activate'))).toHaveLength(1);
 expect(commands.filter(name=>/\/game-assets\/imports|\/projects\/imports|\/projects\/file-imports/.test(name))).toEqual([]);
 await page.locator('#np-import-directory').setInputFiles(inputs('Loose text',{'dialogue.txt':'A line'}));await settle(page);
 expect(await page.evaluate(()=>wizardInputSelection.files.map(value=>value.path))).toEqual(['dialogue.txt']);
 expect(errors).toEqual([]);
});

test('readonly, changed and missing files give an actionable message without needing a configured profile',async({page})=>{
 const readOnly={...recipe('preview'),availability:{read:true,write:false,reason:'read_only'}};
 const known=recipe('full','script.arc',hash('ok'));
 known.sources.push({name:'image.bin',sha256:hash('art'),rules:[{kind:'image'}]});
 const {errors,commands}=await start(page,[],[readOnly,known]);
 const output=page.locator('#np-game-detection-status');
 for(const [name,files,expected] of [
  ['Read only',{'scene.int':'scene'},'Read-only'],
  ['Missing',{'script.arc':'ok'},'image.bin'],
  ['Changed',{'script.arc':'ok','image.bin':'x'},'image.bin']]){
  await page.locator('#np-import-directory').setInputFiles(inputs(name,{...files,'license.txt':'ignored'}));await settle(page);
  await expect(output).toContainText(expected);
  await expect(page.locator('#np-zip-filename')).toHaveText('');
  await page.locator('#np-btn-next').click();await expect(output.getByRole('button')).toBeFocused();
  expect(await page.evaluate(()=>wizardInputSelection)).toBeNull();
 }
 expect(commands.some(path=>path.endsWith('/activate'))).toBe(false);expect(errors).toEqual([]);
});

test('unified folder input confirms a recipe, remaps manual override and returns to generic files on rescan',async({page})=>{
 const first=recipe(),second=recipe('second','alt.arc','f'.repeat(64)),{errors,commands}=await start(page,[first,second]);
 const native=inputs('Native Game',{'scene.int':'scene','alt.arc':'alternate','save/slot.sav':'private','game.exe':'MZ','notes.txt':'notes'});
 await page.locator('#np-import-directory').setInputFiles(native);await settle(page);
 await expect(page.locator('#np-game-enabled')).toBeChecked();
 await expect(page.locator('#np-game-detection-status')).toContainText('Synthetic first');
 expect(await page.evaluate(()=>ScriptNekoGameAssets.readDraft().files.map(value=>value.name))).toEqual(['scene.int']);
 expect(await page.evaluate(()=>ScriptNekoGameAssets.getDetection().status)).toBe('confirmed');
 await page.locator('#np-game-assets > summary').click();
 await page.locator('#np-game-profile').selectOption(second.profile_id);
 await expect(page.locator('#np-game-detection-status')).toContainText('Synthetic second');
 expect(await page.evaluate(()=>ScriptNekoGameAssets.readDraft().files.map(value=>value.name))).toEqual(['alt.arc']);
 expect(await page.locator('#np-import-directory').evaluate(input=>input.files.length)).toBe(5);
 const generic=inputs('Loose Sources',{'dialogue.json':'{"entries":[{"id":"one","text":"Hello"}]}','game.exe':'MZ'});
 await page.locator('#np-import-directory').setInputFiles(generic);await settle(page);
 await expect(page.locator('#np-game-enabled')).not.toBeChecked();
 expect(await page.evaluate(()=>ScriptNekoGameAssets.getDetection().status)).toBe('no_match');
 expect(await page.evaluate(()=>({kind:wizardInputSelection.kind,names:wizardInputSelection.files.map(value=>value.path),choice:wizardInputNeedsChoice})))
  .toEqual({kind:'files',names:['dialogue.json'],choice:false});
 await expect(page.locator('#np-zip-filename')).toContainText('1');
 expect(commands.filter(name=>/\/game-assets\/imports|\/projects\/imports|\/projects\/file-imports/.test(name))).toEqual([]);
 expect(errors).toEqual([]);
});

test('ambiguous and unverified folder recipes require explicit manual choice',async({page})=>{
 const first=recipe(),second=recipe('second'),{errors,commands}=await start(page,[first,second]);
 const directory=inputs('Ambiguous Game',{'scene.int':'scene','dialogue.json':'{"entries":[]}'});
 await page.locator('#np-import-directory').setInputFiles(directory);await settle(page);
 expect(await page.evaluate(()=>ScriptNekoGameAssets.getDetection().status)).toBe('ambiguous');
 await expect(page.locator('#np-game-enabled')).not.toBeChecked();
 expect(await page.evaluate(()=>wizardInputNeedsChoice)).toBe(true);
 await page.locator('#np-btn-next').click();
 expect(commands.filter(name=>/\/game-assets\/imports|\/projects\/imports|\/projects\/file-imports/.test(name))).toEqual([]);
 await page.locator('#np-game-enabled').check();
 await page.locator('#np-game-profile').selectOption(second.profile_id);
 expect(await page.evaluate(()=>ScriptNekoGameAssets.readDraft().files.map(value=>value.name))).toEqual(['scene.int']);
 await expect(page.locator('#np-game-detection-status')).toContainText('Synthetic second');
 // Replace only the profile metadata in this disposable browser. Sources still
 // enter via the actual top-level directory input and the real worker code.
 await page.unroute('**/api/v1/game-assets/profiles');
 await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:[recipe('unverified','scene.int',null)]}}));
 await page.evaluate(()=>ScriptNekoGameAssets.load());
 await page.locator('#np-import-directory').setInputFiles(directory);await settle(page);
 expect(await page.evaluate(()=>ScriptNekoGameAssets.getDetection().status)).toBe('unverified');
 await expect(page.locator('#np-game-enabled')).not.toBeChecked();
 expect(await page.evaluate(()=>wizardInputNeedsChoice)).toBe(true);
 await page.locator('#np-game-enabled').check();await page.locator('#np-game-enabled').uncheck();
 expect(await page.evaluate(()=>wizardInputNeedsChoice)).toBe(false);
 expect(await page.evaluate(()=>wizardInputSelection.files.map(value=>value.path))).toEqual(['dialogue.json']);
 expect(errors).toEqual([]);
});

test('ordinary folder verification stays visible through activation without showing an empty selection',async({page})=>{
 await page.setViewportSize({width:1366,height:700});
 const offered=recipe('visible');
 const {errors}=await start(page,[],[offered]);
 let release;
 const gate=new Promise(resolve=>release=resolve);
 await page.route('**/api/v1/game-assets/profiles/activate',async route=>{
  await gate;await route.fulfill({json:{success:true,items:[offered]}});
 });
 const panel=page.locator('#np-detection-progress');
 try{
  await page.locator('#np-import-directory').setInputFiles(inputs('Visible Game',{'scene.int':'scene'}));
  await expect(panel).toBeInViewport({ratio:0.99});
  await expect(panel.locator('#np-detection-title')).toContainText('Synthetic visible');
  await expect(panel.locator('progress')).not.toHaveAttribute('value',/.+/);
  await expect(page.locator('#np-zip-filename')).toBeHidden();
  await expect(page.locator('#np-input-controls')).toBeHidden();
  await expect(page.locator('#np-btn-next')).toBeDisabled();
 }finally{release();}
 await settle(page);
 await expect(panel).toBeHidden();
 await expect(page.locator('#np-input-controls')).toBeVisible();
 await expect(page.locator('#np-game-detection-status')).toContainText('Synthetic visible');
 expect(errors).toEqual([]);
});

test('closing while the real hash worker loads cancels detection and a reopened wizard can select another folder',async({page})=>{
 const {errors}=await start(page,[recipe()]);let release,loaded;
 const gate=new Promise(resolve=>release=resolve),requested=new Promise(resolve=>loaded=resolve);
 await page.route('**/static/game-assets-detection-worker.js',async route=>{loaded();await gate;await route.continue();});
 await page.locator('#np-import-directory').setInputFiles(inputs('Cancelled Game',{'scene.int':'scene'}));
 await requested;
 await expect.poll(()=>page.evaluate(()=>ScriptNekoGameAssets.isBusy())).toBe(true);
 await expect(page.locator('#np-detection-progress')).toBeInViewport({ratio:0.99});
 await expect(page.locator('#np-zip-filename')).toBeHidden();
 await page.locator('#new-project-wizard > .sn-project-wizard > .modal-header .modal-close').click();
 await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);release();
 await expect.poll(()=>page.evaluate(()=>ScriptNekoGameAssets.isBusy())).toBe(false);
 await page.unroute('**/static/game-assets-detection-worker.js');
 await page.locator('.btn-new-project').first().click();
 await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
 await expect(page.locator('#np-detection-progress')).toBeHidden();
 await page.locator('#np-import-directory').setInputFiles(inputs('Fresh Game',{'scene.int':'scene'}));await settle(page);
 await expect(page.locator('#np-game-enabled')).toBeChecked();
 expect(await page.evaluate(()=>ScriptNekoGameAssets.getDetection().status)).toBe('confirmed');
 expect(await page.locator('#np-import-directory').evaluate(input=>input.files[0].webkitRelativePath)).toBe('Fresh Game/scene.int');
 expect(errors).toEqual([]);
});

test('the complete wizard keeps Cancel import enabled during a native upload and handles its terminal receipt',async({page})=>{
 const {errors}=await start(page,[recipe()]);let manifest,releasePart;
 const gate=new Promise(resolve=>releasePart=resolve),commands=[];
 function receipt(state){return {success:true,import_id:manifest.operation_id,kind:'import',state,revision:1,
  source_locale:manifest.source_locale,target_locale:manifest.target_locale,import_kinds:manifest.import_kinds,
  project:null,files:[],templates:[],can_cancel:state==='receiving',requires_upload:state==='receiving',progress:{phase:state==='receiving'?'upload':state},
  ...(state!=='receiving'?{}:{upload:{part_size:8388608,total_bytes:manifest.files.reduce((n,file)=>n+file.size,0),received_bytes:0,sealed:false,
   sources:manifest.files.map(file=>({...file,received_bytes:0,parts:[]}))}})};}
 await page.route('**/api/v1/game-assets/imports',async route=>{
  manifest=route.request().postDataJSON();commands.push('begin');await route.fulfill({status:202,json:receipt('receiving')});
 });
 await page.route('**/api/v1/game-assets/imports/*/sources/**',async route=>{
  commands.push('part');await gate;try{await route.abort();}catch{/* The upload fetch was aborted by cancellation. */}
 });
 await page.route('**/api/v1/game-assets/imports/*/cancel',async route=>{
  commands.push('cancel');expect(route.request().postDataJSON()).toEqual({});releasePart();await route.fulfill({json:receipt('cancelled')});
 });
 await page.locator('#np-import-directory').setInputFiles(inputs('Cancel native import',{'scene.int':'scene'}));await settle(page);
 await expect(page.locator('#np-game-enabled')).toBeChecked();await page.locator('#np-btn-next').click();
 await expect.poll(()=>commands.filter(command=>command==='part').length).toBe(1);
 expect(await page.evaluate(()=>wizardBusy)).toBe(true);
 const cancel=page.locator('[data-native-import-cancel]');await expect(cancel).toBeEnabled();await cancel.click();
 await expect.poll(()=>page.evaluate(()=>ScriptNekoGameAssets.readDraft().state)).toBe('cancelled');
 await expect.poll(()=>page.evaluate(()=>wizardBusy)).toBe(false);
 await expect(page.locator('#np-game-status')).toContainText('Import cancelled');
 expect(commands).toEqual(['begin','part','cancel']);expect(errors).toEqual([]);
 await page.locator('#new-project-wizard > .sn-project-wizard > .modal-header .modal-close').click();
 await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
});
