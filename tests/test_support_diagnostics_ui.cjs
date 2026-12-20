'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {openGlobalSettings,globalSection}=require('./settings_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20393';
const endpoint='/api/v1/operations/support';
async function login(page){
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
 await page.goto(origin+'/__fixture_login?user=1');await page.goto(origin+'/');
 await openGlobalSettings(page);await globalSection(page,'diagnostics');
 await expect(page.locator('#support-create')).toBeEnabled();
}
for(const width of [1440,390])test('admin passive report, private ZIP and light/dark layout at '+width,async({page},testInfo)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const commands=[];page.on('request',request=>{if(request.url().endsWith(endpoint+'/reports')&&request.method()==='POST')commands.push(request.postDataJSON());});
 await login(page);await expect(page.locator('#support-translation')).not.toBeChecked();
 await expect(page.locator('#support-local-port')).not.toBeChecked();
 await page.locator('#support-create').click();await expect(page.locator('#support-download')).toBeEnabled();
 expect(commands).toHaveLength(1);expect(commands[0].checks).toEqual({local_port:false,translation:false});expect(commands[0].confirm_cost).toBe(false);
 await expect(page.locator('#support-check-results')).toContainText('Database and migrations');
 await expect(page.locator('#support-check-results')).toContainText('Needs an external check');
 await page.locator('#support-report-details > summary').click();await expect(page.locator('#support-report-preview')).toContainText('"raw_logs": false');
 await expect(page.locator('#support-report-preview')).not.toContainText('legacy-test-key');
 const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#support-download').click()]);
 expect(download.suggestedFilename()).toBe('scriptneko-support-report.zip');expect(await download.failure()).toBeNull();
 await download.saveAs(testInfo.outputPath('support-report.zip'));
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;localStorage.setItem('gtr_theme',theme);},theme);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:testInfo.outputPath('diagnostics-'+theme+'-'+width+'.png'),fullPage:true});
 }
 expect(errors).toEqual([]);
});
test('paid checkbox is explicit and lost ACK reload never submits automatically',async({page})=>{
 const commands=[];let lose=true;const receipt={success:true,id:'a'.repeat(32),state:'completed',created_at:1000,expires_at:4600,
  report:{report_version:1,checks:{translation:{status:'passed',code:'translation_contract_passed'}}}};
 await page.route('**'+endpoint+'/reports',async route=>{
  commands.push(route.request().postDataJSON());if(lose){lose=false;return route.abort('connectionfailed');}
  receipt.operation_id=commands[commands.length-1].operation_id;
  return route.fulfill({status:202,json:receipt});
 });
 await login(page);await page.locator('#support-translation').check();await expect(page.locator('#support-create')).toBeDisabled();
 expect(commands).toHaveLength(0);await page.locator('#support-confirm-cost').check();await page.locator('#support-create').click();
 await expect(page.locator('#support-diagnostics-status')).toContainText('request outcome is unknown');expect(commands).toHaveLength(1);
 await page.reload();await openGlobalSettings(page);await globalSection(page,'diagnostics');
 await expect(page.locator('#support-create')).toHaveText('Retry the same request');expect(commands).toHaveLength(1);
 await page.locator('#support-create').click();await expect(page.locator('#support-download')).toBeEnabled();
 expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);expect(commands[0].confirm_cost).toBe(true);
});
