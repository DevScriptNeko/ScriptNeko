'use strict';
const {test,expect}=require('@playwright/test');
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..');
const template=fs.readFileSync(path.join(root,'appearance/neko/project-wizard.html'),'utf8');
const expert=template.match(/<details id="np-game-assets"[\s\S]*?<\/details>/)[0];
const picker=fs.readFileSync(path.join(root,'appearance/neko/game-library-picker.html'),'utf8');
const cat=picker.match(/<section id="np-library-progress"[^>]*>\s*(<picture[\s\S]*?<\/picture>)/)[1]
 .replace(/{{[^}]*name='(nekogif\d*\.gif)'[^}]*}}/,(_,file)=>'data:image/gif;base64,'+fs.readFileSync(path.join(root,'appearance/neko',file)).toString('base64'));
const css=['appearance/neko/theme.css','static/wizard-review.css'].map(file=>fs.readFileSync(path.join(root,file),'utf8')).join('\n');
const id='a'.repeat(32),projectId='b'.repeat(32);
const profile=()=>({profile_id:'catsystem2:island',version:'1.0.0',name:'ISLAND',engine:'CatSystem2',edition:'English PC',description:'Native scenarios and editable graphics.',plugin_id:'catsystem2',
 sources:[{name:'scene.int',archive:{codec_id:'catsystem2:kif',version:'1.0.0',config:{}},rules:[]},{name:'image.int',archive:{codec_id:'catsystem2:kif',version:'1.0.0',config:{}},rules:[]}],availability:{read:true,write:true,reason:null}});
async function start(page,{language='en',theme='dark',width=1366,profiles=[profile()],draft=null}={}) {
 await page.setViewportSize({width,height:width<600?844:900});
 const messages=JSON.parse(fs.readFileSync(path.join(root,'locales',language+'.json'),'utf8')).messages;
 await page.setContent('<html class="neko-base neko-workspace neko-tools" data-neko-page="index" lang="'+language+'" data-theme="'+theme+'"><head><style>'+css+'</style></head><body class="v3-app"><div id="new-project-wizard" class="modal-overlay active"><div class="modal modal-xl sn-project-wizard" data-file-source="manual"><header class="modal-header"><h2>New project</h2></header><div class="modal-content sn-project-wizard-body"><div id="np-step-10" class="editor-step active" style="display:flex"><fieldset><label><input type="radio" name="np-mode" id="np-mode-manual" checked>Manual</label><label><input type="radio" name="np-mode" id="np-mode-ai">AI</label></fieldset><div class="sn-wizard-source-grid"><section id="np-library-progress" hidden>'+cat+'</section></div><div class="sn-wizard-intake-summary"><div id="np-standard-import">Standard ZIP import</div>'+expert+'</div></div></div><footer class="panel-footer"><button type="button" class="btn btn-primary">Next</button></footer></div></div></body></html>');
 await page.evaluate(({messages,profiles,id,projectId})=>{
  window.__nativeCalls=[];window.__nativeDraft=null;window.__nativeReady=false;window.__nativeEvents=null;
  window.t=(key,values={})=>Object.entries(values).reduce((text,[name,value])=>text.replaceAll('{'+name+'}',String(value)),messages[key] || key);
  document.querySelectorAll('[data-i18n]').forEach(node=>node.textContent=t(node.dataset.i18n));
  document.querySelectorAll('[data-i18n-placeholder]').forEach(node=>node.placeholder=t(node.dataset.i18nPlaceholder));
  const ready=()=>({import_id:id,source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],can_cancel:false,state:'ready',revision:3,project:{id:projectId,name:'Island test',folder:'project-island-test'},files:['BAD_01.cst'],templates:['CatSystem2 CST'],progress:{phase:'ready',done:2,total:2}});
  const preparing=()=>({import_id:id,source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],can_cancel:true,state:'preparing',revision:1,project:null,files:[],templates:[],progress:{phase:'extract',done:1,total:2}});
  let uploaded=[];
  const receiving=()=>({import_id:id,source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],can_cancel:true,state:'receiving',requires_upload:true,revision:uploaded.reduce((n,source)=>n+source.parts.length,1),project:null,files:[],templates:[],
   upload:{part_size:8388608,total_bytes:uploaded.reduce((n,source)=>n+source.size,0),received_bytes:uploaded.reduce((n,source)=>n+source.received_bytes,0),sealed:false,sources:structuredClone(uploaded)}});
  if(!crypto.subtle)Object.defineProperty(crypto,'subtle',{value:{digest:async()=>new Uint8Array(32).buffer}});
  window.scriptNekoApi={operationId:()=>id,request:async(url,options={})=>{
   __nativeCalls.push({url,method:options.method || 'GET',json:options.json,bytes:options.body?.byteLength || 0});
   if(url.endsWith('/profiles'))return {items:profiles};
   if(url.endsWith('/imports')){if(!uploaded.length)uploaded=options.json.files.map(file=>({...file,received_bytes:0,parts:[]}));return receiving();}
   if(options.method==='PUT'){
    const parts=url.match(/\/sources\/(.+)\/parts\/(\d+)$/),source=uploaded.find(source=>source.name===parts[1].split('/').map(decodeURIComponent).join('/'));
    source.parts.push({position:Number(parts[2]),size:options.body.byteLength,sha256:options.headers['X-Part-SHA256']});source.received_bytes+=options.body.byteLength;return {import_id:id,kind:'import',state:'receiving',revision:source.parts.length,part:{source_name:source.name,...source.parts.at(-1)}};
   }
   if(url.endsWith('/seal'))return preparing();
   return __nativeReady?ready():preparing();
  }};
  window.ScriptNekoWizardBridge={read:()=>__nativeDraft,write:async(_owner,value)=>{__nativeDraft=structuredClone(value);return true;},onReady:(_owner,callback)=>window.__nativeOnReady=callback};
  window.EventSource=class {
   constructor(url){this.url=url;this.events=new Map();this.readyState=1;window.__nativeEvents=this;}
   addEventListener(kind,listener){this.events.set(kind,listener);}
   close(){this.closed=true;}
   emit(value){this.events.get('progress')({data:JSON.stringify(value)});}
  };
  window.__nativeReceipt=ready;
  window.__nativeReceiving=receiving;
 },{messages,profiles,id,projectId});
 await page.addScriptTag({path:path.join(root,'static/game-assets.js')});
 await page.evaluate(draft=>ScriptNekoGameAssets.reset(draft),draft);
 if(profiles.length || draft?.enabled)await expect(page.locator('#np-game-assets')).toBeVisible();
}
async function choose(page) {
 await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').check();
 await page.locator('#np-game-profile').selectOption('catsystem2:island');
 await page.locator('#np-game-files').setInputFiles([{name:'scene.int',mimeType:'application/octet-stream',buffer:Buffer.from('native-scenes')},
  {name:'image.int',mimeType:'application/octet-stream',buffer:Buffer.from('native-images')}]);
 await expect(page.locator('#np-game-file-list li')).toHaveCount(2);
}

test('profile choices and selected help display declared PC, Steam and GOG, search localized metadata and escape invalid fields',async({page},info)=>{
 for(const language of ['en','pl']) {
  const profiles=[
   {...profile(),profile_id:'catsystem2:steam',name:'Steam example',platform:'pc',distribution:'steam'},
   {...profile(),profile_id:'catsystem2:gog',name:'Offline edition',platform:'pc',distribution:'gog'},
   {...profile(),profile_id:'catsystem2:missing',name:'Steam PC title without metadata'},
   {...profile(),profile_id:'catsystem2:malicious',name:'Untrusted metadata example',platform:'<img src=x onerror=alert(1)>',distribution:'<script>alert(1)</script>'}
  ];
  await start(page,{language,profiles});await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').check();
  const search=page.locator('#np-game-search'),select=page.locator('#np-game-profile'),help=page.locator('#np-game-profile-help');
  await expect(select.locator('option[value="catsystem2:steam"]')).toContainText('PC / Steam');
  await expect(select.locator('option[value="catsystem2:gog"]')).toContainText('PC / GOG');
  await search.fill('gog');await expect(select.locator('option')).toHaveCount(2);
  await select.selectOption('catsystem2:gog');await expect(help.locator('[data-profile-metadata="platform"]')).toHaveText('PC');
  await expect(help.locator('[data-profile-metadata="distribution"]')).toHaveText('GOG');
  await search.fill(language==='pl'?'nieznana':'unknown');await expect(select.locator('option')).toHaveCount(4);
  await search.fill('');await select.selectOption('catsystem2:missing');
  await expect(help.locator('[data-metadata-value="unknown"]')).toHaveCount(2);
  await expect(help.locator('[data-profile-metadata="distribution"]')).toHaveText(language==='pl'?'Dystrybucja nieznana':'Distribution unknown');
  await select.selectOption('catsystem2:malicious');await expect(help.locator('[data-metadata-value="unknown"]')).toHaveCount(2);
  await expect(help.locator('img,script')).toHaveCount(0);await expect(select).not.toContainText('<img');
  await page.screenshot({path:info.outputPath('profile-metadata-'+language+'.png'),animations:'disabled'});
 }
});
async function expectInlineProgress(page) {
 const panel=page.locator('.sn-wizard-source-grid > #np-archive-progress');
 const status=panel.locator('#np-game-status'),bar=panel.locator('progress#np-game-progress'),cat=panel.locator('picture img');
 await expect(page.locator('.sn-game-import-progress-layer')).toHaveCount(0);
 await expect(page.locator('.sn-project-wizard progress:visible')).toHaveCount(1);
 await expect(page.locator('.sn-wizard-source-grid picture img:visible')).toHaveCount(1);
 await expect.poll(()=>cat.evaluate(img=>img.complete && img.naturalWidth>0)).toBe(true);
 for(const part of [panel,status,bar,cat]){
  await expect(part).toBeVisible();
  await expect(part).toBeInViewport({ratio:0.99});
  await expect.poll(()=>part.evaluate(node=>{
   const box=node.getBoundingClientRect();
   return node.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2));
  })).toBe(true);
 }
 for(const part of [panel,status,page.locator('.sn-wizard-source-grid'),page.locator('.sn-project-wizard-body')]){
  expect(await part.evaluate(node=>node.scrollWidth<=node.clientWidth+1),String(part)+' overflows').toBe(true);
 }
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
}
async function expectProgressDismissed(page) {
 await expect(page.locator('.sn-game-import-progress-layer')).toHaveCount(0);
 await expect(page.locator('#np-archive-progress')).toBeHidden();
 await expect(page.locator('.sn-project-wizard progress:visible')).toHaveCount(0);
}

test('expert mode stays compact in both themes and mobile and does not select AI',async({page},info)=>{
 await start(page,{language:'pl'});await choose(page);
 await expect(page.locator('#np-standard-import')).toBeHidden();await expect(page.locator('#np-mode-manual')).toBeChecked();
 await page.locator('#np-mode-ai').check();await expect(page.locator('#np-game-file-list li')).toHaveCount(2);
 await page.locator('#np-mode-manual').check();
 for(const width of [1366,390,320])for(const theme of ['light','dark']){
  await page.setViewportSize({width,height:width<600?844:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  for(const selector of ['#np-game-assets','#np-game-fields','.sn-game-import-profile-fields','.sn-game-import-source'])
   expect(await page.locator(selector).evaluate(node=>node.scrollWidth<=node.clientWidth+1),selector+' overflows').toBe(true);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath('expert-'+theme+'-'+width+'.png'),animations:'disabled'});
 }
 await page.locator('#np-game-enabled').uncheck();await expect(page.locator('#np-standard-import')).toBeVisible();
 await expect(page.locator('#np-game-fields')).toBeHidden();
});

test('search filters installed profiles and profile names are rendered as text',async({page})=>{
 const extra={...profile(),profile_id:'catsystem2:other',name:'Other <img src=x onerror=alert(1)>',edition:'Demo'};
 await start(page,{profiles:[profile(),extra]});await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').check();
 await page.locator('#np-game-search').fill('island');await expect(page.locator('#np-game-profile option')).toHaveCount(2);
 await page.locator('#np-game-profile').selectOption('catsystem2:island');await page.locator('#np-game-search').fill('other');
 await expect(page.locator('#np-game-profile option')).toHaveCount(3);await page.locator('#np-game-profile').selectOption('catsystem2:other');
 await expect(page.locator('#np-game-assets img')).toHaveCount(0);
});

test('imports stream progress and resume the saved operation without a second upload',async({page},info)=>{
 await start(page);await choose(page);
 await page.evaluate(()=>{window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']});});
 await expect(page.locator('#np-game-status')).toContainText('Extracting');
 await expectInlineProgress(page);
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);
 expect(await page.evaluate(()=>__nativeCalls.filter(call=>call.url.endsWith('/imports')).length)).toBe(1);
 expect(await page.evaluate(()=>__nativeCalls.filter(call=>call.method==='PUT').length)).toBe(2);
 expect(await page.evaluate(()=>__nativeCalls.filter(call=>call.url.endsWith('/seal')).length)).toBe(1);
 expect(await page.evaluate(()=>__nativeDraft.operation_id)).toBe(id);
 await page.evaluate(()=>__nativeEvents.emit({import_id:'a'.repeat(32),source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],can_cancel:true,state:'preparing',revision:2,progress:{phase:'graphics',done:7,total:12}}));
 await expect(page.locator('#np-game-status')).toContainText('7 / 12');
 await expectInlineProgress(page);
 await page.screenshot({path:info.outputPath('expert-progress.png'),animations:'disabled'});
 await page.evaluate(()=>{__nativeReady=true;__nativeEvents.emit(__nativeReceipt());});
 const result=await page.evaluate(()=>__nativeCompletion);expect(result.project.id).toBe(projectId);
 await expect(page.locator('#np-game-status')).toContainText('ready');
 await expectProgressDismissed(page);
 await page.evaluate(()=>ScriptNekoGameAssets.reset(__nativeDraft));
 await expect(page.locator('#np-game-profile')).toBeDisabled();
 const resumed=await page.evaluate(()=>ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}));
 expect(resumed.project.id).toBe(projectId);expect(await page.evaluate(()=>__nativeCalls.filter(call=>call.url.endsWith('/imports')).length)).toBe(1);
});

test('a profile without write support cannot start an expert import',async({page})=>{
 const unavailable=profile();unavailable.availability.write=false;
 await start(page,{profiles:[unavailable]});await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').check();
 await expect(page.locator('#np-game-profile option[value="catsystem2:island"]')).toHaveAttribute('disabled','');await expect(page.locator('#np-game-choose')).toBeDisabled();
 expect(await page.evaluate(()=>__nativeCalls.some(call=>call.method==='POST'))).toBe(false);
});

test('an interrupted part upload keeps a single inline progress panel visible across scroll positions and resumes after archive reselection',async({page},info)=>{
 test.slow(); // Six layouts, two scroll positions each, then a full retry.
 await start(page);await choose(page);
 await page.evaluate(()=>{const filler=document.createElement('div');filler.style.height='1100px';document.querySelector('#np-game-status').before(filler);const body=document.querySelector('.sn-project-wizard-body');body.scrollTop=body.scrollHeight;});
 await page.evaluate(id=>{
  const original=scriptNekoApi.request;let interrupted=false,sealed=false;
  scriptNekoApi.request=async(url,options={})=>{
   if((options.method || 'GET')==='GET' && url.endsWith('/imports/'+id) && interrupted && !sealed)return __nativeReceiving();
   const receipt=await original(url,options);
   if(url.endsWith('/seal'))sealed=true;
   if(options.method==='PUT' && !interrupted){
    await new Promise(resolve=>window.__releaseNativePart=resolve);interrupted=true;
    throw Object.assign(new Error('Response lost after the part was received'),{uncertain:true});
   }
   return receipt;
  };
  window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code || error.message);
 },id);
 await expect.poll(()=>page.evaluate(()=>typeof __releaseNativePart==='function')).toBe(true);
 await expect(page.locator('#np-game-progress')).toBeVisible();
 await expect(page.locator('#np-game-status')).toContainText('Receiving the original');
 for(const width of [1366,390,320])for(const theme of ['light','dark']){
  await page.setViewportSize({width,height:width<600?740:768});
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  for(const end of [false,true]){
   await page.locator('.sn-project-wizard-body').evaluate((body,end)=>{body.scrollTop=end?body.scrollHeight:0;},end);
   await expectInlineProgress(page);
  }
  await page.screenshot({path:info.outputPath('inline-import-'+width+'-'+theme+'.png'),animations:'disabled'});
 }
 await page.evaluate(()=>__releaseNativePart());await page.evaluate(()=>__nativeCompletion);
 await expectProgressDismissed(page);
 await page.evaluate(()=>ScriptNekoGameAssets.reset(__nativeDraft));
 const pending=await page.evaluate(()=>ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code));
 expect(pending).toBe('gameAssets.reselectArchives');
 await expectProgressDismissed(page);
 await expect(page.locator('#np-game-status')).toContainText('Select the same original archives');
 await expect(page.locator('#np-game-progress')).toBeHidden();
 await expect(page.locator('#np-game-choose')).toBeEnabled();
 await page.locator('#np-game-files').setInputFiles([{name:'image.int',mimeType:'application/octet-stream',buffer:Buffer.from('native-images')},
  {name:'scene.int',mimeType:'application/octet-stream',buffer:Buffer.from('native-scenes')}]);
 await page.evaluate(()=>{window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']});});
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);
 expect(await page.evaluate(()=>__nativeCalls.filter(call=>call.method==='PUT').map(call=>call.url.split('/sources/')[1]))).toEqual(['scene.int/parts/0','image.int/parts/0']);
 expect(await page.evaluate(()=>__nativeCalls.filter(call=>call.url.endsWith('/seal')).length)).toBe(1);
 await page.evaluate(()=>{__nativeReady=true;__nativeEvents.emit(__nativeReceipt());});
 expect((await page.evaluate(()=>__nativeCompletion)).project.id).toBe(projectId);
});

test('manual import keeps the sleeping cat animated in short windows and with reduced motion',async({page},info)=>{
 await start(page,{language:'pl'});await choose(page);
 await page.evaluate(()=>{window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']});});
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);
 await page.emulateMedia({reducedMotion:'reduce'});
 for(const height of [768,540]){
  await page.setViewportSize({width:1024,height});
  await expectInlineProgress(page);
  const art=page.locator('#np-archive-progress img'), frame=await art.screenshot();
  await expect.poll(async()=>frame.equals(await art.screenshot())).toBe(false);
  await page.screenshot({path:info.outputPath('inline-import-reduce-'+height+'.png')});
 }
 await page.evaluate(()=>{__nativeReady=true;__nativeEvents.emit(__nativeReceipt());});
 expect((await page.evaluate(()=>__nativeCompletion)).project.id).toBe(projectId);
});

test('closing and resetting the import view dismisses its progress without replacing the saved operation',async({page})=>{
 await start(page);await choose(page);
 await page.evaluate(()=>{window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code);});
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);await expectInlineProgress(page);
 const saved=await page.evaluate(()=>structuredClone(__nativeDraft));
 await page.evaluate(()=>ScriptNekoGameAssets.detach());
 expect(await page.evaluate(()=>__nativeCompletion)).toBe('gameAssets.detached');
 await expectProgressDismissed(page);
 expect(await page.evaluate(()=>__nativeDraft.operation_id)).toBe(saved.operation_id);
 await page.evaluate(()=>{document.querySelector('#new-project-wizard').classList.remove('active');document.querySelector('#new-project-wizard').classList.add('active');ScriptNekoGameAssets.reset(__nativeDraft);});
 await expectProgressDismissed(page);
 await page.evaluate(()=>{window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code);});
 await expectInlineProgress(page);
 await page.evaluate(()=>ScriptNekoGameAssets.reset(__nativeDraft));
 expect(await page.evaluate(()=>__nativeCompletion)).toBe('gameAssets.detached');
 await expectProgressDismissed(page);
 expect(await page.evaluate(()=>__nativeCalls.filter(call=>call.url.endsWith('/imports')).length)).toBe(1);
});

test('cancel stops an in-flight upload and keeps the progress visible until the worker confirms cancellation',async({page},info)=>{
 await start(page);await choose(page);
 await page.evaluate(()=>{
  const original=scriptNekoApi.request;window.__cancelCalls=0;
  window.__cancelReceipt=state=>({...__nativeReceipt(),project:null,files:[],templates:[],state,can_cancel:false,progress:{phase:state}});
  scriptNekoApi.request=async(url,options={})=>{
   if(url.endsWith('/cancel')){__cancelCalls++;return __cancelReceipt('cancelling');}
   if(options.method==='PUT'){
    const receipt=await original(url,options);window.__uploadPartEntered=true;
    await new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(options.signal.reason),{once:true}));return receipt;
   }
   if(__cancelCalls&&url.endsWith('/imports/'+'a'.repeat(32)))return __cancelReceipt('cancelling');
   return original(url,options);
  };
  window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code);
 });
 await expect.poll(()=>page.evaluate(()=>!!window.__uploadPartEntered)).toBe(true);
 const cancel=page.locator('[data-native-import-cancel]');await expect(cancel).toBeEnabled();await cancel.click();
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);
 await expect(cancel).toBeDisabled();await expect(page.locator('#np-game-status')).toContainText('Cancelling import');await expectInlineProgress(page);
 expect(await page.evaluate(()=>__nativeDraft.state)).toBe('cancelling');
 await page.screenshot({path:info.outputPath('cancelling-import.png'),animations:'disabled'});
 await page.evaluate(()=>__nativeEvents.emit(__cancelReceipt('cancelled')));
 expect(await page.evaluate(()=>__nativeCompletion)).toBe('gameAssets.cancelled');
 await expect(page.locator('#np-game-status')).toContainText('Import cancelled');
 await expectProgressDismissed(page);
 expect(await page.evaluate(()=>({state:__nativeDraft.state,parts:__nativeCalls.filter(call=>call.method==='PUT').length,seals:__nativeCalls.filter(call=>call.url.endsWith('/seal')).length,cancels:__cancelCalls})))
  .toEqual({state:'cancelled',parts:1,seals:0,cancels:1});
});

test('an unconfirmed cancellation survives reopening and retries the same operation without uploading again',async({page})=>{
 await start(page);await choose(page);
 await page.evaluate(()=>{
  const original=scriptNekoApi.request;window.__cancelCalls=0;
  scriptNekoApi.request=async(url,options={})=>{
   if(url.endsWith('/cancel')){
    __cancelCalls++;if(__cancelCalls===1)throw Object.assign(new Error('Lost cancellation ACK'),{uncertain:true});
    return {...__nativeReceipt(),project:null,files:[],templates:[],state:'cancelled',can_cancel:false};
   }
   return original(url,options);
  };
  window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code);
 });
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);
 await page.locator('[data-native-import-cancel]').click();
 expect(await page.evaluate(()=>__nativeCompletion)).toBe('gameAssets.cancelUnconfirmed');
 await expect(page.locator('[data-native-import-cancel]')).toHaveText('Retry cancellation');
 const before=await page.evaluate(()=>({id:__nativeDraft.operation_id,commands:__nativeCalls.filter(call=>call.method==='PUT'||call.url.endsWith('/imports')).length}));
 await page.evaluate(()=>{ScriptNekoGameAssets.detach();ScriptNekoGameAssets.reset(__nativeDraft);});
 await expect(page.locator('#np-game-status')).toContainText('Cancellation could not be confirmed');
 expect(await page.evaluate(()=>ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code))).toBe('gameAssets.cancelled');
 expect(await page.evaluate(()=>({id:__nativeDraft.operation_id,commands:__nativeCalls.filter(call=>call.method==='PUT'||call.url.endsWith('/imports')).length}))).toEqual(before);
 expect(await page.evaluate(()=>__cancelCalls)).toBe(2);expect(await page.evaluate(()=>__nativeDraft.state)).toBe('cancelled');
});

test('publication winning the cancel race is observed to completion without claiming the import was cancelled',async({page})=>{
 await start(page);await choose(page);
 await page.evaluate(()=>{
  const original=scriptNekoApi.request;window.__cancelCalls=0;
  scriptNekoApi.request=async(url,options={})=>{
   if(url.endsWith('/cancel')){__cancelCalls++;throw Object.assign(new Error('Publication started'),{code:'publication_started',status:409});}
   const value=await original(url,options);
   return __cancelCalls&&url.endsWith('/imports/'+'a'.repeat(32))?{...value,can_cancel:false,progress:{phase:'publishing'}}:value;
  };
  window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']}).catch(error=>error.code);
 });
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);await page.locator('[data-native-import-cancel]').click();
 await expect(page.locator('#np-game-status')).toContainText('Cancellation is no longer available');
 await expect(page.locator('[data-native-import-cancel]')).toBeHidden();
 await page.evaluate(()=>{__nativeReady=true;__nativeEvents.emit(__nativeReceipt());});
 expect((await page.evaluate(()=>__nativeCompletion)).project.id).toBe(projectId);
 expect(await page.evaluate(()=>__nativeDraft.state)).toBe('ready');expect(await page.evaluate(()=>__cancelCalls)).toBe(1);
});

test('no installed game profile keeps the expert fold hidden',async({page})=>{
 await start(page,{profiles:[]});await expect(page.locator('#np-game-assets')).toBeHidden();await expect(page.locator('#np-standard-import')).toBeVisible();
});

test('unique nested source names bind to the exact profile path',async({page})=>{
 const nested={...profile(),sources:[{name:'data/scenario/scene.int'},{name:'data/graphics/image.int'}]};
 await start(page,{profiles:[nested]});await choose(page);
 await expect(page.locator('#np-game-file-list')).toContainText('data/scenario/scene.int');
 await page.evaluate(()=>{window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']});});
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);
 expect(await page.evaluate(()=>__nativeCalls.find(call=>call.url.endsWith('/imports')).json.files.map(file=>file.name))).toEqual(['data/scenario/scene.int','data/graphics/image.int']);
 await page.evaluate(()=>{__nativeReady=true;__nativeEvents.emit(__nativeReceipt());});await page.evaluate(()=>__nativeCompletion);
});

test('colliding archive basenames require explicit source pickers and preserve separate bindings',async({page})=>{
 const nested={...profile(),sources:[{name:'data/english/archive.int'},{name:'data/images/archive.int'}]};
 await start(page,{profiles:[nested]});await page.locator('#np-game-assets > summary').click();await page.locator('#np-game-enabled').check();
 await page.locator('#np-game-profile').selectOption('catsystem2:island');
 await expect(page.locator('#np-game-choose')).toBeHidden();await expect(page.locator('.sn-game-import-source-picker')).toHaveCount(2);
 await page.setViewportSize({width:390,height:844});
 expect(await page.locator('.sn-game-import-source-pickers').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
 await page.locator('#np-game-files').setInputFiles({name:'archive.int',mimeType:'application/octet-stream',buffer:Buffer.from('ambiguous')});
 await expect(page.locator('#np-game-status')).toContainText('Several profile sources');await expect(page.locator('#np-game-file-list li')).toHaveCount(0);
 for(const [name,content] of [['data/english/archive.int','scenario'],['data/images/archive.int','images']])
  await page.locator('.sn-game-import-source-picker').filter({hasText:name}).locator('input[type=file]').setInputFiles({name:'archive.int',mimeType:'application/octet-stream',buffer:Buffer.from(content)});
 await expect(page.locator('#np-game-file-list li')).toHaveCount(2);
 await page.evaluate(()=>{window.__nativeCompletion=ScriptNekoGameAssets.importFiles({name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image']});});
 await expect.poll(()=>page.evaluate(()=>!!__nativeEvents)).toBe(true);
 expect(await page.evaluate(()=>__nativeCalls.find(call=>call.url.endsWith('/imports')).json.files)).toEqual([{name:'data/english/archive.int',size:8},{name:'data/images/archive.int',size:6}]);
 await page.evaluate(()=>{__nativeReady=true;__nativeEvents.emit(__nativeReceipt());});await page.evaluate(()=>__nativeCompletion);
});
