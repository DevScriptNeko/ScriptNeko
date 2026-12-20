'use strict';
const {test,expect,openWorkspaceNavigation}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;

test('sidebar preference before deferred navigation loads prevents expanded frames across pages',async({page})=>{
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.setViewportSize({width:1280,height:800});
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
 await page.addInitScript(()=>{
  window.sidebarFrameWidths=[];
  function sample(){const sidebar=document.getElementById('v3-sidebar');if(sidebar){const width=Math.round(sidebar.getBoundingClientRect().width);if(width)window.sidebarFrameWidths.push(width);}requestAnimationFrame(sample);}
  requestAnimationFrame(sample);
 });
 expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');
 await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
 const id=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
 await page.locator('#v3-sidebar-collapse').click();
 await expect(page.locator('#v3-sidebar-collapse')).toHaveAttribute('aria-expanded','false');
 let release;
 await page.route('**/static/workspace-navigation.js',async route=>{await new Promise(resolve=>release=resolve);await route.fallback();});
 for(const path of ['/','/editor/Fixture/?project_id='+id+'#tab=editor','/']){
  try{
   await page.goto(origin+path,{waitUntil:'commit'});
   await expect(page.locator('#v3-sidebar')).toBeVisible();
   await expect.poll(()=>page.evaluate(()=>window.sidebarFrameWidths.length)).toBeGreaterThanOrEqual(3);
   // The project theme scales reference metrics to the viewport; home and
   // project pages need not use the same physical compact width. Every sampled
   // frame must nevertheless retain that page's compact width before JS loads.
   const compactWidth=Math.round((await page.locator('#v3-sidebar').boundingBox()).width);
   expect(compactWidth).toBeGreaterThanOrEqual(44);expect(compactWidth).toBeLessThanOrEqual(90);
   expect(await page.evaluate(width=>window.sidebarFrameWidths.every(value=>value===width),compactWidth)).toBe(true);
   // The renderer must be narrow while the deferred presenter is still absent.
   expect(await page.evaluate(()=>typeof ScriptNekoWorkspace)).toBe('undefined');
  }finally{release?.();release=null;}
  await expect(page.locator('#v3-sidebar-collapse')).toHaveAttribute('aria-expanded','false');
  const sidebarWidth=(await page.locator('#v3-sidebar').boundingBox()).width;
  expect(await page.locator('.v3-main').evaluate(node=>parseFloat(getComputedStyle(node).marginLeft))).toBeCloseTo(sidebarWidth,0);
  if(path!=='/')await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
 }
 await page.unroute('**/static/workspace-navigation.js');
 // The compact desktop preference must not shrink the independent mobile drawer.
 await page.setViewportSize({width:390,height:844});await openWorkspaceNavigation(page);
 expect((await page.locator('#v3-sidebar').boundingBox()).width).toBeGreaterThan(200);
 expect(errors).toEqual([]);
});
