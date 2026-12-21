'use strict';
// Isolated real HTTP host; discovery alone points at temporary synthetic games.
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
const {randomUUID}=require('node:crypto');
const fs=require('node:fs/promises');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN,BASE='/api/v1/local-game-library';
async function api(page,path){return page.evaluate(path=>scriptNekoApi.request(path),path);}
async function start(page,{intercept=true}={}){
 const errors=[],commands=[];page.on('pageerror',error=>errors.push(error.message));
 page.on('request',request=>{if(request.method()!=='GET')commands.push({path:new URL(request.url()).pathname,method:request.method(),request});});
 if(intercept)await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
 else page.on('request',request=>{if(new URL(request.url()).origin!==origin)errors.push('Unexpected external request');});
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));await handleDialogs(page,dialog=>dialog.accept());
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await page.locator('.btn-new-project').first().click();
 await page.locator('#np-name').fill('Library-'+randomUUID());
 await enterWizardFiles(page);
 await expect.poll(()=>page.evaluate(()=>!!window.ScriptNekoGameLibrary)).toBe(true);
 return {errors,commands};
}
async function openLibrary(page){
 await expect(page.locator('#np-game-library')).toBeVisible();
 await expect(page.locator('#np-library-refresh')).toBeEnabled();await page.locator('#np-library-refresh').click();
 await expect(page.locator('#np-library-list')).toBeVisible();
}
async function loaded(page){await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(3);}

test('scan notes explain skipped entries without treating absent stores and runtime entries as errors',async({page},info)=>{
 await start(page);
 await page.route('**'+BASE+'/scan',async route=>{const response=await route.fetch(),json=await response.json();
  json.diagnostics=[{store:'gog',code:'store_not_found'},{store:'steam',code:'ignored_runtime'},{store:'steam',code:'invalid_library_root'}];
  await route.fulfill({response,json});});
 await openLibrary(page);await loaded(page);
 await page.locator('#np-library-notes summary').click();
 await expect(page.locator('#np-library-diagnostics li')).toHaveCount(1);
 await expect(page.locator('#np-library-diagnostics')).toContainText('Detected games remain available.');
 const notice=page.locator('#np-library-diagnostics li');
 await expect(notice).toBeVisible();
 await expect(notice).toHaveText('Steam · Some library entries were skipped. Detected games remain available.');
 await expect(notice).toHaveAttribute('title','invalid_library_root');
 await expect(notice).not.toContainText('invalid_library_root');
 await notice.scrollIntoViewIfNeeded();
 await expect(notice).toBeInViewport({ratio:0.99});
 await page.screenshot({path:info.outputPath('diagnostics.png'),animations:'disabled'});
});

test('local covers load lazily, missing artwork keeps a stable title fallback, and the gamepad is gone',async({page},info)=>{
 const {errors}=await start(page);
 expect(await page.locator('#new-project-wizard .sn-wizard-illustration').count()).toBe(0);
 await page.route('**'+BASE+'/installations/*/cover',async route=>{
  const scan=await page.evaluate(()=>window.__coverScan);
  if(scan && route.request().url().includes(scan.epic))return route.fulfill({status:404,json:{success:false,code:'not_found'}});
  return route.continue();
 });
 await page.route('**'+BASE+'/scan',async route=>{const response=await route.fetch(),json=await response.json();
  await page.evaluate(items=>{window.__coverScan=Object.fromEntries(items.map(item=>[item.store,item.installation_id]));},json.items);await route.fulfill({response,json});});
 await openLibrary(page);await loaded(page);
 const steam=page.locator('.sn-game-library-game').filter({hasText:'Synthetic Steam'}),gog=page.locator('.sn-game-library-game').filter({hasText:'Synthetic GOG'}),epic=page.locator('.sn-game-library-game').filter({hasText:'Fixture library'});
 await expect(steam.locator('.sn-game-library-cover')).toHaveClass(/has-image/);
 await expect(steam.locator('img')).toHaveAttribute('loading','lazy');await expect(steam.locator('img')).toHaveAttribute('alt','');
 await expect(gog.locator('img')).toHaveCount(0);await expect(gog.locator('.sn-game-library-cover-fallback')).toHaveText('SG');
 await expect(epic.locator('img')).toHaveCount(0);await expect(epic.locator('.sn-game-library-cover-fallback')).toHaveText('FL');
 const facts=[];
 for(const viewport of [{width:1366,height:768},{width:390,height:844}])for(const theme of ['light','dark']){
  await page.setViewportSize(viewport);await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  const boxes=await page.locator('.sn-game-library-cover').evaluateAll(nodes=>nodes.map(node=>({width:node.getBoundingClientRect().width,height:node.getBoundingClientRect().height})));
  expect(boxes).toHaveLength(3);for(const box of boxes){expect(box.width).toBe(32);expect(box.height).toBe(35);}
  for(const image of await page.locator('.sn-game-library-cover').all())await expect(image).toBeVisible();
  expect(await page.locator('#np-library-list').evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
  facts.push({viewport,theme,boxes});await page.screenshot({path:info.outputPath('covers-'+viewport.width+'-'+theme+'.png'),animations:'disabled'});
 }
 await fs.writeFile(info.outputPath('local-cover-layout.json'),JSON.stringify(facts,null,2));expect(errors).toEqual([]);
});

test('a real installed game selection imports through the canonical native pipeline without browser upload',async({page},info)=>{
 await page.addInitScript(()=>{const Native=window.EventSource;window.__libraryEvents=[];
  window.EventSource=class extends Native{constructor(url,options){super(url,options);if(String(url).includes('/local-game-library/')){
   for(const kind of ['open','progress','error'])this.addEventListener(kind,event=>{window.__libraryEvents.push({kind,readyState:this.readyState,time:Date.now(),data:event.data || null});});}}};
 });
 const {errors,commands}=await start(page,{intercept:false});await openLibrary(page);await loaded(page);
 let resume;
 const hold=new Promise(resolve=>{resume=resolve;});
 await page.route('**'+BASE+'/imports',async route=>{await hold;await route.continue();});
 const imported=page.waitForResponse(response=>new URL(response.url()).pathname===BASE+'/imports' && response.request().method()==='POST');
 const detected=page.waitForResponse(response=>new URL(response.url()).pathname===BASE+'/detections' && response.request().method()==='POST');
 await page.locator('#np-library-list').getByRole('button',{name:/Fixture library game/}).click();const detectionResponse=await detected;expect(detectionResponse.status()).toBe(202);const initial=await detectionResponse.json();
 await fs.writeFile(info.outputPath('event-source-events.json'),JSON.stringify(await page.evaluate(()=>window.__libraryEvents),null,2));
 await expect(page.locator('#np-game-enabled')).toBeChecked();
 try {
  await expect(page.locator('#np-library-actions .sn-game-import-status-actions')).toHaveCount(1);
  await expect(page.locator('#np-library-progress')).toBeVisible();
  await expect(page.locator('.sn-game-import-progress-layer')).toBeHidden();
  await expect(page.locator('#np-library-steps li[aria-current]')).toHaveCount(1);
  await expect(page.locator('#np-library-steps li').first()).toBeVisible();
  await page.locator('#np-game-library').screenshot({path:info.outputPath('unified.png')});
 }finally{resume();}
 const response=await imported,receipt=await response.json();expect([200,202],JSON.stringify(receipt)).toContain(response.status());
 expect(receipt.source_transport).toBe('library');expect(receipt.requires_upload).toBe(false);
 await expect(page.locator('#np-step-8')).toBeVisible({timeout:20000});await expect(page.locator('#np-step-indicator-2')).toBeHidden();await expect(page.locator('#np-btn-next')).toBeEnabled();
 await expect.poll(()=>page.evaluate(()=>wizardProjectId),{timeout:20000}).toMatch(/^[a-f0-9]{32}$/);
 const projectId=await page.evaluate(()=>wizardProjectId),base='/api/v1/projects/'+projectId;
 const project=await api(page,base),configuration=await api(page,base+'/configuration'),graphics=await api(page,base+'/graphics'),sources=await api(page,base+'/files');
 expect(project.source_locale).toBe('en');expect(project.target_locale).toBe('pl');expect(configuration.templates.length).toBeGreaterThan(0);
 expect(graphics.total).toBe(1);expect(sources.files).toHaveLength(1);
 const synced=await page.evaluate(({base,key})=>scriptNekoApi.request(base+'/document-sync',{method:'POST',json:{sources:[{source_key:key}]}}),{base,key:sources.files[0].file_key});
 expect(synced.results[0].status).toBe('synchronized');const entries=await api(page,base+'/documents/'+synced.results[0].document_id+'/entries?limit=10&offset=0');
 expect(entries.dialogues).toHaveLength(1);expect(entries.dialogues[0].source_text).toBe('Synthetic hello');expect(entries.dialogues[0].speaker).toBe('Alice');expect([null,'']).toContain(entries.dialogues[0].target_text);
 const command=commands.find(value=>value.path===BASE+'/imports').request.postDataJSON();expect(command.selection_id).toMatch(/^[a-f0-9]{32}$/);expect(command.import_kinds).toEqual(['dialogue','image']);
 expect(commands.filter(value=>value.method==='PUT' || /\/seal$/.test(value.path) || value.method==='POST' && value.path==='/api/v1/game-assets/imports')).toEqual([]);
 expect(commands.filter(value=>value.method==='DELETE' && value.path.startsWith(BASE+'/detections/'))).toEqual([]);expect(errors).toEqual([]);
 await fs.writeFile(info.outputPath('library-import-proof.json'),JSON.stringify({project_id:projectId,source_transport:receipt.source_transport,files:sources.files.map(file=>file.file_key),graphics:graphics.total,templates:configuration.templates,dialogue:{source_text:entries.dialogues[0].source_text,target_text:entries.dialogues[0].target_text,speaker:entries.dialogues[0].speaker},import_kinds:command.import_kinds,events:await page.evaluate(()=>window.__libraryEvents)},null,2));
});

test('search and store filters fit a bounded dialog in desktop and mobile color schemes',async({page},info)=>{
 const {errors}=await start(page);await openLibrary(page);await loaded(page);
 await page.locator('#np-library-store').selectOption('steam');await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(1);
 await page.locator('#np-library-search').fill('missing title');await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(0);
 await expect(page.locator('#np-library-status')).toContainText('No games match');await page.locator('#np-library-search').fill('');await page.locator('#np-library-store').selectOption('all');await loaded(page);
 const facts=[];
 for(const viewport of [{width:1366,height:768},{width:390,height:844}])for(const theme of ['light','dark']){
  await page.setViewportSize(viewport);await page.evaluate(async theme=>{document.documentElement.dataset.theme=theme;await document.fonts.ready;},theme);
  facts.push(await page.locator('#np-game-library').evaluate(dialog=>{const b=dialog.getBoundingClientRect(),list=dialog.querySelector('#np-library-list');return {
   viewport:{width:innerWidth,height:innerHeight},theme:document.documentElement.dataset.theme,x:b.x,y:b.y,right:b.right,bottom:b.bottom,
   scrollHeight:dialog.scrollHeight,clientHeight:dialog.clientHeight,scrollWidth:dialog.scrollWidth,clientWidth:dialog.clientWidth,
   listHeight:list.getBoundingClientRect().height,backdrop:getComputedStyle(dialog,'::backdrop').backdropFilter};}));
  await page.screenshot({path:info.outputPath('library-'+viewport.width+'x'+viewport.height+'-'+theme+'.png'),animations:'disabled'});
 }
 await fs.writeFile(info.outputPath('library-layout.json'),JSON.stringify(facts,null,2));
 for(const value of facts){expect(value.x).toBeGreaterThanOrEqual(0);expect(value.y).toBeGreaterThanOrEqual(0);expect(value.right).toBeLessThanOrEqual(value.viewport.width+1);
  expect(value.scrollHeight).toBeLessThanOrEqual(value.clientHeight+1);expect(value.scrollWidth).toBeLessThanOrEqual(value.clientWidth+1);expect(value.listHeight).toBeLessThanOrEqual(value.viewport.height*.45+1);expect(value.backdrop).toBe('none');}
 expect(errors).toEqual([]);
});

test('Escape cancels a late acknowledged detection without closing the parent or selecting a stale game',async({page})=>{
 const {errors,commands}=await start(page);let release,accepted;const gate=new Promise(resolve=>release=resolve),begun=new Promise(resolve=>accepted=resolve);
 await page.route('**'+BASE+'/detections',async route=>{const response=await route.fetch();expect(response.status()).toBe(202);accepted(await response.json());await gate;await route.fulfill({response});});
 await openLibrary(page);await loaded(page);await page.locator('#np-library-list').getByRole('button',{name:/Fixture library game/}).click();const receipt=await begun;
 await expect(page.locator('#np-library-progress')).toBeVisible();
 await expect(page.locator('#np-library-progress-title')).toContainText('Fixture library game');
  const cat=page.locator('#np-library-progress img');
  await expect(cat).toBeVisible();
  await cat.evaluate(img=>img.decode());
  expect(await cat.evaluate(img=>img.currentSrc)).toContain('nekogif4.gif');
  await page.addStyleTag({content:'#np-library-progress img { animation: none !important }'});
  const first=await cat.screenshot();
  await expect.poll(async()=>first.equals(await cat.screenshot())).toBe(false);

 await expect(page.locator('#np-library-meter')).not.toHaveAttribute('value',/.+/);
 await page.keyboard.press('Escape');await expect(page.locator('#np-library-list')).toBeVisible();await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
 const cancelled=page.waitForResponse(response=>new URL(response.url()).pathname===BASE+'/detections/'+receipt.detection_id && response.request().method()==='DELETE');release();expect((await cancelled).status()).toBe(200);
 await expect(page.locator('#np-game-enabled')).not.toBeChecked();await expect(page.locator('#np-btn-next')).toBeEnabled();
 await openLibrary(page);await loaded(page);await expect(page.locator('#np-choose-input')).toBeEnabled();
 expect(commands.filter(value=>value.path===BASE+'/imports')).toEqual([]);expect(errors).toEqual([]);
});

test('manual candidates render literal metadata and a failed selection keeps the dialog open',async({page})=>{
 const {errors,commands}=await start(page),installation_id='a'.repeat(32),detection_id='b'.repeat(32),name='<img src=x onerror="window.__libraryXss=1">';
 await page.route('**'+BASE+'/scan',route=>route.fulfill({json:{success:true,items:[{installation_id,store:'epic',store_id:'fixture',name,directory_name:'Synthetic'}],diagnostics:[]}}));
 const files=[{name:'scene.int',size:10,last_modified:0}],candidate={profile_id:'fixture:library',version:'1.0.0',name:'Test profile <literal>',edition:'Edition <literal>',confirmed:true,files,selection_id:'c'.repeat(32)};
 await page.route('**'+BASE+'/detections',route=>route.fulfill({status:202,json:{success:true,detection_id,installation_id,name,state:'ready',revision:1,
  progress:{phase:'hashing',done:10,total:10},status:'ambiguous',matched:false,candidates:[candidate,{...candidate,profile_id:'fixture:second',name:'Second profile',selection_id:'d'.repeat(32),confirmed:true}]}}));
 await page.evaluate(()=>{
  ScriptNekoGameLibrary.dispose();window.__libraryChoices=[];window.__libraryBusy=[];
  window.ScriptNekoGameLibrary=ScriptNekoGameLibraryModule.mount({document,api:scriptNekoApi,EventSource,translate:t,onBusy:value=>window.__libraryBusy.push(value),
   onSelect:async value=>{window.__libraryChoices.push(structuredClone(value));if(window.__libraryChoices.length===1)throw new Error('Synthetic save failure');
    await new Promise(resolve=>{window.__libraryChooseRelease=resolve;});}});
 });
 await page.evaluate(()=>ScriptNekoGameLibrary.open());await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(1);await expect(page.locator('#np-library-list img')).toHaveCount(0);
 await expect(page.locator('#np-library-list [data-recipe-group="other"]')).toHaveJSProperty('open',true);
 await page.locator('#np-library-list .sn-game-library-game').click();await expect(page.locator('#np-library-candidates .sn-game-library-candidate')).toHaveCount(2);
 expect(await page.evaluate(()=>window.__libraryChoices.length)).toBe(0);expect(await page.evaluate(()=>window.__libraryXss)).toBeUndefined();
 await page.locator('#np-library-candidates button').first().click();await expect(page.locator('#np-library-error')).toBeVisible();await expect(page.locator('#np-game-library')).toBeVisible();
 // A failed handoff must release the wizard so retry and manual input stay available.
 expect(await page.evaluate(()=>window.__libraryBusy.at(-1))).toBe(false);
 await page.locator('#np-library-candidates button').first().click();await expect(page.locator('#np-library-close')).toBeDisabled();await expect(page.locator('#np-library-cancel')).toBeDisabled();
 await page.keyboard.press('Escape');await page.evaluate(()=>ScriptNekoGameLibrary.close());await expect(page.locator('#np-game-library')).toBeVisible();
 await page.evaluate(()=>window.__libraryChooseRelease());await expect(page.locator('#np-library-list [aria-pressed="true"]')).toHaveCount(1);
 const choices=await page.evaluate(()=>window.__libraryChoices);expect(choices).toHaveLength(2);expect(Object.keys(choices[0]).sort()).toEqual(['selection_id','installation_id','name','profile_id','profile_version','files','status'].sort());
 expect(commands.filter(value=>value.method==='DELETE' && value.path.startsWith(BASE+'/detections/'))).toEqual([]);expect(errors).toEqual([]);
});

test('unavailable libraries hide the choice and scan failures have a retryable empty state',async({page})=>{
 const {errors}=await start(page);
 await page.route('**'+BASE+'/capabilities',route=>route.fulfill({json:{success:true,available:false,stores:[]}}));
 await page.evaluate(()=>closeNewProjectWizard());await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);await page.locator('.btn-new-project').first().click();
 await expect(page.locator('#np-library-status')).toContainText('unavailable');await expect(page.locator('#np-choose-input')).toBeEnabled();
 await page.unroute('**'+BASE+'/capabilities');let fail=true;
 await page.route('**'+BASE+'/scan',route=>fail?route.fulfill({status:503,json:{success:false,code:'unavailable',error:'Synthetic failure'}}):route.fulfill({json:{success:true,items:[],diagnostics:[]}}));
 await page.locator('#np-source-library').click();
 await page.locator('#np-library-refresh').click();await expect(page.locator('#np-library-error')).toBeVisible();fail=false;await page.locator('#np-library-refresh').click();
 await expect(page.locator('#np-library-error')).toBeHidden();await expect(page.locator('#np-library-status')).toContainText('No installed games');
 await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);expect(errors).toEqual([]);
});

test('filename candidates are expanded while unmatched and unchecked games stay in a searchable collapsed group',async({page},info)=>{
 const {errors,commands}=await start(page);
 const items=['candidate','none','unchecked'].map((recipe_hint,index)=>({installation_id:String(index+1).repeat(32),store:'steam',store_id:'fixture-'+index,
  name:recipe_hint==='candidate'?'Possible game':recipe_hint==='none'?'Manual game':'Unchecked game',directory_name:'Synthetic-'+index,recipe_hint}));
 await page.route('**'+BASE+'/scan',route=>route.fulfill({json:{success:true,items,diagnostics:[]}}));
 await openLibrary(page);await loaded(page);
 const possible=page.locator('[data-recipe-group="candidate"]'),others=page.locator('[data-recipe-group="other"]');
 await expect(possible).toContainText('Possible recipes (1)');await expect(possible).toContainText('verify its version');
 await expect(possible.getByRole('button',{name:/Possible game/})).toBeVisible();
 await expect(others).toHaveJSProperty('open',false);await expect(others.getByRole('button',{name:/Manual game/})).toBeHidden();
 await others.locator('summary').click();await expect(others.getByRole('button',{name:/Manual game/})).toBeVisible();
 await expect(others.getByRole('button',{name:/Unchecked game/})).toContainText('Click to check files');
 await page.locator('#np-library-search').fill('Manual game');await expect(others).toHaveJSProperty('open',true);
 await expect(others.getByRole('button',{name:/Manual game/})).toBeVisible();await expect(possible).toHaveCount(0);
 await page.locator('#np-library-search').fill('');await expect(others).toHaveJSProperty('open',false);
 expect(commands.filter(value=>value.path===BASE+'/detections')).toEqual([]);
 for(const width of [1366,390])for(const theme of ['light','dark']){
  await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  await page.screenshot({path:info.outputPath('library-groups-'+width+'-'+theme+'.png'),animations:'disabled'});
  expect(await page.locator('#np-game-library').evaluate(node=>node.scrollWidth<=node.clientWidth+1&&document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 }
 for(let index=0;index<60;index++)items.push({installation_id:(index+20).toString(16).padStart(32,'0'),store:'steam',store_id:'many-'+index,
  name:'More candidate '+index,directory_name:'Many-'+index,recipe_hint:'candidate'});
 await page.locator('#np-library-refresh').click();
 await expect(possible).toContainText('Possible recipes (61)');await expect(others).toContainText('Other games (2)');
 await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(62);
 await expect(page.locator('#np-library-more')).toBeVisible();await page.locator('#np-library-more').click();
 await expect(page.locator('#np-library-list .sn-game-library-game')).toHaveCount(63);
 expect(errors).toEqual([]);
});

test('bundled support is enabled once after an exact match, never from a store ID or scan hint',async({page})=>{
 const {errors,commands}=await start(page);
 const item={installation_id:'1'.repeat(32),store:'steam',store_id:'3344960',name:'Natsume',directory_name:'Local',recipe_hint:'bundled'};
 const choice={profile_id:'fixture:library',version:'1.0.0',name:'Synthetic',edition:'Verified',confirmed:true,auto_enable:true,
  files:[{name:'scene.int',size:10,last_modified:0}],selection_id:'c'.repeat(32)};
 let runs=0;
 await page.route('**'+BASE+'/scan',route=>route.fulfill({json:{success:true,items:[item],diagnostics:[]}}));
 await page.route('**'+BASE+'/detections',route=>route.fulfill({json:{success:true,installation_id:item.installation_id,name:item.name,
  detection_id:String(++runs).repeat(32),revision:1,state:'ready',progress:{phase:'hashing',done:10,total:10},
  status:runs===1?'no_match':'confirmed',matched:runs>1,candidates:runs===1?[]:[choice]}}));
 const saved=[];
 await page.route('**'+BASE+'/activate',route=>{
  saved.push(route.request().postDataJSON());
  return route.fulfill({json:{success:true,selection_id:choice.selection_id}});
 });
 await page.evaluate(async()=>{
  ScriptNekoGameLibrary.dispose();window.__choices=[];
  window.ScriptNekoGameLibrary=ScriptNekoGameLibraryModule.mount({document,api:scriptNekoApi,EventSource,translate:t,
   onSelect:async value=>window.__choices.push(value)});
  await window.ScriptNekoGameLibrary.open();
 });
 const game=page.locator('[data-recipe-group="candidate"] button',{hasText:'Natsume'});
 await game.click();
 await expect(page.locator('#np-library-progress')).toBeHidden();
 expect(saved).toEqual([]);expect(runs).toBe(1);
 await page.locator('#np-library-back').click();await game.click();
 await expect.poll(()=>page.evaluate(()=>window.__choices.length)).toBe(1);
 expect(saved).toEqual([{selection_id:choice.selection_id}]);expect(runs).toBe(2);
 expect(commands.filter(entry=>entry.path.includes('/settings/plugins'))).toEqual([]);
 expect(errors).toEqual([]);
});

test('library import shows one native cancel button and readable bytes under the stage list',async({page},info)=>{
 await page.addInitScript(()=>{window.EventSource=undefined;});
 const {errors}=await start(page);
 let cancelled=0,receipt;
 await page.route('**'+BASE+'/imports',route=>{
  const plan=route.request().postDataJSON();
  receipt={success:true,import_id:plan.operation_id,kind:'import',state:'receiving',can_cancel:true,revision:1,source_transport:'library',
   source_locale:plan.source_locale,target_locale:plan.target_locale,import_kinds:plan.import_kinds,requires_upload:false,
   upload:{part_size:8388608,total_bytes:3368172907,received_bytes:8388608,sealed:false,
    sources:[{name:'scene.int',size:3368172907,received_bytes:8388608,parts:[{position:0,size:8388608,sha256:'a'.repeat(64)}]}]},project:null,files:[],templates:[]};
  return route.fulfill({json:receipt});
 });
 await page.route('**/game-assets/imports/*/cancel',route=>{cancelled++;return route.fulfill({json:{...receipt,revision:receipt.revision+1,state:'cancelled',can_cancel:false}});});
 await page.route('**/game-assets/imports/*',route=>route.fulfill({json:receipt}));
 await page.route('**/game-assets/imports/*/events',route=>route.abort());
 await openLibrary(page);await loaded(page);
 await page.locator('#np-library-list').getByRole('button',{name:/Fixture library game/}).click();
 const button=page.locator('#np-library-actions [data-native-import-cancel]');
 await expect(button).toBeVisible({timeout:15000});
 await expect(page.locator('#np-library-percent')).toContainText('MB');
 await expect(page.locator('#np-library-ratio')).toHaveText('<1%');
 await expect(page.locator('#np-library-steps li')).toHaveCount(1);
 await expect(page.locator('.sn-game-import-progress-layer')).toBeHidden();
 await page.locator('#np-game-library').screenshot({path:info.outputPath('library-cancel.png')});
 receipt.revision++;
 receipt.upload.total_bytes=receipt.upload.sources[0].size=8388608;
 receipt.upload.sealed=true;
 receipt.progress={phase:'seal',done:4194304,total:8388608};
 await expect(page.locator('#np-library-ratio')).toHaveText('50%',{timeout:10000});
 await expect(page.locator('.sn-library-amount small')).toHaveText('Stage progress');
 await expect(page.locator('#np-library-steps')).toContainText('Verifying checksums');
 for (const width of [390,1366]) {
  await page.setViewportSize({width,height:800});
  const panel=page.locator('#np-library-progress');
  expect(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
  await panel.screenshot({path:info.outputPath('seal-'+width+'.png')});
 }
 receipt.revision++;
 receipt.progress.done=8388608;
 await expect(page.locator('#np-library-ratio')).toHaveText('',{timeout:10000});
 await expect(page.locator('#np-library-meter')).not.toHaveAttribute('value',/.+/);
 await button.click();await expect.poll(()=>cancelled).toBe(1);
 await expect(page.locator('#np-game-new-attempt')).toBeVisible();
 expect(errors).toEqual([]);
});

for(const reducedMotion of ['reduce','no-preference'])test('library scan animates a centered bar without a cat: '+reducedMotion,async({page})=>{
 await page.emulateMedia({reducedMotion});
 await start(page);await loaded(page);
 let release;const gate=new Promise(resolve=>release=resolve);
 await page.route('**'+BASE+'/scan',async route=>{await gate;await route.continue();});
 await page.locator('#np-library-refresh').click();
 try {
  const panel=page.locator('#np-library-progress'),cat=panel.locator('img');
  await expect(cat).toBeHidden();
  const bar=panel.locator('progress');
  await expect(bar).toBeVisible();
  for(const width of [1366,390]){
   await page.setViewportSize({width,height:768});
   const box=await bar.boundingBox(),parent=await panel.boundingBox();
   expect(Math.abs(box.x+box.width/2-parent.x-parent.width/2)).toBeLessThan(2);
   const first=await bar.screenshot();
   await expect.poll(async()=>first.equals(await bar.screenshot())).toBe(false);
  }
 } finally {release();}
 await loaded(page);
});

test('short windows keep wizard actions and both ends of the library reachable',async({page})=>{
 await page.setViewportSize({width:640,height:232});
 await start(page);await openLibrary(page);await loaded(page);
 const body=page.locator('#new-project-wizard .sn-project-wizard-body');
 const rows=page.locator('#np-library-list .sn-game-library-game');
 for(const [width,height] of [[640,232],[768,304],[853,352],[960,412],[640,360],[1280,592],[1366,768],[320,480]]){
  await page.setViewportSize({width,height});
  await page.evaluate(()=>document.fonts.ready);
  const metrics=await body.evaluate(el=>({height:el.clientHeight,overflow:el.scrollWidth-el.clientWidth}));
  expect(metrics.height).toBeGreaterThanOrEqual(Math.min(200,height/2));
  expect(metrics.overflow).toBeLessThanOrEqual(1);
  if(width<=680)expect(await page.locator('#np-library-store').evaluate(el=>el.clientWidth)).toBeGreaterThanOrEqual(180);
  for(const item of [rows.last(),rows.first(),page.locator('#np-library-refresh'),page.locator('#np-source-manual')]){
   await item.scrollIntoViewIfNeeded();
   await expect(item).toBeInViewport({ratio:0.98});
   await item.click({trial:true});
  }
  for(const action of ['#np-btn-back','#np-btn-next','#new-project-wizard .sn-wizard-header .modal-close']){
   await expect(page.locator(action)).toBeInViewport({ratio:0.98});
  }
 }
 await page.setViewportSize({width:640,height:232});
 await page.locator('#np-btn-back').click();
 await expect(page.locator('#np-step-1')).toBeVisible();
 await expect(page.locator('#np-btn-next')).toBeInViewport({ratio:0.98});
});
