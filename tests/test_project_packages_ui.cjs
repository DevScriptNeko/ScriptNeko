'use strict';
const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {openGlobalSettings,globalSection}=require('./settings_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const operation=id=>({id,kind:'import',status:'uploading',revision:1,phase:'upload',progress:0,summary:null,result:null,error_code:null});
const fulfill=(route,value)=>route.fulfill({contentType:'application/json',body:JSON.stringify({success:true,...value})});

test('global settings streams an export and shows the same transfer controls in project settings',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 const id='e'.repeat(32),requests=[];
 await page.route('**/api/v1/projects/*/packages',async route=>{
  requests.push(route.request().postDataJSON());
  if(requests.length===1)return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,code:'unavailable',error:'Unconfirmed fixture result'})});
  return fulfill(route,{operation:{...operation(id),kind:'export',status:'queued'}});
 });
 let projectId;
 await page.route('**/api/v1/project-packages/operations/*/events',route=>route.fulfill({contentType:'text/event-stream',body:'event: progress\nid: 2\ndata: '+JSON.stringify({...operation(id),kind:'export',status:'completed',revision:2,progress:100,
  result:{project_id:projectId,project_name:'Selected project',created_at:'2026-01-01T10:00:00Z',options:{chat:false,ai_history:false}}})+'\n\n'}));
 let release,started;
 const held=new Promise(resolve=>release=resolve),refreshStarted=new Promise(resolve=>started=resolve);
 await page.route('**/api/v1/project-packages/operations/'+id,async route=>{
  if(route.request().method()==='DELETE')return fulfill(route,{});
  started();await held;
  return fulfill(route,{operation:{...operation(id),kind:'export',status:'completed',revision:3,progress:100,
   result:{project_id:projectId,project_name:'Selected project',created_at:'2026-01-01T10:00:00Z',options:{chat:false,ai_history:false}}}});
 });
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await openGlobalSettings(page);await globalSection(page,'project-packages');
 const workspace=page.locator('[data-project-packages]');await expect(workspace.locator('[data-package-export]')).toBeEnabled();
 projectId=await workspace.locator('[data-package-project]').inputValue();
 await workspace.locator('[data-package-export]').click();await expect(workspace.locator('[data-package-retry]')).toBeVisible();await expect(workspace.locator('[data-package-export]')).toBeDisabled();
 await workspace.locator('[data-package-retry]').click();await expect(workspace.locator('[data-package-download]')).toBeVisible();
 expect(requests).toHaveLength(2);expect(requests[0]).toEqual(requests[1]);expect(requests[0]).toMatchObject({include_chat:false,include_ai_history:false});
 expect(await workspace.locator('[data-package-download]').getAttribute('href')).toBe(origin+'/api/v1/project-packages/operations/'+id+'/content');
 await expect(workspace.locator('[data-package-receipt]')).toContainText('Selected project');
 await expect(workspace.locator('[data-package-receipt]')).toContainText(id);
 for(const name of ['chat','ai']){
  const field=workspace.locator('[data-package-'+name+']');await field.check();
  await expect(workspace.locator('[data-package-download]')).toBeHidden();
  expect(await workspace.locator('[data-package-download]').getAttribute('href')).toBeNull();
  await field.uncheck();await expect(workspace.locator('[data-package-download]')).toBeVisible();
 }
 const select=workspace.locator('[data-package-project]');
 await select.evaluate(element=>element.add(new Option('Other project','other-project')));
 await workspace.locator('[data-package-refresh]').click();await refreshStarted;
 await select.selectOption('other-project');await expect(workspace.locator('[data-package-download]')).toBeHidden();
 const refreshed=page.waitForResponse(response=>response.url().endsWith('/operations/'+id));
 release();await (await refreshed).finished();
 await expect(workspace.locator('[data-package-operation]')).toBeHidden();
 expect(await workspace.locator('[data-package-download]').getAttribute('href')).toBeNull();
 await select.selectOption(projectId);await expect(workspace.locator('[data-package-download]')).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 await page.screenshot({path:'.artifacts/project-packages-'+info.project.name+'.png',fullPage:true});
 await workspace.locator('[data-package-discard]').click();await expect(workspace.locator('[data-package-download]')).toBeHidden();await expect(workspace.locator('[data-package-export]')).toBeEnabled();
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());await projectTab(page,'settings');await projectSettingsSection(page,'transfer');
 await expect(page.locator('[data-project-packages] [data-package-export]')).toBeEnabled();
 expect(await page.locator('[data-project-packages]').getAttribute('data-project-id')).toMatch(/^[a-f0-9]{32}$/);
 expect(await page.locator('[data-project-packages] [data-package-project]').count()).toBe(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);expect(errors).toEqual([]);
});

test('large upload uses bounded parts and reviewed explicit identity mapping before import',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 const id='a'.repeat(32),partSizes=[],applyCommands=[],label='Old contributor <img src=x onerror=alert(1)>';
 const preview={...operation(id),status:'preview',revision:4,progress:100,summary:{project:{name:'Portable novel'},counts:{translator_editor_entries:42,translator_tasks:3,translator_editor_history:6},files:10,recipes:[],extensions:[],participants:[{id:'user:42',label,source_identity:'user:42'}],warnings:[{code:'format_unavailable',name:'Custom format'}]}};
 await page.route('**/api/v1/project-packages/imports',route=>{expect(route.request().postDataJSON().size).toBe(8*1024*1024+11);return fulfill(route,{operation:operation(id)});});
 await page.route('**/api/v1/project-packages/operations/*/parts/*',route=>{partSizes.push(route.request().postDataBuffer().length);return fulfill(route,{operation:operation(id)});});
 await page.route('**/api/v1/project-packages/operations/*/validate',route=>fulfill(route,{operation:preview}));
 await page.route('**/api/v1/project-packages/operations/*/apply',route=>{
  applyCommands.push(route.request().postDataJSON());return fulfill(route,{operation:{...preview,status:'completed',revision:5,result:{project_id:'b'.repeat(32),folder:'Imported',name:'Portable novel',url:'/editor/Imported/',warnings:[]}}});
 });
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await openGlobalSettings(page);await globalSection(page,'project-packages');
 const workspace=page.locator('[data-project-packages]');
 await workspace.locator('[data-package-file]').setInputFiles({name:'portable.zip',mimeType:'application/zip',buffer:Buffer.alloc(8*1024*1024+11)});
 await workspace.locator('[data-package-upload]').click();await expect(workspace.locator('[data-package-preview]')).toBeVisible();
 await expect(workspace.locator('[data-package-people] span')).toHaveText(label);expect(await workspace.locator('[data-package-people] img').count()).toBe(0);
 expect(partSizes).toEqual([8*1024*1024,11]);expect(applyCommands).toHaveLength(0);
 await expect(workspace.locator('[data-package-warnings]')).toContainText('Custom format');
 await expect(workspace.locator('[data-package-people] select')).toHaveValue('');
 await workspace.locator('.sn-package-people summary').click();
 await workspace.locator('[data-package-people] select').selectOption('2');
 await workspace.locator('[data-package-apply]').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();
 await page.locator('.sn-confirm-dialog .btn-primary').click();await expect(workspace.locator('[data-package-open]')).toBeVisible();
 expect(applyCommands).toEqual([{name:'Portable novel',actor_map:{'user:42':2}}]);
 expect(await workspace.locator('[data-package-open]').getAttribute('href')).toBe(origin+'/editor/Imported/');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);expect(errors).toEqual([]);
});

test('revoked progress authorization stops transfer actions',async({page})=>{
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 const id='c'.repeat(32);
 await page.route('**/api/v1/projects/*/packages',route=>fulfill(route,{operation:{...operation(id),kind:'export',status:'queued'}}));
 await page.route('**/api/v1/project-packages/operations/*/events',route=>route.fulfill({contentType:'text/event-stream',body:'event: revoked\ndata: {"code":"unauthenticated"}\n\n'}));
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await openGlobalSettings(page);await globalSection(page,'project-packages');
 const workspace=page.locator('[data-project-packages]');await expect(workspace.locator('[data-package-export]')).toBeEnabled();await workspace.locator('[data-package-export]').click();
 await expect(workspace.locator('[data-package-status]')).toHaveText('Administrator access is required for project packages.');
 await expect(workspace.locator('[data-package-export]')).toBeDisabled();await expect(workspace.locator('[data-package-refresh]')).toBeDisabled();
 await expect(workspace.locator('[data-package-download]')).toBeHidden();
});

test('editing a title preserves an imported historical task assignment',async({page})=>{
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
 const created=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{command_version:2,title:'Imported historical assignment',body:'',assigned_to:null,entry_id:null,document_id:null,operation_id:scriptNekoApi.operationId()}));
 expect(created.success).toBe(true);const id=created.task_id,commands=[];
 await page.route('**/api/v1/projects/*/tasks/'+id,async route=>{
  if(route.request().method()==='PATCH')commands.push(route.request().postDataJSON());
  if(route.request().method()!=='GET')return route.continue();
  const response=await route.fetch(),body=await response.json();body.task.assignee_username='Historical contributor';return route.fulfill({response,json:body});
 });
 try{
  await projectTab(page,'tasks');await page.locator('#tasks-list-body').getByText('Imported historical assignment',{exact:true}).click();
  const assignee=page.locator('#tasks-detail-assignee');
  await expect(assignee).toBeVisible();
  await expect(assignee.getByText('Historical contributor',{exact:true})).toBeVisible();await page.locator('#tasks-detail-edit-btn').click();
  await expect(page.locator('#tasks-edit-assignee')).toHaveValue('historical');await page.locator('#tasks-edit-title').fill('Edited historical assignment');await page.locator('#tasks-edit-save').click();
  await expect(page.locator('#tasks-detail-title')).toHaveText('Edited historical assignment');
  expect(commands).toHaveLength(1);expect(commands[0]).not.toHaveProperty('assigned_to');expect(commands[0]).not.toHaveProperty('assign_everyone');
 }finally{
  if(!page.isClosed())await page.evaluate(async id=>{const row=await scriptNekoTestHTTP.request('/tasks/'+id);await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:row.task.revision,operation_id:scriptNekoApi.operationId()});},id).catch(()=>{});
 }
});

test('retained extension data activates only after explicit confirmation',async({page})=>{
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 const commands=[];let restored=false;
 await page.route('**/api/v1/projects/*/packages/extensions',route=>{
  if(route.request().method()==='POST'){commands.push(route.request().postDataJSON());restored=true;}
  return fulfill(route,{items:[{plugin_id:'fixture-extension',plugin_version:'1.0',data_version:'1',status:restored?'active':'inactive'}],warnings:[]});
 });
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await openGlobalSettings(page);await globalSection(page,'project-packages');
 const workspace=page.locator('[data-project-packages]');await expect(workspace.locator('[data-package-extensions]')).toBeVisible();
 await expect(workspace.locator('[data-package-extension-list]')).toContainText('fixture-extension');expect(commands).toEqual([]);
 await workspace.locator('[data-package-extension-list] button').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();expect(commands).toEqual([]);
 await page.locator('.sn-confirm-dialog .btn-primary').click();await expect(workspace.locator('[data-package-extension-list]')).toContainText('Active');
 expect(commands).toEqual([{plugin_ids:['fixture-extension']}]);await expect(workspace.locator('[data-package-extension-list] button')).toHaveCount(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
});

test('expired transfer files leave the controls ready for a new export',async({page})=>{
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 const id='d'.repeat(32);
 await page.route('**/api/v1/projects/*/packages',route=>fulfill(route,{operation:{...operation(id),kind:'export',status:'queued'}}));
 await page.route('**/api/v1/project-packages/operations/*/events',route=>route.fulfill({contentType:'text/event-stream',body:'event: progress\ndata: '+JSON.stringify({...operation(id),kind:'export',status:'expired',revision:2})+'\n\n'}));
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await openGlobalSettings(page);await globalSection(page,'project-packages');
 const workspace=page.locator('[data-project-packages]');await expect(workspace.locator('[data-package-export]')).toBeEnabled();await workspace.locator('[data-package-export]').click();
 await expect(workspace.locator('[data-package-status]')).toHaveText('Transfer files have expired. Create or upload a new package.');
 await expect(workspace.locator('[data-package-export]')).toBeEnabled();await expect(workspace.locator('[data-package-download]')).toBeHidden();
});

test('imported AI history pages metadata and reads a prompt only when opened',async({page},info)=>{
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 const listRequests=[],detailRequests=[];
 await page.route('**/api/v1/projects/*/packages/ai-history?*',route=>{
  const url=new URL(route.request().url());listRequests.push({limit:url.searchParams.get('limit'),offset:url.searchParams.get('offset')});
  const position=Number(url.searchParams.get('offset'));
  return fulfill(route,{items:[{position,job:{file_key:position?'second.ks':'first.ks',provider:'fixture-provider',state:'completed',created_at:1700000000,updated_at:1700000001,error_code:null},attempts:2}],total:26,limit:25,offset:position});
 });
 await page.route('**/api/v1/projects/*/packages/ai-history/*',route=>{
  detailRequests.push(route.request().url());return fulfill(route,{username:'Historical AI contributor',history:{version:1,job:{file_key:'first.ks',provider:'fixture-provider',state:'completed'},participant:'person:old',attempts:[{position:0,number:1,state:'completed',sent:{system:'Archive system prompt',user:'<img src=x onerror=alert(1)>',model:'fixture-model'},response_text:'Archived reply',rows:[{source:'original',target:'translation'}]}]}});
 });
 await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());await projectTab(page,'settings');await projectSettingsSection(page,'transfer');
 const workspace=page.locator('[data-project-packages]'),archive=workspace.locator('[data-package-ai-history]');await expect(archive).toBeVisible();
 await expect(archive).toContainText('first.ks');expect(listRequests).toEqual([{limit:'25',offset:'0'}]);expect(detailRequests).toEqual([]);
 await archive.locator('summary').click();await expect(archive.locator('pre')).toContainText('Archive system prompt');await expect(archive.locator('pre')).toContainText('Historical AI contributor');
 expect(detailRequests).toHaveLength(1);expect(await archive.locator('img').count()).toBe(0);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 await page.screenshot({path:'.artifacts/project-packages-ai-'+info.project.name+'.png',fullPage:true});
 await archive.locator('[data-package-ai-next]').click();await expect(archive).toContainText('second.ks');
 expect(listRequests).toEqual([{limit:'25',offset:'0'},{limit:'25',offset:'25'}]);expect(detailRequests).toHaveLength(1);await expect(archive.locator('[data-package-ai-next]')).toBeDisabled();
});
