'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),project='a'.repeat(32),token='X'.repeat(43);
const messages=JSON.parse(fs.readFileSync(path.join(root,'locales/pl.json'),'utf8')).messages;
const markup=fs.readFileSync(path.join(root,'appearance/neko/project-share.html'),'utf8').replace(/{% else %}<p class="form-help" data-i18n="projectShare.noCloudflare">.*?<\/p>/s,'').replace(/{{.*?}}/g,'true').replace(/{%.*?%}/g,'');
const styles=fs.readFileSync(path.join(root,'appearance/neko/theme.css'),'utf8')+fs.readFileSync(path.join(root,'appearance/neko/project-share.css'),'utf8');
const scripts=['project-link-client.js','project-share.js'].map(file=>fs.readFileSync(path.join(root,'static',file),'utf8'));
let browser;test.before(async()=>{browser=await chromium.launch({headless:true});});test.after(async()=>{await browser?.close();});
async function fixture({existing=false,lost=false,delayStart=false,plugin=true}={}){
 const context=await browser.newContext({viewport:{width:1440,height:900}}),page=await context.newPage(),errors=[];
 const state={calls:[],version:1,enabled:existing,expires:existing?'2099-01-01T00:00:00Z':null,guest:false,password:false,lost,delayStart,starts:0,statuses:0};
 const revision=()=>state.version.toString(16).padStart(64,'0');
 const link=()=>({success:true,project_id:project,enabled:state.enabled,expires_at:state.expires,revision:revision()});
 const policy=()=>({success:true,project_id:project,allow_guest_edit:state.guest,download_allow_user:false,download_allow_guest:true,has_password:state.password,revision:revision()});
 const html=`<!doctype html><html class="neko-base neko-workspace" data-theme="dark" lang="pl"><head><meta charset="utf-8"><style>${styles}</style></head><body class="v3-app"><button id="project-share-toggle">Udostępnij</button>${markup.replace('data-cloudflare-enabled="true"',`data-cloudflare-enabled="${plugin}"`)}<script id="scriptneko-editor-bootstrap" type="application/json">${JSON.stringify({IS_ADMIN:true,PROJECT_ID:project,FOLDER:'Test project'})}</script><script>window.t=(key,values={})=>(${JSON.stringify(messages)}[key]||key).replace(/\{(\w+)\}/g,(_,key)=>values[key]??key);window.ScriptNekoDialogs={confirm:async()=>true};document.querySelectorAll('[data-i18n]').forEach(n=>n.textContent=t(n.dataset.i18n));window.scriptNekoApi={request:async(path,options={})=>{const response=await fetch(path,{method:options.method||'GET',headers:{'Content-Type':'application/json'},body:options.json?JSON.stringify(options.json):undefined,signal:options.signal});const value=await response.json();if(!response.ok)throw Object.assign(new Error(value.error||'failure'),{code:value.code});return value;}};</script>${scripts.map(script=>'<script>'+script+'</script>').join('')}</body></html>`;
 page.on('pageerror',error=>errors.push(error.message));
 await page.route('http://share.test/**',async route=>{
  const request=route.request(),url=new URL(request.url()),method=request.method(),body=request.postDataJSON();
  if(url.pathname==='/editor'){await route.fulfill({contentType:'text/html',body:html});return;}
  if(!url.pathname.startsWith('/api/'))return route.abort();
  state.calls.push({path:url.pathname,method,body});
  const send=value=>route.fulfill({json:value});
  if(url.pathname.endsWith('/guest-access')){
   if(method==='GET')return send(policy());
   assert.equal(body.revision,revision());assert.equal(body.download_allow_user,false);assert.equal(body.download_allow_guest,true);
   if(state.guest!==body.allow_guest_edit||body.password){state.enabled=false;state.expires=null;}
   state.guest=body.allow_guest_edit;state.password=state.password||!!body.password;state.version++;
   return send(policy());
  }
  if(url.pathname.endsWith('/guest-link')){
   if(method==='GET')return send(link());
   assert.equal(body.revision,revision());state.version++;
   if(method==='POST'){
    state.enabled=true;state.expires='2099-01-01T00:00:00Z';
    if(state.lost){state.lost=false;return route.abort('connectionreset');}
    return send({...link(),token,entry_path:'/editor/Test%20project/access?project_id='+project});
   }
   state.enabled=false;state.expires=null;return send(link());
  }
  if(url.pathname.endsWith('/actions/start')){state.starts++;if(state.delayStart)await new Promise(resolve=>setTimeout(resolve,1000));return send({success:true,result:{status:'starting',url:null,error:null}});}
  if(url.pathname.endsWith('/actions/status')){state.statuses++;return send({success:true,result:{status:state.starts?'running':'stopped',url:state.starts?'https://sharing-fixture.trycloudflare.com':null,error:null}});}
  throw new Error('Unexpected route '+url.pathname);
 });
 await page.goto('http://share.test/editor');
 assert.deepEqual(errors,[]);
 assert.equal(await page.evaluate(()=>!!window.ScriptNekoProjectShareView),true,'Share view mounted');
 // Keep startup asynchronous but make polling bounded and fast in tests.
 await page.evaluate(()=>{const original=setTimeout;window.setTimeout=(handler,ms,...args)=>original(handler,ms===1500?1:ms,...args);});
 await page.locator('#project-share-toggle').click({timeout:4000});await expect(page.locator('#project-share-submit')).toBeEnabled({timeout:4000});
 return{page,state,errors,close:()=>context.close()};
}
test('opening is read-only; private sharing creates exactly one tunnel and fragment-only secret, then close clears it',async()=>{
 const f=await fixture();try{
  assert.equal(f.state.starts,0);assert.equal(f.state.calls.filter(call=>call.method!=='GET'&&!call.path.endsWith('/actions/status')).length,0);
  await f.page.locator('#project-share-access').selectOption('link');await f.page.locator('#project-share-submit').click();
  await expect(f.page.locator('#project-share-url')).toHaveValue(/^https:\/\/sharing-fixture.trycloudflare.com\/editor\/Test%20project\/access\?project_id=.*#token=/);
  assert.equal(f.state.starts,1);assert.equal(f.state.calls.filter(call=>call.path.endsWith('/guest-link')&&call.method==='POST').length,1);
  assert(f.state.calls.every(call=>!JSON.stringify(call).includes(token)));
  assert.equal(await f.page.evaluate(token=>JSON.stringify({...localStorage,...sessionStorage}).includes(token),token),false);
  await f.page.locator('#project-share-close').click();await expect(f.page.locator('#project-share-url')).toHaveValue('');
  await f.page.locator('#project-share-toggle').click();await expect(f.page.locator('#project-share-submit')).toBeEnabled();await expect(f.page.locator('#project-share-result')).toBeHidden();assert.equal(f.state.starts,1);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('members access revokes the capability and keeps existing download policy',async()=>{
 const f=await fixture({existing:true});try{
  await f.page.locator('#project-share-access').selectOption('members');await f.page.locator('#project-share-cloudflare').uncheck();await f.page.locator('#project-share-submit').click();
  await expect(f.page.locator('#project-share-result')).toBeVisible();assert.equal(f.state.enabled,false);assert.equal(f.state.guest,false);assert.equal(f.state.starts,0);
  await expect(f.page.locator('#project-share-url')).toHaveValue('http://share.test/editor/Test%20project/?project_id='+project);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('password access validates length and uses the existing password policy without storing its draft',async()=>{
 const f=await fixture({existing:true});try{
  await f.page.locator('#project-share-access').selectOption('password');await expect(f.page.locator('#project-share-submit')).toBeDisabled();await f.page.locator('#project-share-password').fill('krótkie');await expect(f.page.locator('#project-share-submit')).toBeDisabled();
  await f.page.locator('#project-share-password').fill('Bardzo długie hasło projektu');await f.page.locator('#project-share-cloudflare').uncheck();await f.page.locator('#project-share-submit').click();
  await expect(f.page.locator('#project-share-result')).toBeVisible();assert.equal(f.state.enabled,false);assert.equal(f.state.guest,true);assert.equal(f.state.password,true);
  await expect(f.page.locator('#project-share-password')).toHaveValue('');await expect(f.page.locator('#project-share-secret')).toBeHidden();assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('lost token acknowledgement requires explicit reload and never retries creation or starts a tunnel',async()=>{
 const f=await fixture({lost:true});try{
  await f.page.locator('#project-share-access').selectOption('link');await f.page.locator('#project-share-submit').click();await expect(f.page.locator('#project-share-submit')).toBeDisabled();
  await expect(f.page.locator('#project-share-status')).toContainText('Nie udało');assert.equal(f.state.starts,0);
  await f.page.locator('#project-share-reload').click();await expect(f.page.locator('#project-share-submit')).toBeEnabled();assert.equal(f.state.calls.filter(call=>call.path.endsWith('/guest-link')&&call.method==='POST').length,1);await expect(f.page.locator('#project-share-url')).toHaveValue('');
 }finally{await f.close();}
});
test('closing during tunnel startup clears secret and prevents subsequent polling or automatic replacement',async()=>{
 const f=await fixture({delayStart:true});try{
  await f.page.locator('#project-share-access').selectOption('link');await f.page.locator('#project-share-submit').click();await expect.poll(()=>f.state.starts).toBe(1);
  const calls=f.state.statuses;await f.page.locator('#project-share-close').click();await f.page.waitForTimeout(1100);assert.equal(f.state.statuses,calls);await expect(f.page.locator('#project-share-url')).toHaveValue('');assert.equal(f.state.calls.filter(call=>call.path.endsWith('/guest-link')&&call.method==='POST').length,1);
 }finally{await f.close();}
});
test('Share dialog fits desktop and narrow mobile, dark and light themes without a public request',async()=>{
 const f=await fixture();try{
  await f.page.locator('#project-share-access').selectOption('password');
  const out=path.join(root,'.artifacts/project-share-ui');fs.mkdirSync(out,{recursive:true});
  for(const width of [1440,390,320])for(const theme of ['dark','light']){
   await f.page.setViewportSize({width,height:844});await f.page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
   const bounds=await f.page.locator('#project-share-dialog').evaluate(element=>{const b=element.getBoundingClientRect();return{left:b.left,right:b.right,top:b.top,bottom:b.bottom,width:element.clientWidth,scroll:element.scrollWidth};});
   assert(bounds.left>=-1&&bounds.right<=width+1&&bounds.top>=-1&&bounds.bottom<=845);assert(bounds.scroll<=bounds.width+1);
   await f.page.screenshot({path:path.join(out,'share-'+width+'-'+theme+'.png')});
  }
  assert.equal(f.state.starts,0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
