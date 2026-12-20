'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {globalSection}=require('./settings_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const fs=require('node:fs'),path=require('node:path');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const raster=fs.readFileSync(path.join(__dirname,'../appearance/neko/scriptneko-mascot.png'));
const empty=()=>({palettes:{light:{},dark:{}},images:{sidebar:null,topbar:null}});
async function start(page){
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
 await page.addInitScript(()=>{localStorage.setItem('gtr_lang','en');if(!localStorage.getItem('gtr_theme'))localStorage.setItem('gtr_theme','light');});
 await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
 await selectTheme(page,'neko');
 await page.evaluate(async value=>{const snapshot=await scriptNekoApi.request('/api/v1/settings/appearance');await scriptNekoApi.request('/api/v1/settings/appearance',{method:'POST',json:{revision:snapshot.revision,operation_id:crypto.randomUUID(),values:{template:'neko',customization:value}}});},empty());
 await page.goto(origin+'/');await page.evaluate(()=>openSettings());await globalSection(page,'appearance');
 await expect(page.locator('#appearance-select')).toBeEnabled();
}
const save=page=>page.locator('#appearance-form button[type=submit]');

async function expectHeaderArtwork(page,scope,url,mode){
 // Projects span the main column. The editor paints directly behind its toolbar.
 const layer=page.locator(scope==='projects'?'.v3-main':'.v3-topbar').first();
 const opacity=mode==='dark'?0.78:1;
 await expect.poll(()=>layer.evaluate(node=>{
  const style=getComputedStyle(node,'::before');
  return {image:style.backgroundImage,position:style.backgroundPosition,top:style.top,
   size:style.backgroundSize,repeat:style.backgroundRepeat,opacity:Number(style.opacity)};
 })).toEqual({image:'url("'+url+'")',position:'50% 0%',top:'0px',
  size:expect.stringMatching(/^100%(?: auto)?$/),repeat:'no-repeat',opacity});
 return opacity;
}

test('appearance color modes and both images preview, save, survive reload and reset',async({page},testInfo)=>{
 await page.setViewportSize({width:1280,height:800});await start(page);
 const primary=page.locator('[data-appearance-color=primary]');
 await primary.fill('#1b715c');
 await expect.poll(()=>page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--primary').trim())).toBe('#1b715c');
 await page.locator('[name=appearance-palette-mode][value=dark]').check();await primary.fill('#82c4b4');
 await page.locator('[data-appearance-mode=dark]').click();
 await expect.poll(()=>page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--primary').trim())).toBe('#82c4b4');
 for(const slot of ['sidebar','topbar']){
  await page.locator('[data-appearance-image='+slot+']').setInputFiles({name:'decorative.png',mimeType:'image/png',buffer:raster});
  await expect(page.locator('#appearance-customizer')).toHaveAttribute('aria-busy','false');
  await expect(page.locator('[data-appearance-image-preview='+slot+']')).toHaveAttribute('src',/\/appearance\/images\/[a-f0-9]{64}\.jpg$/);
 }
 await save(page).click();await expect(page.locator('#appearance-status')).toContainText('Saved');
 const snapshot=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/appearance'));
 expect(snapshot.customization.palettes.light.primary).toBe('#1b715c');expect(snapshot.customization.palettes.dark.primary).toBe('#82c4b4');
 expect(snapshot.customization.images.sidebar).toBe(snapshot.customization.images.topbar);
 await page.reload();await expect.poll(()=>page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--primary').trim())).toBe('#82c4b4');
 await page.evaluate(()=>closeSettings());
 const savedURL=origin+'/appearance/images/'+snapshot.customization.images.topbar+'.jpg';
 await expectHeaderArtwork(page,'projects',savedURL,'dark');
 await expect(page.locator('.v3-landscape').first()).toHaveCSS('background-image','url("'+savedURL+'")');
 await page.locator('#v3-sidebar-collapse').click();
 const brand=await page.locator('.v3-brand').boundingBox(),navigation=await page.locator('.v3-nav').boundingBox(),button=await page.locator('#v3-sidebar-collapse').boundingBox();
 expect(brand.y).toBeGreaterThan(navigation.y+navigation.height);expect(brand.y+brand.height).toBeGreaterThan(750);expect(button.y).toBeLessThan(navigation.y);
 await page.screenshot({path:testInfo.outputPath('customized-collapsed-1280-dark.png')});
 await page.locator('#v3-sidebar-collapse').click();await page.evaluate(()=>openSettings());await globalSection(page,'appearance');
 await page.screenshot({path:testInfo.outputPath('appearance-controls-1280-dark.png')});
 await page.setViewportSize({width:390,height:844});await page.locator('[data-appearance-mode=light]').click();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 await primary.scrollIntoViewIfNeeded();await page.screenshot({path:testInfo.outputPath('appearance-controls-390-light.png')});
 await page.setViewportSize({width:320,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 await page.locator('[name=appearance-palette-mode][value=light]').check();await page.locator('[data-appearance-reset=colors]').click();
 await page.locator('[name=appearance-palette-mode][value=dark]').check();await page.locator('[data-appearance-reset=colors]').click();
 for(const slot of ['sidebar','topbar'])await page.locator('[data-appearance-reset='+slot+']').click();
 await save(page).click();await expect(page.locator('#appearance-status')).toContainText('Saved');
 expect((await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/appearance'))).customization).toEqual(empty());
 for(const slot of ['sidebar','topbar']){
  await expect(page.locator('[data-appearance-image-preview='+slot+']')).toHaveAttribute('src','/appearance/assets/neko/'+(slot==='sidebar'?'neko-sidebar-sakura.png':'neko-topbar-sakura.png'));
  await expect(page.locator('[data-appearance-image-preview='+slot+']')).toHaveAttribute('data-appearance-image-source','default');
 }
 await page.evaluate(()=>closeSettings());
 await expect.poll(()=>page.locator('.v3-main').first().evaluate(node=>getComputedStyle(node,'::before').backgroundImage)).toMatch(/neko-topbar-sakura\.png/);
 await expect(page.locator('.v3-landscape').first()).toHaveCSS('background-image',/neko-sidebar-sakura\.png/);
});

test('package PNG defaults and reset remain visible in laptop and mobile light/dark layouts',async({page},testInfo)=>{
 await page.setViewportSize({width:1280,height:800});await start(page);
 const bootstrap=await page.locator('#scriptneko-appearance-customization').textContent();
 expect(JSON.parse(bootstrap).defaults).toEqual({light:{sidebar:'/appearance/assets/neko/neko-sidebar-sakura.png',topbar:'/appearance/assets/neko/neko-topbar-sakura.png'},dark:{sidebar:'/appearance/assets/neko/neko-sidebar-sakura.png',topbar:'/appearance/assets/neko/neko-topbar-sakura.png'}});
 for(const mode of ['light','dark']){
  await page.locator('[data-appearance-mode='+mode+']').click();
  for(const slot of ['sidebar','topbar']){
   await page.locator('[data-appearance-reset='+slot+']').click();
   const image=page.locator('[data-appearance-image-preview='+slot+']');
   await expect(image).toBeVisible();await expect(image).toHaveAttribute('src','/appearance/assets/neko/'+(slot==='sidebar'?'neko-sidebar-sakura.png':'neko-topbar-sakura.png'));
   await expect.poll(()=>image.evaluate(node=>node.complete&&node.naturalWidth>0)).toBe(true);
   expect(await image.evaluate(node=>node.getBoundingClientRect().height<=node.parentElement.getBoundingClientRect().height)).toBe(true);
  }
  await page.screenshot({path:testInfo.outputPath('default-artwork-settings-1280-'+mode+'.png')});
  await page.evaluate(()=>closeSettings());
  await expect.poll(()=>page.locator('.v3-main').first().evaluate(node=>getComputedStyle(node,'::before').backgroundImage)).toMatch(/neko-topbar-sakura\.png/);
  await page.screenshot({path:testInfo.outputPath('default-artwork-1280-'+mode+'.png')});
  await page.setViewportSize({width:390,height:844});
  await expect.poll(()=>page.locator('#v3-sidebar').evaluate(node=>node.getBoundingClientRect().right)).toBeLessThanOrEqual(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:testInfo.outputPath('default-artwork-390-'+mode+'.png')});
  await page.locator('.v3-menu-toggle:visible').click();await expect(page.locator('.v3-landscape').first()).toBeVisible();
  await expect.poll(()=>page.locator('#v3-sidebar').evaluate(node=>node.getBoundingClientRect().left)).toBe(0);
  await page.screenshot({path:testInfo.outputPath('default-artwork-sidebar-390-'+mode+'.png')});
  await page.locator('.v3-nav-close').click();
  await expect.poll(()=>page.locator('#v3-sidebar').evaluate(node=>node.getBoundingClientRect().right)).toBeLessThanOrEqual(0);
  await page.setViewportSize({width:1280,height:800});
  await page.evaluate(()=>openSettings());await globalSection(page,'appearance');
 }
 expect((await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/appearance'))).customization).toEqual(empty());
});

test('lost appearance receipt retries the identical palette and blocks edits until confirmed',async({page})=>{
 await start(page);await page.locator('[data-appearance-color=primary]').fill('#336688');
 const commands=[];
 await page.route('**/api/v1/settings/appearance',async route=>{
  if(route.request().method()==='GET')return route.fallback();
  commands.push(route.request().postDataJSON());const response=await route.fetch();
  if(commands.length===1)return route.abort();return route.fulfill({response});
 });
 await save(page).click();await expect(save(page)).toContainText('Retry');
 await expect(page.locator('[data-appearance-color=primary]')).toBeDisabled();
 await save(page).click();await expect(page.locator('#appearance-status')).toContainText('Saved');
 expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);
 await expect(page.locator('[data-appearance-color=primary]')).toBeEnabled();
});

test('top-edge transparent header artwork stays visible after save on projects and editor',async({page},testInfo)=>{
 await page.setViewportSize({width:1440,height:941});await start(page);
 // A hanging decoration has artwork at the top and a transparent center.
 // Center-cover used to select only transparent rows in this real-world geometry.
 const content=await page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=1920;canvas.height=711;const context=canvas.getContext('2d');context.fillStyle='#db5599';context.fillRect(0,0,1920,120);return canvas.toDataURL('image/png').split(',')[1];});
 await page.locator('[data-appearance-image=topbar]').setInputFiles({name:'top-edge-header.png',mimeType:'image/png',buffer:Buffer.from(content,'base64')});
 await expect(page.locator('#appearance-customizer')).toHaveAttribute('aria-busy','false');
 const preview=page.locator('[data-appearance-image-preview=topbar]');
 await expect(preview).toHaveAttribute('data-appearance-image-source','custom');
 await expect(preview).toHaveCSS('object-position','50% 0%');
 await expect(preview).toHaveAttribute('src',/\/appearance\/images\/[a-f0-9]{64}\.jpg$/);
 const uploadedURL=await preview.evaluate(image=>image.src);
 await save(page).click();await expect(page.locator('#appearance-status')).toContainText('Saved');
 for(const scope of ['projects','editor']){
  await page.goto(origin+(scope==='editor'?'/editor/Fixture/':'/'));
  await expect.poll(()=>page.evaluate(()=>document.documentElement.dataset.appearanceTopbarSource)).toBe('custom');
  for(const mode of ['light','dark']){
   await page.evaluate(mode=>document.documentElement.dataset.theme=mode,mode);
   const header=page.locator('.v3-topbar').first();
   const opacity=await expectHeaderArtwork(page,scope,uploadedURL,mode);
   const rendered=await header.screenshot({path:testInfo.outputPath('top-edge-header-'+scope+'-'+mode+'.png')});
   const pinkPixels=await page.evaluate(async({base64,opacity})=>{
    const image=new Image();image.src='data:image/png;base64,'+base64;await image.decode();
    const canvas=document.createElement('canvas');canvas.width=image.width;canvas.height=image.height;
    const context=canvas.getContext('2d');
    // Sample the top quarter, before the dark theme's gradient mask starts fading.
    // The editor paints gradients derived from --bg over a transparent body color.
    context.fillStyle=getComputedStyle(document.body).getPropertyValue('--bg').trim();context.fillRect(0,0,1,1);
    context.globalAlpha=opacity;context.fillStyle='#db5599';context.fillRect(0,0,1,1);
    const [red,green,blue]=context.getImageData(0,0,1,1).data;
    context.globalAlpha=1;context.drawImage(image,0,0);
    const pixels=context.getImageData(0,0,canvas.width,Math.floor(canvas.height/4)).data;
    let count=0;
    for(let i=0;i<pixels.length;i+=4)if(Math.abs(pixels[i]-red)<3&&Math.abs(pixels[i+1]-green)<3&&Math.abs(pixels[i+2]-blue)<3)count++;
    return count;
   },{base64:rendered.toString('base64'),opacity});
   expect(pinkPixels,scope+' '+mode+' top-edge artwork').toBeGreaterThan(1000);
  }
 }
});
