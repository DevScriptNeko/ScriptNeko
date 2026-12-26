// SPDX-License-Identifier: GPL-3.0-only
const {test,expect}=require('@playwright/test');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs');
const ROOT=path.resolve(__dirname,'..'),SITE=path.join(ROOT,'docs/site'),SHOTS=process.env.SCRIPTNEKO_MANUAL_SCREENSHOTS||path.join(ROOT,'.artifacts/docs-site-20261026/screenshots');
const ORIGIN=process.env.SCRIPTNEKO_MANUAL_PREVIEW||'http://127.0.0.1:20599';
fs.mkdirSync(SHOTS,{recursive:true});
function hostSdkVersion(){
 return fs.readFileSync(path.join(ROOT,'src/scriptneko/sdk/contracts.py'),'utf8').match(/^SDK_VERSION = "([0-9.]+)"/m)[1];
}
test('published plugin guides and the downloadable browser declaration match the host SDK',async({page})=>{
 const sdk=hostSdkVersion();
 const declaration='readonly sdkVersion: "'+sdk+'";';
 const read=file=>fs.readFileSync(file,'utf8');
 expect(read(path.join(ROOT,'static/plugin-host.js'))).toContain('sdkVersion: "'+sdk+'"');
 expect(read(path.join(ROOT,'docs/plugin-sdk.d.ts'))).toContain(declaration);
 expect(read(path.join(SITE,'downloads/source/docs/plugin-sdk.d.ts'))).toContain(declaration);
 for(const guide of ['plugin-sdk','browser-sdk','sdk-reference','plugin-tutorial']){
  await page.goto(pathToFileURL(path.join(SITE,'development',guide+'.html')).href);
  await expect(page.locator('.prose'),guide).toContainText((guide==='plugin-tutorial'?'The current SDK reports ':'SDK ')+sdk);
 }
});
async function setup(browser,viewport,theme,{offline=false}={}){
 const context=await browser.newContext({viewport,colorScheme:theme,reducedMotion:'reduce'});
 const page=await context.newPage(),errors=[],external=[];let takingScreenshot=false;
 const browserName=browser.browserType().name(),screenshotPolicy=[];
 const screenshotCsp="Refused to apply a stylesheet because its hash, its nonce, or 'unsafe-inline' does not appear in the style-src directive of the Content Security Policy.";
 page.on('pageerror',error=>errors.push(error.message));
 page.on('console',message=>{if(message.type()==='error'&&!message.text().includes('404')){
  // WebKit's screenshot utility injects its own stylesheet. Keep the site's
  // strict CSP and record this exact artifact-only rejection independently.
  if(takingScreenshot&&browserName==='webkit'&&message.text()===screenshotCsp)screenshotPolicy.push(message.text());
  else errors.push(message.text());
 }});
 await page.route('**/*',route=>{const url=route.request().url();if(url.startsWith('file:')||(!offline&&url.startsWith(ORIGIN+'/')))return route.continue();external.push(url);return route.abort();});
 // Windows WebKit's offline transport rejects file: before loading it. All
 // engines deny every non-file route here; the others also use offline mode.
 if(offline&&browserName!=='webkit')await context.setOffline(true);
 const capture=async options=>{takingScreenshot=true;try{await page.screenshot({...options,path:path.join(path.dirname(options.path),browserName+'-'+path.basename(options.path))});}finally{takingScreenshot=false;}if(screenshotPolicy.length)await test.info().attach('artifact-only-webkit-csp',{body:JSON.stringify(screenshotPolicy),contentType:'application/json'});};
 // Isolated clipboard sink: exercise the actual handler without changing the OS clipboard.
 await context.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{window.__docsCopied=text;}}}));
 return{context,page,errors,external,capture};
}
async function noOverflow(page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();}
async function checkGuideImage(img){
 await img.scrollIntoViewIfNeeded();
 // Scrolling can finish before Firefox starts the lazy image request.
 await expect.poll(()=>img.evaluate(i=>i.complete&&i.naturalWidth>0)).toBe(true);
 await img.evaluate(i=>i.decode());
}
for(const [size,viewport]of [['desktop',{width:1440,height:1000}],['mobile',{width:390,height:844}]])for(const theme of ['light','dark']){
 test(`${size} ${theme}: navigation, search, theme and TOC`,async({browser})=>{
  const{context,page,errors,external,capture}=await setup(browser,viewport,theme);
  try{
   await page.goto(ORIGIN+'/');await expect(page.locator('html')).toHaveAttribute('data-theme',theme);
   await expect(page.locator('h1').first()).toContainText('Game localization.');await noOverflow(page);
   await expect(page.locator('.reading-paths a:visible')).toHaveCount(9);
   await capture({path:path.join(SHOTS,`manual-${size}-${theme}.png`)});
   if(size==='mobile'){
    const toggle=page.getByRole('button',{name:'Open navigation'});await toggle.click();await expect(toggle).toHaveAttribute('aria-expanded','true');
    expect((await page.locator('.sidebar').boundingBox()).x).toBeGreaterThanOrEqual(-1);
    await page.keyboard.press('Escape');await expect(toggle).toHaveAttribute('aria-expanded','false');
   }
   const nextTheme=theme==='dark'?'light':'dark';await page.locator('#theme-toggle').click();await expect(page.locator('html')).toHaveAttribute('data-theme',nextTheme);
   await page.reload();await expect(page.locator('html')).toHaveAttribute('data-theme',nextTheme);await page.locator('#theme-toggle').click();
   await page.keyboard.press('/');await expect(page.locator('#search-dialog')).toBeVisible();await page.locator('#search-input').fill('Madman');
   await expect(page.locator('#search-count')).toContainText('matching');await page.locator('#search-results a[href$="features/madman.html"]').first().click();
   await expect(page).toHaveURL(/features\/madman\.html$/);await expect(page.locator('h1').first()).toContainText('Madman');
   if(viewport.width<=1100)await page.locator('.page-toc summary').click();
   await page.locator('.page-toc a[href^="#"]').first().click();expect(new URL(page.url()).hash).not.toBe('');
   await page.evaluate(()=>scrollTo(0,0));await noOverflow(page);await capture({path:path.join(SHOTS,`madman-${size}-${theme}.png`)});
   expect(errors).toEqual([]);expect(external).toEqual([]);
  }finally{await context.close();}
 });
}
for(const [size,viewport,theme]of [['desktop',{width:1440,height:1000},'dark'],['mobile',{width:390,height:844},'light']]){
 test(`file protocol offline ${size}: search, local assets and code copy`,async({browser})=>{
  const{context,page,errors,external,capture}=await setup(browser,viewport,theme,{offline:true});
  try{
   await page.goto(pathToFileURL(path.join(SITE,'getting-started/installation.html')).href);
   await expect(page.locator('h1').first()).toContainText('Install');await noOverflow(page);
   await page.getByRole('button',{name:'Copy code block'}).first().click();await expect(page.locator('.copy-status')).toContainText('Copied');
   expect(await page.evaluate(()=>window.__docsCopied.length)).toBeGreaterThan(10);
   await page.locator('[data-search-open]').click();await page.locator('#search-input').fill('graphics');
   await page.locator('#search-results a[href$="features/graphics.html"]').first().click();await expect(page).toHaveURL(/features\/graphics\.html$/);
   await expect(page.locator('h1').first()).toContainText('Graphics');await noOverflow(page);
   await capture({path:path.join(SHOTS,`file-graphics-${size}-${theme}.png`)});
   expect(errors).toEqual([]);expect(external).toEqual([]);
  }finally{await context.close();}
 });
}
test('current API guide links exact JSON schemas without source HTML views',async({browser})=>{
 const{context,page,errors,external}=await setup(browser,{width:1440,height:1000},'dark');
 try{
  await page.goto(ORIGIN+'/reference/api.html');
  const link=page.getByRole('link',{name:'ai-assistant.openapi.json',exact:true});
  const href=await link.getAttribute('href');expect(href).toContain('downloads/source/schemas/ai-assistant.openapi.json');
  const response=await page.request.get(new URL(href,page.url()).href);expect(response.ok()).toBeTruthy();
  const schema=await response.json();expect(schema.openapi).toBeTruthy();
  await expect(page.locator('.source-code')).toHaveCount(0);
  expect(await page.locator('a').evaluateAll(nodes=>nodes.every(node=>!node.getAttribute('href')?.includes('_source/')))).toBeTruthy();
  await noOverflow(page);expect(errors).toEqual([]);expect(external).toEqual([]);
 }finally{await context.close();}
});
for(const [size,viewport,theme]of [['desktop',{width:1440,height:1000},'dark'],['mobile',{width:390,height:844},'light']]){
 test(`file protocol offline ${size}: current plugin SDK guide describes supported contracts`,async({browser})=>{
  const{context,page,errors,external,capture}=await setup(browser,viewport,theme,{offline:true});
  try{
   await page.goto(pathToFileURL(path.join(SITE,'development/plugin-sdk.html')).href);
   const source=page.locator('.prose');
   await expect(source).toContainText('Write a ScriptNeko plugin');
   const sdk=hostSdkVersion();
   await expect(source).toContainText('SDK '+sdk);
   await expect(source).toContainText('Which API version applies?');
   await expect(source).not.toContainText('# Publiczne SDK');
   await expect(source).not.toContainText('Author migration from API 1.0');
   await expect(page.locator('.source-code')).toHaveCount(0);
   await expect(page.locator('.prose script')).toHaveCount(0);
   await expect(page.locator('header.site-header')).toBeVisible();await noOverflow(page);
   await capture({path:path.join(SHOTS,`sdk-source-${size}-${theme}.png`)});
   expect(errors).toEqual([]);expect(external).toEqual([]);
  }finally{await context.close();}
 });
}
for(const [size,viewport,theme]of [['desktop',{width:1440,height:1000},'dark'],['mobile',{width:390,height:844},'light']]){
 test(`file protocol offline ${size}: plugin author tutorials, reference and downloads`,async({browser})=>{
  const{context,page,errors,external,capture}=await setup(browser,viewport,theme,{offline:true});
  try{
   await page.goto(pathToFileURL(path.join(SITE,'development/plugin-sdk.html')).href);
   await page.locator('.prose a[href="plugin-tutorial.html"]').first().click();
   await expect(page.locator('h1')).toContainText('Your first plugin');
   const code=page.locator('pre').filter({hasText:'def setup(context):'}).first();
   await code.getByRole('button',{name:'Copy code block'}).click();
   expect(await page.evaluate(()=>window.__docsCopied)).toContain('context.register_provider(generate)');
   await noOverflow(page);
   await page.goto(pathToFileURL(path.join(SITE,'development/game-plugin-tutorial.html')).href);
   await expect(page.locator('.prose')).toContainText('python tutorial_roundtrip.py');
   await expect(page.locator('.prose')).toContainText('Build installable ZIPs');
   await noOverflow(page);
   await page.goto(pathToFileURL(path.join(SITE,'development/browser-sdk.html')).href);
   await expect(page.locator('.prose')).toContainText('ScriptNeko.register');
   await expect(page.locator('.prose')).toContainText('Durable writes and command journals');
   await expect(page.locator('.prose a[href$="downloads/source/docs/plugin-sdk.d.ts"]')).toHaveCount(1);
   await noOverflow(page);
   await page.goto(pathToFileURL(path.join(SITE,'development/sdk-reference.html')).href);
   await expect(page.locator('h1')).toContainText('Public SDK reference');
   await expect(page.locator('.prose')).toContainText('TranslationRequest');
   await expect(page.locator('.prose')).toContainText('Local device client');
   await noOverflow(page);
   await capture({path:path.join(SHOTS,`plugin-author-reference-${size}-${theme}.png`)});
   await page.locator('[data-search-open]').click();await page.locator('#search-input').fill('first plugin');
   await expect(page.locator('#search-results a[href$="development/plugin-tutorial.html"]').first()).toBeVisible();
   expect(errors).toEqual([]);expect(external).toEqual([]);
  }finally{await context.close();}
 });
}
test('mobile manual remains navigable with JavaScript disabled',async({browser})=>{
 const context=await browser.newContext({viewport:{width:390,height:844},javaScriptEnabled:false});const page=await context.newPage();
 try{await page.goto(ORIGIN+'/');await expect(page.locator('.sidebar')).toBeVisible();await page.locator('.sidebar summary').filter({hasText:'AI and live translation'}).click();await page.locator('.sidebar').getByRole('link',{name:'Madman',exact:true}).click();await expect(page.locator('h1').first()).toContainText('Madman');await noOverflow(page);}finally{await context.close();}
});
test('320px navigation keeps keyboard focus inside the open drawer',async({browser})=>{
 const{context,page,errors,external,capture}=await setup(browser,{width:320,height:760},'light');
 try{await page.goto(ORIGIN+'/');await noOverflow(page);const toggle=page.getByRole('button',{name:'Open navigation'});await toggle.click();await expect(toggle).toHaveAttribute('aria-expanded','true');expect(await page.locator('.reading-layout').evaluate(node=>node.inert)).toBeTruthy();for(let i=0;i<14;i++){await page.keyboard.press('Tab');expect(await page.evaluate(()=>document.activeElement.matches('.mobile-menu')||Boolean(document.activeElement.closest('.sidebar')))).toBeTruthy();}await page.keyboard.press('Escape');await expect(toggle).toBeFocused();expect(await page.locator('.reading-layout').evaluate(node=>node.inert)).toBeFalsy();await capture({path:path.join(SHOTS,'manual-mobile-320-light.png')});expect(errors).toEqual([]);expect(external).toEqual([]);}finally{await context.close();}
});

test('offline cover links the complete edition and search reaches the end of the SDK',async({browser})=>{
 const {context,page,errors,external}=await setup(browser,{width:1366,height:768},'dark',{offline:true});
 try {
  for(const [directory,nav] of [['user-site','navigation.user.json'],['site','navigation.json']]){
   const sections=JSON.parse(fs.readFileSync(path.join(ROOT,'docs/en',nav),'utf8')).sections;
   const paths=sections.flatMap(s=>s.pages.map(p=>p.path.replace(/\.md$/,'.html')));
   await page.goto(pathToFileURL(path.join(ROOT,'docs',directory,'index.html')).href);
   expect(await page.locator('.guide-index a').evaluateAll(as=>as.map(a=>a.getAttribute('href')))).toEqual(paths);
   await expect(page.locator('.cover-content li svg')).toHaveCount(3);
   const download=page.getByRole('link',{name:/^Download ScriptNeko on GitHub/});
   await expect(download).toBeVisible();
   await expect(download).toHaveAttribute('href','https://github.com/DevScriptNeko/ScriptNeko');
   await expect(download).toHaveAttribute('target','_blank');
   await noOverflow(page);
  }
  await page.keyboard.press('/');
  await page.locator('#search-input').fill('scriptNekoOperationId');
  await page.locator('#search-results a').first().click();
  expect(new URL(page.url()).hash).toBe('#browser-http-client-and-errors');
  await expect(page.locator('h2:target')).toBeVisible();
  expect(errors).toEqual([]);expect(external).toEqual([]);
 } finally {await context.close();}
});

test('offline game compatibility filters, deep links and reset', async ({browser}) => {
 const {context:ctx,page,errors,external}=await setup(browser,{width:1280,height:720},'light',{offline:true});
 try {
  const games = page.locator('#game-list tbody tr');
  const current = page.locator('#game-list tbody tr:visible');
  for(const directory of ['site','user-site']){
   await page.goto(pathToFileURL(path.join(ROOT,'docs',directory,'index.html')).href);
   const studio=await page.locator('.home-cta').count()>0;
   await expect(page.locator('.cover-copy p:last-child a')).toHaveText(studio?['Get started','Download','Discord','Watch video']:['Download','Get started','Game compatibility','Join Discord','Watch video']);
   await expect(page.locator('a[href$="manual-source.zip"]')).toHaveCount(0);
   await expect(page.locator('.cover-title')).toHaveText('Game localization.Beautifully simple.');
   const download=page.locator('.cover-copy .cover-download');
   await expect(download).toHaveAttribute('href','https://github.com/DevScriptNeko/ScriptNeko');
   if(studio)await expect(page.locator('.header-actions .download-link')).toHaveCount(0);
   await expect(download).toHaveAttribute('target','_blank');
   await expect(page.locator('.cover-copy a[href$="installation.html"]')).toBeVisible();
   const video = page.locator('.cover-copy a.video-link');
   await expect(video).toHaveAttribute('href','https://www.youtube.com/watch?v=ycCpbX0tPII');
   await expect(video).toHaveAttribute('target','_blank');
   await expect(video).toHaveAttribute('rel',/noopener/);
   const invitation = page.locator(studio?'.home-nav a[href^="https://discord.gg/"]':'.cover-copy a.discord-link');
   await expect(invitation).toHaveText(studio?'Discord ↗':'Join Discord');
   await expect(invitation).toHaveAttribute('href', /^https:\/\/discord\.gg\/[a-zA-Z0-9_-]+$/);
   await expect(invitation).toHaveAttribute('target', '_blank');
   const inviteUrl = await invitation.getAttribute('href');
   for (const width of [320, 760, 1000, 1001, 1024, 1161, 1210, 1211, 1224, 1366]) {
    await page.setViewportSize({width,height:820});
    const rows = await page.locator('.cover-copy p:last-child a').evaluateAll(as=>new Set(as.map(a=>a.offsetTop)).size);
    if(!studio)expect(rows).toBe(width <= 1000 ? 3 : width <= 1210 ? 2 : 1);
    for(const action of await page.locator('.cover-copy p:last-child a').all())await expect(action).toBeVisible();
    await noOverflow(page);
   }
   await page.locator(studio?'.task-help a[href$="game-compatibility.html"]':'.cover-copy a[href$="game-compatibility.html"]').click();
   for(const removed of ['natsume-yujincho','steam-app-412830']){
    await expect(page.locator('#'+removed+', a[href$="#'+removed+'"]')).toHaveCount(0);
   }
   await expect(page.locator('#steam-3344960')).toContainText('Natsume');
   await expect(page.locator('#steam-412830')).toContainText('STEINS;GATE');
   await expect(page.locator('#game-list tr[id^="standalone-"]').first()).toBeVisible();
   await expect(page.locator('a[href$="manual-source.zip"]')).toHaveCount(0);
   await expect(page.locator('.page-footer .discord-link')).toHaveAttribute('href', inviteUrl);
   const listed = await games.count();
   const verified = await page.locator('#game-list tr[data-state=verified]').count();
   const partial = await page.locator('#game-list tr[data-state=partial]').count();
   expect(verified).toBeGreaterThan(0);
   expect(partial).toBeGreaterThan(0);
   expect(listed).toBe(verified + partial);
   await expect(page.locator('#game-list [data-scope]')).toHaveText(['All '+listed,'Verified '+verified,'Partial '+partial]);
   await expect(page.locator('#game-list')).not.toContainText('Unverified');
   await expect(page.locator('#game-count')).toHaveText(listed+' games');
   await page.locator('[data-scope=partial]').click();
   await expect(current).toHaveCount(partial);
   await page.locator('[data-scope=all]').click();
   await expect(current).toHaveCount(listed);
   for(const width of [320,375,800,1024,1366]){
    await page.setViewportSize({width,height:800});
    await noOverflow(page);
   }
   const game = page.locator('tr[data-state="verified"][data-video="1"]').first();
   const id = (await game.getAttribute('id')).slice(6);
   await page.locator('[data-scope=verified]').click();
   await page.locator('#game-video').check();
   await page.locator('.game-search input').fill('App ID '+id);
   await expect(game).toBeVisible();
   expect(await current.evaluateAll(rows=>rows.every(r=>r.dataset.state==='verified'&&r.dataset.video==='1'))).toBe(true);
   await page.locator('.game-search input').fill('No such game 0000000000');
   await expect(current).toHaveCount(0);
   await page.locator('.game-empty button').click();
   await expect(current).toHaveCount(await games.count());
   await page.keyboard.press('Control+k');
   await page.locator('#search-input').fill(id);
   await page.locator('#search-results a[href$="#steam-'+id+'"]').first().click();
   await expect(page.locator('tr:target')).toHaveAttribute('id','steam-'+id);
  }
  expect(errors).toEqual([]);expect(external).toEqual([]);
 } finally {await ctx.close();}
});

test('offline library and translator paths, illustrated zoom and separate practice file', async ({browser}) => {
 const {context,page,errors,external}=await setup(browser,{width:390,height:844},'light',{offline:true});
 try {
  for (const edition of ['site','user-site']) {
   const url=file=>pathToFileURL(path.join(ROOT,'docs',edition,file)).href;
   await page.goto(url('index.html'));
   const route=page.locator('.reading-paths a');
   await route.filter({hasText:'new to ScriptNeko'}).click();
   await expect(page.locator('.prose h1')).toContainText('Steam');
   await expect(page.locator('.prose')).not.toContainText('JSON');
   await expect(page.locator('#screen-library-ready')).toHaveCount(0);
   for(const shot of ['harbor-create','harbor-check','harbor-line','player-actions','player-apply','player-ready']){
    const img=page.locator('#screen-'+shot+' img');
    await checkGuideImage(img);
   }
   await noOverflow(page);
   await page.goto(url('index.html'));
   await route.filter({hasText:'a translator'}).click();
   for(const shot of ['shared-sign-in','shared-editor','shared-guest']){
    const img=page.locator('#screen-'+shot+' img');
    await checkGuideImage(img);
   }
   if(edition==='user-site'){
    await page.locator('#screen-shared-editor a').click();
    const modal=page.locator('#screen-viewer');
    await expect(modal.locator('.walk-pins circle')).toHaveCount(3);
    await modal.locator('[data-do="zoom"]').click();
    await expect(modal.locator('.picture-stage')).toHaveClass(/zoomed/);
    await page.keyboard.press('ArrowRight');
    await expect(modal.locator('img')).toHaveAttribute('src',/shared-guest[.]png$/);
    await expect(modal.locator('.walk-pins circle')).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(modal).not.toBeVisible();
   }
   await noOverflow(page);
   await page.goto(url('features/import-json.html'));
   const download=page.waitForEvent('download');
   await page.locator('a[download="moon-archive.json"]').click();
   const file=await download;
   expect(file.suggestedFilename()).toBe('moon-archive.json');
   expect(fs.readFileSync(await file.path())).toEqual(fs.readFileSync(path.join(ROOT,'docs/en/examples/moon-archive.json')));
   expect(page.url()).toBe(url('features/import-json.html'));
  }
  expect(errors).toEqual([]);expect(external).toEqual([]);
 } finally {await context.close();}
});

test('the full guide links every screenshot and technical overview offline',async({browser})=>{
 const {context,page,errors,external}=await setup(browser,{width:390,height:844},'light',{offline:true});
 try{
  const url=file=>pathToFileURL(path.join(SITE,file)).href;
  const shots=JSON.parse(fs.readFileSync(path.join(ROOT,'illustrated/shots.json'),'utf8'));
  const manifest=JSON.parse(fs.readFileSync(path.join(SITE,'build.json'),'utf8'));
  expect(manifest.screenshot_count).toBe(shots.length);
  const chapters=new Set(shots.map(shot=>shot.chapter));
  const routes=JSON.parse(fs.readFileSync(path.join(ROOT,'illustrated/routes.json'),'utf8'));
  const nav=JSON.parse(fs.readFileSync(path.join(ROOT,'docs/en/navigation.json'),'utf8'));
  for(const entry of nav.sections.flatMap(section=>section.pages)){
   const chapter=path.basename(entry.path,'.md');
   expect(chapters.has(chapter)||Object.hasOwn(routes,chapter),entry.path).toBeTruthy();
  }
  await page.goto(url('index.html'));
  await page.locator('.tour-row [data-shot]').click();
  const viewer=page.locator('#screen-viewer');
  await expect(viewer.locator('.picture-position')).toHaveText(`1 / ${shots.length}`);
  await expect(viewer.locator('img')).toHaveAttribute('src','assets/screens/'+shots[0].id+'.png');
  const picker=viewer.getByRole('combobox',{name:'Jump to a chapter'});
  await expect(picker.locator('option')).toHaveCount(chapters.size);
  const first=shots.findIndex(shot=>shot.chapter==='small-screens');
  await picker.selectOption(String(first));
  await expect(viewer.locator('img')).toHaveAttribute('src','assets/screens/'+shots[first].id+'.png');
  await viewer.locator('img').evaluate(img=>img.decode());
  expect(await viewer.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
  await viewer.getByRole('link',{name:/Open guide/}).click();
  await expect(page.locator('#screen-'+shots[first].id)).toBeVisible();
  await page.goto(url('operations/backups-and-updates.html'));
  await page.locator('.chapter-map a').last().click();
  await expect(page.locator('h2:target')).toHaveText(/Restore safely/);
  await noOverflow(page);
  expect(errors).toEqual([]);expect(external).toEqual([]);
 }finally{await context.close();}
});

test('offline live translation preview, guide and editable recording in both editions',async({browser})=>{
 const {context,page,errors,external}=await setup(browser,{width:390,height:844},'light',{offline:true});
 try{
  for(const edition of ['site','user-site']){
   const url=file=>pathToFileURL(path.join(ROOT,'docs',edition,file)).href;
   await page.goto(url('index.html'));
   await page.locator('.live-preview').click();
   const live=page.locator('#screen-viewer');
   await expect(live.locator('img')).toHaveAttribute('src',/luna-tooltip[.]png$/);
   await live.locator('.picture-text a').click();
   await expect(page.locator('#screen-luna-tooltip')).toBeVisible();
   await noOverflow(page);
   await page.goto(url('features/screen-ocr.html'));
   const download=page.waitForEvent('download');
   await page.locator('a[download="moon-archive.ocr.json"]').click();
   const file=await download;
   expect(file.suggestedFilename()).toBe('moon-archive.ocr.json');
   expect(fs.readFileSync(await file.path())).toEqual(fs.readFileSync(path.join(ROOT,'docs/en/examples/moon-archive.ocr.json')));
   expect(page.url()).toBe(url('features/screen-ocr.html'));
   await noOverflow(page);
   for(const [chapter,shot] of [['game-detection','vn-result'],['export-and-patch','renpy-language']]){
    await page.goto(url('features/'+chapter+'.html'));
    const img=page.locator('#screen-'+shot+' img');
    await checkGuideImage(img);
    await noOverflow(page);
   }
  }
  expect(errors).toEqual([]);expect(external).toEqual([]);
 }finally{await context.close();}
});

test('complete animated ScriptNeko logo and task search in both editions',async({browser})=>{
 const artwork=source=>[...source.matchAll(/<path\b[^>]*\bd="([^"]+)"/g)].map(m=>m[1]).sort();
 const original=artwork(fs.readFileSync(path.join(ROOT,'appearance/neko/logo-mascot.svg'),'utf8'));
 expect(original.length).toBeGreaterThan(20);
 const {context,page,errors,external}=await setup(browser,{width:1366,height:850},'light',{offline:true});
 try {
  for(const edition of ['site','user-site']){
   const base=path.join(ROOT,'docs',edition);
   const logo=fs.readFileSync(path.join(base,'assets/logo.svg'),'utf8');
   expect(artwork(logo)).toEqual(original);
   expect(logo).toContain('@keyframes');
   expect(logo).toContain('prefers-reduced-motion');
   await page.goto(pathToFileURL(path.join(base,'index.html')).href);
   for(const selector of ['.brand img','.cover-inner img']){
    const image=page.locator(selector);
    await expect(image).toHaveAttribute('src','assets/logo.svg');
    await image.evaluate(el=>el.decode());
   }
   await page.locator('[data-search-open]').click();
   for(const [phrase,anchor] of [
    ['I have a folder','choose-the-right-source'],['Natsume','steam-3344960'],['412830','steam-412830'],
    ['chat','human-chat'],['chat with a teammate','human-chat'],['send a message','human-chat'],
    ['play my translation','apply-translation-to-your-game'],['run game','apply-translation-to-your-game'],
    ['launch game','apply-translation-to-your-game'],['create patch','create-a-patch-for-players'],
    ['patch','choose-the-right-output'],['share my translation','choose-the-right-output'],
    ['OCR','start-translating'],['Install Tesseract','install-tesseract-and-add-a-language'],
    ['Add area','add-a-choice-area'],['Japanese OCR','read-japanese-text'],
    ['connect to Luna','record-directly-from-luna'],['.snocr','play-a-translation'],
    ['without a profile','scan-your-game'],['XP3','check-an-xp3-archive'],
    ['Ren’Py','add-a-language-in-renpy'],['ocr.json','continue-in-scriptneko-and-share-a-zip'],
    ['install patch','install-a-player-patch'],['uninstall patch','remove-a-player-patch']
   ]){
    await page.locator('#search-input').fill(phrase);
    await expect(page.locator('#search-results a').first(),phrase).toHaveAttribute('href',new RegExp('#'+anchor+'$'));
   }
   await page.keyboard.press('Escape');
   await expect(page.locator('#search-dialog')).not.toBeVisible();
   await page.locator('.task-help a[href$="#human-chat"]').click();
   await expect(page.locator('h2:target')).toHaveText(/Human chat/);
   for(const id of ['team-conversation','team-jump']){
    const image=page.locator('#screen-'+id+' img');
    await checkGuideImage(image);
   }
   await page.goto(pathToFileURL(path.join(base,'features/export-and-patch.html')).href);
   expect(await page.locator('#screen-library-ready').evaluate(e=>{
    const headings=[...document.querySelectorAll('.prose h2')];
    return headings.filter(h=>h.compareDocumentPosition(e)&Node.DOCUMENT_POSITION_FOLLOWING).at(-1)?.id;
   })).toBe('download-files');
  }
  expect(errors).toEqual([]);expect(external).toEqual([]);
 } finally {await context.close();}
});
