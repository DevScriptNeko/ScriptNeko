"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const previewPattern='**/api/v1/projects/*/translation-previews';
const tab=projectTab;
const status=page=>page.locator('#v3-preview-status');
const translation=page=>page.locator('#v3-preview-result');
const button=page=>page.locator('#v3-preview-translate');
const projectLauncher=page=>page.locator('.project-section[data-folder="Fixture"] a[data-card-entry]');
async function projectListReady(page) {
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  await expect(projectLauncher(page)).toBeVisible();
}
async function settings(page,path='/') {
  await page.goto(origin+path);
  await projectListReady(page);
  await projectLauncher(page).focus();await page.keyboard.press('Enter');
  await page.waitForFunction(()=>document.documentElement.dataset.editorReady==='true');
  await projectTab(page,'settings',{keyboard:true});
  await projectSettingsSection(page,'translation',{keyboard:true});
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
  await page.evaluate(()=>I18N.setLang('en'));
}
async function start(page,path='/') {
  await page.setViewportSize({width:320,height:844});
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await handleDialogs(page, dialog=>dialog.accept());
  await page.goto(origin+'/__fixture_login');await settings(page,path);
  await page.locator('#v3-preview-key').fill('54.660');
  await page.locator('#v3-preview-sample').click();
  await expect(page.locator('#v3-preview-source')).toHaveValue('Hot outside');
  await expect(button(page)).toBeEnabled();
}
function result(route,text='<literal> Result') {
  const body=route.request().postDataJSON();
  return {success:true,project_id:new URL(route.request().url()).pathname.split('/')[4],request_id:body.request_id,
    configuration_revision:body.revision,source_id:body.line.id,provider:body.provider || 'deepseek',
    source_locale:body.source_locale,target_locale:body.target_locale,translation:text};
}
for(const path of ['/', '/translator/Fixture/']) test('preview uses v1 and literal result on mobile '+path,async({page},info)=>{
  await start(page,path);let calls=0;
  await page.route(previewPattern,route=>{calls++;const body=route.request().postDataJSON();
    expect(Object.keys(body.line).sort()).toEqual(['gender','id','speaker','text']);expect(body.line.gender).toBe('N');
    return route.fulfill({json:result(route)});
  });
  await button(page).click();await expect(translation(page)).toHaveValue('<literal> Result');
  expect(calls).toBe(1);await expect(translation(page).locator('literal')).toHaveCount(0);
  for(const theme of ['dark','light']) {
    await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await translation(page).scrollIntoViewIfNeeded();await page.screenshot({path:info.outputPath('preview-'+theme+'.png'),animations:'disabled'});
  }
});
test('editing draft during a held call discards even a valid late result',async({page})=>{
  await start(page);let release,held=false,calls=0;
  try {
    await page.route(previewPattern,async route=>{calls++;held=true;await new Promise(resolve=>release=resolve);await route.fulfill({json:result(route,'OBSOLETE')});});
    await button(page).click();await expect.poll(()=>held).toBe(true);
    await expect(button(page)).toBeDisabled();await button(page).evaluate(element=>element.click());expect(calls).toBe(1);
    await page.locator('#v3-config-preset').selectOption('custom');await page.locator('#v3-config-prompt').fill('Changed preview draft');
    const response=page.waitForResponse(response=>response.url().includes('/translation-previews'));release();await response;
    await expect(button(page)).toBeEnabled();await expect(translation(page)).not.toHaveValue('OBSOLETE');
    await expect(status(page)).not.toHaveText(/Translating/);
  } finally {release?.();}
});
test('invalid acknowledgement and lost response show a cost warning without retry',async({page})=>{
  await start(page);let calls=0;
  await page.route(previewPattern,route=>{calls++;return route.fulfill({json:{...result(route,'UNCONFIRMED'),request_id:'wrong'}});},{times:1});
  await button(page).click();await expect(status(page)).toContainText(/charge|cost/);await expect(translation(page)).not.toHaveValue('UNCONFIRMED');expect(calls).toBe(1);
  await page.route(previewPattern,route=>{calls++;return route.abort();},{times:1});
  await button(page).click();await expect(status(page)).toContainText(/charge|cost/);await expect(button(page)).toBeEnabled();expect(calls).toBe(2);
});
test('closing and reopening settings rejects a response owned by the old panel lifetime',async({page})=>{
  await start(page);let release,held=false;
  try {
    await page.route(previewPattern,async route=>{held=true;await new Promise(resolve=>release=resolve);await route.fulfill({json:result(route,'OLD_DIALOG')});});
    await button(page).click();await expect.poll(()=>held).toBe(true);await tab(page,'editor');await tab(page,'settings');
    await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
    const response=page.waitForResponse(response=>response.url().includes('/translation-previews'));release();await response;
    await expect(button(page)).toBeEnabled();await expect(translation(page)).not.toHaveValue('OLD_DIALOG');
  } finally {release?.();}
});
async function keyboardStart(page,path,width) {
  await start(page,path);await page.setViewportSize({width,height:844});await page.bringToFront();
  await page.locator('#v3-preview-key').focus();await page.keyboard.press('Shift+Tab');await expect(page.locator('#v3-config-reload')).toBeVisible();
  for(const id of ['v3-preview-engine','v3-preview-key','v3-preview-source','v3-preview-result'])await expect(page.locator('#'+id)).toHaveAccessibleName(/.+/);
  await page.locator('#v3-preview-key').focus();await page.keyboard.press('Tab');await expect(page.locator('#v3-preview-engine')).toBeFocused();
  await page.keyboard.press('Tab');const sample=page.locator('#v3-preview-sample');await expect(sample).toBeFocused();
  await page.keyboard.press('Enter');await expect(sample).toBeEnabled();await expect(sample).toBeFocused();
  await expect(page.locator('#v3-preview-source')).toHaveValue('Hot outside');await page.keyboard.press('Tab');await expect(button(page)).toBeFocused();
}
for(const path of ['/', '/translator/Fixture/'])for(const width of [390,1280])test(`preview keyboard: failure, explicit new call and project navigation ${path} ${width}`,async({page})=>{
  await keyboardStart(page,path,width);let calls=0;
  await page.route(previewPattern,route=>{calls++;return calls===1?route.abort():route.fulfill({json:result(route,'Keyboard result')});});
  await page.keyboard.press('Enter');await expect(status(page)).toContainText(/charge|cost/);await expect(button(page)).toBeEnabled();await expect(button(page)).toBeFocused();expect(calls).toBe(1);
  await page.keyboard.press('Enter');await expect(translation(page)).toHaveValue('Keyboard result');await expect(button(page)).toBeEnabled();await expect(button(page)).toBeFocused();expect(calls).toBe(2);
  await page.keyboard.press('Escape');await expect(page.locator('#v3-project-configuration')).toBeVisible();
  await page.locator('.editor-breadcrumb a').first().click();await projectListReady(page);
});
for(const destination of ['field','tab'])test(`preview keyboard: late response preserves focus after moving to ${destination}`,async({page})=>{
  await keyboardStart(page,'/',390);let release,held=false,calls=0;
  try {
    await page.route(previewPattern,async route=>{calls++;held=true;await new Promise(resolve=>release=resolve);await route.fulfill({json:result(route,'Late result')});});
    await page.keyboard.press('Enter');await expect.poll(()=>held).toBe(true);
    let next,focused;
    if(destination==='field'){next=page.locator('#v3-preview-key');await next.focus();}
    else {
      await projectTab(page,'editor',{keyboard:true});
      focused=await page.locator(':focus').elementHandle();
      expect(await focused.evaluate(el=>!!el.closest('[data-v3-panel="editor"]')&&!el.closest('[hidden],[inert]'))).toBe(true);
    }
    const response=page.waitForResponse(response=>response.url().includes('/translation-previews'));release();await response;
    if(next)await expect(next).toBeFocused();else expect(await focused.evaluate(el=>el===document.activeElement)).toBe(true);
    expect(calls).toBe(1);
    if(destination==='tab'){await tab(page,'settings');await expect(translation(page)).not.toHaveValue('Late result');}
  } finally {release?.();}
});
test('preview keyboard: Escape retains full settings until deliberate project navigation',async({page})=>{
  await keyboardStart(page,'/',390);await page.keyboard.press('Escape');await expect(page.locator('#v3-project-configuration')).toBeVisible();
  await expect(page).toHaveURL(/#tab=settings$/);await page.locator('.editor-breadcrumb a').first().click();await projectListReady(page);
});
