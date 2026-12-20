'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),project='b'.repeat(32),source=fs.readFileSync(path.join(root,'appearance/neko/game-patch.html'),'utf8');
const messages=JSON.parse(fs.readFileSync(path.join(root,'locales/pl.json'),'utf8')).messages;
const styles=['appearance/neko/theme.css','static/workspace-media.css'].map(file=>fs.readFileSync(path.join(root,file),'utf8')).join('\n');
const scripts=['browser-scope.js','game-assets-export.js','editor-game-patch.js'].map(p=>fs.readFileSync(path.join(root,'static',p),'utf8'));
let browser;
test.before(async()=>{browser=await chromium.launch({headless:true});});test.after(async()=>{await browser?.close();});
const exported=(id,images,state='preparing',revision=1)=>({kind:'export',import_id:id,source_import_id:'c'.repeat(32),project:{id:project},state,revision,
 selection:{include_images:images},progress:{phase:'rebuilding',done:1,total:2},outputs:state==='ready'?[{name:'scene.arc',size:100,sha256:'a'.repeat(64)}]:[]});
const release=(id,exportId,state='preparing',revision=1)=>({operation_id:id,export_id:exportId,project_id:project,state,revision,can_cancel:state==='preparing',progress:{phase:'packing',done:1,total:2},error:null,
 package:state==='ready'?{filename:'test_patch.zip',size:500,payload_size:50,changed_files:1,runtime_version:'1',sha256:'a'.repeat(64)}:null});
async function fixture({width=1440,height=900,available=true,exportImmediate=false,lostPatch=false,lostExtra=null,extraApiError=null,storageDenied=false,seedOperation=null,seedPreferences=null,preferenceVersion=2,seedPreferenceScope=null,apiError=null}={}){
 const context=await browser.newContext({viewport:{width,height}}),page=await context.newPage(),errors=[];
 const state={calls:[],exports:new Map(),patches:new Map(),uploads:new Map(),diagnostics:new Map(),diagnosticError:false,apiDiagnostic:null,lostPatch,lostExtra,apiError};
 page.on('pageerror',e=>errors.push(e.message));
 const setup=`
 window.t=(key,values={})=>((${JSON.stringify(messages)})[key]||key).replace(/\\{(\\w+)\\}/g,(_,k)=>String(values[k]??k));
 document.querySelectorAll('[data-i18n]').forEach(n=>{n.textContent=window.t(n.dataset.i18n)});
 let nextId=0;
 window.scriptNekoApi={operationId:()=> (++nextId).toString(16).padStart(32,'0'),request:async(url,options={})=>{
  const response=await fetch(url,{method:options.method||'GET',headers:options.headers||{'Content-Type':'application/json'},body:options.json?JSON.stringify(options.json):options.body,signal:options.signal});
  const value=await response.json();if(!response.ok)throw Object.assign(new Error(value.error||'HTTP failure'),{status:response.status,code:value.code,uncertain:value.uncertain,data:value});return value;
 }};
 window.__streams=[];window.EventSource=class extends EventTarget{
  constructor(url){super();this.url=url;this.readyState=1;this.closed=false;window.__streams.push(this);}close(){this.readyState=2;this.closed=true;}
 };
 ${storageDenied?"Storage.prototype.setItem=function(){throw new DOMException('denied','QuotaExceededError')};":''}
 ${seedPreferences?`if(!sessionStorage.getItem('preferences-seeded')){localStorage.setItem('scriptneko:game-patch-branding:v${preferenceVersion}:'+JSON.stringify(${JSON.stringify(seedPreferenceScope||['install','account','1',project])}),${JSON.stringify(JSON.stringify(seedPreferences))});sessionStorage.setItem('preferences-seeded','yes');}`:''}
 ${seedOperation?`sessionStorage.setItem('scriptneko:game-patch-operation:v1:'+JSON.stringify(['install','account','1','${project}']),${JSON.stringify(JSON.stringify(seedOperation))});`:''}
 `;
 const html=`<!DOCTYPE html><html class="neko-base neko-workspace neko-tools" data-theme="dark" lang="pl"><head><meta charset="UTF-8"><meta name="scriptneko-installation-id" content="install"><meta name="scriptneko-user-id" content="1"><style>${styles}</style></head><body class="v3-app" style="background:#101424"><button id="game-patch-toggle">Stwórz patch</button>${source}<script id="scriptneko-editor-bootstrap" type="application/json">${JSON.stringify({IS_ADMIN:true,PROJECT_ID:project,PROJECT_NAME:'Synthetic Island'})}</script><script>${setup}</script>${scripts.map(s=>'<script>'+s+'</script>').join('')}</body></html>`;
 await page.route('http://patch.test/**',async route=>{
  const request=route.request(),url=new URL(request.url()),body=request.headers()['content-type']?.includes('application/json')?request.postDataJSON():null;
  if(url.pathname==='/editor'){await route.fulfill({status:200,contentType:'text/html',body:html});return;}
  state.calls.push({path:url.pathname,method:request.method(),body});
  const json=async(value,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});
  if(url.pathname.endsWith('/game-assets')){
   if(available===null&&state.calls.filter(c=>c.path.endsWith('/game-assets')).length===1)return json({code:'unavailable'},503);
   return json({available:available??true});
  }
  const diagnosticMatch=/\/(?:game-assets\/exports|game-patches)\/([a-f0-9]{32})\/diagnostics$/.exec(url.pathname);
  if(diagnosticMatch){
   if(state.diagnosticError)return json({code:'unavailable'},503);
   const identity=diagnosticMatch[1];return json({operation_id:identity,project_id:project,state:'failed',diagnostic:state.diagnostics.get(identity)});
  }
  const uploadMatch=/\/game-patch-files\/([a-f0-9]{32})(?:\/(seal|files\/(\d+)))?$/.exec(url.pathname);
  if(uploadMatch){
   const uploadId=uploadMatch[1];let value=state.uploads.get(uploadId);
   if(request.method()==='POST'&&!uploadMatch[2]){
    if(extraApiError)return json({code:extraApiError,error:'C:\\private\\source\\path',uncertain:false},extraApiError==='invalid'?400:409);
    if(!value){value={upload_id:uploadId,state:'uploading',files:body.files.map(row=>({...row,received:0})),received_size:0,total_size:body.files.reduce((sum,row)=>sum+row.size,0)};state.uploads.set(uploadId,value);}
    if(state.lostExtra==='create'){state.lostExtra=null;return route.abort('connectionreset');}return json(value,201);
   }
   if(!value)return json({code:'not_found',uncertain:false},404);
   if(request.method()==='DELETE'){value.state='cancelled';return json(value);}
   if(request.method()==='PUT'){
    const index=Number(uploadMatch[3]),size=request.postDataBuffer()?.length||0;assert.equal(Number(url.searchParams.get('offset')),value.files[index].received);
    value.files[index].received+=size;value.received_size+=size;
    if(state.lostExtra==='put'){state.lostExtra=null;return route.abort('connectionreset');}return json(value);
   }
   if(uploadMatch[2]==='seal'){
    assert.equal(value.received_size,value.total_size);value.state='sealed';value.receipt_digest='f'.repeat(64);for(const file of value.files)file.sha256='e'.repeat(64);
    if(state.lostExtra==='seal'){state.lostExtra=null;return route.abort('connectionreset');}return json(value);
   }
   return json(value);
  }
  if(url.pathname.endsWith('/game-assets/exports')&&request.method()==='POST'){
   const value=exported(body.operation_id,body.include_images,exportImmediate?'ready':'preparing');state.exports.set(body.operation_id,value);return json(value,202);
  }
  const exportMatch=/\/game-assets\/imports\/([a-f0-9]{32})$/.exec(url.pathname);
  if(exportMatch)return json(state.exports.get(exportMatch[1])||{code:'not_found',uncertain:false},state.exports.has(exportMatch[1])?200:404);
  const exportCancel=/\/game-assets\/exports\/([a-f0-9]{32})\/cancel$/.exec(url.pathname);
  if(exportCancel){const value=state.exports.get(exportCancel[1]);value.state='cancelled';value.revision++;return json(value);}
  if(url.pathname.endsWith('/game-patches')&&request.method()==='POST'){
   if(state.apiError)return json({code:state.apiError,error:'C:\\secret\\machine\\path',uncertain:false,...(state.apiDiagnostic?{diagnostic:state.apiDiagnostic}:{})},state.apiError==='snapshot_changed'?409:400);
   const value=release(body.operation_id,body.export_id);state.patches.set(value.operation_id,value);
   if(state.lostPatch){state.lostPatch=false;return route.abort('connectionreset');}
   return json(value,202);
  }
  const match=/\/game-patches\/([a-f0-9]{32})(\/cancel)?$/.exec(url.pathname);
  if(match){const value=state.patches.get(match[1]);if(!value)return json({code:'not_found',uncertain:false},404);if(match[2]){value.state='cancelled';value.can_cancel=false;value.revision++;}return json(value);}
  return json({code:'not_found',uncertain:false},404);
 });
 await page.goto('http://patch.test/editor');
 await page.locator('#game-patch-toggle').click();
 await expect(page.locator('#game-patch-status')).toHaveAttribute('data-i18n',available===null?'gamePatch.failed':available?'gamePatch.readyToCreate':'gamePatch.unsupported');
 return {page,state,errors,context,close:()=>context.close()};
}
async function emit(f,kind,value){
 const suffix=kind==='export'?'/api/v1/game-assets/imports/'+value.import_id+'/events':'/game-patches/'+value.operation_id+'/events';
 await expect.poll(()=>f.page.evaluate(path=>window.__streams.filter(stream=>!stream.closed&&stream.url.endsWith(path)).length,suffix)).toBe(1);
 await f.page.evaluate(({suffix,value})=>{
  for(const stream of window.__streams)if(!stream.closed&&stream.url.endsWith(suffix))stream.dispatchEvent(new MessageEvent('progress',{data:JSON.stringify(value)}));
 },{suffix,value});
}
async function exportReady(f){
 await expect.poll(()=>f.state.exports.size).toBe(1);const [id,value]=[...f.state.exports][0];
 await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed).length)).toBe(1);
 const ready=exported(id,value.selection.include_images,'ready',2);f.state.exports.set(id,ready);await emit(f,'export',ready);
}
async function patchReady(f){
 await expect.poll(()=>f.state.patches.size).toBe(1);const [id,value]=[...f.state.patches][0];
 await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed&&s.url.includes('/game-patches/')).length)).toBe(1);
 const ready=release(id,value.export_id,'ready',2);f.state.patches.set(id,ready);await emit(f,'patch',ready);
 await expect(f.page.locator('#game-patch-download')).toBeVisible();return ready;
}

async function addExtraFiles(f,files,folder=false){
 await f.page.locator('#game-patch-extra-section summary').click();
 await f.page.locator(folder?'#game-patch-extra-folder':'#game-patch-extra-files').evaluate((input,items)=>{
  const transfer=new DataTransfer();for(const item of items){const file=new File([item.content],item.path.split('/').at(-1),{type:'application/octet-stream'});if(item.path.includes('/'))Object.defineProperty(file,'webkitRelativePath',{value:item.path});transfer.items.add(file);}input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
 },files);
}

test('custom files and folder hierarchy upload before export, editable destination paths and only a sealed reference enters the release',async()=>{
 const f=await fixture({exportImmediate:true});try{
  await addExtraFiles(f,[{path:'fonts/Polski/Noto.ttf',content:'font bytes'},{path:'fonts/empty.dat',content:''}],true);
  await f.page.locator('#game-patch-extra-files').setInputFiles({name:'launcher.exe',mimeType:'application/octet-stream',buffer:Buffer.from('MZ-test-only')});
  await expect(f.page.locator('#game-patch-extra-count')).toHaveText('(3)');
  const paths=f.page.locator('#game-patch-extra-list input');await expect(paths.nth(0)).toHaveValue('fonts/Polski/Noto.ttf');await paths.nth(2).fill('tools/launcher.exe');
  const out=path.join(root,'.artifacts/game-patch-extra-ui');fs.mkdirSync(out,{recursive:true});await f.page.setViewportSize({width:1440,height:1024});await paths.nth(2).evaluate(node=>node.blur());await f.page.locator('.sn-game-patch-body').evaluate(node=>{node.scrollTop=140;});await f.page.screenshot({path:path.join(out,'desktop-files.png')});
  await f.page.locator('#game-patch-create').click();await patchReady(f);
  assert.equal(f.state.uploads.size,1);const upload=[...f.state.uploads.values()][0];assert.equal(upload.state,'sealed');assert.equal(upload.files[1].size,0);
  assert.deepEqual(upload.files.map(row=>row.path),['fonts/Polski/Noto.ttf','fonts/empty.dat','tools/launcher.exe']);
  const post=f.state.calls.find(c=>c.path.endsWith('/game-patches'));assert.equal(post.body.extra_upload_id,upload.upload_id);assert.equal(post.body.extra_files,undefined);
  assert(f.state.calls.findIndex(c=>c.path.endsWith('/seal'))<f.state.calls.findIndex(c=>c.path.endsWith('/game-assets/exports')));
  const operation=JSON.parse((await f.page.evaluate(()=>Object.values(sessionStorage).find(v=>v.includes('extra_upload_id')))));assert.equal(operation.extra_upload_id,upload.upload_id);assert.equal(operation.extra_files.length,3);assert(!JSON.stringify(operation).includes('font bytes'));
  await f.page.setViewportSize({width:390,height:844});await f.page.locator('#game-patch-extra-section').evaluate(node=>node.scrollIntoView({block:'center'}));await f.page.screenshot({path:path.join(out,'mobile-files.png')});
  const bounds=await f.page.locator('#game-patch-dialog').evaluate(n=>({width:n.clientWidth,scroll:n.scrollWidth}));assert(bounds.scroll<=bounds.width+1);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('invalid destination paths and collisions block generation; removal and correction restore valid selection',async()=>{
 const f=await fixture();try{
  await addExtraFiles(f,[{path:'font.ttf',content:'font'}]);const input=f.page.locator('#game-patch-extra-list input');await input.fill('../escape.exe');await expect(f.page.locator('#game-patch-create')).toBeDisabled();
  await expect(input).toHaveAttribute('aria-invalid','true');
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.extraInvalid');
  await input.fill('fonts/font.ttf');await expect(f.page.locator('#game-patch-create')).toBeEnabled();
  await expect(input).toHaveAttribute('aria-invalid','false');
  await f.page.locator('#game-patch-extra-files').setInputFiles({name:'font.ttf',mimeType:'application/octet-stream',buffer:Buffer.from('other')});
  await f.page.locator('#game-patch-extra-list input').nth(1).fill('FONTS/FONT.TTF');await expect(f.page.locator('#game-patch-create')).toBeDisabled();
  await f.page.locator('#game-patch-extra-list button').nth(1).click();await expect(f.page.locator('#game-patch-create')).toBeEnabled();
  await f.page.locator('#game-patch-extra-clear').click();await expect(f.page.locator('#game-patch-extra-list input')).toHaveCount(0);assert.equal(f.state.uploads.size,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('authoritative server validation of Unicode casefold or native-path collisions is localized and can be cancelled without exposing machine paths',async()=>{
 for(const code of ['conflict','invalid']){
  const f=await fixture({extraApiError:code});try{
   await addExtraFiles(f,[{path:'Straße/a.txt',content:'one'},{path:'STRASSE/b.txt',content:'two'}],true);
   await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.extraInvalid');
   assert(!(await f.page.locator('#game-patch-status').textContent()).includes('private'));assert.equal(f.state.exports.size,0);assert.equal(f.state.patches.size,0);
   await f.page.locator('#game-patch-cancel').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.cancelled');await expect(f.page.locator('#game-patch-extra-list input').first()).toBeEnabled();assert.deepEqual(f.errors,[]);
  }finally{await f.close();}
 }
});

test('lost upload acknowledgement reconciles by GET and Continue, without retransmitting stored chunks or restarting the upload',async()=>{
 const f=await fixture({exportImmediate:true,lostExtra:'put'});try{
  await addExtraFiles(f,[{path:'launcher.exe',content:'MZ-safe-fixture'}]);await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-check')).toBeVisible();
  assert.equal(f.state.exports.size,0);await f.page.locator('#game-patch-check').click();await expect(f.page.locator('#game-patch-create')).toBeEnabled();await f.page.locator('#game-patch-create').click();await patchReady(f);
  assert.equal(f.state.calls.filter(c=>c.path.includes('/game-patch-files/')&&c.method==='POST'&&!c.path.endsWith('/seal')).length,1);
  assert.equal(f.state.calls.filter(c=>c.path.includes('/game-patch-files/')&&c.method==='PUT').length,1);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('a sealed upload survives refresh and its pending release continues without requiring browser File objects',async()=>{
 const f=await fixture({exportImmediate:true,lostExtra:'seal'});try{
  await addExtraFiles(f,[{path:'mods/font.ttf',content:'verified bytes'}],true);await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-check')).toBeVisible();
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.extraReady');await expect(f.page.locator('#game-patch-create')).toBeEnabled();
  await f.page.locator('#game-patch-create').click();await patchReady(f);
  assert.equal(f.state.calls.filter(c=>c.path.endsWith('/seal')).length,1);assert.equal(f.state.calls.filter(c=>c.method==='PUT').length,1);assert.equal(f.state.uploads.size,1);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('an incomplete upload after refresh requires cancellation and reselection, keeping bytes from different files separate',async()=>{
 const f=await fixture({lostExtra:'create'});try{
  await addExtraFiles(f,[{path:'launcher.exe',content:'first bytes'}]);await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-check')).toBeVisible();
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.extraReselect');await expect(f.page.locator('#game-patch-create')).toBeDisabled();
  await f.page.locator('#game-patch-cancel').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.cancelled');
  await expect(f.page.locator('#game-patch-extra-clear')).toBeEnabled();await f.page.locator('#game-patch-extra-section summary').click();await f.page.locator('#game-patch-extra-clear').click();
  assert.equal(f.state.calls.filter(c=>c.method==='PUT').length,0);assert.equal([...f.state.uploads.values()][0].state,'cancelled');assert.equal(f.state.exports.size,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('compact release editor fits desktop and mobile, keeps footer accessible, previews only literal text',async()=>{
 const f=await fixture();try{
  // The user removed forced ScriptNeko credits from the installer preview.
  await expect(f.page.locator('#game-patch-preview-info a[href*="scriptneko.com"]')).toHaveCount(0);
  await f.page.locator('[name=title]').fill('<img src=x onerror=alert(1)>');await expect(f.page.locator('#game-patch-preview-name')).toHaveText('<img src=x onerror=alert(1)>');
  await expect(f.page.locator('#game-patch-preview-name img')).toHaveCount(0);
  await f.page.locator('[name=accent]').fill('#dd5588');assert.equal(await f.page.locator('#game-patch-dialog').evaluate(n=>n.style.getPropertyValue('--sn-game-patch-accent')),'#dd5588');
  for(const viewport of [{width:1440,height:900},{width:1280,height:720},{width:390,height:844},{width:390,height:580}]){
   await f.page.setViewportSize(viewport);const bounds=await f.page.locator('#game-patch-dialog').boundingBox();
   assert(bounds.x>=0&&bounds.y>=0&&bounds.x+bounds.width<=viewport.width&&bounds.y+bounds.height<=viewport.height);
   assert(Math.abs(bounds.x+bounds.width/2-viewport.width/2)<=1,'dialog remains horizontally centered');assert(Math.abs(bounds.y+bounds.height/2-viewport.height/2)<=1,'dialog remains vertically centered');
   const create=await f.page.locator('#game-patch-create').boundingBox();assert(create.y>=0&&create.y+create.height<=viewport.height);
   const layout=await f.page.locator('#game-patch-dialog').evaluate(n=>({width:n.clientWidth,scroll:n.scrollWidth}));assert(layout.scroll<=layout.width+1);
  }
  await f.page.setViewportSize({width:1440,height:900});
  await f.page.locator('[name=title]').fill('Island — polskie tłumaczenie');await f.page.locator('[name=author]').fill('Zespół ScriptNeko');await f.page.locator('[name=accent]').fill('#9674ed');
  const out=path.join(root,'.artifacts/game-patch-ui');fs.mkdirSync(out,{recursive:true});await f.page.screenshot({path:path.join(out,'desktop.png')});
  await f.page.setViewportSize({width:390,height:844});await f.page.screenshot({path:path.join(out,'mobile.png')});
  assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('one explicit generate freezes image selection, watches export then release SSE, and exposes a ZIP download',async()=>{
 const f=await fixture();try{
  await f.page.locator('#game-patch-images').uncheck();await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-create')).toBeDisabled();
  await f.page.locator('#game-patch-form').evaluate(n=>n.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
  await exportReady(f);const ready=await patchReady(f);
  assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-assets/exports')).length,1);assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-patches')).length,1);
  const post=f.state.calls.find(c=>c.path.endsWith('/game-patches'));assert.equal(post.body.branding.banner,null);assert.equal(post.body.branding.title,'Synthetic Island');
  assert.equal([...f.state.exports.values()][0].selection.include_images,false);
  await expect(f.page.locator('#game-patch-download')).toHaveAttribute('href','/api/v1/projects/'+project+'/game-patches/'+ready.operation_id+'/download');
  assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('closing the modal keeps preparation running; explicit cancellation stops export and never creates a release',async()=>{
 const f=await fixture();try{
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.exports.size).toBe(1);
  await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed).length)).toBe(1);
  await f.page.locator('#game-patch-close').click();assert.equal(f.state.calls.filter(c=>c.path.endsWith('/cancel')).length,0);
  await f.page.locator('#game-patch-toggle').click();await f.page.locator('#game-patch-cancel').click();
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.cancelled');
  assert.equal(f.state.calls.filter(c=>c.path.endsWith('/cancel')).length,1);assert.equal(f.state.patches.size,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('release cancellation uses its own command and terminal state, without repeating native export',async()=>{
 const f=await fixture({exportImmediate:true});try{
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.patches.size).toBe(1);
  await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed&&s.url.includes('/game-patches/')).length)).toBe(1);
  await f.page.locator('#game-patch-cancel').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.cancelled');
  assert.equal(f.state.calls.filter(c=>c.path.includes('/game-patches/')&&c.path.endsWith('/cancel')).length,1);
  assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-assets/exports')).length,1);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('a lost create acknowledgement survives reload and resumes by GET and SSE, without a second POST',async()=>{
 const f=await fixture({exportImmediate:true,lostPatch:true});try{
  await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-check')).toBeVisible();
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();
  await patchReady(f);assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-patches')&&c.method==='POST').length,1);
  assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-assets/exports')&&c.method==='POST').length,1);
  assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('complete scoped release draft including a sanitized banner survives reload; removal stays removed',async()=>{
 const f=await fixture();try{
  await f.page.locator('[name=title]').fill('My private patch');await f.page.locator('[name=version]').fill('2.1');
  await f.page.locator('[name=author]').fill('Test team');await f.page.locator('[name=accent]').fill('#335577');
  await f.page.locator('summary').filter({hasText:messages['gamePatch.texts']}).click();
  for(const name of ['welcome','instructions','changelog','credits','completion'])await f.page.locator('[name='+name+']').fill(name+' text');
  await f.page.locator('summary').filter({hasText:messages['gamePatch.colors']}).click();
  const colors={background:'#ffffff',surface:'#eeeedd',field:'#ddddcc',text:'#111122',muted:'#334455',border:'#667788',accent_text:'#ffffcc',progress:'#223344'};
  for(const [name,color]of Object.entries(colors))await f.page.locator('[name=color_'+name+']').fill(color);
  await f.page.locator('#game-patch-images').uncheck();
  const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==','base64');
  await f.page.locator('#game-patch-banner').setInputFiles({name:'banner.png',mimeType:'image/png',buffer:png});await expect(f.page.locator('#game-patch-preview-banner')).toBeVisible();
  await expect(f.page.locator('#game-patch-preference-status')).toBeHidden();
  const saved=await f.page.evaluate(()=>Object.entries(localStorage));assert.equal(saved.length,1);assert(saved[0][0].includes(':v2:')&&saved[0][0].includes('install')&&saved[0][0].includes(project));
  const record=JSON.parse(saved[0][1]);assert.equal(record.banner.mime,'image/png');assert(saved[0][1].length<2_000_000);assert.notEqual(record.banner.data,png.toString('base64'));
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();await expect(f.page.locator('[name=title]')).toHaveValue('My private patch');await expect(f.page.locator('[name=version]')).toHaveValue('2.1');
  await expect(f.page.locator('[name=author]')).toHaveValue('Test team');await expect(f.page.locator('[name=accent]')).toHaveValue('#335577');await expect(f.page.locator('#game-patch-images')).not.toBeChecked();
  for(const name of ['welcome','instructions','changelog','credits','completion'])await expect(f.page.locator('[name='+name+']')).toHaveValue(name+' text');
  for(const [name,color]of Object.entries(colors))await expect(f.page.locator('[name=color_'+name+']')).toHaveValue(color);
  await expect(f.page.locator('#game-patch-preview-banner')).toBeVisible();assert.deepEqual(await f.page.locator('#game-patch-preview-banner').evaluate(n=>[n.naturalWidth,n.naturalHeight]),[1160,290]);
  await f.page.locator('#game-patch-banner-remove').click();await f.page.reload();await f.page.locator('#game-patch-toggle').click();await expect(f.page.locator('#game-patch-preview-banner')).toBeHidden();
  assert.equal(JSON.parse((await f.page.evaluate(()=>Object.values(localStorage)))[0]).banner,null);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('v1 settings migrate without losing custom text; another account or project never supplies defaults',async()=>{
 const f=await fixture({preferenceVersion:1,seedPreferences:{title:'Legacy release',version:'3.4',author:'Legacy team',credits:'Thank you',include_images:false,accent:'#778899'}});try{
  await expect(f.page.locator('[name=title]')).toHaveValue('Legacy release');await expect(f.page.locator('[name=accent]')).toHaveValue('#778899');await expect(f.page.locator('#game-patch-images')).not.toBeChecked();
  await f.page.locator('[name=version]').fill('3.5');
  assert.deepEqual(await f.page.evaluate(()=>Object.keys(localStorage).map(k=>k.split(':')[2])),['v2']);
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();await expect(f.page.locator('[name=title]')).toHaveValue('Legacy release');await expect(f.page.locator('[name=version]')).toHaveValue('3.5');await expect(f.page.locator('[name=credits]')).toHaveValue('Thank you');
 }finally{await f.close();}
 for(const scope of [['install','account','2',project],['install','account','1','d'.repeat(32)]]){
  const other=await fixture({seedPreferenceScope:scope,seedPreferences:{title:'Other scope secret',version:'9',banner:{mime:'image/svg+xml',data:'invalid'}}});try{await expect(other.page.locator('[name=title]')).toHaveValue('Synthetic Island');await expect(other.page.locator('#game-patch-preview-banner')).toBeHidden();}finally{await other.close();}
 }
});

test('custom README survives scoped reload, is sent literally, and clearing restores automatic instructions',async()=>{
 const f=await fixture({exportImmediate:true});try{
  const copy='Moje instrukcje 日本語\n\n<b>Literalny tekst</b>\nDruga linia';
  await f.page.locator('summary').filter({hasText:messages['gamePatch.readme']}).click();
  await expect(f.page.locator('[name=readme_text]')).toHaveAttribute('maxlength','20000');
  await expect(f.page.locator('#game-patch-readme-help')).toHaveText(messages['gamePatch.readmeHelp']);
  await f.page.locator('[name=readme_text]').fill(copy);
  const saved=JSON.parse((await f.page.evaluate(()=>Object.values(localStorage)))[0]);assert.equal(saved.readme_text,copy);
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();
  await expect(f.page.locator('[name=readme_text]')).toHaveValue(copy);
  await expect(f.page.locator('#game-patch-preview-info')).not.toContainText(copy);
  await f.page.locator('#game-patch-create').click();await patchReady(f);
  assert.equal(f.state.calls.find(c=>c.path.endsWith('/game-patches')).body.branding.readme_text,copy);
  await f.page.locator('summary').filter({hasText:messages['gamePatch.readme']}).click();
  await f.page.locator('[name=readme_text]').fill('');
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();
  await expect(f.page.locator('[name=readme_text]')).toHaveValue('');
  assert.equal(JSON.parse((await f.page.evaluate(()=>Object.values(localStorage)))[0]).readme_text,'');
  assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('blank information sections stay hidden and populated sections are literal text under Info',async()=>{
 const f=await fixture();try{
  await expect(f.page.locator('#game-patch-preview-info')).toBeVisible();await expect(f.page.locator('#game-patch-preview-welcome')).toBeHidden();
  await f.page.locator('summary').filter({hasText:messages['gamePatch.texts']}).click();
  await f.page.locator('[name=credits]').fill('<b>Team A</b>');await expect(f.page.locator('#game-patch-preview-info')).toBeVisible();await f.page.locator('#game-patch-preview-info summary').click();
  await expect(f.page.locator('#game-patch-preview-section-instructions')).toBeHidden();await expect(f.page.locator('#game-patch-preview-section-changelog')).toBeHidden();await expect(f.page.locator('#game-patch-preview-credits')).toHaveText('<b>Team A</b>');await expect(f.page.locator('#game-patch-preview-credits b')).toHaveCount(0);
  await f.page.locator('[name=credits]').fill('   ');await expect(f.page.locator('#game-patch-preview-section-credits')).toBeHidden();await expect(f.page.locator('#game-patch-preview-info')).toBeVisible();assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('installer palette reaches release payload and ZIP download text remains white in both workspace themes',async()=>{
 const f=await fixture({exportImmediate:true});try{
  await f.page.locator('summary').filter({hasText:messages['gamePatch.colors']}).click();
  await f.page.locator('[name=color_background]').fill('#f0f1f2');await f.page.locator('[name=color_accent_text]').fill('#122334');
  assert.equal(await f.page.locator('.sn-game-patch-installer').evaluate(n=>getComputedStyle(n).backgroundColor),'rgb(240, 241, 242)');
  assert.equal(await f.page.locator('.sn-game-patch-preview-button').evaluate(n=>getComputedStyle(n).color),'rgb(18, 35, 52)');
  await f.page.locator('#game-patch-create').click();await patchReady(f);const post=f.state.calls.find(c=>c.path.endsWith('/game-patches'));assert.equal(post.body.branding.colors.background,'#f0f1f2');assert.equal(post.body.branding.colors.accent_text,'#122334');
  for(const theme of ['dark','light']){
   await f.page.locator('html').evaluate((n,t)=>n.setAttribute('data-theme',t),theme);
   const colors=await f.page.locator('#game-patch-download').evaluate(n=>{const s=getComputedStyle(n);return {color:s.color,background:s.backgroundImage};});
   assert.equal(colors.color,'rgb(255, 255, 255)');assert(colors.background.includes('121, 84, 216')&&colors.background.includes('101, 64, 186'));
  }
  assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('invalid banners and unsupported ordinary projects cannot start generation',async()=>{
 const f=await fixture();try{
  await f.page.locator('#game-patch-banner').setInputFiles({name:'not-an-image.png',mimeType:'image/png',buffer:Buffer.from('not image')});await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.invalidBanner');
  await expect(f.page.locator('#game-patch-preview-banner')).toBeHidden();assert.equal(f.state.exports.size,0);
 }finally{await f.close();}
 const unsupported=await fixture({available:false});try{await expect(unsupported.page.locator('#game-patch-create')).toBeDisabled();assert.equal(unsupported.state.calls.filter(c=>c.path.endsWith('/game-assets')).length,1);assert.equal(unsupported.state.calls.filter(c=>c.method==='POST').length,0);}finally{await unsupported.close();}
});
test('definitive runtime rejection is localized and never exposes machine paths',async()=>{
 const f=await fixture({exportImmediate:true,apiError:'runtime_unavailable'});try{
  await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.runtimeUnavailable');
  await expect(f.page.locator('#game-patch-create')).toHaveAttribute('data-i18n','gamePatch.retryRuntime');
  assert(!(await f.page.locator('#game-patch-status').textContent()).includes('secret'));await expect(f.page.locator('#game-patch-create')).toBeEnabled();assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('session storage denial prevents admitting any export, keeping operation retries safe',async()=>{
 const f=await fixture({storageDenied:true});try{
  await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.storageUnavailable');
  assert.equal(f.state.exports.size,0);assert.equal(f.state.patches.size,0);
 }finally{await f.close();}
});

test('cosmetic storage quota failure is visible and recoverable without weakening durable release identities',async()=>{
 const f=await fixture({exportImmediate:true});try{
  await f.page.evaluate(()=>{
   const original=Storage.prototype.setItem;
   Storage.prototype.setItem=function(key,value){if(this===localStorage)throw new DOMException('full','QuotaExceededError');return original.call(this,key,value);};
   window.__allowPreferences=()=>{Storage.prototype.setItem=original;};
  });
  await f.page.locator('[name=title]').fill('Unsaved cosmetic draft');await expect(f.page.locator('#game-patch-preference-status')).toBeVisible();await expect(f.page.locator('#game-patch-create')).toBeEnabled();
  await f.page.evaluate(()=>window.__allowPreferences());await f.page.locator('[name=title]').fill('Recovered draft');await expect(f.page.locator('#game-patch-preference-status')).toBeHidden();
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();await expect(f.page.locator('[name=title]')).toHaveValue('Recovered draft');
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.patches.size).toBe(1);assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-assets/exports')).length,1);assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-patches')).length,1);
  const saved=await f.page.evaluate(()=>Object.entries(sessionStorage));assert(saved.some(([key,value])=>key.includes('game-patch-operation:v1')&&JSON.parse(value).stage==='patch'));assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('failed native exports show lazy literal diagnostics, fit mobile and remain usable after preference quota failure',async()=>{
 const f=await fixture({width:390,height:844});try{
  await f.page.evaluate(()=>{const original=Storage.prototype.setItem;Storage.prototype.setItem=function(key,value){if(this===localStorage)throw new DOMException('full','QuotaExceededError');return original.call(this,key,value);};});
  await f.page.locator('[name=title]').fill('Failed codec fixture');await expect(f.page.locator('#game-patch-preference-status')).toBeVisible();
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.exports.size).toBe(1);
  const [identity,value]=[...f.state.exports][0],failed={...value,state:'failed',revision:2,error:{code:'unknown_format',message:'Unknown format adapter'}};
  f.state.diagnostics.set(identity,{code:'unknown_format',phase:'snapshot',exception:'FormatError',message:'Unknown format adapter (artemis:ast)\n<img src=x onerror="window.__patchXss=true">\n'+'long'.repeat(400),legacy:false});
  await emit(f,'export',failed);await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.codecUnavailable');
  const detail=f.page.locator('#game-patch-error-details');await expect(detail).toBeVisible();assert.equal(f.state.calls.filter(c=>c.path.endsWith('/diagnostics')).length,0);
  await detail.locator('summary').click();await expect(f.page.locator('#game-patch-error-text')).toContainText('artemis:ast');
  assert.equal(f.state.calls.filter(c=>c.path.endsWith('/diagnostics')).length,1);assert.equal(f.state.patches.size,0);assert.equal(await f.page.evaluate(()=>window.__patchXss),undefined);await expect(detail.locator('img')).toHaveCount(0);
  const bounds=await f.page.locator('#game-patch-dialog').evaluate(n=>({width:n.clientWidth,scroll:n.scrollWidth,top:n.getBoundingClientRect().top,bottom:n.getBoundingClientRect().bottom}));assert(bounds.scroll<=bounds.width+1);assert(bounds.top>=0&&bounds.bottom<=844);
  await detail.locator('summary').click();await detail.locator('summary').click();assert.equal(f.state.calls.filter(c=>c.path.endsWith('/diagnostics')).length,1);
  const out=path.join(root,'.artifacts/patch-error-details-20261027');fs.mkdirSync(out,{recursive:true});await f.page.screenshot({path:path.join(out,'mobile-native-failure.png')});
  await f.page.locator('#game-patch-create').click();await expect(detail).toBeHidden();assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-assets/exports')).length,2);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('patch details report a missing project original and a failed diagnostics GET can be retried without a new export',async()=>{
 const f=await fixture({exportImmediate:true});try{
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.patches.size).toBe(1);
  const [identity,value]=[...f.state.patches][0],failed={...value,state:'failed',revision:2,can_cancel:false,error:{code:'source_missing',message:'Project original is missing'}};
  f.state.diagnostics.set(identity,{code:'source_missing',phase:'prepare',exception:'GameAssetError',message:'An immutable project original is missing',legacy:false});f.state.diagnosticError=true;
  await emit(f,'patch',failed);await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.missingOriginal');
  const detail=f.page.locator('#game-patch-error-details');await detail.locator('summary').click();await expect(f.page.locator('#game-patch-error-text')).toHaveText(messages['gamePatch.detailsUnavailable']);
  f.state.diagnosticError=false;await detail.locator('summary').click();await detail.locator('summary').click();await expect(f.page.locator('#game-patch-error-text')).toContainText('An immutable project original is missing');
  const out=path.join(root,'.artifacts/patch-error-details-20261027');fs.mkdirSync(out,{recursive:true});await f.page.screenshot({path:path.join(out,'desktop-patch-failure.png')});
  assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-assets/exports')).length,1);assert.equal(f.state.calls.filter(c=>c.path.endsWith('/game-patches')).length,1);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('cancelled exports never expose error details',async()=>{
 const f=await fixture();try{
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.exports.size).toBe(1);await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed).length)).toBe(1);const [identity,value]=[...f.state.exports][0];await emit(f,'export',{...value,state:'cancelled',revision:2});
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.cancelled');await expect(f.page.locator('#game-patch-error-details')).toBeHidden();assert.equal(f.state.calls.filter(c=>c.path.endsWith('/diagnostics')).length,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('a rejected patch command shows its structured safe admission error without querying a nonexistent operation',async()=>{
 const f=await fixture({exportImmediate:true,apiError:'source_missing'});try{
  f.state.apiDiagnostic={code:'source_missing',phase:'admission',exception:'GameAssetError',message:'An immutable project original is missing',legacy:false};
  await f.page.locator('#game-patch-create').click();await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.missingOriginal');
  await f.page.locator('#game-patch-error-details summary').click();await expect(f.page.locator('#game-patch-error-text')).toContainText('An immutable project original is missing');
  assert(!(await f.page.locator('#game-patch-error-text').textContent()).includes('secret'));assert.equal(f.state.calls.filter(c=>c.path.endsWith('/diagnostics')).length,0);
  await expect(f.page.locator('#game-patch-check')).toBeHidden();await expect(f.page.locator('#game-patch-create')).toBeEnabled();assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('a changed export snapshot rejected at admission allows a fresh export without checking an absent patch',async()=>{
 const f=await fixture({exportImmediate:true,apiError:'snapshot_changed'});try{
  await f.page.locator('#game-patch-create').click();
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.changed');
  await expect(f.page.locator('#game-patch-check')).toBeHidden();await expect(f.page.locator('#game-patch-create')).toBeEnabled();
  assert.equal(f.state.exports.size,1);assert.equal(f.state.patches.size,0);
  f.state.apiError=null;
  await f.page.locator('#game-patch-create').click();await patchReady(f);
  assert.equal(f.state.exports.size,2);
  assert.equal(f.state.calls.filter(call=>call.method==='GET'&&call.path.includes('/game-patches/')).length,0);
  assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('reopening the patch dialog retries a failed availability request without submitting any work',async()=>{
 const f=await fixture({available:null});try{
  await f.page.locator('#game-patch-close').click();await f.page.locator('#game-patch-toggle').click();
  await expect(f.page.locator('#game-patch-create')).toBeEnabled();
  assert.equal(f.state.calls.filter(call=>call.path.endsWith('/game-assets')).length,2);
  assert.equal(f.state.exports.size,0);assert.equal(f.state.patches.size,0);
 }finally{await f.close();}
});

test('invalid replacement of a pending banner or icon releases the create button and discards stale images',async()=>{
 const f=await fixture();try{
  await f.page.evaluate(()=>{window.FileReader=class{readAsDataURL(){window.pendingReader=this;}};});
  for(const name of ['banner','icon']){
   const input=f.page.locator('#game-patch-'+name);
   await input.setInputFiles({name:'pending.png',mimeType:'image/png',buffer:Buffer.from('pending')});
   await expect(f.page.locator('#game-patch-create')).toBeDisabled();
   await input.setInputFiles({name:'empty.png',mimeType:'image/png',buffer:Buffer.alloc(0)});
   await f.page.evaluate(()=>window.pendingReader.onerror(new Error('superseded read')));
   await expect(f.page.locator('#game-patch-create')).toBeEnabled();
   await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n',name==='banner'?'gamePatch.invalidBanner':'gamePatch.invalidIcon');
  }
  assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('custom icon preserves transparent padding, survives reload and reaches the patch command',async()=>{
 const f=await fixture({exportImmediate:true});try{
  const original=await f.page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=32;canvas.height=16;const context=canvas.getContext('2d');context.fillStyle='rgba(80,30,190,0.5)';context.fillRect(0,0,32,16);return canvas.toDataURL('image/png').split(',')[1];});
  await f.page.locator('#game-patch-icon').setInputFiles({name:'owned-icon.png',mimeType:'image/png',buffer:Buffer.from(original,'base64')});
  await expect(f.page.locator('#game-patch-preview-icon')).toBeVisible();
  const saved=await f.page.locator('#game-patch-preview-icon').getAttribute('src');
  assert.notEqual(saved,'data:image/png;base64,'+original);
  assert.deepEqual(await f.page.locator('#game-patch-preview-icon').evaluate(image=>{const canvas=document.createElement('canvas');canvas.width=canvas.height=256;const ctx=canvas.getContext('2d');ctx.drawImage(image,0,0);return[image.naturalWidth,image.naturalHeight,ctx.getImageData(0,0,1,1).data[3],ctx.getImageData(128,128,1,1).data[3]];}),[256,256,0,128]);
  await f.page.reload();await f.page.locator('#game-patch-toggle').click();
  await expect(f.page.locator('#game-patch-preview-icon')).toHaveAttribute('src',saved);
  await expect(f.page.locator('#game-patch-create')).toBeEnabled();await f.page.locator('#game-patch-create').click();
  await expect.poll(()=>f.state.patches.size).toBe(1);
  const command=f.state.calls.find(item=>item.path.endsWith('/game-patches')&&item.method==='POST');
  assert.deepEqual(command.body.branding.icon,{mime:'image/png',data:saved.split(',')[1]});assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('custom icon reset restores default intent and invalid artwork stays local',async()=>{
 const f=await fixture({exportImmediate:true});try{
  await f.page.locator('#game-patch-icon').setInputFiles({name:'unsafe.svg',mimeType:'image/svg+xml',buffer:Buffer.from('<svg/>')});
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gamePatch.invalidIcon');
  await expect(f.page.locator('#game-patch-preview-icon')).toBeHidden();assert.equal(f.state.patches.size,0);
  const raw=await f.page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=canvas.height=32;return canvas.toDataURL('image/png').split(',')[1];});
  await f.page.locator('#game-patch-icon').setInputFiles({name:'owned.png',mimeType:'image/png',buffer:Buffer.from(raw,'base64')});
  await expect(f.page.locator('#game-patch-icon-remove')).toBeVisible();await f.page.locator('#game-patch-icon-remove').click();
  await expect(f.page.locator('#game-patch-preview-icon')).toBeHidden();
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.patches.size).toBe(1);
  const command=f.state.calls.find(item=>item.path.endsWith('/game-patches')&&item.method==='POST');
  assert.equal(Object.hasOwn(command.body.branding,'icon'),false);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});


test('patch generator explains streamed texture export refusal in the selected locale',async()=>{
 const f=await fixture();try{
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.exports.size).toBe(1);
  const [identity,value]=[...f.state.exports][0];
  const failed={...value,state:'failed',revision:2,error:{code:'stream_write_unsupported',message:'raw plugin diagnostic'}};
  await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed).length)).toBe(1);
  await emit(f,'export',failed);
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gameAssets.streamWriteUnsupported');
  await expect(f.page.locator('#game-patch-status')).toHaveText(messages['gameAssets.streamWriteUnsupported']);
  await expect(f.page.locator('#game-patch-error-details')).toBeVisible();
  assert.equal(f.state.patches.size,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('patch generator explains unsupported BC1 transparency',async()=>{
 const f=await fixture();try{
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.exports.size).toBe(1);
  const [,value]=[...f.state.exports][0];
  const failed={...value,state:'failed',revision:2,error:{code:'bc1_alpha_ambiguous',message:'raw plugin diagnostic'}};
  await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed).length)).toBe(1);
  await emit(f,'export',failed);
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gameAssets.bc1AlphaUnsupported');
  await expect(f.page.locator('#game-patch-status')).toHaveText(messages['gameAssets.bc1AlphaUnsupported']);
  assert.equal(f.state.patches.size,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('patch generator explains unsupported BC1 palette colors',async()=>{
 const f=await fixture();try{
  await f.page.locator('#game-patch-create').click();await expect.poll(()=>f.state.exports.size).toBe(1);
  const [,value]=[...f.state.exports][0];
  const failed={...value,state:'failed',revision:2,error:{code:'bc1_palette_unsupported',message:'raw plugin diagnostic'}};
  await expect.poll(()=>f.page.evaluate(()=>window.__streams.filter(s=>!s.closed).length)).toBe(1);
  await emit(f,'export',failed);
  await expect(f.page.locator('#game-patch-status')).toHaveAttribute('data-i18n','gameAssets.bc1PaletteUnsupported');
  await expect(f.page.locator('#game-patch-status')).toHaveText(messages['gameAssets.bc1PaletteUnsupported']);
  assert.equal(f.state.patches.size,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
