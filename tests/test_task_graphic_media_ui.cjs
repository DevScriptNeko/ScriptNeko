'use strict';
/* Real task/graphics routes in a disposable app; no model or external API calls. */
const {test,expect}=require('@playwright/test');
const {randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const png='iVBORw0KGgoAAAANSUhEUgAAAEAAAAAgCAYAAACinX6EAAAAUUlEQVR4nOXOQQEAIBCAMKShKSxoHMMY4x4swdbZ7xImcRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRIncRLndGDaB2s2Aogq/ZGAAAAAAElFTkSuQmCC';
const op=()=>randomUUID().replaceAll('-','');
async function request(page,path,method='GET',json){return page.evaluate(({path,method,json})=>scriptNekoApi.request(path,{method,...(json===undefined?{}:{json})}),{path,method,json});}
async function setup(page){
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
 await page.goto(origin+'/__fixture_login');await page.waitForFunction(()=>typeof scriptNekoApi!=='undefined');
 const project=await request(page,'/__fixture_graphics_project','POST',{}),base='/api/v1/projects/'+project.project_id;
 const features=await request(page,base+'/features');
 const enabled=await request(page,base+'/features','PATCH',{revision:features.revision,allow_chat:features.allow_chat,allow_user_uploads:features.allow_user_uploads,stats_public:features.stats_public,allow_graphics:true});expect(enabled.success).toBe(true);
 const created=await page.evaluate(async({base,png,operation})=>{
  const form=new FormData();form.append('operation_id',operation);form.append('name','Referenced menu');
  form.append('file',new File([Uint8Array.from(atob(png),char=>char.charCodeAt(0))],'menu.png',{type:'image/png'}));
  return scriptNekoApi.request(base+'/graphics',{method:'POST',body:form});
 },{base,png,operation:op()});expect(created.success).toBe(true);
 const linked=await request(page,base+'/graphics/'+created.graphic.id+'/tasks','POST',{operation_id:op(),version_id:created.version.id,task:{title:'Review referenced menu',assign_everyone:true}});expect(linked.success).toBe(true);
 const url=origin+project.url.split('#')[0]+'#tab=tasks&task='+linked.link.task_id;
 await page.goto(url);await expect(page.locator('#tasks-detail-title')).toHaveText('Review referenced menu');
 return {...project,base,graphic:created.graphic,version:created.version,taskId:linked.link.task_id};
}
for(const [name,viewport] of [['desktop',{width:1366,height:768}],['mobile',{width:390,height:844}]])test(`linked graphic is a protected task tile with zoom and no duplicate upload on ${name}`,async({page})=>{
 await page.setViewportSize(viewport);const errors=[],writes=[];
 page.on('pageerror',error=>errors.push(error.message));page.on('request',request=>{if(request.method()==='POST'&&/\/tasks\/\d+\/attachments/.test(request.url()))writes.push(request.url());});
 const fixture=await setup(page),media=page.locator('#tasks-root-attachments [data-graphic-media]');
 await expect(media).toHaveCount(1);await expect(media).toContainText('menu.png');
 await expect(media.locator('img')).toHaveJSProperty('naturalWidth',64);
 await expect(media.locator('[data-delete-attachment]')).toHaveCount(0);
 const dto=await request(page,fixture.base+'/tasks/'+fixture.taskId);expect(dto.task.attachments).toEqual([]);expect(dto.task.graphic_links[0].media.version_id).toBe(fixture.version.id);
 await expect(page.locator('#tasks-root-attachments-download')).toBeVisible();
 await media.locator('[data-preview-graphic]').click();const dialog=page.locator('dialog.sn-post-preview');
 await expect(dialog).toBeVisible();await expect(dialog.locator('img')).toHaveJSProperty('naturalWidth',64);
 await expect(dialog.locator('img')).toHaveAttribute('src',fixture.base+'/graphics/'+fixture.graphic.id+'/versions/'+fixture.version.id+'/preview');
 const image=dialog.locator('.sn-image-viewport img'),initial=await image.evaluate(node=>node.style.transform);
 await dialog.locator('[data-image-action="in"]').click();expect(await image.evaluate(node=>node.style.transform)).not.toBe(initial);
 const update=await request(page,fixture.base+'/tasks/'+fixture.taskId,'PATCH',{operation_id:op(),expected_revision:dto.task.revision,progress:25});expect(update.success).toBe(true);
 expect(await dialog.evaluate(node=>{const rect=node.getBoundingClientRect();return rect.left>=0&&rect.right<=innerWidth+1&&rect.top>=0&&rect.bottom<=innerHeight+1;})).toBe(true);
 const binary=await page.request.get(origin+fixture.base+'/graphics/'+fixture.graphic.id+'/versions/'+fixture.version.id+'/download');expect(binary.status()).toBe(200);expect(await binary.body()).toEqual(Buffer.from(png,'base64'));
 const bundle=await page.request.get(origin+fixture.base+'/tasks/'+fixture.taskId+'/attachments/archive');expect(bundle.status()).toBe(200);expect(bundle.headers()['content-type']).toMatch(/^application\/zip/);
 await expect(dialog).toBeVisible();
 await dialog.locator('.sn-post-preview-close').click();await expect(dialog).toBeHidden();
 await page.locator('#tasks-detail-tab-attachments').click();await expect(page.locator('#tasks-reply-attachments [data-graphic-media]')).toHaveCount(1);
 await expect(page.locator('#tasks-detail-attachment-count')).toHaveText('1');
 await page.locator('#tasks-detail-tab-links').click();await expect(page.locator('#tasks-detail-links')).toContainText('Referenced menu');
 await page.locator('#tasks-detail-links .v3-task-linked-item').filter({hasText:'Referenced menu'}).click();await expect(page.locator('#graphics-detail-name')).toHaveText('Referenced menu');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);expect(writes).toEqual([]);expect(errors).toEqual([]);
});
