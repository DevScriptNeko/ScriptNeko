'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20422';
for(const [width,language,theme] of [[1280,'pl','dark'],[390,'en','light']])test('preset explanations follow real configuration and preset changes at '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:900});
 await page.addInitScript(({language,theme})=>{localStorage.setItem('gtr_lang',language);localStorage.setItem('gtr_theme',theme);},{language,theme});
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
 const paid=[];page.on('request',request=>{if(request.method()==='POST'&&/\/ai-team\/runs$/.test(request.url()))paid.push(request.url());});
 expect((await page.request.get(origin+'/__fixture_login?user=1',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());await projectTab(page,'translator');await page.locator('#ai-team-tab').click();
 await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 if(await page.locator('#ai-team-demo-preview').isVisible())await page.locator('#ai-team-demo-return').click();
 await expect(page.locator('#ai-team-preset')).toBeEnabled();
 await page.locator('.sn-ai-team-presets > summary').click();
 const descriptions=page.locator('[data-team-preset-description]');await expect(descriptions).toHaveCount(3);
 await expect(page.locator('[data-team-preset-description="review_existing"]')).toHaveClass(/is-active/);
 for(const preset of ['fast_translation','full_localization','review_existing']){
  await page.locator('#ai-team-preset').selectOption(preset);
  await expect(page.locator('[data-team-preset-description="'+preset+'"]')).toHaveClass(/is-active/);
  await expect(page.locator('[data-team-preset-description].is-active')).toHaveCount(1);
  await expect(page.locator('[data-role-enabled="coordinator"]')).not.toBeChecked();
 }
 await expect(page.locator('.sn-ai-team-presets')).not.toContainText('aiTeam.');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 expect(paid).toEqual([]);
 await page.locator('.sn-ai-team-presets').screenshot({path:info.outputPath('presets-'+width+'-'+language+'.png')});
});
