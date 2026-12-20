'use strict';
const fs=require('node:fs'),path=require('node:path');
const {test,expect}=require('./editor_ui_public.cjs');
const {globalSection}=require('./settings_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const endpoint='/api/v1/settings/appearance';
const raster=fs.readFileSync(path.join(__dirname,'../appearance/neko/scriptneko-mascot.png'));
const empty=()=>({palettes:{light:{},dark:{}},images:{sidebar:null,topbar:null}});
const palettes={light:{primary:'#21614f',bg:'#f2faf7',surface:'#ffffff'},dark:{primary:'#94d4be',bg:'#101a17',surface:'#20342c'}};
const save=page=>page.locator('#appearance-form button[type=submit]');
const state=page=>page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/appearance'));

async function start(page){
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
 await page.addInitScript(()=>{localStorage.setItem('gtr_lang','en');localStorage.setItem('gtr_theme','light');});
 await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
 await selectTheme(page,'neko');
 await page.evaluate(async customization=>{
  const snapshot=await scriptNekoApi.request('/api/v1/settings/appearance');
  await scriptNekoApi.request('/api/v1/settings/appearance',{method:'POST',json:{revision:snapshot.revision,operation_id:crypto.randomUUID(),values:{template:'neko',customization}}});
 },empty());
 await page.goto(origin+'/');await page.evaluate(()=>openSettings());await globalSection(page,'appearance');
 await expect(page.locator('#appearance-select')).toBeEnabled();
 await expect(page.locator('.sn-theme-preview')).toHaveCount(0);
 await expect(page.locator('[data-appearance-export]')).toBeEnabled();
 await expect(page.locator('[data-appearance-import]')).toBeEnabled();
}
async function fillPalettes(page){
 for(const mode of ['light','dark']){
  await page.locator('[name=appearance-palette-mode][value='+mode+']').check();
  for(const [token,value] of Object.entries(palettes[mode]))await page.locator('[data-appearance-color='+token+']').fill(value);
 }
}
async function image(page,slot){
 await page.locator('[data-appearance-image='+slot+']').setInputFiles({name:'decoration.png',mimeType:'image/png',buffer:raster});
 await expect(page.locator('#appearance-customizer')).toHaveAttribute('aria-busy','false');
 const preview=page.locator('[data-appearance-image-preview='+slot+']');
 await expect(preview).toHaveAttribute('src',/\/appearance\/images\/[a-f0-9]{64}\.jpg$/);
 await expect.poll(()=>preview.evaluate(node=>node.complete&&node.naturalWidth>0)).toBe(true);
 return (await preview.getAttribute('src')).match(/([a-f0-9]{64})\.jpg$/)[1];
}
async function resetDraft(page){
 for(const mode of ['light','dark']){
  await page.locator('[name=appearance-palette-mode][value='+mode+']').check();
  await page.locator('[data-appearance-reset=colors]').click();
 }
 for(const slot of ['sidebar','topbar'])await page.locator('[data-appearance-reset='+slot+']').click();
}
async function checkPaletteFields(page){
 for(const mode of ['light','dark']){
  await page.locator('[name=appearance-palette-mode][value='+mode+']').check();
  for(const [token,value] of Object.entries(palettes[mode]))await expect(page.locator('[data-appearance-color='+token+']')).toHaveValue(value);
 }
}
async function exportZip(page,testInfo){
 const downloading=page.waitForEvent('download');
 await page.locator('[data-appearance-export]').click();
 const download=await downloading;
 expect(download.suggestedFilename()).toBe('neko_scriptneko_theme.zip');
 const destination=testInfo.outputPath('neko_scriptneko_theme.zip');
 await download.saveAs(destination);expect(await download.failure()).toBeNull();
 expect(fs.readFileSync(destination).subarray(0,4)).toEqual(Buffer.from([0x50,0x4b,0x03,0x04]));
 await expect(page.locator('[data-appearance-export]')).toBeEnabled();
 return destination;
}

test('a real ZIP roundtrip includes unsaved colors and images, stages import, and persists only on Save',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.setViewportSize({width:1280,height:800});await start(page);
 const baseline=await state(page),saveCommands=[],exportCommands=[];
 page.on('request',request=>{
  const url=new URL(request.url());
  if(request.method()==='POST'&&url.pathname===endpoint)saveCommands.push(request.postDataJSON());
  if(request.method()==='POST'&&url.pathname===endpoint+'/export')exportCommands.push(request.postDataJSON());
 });
 await fillPalettes(page);
 const images={sidebar:await image(page,'sidebar'),topbar:await image(page,'topbar')};
 const expected={palettes,images};
 const archive=await exportZip(page,info);
 expect(exportCommands).toEqual([{template:'neko',customization:expected}]);
 expect(saveCommands).toEqual([]);expect(await state(page)).toEqual(baseline);
 await resetDraft(page);
 for(const slot of ['sidebar','topbar'])await expect(page.locator('[data-appearance-image-preview='+slot+']')).toHaveAttribute('data-appearance-image-source','default');
 await handleDialogs(page,dialog=>dialog.accept(),{once:true});
 await page.locator('[data-appearance-import]').setInputFiles(archive);
 await expect(page.locator('[data-appearance-transfer-status]')).toHaveText('Theme loaded into this form. Save to apply it.');
 await expect(page.locator('[data-appearance-export]')).toBeEnabled();
 await checkPaletteFields(page);
 for(const slot of ['sidebar','topbar'])await expect(page.locator('[data-appearance-image-preview='+slot+']')).toHaveAttribute('src','/appearance/images/'+images[slot]+'.jpg');
 expect(saveCommands).toEqual([]);expect(await state(page)).toEqual(baseline);
 for(const width of [1280,390]){
  await page.setViewportSize({width,height:width===390?844:800});
  for(const mode of ['light','dark']){
   await page.locator('[data-appearance-mode='+mode+']').click();
   await expect(page.locator('[data-appearance-mode='+mode+']')).toHaveAttribute('aria-pressed','true');
   await page.locator('.sn-appearance-transfer').scrollIntoViewIfNeeded();
   expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
   expect(await page.locator('#settings-appearance').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
   await page.screenshot({path:info.outputPath('appearance-transfer-'+width+'-'+mode+'.png')});
  }
 }
 await page.setViewportSize({width:1280,height:800});await save(page).click();
 await expect(page.locator('#appearance-status')).toContainText('Saved');
 expect(saveCommands).toHaveLength(1);expect(saveCommands[0].values).toEqual({template:'neko',customization:expected});
 const committed=await state(page);expect(committed.customization).toEqual(expected);expect(committed.selected).toBe('neko');
 await page.reload();await page.evaluate(()=>openSettings());await globalSection(page,'appearance');
 await checkPaletteFields(page);
 for(const slot of ['sidebar','topbar'])await expect(page.locator('[data-appearance-image-preview='+slot+']')).toHaveAttribute('src','/appearance/images/'+images[slot]+'.jpg');
 expect((await state(page)).customization).toEqual(expected);expect(errors).toEqual([]);
});

test('invalid archive keeps the current color/image draft and never submits appearance settings',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await start(page);
 const baseline=await state(page),commands=[];
 page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname===endpoint)commands.push(request.postDataJSON());});
 await fillPalettes(page);const sidebar=await image(page,'sidebar');
 const beforeImage=await page.locator('[data-appearance-image-preview=sidebar]').getAttribute('src');
 await handleDialogs(page,dialog=>dialog.accept(),{once:true});
 await page.locator('[data-appearance-import]').setInputFiles({name:'broken.zip',mimeType:'application/zip',buffer:Buffer.from('This is not a theme ZIP.')});
 await expect(page.locator('[data-appearance-transfer-status]')).toHaveText('Invalid theme package. Choose a ZIP exported by ScriptNeko.');
 await expect(page.locator('[data-appearance-import]')).toBeEnabled();
 await checkPaletteFields(page);await expect(page.locator('[data-appearance-image-preview=sidebar]')).toHaveAttribute('src',beforeImage);
 expect(commands).toEqual([]);expect(await state(page)).toEqual(baseline);
 await save(page).click();await expect(page.locator('#appearance-status')).toContainText('Saved');
 expect((await state(page)).customization).toEqual({palettes,images:{sidebar,topbar:null}});expect(errors).toEqual([]);
});

test('unconfirmed Save locks import/export until its identical receipt is retried',async({page})=>{
 await start(page);await page.locator('[data-appearance-color=primary]').fill('#306f88');
 const commands=[],transfers=[];
 await page.route('**/api/v1/settings/appearance',async route=>{
  if(route.request().method()==='GET')return route.fallback();
  commands.push(route.request().postDataJSON());const response=await route.fetch();
  if(commands.length===1)return route.abort();return route.fulfill({response});
 });
 page.on('request',request=>{if(/\/settings\/appearance\/(import|export)$/.test(new URL(request.url()).pathname))transfers.push(request.url());});
 await save(page).click();await expect(save(page)).toContainText('Retry');
 await expect(page.locator('[data-appearance-export]')).toBeDisabled();await expect(page.locator('[data-appearance-import]')).toBeDisabled();
 await page.locator('[data-appearance-export]').evaluate(node=>node.dispatchEvent(new MouseEvent('click',{bubbles:true})));
 await page.locator('[data-appearance-import]').setInputFiles({name:'blocked.zip',mimeType:'application/zip',buffer:Buffer.from('blocked')});
 expect(transfers).toEqual([]);
 await save(page).click();await expect(page.locator('#appearance-status')).toContainText('Saved');
 expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);
 await expect(page.locator('[data-appearance-export]')).toBeEnabled();await expect(page.locator('[data-appearance-import]')).toBeEnabled();
});

test('project navigation puts Tasks immediately before Translator on desktop and mobile',async({page},info)=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));await start(page);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 const tabs=await page.locator('#v3-sidebar .v3-nav [data-v3-tab]').evaluateAll(nodes=>nodes.map(node=>node.dataset.v3Tab));
 expect(tabs.indexOf('tasks')).toBeGreaterThanOrEqual(0);expect(tabs.indexOf('translator')).toBe(tabs.indexOf('tasks')+1);
 for(const width of [1280,390]){
  await page.setViewportSize({width,height:width===390?844:800});
  if(width===390)await page.locator('.v3-menu-toggle:visible').click();
  const tasks=await page.locator('#v3-sidebar [data-v3-tab=tasks]').boundingBox();
  const translator=await page.locator('#v3-sidebar [data-v3-tab=translator]').boundingBox();
  expect(tasks.y+tasks.height).toBeLessThanOrEqual(translator.y);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath('project-navigation-'+width+'.png')});
 }
 expect(errors).toEqual([]);
});
