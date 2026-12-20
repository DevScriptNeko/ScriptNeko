"use strict";
const {test,expect}=require('@playwright/test');
test('first-run account, language and palette wizard stays compact and creates only one owner',async({page,request},info)=>{
 const origin=process.env.SCRIPTNEKO_SETUP_UI_ORIGIN||'http://127.0.0.1:20586';
 const errors=[],requests=[];page.on('pageerror',error=>errors.push(error.message));page.on('request',request=>requests.push(request.url()));
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
 const fixture=await(await request.get(origin+'/__setup_fixture')).json();expect(fixture.fixture).toBe(true);
 await page.goto(origin+'/setup#token='+fixture.token);await expect(page.locator('#installation-setup-form')).toBeVisible();expect(new URL(page.url()).hash).toBe('');
 await expect(page.locator('#setup-heading')).toHaveText('Welcome to ScriptNeko');
 await expect(page.locator('html')).toHaveAttribute('data-theme','light');
 await expect(page.locator('#setup-language')).toBeVisible();
 await expect(page.locator('#setup-login,.sn-setup-footnote')).toHaveCount(0);
 const mark=page.locator('.sn-setup-brand img');
 await expect(mark).toHaveAttribute('src',/favicon\.svg\?v=full-logo1$/);
 await mark.evaluate(img=>img.decode());
 for(const viewport of[{width:1366,height:720},{width:390,height:844}]){
  await page.setViewportSize(viewport);
  expect(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1)).toBe(true);
 }
 await page.locator('#setup-language').selectOption('pl');await expect(page.locator('html')).toHaveAttribute('lang','pl');
 await page.locator('#setup-language').selectOption('en');
 await page.locator('#setup-username').fill('setup-fixture-owner');await page.locator('#setup-password').fill('synthetic setup passphrase');await page.locator('#setup-confirm').fill('synthetic setup passphrase');
 await page.locator('#setup-next').click();await expect(page.locator('#setup-preferences')).toBeVisible();
 const observations=[];const languages=(process.env.SCRIPTNEKO_SETUP_UI_LANGUAGES||'en,pl').split(',').filter(Boolean);const rtl=new Set(['ar','fa','ur','pa-Arab','he','ps','sd']);
 for(const language of languages){
  await expect(page.locator('#setup-language')).toBeHidden();
  await page.locator('#setup-back').click();await expect(page.locator('#setup-language')).toBeVisible();
  await expect(page.locator('select[name=language]')).toHaveCount(1);
  await page.locator('#setup-language').selectOption(language);await expect(page.locator('html')).toHaveAttribute('lang',language);
  await page.locator('#setup-next').click();await expect(page.locator('#setup-language')).toBeHidden();
  await expect(page.locator('#setup-palette')).toBeFocused();
  for(const mode of['light','dark'])for(const viewport of[{width:1440,height:940},{width:390,height:844}]){
  await page.setViewportSize(viewport);await expect(page.locator('html')).toHaveAttribute('dir',rtl.has(language)?'rtl':'ltr');await page.locator('#setup-mode').selectOption(mode);await page.locator('#setup-palette').selectOption('ocean');await expect(page.locator('#setup-status')).toBeEmpty();expect(await page.locator('.sn-setup-preview').evaluate(n=>n.style.getPropertyValue('--preview-bg'))).toBe(mode==='light'?'#eff6fb':'#0d1926');
  const row=await page.locator('.sn-setup-card').evaluate(node=>{const box=node.getBoundingClientRect();return{x:box.x,right:box.right,width:box.width,bottom:box.bottom,viewport:innerWidth,scrollWidth:document.documentElement.scrollWidth,clientWidth:document.documentElement.clientWidth};});
  expect(row.x).toBeGreaterThanOrEqual(-1);expect(row.right).toBeLessThanOrEqual(viewport.width+1);expect(row.scrollWidth).toBeLessThanOrEqual(row.clientWidth+1);observations.push({language,mode,viewport,...row});
  expect(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1)).toBe(true);
  if((viewport.width===1440&&mode==='dark')||(viewport.width===390&&mode==='light'))await page.screenshot({path:info.outputPath(language+'-'+mode+'-'+viewport.width+'.png')});
  }
 }
 await info.attach('layouts',{body:JSON.stringify(observations,null,2),contentType:'application/json'});
 await page.setViewportSize({width:1440,height:940});await page.locator('#setup-create').click();await expect(page).toHaveURL(origin+'/');
 const session=await(await page.request.get(origin+'/api/v1/session')).json();expect(session.authenticated).toBe(true);expect(session.user.role).toBe('admin');expect(session.user.username).toBe('setup-fixture-owner');
 expect((await page.request.get(origin+'/api/v1/setup',{headers:{'X-ScriptNeko-Setup':fixture.token}})).status()).toBe(403);
 expect(requests.some(url=>new URL(url).searchParams.has('token'))).toBe(false);expect(errors).toEqual([]);
});
