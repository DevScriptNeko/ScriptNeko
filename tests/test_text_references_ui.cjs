'use strict';
/* Full graphics/task/entry-comment UI against a temporary installation. */
const {test,expect}=require('@playwright/test');
const {randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const png='iVBORw0KGgoAAAANSUhEUgAAAEAAAAAgCAYAAACinX6EAAAAUUlEQVR4nOXOQQEAIBCAMKShKSxoHMMY4x4swdbZ7xImcRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRLndGDaB2s2Aogq/ZGAAAAAAElFTkSuQmCC';
const op=()=>randomUUID().replaceAll('-','');
async function request(page,path,method='GET',json){return page.evaluate(({path,method,json})=>scriptNekoApi.request(path,{method,...(json===undefined?{}:{json})}),{path,method,json});}
async function asset(page,base,name){return page.evaluate(async({base,name,png,operation})=>{const form=new FormData();form.append('operation_id',operation);form.append('name',name);form.append('file',new File([Uint8Array.from(atob(png),char=>char.charCodeAt(0))],'menu.png',{type:'image/png'}));return scriptNekoApi.request(base+'/graphics',{method:'POST',body:form});},{base,name,png,operation:op()});}
async function setup(page){
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
 await page.goto(origin+'/__fixture_login');await page.waitForFunction(()=>typeof scriptNekoApi!=='undefined');
 const project=await request(page,'/__fixture_graphics_project','POST',{}),base='/api/v1/projects/'+project.project_id;
 const before=await request(page,base+'/features');await request(page,base+'/features','PATCH',{revision:before.revision,allow_chat:before.allow_chat,allow_user_uploads:before.allow_user_uploads,stats_public:before.stats_public,allow_graphics:true});
 const first=await asset(page,base,'Main Menu'),second=await asset(page,base,'Settings <img src=x onerror=alert(1)>');
 await page.goto(origin+project.url.split('#')[0]+'#tab=graphics&graphic='+first.graphic.id);await expect(page.locator('#graphics-detail-name')).toHaveText('Main Menu');
 return {...project,base,first,second};
}
async function pickGraphic(page,container,graphicId){
 await container.locator('[data-reference-trigger="graphic"]').click();const panel=container.locator('[data-graphic-panel]');await expect(panel).toBeVisible();
 await panel.locator('[data-graphic-search]').fill(graphicId);await panel.locator('[data-graphic-option="'+graphicId+'"]').click();await expect(panel).toBeHidden();
}
for(const [name,viewport] of [['desktop',{width:1366,height:900}],['mobile',{width:390,height:844}]])test(`shared @ and canonical $ references work across graphics, tasks and entry comments on ${name}`,async({page})=>{
 await page.setViewportSize(viewport);const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const fixture=await setup(page),first=fixture.first.graphic.id,second=fixture.second.graphic.id,tools=page.locator('#graphics-comment-tools');
 const batch=await page.evaluate(async({projectId,id})=>{let reads=0;const container=document.createElement('div');container.hidden=true;document.body.append(container);const client=ScriptNekoTextReferences.create({document,window,projectId,api:{request:(...args)=>{reads++;return scriptNekoApi.request(...args);}},enabled:()=>true,users:()=>[],t:key=>key});
  const bodies=Array.from({length:20},()=>{const body=document.createElement('p');body.textContent='$'+id;container.append(body);return body;});await Promise.all(bodies.map(body=>client.enhance(body)));const links=container.querySelectorAll('[data-graphic-ref]').length;client.dispose();container.remove();return {reads,links};},{projectId:fixture.project_id,id:first});expect(batch).toEqual({reads:1,links:20});
 await page.locator('#graphics-comments-tab').click();
 await tools.locator('[data-reference-trigger="mention"]').click();const mentions=tools.locator('[data-mention-panel]');
 expect(await mentions.evaluate(node=>{const bounds=node.getBoundingClientRect(),style=getComputedStyle(node);return bounds.left>=0&&bounds.right<=innerWidth+1&&bounds.top>=0&&bounds.bottom<=innerHeight+1&&style.position==='fixed'&&style.backgroundColor!=='rgba(0, 0, 0, 0)';})).toBe(true);
 await mentions.locator('[data-mention-search]').fill('fixture-member');await mentions.locator('[data-mention-user="2"]').click();
 await expect(page.locator('#graphics-comment-body')).toHaveValue('@"fixture-member" ');
 await pickGraphic(page,tools,second);await expect(page.locator('#graphics-comment-body')).toHaveValue('@"fixture-member" $'+second+' ');
 await page.locator('#graphics-comment-form button[type="submit"]').click();
 await expect(page.locator('#graphics-comments-list [data-graphic-ref="'+second+'"]')).toContainText('Settings <img');
 await expect(page.locator('#graphics-comments-list .sn-graphics-comment-body img')).toHaveCount(0);
 const comments=await request(page,fixture.base+'/graphics/'+first+'/comments');expect(comments.comments[0].body).toContain('$'+second);
 await page.locator('#graphics-comments-list [data-graphic-ref="'+second+'"]').click();await expect(page.locator('#graphics-detail-name')).toHaveText('Settings <img src=x onerror=alert(1)>');
 const created=await request(page,fixture.base+'/tasks','POST',{command_version:2,operation_id:op(),title:'Reference discussion',body:'Review $'+first,assign_everyone:true}),taskId=created.task_id;
 await page.goto(origin+fixture.url.split('#')[0]+'#tab=tasks&task='+taskId);await expect(page.locator('#tasks-detail-body [data-graphic-ref="'+first+'"]')).toContainText('Main Menu');
 const reply=page.locator('#tasks-comment-input');await reply.fill('Compare $');
 const picker=page.locator('#tasks-reply-media [data-graphic-panel]');await expect(picker).toBeVisible();await picker.locator('[data-graphic-search]').fill(second);await picker.locator('[data-graphic-option="'+second+'"]').click();
 await expect(reply).toHaveValue('Compare $'+second+' ');await page.locator('#tasks-detail-panel-discussion .comment-form > button').click();
 await expect(page.locator('#tasks-comments-list [data-graphic-ref="'+second+'"]')).toBeVisible();
 await page.locator('#tasks-detail-body [data-graphic-ref="'+first+'"]').click();await expect(page.locator('#graphics-detail-name')).toHaveText('Main Menu');
 const files=await request(page,fixture.base+'/files'),documentId=files.files[0].document_id;
 const entries=await request(page,fixture.base+'/documents/'+documentId+'/entries?limit=20&offset=0'),entry=entries.dialogues[0];
 await request(page,fixture.base+'/entries/'+entry.id+'/comments','POST',{operation_id:op(),text:'Compare $'+second+' and #1'});
 await page.goto(origin+fixture.url.split('#')[0]+'#tab=editor');if(name==='mobile')await page.locator('#mobile-files-toggle').click();
 await page.locator('#file-list [data-file-key]').first().click();await expect(page.locator('#src-ta')).toContainText('Synthetic image localization context');
 await page.locator('#v2-tab-comments').click();await expect(page.locator('#comments-list [data-graphic-ref="'+second+'"]')).toBeVisible();await expect(page.locator('#comments-list [data-dialogue-ref="1"]')).toBeVisible();
 await page.locator('#comments-list [data-graphic-ref="'+second+'"]').click();await expect(page.locator('#graphics-detail-name')).toHaveText('Settings <img src=x onerror=alert(1)>');
 await page.goto(origin+fixture.url.split('#')[0]+'#tab=tasks&task='+taskId);await expect(page.locator('#tasks-detail-body [data-graphic-ref="'+first+'"]')).toBeVisible();
 const features=await request(page,fixture.base+'/features');await request(page,fixture.base+'/features','PATCH',{revision:features.revision,allow_chat:features.allow_chat,allow_user_uploads:features.allow_user_uploads,stats_public:features.stats_public,allow_graphics:false});
 await page.evaluate(project_id=>document.dispatchEvent(new CustomEvent('project:graphics-enabled-changed',{detail:{project_id,revision:'0'.repeat(64),enabled:false}})),fixture.project_id);
 await expect(page.locator('#tasks-detail-body [data-graphic-ref]')).toHaveCount(0);expect(new URL(page.url()).hash).toContain('tab=tasks');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);expect(errors).toEqual([]);
});

test('reenabling references restores only tracked comment bodies with batching and literal code/nicknames',async({page})=>{
 const fixture=await setup(page),result=await page.evaluate(async({projectId,id})=>{
  let enabled=true,reads=0;const container=document.createElement('section');container.hidden=true;document.body.append(container);
  const nickname=document.createElement('strong');nickname.textContent='Nickname $'+id;
  const code=document.createElement('p');code.textContent='```\n$'+id;
  const body=document.createElement('p');body.textContent='A separate post $'+id;container.append(nickname,code,body);
  const client=ScriptNekoTextReferences.create({document,window,projectId,api:{request:(...args)=>{reads++;return scriptNekoApi.request(...args);}},enabled:()=>enabled,users:()=>[],t:key=>key});client.bind(container);
  await Promise.all([client.enhance(code),client.enhance(body)]);
  const initial=body.querySelectorAll('[data-graphic-ref]').length;enabled=false;document.dispatchEvent(new CustomEvent('project:graphics-enabled-changed',{detail:{project_id:projectId,revision:'0'.repeat(64),enabled:false}}));
  const disabled=container.querySelectorAll('[data-graphic-ref]').length;
  const restored=new Promise((resolve,reject)=>{const timer=setTimeout(()=>{observer.disconnect();reject(Error('Tracked reference did not return'));},5000);const observer=new MutationObserver(()=>{if(body.querySelector('[data-graphic-ref]')){clearTimeout(timer);observer.disconnect();resolve();}});observer.observe(container,{childList:true,subtree:true});});
  enabled=true;document.dispatchEvent(new CustomEvent('project:graphics-enabled-changed',{detail:{project_id:projectId,revision:'1'.repeat(64),enabled:true}}));await restored;
  const final={initial,disabled,restored:body.querySelectorAll('[data-graphic-ref]').length,nickname:nickname.querySelectorAll('[data-graphic-ref]').length,code:code.querySelectorAll('[data-graphic-ref]').length,reads};client.dispose();container.remove();return final;
 },{projectId:fixture.project_id,id:fixture.first.graphic.id});expect(result).toEqual({initial:1,disabled:0,restored:1,nickname:0,code:0,reads:2});
});
