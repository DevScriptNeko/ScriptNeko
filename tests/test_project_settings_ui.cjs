"use strict";
const {languageControl,chooseProjectLanguage}=require('./project_language_ui_helpers.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {projectTab,projectSettingsSection,projectCharactersSection}=require('./editor_ui_public.cjs');

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const writeProjectConfiguration = (page, folder, values) => keyboardWrite(page, folder, values);
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const settingsProjectIds = new WeakMap();
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await handleDialogs(page, d => d.accept());
  await page.goto(origin + '/__fixture_login');
  await page.goto(origin + '/');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(project => project.folder === 'Fixture'));
  const projects = await page.evaluate(async () => {
    const projects = await listAccessProjects();
    for (const folder of ['SettingsA', 'SettingsB']) {
      if (!projects.some(p => p.folder === folder)) projects.push(await scriptNekoApi.request('/api/v1/projects', {
        json: {
          folder,
          name: folder,
          templates: ['fixture'],
          engine: 'deepseek'
        }
      }));
    }
    return projects;
  });
  settingsProjectIds.set(page, Object.fromEntries(projects.map(project => [project.folder, project.id])));
  for (const folder of ['SettingsA', 'SettingsB']) {
    await writeProjectConfiguration(page, folder, {
      templates: ['fixture'],
      engine: 'deepseek',
      prompt: folder,
      source_locale: 'en',
      target_locale: 'pl',
      prompt_mode: 'custom',
      glossary: [],
      characters: []
    });
  }
}
async function configurationPath(page, folder, kind = 'configuration') {
  return '/api/v1/projects/' + settingsProjectIds.get(page)[folder] + '/' + kind;
}
const projectSettingsUrl = (page, folder) => origin + '/editor/' + encodeURIComponent(folder) + '/?project_id=' + settingsProjectIds.get(page)[folder] + '#tab=settings';
async function beginSettings(page, folder = 'SettingsA') {
  await page.goto(projectSettingsUrl(page, folder), {waitUntil:'domcontentloaded'});
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'settings');
}
async function open(page, folder = 'SettingsA') {
  await beginSettings(page, folder);
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
  await projectSettingsSection(page,'translation');
}
async function saveConfiguration(page, folder = 'SettingsA') {
  const response = page.waitForResponse(response => response.url() === origin + keyboardPath(page, folder) && response.request().method() === 'PATCH');
  await saveButton(page).click();
  return response;
}
async function reopenSettings(page) {
  await keyboardTab(page, 'editor');
  const reading = page.waitForResponse(response => response.url() === origin + keyboardPath(page) && response.request().method() === 'GET');
  await keyboardTab(page, 'settings');
  expect((await reading).status()).toBe(200);
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
}

test('project settings preserve literal glossary and characters through save and reopen on both surfaces', async ({page}, info) => {
  await start(page);
  const literal = '" ><literal> & Bob\'s';
  const glossary = [{term:literal,trans:literal}];
  const characters = [
    {id:'1'.repeat(32),name:literal,gender:'F',desc:literal,aliases:[],speakers:[literal],external_refs:[]},
    {id:'2'.repeat(32),name:'',gender:'M',desc:'Narrator',aliases:[],speakers:[''],external_refs:[]}
  ];
  await writeProjectConfiguration(page, 'SettingsA', {glossary,characters});
  for (const path of ['/', '/translator/SettingsA/']) {
    await page.goto(origin + path);
    const reading = page.waitForResponse(response => response.url() === origin + keyboardPath(page) && response.request().method() === 'GET');
    await openSettingsFromCard(page);
    await expect(page).toHaveURL(projectSettingsUrl(page,'SettingsA'));
    expect((await reading).status()).toBe(200);
    await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
    await projectCharactersSection(page,'list');
    await expect(page.locator('.v3-character-row [data-character="name"]').first()).toHaveValue(literal);
    await expect(page.locator('.v3-character-row [data-character="desc"]').first()).toHaveValue(literal);
    await expect(page.locator('.v3-character-row [data-character="desc"]').nth(1)).toHaveValue('Narrator');
    await expect(page.locator('#v3-project-configuration literal')).toHaveCount(0);
    await keyboardTab(page,'glossary');
    await expect(page.locator('#glossary-list .gls-term')).toHaveText([literal]);
    await expect(page.locator('#glossary-list .gls-trans')).toHaveText([literal]);
    await expect(page.locator('#glossary-list literal')).toHaveCount(0);
    await keyboardTab(page,'settings');
    await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
    await projectSettingsSection(page,'translation');
    await page.locator('#v3-config-prompt').fill('Literal context ' + literal);
    const acknowledged = await saveConfiguration(page);
    expect(acknowledged.status()).toBe(200);
    const committed = await acknowledged.json();
    expect(committed.glossary).toEqual(glossary);
    expect(committed.characters).toEqual(characters);
    await reopenSettings(page);
    await expect(page.locator('#v3-config-prompt')).toHaveValue('Literal context ' + literal);
    // Glossaries belong to a language pair. Changing the pair must select that
    // pair's glossary, while returning to en/pl retains the original literals.
    await projectSettingsSection(page,'general');
    await chooseProjectLanguage(page,'target','de','de');
    expect((await saveConfiguration(page)).status()).toBe(200);
    await reopenSettings(page);
    await projectSettingsSection(page,'general');
    await expect(page.locator('#v3-config-target')).toHaveValue('de');
    await chooseProjectLanguage(page,'target','pl','pl');
    expect((await saveConfiguration(page)).status()).toBe(200);
    expect((await keyboardRead(page)).glossary).toEqual(glossary);
    await expect(page.locator('.v3-character-row [data-character="name"]').first()).toHaveValue(literal);
    for (const theme of ['dark','light']) {
      await page.evaluate(theme => document.documentElement.dataset.theme=theme,theme);
      expect(await page.locator('#settings-modal').evaluate(el => el.scrollWidth <= el.clientWidth+1)).toBe(true);
    }
    await page.screenshot({path:info.outputPath(path==='/'?'settings-dashboard-light.png':'settings-translator-light.png'),animations:'disabled'});
  }
});
test('recipe priority survives catalog order, settings save and wizard selection', async ({page}) => {
  await start(page);
  const name='zz-priority-'+Date.now();
  await page.evaluate(async name => scriptNekoApi.request('/api/v1/recipes',{json:{recipe:{name,file_extension:'.json',schema_version:2,template_type:'json',config:{
  "mapping": {
    "records": [
      "entries",
      {
        "each": true
      }
    ],
    "id": {
      "mode": "field",
      "value": {
        "pointer": "/id"
      }
    },
    "sources": [
      {
        "pointer": "/text"
      }
    ]
  }
}},revision:null,operation_id:crypto.randomUUID()}}),name);
  await writeProjectConfiguration(page,'SettingsA',{templates:[name,'fixture']});
  const selected=()=>page.locator('#v3-config-recipes input:checked').evaluateAll(inputs=>inputs.map(input=>input.value));
  await open(page);
  await projectSettingsSection(page,'general');
  expect(await selected()).toEqual([name,'fixture']);
  expect((await saveConfiguration(page)).status()).toBe(200);
  expect((await keyboardRead(page)).templates).toEqual([name,'fixture']);
  await reopenSettings(page);
  expect(await selected()).toEqual([name,'fixture']);
  await page.locator('a.sn-breadcrumb-return').click();
  await expect(projectButton(page)).toBeVisible();
  await page.locator('#v3-projects-panel .btn-new-project').click();
  await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
  await page.evaluate(name=>renderTemplateChecklist('np-template',[name,'fixture']),name);
  expect(await page.evaluate(()=>getSelectedTemplateNames('np-template'))).toEqual([name,'fixture']);
});
test('late project read cannot overwrite another project, and a failed load keeps saving disabled until retry', async ({page}) => {
  await start(page);
  let release,held;
  let finished;
  const settled=new Promise(resolve=>finished=resolve);
  try {
    await page.route('**'+await configurationPath(page,'SettingsA'),async route=>{
      const response=await route.fetch();held=true;
      await new Promise(resolve=>release=resolve);
      try {await route.fulfill({response});} finally {finished();}
    },{times:1});
    await beginSettings(page);
    await expect.poll(()=>held).toBe(true);
    await expect(saveButton(page)).toBeDisabled();
    await open(page,'SettingsB');
    release();await settled;
    await expect(page.locator('#v3-config-prompt')).toHaveValue('SettingsB');
    await page.route('**'+await configurationPath(page,'SettingsA'),route=>route.fulfill({status:503,json:{success:false,error:'Synthetic settings failure'}}),{times:1});
    await beginSettings(page);
    await expect(page.locator('#v3-config-status')).toContainText('Synthetic settings failure');
    await expect(saveButton(page)).toBeDisabled();
    const retry=page.waitForResponse(response=>response.url()===origin+keyboardPath(page)&&response.request().method()==='GET');
    await page.locator('#v3-config-reload').click();
    expect((await retry).status()).toBe(200);
    await expect(page.locator('#v3-config-prompt')).toHaveValue('SettingsA');
    await expect(saveButton(page)).toBeEnabled();
  } finally {release?.();}
});
test('duplicate save is blocked and late acknowledgement cannot close a newer project', async ({page}) => {
  await start(page);await open(page);
  let release,held,writes=0,finished;
  const settled=new Promise(resolve=>finished=resolve);
  try {
    await page.route('**'+await configurationPath(page,'SettingsA'),async route=>{
      if(route.request().method()!=='PATCH')return route.continue();
      writes++;const response=await route.fetch();held=true;
      await new Promise(resolve=>release=resolve);
      try {await route.fulfill({response});} finally {finished();}
    },{times:1});
    await page.locator('#v3-config-prompt').fill('Updated A');
    await saveButton(page).click();
    await expect.poll(()=>held).toBe(true);
    await expect(saveButton(page)).toBeDisabled();
    // A repeated public form submission still must not issue another command.
    await page.locator('#v3-config-form').evaluate(form=>form.requestSubmit());
    expect(writes).toBe(1);
    await open(page,'SettingsB');
    release();await settled;
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
    await expect(page).toHaveURL(projectSettingsUrl(page,'SettingsB'));
    await expect(page.locator('#v3-config-prompt')).toHaveValue('SettingsB');
    expect((await keyboardRead(page,'SettingsA')).prompt).toBe('Updated A');
    expect(writes).toBe(1);
  } finally {release?.();}
});
test('failed save preserves edits and sample responses stay within their project and selection', async ({page}) => {
  await start(page);await open(page);
  let release,held,finished;
  const settled=new Promise(resolve=>finished=resolve);
  try {
    await page.locator('#v3-config-prompt').fill('Unsaved draft');
    await page.route('**'+await configurationPath(page,'SettingsA'),route=>route.fulfill({status:503,json:{success:false,error:'Synthetic save failure'}}),{times:1});
    expect((await saveConfiguration(page)).status()).toBe(503);
    await expect(page.locator('#v3-config-status')).toContainText('Synthetic save failure');
    await expect(page.locator('#v3-config-prompt')).toHaveValue('Unsaved draft');
    await expect(page.locator('#v3-config-retry')).toBeEnabled();
    await page.route('**'+await configurationPath(page,'SettingsA','sample')+'*',async route=>{
      held=true;await new Promise(resolve=>release=resolve);
      try {await route.fulfill({json:{success:true,id:'old',text:'Old sample',gender:'N'}});} finally {finished();}
    },{times:1});
    await page.locator('#v3-preview-sample').click();
    await expect.poll(()=>held).toBe(true);
    await open(page,'SettingsB');
    release();await settled;
    await expect(page.locator('#v3-preview-source')).toHaveValue('');
    await page.route('**'+await configurationPath(page,'SettingsB','sample')+'*',route=>route.fulfill({json:{success:true,id:'new',text:'New sample',gender:'N'}}),{times:1});
    await page.locator('#v3-preview-sample').click();
    await expect(page.locator('#v3-preview-source')).toHaveValue('New sample');
    await expect(page.locator('#v3-preview-context')).toContainText('new');
    expect((await keyboardRead(page,'SettingsA')).prompt).toBe('SettingsA');
  } finally {release?.();}
});
test('reopening the same project waits for its outstanding save and ignores a closed read', async ({page}) => {
  await start(page);await open(page);
  let release,held,finished;
  let settled=new Promise(resolve=>finished=resolve);
  try {
    await page.route('**'+await configurationPath(page,'SettingsA'),async route=>{
      if(route.request().method()!=='PATCH')return route.continue();
      held=true;await new Promise(resolve=>release=resolve);
      try {await route.continue();} finally {finished();}
    },{times:1});
    await page.locator('#v3-config-prompt').fill('Saved after reopen');
    await saveButton(page).click();await expect.poll(()=>held).toBe(true);
    await keyboardTab(page,'editor');await keyboardTab(page,'settings');
    await expect(saveButton(page)).toBeDisabled();
    const committed=page.waitForResponse(response=>response.url()===origin+keyboardPath(page)&&response.request().method()==='PATCH');
    release();await settled;expect((await committed).status()).toBe(200);
    await expect(saveButton(page)).toBeEnabled();
    await expect(page.locator('#v3-config-prompt')).toHaveValue('Saved after reopen');
    expect((await keyboardRead(page)).prompt).toBe('Saved after reopen');
    await keyboardTab(page,'editor');
    held=false;settled=new Promise(resolve=>finished=resolve);
    await page.route('**'+await configurationPath(page,'SettingsA'),async route=>{
      held=true;await new Promise(resolve=>release=resolve);
      try {await route.fulfill({status:503,json:{success:false,error:'Old error'}});} finally {finished();}
    },{times:1});
    await keyboardTab(page,'settings');await expect.poll(()=>held).toBe(true);
    await keyboardTab(page,'editor');release();await settled;
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
    await expect(page.locator('#settings-modal')).toBeHidden();
    await expect(page.locator('#v3-config-status')).not.toContainText('Old error');
    await keyboardTab(page,'settings');
    await expect(page.locator('#v3-config-prompt')).toHaveValue('Saved after reopen');
  } finally {release?.();}
});
test('sample navigation invalidates a held live translation and prevents duplicate model requests', async ({page}) => {
  await start(page);await open(page);
  let release,held,requests=0,finished,command;
  const settled=new Promise(resolve=>finished=resolve);
  try {
    await page.route('**'+await configurationPath(page,'SettingsA','sample')+'*',route=>route.fulfill({json:{success:true,id:'one',text:'First sample',gender:'N'}}),{times:1});
    await page.locator('#v3-preview-sample').click();
    await expect(page.locator('#v3-preview-source')).toHaveValue('First sample');
    const baseline=await keyboardRead(page);
    await page.route('**/api/v1/projects/*/translation-previews',async route=>{
      requests++;held=true;command=route.request().postDataJSON();
      await new Promise(resolve=>release=resolve);
      try {await route.fulfill({json:{success:true,project_id:settingsProjectIds.get(page).SettingsA,request_id:command.request_id,configuration_revision:command.revision,source_id:command.line.id,provider:command.provider||baseline.engine,source_locale:command.source_locale,target_locale:command.target_locale,translation:'Old translation'}});} finally {finished();}
    },{times:1});
    await page.locator('#v3-preview-translate').click();await expect.poll(()=>held).toBe(true);
    await expect(page.locator('#v3-preview-translate')).toBeDisabled();
    await page.locator('#v3-preview-translate').evaluate(button=>button.click());
    expect(requests).toBe(1);expect(command.revision).toBe(baseline.revision);expect(command.line.id).toBe('one');
    await page.route('**'+await configurationPath(page,'SettingsA','sample')+'*',route=>route.fulfill({json:{success:true,id:'two',text:'Second sample',gender:'F'}}),{times:1});
    await page.locator('#v3-preview-sample').click();
    await expect(page.locator('#v3-preview-source')).toHaveValue('Second sample');
    release();await settled;
    await expect(page.locator('#v3-preview-result')).not.toHaveValue('Old translation');
    await expect(page.locator('#v3-preview-translate')).toBeEnabled();
    expect(requests).toBe(1);
    expect((await keyboardRead(page)).revision).toBe(baseline.revision);
  } finally {release?.();}
});
test('CSV import preserves quoted values and a delayed parser cannot append into another project', async ({page,context}) => {
  await start(page);await open(page);
  await keyboardTab(page,'glossary');
  await page.locator('#gls-open-import-btn').click();
  await expect(page.locator('#gls-import-dialog')).toBeVisible();
  await page.locator('#gls-import-mode').selectOption('append');
  const acknowledged=page.waitForResponse(response=>response.url()===origin+'/api/v1/projects/'+settingsProjectIds.get(page).SettingsA+'/glossary'&&response.request().method()==='PUT');
  await page.locator('#gls-import-file').setInputFiles({name:'quoted.csv',mimeType:'text/csv',buffer:Buffer.from('"He said ""hello""";"Cześć <literal>"')});
  expect((await acknowledged).status()).toBe(200);
  await expect(page.locator('#glossary-list .gls-term')).toHaveText(['He said "hello"']);
  await expect(page.locator('#glossary-list .gls-trans')).toHaveText(['Cześć <literal>']);
  await keyboardTab(page,'settings');
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
  // CSV parsing now follows an asynchronous File read. Hold that actual boundary
  // while the old page is suspended and another project owns its own document.
  await page.evaluate(()=>{
    window.originalArrayBuffer=File.prototype.arrayBuffer;
    File.prototype.arrayBuffer=function(){
      const file=this;
      window.csvReading=true;
      return new Promise(resolve=>window.releaseCsvRead=()=>window.originalArrayBuffer.call(file).then(resolve));
    };
  });
  await projectCharactersSection(page,'list');
  await page.locator('#v3-config-characters-import').setInputFiles({name:'held.csv',mimeType:'text/csv',buffer:Buffer.from('old;F;Old description')});
  await page.waitForFunction(()=>window.csvReading===true);
  await keyboardTab(page,'editor');
  const other=await context.newPage();settingsProjectIds.set(other,settingsProjectIds.get(page));
  try {
    await open(other,'SettingsB');
    await page.evaluate(async()=>{File.prototype.arrayBuffer=window.originalArrayBuffer;await window.releaseCsvRead();});
    await expect(other.locator('.v3-character-row')).toHaveCount(0);
    await expect(other.locator('#v3-config-prompt')).toHaveValue('SettingsB');
    await keyboardTab(page,'settings');
    await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
    await expect(page.locator('.v3-character-row')).toHaveCount(0);
    expect((await keyboardRead(page,'SettingsA')).characters).toEqual([]);
    expect((await keyboardRead(other,'SettingsB')).characters).toEqual([]);
  } finally {await other.close();}
});
test('live sample reads a real fixture by ID and clears a previous sample on lookup failure', async ({page}) => {
  await start(page);await open(page,'Fixture');
  await page.locator('#v3-preview-key').fill('54.660');
  await page.locator('#v3-preview-sample').click();
  await expect(page.locator('#v3-preview-source')).toHaveValue('Hot outside');
  await expect(page.locator('#v3-preview-context')).toContainText('54.660');
  await page.locator('#v3-preview-key').fill('not-in-fixture');
  const missing=page.waitForResponse(response=>response.url()===origin+'/api/v1/projects/'+settingsProjectIds.get(page).Fixture+'/sample?id=not-in-fixture');
  await page.locator('#v3-preview-sample').click();
  const rejected=await missing;expect(rejected.status()).toBe(404);
  expect(new URL(rejected.request().url()).searchParams.get('id')).toBe('not-in-fixture');
  await expect(page.locator('#v3-preview-source')).toHaveValue('');
  await expect(page.locator('#v3-preview-key')).toHaveValue('not-in-fixture');
  await expect(page.locator('#v3-preview-status')).toHaveText((await rejected.json()).error);
  await expect(page.locator('#v3-preview-translate')).toBeDisabled();
});
test('two settings panels detect a stale revision and reload only on explicit action', async ({page,context}) => {
  await start(page);await open(page);
  const other=await context.newPage();await handleDialogs(other, dialog=>dialog.accept());
  settingsProjectIds.set(other,settingsProjectIds.get(page));
  try {
    await open(other);
    const baseline=await keyboardRead(page),writes=[];
    await page.locator('#v3-config-prompt').fill('My unsaved version');
    await other.locator('#v3-config-prompt').fill('Other panel committed');
    const committed=await saveConfiguration(other);
    expect(committed.status()).toBe(200);
    const remote=await committed.json();
    await page.route('**'+keyboardPath(page),route=>{if(route.request().method()==='PATCH')writes.push(route.request().postDataJSON());return route.continue();});
    expect((await saveConfiguration(page)).status()).toBe(409);
    await expect(page.locator('#v3-config-retry')).toBeEnabled();
    await expect(page.locator('#v3-config-prompt')).toHaveValue('My unsaved version');
    expect(writes).toHaveLength(1);expect(writes[0].revision).toBe(baseline.revision);
    expect((await keyboardRead(page)).prompt).toBe('Other panel committed');
    const retry=page.waitForResponse(response=>response.url()===origin+keyboardPath(page)&&response.request().method()==='PATCH');
    await page.locator('#v3-config-retry').click();expect((await retry).status()).toBe(409);
    expect(writes).toHaveLength(2);expect(writes[1]).toEqual(writes[0]);
    await expect(page.locator('#v3-config-prompt')).toHaveValue('My unsaved version');
    const reloaded=page.waitForResponse(response=>response.url()===origin+keyboardPath(page)&&response.request().method()==='GET');
    await page.locator('#v3-config-reload').click();expect((await reloaded).status()).toBe(200);
    await expect(page.locator('#v3-config-prompt')).toHaveValue('Other panel committed');
    await expect(page.locator('#v3-config-retry')).toBeHidden();
    expect(writes).toHaveLength(2);expect((await keyboardRead(page)).revision).toBe(remote.revision);
  } finally {await other.close();}
});
const projectButton = (page, folder = 'SettingsA') => page.locator(`.project-section[data-project-id="${settingsProjectIds.get(page)[folder]}"] a[data-card-entry]`);
async function openSettingsFromCard(page,folder='SettingsA',{keyboard=false}={}) {
  if(!await page.locator('#scriptneko-editor-bootstrap').count()) {
    const button=projectButton(page,folder);
    await expect(button).toBeVisible();
    if(keyboard){await button.focus();await page.keyboard.press('Enter');}else await button.click();
  }
  await page.waitForFunction(()=>document.documentElement.dataset.editorReady==='true');
  await projectTab(page,'settings',{keyboard});
  await projectSettingsSection(page,'translation',{keyboard});
}
const saveButton = page => page.locator('#v3-config-save');
const keyboardPath = (page, folder = 'SettingsA') => '/api/v1/projects/' + settingsProjectIds.get(page)[folder] + '/configuration';
const keyboardRead = (page, folder = 'SettingsA') => page.evaluate(path => scriptNekoApi.request(path), keyboardPath(page, folder));
async function keyboardWrite(page, folder, changes) {
  return page.evaluate(async ({path, changes}) => {
    const current = await scriptNekoApi.request(path);
    return scriptNekoApi.request(path, {method: 'PATCH', json: {...changes, revision: current.revision}});
  }, {path: keyboardPath(page, folder), changes});
}
async function keyboardTab(page, name) {
  await projectTab(page,name,{keyboard:true});
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab', name);
  if(name==='settings')await projectSettingsSection(page,'translation',{keyboard:true});
}
async function keyboardSettings(page, path = '/', width = 390) {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.goto(origin + path);
  await page.bringToFront();
  const reading = page.waitForResponse(response => response.url() === origin + keyboardPath(page) && response.request().method() === 'GET');
  await openSettingsFromCard(page,'SettingsA',{keyboard:true});
  await expect(page).toHaveURL(origin + '/editor/SettingsA/?project_id=' + settingsProjectIds.get(page).SettingsA + '#tab=settings');
  await page.waitForFunction(() => document.documentElement.dataset.editorReady === 'true');
  expect((await reading).status()).toBe(200);
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled', false);
  await expect(page.locator('#v3-config-prompt')).toHaveValue('SettingsA');
}
async function typeValue(page, selector, value) {
  await page.locator(selector).focus();
  await page.keyboard.press('ControlOrMeta+A');
  await page.keyboard.type(value);
}
for (const path of ['/', '/translator/SettingsA/']) for (const width of [390, 1280]) {
  test(`settings keyboard: validation, retry and save ${path} ${width}`, async ({page}) => {
    await keyboardSettings(page, path, width);
    const prompt = page.locator('#v3-config-prompt'), save = saveButton(page), writes = [];
    page.on('request', request => {
      if (request.method() === 'PATCH' && request.url() === origin + keyboardPath(page)) writes.push(request.postDataJSON());
    });
    await expect(page.locator('#v3-config-preset-source option[value="global:instructions"]')).toHaveCount(1);
    const presetSource = page.locator('#v3-config-preset-source');
    // The global option exists even while the preset list is still loading.
    await expect(presetSource).toBeEnabled();
    await presetSource.focus();
    await expect(presetSource).toBeFocused();
    await page.keyboard.press('Home');
    await page.keyboard.press('ArrowDown');
    await expect(presetSource).toHaveValue('global:instructions');
    await page.keyboard.press('Tab');
    await expect(page.locator('#v3-config-preset-apply')).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(prompt).not.toHaveValue('SettingsA');
    await page.keyboard.press('Tab');
    await expect(prompt).toBeFocused();
    await projectSettingsSection(page,'general',{keyboard:true});
    await languageControl(page,'source').focus();
    await page.keyboard.press('Tab');
    await expect(languageControl(page,'target')).toBeFocused();
    await projectSettingsSection(page,'translation',{keyboard:true});
    await page.locator('#v3-config-preset').focus();
    await expect(page.locator('#v3-config-preset')).toBeFocused();
    await page.keyboard.press('Home');
    await expect(prompt).toBeHidden();
    await page.keyboard.press('ArrowDown');
    await expect(prompt).toBeVisible();
    await typeValue(page, '#v3-config-prompt', 'Keyboard draft');
    await projectSettingsSection(page,'general',{keyboard:true});
    const targetTag=await page.locator('#v3-config-target').inputValue();
    await languageControl(page,'target').fill('??');
    await expect(page.locator('[data-language-for="v3-config-target"] [role="option"]')).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(page.locator('#v3-config-target')).toHaveValue(targetTag);
    await expect(prompt).toHaveValue('Keyboard draft');
    expect(writes).toHaveLength(0);
    await chooseProjectLanguage(page,'target','de','de',{keyboard:true});
    await page.route('**' + keyboardPath(page), route => route.fulfill({status:503,json:{error:'Temporary configuration failure'}}), {times:1});
    const failed = page.waitForResponse(response => response.url() === origin + keyboardPath(page) && response.request().method() === 'PATCH');
    await save.focus();
    await page.keyboard.press('Enter');
    expect((await failed).status()).toBe(503);
    await expect(page.locator('#v3-config-status')).toContainText('Temporary configuration failure');
    await expect(prompt).toHaveValue('Keyboard draft');
    await expect(page.locator('#v3-config-retry')).toBeEnabled();
    for(const [section,ids] of [['general',['v3-config-engine','v3-config-source','v3-config-target']],['translation',['v3-config-preset-source','v3-config-preset','v3-config-prompt']]]) {
      await projectSettingsSection(page,section,{keyboard:true});
      for(const id of ids)await expect(id==='v3-config-source'?languageControl(page,'source'):id==='v3-config-target'?languageControl(page,'target'):page.locator('#'+id)).toHaveAccessibleName(/.+/);
    }
    const saved = page.waitForResponse(response => response.url() === origin + keyboardPath(page) && response.request().method() === 'PATCH');
    await page.locator('#v3-config-retry').focus();
    await page.keyboard.press('Enter');
    expect((await saved).status()).toBe(200);
    await expect(page.locator('#v3-config-status')).toContainText(/saved|zapisana/i);
    await expect(save).toBeEnabled();
    expect(writes).toHaveLength(2);
    expect(writes[1]).toEqual(writes[0]);
    expect(await keyboardRead(page)).toMatchObject({prompt:'Keyboard draft',target_locale:'de',prompt_mode:'custom'});
    await keyboardTab(page,'editor');
    await keyboardTab(page,'settings');
    await expect(prompt).toHaveValue('Keyboard draft');
    await page.keyboard.press('Escape');
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab','settings');
    await expect(prompt).toBeVisible();
  });
}

test('settings keyboard: template validation and conflict reload preserve deliberate navigation', async ({page}) => {
  await keyboardSettings(page);
  await projectSettingsSection(page,'general',{keyboard:true});
  const checkbox=page.locator('#v3-config-recipes [data-recipe="fixture"]'), save=saveButton(page), writes=[];
  page.on('request', request=>{if(request.method()==='PATCH' && request.url()===origin+keyboardPath(page))writes.push(request.postDataJSON());});
  await checkbox.focus();
  await page.keyboard.press('Space');
  await expect(checkbox).not.toBeChecked();
  await save.focus();
  await page.keyboard.press('Enter');
  await expect(save).toBeFocused();
  expect(writes).toHaveLength(0);
  await checkbox.focus();
  await page.keyboard.press('Space');
  await projectSettingsSection(page,'translation',{keyboard:true});
  await typeValue(page,'#v3-config-prompt','My draft');
  await keyboardWrite(page,'SettingsA',{prompt:'Concurrent version'});
  const before=writes.length;
  const rejected=page.waitForResponse(response=>response.url()===origin+keyboardPath(page) && response.request().method()==='PATCH');
  await save.focus();
  await page.keyboard.press('Enter');
  expect((await rejected).status()).toBe(409);
  await expect(page.locator('#v3-config-status')).toContainText(/changed|zmieniła/i);
  expect(writes).toHaveLength(before+1);
  await expect(page.locator('#v3-config-prompt')).toHaveValue('My draft');
  const retry=page.waitForResponse(response=>response.url()===origin+keyboardPath(page) && response.request().method()==='PATCH');
  await page.locator('#v3-config-retry').focus();
  await page.keyboard.press('Enter');
  expect((await retry).status()).toBe(409);
  expect(writes.at(-1)).toEqual(writes.at(-2));
  // Response headers can arrive before the retry releases the busy controls.
  const reload=page.locator('#v3-config-reload');
  await expect(reload).toBeEnabled();
  await reload.focus();
  await expect(reload).toBeFocused();
  const reloaded=page.waitForResponse(response=>response.url()===origin+keyboardPath(page) && response.request().method()==='GET');
  await page.keyboard.press('Enter');
  expect((await reloaded).status()).toBe(200);
  await expect(page.locator('#v3-config-prompt')).toHaveValue('Concurrent version');
  await expect(page.locator('#v3-config-retry')).toBeHidden();
  expect(writes).toHaveLength(before+2);
});

for (const destination of ['tab','reopen']) test(`settings keyboard: late failed save respects ${destination}`, async ({page}) => {
  await keyboardSettings(page);
  let release, held=false, finished;
  const settled=new Promise(resolve=>finished=resolve), baseline=await keyboardRead(page);
  try {
    await page.route('**'+keyboardPath(page),async route=>{
      if(route.request().method()!=='PATCH')return route.continue();
      held=true;
      await new Promise(resolve=>release=resolve);
      try {await route.fulfill({status:503,json:{error:'Late failure'}});} finally {finished();}
    });
    await typeValue(page,'#v3-config-prompt','Held keyboard draft');
    await saveButton(page).focus();
    await page.keyboard.press('Enter');
    await expect.poll(()=>held).toBe(true);
    let next,focused;
    if(destination==='tab') {
      await keyboardTab(page,'editor');
      focused=await page.locator(':focus').elementHandle();
      expect(await focused.evaluate(el=>!!el.closest('[data-v3-panel="editor"]')&&!el.closest('[hidden],[inert]'))).toBe(true);
    } else {
      await page.locator('a.sn-breadcrumb-return').focus();
      await page.keyboard.press('Enter');
      // Wait for the dashboard before openSettingsFromCard checks for an existing editor.
      await expect(projectButton(page,'SettingsB')).toBeVisible();
      await openSettingsFromCard(page,'SettingsB',{keyboard:true});
      await page.waitForFunction(()=>document.documentElement.dataset.editorReady==='true');
      await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
      await expect(page.locator('#v3-config-prompt')).toHaveValue('SettingsB');
      await projectSettingsSection(page,'general',{keyboard:true});
      next=languageControl(page,'source');
      await next.focus();
    }
    release();
    await settled;
    if(next)await expect(next).toBeFocused();else expect(await focused.evaluate(el=>el===document.activeElement)).toBe(true);
    if(destination==='reopen') {
      await expect(page.locator('#v3-config-prompt')).toHaveValue('SettingsB');
      await expect(page.locator('#v3-config-status')).not.toContainText('Late failure');
      expect(JSON.parse(await page.locator('#scriptneko-editor-bootstrap').textContent()).PROJECT_ID).toBe(settingsProjectIds.get(page).SettingsB);
    }
    expect((await keyboardRead(page)).revision).toBe(baseline.revision);
  } finally {release?.();}
});

test('settings keyboard: failed reload retains retry focus and a successful reload focuses the form', async ({page}) => {
  await keyboardSettings(page);
  await keyboardTab(page,'editor');
  const url=keyboardPath(page);
  await page.route('**'+url,route=>route.fulfill({status:503,json:{error:'Load failure'}}),{times:2});
  await keyboardTab(page,'settings');
  await projectSettingsSection(page,'general',{keyboard:true});
  await expect(page.locator('#v3-config-status')).toContainText('Load failure');
  await expect(saveButton(page)).toBeDisabled();
  const retry=page.locator('#v3-config-reload');
  const failed=page.waitForResponse(response=>response.url()===origin+url && response.request().method()==='GET');
  await retry.focus();
  await page.keyboard.press('Enter');
  expect((await failed).status()).toBe(503);
  await expect(retry).toBeFocused();
  await expect(saveButton(page)).toBeDisabled();
  const succeeded=page.waitForResponse(response=>response.url()===origin+url && response.request().method()==='GET');
  await page.keyboard.press('Enter');
  expect((await succeeded).status()).toBe(200);
  await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
  await expect(page.locator('#v3-config-prompt')).toHaveValue('SettingsA');
  // Reload retains its launcher. Cover/media and configuration have separate
  // forms; test their actual DOM keyboard order independently of CSS placement.
  await expect(retry).toBeFocused();
  await expect(page.locator('#v3-cover-file')).toBeEnabled();
  await page.keyboard.press('Tab');
  await expect(saveButton(page)).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(retry).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(page.locator('#v3-config-recipes input[type="checkbox"]').last()).toBeFocused();
  await page.locator('#v3-cover-file').focus();
  await page.keyboard.press('Tab');
  await expect(page.locator('#v3-cover-reload')).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(page.locator('#v3-cover-file')).toBeFocused();
  await expect(saveButton(page)).toBeEnabled();
});

for (const destination of ['search','other-project']) test(`settings keyboard: delayed post-save refresh preserves ${destination} focus`, async ({page}) => {
  await keyboardSettings(page);
  const saved=page.waitForResponse(response=>response.url()===origin+keyboardPath(page) && response.request().method()==='PATCH');
  await typeValue(page,'#v3-config-prompt','Saved before list refresh');
  await saveButton(page).focus();
  await page.keyboard.press('Enter');
  expect((await saved).status()).toBe(200);
  await expect(saveButton(page)).toBeEnabled();
  await page.locator('a.sn-breadcrumb-return').focus();
  await page.keyboard.press('Enter');
  await expect(projectButton(page,'SettingsB')).toBeVisible();
  let release,held=false;
  const gate=new Promise(resolve=>release=resolve);
  try {
    await page.route('**/api/v1/dashboard',async route=>{
      const response=await route.fetch();held=true;await gate;await route.fulfill({response});
    },{times:1});
    // Start the refresh after installing the interceptor. The regular polling
    // period is itself five seconds, as long as the default assertion timeout.
    await page.evaluate(()=>{void fetchStatusSnapshot();});
    await expect.poll(()=>held).toBe(true);
    const next=destination==='search'?page.locator('#project-search'):projectButton(page,'SettingsB');
    await next.focus();
    const refreshed=page.waitForResponse(response=>response.url()===origin+'/api/v1/dashboard');
    release();
    expect((await refreshed).status()).toBe(200);
    await expect(next).toBeFocused();
    expect((await keyboardRead(page)).prompt).toBe('Saved before list refresh');
  } finally {release();await page.unrouteAll({behavior:'wait'});}
});
