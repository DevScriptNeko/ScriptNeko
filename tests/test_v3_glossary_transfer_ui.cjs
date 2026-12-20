'use strict';
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const {test,expect}=require('./editor_ui_public.cjs');
const fs=require('node:fs/promises');
const Papa=require('../static/papaparse.min.js');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20239';
const pattern='**/api/v1/projects/*/glossary';
async function start(page) {
  await page.setViewportSize({width:390,height:844});
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.evaluate(()=>I18N.setLang('en'));
  await projectTab(page,'glossary');await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');await page.locator('#gls-sort').selectOption('stored');
  await expect(page.locator('#gls-import-mode')).toHaveValue('replace');
  await expect(page.locator('#gls-export-format')).toHaveValue('json');
  return read(page);
}
async function api(page,method='GET',body=null) {
  return page.evaluate(({method,body})=>{
    const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    return scriptNekoApi.result('/api/v1/projects/'+config.PROJECT_ID+'/glossary',{method,...(body?{json:body}:{})});
  },{method,body});
}
async function read(page) {const snapshot=await api(page);expect(snapshot.success).toBe(true);return snapshot;}
async function replace(page,terms) {const snapshot=await read(page),saved=await api(page,'PUT',{revision:snapshot.revision,terms});expect(saved.success).toBe(true);return saved;}
async function refresh(page) {
  const response=page.waitForResponse(response=>response.request().method()==='GET'&&response.url().endsWith('/glossary'));
  await page.evaluate(()=>ScriptNekoEditor.actions.openGlossary());const snapshot=await (await response).json();
  await expect(page.locator('.gls-item')).toHaveCount(Math.min(snapshot.terms.length,10));
  if(snapshot.terms.length){await expect(page.locator('.gls-term').first()).toHaveText(snapshot.terms[0].term);await expect(page.locator('.gls-trans').first()).toHaveText(snapshot.terms[0].translation);}
}
async function restore(page,baseline) {await page.unroute(pattern);await replace(page,baseline.terms);}
const jsonFile=terms=>({name:'glossary.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({format:'scriptneko-glossary',version:1,terms}))});
const csvFile=text=>({name:'glossary.csv',mimeType:'text/csv',buffer:Buffer.from(text)});
async function openTransfer(page,kind) {
  const other=kind==='import'?'export':'import';
  if(await page.locator('#gls-'+other+'-dialog').isVisible())await page.locator('#gls-'+other+'-dialog [data-gls-close-transfer]').click();
  if(!await page.locator('#gls-'+kind+'-dialog').isVisible())await page.locator('#gls-open-'+kind+'-btn').click();
}
async function importFile(page,file) {await openTransfer(page,'import');await handleDialogs(page, dialog=>dialog.accept(), {once:true});const response=page.waitForResponse(response=>response.request().method()==='PUT'&&response.url().endsWith('/glossary'));await page.locator('#gls-import-file').setInputFiles(file);return response;}
test('mobile CSV download and replace round trip preserve literal cells while JSON retains notes',async({page},info)=>{
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const baseline=await start(page);
  const terms=[{id:'literal-one',term:'source, "quote"\nnext line',translation:'cel, "cytat"\nnowy wiersz',notes:'JSON preserves this note'},{id:'literal-two',term:'semicolon; term',translation:'literal; target',notes:'Other note'}];
  try {
    await replace(page,terms);await refresh(page);
    await openTransfer(page,'export');const jsonDownload=page.waitForEvent('download');await page.locator('#gls-export-btn').click();const json=await jsonDownload;
    expect(json.suggestedFilename()).toBe('glossary.json');expect(JSON.parse(await fs.readFile(await json.path(),'utf8')).terms).toEqual(terms);
    await openTransfer(page,'export');await page.locator('#gls-export-format').selectOption('csv');
    const csvDownload=page.waitForEvent('download');await page.locator('#gls-export-btn').click();const csv=await csvDownload;
    expect(csv.suggestedFilename()).toBe('glossary.csv');const bytes=await fs.readFile(await csv.path());
    expect(bytes.subarray(0,3)).toEqual(Buffer.from([0xef,0xbb,0xbf]));
    expect(Papa.parse(bytes.toString('utf8'),{delimiter:',',skipEmptyLines:true}).data).toEqual(terms.map(row=>[row.term,row.translation]));
    expect((await importFile(page,{name:'round-trip.csv',mimeType:'text/csv',buffer:bytes})).status()).toBe(200);
    const saved=await read(page);expect(saved.terms.map(({term,translation,notes})=>({term,translation,notes}))).toEqual(terms.map(row=>({term:row.term,translation:row.translation,notes:''})));
    await page.setViewportSize({width:360,height:844});
    for(const theme of ['light','dark']) {
      await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;localStorage.setItem('gtr_theme',theme);},theme);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
      await page.screenshot({path:info.outputPath('glossary-transfer-'+theme+'-360.png'),fullPage:true,animations:'disabled'});
    }
    expect(errors).toEqual([]);
  } finally {await restore(page,baseline);}
});
test('append keeps existing IDs and notes and refuses duplicate or invalid imports without a write',async({page})=>{
  const baseline=await start(page),existing={id:'existing-term-id',term:'Original',translation:'Saved translation',notes:'Retained note'};
  try {
    await replace(page,[existing]);await refresh(page);await openTransfer(page,'import');await page.locator('#gls-import-mode').selectOption('append');
    expect((await importFile(page,jsonFile([{term:'Added',translation:'New translation',notes:'Imported note'}]))).status()).toBe(200);
    const appended=await read(page);expect(appended.terms[0]).toEqual(existing);expect(appended.terms[1]).toMatchObject({term:'Added',translation:'New translation',notes:'Imported note'});
    const writes=[];await page.route(pattern,route=>{if(route.request().method()==='PUT')writes.push(route.request().postDataJSON());return route.continue();});
    await openTransfer(page,'import');await page.locator('#gls-import-file').setInputFiles(csvFile('"Original","Overwritten"'));
    await expect(page.locator('#ed-toast')).toContainText('Duplicate terms are not imported');
    expect((await read(page)).terms).toEqual(appended.terms);expect(writes).toEqual([]);
    await page.locator('#gls-import-file').setInputFiles(csvFile('"Broken",unclosed,"third column"'));
    await expect(page.locator('#ed-toast')).toContainText('Invalid CSV');
    expect((await read(page)).terms).toEqual(appended.terms);expect(writes).toEqual([]);
  } finally {await restore(page,baseline);}
});
test('append validates the combined 10000 row limit before attempting replacement',async({page})=>{
  const baseline=await start(page);
  try {
    const terms=Array.from({length:10000},(_,i)=>({id:'limit-'+i,term:'Term '+i,translation:'',notes:''}));
    await replace(page,terms);await refresh(page);await openTransfer(page,'import');await page.locator('#gls-import-mode').selectOption('append');
    const writes=[];await page.route(pattern,route=>{if(route.request().method()==='PUT')writes.push(route.request().postDataJSON());return route.continue();});
    await page.locator('#gls-import-file').setInputFiles(csvFile('"One extra","Nowy"'));
    await expect(page.locator('#ed-toast')).toContainText('at most 10000 terms');
    expect((await read(page)).terms).toEqual(terms);expect(writes).toEqual([]);
  } finally {await restore(page,baseline);}
});
test('append captures the original CAS and mode before file I/O and does not overwrite another author',async({page})=>{
  const baseline=await start(page),original={id:'before-file-read',term:'Original',translation:'Before',notes:'Original note'};
  try {
    const before=await replace(page,[original]);await refresh(page);await openTransfer(page,'import');await page.locator('#gls-import-mode').selectOption('append');
    await page.evaluate(()=>{
      const real=File.prototype.arrayBuffer;let release;
      const wait=new Promise(resolve=>{release=resolve;});
      File.prototype.arrayBuffer=function(){return wait.then(()=>real.call(this));};
      window.releaseGlossaryFile=()=>{File.prototype.arrayBuffer=real;release();};
    });
    await page.locator('#gls-import-file').setInputFiles(csvFile('"Added","Imported"'));
    const remote={...original,translation:'Other author'};await replace(page,[remote]);await refresh(page);
    await page.locator('#gls-import-mode').selectOption('replace');
    await handleDialogs(page, dialog=>{expect(dialog.message()).toContain('Append 1 terms');return dialog.accept();}, {once:true});
    const response=page.waitForResponse(response=>response.request().method()==='PUT'&&response.url().endsWith('/glossary'));
    await page.evaluate(()=>window.releaseGlossaryFile());const rejected=await response;
    expect(rejected.status()).toBe(409);expect(rejected.request().postDataJSON().revision).toBe(before.revision);
    expect(rejected.request().postDataJSON().terms[0]).toEqual(original);
    expect((await read(page)).terms).toEqual([remote]);await expect(page.locator('#glossary-list')).toContainText('Other author');
  } finally {await restore(page,baseline);}
});
test('an append committed before a lost acknowledgement retries the identical replacement once',async({page})=>{
  const baseline=await start(page),original={id:'original-retry',term:'Original retry',translation:'Before',notes:'Keep note'};
  try {
    await replace(page,[original]);await refresh(page);await openTransfer(page,'import');await page.locator('#gls-import-mode').selectOption('append');
    const writes=[];let first=true;
    await page.route(pattern,async route=>{
      if(route.request().method()!=='PUT')return route.continue();
      writes.push(route.request().postDataJSON());const response=await route.fetch();
      if(first){first=false;expect(response.status()).toBe(200);return route.abort('failed');}
      return route.fulfill({response});
    });
    await handleDialogs(page, dialog=>dialog.accept(), {once:true});await page.locator('#gls-import-file').setInputFiles(csvFile('"Added retry","Imported once"'));
    await expect(page.locator('#gls-retry-save-btn')).toBeVisible();const committed=await read(page);expect(committed.terms).toHaveLength(2);
    const retry=page.waitForResponse(response=>response.request().method()==='PUT'&&response.url().endsWith('/glossary'));
    await page.locator('#gls-retry-save-btn').click();expect((await retry).status()).toBe(200);
    await expect(page.locator('#gls-retry-save-btn')).toBeHidden();expect(writes).toHaveLength(2);expect(writes[1]).toEqual(writes[0]);
    expect((await read(page)).terms).toEqual(committed.terms);expect(committed.terms[0]).toEqual(original);
  } finally {await restore(page,baseline);}
});
