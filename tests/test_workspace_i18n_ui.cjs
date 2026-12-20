"use strict";
const {test,expect}=require('./editor_ui_transport.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');
const {projectTab,projectCharactersSection,projectSettingsSection}=require('./editor_ui_public.cjs');
const {globalSection,translationSection}=require('./settings_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20236';

for(const language of ['en','pl'])test('V3 semantic '+language+' labels preserve project settings and task drafts',async({page})=>{
    const errors=editorPageErrors(page,origin);
  await page.addInitScript(lang=>localStorage.setItem('gtr_lang',lang),language);
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await expect(page.locator('.v3-nav [data-v3-tab="tasks"] [data-i18n="v3.tasks.heading"]')).toHaveText(language==='pl'?'Zadania':'Tasks');
  await page.evaluate(()=>ScriptNekoEditor.actions.openSettingsModal());
  await expect(page.locator('#settings-modal')).toHaveAttribute('aria-label',language==='pl'?'Ustawienia':'Settings');
  await expect(page.locator('#v3-config-fields')).toBeEnabled();
  await projectSettingsSection(page,'translation');
  await page.locator('#v3-config-preset').selectOption('custom');
  const oldPrompt=await page.locator('#v3-config-prompt').inputValue();
  const draft='Literal user prompt '+Date.now();await page.locator('#v3-config-prompt').fill(draft);
  await projectCharactersSection(page,'list');
  await page.locator('#v3-config-character-add').click();
  const character=page.locator('.v3-character-row').last();await character.locator('[data-character="name"]').fill('Korektor');
  await page.evaluate(lang=>I18N.setLang(lang),language==='pl'?'en':'pl');
  await expect(page.locator('#settings-modal')).toHaveAttribute('aria-label',language==='pl'?'Settings':'Ustawienia');
  await expect(page.locator('#v3-config-prompt')).toHaveValue(draft);await expect(character.locator('[data-character="name"]')).toHaveValue('Korektor');
  await expect(character.locator('label').first().locator('span')).toHaveText(language==='pl'?'Character name / narrator':'Imię postaci / narrator');
  await projectTab(page,'settings');await projectSettingsSection(page,'translation');await page.locator('#v3-config-prompt').fill(oldPrompt);
  await projectCharactersSection(page,'list');await character.locator('[data-remove-character]').click();
  await page.evaluate(()=>ScriptNekoEditor.actions.openGlossary());
  await expect(page.locator('#gls-import-btn')).toHaveText(language==='pl'?'Import':'Importuj');
  await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());await page.locator('#tasks-new-btn').click();
  await page.locator('#tasks-new-title').fill('Praca zespołu — user text');
  await page.evaluate(lang=>I18N.setLang(lang),language);
  await expect(page.locator('#tasks-new-title')).toHaveValue('Praca zespołu — user text');
  await expect(page.locator('#tasks-new-view h2')).toHaveText(language==='pl'?'Nowe zadanie':'New task');
  await page.goto(origin+'/');
  await expect(page.locator('#v3-projects-panel h1')).toHaveText(language==='pl'?'Projekty':'Projects');
  await expect(page.locator('#v3-project-sort option[value="name"]')).toHaveText(language==='pl'?'Nazwa A–Z':'Name A–Z');
  expect(await page.locator('script[src*="/static/i18n.js"]').count()).toBe(1);
  expect(await page.locator('script[src*="workspace-i18n.js"]').count()).toBe(1);
  expect(errors).toEqual([]);
});

test('V3 discovers a partial language in global settings and keeps the accepted selection on network failure',async({page,browserName})=>{
    const errors=editorPageErrors(page,origin);
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
  await page.addInitScript(()=>{
    // Observe the real native setter without changing how the cookie is stored.
    // Windows WebKit's cookie protocol loses SameSite metadata even for cookies
    // set explicitly by Playwright; the emitted browser contract stays testable.
    let owner=Object.getPrototypeOf(document),descriptor;
    while(owner&&!descriptor){descriptor=Object.getOwnPropertyDescriptor(owner,'cookie');owner=Object.getPrototypeOf(owner);}
    window.__languageCookieWrites=[];
    Object.defineProperty(document,'cookie',{configurable:true,
      get(){return descriptor.get.call(document);},
      set(value){window.__languageCookieWrites.push(String(value));descriptor.set.call(document,value);}});
  });
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.goto(origin+'/');await page.evaluate(()=>I18N.ready);
  const baseline=await (await page.request.get(origin+'/api/v1/localization?language=en')).json();
  expect(Object.keys(baseline.catalogs)).toEqual(['en']);
  let offline=false;
  await page.route('**/api/v1/localization?language=*',route=>{
    const language=new URL(route.request().url()).searchParams.get('language');
    if(offline)return route.abort('failed');
    const selected=language==='zz'?'zz':'en';
    return route.fulfill({json:{...baseline,revision:'b'.repeat(64),language:selected,
      languages:[...baseline.languages,{language:'zz',name:'Synthetic',native_name:'Test locale',direction:'ltr'}],
      catalogs:{en:baseline.catalogs.en,...(selected==='zz'?{zz:{'v3.projects.heading':'Projekte'}}:{})}}});
  });
  await page.evaluate(()=>openSettings());
  await expect(page.locator('#language-select option[value="zz"]')).toHaveText('Test locale');
  await translationSection(page,'defaults');
  await page.locator('#default-project-prompt').fill('Literal unsaved global prompt');
  await globalSection(page,'general');
  await page.locator('#language-select').selectOption('zz');
  await expect.poll(()=>page.evaluate(()=>I18N.getLang())).toBe('zz');
  await expect(page.locator('#v3-projects-panel h1')).toHaveText('Projekte');
  await expect(page.locator('[role="tab"] [data-i18n="settings.tab.general"]')).toHaveText(baseline.catalogs.en['settings.tab.general']);
  await expect(page.locator('option[data-i18n="settings.tab.general"]')).toHaveText(baseline.catalogs.en['settings.tab.general']);
  await expect(page.locator('#default-project-prompt')).toHaveValue('Literal unsaved global prompt');
  const cookie=(await page.context().cookies()).find(item=>item.name==='scriptneko_ui_language');
  expect(cookie.value).toBe('zz');
  const emitted=await page.evaluate(()=>window.__languageCookieWrites.filter(value=>value.startsWith('scriptneko_ui_language=')).at(-1));
  expect(emitted).toBe('scriptneko_ui_language=zz; Path=/; Max-Age=31536000; SameSite=Lax');
  if(browserName==='webkit'&&process.platform==='win32'){
    // Calibrate the protocol against an independent, explicitly Lax cookie.
    // Require agreement with the native jar rather than accepting arbitrary
    // app metadata; the emitted SameSite attribute is asserted above on every OS.
    await page.context().addCookies([{name:'scriptneko_test_lax_policy',value:'control',url:origin+'/',sameSite:'Lax'}]);
    const control=(await page.context().cookies()).find(item=>item.name==='scriptneko_test_lax_policy');
    expect(cookie.sameSite).toBe(control.sameSite);
    test.info().annotations.push({type:'cookie-protocol',description:'Windows WebKit SameSite metadata calibrated with an explicit Lax control: '+control.sameSite});
  }else expect(cookie.sameSite).toBe('Lax');
  offline=true;
  await page.evaluate(()=>I18N.setLang('pl').catch(()=>{}));
  await expect(page.locator('#language-select')).toHaveValue('zz');
  await expect(page.locator('#language-catalog-status')).toHaveText(baseline.catalogs.en['i18n.catalogUnavailable']);
  await expect(page.locator('#default-project-prompt')).toHaveValue('Literal unsaved global prompt');
  expect(await page.evaluate(()=>I18N.getLang())).toBe('zz');expect(errors).toEqual([]);
});
