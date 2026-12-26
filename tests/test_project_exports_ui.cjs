"use strict";

const {test, expect} = require("./editor_ui_public.cjs");
const {exportChoice, chooseEditorExport} = require('./editor_ui_exports.cjs');
const {chooseFile} = require('./editor_ui_files.cjs');
const {randomUUID,createHash} = require('node:crypto');
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const python=process.env.SCRIPTNEKO_TEST_PYTHON||path.join(__dirname,'..','.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const pattern = '**/api/v1/projects/*/exports/*';

async function openEditor(page, folder = 'ExportFixture') {
  await page.goto(origin + '/editor/' + folder + '/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'dialogue.json');
  return page.evaluate(() => JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
}
async function start(page, width = 390) {
  await page.setViewportSize({width, height: 844});
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  expect(await page.evaluate(async () => (await scriptNekoApi.raw('/__fixture_export', {method: 'POST'})).ok)).toBe(true);
  return openEditor(page);
}
async function downloadButton(page) {
  const button = page.locator('#download-files-btn');
  await expect(button).toBeVisible();
  return button;
}

for (const width of [390, 1280]) test(`export keyboard: retry, both ZIPs and return to the current Editor launcher at ${width}`, async ({page}) => {
  await start(page, width);
  const button = await downloadButton(page);
  await expect(button).toHaveAccessibleName('Download files');
  await button.focus();
  await page.route(pattern, route => route.fulfill({status: 503, json: {error: 'Temporary export failure'}}), {times: 1});
  await page.keyboard.press('Enter');
  const modal = page.locator('#editor-download-choice'), close = modal.locator('[data-editor-export-close]');
  await expect(modal).toBeVisible();
  await expect(exportChoice(page, 'ocr')).toBeHidden();
  await expect(modal).toHaveAttribute('role', 'dialog');
  await expect(modal).toHaveAttribute('aria-modal', 'true');
  await expect(close).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(exportChoice(page, 'output')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(exportChoice(page)).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Temporary export failure');
  await expect(exportChoice(page)).toBeEnabled();
  await expect(exportChoice(page)).toBeFocused();
  const first = page.waitForEvent('download');
  await page.keyboard.press('Enter');
  expect((await first).suggestedFilename()).toBe('ExportFixture_edited.zip');
  await expect(modal).toBeHidden();
  await expect(button).toBeFocused();
  await (await downloadButton(page)).focus();
  await page.keyboard.press('Enter');
  await expect(close).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(exportChoice(page, 'output')).toBeFocused();
  const repeated = page.waitForEvent('download');
  await page.keyboard.press('Space');
  expect((await repeated).suggestedFilename()).toBe('ExportFixture_output.zip');
  await expect(button).toBeEnabled();
  await expect(button).toBeFocused();
  await (await downloadButton(page)).focus();
  await page.keyboard.press('Enter');
  await expect(close).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(exportChoice(page)).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(close).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(button).toBeFocused();
});

async function recordingDashboard(page,locale,onLaunch) {
  await page.addInitScript(tag=>localStorage.setItem('gtr_lang',tag),locale);
  await page.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.origin!==origin)return route.abort();
    if(!onLaunch && url.pathname==='/api/v1/local-game-library/scan')return route.fulfill({json:{success:true,items:[],diagnostics:[]}});
    if(url.pathname==='/api/v1/local-game-library/luna-overlay')return onLaunch?onLaunch(route):route.abort();
    return route.continue();
  });
  // Keep the session cookie without starting an unrelated editor navigation.
  // Leaving the editor during startup can abort its requests in WebKit.
  expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
  await page.goto(origin+'/');
}

async function recordingWizard(page,locale='en',sourceLanguage=null,onLaunch=null) {
  await recordingDashboard(page,locale,onLaunch);
  await chooseRecordingSource(page,sourceLanguage,onLaunch);
}

async function chooseRecordingSource(page,sourceLanguage,onLaunch) {
  await page.locator('.btn-new-project').first().click();
  await page.locator('#np-name').fill('OCR-'+randomUUID());
  if(sourceLanguage){
    const picker=page.locator('[data-language-for="np-source-locale"]');
    await picker.getByRole('combobox').fill(sourceLanguage);
    await picker.locator('[role="option"][data-language-tag="'+sourceLanguage+'"]').click();
    await expect(page.locator('#np-source-locale')).toHaveValue(sourceLanguage);
  }
  await page.locator('#np-btn-next').click();
  const source=onLaunch?'luna':'ocr';
  await page.locator('#np-source-'+source).click();
  await expect(page.locator('#np-'+source+'-source')).toBeVisible();
  await expect(page.locator('#np-game-library')).toBeHidden();
  await expect(page.locator('#np-btn-next')).toBeDisabled();
}
const capture={name:'dialogue.ocr.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({
  entries:['Turn left.','Turn right.'].map(text=>({id:createHash('sha256').update(text).digest('hex'),text}))
}))};

test('OCR wizard offers only local downloads and requires a recording, including at narrow widths',async({page},info)=>{
  await recordingWizard(page,'pl');
  await expect(page.locator('#np-ocr-title')).toContainText('dialogi');
  const card=page.locator('#np-ocr-source');
  await expect(card.locator('a[download]')).toHaveCount(3);
  for(const name of ['ScriptNekoOCR.exe','ScriptNekoOCR-source.zip','ScriptNekoOCR.zip']){
    const url='/static/runtime/ocr-player/'+name;
    await expect(card.locator('a[download="'+name+'"]')).toHaveAttribute('href',url);
    const file=await page.request.get(origin+url);
    expect(file.status()).toBe(200);
    expect((await file.body()).subarray(0,2).toString()).toBe(name.endsWith('.exe')?'MZ':'PK');
  }
  for(const width of [1366,390,320]){
    await page.setViewportSize({width,height:768});
    await expect.poll(()=>page.locator('.sn-project-wizard-body').evaluate(body=>body.scrollWidth<=body.clientWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('ocr-'+width+'.png'),animations:'disabled'});
  }
  await page.locator('#np-import-ocr').setInputFiles({...capture,name:'wrong.json'});
  await expect(page.locator('#np-feedback')).toContainText('.ocr.json');
  await expect(page.locator('#np-btn-next')).toBeDisabled();
});

test('OCR and Luna open one local overlay without sending an OCR area',async({page})=>{
  const calls=[];
  await recordingWizard(page,'pl',null,async route=>{
    calls.push(route.request().postDataJSON());
    await route.fulfill({json:{success:true}});
  });
  await page.locator('#np-source-ocr').click();
  await page.locator('#np-ocr-open').click();
  await expect(page.locator('#np-ocr-status')).toContainText('OCR ekranu');
  await expect(page.locator('#np-btn-next')).toBeDisabled();
  expect(calls).toEqual([{language:'pl'}]);
});

test('OCR format through Files or ZIP preserves conflicting recipes and other selections',async({page})=>{
  await recordingWizard(page,'fr');
  await expect(page.locator('#np-ocr-title')).toHaveText('Capture dialogue from the screen');
  await page.locator('#np-source-manual').click();
  await page.locator('#np-import-files').setInputFiles(capture);
  await expect(page.locator('#np-count-dialogue')).toHaveText('1');
  await page.locator('#np-btn-next').click();
  const existing=page.locator('#np-template input[value="fixture"]');
  await existing.check();
  const writes=[];
  await page.route('**/api/v1/recipes/item?name=*',route=>route.fulfill({
    json:{success:true,template:{name:'ScriptNeko OCR v2',file_extension:'.ocr.json',
      schema_version:2,template_type:'json',config:{mapping:{}}},revision:'a'.repeat(64)}
  }));
  page.on('request',req=>{if(req.method()==='POST'&&new URL(req.url()).pathname==='/api/v1/recipes')writes.push(req.url());});
  await page.locator('#np-ocr-use').click();
  await expect(page.locator('#np-feedback')).toContainText('differs');
  await expect(existing).toBeChecked();
  expect(writes).toEqual([]);
});

test('OCR recording goes through Formats, saved dialogue edits and the Windows player patch',async({page},info)=>{
  await recordingWizard(page);
  const chooser=page.waitForEvent('filechooser');
  await page.locator('#np-ocr-choose').click();await (await chooser).setFiles(capture);
  await expect(page.locator('#np-ocr-selection')).toBeVisible();
  await expect(page.locator('#np-ocr-selection')).toHaveText(capture.name);
  await expect(page.locator('#np-source-ocr')).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('#np-btn-next')).toBeEnabled();
  await page.screenshot({path:info.outputPath('ocr-capture.png'),animations:'disabled'});
  const next=()=>page.locator('#np-btn-next').click();
  await next();
  const button=page.locator('#np-ocr-use');
  await expect(button).toBeVisible();
  const writes=[];
  page.on('request',req=>{if(req.method()==='POST'&&new URL(req.url()).pathname==='/api/v1/recipes')writes.push(req.postDataJSON());});
  await button.click();
  const selected=page.locator('#np-template input[value="ScriptNeko OCR v2"]');
  await expect(selected).toBeChecked();
  const created=writes.length;
  expect(created).toBeLessThanOrEqual(1);
  if(created)expect(writes[0].revision).toBeNull();
  await selected.uncheck();
  await button.click();
  await expect(selected).toBeChecked();
  expect(writes.length).toBe(created);
  await page.screenshot({path:info.outputPath('ocr-format.png'),animations:'disabled'});
  await next();await expect(page.locator('#np-glossary-add')).toBeVisible();await next();
  await page.locator('#np-btn-finish').click();await page.locator('#np-result-open').click();
  const target=page.locator('#tgt-ta');
  await expect(page.locator('#dlg-counter')).toHaveText('1 / 2');
  await expect(page.locator('#src-ta')).toContainText('Turn left.');
  await expect(target).toHaveValue('');
  await page.locator('#download-files-btn').click();
  const patch=exportChoice(page,'ocr');
  await patch.click();
  const status=page.locator('#editor-download-status');
  await expect(status).toContainText('Save at least one translation');
  await page.keyboard.press('Escape');
  await target.fill('Skręć w lewo.');await expect(page.locator('#save-indicator')).toContainText('Saved!');
  await page.locator('#download-files-btn').click();
  await page.route('**/exports/ocr',route=>route.fulfill({status:409,json:{code:'conflict',current:{reason:'ocr_duplicate',id:'ab1234567890'}}}),{times:1});
  await patch.click();
  await expect(status).toContainText('different translations');
  await expect(status).toContainText('ab1234567890');
  await page.route('**/exports/ocr',route=>route.fulfill({status:409,json:{code:'conflict',current:{reason:'ocr_spacing',first:4,second:16}}}),{times:1});
  await patch.click();
  await expect(status).toContainText('cannot distinguish');
  await expect(status).toContainText('(4, 16)');
  for(const [reason,expected] of [['ocr_text','invalid characters'],['ocr_id','no longer matches']]){
    await page.route('**/exports/ocr',route=>route.fulfill({status:409,json:{code:'conflict',current:{reason}}}),{times:1});
    await patch.click();
    await expect(status).toContainText(expected);
  }
  await page.screenshot({path:info.outputPath('ocr-export.png'),animations:'disabled'});
  const response=page.waitForResponse('**/exports/ocr');
  const downloading=page.waitForEvent('download');await patch.click();
  const reply=await response;
  expect(reply.status(),reply.ok()?'':await reply.text()).toBe(200);
  const download=await downloading;
  const records=await playerRecords(download);
  const digest=createHash('sha256').update('Turn left.').digest('hex');
  expect(records).toEqual(['ScriptNekoOCR/1',digest+'\t'+Buffer.from('Skręć w lewo.').toString('base64')]);
});

async function playerRecords(download){
  expect(download.suggestedFilename()).toMatch(/_ocr\.zip$/);
  const check='import sys,zipfile\nwith zipfile.ZipFile(sys.argv[1]) as z:\n assert "ScriptNekoOCR.exe" in z.namelist()\n sys.stdout.buffer.write(z.read("translation.snocr"))';
  return execFileSync(python,['-c',check,await download.path()],{encoding:'utf8'}).trim().split(/\r?\n/);
}

test('OCR v2 keeps direct translations separate, omits untranslated lines and leaves the v1 recipe intact',async({page},info)=>{
  await recordingDashboard(page,'en',null);
  const old=await page.evaluate(async()=>{
    const recipe={
      name:'ScriptNeko OCR v1',description:'ScriptNeko OCR',file_extension:'.ocr.json',
      schema_version:2,template_type:'json',config:{mapping:{
        records:['entries',{each:true}],id:{mode:'field',value:{pointer:'/id'}},
        sources:[{pointer:'/text'}],targets:['/text'],target_mode:'overwrite'
      }}
    };
    const path='/api/v1/recipes';
    const read=()=>scriptNekoApi.request(path+'/item?name='+encodeURIComponent(recipe.name));
    try {return await read();}
    catch(error){if(error.status!==404)throw error;}
    await scriptNekoApi.request(path,{json:{operation_id:scriptNekoApi.operationId(),revision:null,recipe}});
    return read();
  });
  expect(old.template.config.mapping.target_mode).toBe('overwrite');
  // The legacy recipe was seeded through the API after the dashboard loaded.
  // Refresh its catalog in the same authenticated session.
  await page.reload();
  await chooseRecordingSource(page,'ja',null);
  await expect(page.locator('#np-target-locale')).toHaveValue('pl');
  const entries=['今夜の星空はきれいだ。','また明日。'].map(text=>({id:createHash('sha256').update(text).digest('hex'),text}));
  entries[0].translation='Dziś gwiazdy są piękne.';
  const chooser=page.waitForEvent('filechooser');
  await page.locator('#np-ocr-choose').click();
  await (await chooser).setFiles({...capture,buffer:Buffer.from(JSON.stringify({entries}))});
  const next=()=>page.locator('#np-btn-next').click();
  await next();
  const legacy=page.locator('#np-template input[value="ScriptNeko OCR v1"]');
  await legacy.check();
  await page.locator('#np-ocr-use').click();
  await expect(page.locator('#np-template input[value="ScriptNeko OCR v2"]')).toBeChecked();
  await expect(legacy).not.toBeChecked();
  const after=await page.evaluate(()=>scriptNekoApi.request('/api/v1/recipes/item?name='+encodeURIComponent('ScriptNeko OCR v1')));
  expect(after.revision).toBe(old.revision);
  expect(after.template).toEqual(old.template);
  await next();await expect(page.locator('#np-glossary-add')).toBeVisible();await next();
  // The first GET can legitimately precede the import. Hold the real POST
  // until that empty snapshot is visible, then verify the background refresh.
  await page.locator('#np-btn-finish').click();
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  await page.route('**/document-sync',async route=>{
    await gate;
    await route.fallback();
  },{times:1});
  const synced=page.waitForResponse('**/document-sync');
  try {
    await page.locator('#np-result-open').click();
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect(page.locator('#sync-btn')).toHaveAttribute('aria-busy','true');
    await expect(page.locator('#dlg-counter')).toHaveText('0 / 0');
    await expect(page.locator('#placeholder-area')).toHaveText('Loading dialogues…');
  } finally {release();}
  const receipt=await synced;
  expect(receipt.status()).toBe(200);
  expect(await receipt.json()).toMatchObject({success:true,partial:false,results:[{status:'synchronized',count:2}]});
  await expect(page.locator('#dlg-counter')).toHaveText('1 / 2');
  await page.evaluate(()=>scriptNekoTestDOM.selectIndex(0));
  await expect(page.locator('#src-ta')).toContainText(entries[0].text);
  await expect(page.locator('#tgt-ta')).toHaveValue(entries[0].translation);
  await page.screenshot({path:info.outputPath('ocr-direct.png'),animations:'disabled'});
  await page.locator('#btn-next').click();
  await expect(page.locator('#src-ta')).toContainText(entries[1].text);
  await expect(page.locator('#tgt-ta')).toHaveValue('');
  await page.locator('#download-files-btn').click();
  const downloading=page.waitForEvent('download');
  await exportChoice(page,'ocr').click();
  expect(await playerRecords(await downloading)).toEqual([
    'ScriptNekoOCR/1',entries[0].id+'\t'+Buffer.from(entries[0].translation).toString('base64')
  ]);
});

for(const [locale,theme] of [['pl','light'],['en','dark']])test('Luna wizard uses a local launch, handles failures and keeps recording choice on mobile · '+locale,async({page},info)=>{
  const calls=[],errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.addInitScript(mode=>localStorage.setItem('gtr_theme',mode),theme);
  let code=403,release;
  const blocked=new Promise(resolve=>release=resolve);
  await recordingWizard(page,locale,null,async route=>{
    const request=route.request();
    calls.push({url:request.url(),method:request.method(),body:request.postDataJSON()});
    if(code===200)await blocked;
    return route.fulfill({status:code,json:code===200?{success:true}:{error:'private backend diagnostics'}});
  });
  const panel=page.locator('#np-luna-source'),status=page.locator('#np-luna-status'),open=page.locator('#np-luna-open');
  await expect(page.locator('html')).toHaveAttribute('data-theme',theme);
  await expect(page.locator('#np-source-ocr + #np-source-luna')).toHaveAttribute('aria-pressed','true');
  await expect(panel).toContainText(locale==='pl'?'lokalne API WebSocket':'local WebSocket API');
  await expect(panel).toContainText(locale==='pl'?'Kopiuj ścieżkę':'Copy file path');
  await expect(panel).toContainText('2333');
  await expect(panel).toContainText('Ctrl+Enter');
  await expect(panel).toContainText('ScriptNeko OCR v2');
  await expect(open).toHaveText(locale==='pl'?'Otwórz natywną nakładkę':'Open native overlay');
  await expect(page.locator('#np-ocr-source')).toBeHidden();
  expect(calls).toEqual([]);
  for(const width of [1366,920,390,320]){
    await page.setViewportSize({width,height:768});
    await expect.poll(()=>page.locator('.sn-project-wizard-body').evaluate(body=>body.scrollWidth<=body.clientWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('luna-'+locale+'-'+width+'.png'),animations:'disabled'});
  }
  const ratios=await page.locator('#np-source-luna, #np-luna-source :is(button,p:not([hidden]),strong,h4)').evaluateAll(nodes=>nodes.map(node=>{
    const luminance=color=>{
      const [r,g,b]=color.match(/[\d.]+/g).slice(0,3).map(n=>Number(n)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);
      return .2126*r+.7152*g+.0722*b;
    };
    let surface=node;
    while(surface.parentElement && getComputedStyle(surface).backgroundColor==='rgba(0, 0, 0, 0)')surface=surface.parentElement;
    const fg=luminance(getComputedStyle(node).color),bg=luminance(getComputedStyle(surface).backgroundColor);
    return {name:node.id||node.dataset.i18n,ratio:(Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05)};
  }));
  for(const {name,ratio} of ratios)expect(ratio,name).toBeGreaterThanOrEqual(4.5);
  await page.locator('#np-import-ocr').setInputFiles({...capture,name:'wrong.json'});
  await expect(page.locator('#np-feedback')).toContainText('.ocr.json');
  await expect(page.locator('#np-btn-next')).toBeDisabled();
  const messages=locale==='pl'?['zaloguj','zaloguj','Inny administrator','Za dużo prób','niedostępna','potwierdzić']:['Sign in','Sign in','Another administrator','Too many attempts','unavailable','confirm launch'];
  for(const [i,error] of [401,403,409,429,503,500].entries()){
    code=error;await open.click();
    await expect(status).toContainText(messages[i]);
    await expect(status).not.toContainText('private');
    await expect(open).toBeEnabled();
  }
  code=200;
  try{
    await open.click();
    await expect(open).toBeDisabled();
    await page.locator('#np-source-manual').click();
    await expect(panel).toBeHidden();
  }finally{release();}
  await expect(status).toContainText(locale==='pl'?'otwarta':'opened');
  await expect(page.locator('#np-manual-source')).toBeVisible();
  await expect(page.locator('#np-feedback')).toBeHidden();
  await page.locator('#np-source-luna').click();
  await expect(open).toBeEnabled();
  expect(calls).toHaveLength(7);
  for(const call of calls)expect(call).toEqual({url:origin+'/api/v1/local-game-library/luna-overlay',method:'POST',body:{language:locale}});
  await page.locator('#np-import-ocr').setInputFiles(capture);
  await expect(page.locator('#np-luna-selection')).toHaveText(capture.name);
  await page.screenshot({path:info.outputPath('luna-'+locale+'-mobile-import.png'),animations:'disabled'});
  await page.locator('#np-source-ocr').click();
  await expect(page.locator('#np-ocr-selection')).toHaveText(capture.name);
  await page.locator('#np-source-luna').click();
  await expect(page.locator('#np-luna-selection')).toHaveText(capture.name);
  await expect(page.locator('#np-btn-next')).toBeEnabled();
  expect(errors).toEqual([]);
});

test('Luna recording imports the overlay translation and exports only translated lines through OCR v2',async({page},info)=>{
  let launches=0;
  await recordingWizard(page,'en','ja',route=>{launches++;return route.fulfill({json:{success:true}});});
  await page.locator('#np-luna-open').click();
  await expect(page.locator('#np-luna-status')).toContainText('Overlay opened');
  const entries=['月がきれいですね。','おやすみ。'].map(text=>({id:createHash('sha256').update(text).digest('hex'),text}));
  entries[0].translation='Ale piękny księżyc.';
  // Use the same on-disk writer as the native overlay, without starting it or connecting to a game.
  const name='Luna.ocr.json',file=info.outputPath(name);
  const writer=[
    'import json, sys',
    'from pathlib import Path',
    'sys.path.insert(0,sys.argv[1])',
    'from scriptneko.desktop.luna_recording import LunaRecording',
    'recording=LunaRecording(Path(sys.argv[2]))',
    'for row in json.load(sys.stdin.buffer):',
    '    index=recording.capture(row["text"])',
    '    if "translation" in row: recording.save(index,row["translation"])',
    'patch=Path(sys.argv[3])',
    'LunaRecording(recording.path,resume=True).export(patch)',
    'sys.stdout.buffer.write(patch.read_bytes())'
  ].join('\n');
  const standalone=execFileSync(python,['-c',writer,path.resolve(__dirname,'../src'),file,info.outputPath('translation.snocr')],
    {input:JSON.stringify(entries),encoding:'utf8'}).trim().split(/\r?\n/);
  const chooser=page.waitForEvent('filechooser');
  await page.locator('#np-luna-choose').click();
  await (await chooser).setFiles(file);
  await expect(page.locator('#np-luna-selection')).toHaveText(name);
  await expect(page.locator('#np-source-luna')).toHaveAttribute('aria-pressed','true');
  await page.screenshot({path:info.outputPath('luna-selection.png'),animations:'disabled'});
  const next=()=>page.locator('#np-btn-next').click();
  await next();
  await page.locator('#np-ocr-use').click();
  await expect(page.locator('#np-template input[value="ScriptNeko OCR v2"]')).toBeChecked();
  await next();await expect(page.locator('#np-glossary-add')).toBeVisible();await next();
  await page.locator('#np-btn-finish').click();await page.locator('#np-result-open').click();
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  await expect(page.locator('#dlg-counter')).toHaveText('1 / 2');
  await page.evaluate(()=>scriptNekoTestDOM.selectIndex(0));
  await expect(page.locator('#src-ta')).toContainText(entries[0].text);
  await expect(page.locator('#tgt-ta')).toHaveValue(entries[0].translation);
  await page.screenshot({path:info.outputPath('luna-import.png'),animations:'disabled'});
  await page.locator('#btn-next').click();
  await expect(page.locator('#src-ta')).toContainText(entries[1].text);
  await expect(page.locator('#tgt-ta')).toHaveValue('');
  await page.locator('#download-files-btn').click();
  const downloading=page.waitForEvent('download');
  await exportChoice(page,'ocr').click();
  const records=await playerRecords(await downloading);
  expect(records).toEqual(['ScriptNekoOCR/1',entries[0].id+'\t'+Buffer.from(entries[0].translation).toString('base64')]);
  expect(records).toEqual(standalone);
  expect(launches).toBe(1);
});

test('export keyboard: late completion cannot replace a newly opened project or its focus', async ({page}) => {
  const originalProject = await start(page, 1280);
  const reads = [], downloads = [];
  page.on('download', download => downloads.push(download));
  let release, held = false, fulfilled;
  const finished = new Promise(resolve => fulfilled = resolve);
  try {
    const button = await downloadButton(page);
    await page.route(pattern, async route => {
      reads.push(route.request().url());
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      held = true;
      await new Promise(resolve => release = resolve);
      try { await route.fulfill({response}); } finally { fulfilled(); }
    }, {times: 1});
    await button.focus();
    await page.keyboard.press('Enter');
    await exportChoice(page).focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await expect(button).toBeDisabled();
    const nextProject = await openEditor(page, 'Fixture');
    expect(nextProject).not.toBe(originalProject);
    const nextButton = await downloadButton(page);
    await nextButton.focus();
    await page.keyboard.press('Enter');
    await exportChoice(page).focus();
    release();
    await finished;
    await expect(page.locator('#editor-download-choice')).toBeVisible();
    await expect(exportChoice(page)).toBeFocused();
    await expect(nextButton).toBeEnabled();
    expect(downloads).toHaveLength(0);
    expect(reads).toEqual([`${origin}/api/v1/projects/${originalProject}/exports/edited`]);
    const current = page.waitForEvent('download');
    await page.keyboard.press('Enter');
    expect((await current).suggestedFilename()).toBe('Fixture_edited.zip');
    await expect(nextButton).toBeFocused();
  } finally { release?.(); }
});

for (const width of [390, 1280]) test(`editor export keyboard: retry and late response respect navigation at ${width}`, async ({page}) => {
  await start(page, width);
  const button = await downloadButton(page);
  await button.focus();
  await page.route(pattern, route => route.fulfill({status: 503, json: {error: 'Temporary export failure'}}), {times: 1});
  await page.keyboard.press('Enter');
  await exportChoice(page).focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Temporary export failure');
  await expect(button).toBeEnabled();
  await expect(exportChoice(page)).toBeFocused();
  const download = page.waitForEvent('download');
  await page.keyboard.press('Space');
  expect((await download).suggestedFilename()).toBe('ExportFixture_edited.zip');
  await expect(button).toBeEnabled();
  await expect(button).toBeFocused();
  await (await downloadButton(page)).focus();
  let release, held = false;
  try {
    await page.route(pattern, async route => {
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({status: 503, json: {error: 'Late export failure'}});
    }, {times: 1});
    await page.keyboard.press('Enter');
    await exportChoice(page).focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => held).toBe(true);
    await expect(button).toBeDisabled();
    const next = page.locator('#tgt-ta');
    await page.keyboard.press('Escape');
    await next.focus();
    await expect(next).toBeFocused();
    release();
    await expect(button).toBeEnabled();
    await expect(next).toBeFocused();
  } finally { release?.(); }
});

test('both Editor export choices download actual ZIPs through canonical project IDs', async ({page}) => {
  const projectId = await start(page, 1280);
  const seen = [];
  page.on('request', request => { if (request.url().includes('/exports/')) seen.push(request.url()); });
  for (const kind of ['edited', 'output']) {
    const download = page.waitForEvent('download');
    await chooseEditorExport(page, kind);
    expect((await download).suggestedFilename()).toBe(`ExportFixture_${kind}.zip`);
    await expect(page.locator('#editor-download-choice')).toBeHidden();
  }
  expect(seen).toEqual(['edited', 'output'].map(kind => `${origin}/api/v1/projects/${projectId}/exports/${kind}`));
  const output = await page.request.get(`${origin}/api/v1/projects/${projectId}/exports/output`);
  expect(output.ok()).toBe(true);
  expect(output.headers()['content-type']).toContain('application/zip');
  expect(output.headers()['content-disposition']).toContain('ExportFixture_output.zip');
  expect((await output.body()).subarray(0, 4)).toEqual(Buffer.from([0x50, 0x4b, 0x03, 0x04]));
});

test('Editor export rejects HTML and server failure, restores the launcher and retries', async ({page}) => {
  await start(page);
  const button = await downloadButton(page);
  let reads = 0, downloads = 0;
  page.on('request', request => { if (request.url().includes('/exports/')) reads++; });
  page.on('download', () => downloads++);
  await page.route(pattern, route => route.fulfill({status: 503, json: {success: false, error: 'Export failed'}}), {times: 1});
  await chooseEditorExport(page);
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Export failed');
  await expect(button).toBeEnabled();
  expect(reads).toBe(1);
  await page.route(pattern, route => route.fulfill({contentType: 'text/html', body: 'Sign in'}), {times: 1});
  await chooseEditorExport(page);
  await expect(page.locator('#editor-download-choice #editor-download-status:visible')).toHaveText('Could not download the file. Please try again.');
  await expect(button).toBeEnabled();
  expect(downloads).toBe(0);
  const download = page.waitForEvent('download');
  await chooseEditorExport(page);
  expect((await download).suggestedFilename()).toBe('ExportFixture_edited.zip');
  expect(reads).toBe(3);
});

test('duplicate export is blocked and returning from Translator resumes the existing read', async ({page}) => {
  const projectId = await start(page, 1280);
  const button = await downloadButton(page);
  let release, entered, reads = 0;
  const reached = new Promise(resolve => entered = resolve);
  const blocked = new Promise(resolve => release = resolve);
  try {
    await page.route(pattern, async route => {
      reads++;
      entered();
      await blocked;
      await route.continue();
    });
    await chooseEditorExport(page);
    await reached;
    await expect(button).toBeDisabled();
    await expect(page.locator('#editor-download-choice')).toHaveAttribute('aria-busy', 'true');
    await page.evaluate(() => ScriptNekoEditor.actions.downloadEditorFiles());
    expect(reads).toBe(1);
    await page.keyboard.press('Escape');
    await page.locator('.v3-sidebar [data-v3-tab="translator"]').click();
    await expect(page.locator('#v3-translator-panel')).toBeVisible();
    await expect(page.locator('#v3-translator-file-rows tr')).toHaveCount(1);
    await page.locator('.v3-sidebar [data-v3-tab="editor"]').click();
    const resumed = await downloadButton(page);
    await expect(resumed).toBeDisabled();
    expect(reads).toBe(1);
    const download = page.waitForEvent('download');
    release();
    expect((await download).suggestedFilename()).toBe('ExportFixture_edited.zip');
    await expect(resumed).toBeEnabled();
    expect(reads).toBe(1);
    expect(await page.evaluate(() => JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID)).toBe(projectId);
  } finally { release?.(); }
});
