'use strict';
const {test,expect}=require('@playwright/test');
// Classic scrollbars must remain observable when asserting that loading does not shift layout.
test.use({launchOptions:{ignoreDefaultArgs:['--hide-scrollbars']}});
const {randomUUID}=require('node:crypto');
const path=require('node:path');
const fs=require('node:fs/promises');
const {execFileSync}=require('node:child_process');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAEAAAAAgCAYAAACinX6EAAAAUElEQVR4nOXOQQEAIBCAMCS0PcxmII1xD5Zg6+z7CJM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iXM6MO0DnN8DGTws41kAAAAASUVORK5CYII=','base64');
const portraitPng=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAACAAAABgCAYAAAB8InCYAAAAW0lEQVR4nO3QQREAMAgDQYp9bOCuIspUBZ+Ngcvs6bovFpebcQcIECBAgAABAgQIECBAgAABAgQIECBAgAABAgQIECBAgAABAgQIECBAgAABAgQIECBAgACBLzAvIQPZfTubSQAAAABJRU5ErkJggg==','base64');
const op=()=>randomUUID().replaceAll('-','');
const file=(name='menu.png')=>({name,mimeType:'image/png',buffer:png});

async function request(page,path,method='GET',json){return page.evaluate(async({path,method,json})=>scriptNekoApi.request(path,{method,...(json===undefined?{}:{json})}),{path,method,json});}
async function setup(page,{enabled=true,mobile=false,sourceLocale,targetLocale}={}){
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
 if(mobile)await page.setViewportSize({width:390,height:844});
 await page.goto(origin+'/__fixture_login');
 await page.waitForFunction(()=>typeof scriptNekoApi!=='undefined');
 let project;
 if(sourceLocale||targetLocale){
  const folder='GraphicsLanguages-'+op(),created=await request(page,'/api/v1/projects','POST',{folder,name:'Synthetic graphics language project',templates:['fixture'],source_locale:sourceLocale||'en',target_locale:targetLocale||'pl'});
  project={project_id:created.id,url:'/editor/'+folder+'/?project_id='+created.id+'#tab=graphics'};
 }else project=await request(page,'/__fixture_graphics_project','POST',{});
 const base='/api/v1/projects/'+project.project_id;
 const before=await request(page,base+'/features');expect(before.revision).toMatch(/^[a-f0-9]{64}$/);
 const desired={revision:before.revision,allow_chat:before.allow_chat,allow_user_uploads:before.allow_user_uploads,stats_public:before.stats_public,allow_graphics:enabled};
 const saved=await request(page,base+'/features','PATCH',desired);
 expect(saved).toMatchObject({success:true,project_id:project.project_id,allow_chat:desired.allow_chat,allow_user_uploads:desired.allow_user_uploads,stats_public:desired.stats_public,allow_graphics:enabled});
 expect(saved.revision).toMatch(/^[a-f0-9]{64}$/);expect(await request(page,base+'/features')).toEqual(saved);
 await page.goto(origin+project.url);
 await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
 if(enabled)await expect(page.locator('#graphics-list')).toHaveAttribute('aria-busy','false');
 return {...project,base,graphics:base+'/graphics'};
}
async function fileMenuAction(page,action){
 const menu=page.locator('#graphics-file-menu');
 if(!await menu.evaluate(node=>node.open))await menu.locator('summary').click();
 await expect(menu).toHaveAttribute('open','');await page.locator('#graphics-'+action).click();
 await expect(menu).not.toHaveAttribute('open');
}
async function openAdvancedFilters(page){
 const panel=page.locator('#graphics-advanced-filters'),toggle=page.locator('#graphics-filters-toggle');
 if(!await panel.isVisible())await toggle.click();
 await expect(panel).toBeVisible();await expect(toggle).toHaveAttribute('aria-expanded','true');return panel;
}
async function upload(page,name='menu.png'){
 await fileMenuAction(page,'import');await page.locator('#graphics-import-files').setInputFiles(file(name));
 await page.locator('#graphics-import-submit').click();await expect(page.locator('#graphics-import-dialog')).not.toBeVisible();
 await expect(page.locator('.sn-graphics-card')).toHaveCount(1);await page.locator('.sn-graphics-card-open').click();
 await expect(page.locator('#graphics-detail-name')).toHaveText(name);await expect(page.locator('#graphics-version-image')).toHaveJSProperty('complete',true);
}
for(const profile of [{width:1280,theme:'dark',language:'pl'},{width:390,theme:'light',language:'en'}]){
 test('AI image editing: explicit cost, preview approval and draft '+profile.width,async({page})=>{
  await page.setViewportSize({width:profile.width,height:profile.width===390?844:900});
  const project=await setup(page);await upload(page);
  await page.evaluate(async profile=>{await I18N.setLang(profile.language);document.documentElement.dataset.theme=profile.theme;},profile);
  await page.locator('#graphics-image-ai').click();const dialog=page.locator('dialog.sn-graphics-dialog.sn-image-ai-dialog');await expect(dialog).toBeVisible();
  await expect(dialog.locator('select')).toHaveValue('fixture');await expect(dialog.locator('input:not([type=checkbox])')).toHaveValue('image-fixture');
  await dialog.locator('textarea').fill('Replace the menu text with Rozpocznij. Keep the artwork.');
  const start=dialog.locator('button[type=submit]');await expect(start).toBeDisabled();
  await dialog.locator('.sn-image-ai-form .sn-image-ai-actions button').first().click();await expect(dialog.locator('.sn-image-ai-budget')).not.toBeEmpty();
  await dialog.locator('.sn-image-ai-check input').last().check();await start.click();
  await expect(dialog.locator('.sn-image-ai-job')).toHaveCount(1);
  const before=await request(page,project.graphics);expect(before.graphics[0].version_count).toBe(1);
  await request(page,'/__fixture_image_run','POST',{});
  await page.evaluate(project_id=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id}})),project.project_id);
  await expect(dialog.locator('.sn-image-ai-preview img')).toBeVisible();await expect(dialog.locator('.sn-image-ai-preview img')).toHaveJSProperty('complete',true);
  await noOverflow(page);const bounds=await dialog.boundingBox();expect(bounds.x).toBeGreaterThanOrEqual(0);expect(bounds.x+bounds.width).toBeLessThanOrEqual(profile.width);
  await dialog.locator('.sn-image-ai-job .btn-editor-primary').click();await expect(dialog.locator('.sn-image-ai-job .btn-editor-primary')).toHaveCount(0);
  const after=await request(page,project.graphics);expect(after.graphics[0].version_count).toBe(2);
  const versions=await request(page,project.graphics+'/'+after.graphics[0].id+'/versions');expect(versions.versions.filter(item=>item.kind==='source')).toHaveLength(1);expect(versions.versions.find(item=>item.kind==='localized').review_state).toBe('draft');
  const retire=dialog.locator('.sn-image-ai-job .sn-image-ai-actions button');await expect(retire).toBeEnabled();await retire.click();await expect(dialog.locator('.sn-image-ai-job .sn-image-ai-actions button')).toHaveCount(0);await expect(dialog.locator('.sn-image-ai-preview img')).toHaveJSProperty('complete',true);expect(await dialog.locator('.sn-image-ai-preview img').evaluate(image=>image.naturalWidth)).toBeGreaterThan(0);
  await page.screenshot({path:path.join(__dirname,'../.artifacts/project-graphics-gui/image-ai-'+profile.width+'.png')});
  await dialog.locator('header button').click();await expect(dialog).not.toBeVisible();
 });
}
async function noOverflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);}
async function translationText(page){await page.locator('#graphics-details-tab').click();const disclosure=page.locator('#graphics-localization-disclosure');if(!await disclosure.evaluate(element=>element.open))await disclosure.locator(':scope > summary').click();await expect(page.locator('#graphics-details-pane #graphics-localization-form')).toBeVisible();}
async function taskLinks(page){await page.locator('#graphics-details-tab').click();const disclosure=page.locator('#graphics-tasks-pane');if(!await disclosure.evaluate(element=>element.open))await disclosure.locator('summary').click();}
async function sourceHistory(page){await page.locator('#graphics-details-tab').click();const disclosure=page.locator('#graphics-versions-pane');if(!await disclosure.evaluate(element=>element.open))await disclosure.locator(':scope > summary').click();}
async function graphicsViewportFit(page,{desktop=true}={}){
 const geometry=await page.evaluate(async()=>{
  await document.fonts.ready;
  const detail=document.getElementById('graphics-detail-view'),ancestors=[];
  for(let current=detail;current;current=current.parentElement){current.scrollTop=0;current.scrollLeft=0;ancestors.push(current);}
  window.scrollTo(0,0);if(document.scrollingElement){document.scrollingElement.scrollTop=0;document.scrollingElement.scrollLeft=0;}
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  const box=selector=>{const element=document.querySelector(selector),value=element.getBoundingClientRect();return {top:value.top,bottom:value.bottom,left:value.left,right:value.right,width:value.width,height:value.height};};
  return {theme:document.documentElement.dataset.theme||'light',viewport:{width:innerWidth,height:innerHeight},page:{scrollY,scrollHeight:document.scrollingElement.scrollHeight},detail:box('#graphics-detail-view'),preview:box('#graphics-version-viewport'),previewImage:box('#graphics-version-image'),gallery:box('.sn-graphics-version-gallery'),rows:Array.from(document.querySelectorAll('.sn-graphics-version-row'),element=>{const value=element.getBoundingClientRect();return {top:value.top,bottom:value.bottom,left:value.left,right:value.right};}),ancestors:ancestors.map(element=>({id:element.id,classes:element.className,scrollTop:element.scrollTop,scrollHeight:element.scrollHeight,clientHeight:element.clientHeight}))};
 });
 await fs.writeFile(path.join(__dirname,'../.artifacts/graphics-viewport-'+geometry.viewport.width+'x'+geometry.viewport.height+'-'+geometry.theme+'.json'),JSON.stringify(geometry,null,2));
 expect(geometry.page.scrollY).toBe(0);expect(geometry.ancestors.every(element=>element.scrollTop===0)).toBe(true);
 expect(geometry.detail.top).toBeGreaterThanOrEqual(0);expect(geometry.detail.height).toBeGreaterThan(0);
 expect(geometry.gallery.top).toBeGreaterThanOrEqual(geometry.preview.bottom);
 expect(geometry.gallery.left).toBeGreaterThanOrEqual(0);expect(geometry.gallery.right).toBeLessThanOrEqual(geometry.viewport.width);
 expect(geometry.rows).toHaveLength(2);if(desktop){expect(geometry.gallery.bottom).toBeLessThanOrEqual(geometry.viewport.height-12);for(const row of geometry.rows){expect(row.top).toBeGreaterThanOrEqual(0);expect(row.bottom).toBeLessThanOrEqual(geometry.viewport.height-12);expect(row.left).toBeGreaterThanOrEqual(0);expect(row.right).toBeLessThanOrEqual(geometry.viewport.width);}}
 expect(geometry.preview.height).toBeGreaterThan(120);expect(geometry.previewImage.width).toBeGreaterThan(0);expect(geometry.previewImage.height).toBeGreaterThan(0);
 if(desktop)expect(geometry.page.scrollHeight).toBeLessThanOrEqual(geometry.viewport.height+1);
 return geometry;
}

for(const mobile of [false,true])test('graphics activation belongs to General settings and updates navigation without reload '+(mobile?'mobile':'desktop'),async({page})=>{
 const project=await setup(page,{enabled:false,mobile}),timeOrigin=await page.evaluate(()=>performance.timeOrigin);
 async function showNavigation(){if(mobile&&await page.locator('.v3-menu-toggle').getAttribute('aria-expanded')!=='true')await page.locator('.v3-menu-toggle').click();}
 const graphicsNavigation=page.locator('#v3-sidebar a[data-v3-tab="graphics"]');
 async function navigate(tab){await showNavigation();const link=page.locator('#v3-sidebar a[data-v3-tab="'+tab+'"]');await expect(link).toHaveCount(1);await link.click();}
 async function selectSection(name){if(mobile)await page.locator('#project-settings-section-select').selectOption(name);else await page.locator('#project-settings-tab-'+name).click();}
 await expect(graphicsNavigation).toHaveCount(1);await expect(graphicsNavigation).toHaveJSProperty('hidden',true);
 await showNavigation();await expect(page.locator('#v3-sidebar')).toBeVisible();await expect(graphicsNavigation).toBeHidden();
 const result=await page.evaluate(async path=>{const response=await scriptNekoApi.raw(path);return {status:response.status,body:await response.json()};},project.graphics);
 expect(result.status).toBe(409);expect(result.body.code).toBe('disabled');
 await navigate('settings');
 await selectSection('general');
 await expect(page.locator('#project-graphics-settings')).toBeVisible();
 await expect(page.locator('#project-graphics-settings #graphics-enabled-toggle')).toBeEnabled();
 const media=await page.locator('#v3-project-media-settings').evaluate(host=>{
  const cover=host.querySelector('#v3-project-cover'),graphics=host.querySelector('#project-graphics-settings');
  const first=cover.getBoundingClientRect(),second=graphics.getBoundingClientRect();
  return {next:cover.nextElementSibling===graphics,below:second.top>=first.bottom,left:Math.abs(second.left-first.left),right:Math.abs(second.right-first.right)};
 });
 expect(media.next).toBe(true);expect(media.below).toBe(true);expect(media.left).toBeLessThan(1);expect(media.right).toBeLessThan(1);
 await expect(page.locator('#graphics-enabled-toggle')).not.toBeChecked();
 await expect(page.locator('#project-settings-tab-general')).toHaveAttribute('aria-controls',/\bproject-graphics-settings\b/);
 await selectSection('access');
 await expect(page.locator('#graphics-enabled-toggle')).toBeHidden();
 await selectSection('general');
 await page.locator('#graphics-enabled-toggle').check();await expect(graphicsNavigation).toHaveJSProperty('hidden',false);
 await showNavigation();await expect(graphicsNavigation).toBeVisible();expect((await request(page,project.base+'/features')).allow_graphics).toBe(true);
 await navigate('graphics');await expect(page.locator('#graphics-import')).toBeEnabled();
 await navigate('settings');await selectSection('general');
 await expect(page.locator('#graphics-enabled-toggle')).toBeChecked();
 await page.locator('#graphics-enabled-toggle').uncheck();await expect(graphicsNavigation).toHaveJSProperty('hidden',true);
 await showNavigation();await expect(page.locator('#v3-sidebar')).toBeVisible();await expect(graphicsNavigation).toBeHidden();
 const disabled=await page.evaluate(async path=>{const response=await scriptNekoApi.raw(path);return {status:response.status,body:await response.json()};},project.graphics);
 expect(disabled.status).toBe(409);expect(disabled.body.code).toBe('disabled');
 expect(await page.evaluate(()=>performance.timeOrigin)).toBe(timeOrigin);await noOverflow(page);
});

for(const width of [390,320])test('graphics mobile viewport geometry preserves contained preview and version strip '+width,async({page})=>{
 await page.setViewportSize({width,height:844});const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const original=await seedAsset(page,project,'viewport-mobile.png','ui/viewport-mobile.png');
 await page.evaluate(async({path,operation,graphic,bytes})=>{
  const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','pl');form.set('source_version_id',graphic.current_source_version_id);
  form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'viewport-mobile-pl.png',{type:'image/png'}));await scriptNekoApi.request(path,{method:'POST',body:form});
 },{path:project.graphics+'/'+original.graphic.id+'/versions',operation:op(),graphic:original.graphic,bytes:png.toString('base64')});
 await page.goto(origin+project.url.replace('#tab=graphics','#tab=graphics&graphic='+original.graphic.id));
 await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);await expect.poll(()=>page.locator('#graphics-version-image').evaluate(image=>image.naturalWidth)).toBeGreaterThan(0);
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await graphicsViewportFit(page,{desktop:false});await noOverflow(page);
  await page.screenshot({path:path.join(__dirname,'../.artifacts/graphics-viewport-'+width+'x844-'+theme+'.png'),fullPage:false});
 }
 expect(errors).toEqual([]);
});

test('desktop asset workflow preserves original, versions, localized text, scoped comments, tags and linked tasks',async({page})=>{
 await page.setViewportSize({width:1440,height:980});const project=await setup(page);await upload(page,'menu-original.png');
 await page.locator('[data-graphics-tab="details"]').click();await page.locator('#graphics-source-text').fill('Start game');
 await page.locator('#graphics-description').fill('Main menu button. Keep the same dimensions.');
 await page.locator('#graphics-metadata-form button[type="submit"]').click();await expect(page.locator('#graphics-message')).toContainText(/saved|zapisano/i);
 await translationText(page);
 await page.locator('#graphics-target-text').fill('Rozpocznij grę');await page.locator('#graphics-localization-notes').fill('Approved Polish terminology.');
 await page.locator('#graphics-localization-form button[type="submit"]').click();await expect(page.locator('#graphics-text-comparison')).toContainText('Rozpocznij grę');
 await page.locator('#graphics-details-tab').click();await page.locator('#graphics-tags-disclosure > summary').click();await page.locator('#graphics-tags-input').fill('menu');await page.locator('#graphics-tags-form button[type="submit"]').click();
 await expect(page.locator('#graphics-detail-tags')).toContainText('menu');
 await page.locator('#graphics-translation-tab').click();await page.locator('#graphics-inline-version-file').setInputFiles(file('menu-pl.png'));
 await page.locator('#graphics-inline-version-submit').click();await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 await page.locator('#graphics-comparison-tab').click();await page.locator('[data-graphics-preview="compare"]').click();await expect(page.locator('#graphics-source-figure')).toBeVisible();
 await expect(page.locator('#graphics-version-figure')).toBeVisible();await noOverflow(page);
 await page.locator('#graphics-translation-tab').click();
 await page.locator('#graphics-detail-status').selectOption('in_review');
 await page.locator('#graphics-review-actions button').filter({hasText:/Accept|Zatwierdź/i}).click();
 await page.locator('.sn-confirm-dialog button').last().click();await expect(page.locator('#graphics-detail-status')).toHaveValue('approved');
 await page.locator('#graphics-comments-tab').click();await page.locator('#graphics-comment-body').fill('Polish text is ready.');
 await page.locator('#graphics-comment-version').check();await page.locator('#graphics-comment-form button[type="submit"]').click();
 await expect(page.locator('.sn-graphics-comment-body')).toHaveText('Polish text is ready.');
 await page.locator('#graphics-translation-tab').click();await page.locator('#graphics-new-task').click();await page.locator('#graphics-task-name').fill('Check the localized menu in game');
 await page.locator('#graphics-task-form button[type="submit"]').click();await expect(page.locator('#graphics-tasks-list')).toContainText('Check the localized menu in game');
 const listing=await request(page,project.graphics+'?locale=pl'),asset=listing.graphics[0];expect(asset.version_count).toBe(2);expect(asset.open_task_count).toBe(1);
 const response=await page.request.get(origin+project.graphics+'/'+asset.id+'/versions/'+asset.source.id+'/download');
 expect(await response.body()).toEqual(png);
 await page.screenshot({path:path.join(__dirname,'../.artifacts/project-graphics-desktop.png'),fullPage:true});
 await taskLinks(page);await page.locator('.sn-graphics-task').click();await expect(page.locator('#tasks-detail-title')).toHaveText('Check the localized menu in game');
 await page.locator('#tasks-detail-tab-links').click();await expect(page.locator('#tasks-detail-links')).toContainText('menu-original.png');
 await page.locator('#tasks-detail-links .v3-task-linked-item').filter({hasText:'menu-original.png'}).click();
 await expect(page.locator('#graphics-detail-name')).toHaveText('menu-original.png');
 const download=page.waitForEvent('download');await page.locator('#graphics-back').click();await fileMenuAction(page,'export');await page.locator('#graphics-export-submit').click();
 const exported=await download;expect(exported.suggestedFilename()).toMatch(/graphics-pl.*zip/);
 await fs.access(await exported.path());
});

test('mobile detail, comments and original comparison fit light and dark screens with real zoom controls',async({page})=>{
 await setup(page,{mobile:true});await upload(page,'mobile-menu.png');
 await page.locator('#graphics-comparison-tab').click();
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  await page.locator('[data-graphics-preview="source"]').click();await expect(page.locator('#graphics-source-figure')).toBeVisible();await expect(page.locator('#graphics-version-figure')).toBeHidden();
  await page.locator('[data-graphics-preview="version"]').click();await expect(page.locator('#graphics-source-figure')).toBeHidden();
  await noOverflow(page);await page.locator('#graphics-version-controls [data-image-action="in"]').click();
  await expect(page.locator('#graphics-version-viewport')).toHaveClass(/is-zoomed/);
  await page.locator('#graphics-version-controls [data-image-action="fit"]').click();
  await expect(page.locator('#graphics-version-viewport')).not.toHaveClass(/is-zoomed/);
  await page.screenshot({path:path.join(__dirname,'../.artifacts/project-graphics-mobile-'+theme+'.png'),fullPage:true});
 }
 await page.locator('#graphics-comments-tab').click();await page.locator('#graphics-comment-body').fill('Mobile comment');await page.locator('#graphics-comment-form button[type="submit"]').click();
 await expect(page.locator('.sn-graphics-comment-body')).toHaveText('Mobile comment');await noOverflow(page);
});

test('lost upload confirmation retries identical bytes without duplicate graphics after reload',async({page})=>{
 const project=await setup(page);let fault=true;const operations=[];
 await page.route('**/api/v1/projects/'+project.project_id+'/graphics',async route=>{
  if(route.request().method()!=='POST')return route.fallback();operations.push(route.request().postDataBuffer());
  if(fault){fault=false;await route.fetch();return route.abort('failed');}return route.fallback();
 });
 await fileMenuAction(page,'import');await page.locator('#graphics-import-files').setInputFiles(file('retry.png'));
 await page.locator('#graphics-import-submit').click();await expect(page.locator('#graphics-retry')).toBeVisible();
 await page.locator('[data-graphics-dialog-close]').first().click();await page.reload();
 await expect(page.locator('#graphics-retry-file')).toBeVisible();await page.locator('#graphics-retry-file').setInputFiles(file('retry.png'));
 await page.locator('#graphics-retry').click();await expect(page.locator('#graphics-retry')).toBeHidden();
 const listing=await request(page,project.graphics);expect(listing.total).toBe(1);expect(operations).toHaveLength(2);
});

test('metadata CAS preserves local changed fields and does not overwrite unrelated concurrent changes',async({page})=>{
 const project=await setup(page);await upload(page,'cas.png');await page.locator('[data-graphics-tab="details"]').click();
 await page.locator('#graphics-description').fill('My local instruction');
 const asset=(await request(page,project.graphics)).graphics[0];
 await request(page,project.graphics+'/'+asset.id,'PATCH',{operation_id:op(),expected_revision:asset.revision,name:'Name changed by someone else'});
 await page.locator('#graphics-metadata-form button[type="submit"]').click();await expect(page.locator('#graphics-message')).toContainText(/changed|zmien/i);
 await expect(page.locator('#graphics-description')).toHaveValue('My local instruction');
 await page.locator('#graphics-reload').click();await expect(page.locator('#graphics-name')).toHaveValue('Name changed by someone else');
 await expect(page.locator('#graphics-description')).toHaveValue('My local instruction');
 await page.locator('#graphics-metadata-form button[type="submit"]').click();
 await expect(page.locator('#graphics-message')).toContainText(/saved|zapisano/i);
 const after=await request(page,project.graphics+'/'+asset.id);expect(after.graphic.name).toBe('Name changed by someone else');expect(after.graphic.description).toBe('My local instruction');
});

test('same-field metadata edits require comparison after reload before a new revision can be saved',async({page})=>{
 const project=await setup(page);await upload(page,'same-field.png');await page.locator('#graphics-details-tab').click();
 const asset=(await request(page,project.graphics)).graphics[0],path=project.graphics+'/'+asset.id;
 const description=page.locator('#graphics-description'),save=page.locator('#graphics-metadata-form button[type="submit"]');
 await description.fill('LOCAL DRAFT');
 await request(page,path,'PATCH',{operation_id:op(),expected_revision:asset.revision,description:'REMOTE EDIT'});
 await save.click();await expect(page.locator('#graphics-message')).toContainText(/changed|zmien/i);
 const conflict=page.locator('#graphics-conflict-dialog');
 await page.locator('#graphics-reload').click();
 await expect(conflict.locator('[data-version=local] pre')).toHaveText('LOCAL DRAFT');
 await expect(conflict.locator('[data-version=server] pre')).toHaveText('REMOTE EDIT');
 await page.keyboard.press('Escape');
 await expect(conflict).toHaveCount(0);await save.click();
 await expect(page.locator('#graphics-message')).toContainText(/changed|zmien/i);
 expect((await request(page,path)).graphic.description).toBe('REMOTE EDIT');
 await page.locator('#graphics-reload').click();
 await conflict.locator('[data-i18n="review.keepLocal"]').click();
 await expect(description).toHaveValue('LOCAL DRAFT');
 await save.click();await expect(page.locator('#graphics-message')).toContainText(/saved|zapisano/i);
 expect((await request(page,path)).graphic.description).toBe('LOCAL DRAFT');
 await description.fill('Another draft');
 const latest=(await request(page,path)).graphic;
 await request(page,path,'PATCH',{operation_id:op(),expected_revision:latest.revision,description:'Server wins'});
 await save.click();await expect(page.locator('#graphics-message')).toContainText(/changed|zmien/i);
 await page.locator('#graphics-reload').click();
 await conflict.locator('[data-i18n="review.loadRemote"]').click();
 await expect(description).toHaveValue('Server wins');
 const changes=[];page.on('request',req=>{if(req.method()==='PATCH'&&req.url()===origin+path)changes.push(req);});
 await save.click();
 expect((await request(page,path)).graphic.description).toBe('Server wins');
 expect(changes).toHaveLength(0);
});

test('localization conflict can load the server text while retaining edits to notes',async({page})=>{
 const project=await setup(page);await upload(page,'localization.png');await translationText(page);
 const asset=(await request(page,project.graphics+'?locale=pl')).graphics[0],path=project.graphics+'/'+asset.id;
 const target=page.locator('#graphics-target-text'),notes=page.locator('#graphics-localization-notes');
 const save=page.locator('#graphics-localization-form button[type="submit"]');
 await target.fill('My text');await notes.fill('My note');
 await request(page,path+'/localizations/pl','PATCH',{operation_id:op(),expected_revision:asset.localization?.revision??0,
     expected_source_version_id:asset.current_source_version_id,target_text:'Server text'});
 await save.click();await expect(page.locator('#graphics-message')).toContainText(/changed|zmien/i);
 await page.locator('#graphics-reload').click();
 await page.locator('#graphics-conflict-dialog [data-i18n="review.loadRemote"]').click();
 await expect(target).toHaveValue('Server text');await expect(notes).toHaveValue('My note');
 await save.click();await expect(page.locator('#graphics-message')).toContainText(/saved|zapisano/i);
 const localization=(await request(page,path+'?locale=pl')).graphic.localization;
 expect(localization.target_text).toBe('Server text');expect(localization.notes).toBe('My note');
});

test('archiving preserves versions and comments and restores through the archive list',async({page})=>{
 await setup(page);await upload(page,'archive.png');await page.locator('[data-graphics-tab="details"]').click();
 await page.locator('#graphics-archive').click();await page.locator('.sn-confirm-dialog button').last().click();
 await expect(page.locator('#graphics-detail-status')).toBeDisabled();await expect(page.locator('#graphics-detail-warning')).toContainText(/Archived|Zarchiwizowana/i);
 await page.locator('#graphics-back').click();await expect(page.locator('.sn-graphics-card')).toHaveCount(0);
 await openAdvancedFilters(page);await page.locator('#graphics-archived').selectOption('true');await expect(page.locator('.sn-graphics-card')).toHaveCount(1);
 await page.locator('.sn-graphics-card-open').click();await page.locator('[data-graphics-tab="details"]').click();
 await page.locator('#graphics-archive').click();await page.locator('.sn-confirm-dialog button').last().click();
 await page.locator('#graphics-back').click();await openAdvancedFilters(page);await page.locator('#graphics-archived').selectOption('false');
 await expect(page.locator('.sn-graphics-card')).toHaveCount(1);
});

test('graphics editor can localize images while dialogue translations remain read-only',async({page})=>{
 const project=await setup(page);await page.goto(origin+'/__fixture_login?user=2&project_id='+project.project_id);
 await expect(page.locator('#graphics-import')).toBeEnabled();
 await page.locator('[data-v3-tab="editor"]').click();await expect(page.locator('#tgt-ta')).toHaveAttribute('readonly','');
 const before=await page.locator('#tgt-ta').inputValue();
 const writes=[];page.on('request',request=>{if(['PATCH','POST'].includes(request.method())&&/\/entries\/\d+$/.test(new URL(request.url()).pathname))writes.push(request.url());});
 await page.evaluate(()=>{const target=document.getElementById('tgt-ta');target.value='Script-injected input';target.dispatchEvent(new Event('input',{bubbles:true}));window.dispatchEvent(new Event('beforeunload'));});
 expect(await page.locator('#tgt-ta').evaluate(element=>element.classList.contains('dirty'))).toBe(false);
 const rows=await request(page,project.base+'/files'),documentId=rows.files[0].document_id;
 const stored=await request(page,project.base+'/documents/'+documentId+'/entries?limit=1&offset=0');
 expect(stored.dialogues[0].target_text).toBe(before);expect(writes).toEqual([]);
});

test('graphics work status uses five canonical choices and retries the same version-aware command after a lost acknowledgement',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);await upload(page,'work-status.png');
 const selector=page.locator('#graphics-detail-status'),asset=(await request(page,project.graphics)).graphics[0];
 await expect(selector).toHaveValue('not_started');expect(await selector.locator('option').evaluateAll(options=>options.map(option=>option.value))).toEqual(['not_started','todo','in_progress','in_review','approved']);
 await expect(selector.locator('option[value="in_review"]')).toBeDisabled();await expect(selector.locator('option[value="approved"]')).toBeDisabled();
 const draft='Unsaved localized text survives a status-only command.';await translationText(page);await page.locator('#graphics-target-text').fill(draft);
 await expect(page).toHaveURL(new RegExp('graphic='+asset.id));
 const commands=[];let lost=true;
 await page.route('**'+project.graphics+'/'+asset.id+'/localizations/pl',async route=>{
  if(route.request().method()!=='PATCH')return route.fallback();const body=route.request().postDataJSON();commands.push(body);
  if(lost){lost=false;await route.fetch();return route.abort('failed');}return route.fallback();
 });
 await selector.selectOption('todo');await expect(page.locator('#graphics-retry')).toBeVisible();await expect(selector).toBeDisabled();
 await expect(page.locator('#graphics-status-shortcuts button:enabled')).toHaveCount(0);
 await page.evaluate(()=>document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'3',bubbles:true})));await previewFrames(page,2);
 expect(commands).toHaveLength(1);expect(commands[0]).toEqual({operation_id:expect.stringMatching(/^[a-f0-9]{32}$/),status:'todo',expected_revision:0,
  expected_graphic_revision:asset.revision,expected_source_version_id:asset.current_source_version_id,expected_version_id:null,expected_review_revision:null});
 const hydration=deferred(),hydrationStarted=deferred();let holdHydration=true;
 await page.route('**'+project.graphics+'/tags?*',async route=>{if(holdHydration){hydrationStarted.resolve();await hydration.promise;}return route.fallback();});
 await expect(page).toHaveURL(new RegExp('graphic='+asset.id));await page.reload();await expect(page).toHaveURL(new RegExp('graphic='+asset.id));
 try{await hydrationStarted.promise;await expect(page.locator('#graphics-retry')).toBeVisible();await expect(page.locator('#graphics-retry')).toBeDisabled();await expect(selector).toBeDisabled();}
 finally{holdHydration=false;hydration.resolve();}
 await expect(page.locator('#graphics-detail-name')).toHaveText('work-status.png');await expect(page.locator('#graphics-retry')).toBeEnabled();
 expect(commands).toHaveLength(1);await page.locator('#graphics-retry').click();await expect(page.locator('#graphics-retry')).toBeHidden();await expect(selector).toBeEnabled();
 expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);await expect(selector).toHaveValue('todo');
 await expect(page.locator('#graphics-target-text')).toHaveValue(draft);
 await selector.selectOption('in_progress');await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 expect((await request(page,project.graphics+'/'+asset.id)).graphic.localization.status).toBe('in_progress');
 await expect(page.locator('#graphics-target-text')).toHaveValue(draft);await translationText(page);await page.locator('#graphics-localization-form button[type="submit"]').click();
 await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 expect((await request(page,project.graphics+'/'+asset.id)).graphic.localization.target_text).toBe(draft);
 await page.reload();await expect(selector).toHaveValue('in_progress');expect(commands.filter(command=>'status' in command)).toHaveLength(3);
 await page.setViewportSize({width:390,height:844});await noOverflow(page);await expect(selector.locator('option')).toHaveCount(5);
 const geometry=await selector.evaluate(element=>{
  const box=element.getBoundingClientRect(),heading=element.closest('.sn-graphics-detail-heading').getBoundingClientRect();
  return {viewport:innerWidth,select:{left:box.left,right:box.right,width:box.width,height:box.height},heading:{left:heading.left,right:heading.right},options:Array.from(element.options,option=>option.value)};
 });
 expect(geometry.select.left).toBeGreaterThanOrEqual(0);expect(geometry.select.right).toBeLessThanOrEqual(391);
 expect(geometry.heading.left).toBeGreaterThanOrEqual(0);expect(geometry.heading.right).toBeLessThanOrEqual(391);
 await fs.mkdir(path.join(__dirname,'../.artifacts/graphics-status-selector'),{recursive:true});await fs.writeFile(path.join(__dirname,'../.artifacts/graphics-status-selector/mobile-geometry.json'),JSON.stringify(geometry,null,2));
 expect(errors).toEqual([]);
});

test('graphics status permissions separate editors from reviewers and approval targets the current fresh localized image',async({page,browser})=>{
 test.setTimeout(90000);
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);await upload(page,'permission-status.png');
 await page.locator('#graphics-inline-version-file').setInputFiles(file('permission-status-pl.png'));await page.locator('#graphics-inline-version-submit').click();
 await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 const asset=(await request(page,project.graphics)).graphics[0],localized=(await request(page,project.graphics+'/'+asset.id+'/versions')).versions.find(version=>version.kind==='localized');
 const context=await browser.newContext(),member=await context.newPage(),commands=[];
 try{
  member.on('pageerror',error=>errors.push(error.message));await member.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  member.on('request',request=>{if(request.method()==='PATCH'&&new URL(request.url()).pathname===project.graphics+'/'+asset.id+'/localizations/pl')commands.push(request.postDataJSON());});
  await member.goto(origin+'/__fixture_login?user=2&project_id='+project.project_id);await member.goto(origin+project.url+'&graphic='+asset.id);
  const selector=member.locator('#graphics-detail-status');await expect(selector).toHaveValue('in_progress');
  await expect(selector.locator('option[value="approved"]')).toBeDisabled();await expect(selector.locator('option[value="in_review"]')).toBeEnabled();
  await member.locator('#graphics-version-select').selectOption(asset.current_source_version_id);await selector.selectOption('in_review');
  await expect(member.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
  expect(commands).toHaveLength(1);expect(commands[0].expected_version_id).toBe(localized.id);expect(commands[0].expected_review_revision).toBe(localized.review_revision);
  expect((await request(page,project.graphics+'/'+asset.id)).graphic.localization.status).toBe('in_review');
  await request(page,project.base+'/members/2/roles','PUT',{roles:['graphics_reviewer']});await member.reload();await expect(selector).toHaveValue('in_review');
  await expect(selector).toBeEnabled();await expect(selector.locator('option[value="todo"]')).toBeDisabled();await expect(selector.locator('option[value="approved"]')).toBeEnabled();
  await selector.selectOption('approved');await expect(member.locator('.sn-confirm-dialog')).toBeVisible();await member.keyboard.press('Escape');
  await expect(selector).toHaveValue('in_review');expect(commands).toHaveLength(1);
  await selector.selectOption('approved');await member.locator('.sn-confirm-dialog button').last().click();await expect(selector).toHaveValue('approved');
  await expect(member.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');expect(commands).toHaveLength(2);
  const accepted=(await request(page,project.graphics+'/'+asset.id)).graphic;
  expect(accepted.localization.approved_version_id).toBe(localized.id);expect(accepted.localization.current_review_state).toBe('approved');
  await page.evaluate(async({path,graphic,bytes,operation})=>{
   const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','source');form.set('locale','en');
   form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'updated-source.png',{type:'image/png'}));await scriptNekoApi.request(path,{method:'POST',body:form});
  },{path:project.graphics+'/'+asset.id+'/versions',graphic:accepted,bytes:portraitPng.toString('base64'),operation:op()});
  await member.reload();await expect(selector).toHaveValue('todo');await expect(member.locator('#graphics-detail-warning')).toBeVisible();
  await expect(selector.locator('option[value="in_review"]')).toBeDisabled();await expect(selector.locator('option[value="approved"]')).toBeDisabled();expect(commands).toHaveLength(2);
  await request(page,project.base+'/members/2/roles','PUT',{roles:['translator']});await member.reload();await expect(selector).toBeDisabled();
  await member.evaluate(()=>{for(const key of ['2','5'])document.body.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true}));});await previewFrames(member,2);
  expect(commands).toHaveLength(2);expect(errors).toEqual([]);
 }finally{await context.close();}
});

test('graphics quick statuses and numeric shortcuts stay synchronized across fullscreen navigation and reject unsafe key contexts',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const first=(await seedAsset(page,project,'alpha-shortcuts.png','ui/alpha-shortcuts.png')).graphic,second=(await seedAsset(page,project,'bravo-shortcuts.png','ui/bravo-shortcuts.png')).graphic;
 const localized=await page.evaluate(async({path,graphic,bytes,operation})=>{
  const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','pl');form.set('source_version_id',graphic.current_source_version_id);
  form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'shortcut-localized.png',{type:'image/png'}));return scriptNekoApi.request(path,{method:'POST',body:form});
 },{path:project.graphics+'/'+first.id+'/versions',graphic:first,bytes:png.toString('base64'),operation:op()});
 await page.reload();await page.locator('[data-graphic-id="'+first.id+'"]').click();await expect(page.locator('#graphics-detail-name')).toHaveText(first.name);
 const states=['not_started','todo','in_progress','in_review','approved'],selector=page.locator('#graphics-detail-status'),full=page.locator('#graphics-fullscreen-status');
 for(const bar of ['graphics-status-shortcuts','graphics-fullscreen-status-shortcuts'])expect(await page.locator('#'+bar+' [data-graphics-set-status]').evaluateAll(buttons=>buttons.map(button=>button.dataset.graphicsSetStatus))).toEqual(states);
 const commands=[],gate=deferred(),started=deferred();let hold=true;
 await page.route('**'+project.graphics+'/*/localizations/pl',async route=>{
  if(route.request().method()!=='PATCH')return route.fallback();commands.push({path:new URL(route.request().url()).pathname,body:route.request().postDataJSON()});
  if(hold){started.resolve();await gate.promise;}return route.fallback();
 });
 await page.locator('[data-graphics-fullscreen="version"]').click();const popup=page.locator('#graphics-fullscreen-dialog'),viewport=page.locator('#graphics-fullscreen-viewport');
 await expect(full).toHaveValue('in_progress');
 try{
  await page.locator('#graphics-fullscreen-status-shortcuts [data-graphics-set-status="todo"]').click();await started.promise;
  await expect(page.locator('#graphics-fullscreen-message')).toHaveAttribute('role','status');await expect(page.locator('#graphics-fullscreen-message')).toContainText(/saving|zapis/i);
  await expect(full).toBeDisabled();await page.evaluate(()=>document.getElementById('graphics-fullscreen-viewport').dispatchEvent(new KeyboardEvent('keydown',{key:'3',bubbles:true})));
  await previewFrames(page,2);expect(commands).toHaveLength(1);
 }finally{hold=false;gate.resolve();}
 async function synchronized(status){
  await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');await expect(selector).toHaveValue(status);await expect(full).toHaveValue(status);
  for(const bar of ['graphics-status-shortcuts','graphics-fullscreen-status-shortcuts'])await expect(page.locator('#'+bar+' [data-graphics-set-status="'+status+'"]')).toHaveAttribute('aria-pressed','true');
 }
 await synchronized('todo');
 await page.evaluate(()=>{
  const popup=document.getElementById('graphics-fullscreen-dialog'),input=document.createElement('input');input.id='shortcut-guard-input';popup.append(input);input.focus();
 });
 await page.keyboard.press('3');await page.locator('#shortcut-guard-input').evaluate(input=>input.remove());
 await page.evaluate(()=>{
  const target=document.getElementById('graphics-fullscreen-viewport');
  for(const extras of [{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{repeat:true},{isComposing:true}])target.dispatchEvent(new KeyboardEvent('keydown',{key:'3',bubbles:true,...extras}));
  for(const [tag,attribute,value]of [['textarea'],['select'],['div','contenteditable','true'],['div','role','textbox'],['div','role','tablist']]){
   const control=document.createElement(tag);if(attribute)control.setAttribute(attribute,value);target.append(control);control.dispatchEvent(new KeyboardEvent('keydown',{key:'3',bubbles:true}));control.remove();
  }
 });
 await previewFrames(page,2);expect(commands).toHaveLength(1);await synchronized('todo');
 for(const [key,status]of [['1','not_started'],['3','in_progress'],['4','in_review']]){await viewport.focus();await page.keyboard.press(key);await synchronized(status);}
 await viewport.focus();await page.keyboard.press('5');await expect(page.locator('.sn-confirm-dialog')).toBeVisible();const beforeConfirm=commands.length;
 await page.keyboard.press('2');await previewFrames(page,2);expect(commands).toHaveLength(beforeConfirm);
 await page.locator('.sn-confirm-dialog button').last().click();await synchronized('approved');
 await viewport.focus();await page.keyboard.press('ArrowRight');await expect(page.locator('#graphics-detail-name')).toHaveText(second.name);await expect(popup).toBeVisible();await synchronized('not_started');
 const atSource=commands.length;await viewport.focus();await page.keyboard.press('5');await previewFrames(page,2);expect(commands).toHaveLength(atSource);
 await expect(page.locator('.sn-confirm-dialog')).not.toBeVisible();await expect(full.locator('option[value="approved"]')).toHaveJSProperty('disabled',true);
 await page.keyboard.press('ArrowLeft');await expect(page.locator('#graphics-detail-name')).toHaveText(first.name);await synchronized('approved');
 await viewport.focus();await page.keyboard.press('2');await synchronized('todo');
 expect((await request(page,project.graphics+'/'+first.id)).graphic.localization.approved_version_id).toBe(localized.version.id);
 await fs.mkdir(path.join(__dirname,'../.artifacts/graphics-status-shortcuts'),{recursive:true});await page.evaluate(()=>I18N.setLang('pl'));
 for(const theme of ['light','dark']){
  await page.setViewportSize({width:390,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await noOverflow(page);
  const geometry=await popup.evaluate(box=>{
   const outer=box.getBoundingClientRect();return {viewport:{width:innerWidth,height:innerHeight},outer:{left:outer.left,right:outer.right,top:outer.top,bottom:outer.bottom},
    overflow:box.scrollWidth>box.clientWidth+1,parts:['#graphics-fullscreen-status','#graphics-fullscreen-status-shortcuts','#graphics-fullscreen-controls'].map(selector=>{const rect=box.querySelector(selector).getBoundingClientRect();return {selector,left:rect.left,right:rect.right,top:rect.top,bottom:rect.bottom};})};
  });
  expect(geometry.overflow).toBe(false);for(const part of geometry.parts){expect(part.left).toBeGreaterThanOrEqual(0);expect(part.right).toBeLessThanOrEqual(391);expect(part.top).toBeGreaterThanOrEqual(0);expect(part.bottom).toBeLessThanOrEqual(845);}
  await fs.writeFile(path.join(__dirname,'../.artifacts/graphics-status-shortcuts/fullscreen-mobile-'+theme+'.json'),JSON.stringify(geometry,null,2));
 }
 await page.keyboard.press('Escape');await expect(popup).not.toBeVisible();await page.setViewportSize({width:1366,height:900});
 await page.locator('#graphics-status-shortcuts [data-graphics-set-status="in_progress"]').click();await expect(selector).toHaveValue('in_progress');
 await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 expect(commands.map(command=>command.body.status)).toEqual(['todo','not_started','in_progress','in_review','approved','todo','in_progress']);expect(errors).toEqual([]);
});

test('graphics resource tabs expand comments and details and preserve the selected tab across navigation and refresh',async({page})=>{
 await page.setViewportSize({width:1280,height:720});const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const first=(await seedAsset(page,project,'alpha-tabs.png','ui/alpha-tabs.png')).graphic,second=(await seedAsset(page,project,'bravo-tabs.png','ui/bravo-tabs.png')).graphic;
 await page.reload();
 // The server-rendered filter button precedes the controller and its initial list read.
 await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
 await expect(page.locator('#graphics-list')).toHaveAttribute('aria-busy','false');
 await expect(page.locator('#graphics-list .sn-graphics-card')).toHaveCount(2);
 await openAdvancedFilters(page);
 await page.locator('#graphics-sort').selectOption('name');
 await expect(page.locator('#graphics-list')).toHaveAttribute('aria-busy','false');
 await page.locator('[data-graphic-id="'+first.id+'"]').click();
 await expect(page.locator('#graphics-detail-name')).toHaveText(first.name);
 const writes=[];page.on('request',request=>{if(request.method()!=='GET'&&new URL(request.url()).pathname.startsWith(project.graphics))writes.push(request.method());});
 async function pane(name){
  await expect(page.locator('#graphics-'+name+'-tab')).toHaveAttribute('aria-selected','true');await expect(page.locator('#graphics-'+name+'-pane')).toBeVisible();
  const expanded=name==='comments'||name==='details';await expect(page.locator('.sn-graphics-side-column')).toHaveAttribute('data-expanded',String(expanded));
  for(const id of ['graphics-quick-actions','graphics-latest-comments-panel'])if(expanded)await expect(page.locator('#'+id)).toBeHidden();else await expect(page.locator('#'+id)).toBeVisible();
 }
 const desktop={};
 for(const name of ['translation','comparison','comments','details','translation']){
  await page.locator('#graphics-'+name+'-tab').click();await pane(name);await previewFrames(page,2);
  desktop[name]=await page.locator('.sn-graphics-work-panel').evaluate(panel=>({height:panel.getBoundingClientRect().height,sideHeight:panel.closest('.sn-graphics-side-column').getBoundingClientRect().height}));
 }
 for(const name of ['comments','details']){expect(desktop[name].height).toBeGreaterThan(desktop.translation.height);expect(Math.abs(desktop[name].height-desktop[name].sideHeight)).toBeLessThanOrEqual(1);}
 await fs.mkdir(path.join(__dirname,'../.artifacts/graphics-details-tabs'),{recursive:true});await fs.writeFile(path.join(__dirname,'../.artifacts/graphics-details-tabs/expanded-panels-desktop.json'),JSON.stringify(desktop,null,2));
 await page.locator('#graphics-comments-tab').click();await page.locator('#graphics-next').click();await expect(page.locator('#graphics-detail-name')).toHaveText(second.name);await pane('comments');
 await page.locator('#graphics-details-tab').click();await page.locator('#graphics-previous').click();await expect(page.locator('#graphics-detail-name')).toHaveText(first.name);await pane('details');
 const refreshed=page.waitForResponse(response=>new URL(response.url()).pathname===project.graphics+'/'+first.id&&response.request().method()==='GET');
 await page.evaluate(project_id=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id}})),project.project_id);await refreshed;
 await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');await pane('details');
 for(const width of [390,320]){
  await page.setViewportSize({width,height:844});for(const name of ['comments','details','translation','comparison']){await page.locator('#graphics-'+name+'-tab').click();await pane(name);await noOverflow(page);}
 }
 expect(writes).toEqual([]);expect(errors).toEqual([]);
});

test('graphics compact details keep primary fields and Save visible and preserve long drafts before a version-aware metadata save',async({page})=>{
 await page.setViewportSize({width:1280,height:720});const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);await upload(page,'compact-details.png');
 await page.evaluate(()=>I18N.setLang('pl'));await page.locator('#graphics-details-tab').click();await page.evaluate(()=>document.fonts.ready);await previewFrames(page,4);
 for(const id of ['name','game-path','description','category','source-text','detail-assignee','target-text','localization-notes','tags-form','tasks-pane','versions-pane'])await expect(page.locator('#graphics-'+id)).toHaveCount(1);
 const asset=(await request(page,project.graphics+'?locale=pl')).graphics[0],geometry=await page.evaluate(()=>{
  const selectors=['#graphics-name','#graphics-category','#graphics-detail-assignee','#graphics-description','#graphics-source-text','#graphics-metadata-form button[type="submit"]'];
  return {viewport:{width:innerWidth,height:innerHeight},parts:selectors.map(selector=>{const rect=document.querySelector(selector).getBoundingClientRect();return {selector,left:rect.left,right:rect.right,top:rect.top,bottom:rect.bottom,width:rect.width,height:rect.height};})};
 });
 await fs.mkdir(path.join(__dirname,'../.artifacts/graphics-details-tabs'),{recursive:true});await fs.writeFile(path.join(__dirname,'../.artifacts/graphics-details-tabs/primary-desktop-1280.json'),JSON.stringify(geometry,null,2));
 for(const rect of geometry.parts){expect(rect.width).toBeGreaterThan(0);expect(rect.height).toBeGreaterThan(0);expect(rect.left).toBeGreaterThanOrEqual(0);expect(rect.right).toBeLessThanOrEqual(1280);expect(rect.top).toBeGreaterThanOrEqual(0);expect(rect.bottom).toBeLessThanOrEqual(708);}
 const description=Array.from({length:60},(_,index)=>'Localization instruction '+index+': preserve this long unsaved context for the artist.').join('\n');
 await page.locator('#graphics-description').fill(description);await page.locator('#graphics-category').fill('menu');
 for(const name of ['comparison','comments','translation','details'])await page.locator('#graphics-'+name+'-tab').click();
 await expect(page.locator('#graphics-description')).toHaveValue(description);await expect(page.locator('#graphics-category')).toHaveValue('menu');
 await page.evaluate(project_id=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id}})),project.project_id);await previewFrames(page,3);await expect(page.locator('#graphics-description')).toHaveValue(description);
 expect((await request(page,project.graphics+'/'+asset.id)).graphic.description).toBe('');
 const commands=[],started=deferred(),gate=deferred();let hold=true;
 await page.route('**'+project.graphics+'/'+asset.id,async route=>{if(route.request().method()!=='PATCH')return route.fallback();commands.push(route.request().postDataJSON());started.resolve();if(hold)await gate.promise;return route.fallback();});
 const save=page.locator('#graphics-metadata-form button[type="submit"]');
 try{await save.click();await started.promise;await expect(save).toBeDisabled();await expect(page.locator('#graphics-description')).toBeDisabled();}
 finally{hold=false;gate.resolve();}
 await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');await expect(save).toBeEnabled();await expect(page.locator('#graphics-details-tab')).toHaveAttribute('aria-selected','true');
 expect(commands).toEqual([{operation_id:expect.stringMatching(/^[a-f0-9]{32}$/),expected_revision:asset.revision,description,category:'menu'}]);
 const stored=(await request(page,project.graphics+'/'+asset.id)).graphic;expect(stored.description).toBe(description);expect(stored.category).toBe('menu');await expect(page.locator('#graphics-description')).toHaveValue(description);
 for(const width of [390,320]){await page.setViewportSize({width,height:844});await noOverflow(page);await expect(page.locator('#graphics-description')).toHaveValue(description);}
 expect(errors).toEqual([]);
});

test('graphics saved and cleared status messages never resize normal or fullscreen previews',async({page})=>{
 await page.setViewportSize({width:1280,height:720});const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const asset=(await seedAsset(page,project,'stable-preview.png','ui/stable-preview.png')).graphic;
 await page.evaluate(async({path,graphic,bytes,operation})=>{
  const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','pl');form.set('source_version_id',graphic.current_source_version_id);
  form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'stable-localized.png',{type:'image/png'}));await scriptNekoApi.request(path,{method:'POST',body:form});
 },{path:project.graphics+'/'+asset.id+'/versions',graphic:asset,bytes:png.toString('base64'),operation:op()});
 await page.reload();await page.locator('[data-graphic-id="'+asset.id+'"]').click();await expect(page.locator('#graphics-detail-name')).toHaveText(asset.name);
 await page.evaluate(()=>document.fonts.ready);await previewFrames(page,4);
 await expect(page.locator('.sn-graphics-quick-actions #graphics-status-shortcuts')).toHaveCount(1);
 await expect(page.locator('.sn-graphics-preview h3')).toHaveCount(0);await expect(page.locator('.sn-graphics-version-gallery header #graphics-version-select')).toHaveCount(1);
 const results=[];
 for(const mode of ['normal','fullscreen']){
  if(mode==='fullscreen')await page.locator('[data-graphics-fullscreen="version"]').click();await previewFrames(page,4);
  const controls=page.locator(mode==='fullscreen'?'#graphics-fullscreen-controls':'#graphics-version-controls'),target=page.locator(mode==='fullscreen'?'#graphics-fullscreen-viewport':'#graphics-version-viewport');
  await controls.locator('[data-image-action="in"]').click();await expect(target).toHaveClass(/is-zoomed/);await previewFrames(page,2);
  await page.evaluate(mode=>{
   const measurement={running:true,samples:[]};window.__graphicSaveMeasurement=measurement;
   function frame(){
    if(!measurement.running)return;const ids=mode==='fullscreen'?['graphics-version-viewport','graphics-fullscreen-viewport']:['graphics-version-viewport'];
    measurement.samples.push({message:document.getElementById(mode==='fullscreen'?'graphics-fullscreen-message':'graphics-message').textContent,
     heights:ids.map(id=>{const viewport=document.getElementById(id);return {id,height:viewport.getBoundingClientRect().height,zoomed:viewport.classList.contains('is-zoomed'),transform:viewport.querySelector('img').style.transform,level:document.getElementById(id.replace('-viewport','-controls')).querySelector('output').value};})});
    if(measurement.samples.length<2000)requestAnimationFrame(frame);
   }requestAnimationFrame(frame);
  },mode);
  const message=page.locator(mode==='fullscreen'?'#graphics-fullscreen-message':'#graphics-message');
  for(const [key,status]of [['1','not_started'],['2','todo'],['3','in_progress'],['4','in_review'],['5','approved']]){
   await target.focus();await page.keyboard.press(key);if(status==='approved'){await expect(page.locator('.sn-confirm-dialog')).toBeVisible();await page.locator('.sn-confirm-dialog button').last().click();}
   await expect(page.locator('#graphics-detail-status')).toHaveValue(status);await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
   await expect(message).toContainText(/saved|zapis/i);
   if(status==='todo'){
    // A real-time echo can arrive after the write has finished. The refresh
    // must not erase the confirmation in either preview.
    const detailRead=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname===project.graphics+'/'+asset.id);
    await page.evaluate(project_id=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id}})),project.project_id);
    expect((await detailRead).status()).toBe(200);
    await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
    await expect(message).toContainText(/saved|zapis/i);
   }
   await previewFrames(page,3);
  }
  await expect(message).toHaveText('');await previewFrames(page,4);
  const samples=await page.evaluate(()=>{window.__graphicSaveMeasurement.running=false;return window.__graphicSaveMeasurement.samples;});
  expect(samples.length).toBeGreaterThan(5);expect(samples.some(sample=>/saved|zapis/i.test(sample.message))).toBe(true);expect(samples.some(sample=>!sample.message)).toBe(true);
  const measurements=samples[0].heights.map(({id,transform,level})=>{
   const frames=samples.map(sample=>sample.heights.find(value=>value.id===id)),heights=frames.map(frame=>frame.height);
   expect(frames.every(frame=>frame.zoomed&&frame.transform===transform&&frame.level===level),'zoom retained for '+mode+' '+id).toBe(true);
   return {id,minimum:Math.min(...heights),maximum:Math.max(...heights),transform,level};
  });
  for(const measured of measurements){expect(measured.minimum).toBeGreaterThan(120);expect(measured.maximum-measured.minimum,mode+' '+measured.id).toBeLessThanOrEqual(1);}
  results.push({mode,measurements,messages:[...new Set(samples.map(sample=>sample.message))]});
 }
 await fs.mkdir(path.join(__dirname,'../.artifacts/graphics-status-shortcuts'),{recursive:true});await fs.writeFile(path.join(__dirname,'../.artifacts/graphics-status-shortcuts/preview-message-stability.json'),JSON.stringify(results,null,2));expect(errors).toEqual([]);
});

test('graphics page size changes canonical limits and resets offset while preserving search status sort and page bounds',async({page})=>{
 await page.setViewportSize({width:1366,height:900});
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page),sample=(await seedAsset(page,project,'paging-size.png','ui/paging-size.png')).graphic;
 const template=await request(page,project.graphics+'?locale=pl&limit=24&offset=0'),queries=[],writes=[],total=1249;
 await page.route('**'+project.graphics+'?*',async route=>{
  const query=new URL(route.request().url()).searchParams,limit=Number(query.get('limit')),offset=Number(query.get('offset'));queries.push(Object.fromEntries(query));
  const graphics=Array.from({length:Math.min(limit,total-offset)},(_,index)=>{
   const number=offset+index+1,id=number.toString(16).padStart(32,'0'),versionId=(number+1000).toString(16).padStart(32,'0'),status=query.get('status')==='todo'?'todo':'not_started';
   return {...sample,id,name:'asset-'+number+'.png',game_path:'ui/asset-'+number+'.png',current_source_version_id:versionId,source:{...sample.source,id:versionId,graphic_id:id,size:number===1?1536:number===2?2097152:4096},status,
    localization:{locale:'pl',target_text:'',notes:'',status,revision:1,current_version_id:null,approved_version_id:null,current_review_state:null,current_review_revision:null,stale:false}};
  });
  return route.fulfill({json:{...template,total,limit,offset,graphics}});
 });
 await page.route('**'+project.graphics+'/*/versions/*/thumbnail',route=>route.fulfill({contentType:'image/png',body:png}));
 await page.reload();await expect(page.locator('.sn-graphics-card')).toHaveCount(24);const size=page.locator('#graphics-page-size'),pagination=page.locator('#graphics-pagination');
 await expect(size).toHaveValue('24');expect(await size.locator('option').evaluateAll(options=>options.map(option=>option.value))).toEqual(['24','48','96','192','384','500']);
 async function sourceSizes(){
  await expect(page.locator('.sn-graphics-card').nth(0).locator('.sn-graphics-card-size')).toHaveText(/1[.,]5\s+KB/);await expect(page.locator('.sn-graphics-card').nth(1).locator('.sn-graphics-card-size')).toHaveText(/2\s+MB/);
  const badges=await page.locator('.sn-graphics-card-size').evaluateAll(labels=>labels.slice(0,2).map(label=>{const rect=label.getBoundingClientRect(),card=label.closest('.sn-graphics-card-open').getBoundingClientRect();return {left:rect.left,right:rect.right,height:rect.height,cardLeft:card.left,cardRight:card.right,clipped:label.scrollWidth>label.clientWidth+1};}));
  for(const bounds of badges){expect(bounds.height).toBeGreaterThan(0);expect(bounds.left).toBeGreaterThanOrEqual(bounds.cardLeft);expect(bounds.right).toBeLessThanOrEqual(bounds.cardRight);expect(bounds.clipped).toBe(false);}
 }
 await sourceSizes();const grid=page.locator('[data-graphics-view="grid"]');await grid.click();await grid.click();await expect(page.locator('#graphics-list')).toHaveAttribute('data-columns','8');await sourceSizes();
 await page.locator('[data-graphics-view="list"]').click();await sourceSizes();await grid.click();await expect(page.locator('#graphics-list')).toHaveAttribute('data-columns','8');await sourceSizes();
 page.on('request',request=>{if(request.method()!=='GET'&&new URL(request.url()).pathname.startsWith(project.graphics))writes.push(request.method());});
 await page.locator('#graphics-search').fill('asset');await page.locator('#graphics-status').selectOption('todo');await openAdvancedFilters(page);await page.locator('#graphics-sort').selectOption('size_desc');
 await page.locator('#graphics-apply-filters').click();await expect(page.locator('#graphics-list')).toHaveAttribute('aria-busy','false');
 await pagination.locator('[data-page="2"]').click();await expect(pagination.locator('[aria-current="page"]')).toHaveAttribute('data-page','2');expect(queries.at(-1).offset).toBe('24');
 for(const [value,count,last]of [['48',48,'27'],['96',96,'14'],['192',192,'7'],['384',384,'4'],['500',500,'3']]){
  await size.selectOption(value);await expect(page.locator('.sn-graphics-card')).toHaveCount(count);await expect(pagination.locator('[aria-current="page"]')).toHaveAttribute('data-page','1');
  expect(queries.at(-1)).toMatchObject({limit:value,offset:'0',q:'asset',status:'todo',sort:'size_desc'});await expect(pagination.locator('[data-page="'+last+'"]')).toBeVisible();
 }
 await pagination.locator('[data-page="3"]').click();await expect(page.locator('.sn-graphics-card')).toHaveCount(249);expect(queries.at(-1)).toMatchObject({limit:'500',offset:'1000'});
 await size.selectOption('24');await expect(page.locator('.sn-graphics-card')).toHaveCount(24);await expect(pagination.locator('[data-page="53"]')).toBeVisible();expect(queries.at(-1)).toMatchObject({limit:'24',offset:'0',q:'asset',status:'todo',sort:'size_desc'});
 expect(queries.every(query=>Number(query.limit)<=500)).toBe(true);await page.setViewportSize({width:390,height:844});await noOverflow(page);await expect(size).toHaveValue('24');await sourceSizes();
 expect(writes).toEqual([]);expect(errors).toEqual([]);
});

async function seedAsset(page,project,name,pathName,sourceLocale='en',buffer=png){return page.evaluate(async({path,name,pathName,sourceLocale,bytes,operation})=>{const form=new FormData();form.set('operation_id',operation);form.set('name',name);form.set('game_path',pathName);form.set('locale',sourceLocale);form.set('file',new File([Uint8Array.from(atob(bytes),c=>c.charCodeAt(0))],name,{type:'image/png'}));return scriptNekoApi.request(path,{method:'POST',body:form});},{path:project.graphics,name,pathName,sourceLocale,bytes:buffer.toString('base64'),operation:op()});}

test('compact graphics filter popup preserves active queries and closes without changing the gallery or keyboard state',async({page})=>{
 test.setTimeout(90000);await page.setViewportSize({width:1280,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const first=(await seedAsset(page,project,'alpha-filter.png','ui/alpha-filter.png')).graphic;await seedAsset(page,project,'bravo-filter.png','ui/bravo-filter.png');
 const tag=(await request(page,project.graphics+'/tags','POST',{operation_id:op(),name:'menu',color:'purple'})).tag;
 await request(page,project.graphics+'/'+first.id+'/tags','PATCH',{operation_id:op(),expected_revision:first.tag_revision,tag_ids:[tag.id]});
 await page.reload();await expect(page.locator('.sn-graphics-card')).toHaveCount(2);await page.evaluate(()=>I18N.setLang('pl'));
 const toggle=page.locator('#graphics-filters-toggle'),panel=page.locator('#graphics-advanced-filters'),count=page.locator('#graphics-filters-count'),url=page.url(),timeOrigin=await page.evaluate(()=>performance.timeOrigin),queries=[],writes=[];
 page.on('request',request=>{const parsed=new URL(request.url());if(parsed.pathname===project.graphics&&request.method()==='GET')queries.push(Object.fromEntries(parsed.searchParams));if(parsed.pathname.startsWith(project.graphics)&&request.method()!=='GET')writes.push(request.method());});
 await expect(panel).toBeHidden();await expect(toggle).toHaveAttribute('aria-expanded','false');await expect(toggle).toHaveAttribute('aria-controls','graphics-advanced-filters');await expect(count).toBeHidden();
 await page.locator('#graphics-search').fill('alpha-filter');await page.locator('#graphics-tag').fill('menu');await page.locator('#graphics-status').selectOption('not_started');await expect(page.locator('.sn-graphics-card')).toHaveCount(1);
 await openAdvancedFilters(page);await page.locator('#graphics-sort').selectOption('name');await expect(count).toHaveText('1');
 await page.locator('#graphics-archived').selectOption('true');await expect(page.locator('.sn-graphics-card')).toHaveCount(0);await expect(count).toHaveText('2');
 await page.locator('#graphics-archived').selectOption('false');await expect(page.locator('.sn-graphics-card')).toHaveCount(1);await expect(count).toHaveText('1');
 await page.locator('#graphics-sort').press('Escape');await expect(panel).toBeHidden();await expect(toggle).toBeFocused();
 await openAdvancedFilters(page);await page.locator('#graphics-search').click();await expect(panel).toBeHidden();await expect(page.locator('#graphics-search')).toBeFocused();
 for(const key of ['1','2','3','4','5','ArrowLeft','ArrowRight'])await page.locator('#graphics-search').press(key);
 await page.locator('#graphics-search').fill('alpha-filter');await expect(page.locator('.sn-graphics-card')).toHaveCount(1);expect(page.url()).toBe(url);
 await openAdvancedFilters(page);await page.locator('[data-graphics-status="not_started"]').click();await expect(panel).toBeHidden();
 await expect(page.locator('#graphics-search')).toHaveValue('alpha-filter');await expect(page.locator('#graphics-tag')).toHaveValue('menu');await expect(page.locator('#graphics-sort')).toHaveValue('name');await expect(page.locator('#graphics-status')).toHaveValue('not_started');await expect(page.locator('.sn-graphics-card')).toHaveCount(1);
 await openAdvancedFilters(page);await page.locator('#graphics-filter-form button[type="submit"]').first().click();await expect(panel).toBeHidden();
 await openAdvancedFilters(page);await panel.locator('button[type="submit"]').click();await expect(panel).toBeHidden();
 expect(queries.at(-1)).toMatchObject({q:'alpha-filter',tag_id:tag.id,status:'not_started',sort:'name',archived:'false'});
 await openAdvancedFilters(page);await page.locator('#graphics-clear-filters').click();await expect(panel).toBeHidden();await expect(count).toBeHidden();await expect(page.locator('.sn-graphics-card')).toHaveCount(2);
 await expect(page.locator('#graphics-search')).toHaveValue('');await expect(page.locator('#graphics-tag')).toHaveValue('');await expect(page.locator('#graphics-sort')).toHaveValue('updated');await expect(page.locator('#graphics-status')).toHaveValue('all');
 await page.locator('#graphics-page-size').selectOption('500');await expect.poll(()=>queries.at(-1)?.limit).toBe('500');await expect(page.locator('#graphics-count')).toContainText('2');
 await page.locator('#graphics-select-page').check();await expect(page.locator('#graphics-selection-count')).toContainText('2');await page.locator('#graphics-clear-selection').click();
 const grid=page.locator('[data-graphics-view="grid"]');await grid.click();await expect(page.locator('#graphics-list')).toHaveAttribute('data-columns','5');await grid.click();await expect(page.locator('#graphics-list')).toHaveAttribute('data-columns','8');
 await page.locator('[data-graphics-view="list"]').click();await grid.click();await expect(page.locator('#graphics-list')).toHaveAttribute('data-columns','8');
 await fileMenuAction(page,'import');await expect(page.locator('#graphics-import-dialog')).toBeVisible();await page.locator('#graphics-import-dialog header [data-graphics-dialog-close]').click();
 await openAdvancedFilters(page);await page.locator('#graphics-filters-close').click();await expect(panel).toBeHidden();await expect(toggle).toBeFocused();
 expect(await page.evaluate(()=>performance.timeOrigin)).toBe(timeOrigin);expect(writes).toEqual([]);expect(errors).toEqual([]);await noOverflow(page);
});

test('compact graphics gallery filters fit Polish and English desktop and mobile without moving the gallery',async({page})=>{
 test.setTimeout(90000);const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 for(let index=0;index<3;index++)await seedAsset(page,project,'compact-'+index+'.png','ui/compact-'+index+'.png');
 await page.reload();await expect(page.locator('.sn-graphics-card')).toHaveCount(3);await fs.mkdir(path.join(__dirname,'../.artifacts/graphics-compact-gallery'),{recursive:true});
 const assignee=page.locator('#graphics-assignee'),person=await assignee.locator('option').evaluateAll(options=>options.find(option=>/^[1-9]\d*$/.test(option.value))?.value);expect(person).toBeTruthy();
 for(const profile of [{width:1280,height:720,language:'en',theme:'light'},{width:1440,height:900,language:'pl',theme:'dark'},{width:390,height:844,language:'pl',theme:'dark'},{width:320,height:844,language:'en',theme:'light'}]){
  await page.setViewportSize({width:profile.width,height:profile.height});await page.evaluate(language=>I18N.setLang(language==='pl'?'en':'pl'),profile.language);
  await assignee.selectOption(person);await expect(page.locator('.sn-graphics-card')).toHaveCount(0);
  await page.evaluate(async profile=>{await I18N.setLang(profile.language);document.documentElement.dataset.theme=profile.theme;},profile);
  await expect(assignee).toHaveValue(person);await expect(assignee.locator('option[value="all"]')).toHaveText(profile.language==='pl'?'Wszystkie osoby':'All people');
  await assignee.selectOption('all');await expect(page.locator('.sn-graphics-card')).toHaveCount(3);
  await page.evaluate(()=>{window.scrollTo(0,0);for(let current=document.getElementById('graphics-list-view');current;current=current.parentElement)current.scrollTop=0;});await previewFrames(page,2);await noOverflow(page);
  const before=await page.locator('#graphics-list').boundingBox();await openAdvancedFilters(page);await previewFrames(page,2);
  const after=await page.locator('#graphics-list').boundingBox();for(const key of ['x','y','width','height'])expect(Math.abs(before[key]-after[key]),profile.width+' unchanged gallery '+key).toBeLessThanOrEqual(1);
  const bounds=await page.locator('#graphics-advanced-filters').evaluate(panel=>{const rect=panel.getBoundingClientRect();return {left:rect.left,right:rect.right,top:rect.top,bottom:rect.bottom,overflow:panel.scrollWidth>panel.clientWidth+1};});
  expect(bounds.left).toBeGreaterThanOrEqual(0);expect(bounds.right).toBeLessThanOrEqual(profile.width);expect(bounds.top).toBeGreaterThanOrEqual(0);expect(bounds.bottom).toBeLessThanOrEqual(profile.height);expect(bounds.overflow).toBe(false);await noOverflow(page);
  await page.screenshot({path:path.join(__dirname,'../.artifacts/graphics-compact-gallery/filters-'+profile.width+'-'+profile.language+'.png'),fullPage:false});
  await page.locator('#graphics-filters-close').click();await expect(page.locator('#graphics-filters-toggle')).toHaveAttribute('aria-expanded','false');
  await expect(page.locator('#graphics-page-size')).toHaveValue('24');await expect(page.locator('#graphics-count')).toContainText('3');
  for(const card of await page.locator('.sn-graphics-card').all()){await expect(card.locator('.sn-graphics-card-size')).toBeVisible();await expect(card.locator('.sn-graphics-card-open')).toBeVisible();}
  await page.screenshot({path:path.join(__dirname,'../.artifacts/graphics-compact-gallery/gallery-'+profile.width+'-'+profile.language+'.png'),fullPage:false});
 }
 expect(errors).toEqual([]);
});

for(const mobile of [false,true])test('selected delivery supports original and accepted packages '+(mobile?'mobile':'desktop'),async({page})=>{
 if(!mobile)test.setTimeout(120000);
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page,{mobile});
 const assets=[];for(let index=0;index<(mobile?2:25);index++)assets.push(await seedAsset(page,project,'asset-'+index+'.png','ui/asset-'+index+'.png'));
 await page.reload();await expect(page.locator('.sn-graphics-card')).toHaveCount(mobile?2:24);
 await page.locator('[data-graphic-select="'+assets.at(-1).graphic.id+'"]').check();
 if(!mobile){await page.locator('#graphics-pagination button').last().click();await expect(page.locator('.sn-graphics-card')).toHaveCount(1);}
 await page.locator('[data-graphic-select="'+assets[0].graphic.id+'"]').check();await expect(page.locator('#graphics-selection-count')).toContainText('2');
 const bodies=[];page.on('request',request=>{if(request.url().endsWith('/graphics/export'))bodies.push(request.postDataJSON());});
 await fileMenuAction(page,'export');await expect(page.locator('#graphics-export-scope')).toHaveValue('selected');
 await page.locator('#graphics-export-mode').selectOption('source');await expect(page.locator('#graphics-export-originals-field')).toBeHidden();await noOverflow(page);
 let download=page.waitForEvent('download');await page.locator('#graphics-export-submit').click();await fs.access(await (await download).path());
 expect(bodies[0].graphic_ids.sort()).toEqual([assets[0].graphic.id,assets.at(-1).graphic.id].sort());expect(bodies[0].mode).toBe('source');expect(bodies[0].include_originals).toBe(false);
 await fileMenuAction(page,'export');download=page.waitForEvent('download');await page.locator('#graphics-export-submit').click();await download;
 expect(bodies[1].mode).toBe('approved');expect(bodies[1].include_originals).toBe(false);await expect(page.locator('#graphics-message')).toContainText('2');
 await fileMenuAction(page,'export');await page.locator('#graphics-export-originals').check();download=page.waitForEvent('download');await page.locator('#graphics-export-submit').click();const fallback=await download;
 expect(bodies[2].mode).toBe('approved');expect(bodies[2].include_originals).toBe(true);
 const manifest=JSON.parse(execFileSync(path.join(__dirname,process.platform==='win32'?'../.venv/Scripts/python.exe':'../.venv/bin/python'),['-c','import sys,zipfile; print(zipfile.ZipFile(sys.argv[1]).read("scriptneko-graphics-manifest.json").decode())',await fallback.path()],{encoding:'utf8'}));expect(manifest.files).toHaveLength(2);expect(manifest.files.every(file=>file.original_fallback===true&&file.locale==='en')).toBe(true);
 await page.locator('.sn-graphics-card-open').last().click();await page.locator('#graphics-detail-export').click();await expect(page.locator('#graphics-export-scope')).toHaveValue('current');await page.locator('#graphics-export-mode').selectOption('source');
 download=page.waitForEvent('download');await page.locator('#graphics-export-submit').click();await download;expect(bodies[3].graphic_ids).toEqual([assets[0].graphic.id]);
 expect(errors).toEqual([]);await noOverflow(page);
});
test('existing task picker links one task and accepted review can return for changes then become stale',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page),first=await seedAsset(page,project,'shared-one.png','ui/one.png'),second=await seedAsset(page,project,'shared-two.png','ui/two.png');
 const linked=await request(page,project.graphics+'/'+first.graphic.id+'/tasks','POST',{operation_id:op(),task:{title:'Shared game menu review',body:'Check both menu assets',category:'other',assigned_to:null,assign_everyone:true,priority:'normal'}});
 await page.reload();await page.locator('[data-graphic-id="'+second.graphic.id+'"]').click();
 await page.locator('#graphics-new-task').click();await page.locator('#graphics-task-action').selectOption('existing');await page.locator('#graphics-task-search').fill('Shared game menu');
 await expect(page.locator('.sn-graphics-task-choice')).toHaveCount(1);await page.locator('.sn-graphics-task-choice').click();await expect(page.locator('#graphics-task-submit')).toBeEnabled();
 await page.setViewportSize({width:390,height:844});await noOverflow(page);await page.locator('#graphics-task-submit').click();await expect(page.locator('#graphics-tasks-list')).toContainText('Shared game menu review');
 const taskLinks=await request(page,project.graphics+'/'+second.graphic.id+'/tasks');expect(taskLinks.tasks[0].task_id).toBe(linked.link.task_id);expect((await request(page,project.base+'/tasks?limit=20&offset=0&status=all&category=all')).total).toBe(1);
 await page.locator('#graphics-translation-tab').click();await page.locator('#graphics-inline-version-file').setInputFiles(file('shared-pl.png'));await page.locator('#graphics-inline-version-submit').click();await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 await page.locator('#graphics-translation-tab').click();
 await page.locator('#graphics-detail-status').selectOption('in_review');await page.locator('#graphics-review-actions button').filter({hasText:/Accept|Zatwierdź/i}).click();await page.locator('.sn-confirm-dialog button').last().click();await expect(page.locator('#graphics-detail-status')).toHaveValue('approved');await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 await page.locator('#graphics-review-actions button').filter({hasText:/Request changes|Do poprawy/i}).click();await expect(page.locator('#graphics-message')).toContainText(/Explain|opisz/i);
 await page.locator('#graphics-review-reason').fill('Text alignment needs correcting.');await page.locator('#graphics-review-actions button').filter({hasText:/Request changes|Do poprawy/i}).click();await expect(page.locator('#graphics-detail-status')).toHaveValue('todo');await expect(page.locator('#graphics-detail-warning')).toBeVisible();
 const rejected=await request(page,project.graphics+'/'+second.graphic.id+'?locale=pl');expect(rejected.graphic.localization.approved_version_id).toBe(null);
 await sourceHistory(page);await page.locator('#graphics-upload-source').click();await page.locator('#graphics-version-file').setInputFiles(file('shared-new-source.png'));await page.locator('#graphics-version-form button[type="submit"]').click();await expect(page.locator('#graphics-version-dialog')).not.toBeVisible();
 await page.locator('#graphics-back').click();await page.locator('#graphics-status').selectOption('todo');await expect(page.locator('.sn-graphics-card')).toHaveCount(1);await expect(page.locator('.sn-graphics-card')).toContainText('shared-two.png');await expect(page.locator('.sn-graphics-card .sn-graphics-stale')).toBeVisible();await noOverflow(page);expect(errors).toEqual([]);
});

test('graphics detail redesign imports project source language and preserves drafts when navigating between assets',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const project=await setup(page,{sourceLocale:'ja',targetLocale:'pl'});
 await fileMenuAction(page,'import');
 await expect(page.locator('#graphics-import-dialog select')).toHaveCount(0);
 await page.locator('#graphics-import-files').setInputFiles([file('draft-a.png'),file('draft-b.png')]);
 await page.locator('#graphics-import-submit').click();await expect(page.locator('#graphics-import-dialog')).not.toBeVisible();
 const imported=await request(page,project.graphics+'?locale=pl&sort=name');
 expect(imported.total).toBe(2);expect(imported.graphics.every(asset=>asset.source.locale==='ja')).toBe(true);
 await openAdvancedFilters(page);await page.locator('#graphics-sort').selectOption('name');await expect(page.locator('.sn-graphics-card-open').first()).toContainText('draft-a.png');
 await page.locator('.sn-graphics-card-open').first().click();await expect(page.locator('#graphics-detail-name')).toHaveText('draft-a.png');
 await expect(page.locator('#graphics-translation-tab')).toHaveAttribute('aria-selected','true');
 await translationText(page);
 await page.locator('#graphics-target-text').fill('Niezapisany polski tekst');
 await page.locator('#graphics-localization-notes').fill('Keep this local translation draft.');
 await page.locator('#graphics-details-tab').click();await page.locator('#graphics-description').fill('Unsaved image context');
 await page.locator('#graphics-comments-tab').click();await page.locator('#graphics-comment-body').fill('Unsent comment draft');
 await page.locator('#graphics-next').click();await expect(page.locator('#graphics-detail-name')).toHaveText('draft-b.png');
 await expect(page.locator('#graphics-comment-body')).toHaveValue('');
 await page.locator('#graphics-previous').click();await expect(page.locator('#graphics-detail-name')).toHaveText('draft-a.png');
 await expect(page.locator('#graphics-comment-body')).toHaveValue('Unsent comment draft');
 await translationText(page);await expect(page.locator('#graphics-target-text')).toHaveValue('Niezapisany polski tekst');
 await expect(page.locator('#graphics-localization-notes')).toHaveValue('Keep this local translation draft.');
 await page.locator('#graphics-details-tab').click();await expect(page.locator('#graphics-description')).toHaveValue('Unsaved image context');
 const unchanged=await request(page,project.graphics+'/'+imported.graphics[0].id+'?locale=pl');
 expect(unchanged.graphic.description).toBe('');expect(unchanged.graphic.localization?.target_text||'').toBe('');
 expect((await request(page,project.graphics+'/'+imported.graphics[0].id+'/comments')).total).toBe(0);
 expect(errors).toEqual([]);await noOverflow(page);
});

test('graphics detail redesign previous and next cross listing page boundary and preserve query tag status and sort',async({page})=>{
 test.setTimeout(180000);
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const tag=await request(page,project.graphics+'/tags','POST',{operation_id:op(),name:'menu',color:'purple'});
 const kept=[];
 for(let index=0;index<25;index++){
  const asset=await seedAsset(page,project,'kept-'+String(index).padStart(2,'0')+'.png','ui/kept-'+index+'.png');kept.push(asset.graphic);
  await request(page,project.graphics+'/'+asset.graphic.id+'/tags','PATCH',{operation_id:op(),expected_revision:asset.graphic.tag_revision,tag_ids:[tag.tag.id]});
 }
 await seedAsset(page,project,'unrelated.png','ui/unrelated.png');
 await page.reload();await expect(page.locator('#graphics-list')).toHaveAttribute('aria-busy','false');
 await page.locator('#graphics-search').fill('kept-');await page.locator('#graphics-tag').fill('menu');
 await page.locator('#graphics-status').selectOption('not_started');await openAdvancedFilters(page);await page.locator('#graphics-sort').selectOption('name');
 await page.locator('#graphics-apply-filters').click();await expect(page.locator('#graphics-count')).toContainText('25');
 const neighbors=[];page.on('request',request=>{const url=new URL(request.url());if(url.pathname.endsWith('/neighbors'))neighbors.push(Object.fromEntries(url.searchParams));});
 await expect(page.locator('.sn-graphics-card')).toHaveCount(24);await page.locator('.sn-graphics-card-open').last().click();
 await expect(page.locator('#graphics-detail-name')).toHaveText('kept-23.png');await expect(page.locator('#graphics-position')).toContainText(/24\s*\/\s*25/);
 await page.locator('#graphics-next').click();await expect(page.locator('#graphics-detail-name')).toHaveText('kept-24.png');
 await expect(page.locator('#graphics-next')).toBeDisabled();await expect(page.locator('#graphics-position')).toContainText(/25\s*\/\s*25/);
 await page.locator('#graphics-previous').click();await expect(page.locator('#graphics-detail-name')).toHaveText('kept-23.png');
 await expect(page.locator('#graphics-position')).toContainText(/24\s*\/\s*25/);
 await page.locator('#graphics-back').click();
 await expect(page.locator('#graphics-search')).toHaveValue('kept-');await expect(page.locator('#graphics-tag')).toHaveValue('menu');
 await expect(page.locator('#graphics-status')).toHaveValue('not_started');await expect(page.locator('#graphics-sort')).toHaveValue('name');
 await expect(page.locator('#graphics-count')).toContainText('25');
 expect(neighbors.length).toBeGreaterThanOrEqual(3);expect(neighbors.every(query=>query.q==='kept-'&&query.tag_id===tag.tag.id&&query.status==='not_started'&&query.sort==='name'&&query.locale==='pl')).toBe(true);
 expect(errors).toEqual([]);await noOverflow(page);
});

for(const viewport of [{width:1280,height:720},{width:1440,height:900}])test('graphics detail redesign inline version thumbnails and fullscreen fit desktop '+viewport.width+'x'+viewport.height,async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await page.setViewportSize(viewport);
 const project=await setup(page,{sourceLocale:'ja',targetLocale:'pl'});await upload(page,'desktop-detail.png');
 await expect(page.locator('#graphics-inline-version-form')).toBeVisible();
 await expect(page.locator('#graphics-inline-version-locale')).toHaveCount(0);
 await expect(page.locator('#graphics-inline-version-form select')).toHaveCount(0);
 await page.locator('#graphics-inline-version-file').setInputFiles(file('desktop-detail-pl.png'));
 await page.locator('#graphics-inline-version-submit').click();await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 await expect(page.locator('.sn-graphics-version-thumb')).toHaveCount(2);
 const asset=(await request(page,project.graphics+'?locale=pl')).graphics[0];
 const versions=(await request(page,project.graphics+'/'+asset.id+'/versions')).versions;
 const edited=versions.find(version=>version.kind==='localized');expect(edited.locale).toBe('pl');expect(edited.source_version_id).toBe(asset.source.id);
 await page.locator('#graphics-comparison-tab').click();await expect(page.locator('#graphics-comparison-pane')).toBeVisible();await page.locator('[data-graphics-preview="compare"]').click();
 for(const kind of ['source','version']){
  await page.locator('[data-graphics-fullscreen="'+kind+'"]').click();await expect(page.locator('#graphics-fullscreen-dialog')).toBeVisible();
  await expect(page.locator('#graphics-fullscreen-image')).toHaveJSProperty('complete',true);
  await expect.poll(()=>page.locator('#graphics-fullscreen-image').evaluate(image=>image.naturalWidth)).toBeGreaterThan(0);
  await expect(page.locator('#graphics-fullscreen-image')).toHaveAttribute('src',new RegExp('/versions/'+(kind==='source'?asset.source.id:edited.id)+'/preview'));
  await page.locator('#graphics-fullscreen-controls [data-image-action="in"]').click();await expect(page.locator('#graphics-fullscreen-viewport')).toHaveClass(/is-zoomed/);
  await page.locator('#graphics-fullscreen-controls [data-image-action="fit"]').click();await expect(page.locator('#graphics-fullscreen-viewport')).not.toHaveClass(/is-zoomed/);
  await noOverflow(page);await page.keyboard.press('Escape');await expect(page.locator('#graphics-fullscreen-dialog')).not.toBeVisible();
 }
 await page.locator('#graphics-version-controls [data-image-action="in"]').click();
 const imageBox=await page.locator('#graphics-version-image').boundingBox();expect(imageBox).not.toBeNull();
 await page.mouse.move(imageBox.x+imageBox.width/2,imageBox.y+imageBox.height/2);await page.mouse.down();
 await page.mouse.move(imageBox.x+imageBox.width/2+24,imageBox.y+imageBox.height/2+18,{steps:4});await page.mouse.up();
 await expect(page.locator('#graphics-fullscreen-dialog')).not.toBeVisible();
 await page.locator('#graphics-version-controls [data-image-action="fit"]').click();
 await page.locator('#graphics-version-image').click();await expect(page.locator('#graphics-fullscreen-dialog')).toBeVisible();
 await page.locator('#graphics-fullscreen-close').click();await expect(page.locator('#graphics-fullscreen-dialog')).not.toBeVisible();
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await noOverflow(page);await graphicsViewportFit(page);await page.screenshot({path:path.join(__dirname,'../.artifacts/graphics-detail-'+viewport.width+'-'+theme+'.png'),fullPage:false});}
 expect(errors).toEqual([]);
});

for(const viewport of [{width:1280,height:720},{width:1366,height:768},{width:1440,height:900},{width:1672,height:941}])test('graphics desktop viewport keeps preview and both version thumbnails visible '+viewport.width+'x'+viewport.height,async({page})=>{
 await page.setViewportSize(viewport);const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const original=await seedAsset(page,project,'viewport-fixture.png','ui/viewport-fixture.png');
 await page.evaluate(async({path,operation,graphic,bytes})=>{
  const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','pl');form.set('source_version_id',graphic.current_source_version_id);
  form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'viewport-fixture-pl.png',{type:'image/png'}));await scriptNekoApi.request(path,{method:'POST',body:form});
 },{path:project.graphics+'/'+original.graphic.id+'/versions',operation:op(),graphic:original.graphic,bytes:png.toString('base64')});
 await page.goto(origin+project.url.replace('#tab=graphics','#tab=graphics&graphic='+original.graphic.id));
 await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);await expect.poll(()=>page.locator('#graphics-version-image').evaluate(image=>image.naturalWidth)).toBeGreaterThan(0);
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await graphicsViewportFit(page);await noOverflow(page);
  const artifact='graphics-viewport-'+viewport.width+'x'+viewport.height+'-'+theme;
  await page.screenshot({path:path.join(__dirname,'../.artifacts/'+artifact+'.png'),fullPage:false});
 }
 expect(errors).toEqual([]);
});

for(const width of [390,320])test('graphics detail redesign responsive tabs inline upload and fullscreen fit mobile '+width,async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await page.setViewportSize({width,height:844});
 const project=await setup(page,{sourceLocale:'ja',targetLocale:'pl'});await upload(page,'mobile-detail.png');
 await page.locator('#graphics-inline-version-file').setInputFiles(file('mobile-detail-pl.png'));
 await page.locator('#graphics-inline-version-submit').click();await expect(page.locator('.sn-graphics-version-thumb')).toHaveCount(2);
 const versions=(await request(page,project.graphics+'/'+(await request(page,project.graphics)).graphics[0].id+'/versions')).versions;
 expect(versions.find(version=>version.kind==='localized').locale).toBe('pl');
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  for(const tab of ['translation','comparison','comments','details']){
   await page.locator('#graphics-'+tab+'-tab').click();await expect(page.locator('#graphics-'+tab+'-pane')).toBeVisible();await noOverflow(page);
  }
  await page.locator('#graphics-comparison-tab').click();
  await page.locator('[data-graphics-fullscreen="version"]').click();await expect(page.locator('#graphics-fullscreen-dialog')).toBeVisible();
  await page.locator('#graphics-fullscreen-controls [data-image-action="in"]').click();await expect(page.locator('#graphics-fullscreen-viewport')).toHaveClass(/is-zoomed/);
  await noOverflow(page);await page.keyboard.press('Escape');await expect(page.locator('#graphics-fullscreen-dialog')).not.toBeVisible();
  await page.screenshot({path:path.join(__dirname,'../.artifacts/graphics-detail-mobile-'+width+'-'+theme+'.png'),fullPage:true});
 }
 expect(errors).toEqual([]);
});

function deferred(){let resolve;const promise=new Promise(done=>resolve=done);return {promise,resolve};}
async function navigationFixture(page){
 await page.setViewportSize({width:1440,height:900});const project=await setup(page);
 const first=(await seedAsset(page,project,'alpha-landscape.png','ui/alpha.png')).graphic;
 const middle=(await seedAsset(page,project,'bravo-portrait.png','ui/bravo.png','en',portraitPng)).graphic;
 const last=(await seedAsset(page,project,'charlie-landscape.png','ui/charlie.png')).graphic;
 return {...project,first,middle,last};
}
async function openFixtureGraphic(page,project,graphic){
 await page.goto(origin+project.url.replace('#tab=graphics','#tab=graphics&graphic='+graphic.id));
 await expect(page.locator('#graphics-detail-name')).toHaveText(graphic.name);
 await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 await expect.poll(()=>page.locator('#graphics-version-image').evaluate(image=>image.naturalWidth)).toBeGreaterThan(0);
}
async function previewFrames(page,count=8){return page.evaluate(async count=>{
 const metrics=selector=>{const rect=document.querySelector(selector).getBoundingClientRect();return {top:rect.top,left:rect.left,width:rect.width,height:rect.height,bottom:rect.bottom};};
 const frames=[];for(let index=0;index<count;index++){await new Promise(requestAnimationFrame);frames.push({preview:metrics('.sn-graphics-preview'),canvas:metrics('#graphics-version-viewport'),gallery:metrics('.sn-graphics-version-gallery')});}return frames;
},count);}

test('local image editor is wired to the selected graphic and remote availability cannot launch a native program',async({page})=>{
 const errors=[],commands=[];page.on('pageerror',error=>errors.push(error.message));
 const project=await navigationFixture(page);await openFixtureGraphic(page,project,project.first);
 await page.route('**/graphics/local-editor**',route=>{
  const request=route.request();commands.push(request.method());
  return request.method()==='GET'?route.fulfill({json:{success:true,available:false,program:null}}):route.abort();
 });
 await expect(page.locator('#graphics-local-editor')).toBeVisible();await page.locator('#graphics-local-editor').click();
 const editor=page.locator('#graphics-local-editor-dialog');await expect(editor).toBeVisible();
 await expect(page.locator('#graphics-local-editor-status')).toHaveAttribute('data-i18n','graphics.localEditor.localOnly');
 await expect(page.locator('#graphics-local-editor-open')).toBeDisabled();await expect(page.locator('#graphics-local-editor-choose')).toBeDisabled();
 await page.locator('#graphics-local-editor-close').click();await expect(editor).not.toBeVisible();
 expect(commands).toEqual(['GET']);expect(errors).toEqual([]);await noOverflow(page);
});
function stablePreview(frames,baseline,label){for(const frame of frames)for(const section of ['preview','canvas','gallery'])for(const coordinate of ['top','left','width','height','bottom'])expect(Math.abs(frame[section][coordinate]-baseline[section][coordinate]),label+' '+section+'.'+coordinate).toBeLessThanOrEqual(1);}

test('graphics navigation regression arrows work with viewport and navigation button focus and leave hidden dialogues unchanged',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await navigationFixture(page);await openFixtureGraphic(page,project,project.middle);
 const hiddenTranslation=await page.locator('#tgt-ta').inputValue();
 await page.locator('#graphics-version-viewport').focus();await page.keyboard.press('ArrowRight');await expect(page.locator('#graphics-detail-name')).toHaveText(project.first.name);
 await page.locator('#graphics-version-viewport').focus();await page.keyboard.press('ArrowLeft');await expect(page.locator('#graphics-detail-name')).toHaveText(project.middle.name);
 await page.locator('#graphics-previous').focus();await page.keyboard.press('ArrowLeft');await expect(page.locator('#graphics-detail-name')).toHaveText(project.last.name);
 await page.locator('#graphics-next').focus();await page.keyboard.press('ArrowRight');await expect(page.locator('#graphics-detail-name')).toHaveText(project.middle.name);
 await expect(page.locator('#tgt-ta')).toHaveValue(hiddenTranslation);expect(errors).toEqual([]);
});

test('graphics navigation regression arrows never select an asset from input textarea dialog or tablist',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await navigationFixture(page);await openFixtureGraphic(page,project,project.middle);
 const navigations=[];page.on('request',request=>{const pathname=new URL(request.url()).pathname;if(request.method()==='GET'&&[project.first.id,project.last.id].some(id=>pathname===project.graphics+'/'+id))navigations.push(pathname);});
 await page.locator('#graphics-comments-tab').focus();await page.keyboard.press('ArrowRight');await expect(page.locator('#graphics-details-tab')).toHaveAttribute('aria-selected','true');
 for(const selector of ['#graphics-name','#graphics-description','#graphics-detail-assignee']){await page.locator(selector).focus();await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowLeft');}
 await page.locator('#graphics-translation-tab').click();await page.locator('#graphics-new-task').click();await expect(page.locator('#graphics-task-dialog')).toBeVisible();
 await page.locator('#graphics-task-dialog header [data-graphics-dialog-close]').focus();await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowLeft');
 await expect(page.locator('#graphics-task-dialog')).toBeVisible();await page.locator('#graphics-task-dialog header [data-graphics-dialog-close]').click();
 await previewFrames(page,2);await expect(page.locator('#graphics-detail-name')).toHaveText(project.middle.name);await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 expect(navigations).toEqual([]);expect(errors).toEqual([]);
});

test('graphics navigation regression delayed landscape to portrait reads and image decode keep preview geometry stable',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await navigationFixture(page);await openFixtureGraphic(page,project,project.first);
 const baseline=(await previewFrames(page)).at(-1),jsonGate=deferred(),imageGate=deferred(),jsonHits=[],imageHits=[];
 const prefix=project.graphics+'/'+project.middle.id;
 await page.route('**'+prefix+'**',async route=>{
  const pathname=new URL(route.request().url()).pathname;
  if([prefix,prefix+'/versions',prefix+'/neighbors'].includes(pathname)){jsonHits.push(pathname);await jsonGate.promise;}
  else if(pathname.startsWith(prefix+'/versions/')&&pathname.endsWith('/preview')){imageHits.push(pathname);await imageGate.promise;}
  else return route.fallback();
  const response=await route.fetch();await route.fulfill({response});
 });
 try{
  await page.locator('#graphics-previous').click();await expect.poll(()=>jsonHits.length).toBeGreaterThanOrEqual(3);
  await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','true');await expect(page.locator('#graphics-detail-name')).toHaveText(project.first.name);
  await expect(page.locator('#graphics-name')).toBeDisabled();stablePreview(await previewFrames(page),baseline,'metadata pending');
  jsonGate.resolve();await expect(page.locator('#graphics-detail-name')).toHaveText(project.middle.name);await expect.poll(()=>imageHits.length).toBeGreaterThan(0);
  stablePreview(await previewFrames(page),baseline,'portrait image pending');
  imageGate.resolve();await expect.poll(()=>page.locator('#graphics-version-image').evaluate(image=>({width:image.naturalWidth,height:image.naturalHeight}))).toEqual({width:32,height:96});
  stablePreview(await previewFrames(page),baseline,'portrait decoded');
  await page.locator('#graphics-next').click();await expect(page.locator('#graphics-detail-name')).toHaveText(project.first.name);
  await expect.poll(()=>page.locator('#graphics-version-image').evaluate(image=>({width:image.naturalWidth,height:image.naturalHeight}))).toEqual({width:64,height:32});
  stablePreview(await previewFrames(page),baseline,'landscape restored');expect(errors).toEqual([]);
 }finally{jsonGate.resolve();imageGate.resolve();}
});

test('graphics navigation regression rapid browser back and forward rejects delayed responses for another asset',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await navigationFixture(page);await openFixtureGraphic(page,project,project.first);
 await page.locator('#graphics-previous').click();await expect(page.locator('#graphics-detail-name')).toHaveText(project.middle.name);
 await page.locator('#graphics-next').click();await expect(page.locator('#graphics-detail-name')).toHaveText(project.first.name);
 const gate=deferred(),hits=[],finished=[];const prefix=project.graphics+'/'+project.middle.id;
 await page.route('**'+prefix+'?**',async route=>{
  if(new URL(route.request().url()).pathname!==prefix)return route.fallback();
  const done=deferred();finished.push(done.promise);hits.push(route.request().url());
  try{await gate.promise;const response=await route.fetch();await route.fulfill({response});}finally{done.resolve();}
 });
 try{
  await page.goBack();await expect.poll(()=>hits.length).toBeGreaterThan(0);await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','true');
  await page.goForward();await expect(page).toHaveURL(new RegExp('graphic='+project.first.id));
  await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
  gate.resolve();await Promise.all(finished);await previewFrames(page);
  await expect(page.locator('#graphics-detail-name')).toHaveText(project.first.name);await expect(page).toHaveURL(new RegExp('graphic='+project.first.id));
  await expect(page.locator('#graphics-version-image')).toHaveAttribute('src',new RegExp('/'+project.first.id+'/versions/'+project.first.source.id+'/preview'));
  await page.locator('#graphics-previous').click();await expect(page.locator('#graphics-detail-name')).toHaveText(project.middle.name);
  expect(errors).toEqual([]);
 }finally{gate.resolve();}
});

for(const viewport of [{width:1440,height:900},{width:390,height:844},{width:320,height:844}])test('graphics gallery redesign viewport smoke has five assets import tile quick statuses and no language field '+viewport.width,async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await page.setViewportSize(viewport);const project=await setup(page);
 const imageFixtures=JSON.parse(execFileSync(path.join(__dirname,process.platform==='win32'?'../.venv/Scripts/python.exe':'../.venv/bin/python'),['-c',"from PIL import Image\nfrom io import BytesIO\nimport base64,json\nfixtures=[]\nfor dimensions in [(960,540),(540,960)]:\n data=BytesIO()\n Image.new('RGBA',dimensions,(164,139,235,255)).save(data,format='PNG')\n fixtures.append(base64.b64encode(data.getvalue()).decode())\nprint(json.dumps(fixtures))"],{encoding:'utf8'})).map(bytes=>Buffer.from(bytes,'base64'));
 const assets=[];for(let index=0;index<5;index++)assets.push((await seedAsset(page,project,'gallery-'+index+'.png','ui/gallery-'+index+'.png','en',imageFixtures[index===1?1:0])).graphic);
 await page.evaluate(async({path,operation,graphic,bytes})=>{
  const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','pl');form.set('source_version_id',graphic.current_source_version_id);
  form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'gallery-pl.png',{type:'image/png'}));await scriptNekoApi.request(path,{method:'POST',body:form});
 },{path:project.graphics+'/'+assets[0].id+'/versions',operation:op(),graphic:assets[0],bytes:imageFixtures[0].toString('base64')});
 await page.reload();await expect(page.locator('.sn-graphics-card')).toHaveCount(5);await page.evaluate(()=>I18N.setLang('pl'));await expect(page.locator('#graphics-list [data-graphics-import-trigger]')).toHaveCount(1);await expect(page.locator('#graphics-list [data-graphics-import-trigger] strong')).toHaveText('Dodaj grafikę');await expect(page.locator('#graphics-locale')).toHaveCount(0);
 await expect(page.locator('.sn-graphics-heading')).toHaveCount(0);
 const menu=page.locator('.sn-graphics-view-controls > #graphics-file-menu'),summary=menu.locator('summary');
 await expect(summary).toBeVisible();await expect(summary).toHaveText('Pliki');
 const menuBox=await summary.boundingBox();expect(menuBox.height).toBeLessThanOrEqual(44);expect(menuBox.width).toBeLessThan(150);
 await summary.click();await expect(menu).toHaveAttribute('open','');await expect(page.locator('#graphics-import')).toBeVisible();await expect(page.locator('#graphics-export')).toBeVisible();
 await summary.press('Escape');await expect(menu).not.toHaveAttribute('open');await expect(summary).toBeFocused();
 await summary.click();await page.locator('#graphics-search').click();await expect(menu).not.toHaveAttribute('open');
 await summary.click();await fileMenuAction(page,'import');await expect(page.locator('#graphics-import-dialog')).toBeVisible();await page.locator('#graphics-import-dialog header [data-graphics-dialog-close]').click();
 await openAdvancedFilters(page);await page.locator('[data-graphics-status="in_progress"]').click();await expect(page.locator('#graphics-status')).toHaveValue('in_progress');await expect(page.locator('[data-graphics-status="in_progress"]')).toHaveAttribute('aria-pressed','true');await expect(page.locator('.sn-graphics-card')).toHaveCount(1);
 await openAdvancedFilters(page);await page.locator('#graphics-clear-filters').click();await expect(page.locator('#graphics-status')).toHaveValue('all');await expect(page.locator('[data-graphics-status="all"]')).toHaveAttribute('aria-pressed','true');await expect(page.locator('.sn-graphics-card')).toHaveCount(5);
 await page.locator('#graphics-list [data-graphics-import-trigger]').click();await expect(page.locator('#graphics-import-dialog')).toBeVisible();await page.locator('#graphics-import-dialog header [data-graphics-dialog-close]').click();
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await noOverflow(page);
  const columns=await page.locator('#graphics-list').evaluate(element=>getComputedStyle(element).gridTemplateColumns.split(' ').length);expect(columns).toBe(viewport.width>900?3:1);
  for(const thumbnail of await page.locator('.sn-graphics-thumb img').all()){
   await thumbnail.scrollIntoViewIfNeeded();await expect.poll(()=>thumbnail.evaluate(image=>image.complete&&image.naturalWidth>0)).toBe(true);
   const containment=await thumbnail.evaluate(image=>{const box=image.getBoundingClientRect(),frame=image.closest('.sn-graphics-thumb').getBoundingClientRect();return {image:{top:box.top,left:box.left,right:box.right,bottom:box.bottom,width:box.width,height:box.height},frame:{top:frame.top,left:frame.left,right:frame.right,bottom:frame.bottom,width:frame.width,height:frame.height}};});
   expect(containment.image.width).toBeLessThanOrEqual(containment.frame.width+1);expect(containment.image.height).toBeLessThanOrEqual(containment.frame.height+1);
   expect(containment.image.top).toBeGreaterThanOrEqual(containment.frame.top-1);expect(containment.image.left).toBeGreaterThanOrEqual(containment.frame.left-1);expect(containment.image.right).toBeLessThanOrEqual(containment.frame.right+1);expect(containment.image.bottom).toBeLessThanOrEqual(containment.frame.bottom+1);
  }
  await page.evaluate(()=>{window.scrollTo(0,0);for(let current=document.getElementById('graphics-list-view');current;current=current.parentElement)current.scrollTop=0;});
  await page.screenshot({path:path.join(__dirname,'../.artifacts/graphics-gallery-'+viewport.width+'-'+theme+'.png'),fullPage:false});
 }
 expect(errors).toEqual([]);
});

test('graphics navigation regression failed foreign locale selection preserves selected image language and draft',async({page})=>{
 await page.setViewportSize({width:1440,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const original=(await seedAsset(page,project,'foreign-locale.png','ui/foreign.png')).graphic;
 const foreign=await page.evaluate(async({path,operation,graphic,bytes})=>{
  const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','de');form.set('source_version_id',graphic.current_source_version_id);
  form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'foreign-de.png',{type:'image/png'}));return scriptNekoApi.request(path,{method:'POST',body:form});
 },{path:project.graphics+'/'+original.id+'/versions',operation:op(),graphic:original,bytes:png.toString('base64')});
 await openFixtureGraphic(page,project,original);await translationText(page);await page.locator('#graphics-target-text').fill('Keep this unsaved Polish draft');
 const selectedImage=await page.locator('#graphics-version-image').getAttribute('src'),failurePattern='**'+project.graphics+'/'+original.id+'?locale=de';let failedReads=0;
 await page.route(failurePattern,async route=>{failedReads++;await route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({error:'Synthetic locale read failure',code:'unavailable'})});});
 await page.locator('#graphics-version-select').selectOption(foreign.version.id);await expect.poll(()=>failedReads).toBe(1);await expect(page.locator('#graphics-version-select')).toBeEnabled();
 await expect(page.locator('#graphics-version-select')).toHaveValue(original.source.id);await expect(page.locator('#graphics-version-image')).toHaveAttribute('src',selectedImage);await expect(page.locator('#graphics-target-text')).toHaveValue('Keep this unsaved Polish draft');
 await page.locator('#graphics-detail-export').click();await expect(page.locator('#graphics-export-locale')).toHaveValue('pl');await page.locator('#graphics-export-dialog header [data-graphics-dialog-close]').click();
 await page.unroute(failurePattern);await page.locator('#graphics-version-select').selectOption(foreign.version.id);await expect(page.locator('#graphics-version-select')).toHaveValue(foreign.version.id);
 await expect(page.locator('#graphics-version-image')).toHaveAttribute('src',new RegExp('/versions/'+foreign.version.id+'/preview'));await expect(page.locator('#graphics-localization-title')).toContainText('de');
 const listing=page.waitForRequest(request=>new URL(request.url()).pathname===project.graphics&&request.method()==='GET');await page.locator('#graphics-back').click();expect(new URL((await listing).url()).searchParams.get('locale')).toBe('pl');
 expect(errors).toEqual([]);
});

test('graphics navigation regression refresh events during pending selection coalesce after committing the chosen asset',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await navigationFixture(page);await openFixtureGraphic(page,project,project.first);
 const gate=deferred(),reads=[];let holdFirst=true;
 await page.route('**'+project.graphics+'/*?**',async route=>{
  const pathname=new URL(route.request().url()).pathname;
  if(![project.first.id,project.middle.id,project.last.id].some(id=>pathname===project.graphics+'/'+id))return route.fallback();
  reads.push(pathname);
  if(pathname===project.graphics+'/'+project.middle.id&&holdFirst){holdFirst=false;await gate.promise;}
  const response=await route.fetch();await route.fulfill({response});
 });
 try{
  await page.locator('#graphics-previous').click();await expect.poll(()=>reads.filter(path=>path.endsWith('/'+project.middle.id)).length).toBe(1);
  await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','true');
  await page.evaluate(({projectId,graphicId})=>{for(let index=0;index<3;index++)window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id:projectId,graphic_id:graphicId}}));},{projectId:project.project_id,graphicId:project.first.id});
  await previewFrames(page);expect(reads).toEqual([project.graphics+'/'+project.middle.id]);await expect(page.locator('#graphics-detail-name')).toHaveText(project.first.name);
  gate.resolve();await expect.poll(()=>reads.filter(path=>path.endsWith('/'+project.middle.id)).length).toBe(2);await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
  await expect(page.locator('#graphics-detail-name')).toHaveText(project.middle.name);await expect(page).toHaveURL(new RegExp('graphic='+project.middle.id));
  await previewFrames(page);expect(reads).toEqual([project.graphics+'/'+project.middle.id,project.graphics+'/'+project.middle.id]);expect(errors).toEqual([]);
 }finally{gate.resolve();}
});

async function scrollbarWatch(page,action,phase){return page.evaluate(({action,phase})=>{
 if(action==='phase'){window.__graphicsScrollbarWatch.phase=phase;return;}
 if(action==='stop'){const state=window.__graphicsScrollbarWatch;state.running=false;cancelAnimationFrame(state.frame);return state.samples;}
 const workspace=document.getElementById('graphics-workspace-content'),elements=new Set();
 for(const start of [workspace,document.querySelector('.sn-graphics-preview'),document.getElementById('graphics-version-viewport')])for(let current=start;current;current=current.parentElement)elements.add(current);
 const rect=element=>{const box=element.getBoundingClientRect();return {top:box.top,left:box.left,width:box.width,height:box.height};};
 const state={running:true,phase:'baseline',samples:[],frame:0};window.__graphicsScrollbarWatch=state;
 const capture=()=>{
  const scrolling=document.scrollingElement,message=document.getElementById('graphics-message');
  state.samples.push({phase:state.phase,time:performance.now(),document:{clientHeight:scrolling.clientHeight,scrollHeight:scrolling.scrollHeight,clientWidth:scrolling.clientWidth,scrollWidth:scrolling.scrollWidth},workspace:rect(workspace),preview:rect(document.querySelector('.sn-graphics-preview')),ancestors:Array.from(elements,(element,index)=>({key:index+':'+element.tagName+'#'+element.id,clientHeight:element.clientHeight,scrollHeight:element.scrollHeight,clientWidth:element.clientWidth,scrollWidth:element.scrollWidth,...rect(element)})),message:{text:message.textContent,height:message.getBoundingClientRect().height,position:getComputedStyle(message).position}});
  if(state.running&&state.samples.length<1500)state.frame=requestAnimationFrame(capture);
 };
 capture();return state.samples[0];
},{action,phase});}
function noTransientScrollbar(samples,baseline){
 expect(baseline.document.scrollHeight).toBeLessThanOrEqual(baseline.document.clientHeight+1);
 for(const sample of samples){
  expect(sample.document.scrollHeight,sample.phase+' document vertical overflow').toBeLessThanOrEqual(sample.document.clientHeight+1);
  expect(sample.document.scrollWidth,sample.phase+' document horizontal overflow').toBeLessThanOrEqual(sample.document.clientWidth+1);
  expect(Math.abs(sample.document.clientWidth-baseline.document.clientWidth),sample.phase+' document width changed').toBeLessThanOrEqual(1);
  for(const name of ['workspace','preview'])expect(Math.abs(sample[name].width-baseline[name].width),sample.phase+' '+name+' width changed').toBeLessThanOrEqual(1);
  for(const ancestor of sample.ancestors){
   const previous=baseline.ancestors.find(value=>value.key===ancestor.key);expect(previous).toBeTruthy();
   expect(Math.abs(ancestor.clientWidth-previous.clientWidth),sample.phase+' '+ancestor.key+' client width changed').toBeLessThanOrEqual(1);
   if(previous.clientHeight>0&&previous.scrollHeight<=previous.clientHeight+1)expect(ancestor.scrollHeight,sample.phase+' '+ancestor.key+' acquired vertical overflow').toBeLessThanOrEqual(ancestor.clientHeight+1);
  }
 }
}

test.describe('graphics loading scrollbar regression',()=>{
 for(const viewport of [{width:1366,height:768},{width:1440,height:900}])test('graphics loading arrows and version changes never add a scrollbar or narrow the page '+viewport.width+'x'+viewport.height,async({page})=>{
  await page.setViewportSize(viewport);const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
  const first=(await seedAsset(page,project,'scroll-landscape.png','ui/scroll-landscape.png')).graphic;
  const firstVersion=await page.evaluate(async({path,operation,graphic,bytes})=>{
   const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','pl');form.set('source_version_id',graphic.current_source_version_id);form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'scroll-pl.png',{type:'image/png'}));return scriptNekoApi.request(path,{method:'POST',body:form});
  },{path:project.graphics+'/'+first.id+'/versions',operation:op(),graphic:first,bytes:png.toString('base64')});
  const second=(await seedAsset(page,project,'scroll-portrait.png','ui/scroll-portrait.png','en',portraitPng)).graphic;
  await page.evaluate(async({path,operation,graphic,bytes})=>{
   const form=new FormData();form.set('operation_id',operation);form.set('expected_revision',String(graphic.revision));form.set('kind','localized');form.set('locale','pl');form.set('source_version_id',graphic.current_source_version_id);form.set('file',new File([Uint8Array.from(atob(bytes),character=>character.charCodeAt(0))],'portrait-pl.png',{type:'image/png'}));return scriptNekoApi.request(path,{method:'POST',body:form});
  },{path:project.graphics+'/'+second.id+'/versions',operation:op(),graphic:second,bytes:portraitPng.toString('base64')});
  for(const body of ['First discussion about this asset.','Second review comment about this asset.'])await request(page,project.graphics+'/'+second.id+'/comments','POST',{operation_id:op(),body,version_id:null});
  await openFixtureGraphic(page,project,first);await page.evaluate(()=>{window.scrollTo(0,0);for(let current=document.getElementById('graphics-workspace-content');current;current=current.parentElement)current.scrollTop=0;});await previewFrames(page);
  const baseline=await scrollbarWatch(page,'start'),gate=deferred(),prefix=project.graphics+'/'+second.id;let held=false,samples;
  await page.route('**'+prefix+'?**',async route=>{if(new URL(route.request().url()).pathname!==prefix)return route.fallback();held=true;await gate.promise;const response=await route.fetch();await route.fulfill({response});});
  try{
   await scrollbarWatch(page,'phase','ArrowLeft pending');await page.locator('#graphics-version-viewport').focus();await page.keyboard.press('ArrowLeft');await expect.poll(()=>held).toBe(true);await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','true');await previewFrames(page,12);
   await page.screenshot({path:path.join(__dirname,'../.artifacts/graphics-scrollbar-'+viewport.width+'x'+viewport.height+'-pending.png'),fullPage:false});
   await scrollbarWatch(page,'phase','ArrowLeft commit');gate.resolve();await expect(page.locator('#graphics-detail-name')).toHaveText(second.name);await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');await expect.poll(()=>page.locator('#graphics-version-image').evaluate(image=>image.naturalHeight)).toBe(96);await previewFrames(page,12);
   await scrollbarWatch(page,'phase','ArrowRight commit');await page.locator('#graphics-version-viewport').focus();await page.keyboard.press('ArrowRight');await expect(page.locator('#graphics-detail-name')).toHaveText(first.name);await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');await previewFrames(page,12);
   await scrollbarWatch(page,'phase','original version');await page.locator('#graphics-version-select').selectOption(first.source.id);await previewFrames(page,12);
   await scrollbarWatch(page,'phase','localized version');await page.locator('#graphics-version-select').selectOption(firstVersion.version.id);await previewFrames(page,12);
  }finally{gate.resolve();samples=await scrollbarWatch(page,'stop');await fs.writeFile(path.join(__dirname,'../.artifacts/graphics-scrollbar-'+viewport.width+'x'+viewport.height+'.json'),JSON.stringify({viewport,baseline,samples},null,2));}
  noTransientScrollbar(samples,baseline);expect(errors).toEqual([]);
 });
});

test('double clicking Load more comments requests the pending page once and preserves every comment in order',async({page})=>{
 const project=await setup(page),asset=(await seedAsset(page,project,'pages.png','ui/pages.png')).graphic;
 const endpoint=project.graphics+'/'+asset.id+'/comments';
 await request(page,endpoint,'POST',{operation_id:op(),version_id:null,body:'Page fixture'});
 const first=await request(page,endpoint+'?limit=30&offset=0');
 const comments=Array.from({length:65},(_,n)=>({...first.comments[0],id:op(),body:'Comment '+(n+1)}));
 const offsets=[],gate=deferred();
 await page.route('**'+endpoint+'?**',async route=>{
  const params=new URL(route.request().url()).searchParams;
  const offset=Number(params.get('offset')),limit=Number(params.get('limit'));
  if(limit===30&&offset>0)offsets.push(offset);
  if(offset===30)await gate.promise;
  await route.fulfill({json:{...first,limit,offset,total:comments.length,comments:comments.slice(offset,offset+limit)}});
 });
 await openFixtureGraphic(page,project,asset);await page.locator('#graphics-comments-tab').click();
 const rows=page.locator('#graphics-comments-list [data-comment-id]'),more=page.locator('#graphics-comments-more');
 await expect(rows).toHaveCount(30);
 try{
  await more.evaluate(button=>{button.click();button.click();});
  await expect.poll(()=>offsets.length).toBeGreaterThan(0);
 }finally{gate.resolve();}
 await expect(rows).toHaveCount(60);await more.click();await expect(rows).toHaveCount(65);
 await expect(more).toBeHidden();expect(offsets).toEqual([30,60]);
 expect(await rows.evaluateAll(items=>items.map(item=>item.dataset.commentId))).toEqual(comments.map(comment=>comment.id));
});

test('graphics compact uploader leaves readable latest comments and still uploads and selects versions across desktop and mobile',async({page})=>{
 test.setTimeout(90000);
 await page.setViewportSize({width:1440,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const project=await setup(page);
 const asset=(await seedAsset(page,project,'compact-upload.png','ui/compact-upload.png')).graphic;
 for(let index=1;index<=35;index++)await request(page,project.graphics+'/'+asset.id+'/comments','POST',{operation_id:op(),version_id:null,body:'Preview note '+String(index).padStart(2,'0')+' · Check the localized wording and text alignment in the game interface.'});
 await openFixtureGraphic(page,project,asset);
 await expect(page.locator('#graphics-translation-pane #graphics-localization-form')).toHaveCount(0);await expect(page.locator('#graphics-inline-version-locale, #graphics-inline-version-status, .sn-graphics-upload-summary, .sn-graphics-translation-footer, .sn-graphics-localization-disclosure')).toHaveCount(0);
 await expect(page.locator('.sn-graphics-quick-actions #graphics-review-actions')).toHaveCount(1);await expect(page.locator('.sn-graphics-work-panel #graphics-review-actions')).toHaveCount(0);
 await page.locator('#graphics-inline-version-file').setInputFiles(file('compact-upload-pl.png'));await page.locator('#graphics-inline-version-submit').click();await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 await expect(page.locator('#graphics-review-actions button').filter({hasText:/Submit for review|Zgłoś do sprawdzenia/i})).toHaveCount(0);
 const localizedId=await page.locator('#graphics-version-select').inputValue();expect(localizedId).not.toBe(asset.source.id);
 const versions=(await request(page,project.graphics+'/'+asset.id+'/versions')).versions;expect(versions.find(version=>version.id===localizedId).locale).toBe('pl');
 await expect(page.locator('#graphics-latest-comments .sn-graphics-latest-comment')).toHaveCount(8);
 await expect(page.locator('#graphics-latest-comments .sn-graphics-latest-comment-text').first()).toContainText('Preview note 35');await expect(page.locator('#graphics-latest-comments .sn-graphics-latest-comment-text').last()).toContainText('Preview note 28');
 // Normalize only measured edge differences; raw DOM rectangles stay in every artifact.
 // Firefox can report a shared edge with a 1.5e-5 CSSpx subtraction error.
 // A real 0.001 CSSpx containment/gap violation still fails its original threshold.
 const pixelDelta=value=>Math.round(value*1000)/1000;
 async function metrics(){return page.evaluate(async()=>{
  await document.fonts.ready;await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  const box=selector=>{const value=document.querySelector(selector).getBoundingClientRect();return {top:value.top,bottom:value.bottom,left:value.left,right:value.right,width:value.width,height:value.height};};
  const list=document.getElementById('graphics-latest-comments'),bounds=list.getBoundingClientRect(),rows=Array.from(list.querySelectorAll('.sn-graphics-latest-comment'),row=>row.getBoundingClientRect());
  const statusBar=document.getElementById('graphics-status-shortcuts'),statuses=Array.from(statusBar.querySelectorAll('[data-graphics-set-status]'),button=>{
   const rect=button.getBoundingClientRect(),label=button.querySelector('span');
   return {top:rect.top,bottom:rect.bottom,left:rect.left,right:rect.right,labelWidth:label.clientWidth,textWidth:label.scrollWidth};
  });
  const rect=element=>{if(!element)return null;const value=element.getBoundingClientRect();return {top:value.top,bottom:value.bottom,left:value.left,right:value.right,width:value.width,height:value.height};};
  const layout=element=>{if(!element)return null;const style=getComputedStyle(element);return {...rect(element),id:element.id,hidden:element.hidden,clientWidth:element.clientWidth,scrollWidth:element.scrollWidth,display:style.display,visibility:style.visibility,flexBasis:style.flexBasis,flexGrow:style.flexGrow,flexShrink:style.flexShrink,flexWrap:style.flexWrap,minWidth:style.minWidth,gap:style.gap,fontSize:style.fontSize,lineHeight:style.lineHeight,whiteSpace:style.whiteSpace,overflowX:style.overflowX,overflowY:style.overflowY};};
  const textRects=element=>{if(!element)return [];const range=document.createRange();range.selectNodeContents(element);return Array.from(range.getClientRects(),value=>({top:value.top,bottom:value.bottom,left:value.left,right:value.right,width:value.width,height:value.height}));};
  const heading=document.querySelector('.sn-graphics-detail-heading'),title=document.querySelector('.sn-graphics-detail-title'),actions=document.querySelector('.sn-graphics-detail-actions');
  const headerLayout={heading:layout(heading),back:layout(document.getElementById('graphics-back')),title:layout(title),name:layout(document.getElementById('graphics-detail-name')),nameTextRects:textRects(document.getElementById('graphics-detail-name')),meta:layout(document.getElementById('graphics-detail-meta')),metaTextRects:textRects(document.getElementById('graphics-detail-meta')),state:layout(document.querySelector('.sn-graphics-detail-state')),presence:layout(document.getElementById('graphics-ai-presence')),actions:layout(actions),actionChildren:Array.from(actions.children,element=>({tag:element.tagName,...layout(element)})),actionButtons:Array.from(actions.querySelectorAll('button'),button=>({text:button.textContent.trim(),...layout(button),textRects:textRects(button)}))};
  const commentLayout=Array.from(list.querySelectorAll('.sn-graphics-latest-comment'),(row,index)=>{const header=row.querySelector('header'),copy=row.querySelector(':scope > div'),text=row.querySelector('.sn-graphics-latest-comment-text');return {index,row:layout(row),header:layout(header),headerTextRects:textRects(header),copy:layout(copy),text:layout(text),textRects:textRects(text)};});
  return {viewport:{width:innerWidth,height:innerHeight},language:document.documentElement.lang,theme:document.documentElement.dataset.theme,headerLayout,commentLayout,drop:box('#graphics-inline-version-drop'),dropInstruction:box('#graphics-inline-version-drop strong'),submit:box('#graphics-inline-version-submit'),upload:box('#graphics-inline-version-form'),pane:box('#graphics-translation-pane'),work:box('.sn-graphics-work-panel'),statusBar:{...box('#graphics-status-shortcuts'),clientWidth:statusBar.clientWidth,scrollWidth:statusBar.scrollWidth},statuses,latest:box('#graphics-latest-comments-panel'),list:{...box('#graphics-latest-comments'),clientHeight:list.clientHeight,scrollHeight:list.scrollHeight,scrollTop:list.scrollTop},visibleComments:rows.filter(row=>row.bottom>bounds.top+1&&row.top<bounds.bottom-1).length,fullyVisibleComments:rows.filter(row=>row.top>=bounds.top-1&&row.bottom<=bounds.bottom+1).length,page:{scrollHeight:document.scrollingElement.scrollHeight,clientHeight:document.scrollingElement.clientHeight,clientWidth:document.scrollingElement.clientWidth}};
 });}
 for(const viewport of [{width:1280,height:720},{width:1366,height:768},{width:1440,height:900},{width:390,height:844}]){
  await page.setViewportSize(viewport);
  for(const theme of ['light','dark']){
   for(const language of ['pl','en']){
   await page.evaluate(language=>I18N.setLang(language),language);await expect(page.locator('#graphics-inline-version-submit')).toHaveText(language==='pl'?'Prześlij':'Upload');
   const dropCopy=await page.locator('#graphics-inline-version-drop').innerText();expect(dropCopy.match(language==='pl'?/wybierz plik/gi:/choose (?:a )?file/gi)).toHaveLength(1);
   await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await page.evaluate(()=>{window.scrollTo(0,0);for(let current=document.getElementById('graphics-workspace-content');current;current=current.parentElement)current.scrollTop=0;document.getElementById('graphics-translation-pane').scrollTop=0;document.getElementById('graphics-latest-comments').scrollTop=0;});
   const artifact='graphics-compact-uploader-'+viewport.width+'-'+theme+'-'+language,geometry=await metrics();await fs.writeFile(path.join(__dirname,'../.artifacts/'+artifact+'.json'),JSON.stringify(geometry,null,2));
   if(viewport.width>900){
    const {heading,title,actions,actionButtons}=geometry.headerLayout;
    expect(title.width).toBeGreaterThan(0);
    expect(Math.min(title.bottom,actions.bottom)-Math.max(title.top,actions.top),'desktop title and actions must share a header row').toBeGreaterThan(0);
    const visibleActions=actionButtons.filter(button=>!button.hidden&&button.display!=='none'&&button.visibility!=='hidden'&&button.width>0&&button.height>0);
    expect(visibleActions.length).toBeGreaterThan(0);
    for(const button of visibleActions){expect(pixelDelta(button.left-heading.left),button.id+' left edge').toBeGreaterThanOrEqual(-1);expect(pixelDelta(button.right-heading.right),button.id+' right edge').toBeLessThanOrEqual(1);expect(pixelDelta(button.top-heading.top),button.id+' top edge').toBeGreaterThanOrEqual(-1);expect(pixelDelta(button.bottom-heading.bottom),button.id+' bottom edge').toBeLessThanOrEqual(1);}
   }
   // Localized status labels wrap onto a new row instead of being clipped.
   const {statuses,statusBar}=geometry;
   expect(statuses).toHaveLength(5);
   expect(statusBar.scrollWidth).toBeLessThanOrEqual(statusBar.clientWidth);
   let rows=1;
   for(const [index,status] of statuses.entries()){
    expect(status.labelWidth).toBeGreaterThan(0);
    expect(status.textWidth).toBeLessThanOrEqual(status.labelWidth);
    expect(pixelDelta(status.left-statusBar.left)).toBeGreaterThanOrEqual(0);
    expect(pixelDelta(status.right-statusBar.right)).toBeLessThanOrEqual(0);
    expect(pixelDelta(status.top-statusBar.top)).toBeGreaterThanOrEqual(0);
    expect(pixelDelta(status.bottom-statusBar.bottom)).toBeLessThanOrEqual(0);
    const previous=statuses[index-1];
    if(!previous)continue;
    if(Math.abs(status.top-previous.top)<=1)expect(pixelDelta(status.left-previous.right)).toBeGreaterThanOrEqual(0);
    else {rows++;expect(pixelDelta(status.top-previous.bottom)).toBeGreaterThanOrEqual(0);}
   }
   expect(rows).toBeLessThanOrEqual(viewport.width>900?2:3);
   expect(geometry.drop.height).toBeGreaterThanOrEqual(44);expect(geometry.drop.height).toBeLessThanOrEqual(100);
   await expect(page.locator('#graphics-inline-version-drop .sn-graphics-file-choice')).toHaveCount(0);
   const text=geometry.dropInstruction;expect(pixelDelta(text.left-geometry.drop.left)).toBeGreaterThanOrEqual(0);expect(pixelDelta(text.right-geometry.drop.right)).toBeLessThanOrEqual(0);expect(pixelDelta(text.top-geometry.drop.top)).toBeGreaterThanOrEqual(0);expect(pixelDelta(text.bottom-geometry.drop.bottom)).toBeLessThanOrEqual(0);
   expect(pixelDelta(geometry.submit.left-geometry.drop.right)).toBeGreaterThanOrEqual(4);expect(pixelDelta(geometry.submit.right-geometry.upload.right)).toBeLessThanOrEqual(0);
   for(const control of [geometry.drop,geometry.submit]){expect(pixelDelta(control.top-geometry.pane.top)).toBeGreaterThanOrEqual(0);expect(pixelDelta(control.bottom-geometry.pane.bottom)).toBeLessThanOrEqual(0);}
   expect(geometry.list.clientHeight).toBeGreaterThanOrEqual(120);expect(geometry.list.scrollHeight).toBeGreaterThan(geometry.list.clientHeight);expect(geometry.visibleComments).toBeGreaterThanOrEqual(viewport.width===1280?2:3);expect(geometry.fullyVisibleComments).toBeGreaterThanOrEqual(2);
   if(viewport.width>900){expect(geometry.page.scrollHeight).toBeLessThanOrEqual(geometry.page.clientHeight+1);expect(pixelDelta(geometry.latest.bottom-viewport.height)).toBeLessThanOrEqual(-12);}
   await noOverflow(page);
   await page.screenshot({path:path.join(__dirname,'../.artifacts/'+artifact+'.png'),fullPage:false});
   if(viewport.width<900){await page.locator('.sn-graphics-side-column').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(__dirname,'../.artifacts/'+artifact+'-actions.png'),fullPage:false});}
   await page.locator('#graphics-latest-comments').evaluate(list=>list.scrollTop=list.scrollHeight);expect(await page.locator('#graphics-latest-comments').evaluate(list=>list.scrollTop)).toBeGreaterThan(0);await page.locator('#graphics-latest-comments').evaluate(list=>list.scrollTop=0);
   }
  }
 }
 await page.setViewportSize({width:1366,height:768});
 await page.locator('#graphics-version-select').selectOption(asset.source.id);await expect(page.locator('#graphics-version-select')).toHaveValue(asset.source.id);await expect(page.locator('#graphics-version-image')).toHaveAttribute('src',new RegExp('/versions/'+asset.source.id+'/preview'));
 await page.locator('#graphics-version-select').selectOption(localizedId);await expect(page.locator('#graphics-version-image')).toHaveAttribute('src',new RegExp('/versions/'+localizedId+'/preview'));
 await page.evaluate(()=>I18N.setLang('en'));await page.locator('#graphics-detail-status').selectOption('in_review');await expect(page.locator('#graphics-detail-status')).toHaveValue('in_review');await noOverflow(page);
 expect(await page.evaluate(()=>document.scrollingElement.scrollHeight<=document.scrollingElement.clientHeight+1)).toBe(true);
 await page.locator('#graphics-review-actions button').filter({hasText:'Accept version'}).click();await page.locator('.sn-confirm-dialog button').last().click();await expect(page.locator('#graphics-detail-status')).toHaveValue('approved');
 await page.setViewportSize({width:390,height:844});await page.evaluate(()=>I18N.setLang('pl'));await page.locator('#graphics-review-reason').fill('Correct the placement of the localized text.');await page.locator('#graphics-review-actions button').filter({hasText:'Poproś o poprawki'}).click();await expect(page.locator('#graphics-detail-status')).toHaveValue('todo');await expect(page.locator('#graphics-detail-warning')).toBeVisible();
 await expect(page.locator('#graphics-review-actions button').filter({hasText:/Submit for review|Zgłoś do sprawdzenia/i})).toHaveCount(0);
 await page.locator('#graphics-detail-status').selectOption('in_review');await expect(page.locator('#graphics-detail-status')).toHaveValue('in_review');await noOverflow(page);
 expect(errors).toEqual([]);
});

test('graphics review notes stay locked and preserve their draft during a current detail refresh',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.setViewportSize({width:390,height:844});const project=await setup(page);
 const asset=(await seedAsset(page,project,'review-refresh.png','ui/review-refresh.png')).graphic;
 await openFixtureGraphic(page,project,asset);await page.evaluate(()=>I18N.setLang('pl'));
 await page.locator('#graphics-inline-version-file').setInputFiles(file('review-refresh-pl.png'));
 await page.locator('#graphics-inline-version-submit').click();await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 const localizedId=await page.locator('#graphics-version-select').inputValue();expect(localizedId).not.toBe(asset.source.id);
 const prefix=project.graphics+'/'+asset.id,workspace=page.locator('#graphics-workspace-content');
 await expect(workspace).toHaveAttribute('aria-busy','false');
 const statusResponse=page.waitForResponse(response=>response.request().method()==='PATCH'&&new URL(response.url()).pathname===prefix+'/localizations/pl');
 await page.locator('#graphics-detail-status').selectOption('in_review');
 const status=await statusResponse;expect(status.status()).toBe(200);expect((await status.json()).graphic.status).toBe('in_review');
 await expect(workspace).toHaveAttribute('aria-busy','false');
 const reason=page.locator('#graphics-review-reason'),buttons=page.locator('#graphics-review-actions button');
 await expect(reason).toBeEditable();await expect(buttons).toHaveCount(2);
 const draft='Keep this review draft while the current graphic refreshes.';
 await reason.fill(draft);await expect(reason).toHaveValue(draft);
 const gate=deferred(),pattern='**'+prefix+'?**';let held=0;
 const holdDetail=async route=>{
  if(route.request().method()!=='GET'||new URL(route.request().url()).pathname!==prefix)return route.fallback();
  held++;await gate.promise;const response=await route.fetch();await route.fulfill({response});
 };
 await page.route(pattern,holdDetail);
 try{
  await page.evaluate(project_id=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id}})),project.project_id);
  await expect.poll(()=>held).toBeGreaterThan(0);await expect(workspace).toHaveAttribute('aria-busy','true');
  await expect(reason).toBeDisabled();await expect(reason).toHaveValue(draft);
  for(let index=0;index<2;index++)await expect(buttons.nth(index)).toBeDisabled();
 }finally{gate.resolve();await expect(workspace).toHaveAttribute('aria-busy','false');await page.unroute(pattern,holdDetail);}
 await expect(reason).toBeEditable();await expect(reason).toHaveValue(draft);
 const before=await request(page,prefix),submittedReason='Correct the placement of the localized text and keep the approved source.';
 await reason.fill(submittedReason);await expect(reason).toHaveValue(submittedReason);
 const reviewResponse=page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname===prefix+'/versions/'+localizedId+'/review');
 await buttons.filter({hasText:'Poproś o poprawki'}).click();const reviewed=await reviewResponse;
 const posted=reviewed.request().postDataJSON();expect(posted).toMatchObject({state:'changes_requested',reason:submittedReason,expected_revision:before.graphic.localization.current_review_revision,expected_source_version_id:asset.source.id});
 expect(posted.operation_id).toMatch(/^[a-f0-9]{32}$/);expect(reviewed.status()).toBe(200);
 const acknowledgement=await reviewed.json();expect(acknowledgement).toMatchObject({success:true,version:{id:localizedId,review_state:'changes_requested',review_reason:submittedReason},graphic:{status:'todo'}});
 await expect(page.locator('#graphics-detail-status')).toHaveValue('todo');await expect(page.locator('#graphics-detail-warning')).toBeVisible();
 await expect(workspace).toHaveAttribute('aria-busy','false');
 const canonical=await request(page,prefix);expect(canonical.graphic).toMatchObject({status:'todo',version_count:2,current_source_version_id:asset.source.id,localization:{current_version_id:localizedId,current_review_state:'changes_requested'}});
 await info.attach('review-refresh-public-ack',{body:Buffer.from(JSON.stringify({held,draftPreserved:draft,posted,canonicalStatus:canonical.graphic.status},null,2)),contentType:'application/json'});
 expect(errors).toEqual([]);
});

for(const width of [1440,390])test('withdraw localized version preserves original and historical task images '+width,async({page})=>{
 await page.setViewportSize({width,height:width===390?844:900});const project=await setup(page);await upload(page,'delete-fixture.png');
 await expect(page.locator('#graphics-delete-version')).toBeHidden();await expect(page.locator('#graphics-upload-version')).toHaveCount(0);
 // Trigger a second read while the post-upload detail request is in flight.
 // The queued refresh must keep the new version selected, even if the
 // previous selection was the original.
 const before=(await request(page,project.graphics)).graphics[0];
 const prefix=project.graphics+'/'+before.id;
 await page.locator('#graphics-inline-version-file').setInputFiles(file('localized-fixture.png'));
 await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 let refreshed=false;
 await page.route('**'+prefix+'?**',async route=>{
  const response=await route.fetch();
  if(!refreshed && (await response.json()).graphic?.localization?.current_version_id){
   refreshed=true;
   await page.evaluate(project_id=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id}})),project.project_id);
  }
  await route.fulfill({response});
 });
 await page.locator('#graphics-inline-version-submit').click();
 await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 await expect(page.locator('#graphics-workspace-content')).toHaveAttribute('aria-busy','false');
 expect(refreshed).toBe(true);
 const asset=(await request(page,project.graphics)).graphics[0],localized=asset.localization.current_version_id;
 await expect(page.locator('#graphics-version-select')).toHaveValue(localized);
 await expect(page.locator('#graphics-delete-version')).toBeVisible();
 await request(page,project.graphics+'/'+asset.id+'/tasks','POST',{operation_id:op(),version_id:localized,task:{title:'Pinned deleted version',category:'other',assign_everyone:true}});
 await page.locator('#graphics-delete-version').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();
 await page.locator('.sn-confirm-dialog button').first().click();await expect(page.locator('.sn-graphics-version-row')).toHaveCount(2);
 await page.locator('#graphics-delete-version').click();await page.locator('.sn-confirm-dialog button').last().click();
 await expect(page.locator('.sn-graphics-version-row')).toHaveCount(1);await expect(page.locator('#graphics-delete-version')).toBeHidden();
 await expect(page.locator('#graphics-detail-status')).toHaveValue('todo');
 expect((await page.request.get(origin+project.graphics+'/'+asset.id+'/versions/'+localized)).status()).toBe(410);
 const retained=await page.request.get(origin+project.graphics+'/'+asset.id+'/versions/'+localized+'/download');expect(retained.status()).toBe(200);expect(await retained.body()).toEqual(png);
 const original=await page.request.get(origin+project.graphics+'/'+asset.id+'/versions/'+asset.source.id+'/download');expect(await original.body()).toEqual(png);
 await noOverflow(page);
});
