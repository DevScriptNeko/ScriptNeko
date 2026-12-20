'use strict';
const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const codes=['dialogues','tasks','translation','characters','glossary','statistics','graphics','movies','chat','ai_chat','notes'];
const all=enabled=>Object.fromEntries(codes.map(code=>[code,enabled]));
async function start(page){
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await page.setViewportSize({width:1440,height:941});
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
 // This is the real Flask fixture, but tunnel actions are always local mocks.
 const tunnel={starts:0,running:false,statuses:0};
 await page.route('**/api/v1/plugins/cloudflare_quick_tunnel/actions/*',async route=>{
  const action=new URL(route.request().url()).pathname.split('/').pop();
  if(action==='start'){tunnel.starts++;tunnel.running=true;}else if(action==='status')tunnel.statuses++;else throw new Error('Unexpected tunnel mutation '+action);
  await route.fulfill({json:{success:true,result:{status:tunnel.running?'running':'stopped',url:tunnel.running?'https://fixture-sharing.trycloudflare.com':null,error:null}}});
 });
 await handleDialogs(page,dialog=>dialog.accept());
 await page.goto(origin+'/__fixture_login?user=1');await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
 const id=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
 return{id,errors,tunnel};
}
async function modules(page,id,values){return page.evaluate(async({id,values})=>{const path='/api/v1/settings/module-access/projects/'+id,before=await scriptNekoApi.request(path);return scriptNekoApi.request(path,{method:'PATCH',json:{operation_id:scriptNekoApi.operationId(),revision:before.revision,modules:values}});},{id,values});}
async function plugin(page,enabled){return page.evaluate(async enabled=>{const state=await scriptNekoApi.request('/api/v1/settings/plugins'),before=state.plugins.find(item=>item.id==='cloudflare_quick_tunnel');return scriptNekoApi.request('/api/v1/settings/plugins/cloudflare_quick_tunnel',{method:'POST',json:{operation_id:scriptNekoApi.operationId(),revision:before.revision,values:{enabled}}});},enabled);}
test('Share uses the real canonical link and synchronizes an open project Access pane; Cloudflare off removes its option',async({page},info)=>{
 const {errors,tunnel}=await start(page);
 await page.locator('#project-share-toggle').click();await expect(page.locator('#project-share-submit')).toBeEnabled();await page.locator('#project-share-people').click();await expect(page.locator('#project-share-dialog')).not.toBeVisible();await expect(page.locator('#project-settings-tab-team')).toHaveAttribute('aria-selected','true');
 await projectTab(page,'settings');await projectSettingsSection(page,'access');await expect(page.locator('#project-link-create')).toBeEnabled();
 await page.locator('#project-share-toggle').click();await expect(page.locator('#project-share-submit')).toBeEnabled();await expect(page.locator('#project-share-cloudflare')).toBeVisible();expect(tunnel.starts).toBe(0);
 await page.locator('#project-share-access').selectOption('link');await page.locator('#project-share-submit').click();
 await expect(page.locator('#project-share-url')).toHaveValue(/^https:\/\/fixture-sharing.trycloudflare.com\/editor\/Fixture\/access\?project_id=.*#token=/);expect(tunnel.starts).toBe(1);
 await page.screenshot({path:info.outputPath('share-real-dark.png'),mask:[page.locator('#project-share-url')]});
 await page.locator('#project-share-close').click();await expect(page.locator('#project-link-revoke')).toBeVisible();await expect(page.locator('#tunnel-link-input')).toHaveValue(/^https:\/\/fixture-sharing.trycloudflare.com\//);
 await page.locator('#project-share-toggle').click();await expect(page.locator('#project-share-submit')).toBeEnabled();await page.locator('#project-share-revoke').click();await expect(page.locator('#project-share-status')).toContainText(/revoked|odwołany/);await page.locator('#project-share-close').click();await expect(page.locator('#project-link-revoke')).toBeHidden();
 await plugin(page,false);await page.reload();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');await page.locator('#project-share-toggle').click();await expect(page.locator('#project-share-submit')).toBeEnabled();await expect(page.locator('#project-share-cloudflare')).toHaveCount(0);await expect(page.locator('[data-i18n="projectShare.noCloudflare"]')).toBeVisible();expect(errors).toEqual([]);
});
test('all content modules disabled retain a usable settings fallback for admin and a redacted member workspace',async({page},info)=>{
 const {id,errors}=await start(page);await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/2',{method:'PUT',responseType:'empty'}),id);await modules(page,id,all(false));
 try{
  await page.goto(origin+'/editor/Fixture/?project_id='+id+'#tab=editor');await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
  await expect(page.locator('[data-v3-panel="editor"]')).toBeHidden();await expect(page.locator('#project-share-toggle')).toBeVisible();
  await page.goto(origin+'/__fixture_login?user=2');await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
  await expect(page.locator('[data-v3-panel="editor"]')).toBeHidden();await expect(page.locator('#project-share-toggle')).toHaveCount(0);expect(errors).toEqual([]);
  await page.screenshot({path:info.outputPath('all-modules-off-member.png')});
 }finally{await page.goto(origin+'/__fixture_login?user=1');await modules(page,id,all(true));}
});
test('the expanded project header keeps Share and download controls inside desktop bounds',async({page},info)=>{
 const {errors}=await start(page);
 for(const width of [1440,1280]){
  await page.setViewportSize({width,height:941});await expect(page.locator('#project-share-toggle')).toBeVisible();
  const bounds=await page.evaluate(()=>{const header=document.querySelector('.sn-project-topbar'),b=header.getBoundingClientRect();return{page:document.documentElement.scrollWidth,header:{left:b.left,right:b.right},items:[...header.querySelectorAll('button')].filter(node=>node.getClientRects().length&&getComputedStyle(node).visibility!=='hidden').map(node=>{const r=node.getBoundingClientRect();return{id:node.id,left:r.left,right:r.right,top:r.top,bottom:r.bottom};})};});
  expect(bounds.page).toBeLessThanOrEqual(width+1);for(const item of bounds.items){expect(item.left,item.id).toBeGreaterThanOrEqual(bounds.header.left-1);expect(item.right,item.id).toBeLessThanOrEqual(width+1);}
  await page.screenshot({path:info.outputPath('header-'+width+'.png')});
 }
 expect(errors).toEqual([]);
});
test('global account module controls are discoverable for administrators and absent for regular users',async({page})=>{
 const {errors}=await start(page);await page.goto(origin+'/#settings');await page.locator('#settings-tab-users').click();await expect(page.locator('#module-access-settings')).toBeVisible();await expect(page.locator('#module-access-selection')).toBeEnabled();await expect(page.locator('[data-module-access-scope="projects"]')).toBeVisible();
 await page.goto(origin+'/__fixture_login?user=2');await page.goto(origin+'/#settings');await expect(page.locator('#module-access-settings')).toHaveCount(0);await expect(page.locator('#settings-tab-users')).toHaveCount(0);expect(errors).toEqual([]);
});
