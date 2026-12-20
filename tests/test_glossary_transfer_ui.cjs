'use strict';
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const {test,expect}=require('./editor_ui_public.cjs');
const fs=require('node:fs/promises');
const Papa=require('../static/papaparse.min.js');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const existing={id:'existing',term:'Existing',translation:'Saved',notes:'Keep this note'};
async function editor(page,folder) {
  await page.goto(origin+'/editor/'+encodeURIComponent(folder)+'/');
  await page.evaluate(()=>scriptNekoTestDOM.ready());await page.evaluate(()=>I18N.setLang('en'));
  await projectTab(page,'glossary');await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');await page.locator('#gls-sort').selectOption('stored');await expect(page.locator('#gls-open-import-btn')).toBeVisible();
  return page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
}
async function refresh(page,terms) {
  const response=page.waitForResponse(r=>r.request().method()==='GET' && r.url().endsWith('/glossary'));
  await page.evaluate(()=>ScriptNekoEditor.actions.openGlossary());await response;
  await expect(page.locator('#glossary-list .gls-item')).toHaveCount(Math.min(terms.length,10));
  if(terms.length)await expect(page.locator('#glossary-list .gls-term').first()).toHaveText(terms[0].term);
}
async function start(page) {
  await page.setViewportSize({width:390,height:844});
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await handleDialogs(page, dialog=>dialog.accept());
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  const fixture=await page.evaluate(()=>scriptNekoApi.request('/__fixture_hook',{json:{}}));
  const id=await editor(page,fixture.folder),before=await state(page,id);
  const result=await page.evaluate(({id,revision,terms})=>scriptNekoApi.result('/api/v1/projects/'+id+'/glossary',{method:'PUT',json:{revision,terms}}),{id,revision:before.revision,terms:[existing]});
  expect(result.success).toBe(true);await refresh(page,[existing]);await openTransfer(page,'import');await page.locator('#gls-import-mode').selectOption('append');await closeTransfer(page,'import');
  return {...fixture,id};
}
async function state(page,id) {return page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/glossary'),id);}
async function closeTransfer(page,kind) {if(await page.locator('#gls-'+kind+'-dialog').isVisible())await page.locator('#gls-'+kind+'-dialog [data-gls-close-transfer]').click();}
async function openTransfer(page,kind) {
  await closeTransfer(page,kind==='import'?'export':'import');
  if(!await page.locator('#gls-'+kind+'-dialog').isVisible())await page.locator('#gls-open-'+kind+'-btn').click();
}
async function upload(page,data) {await openTransfer(page,'import');await page.locator('#gls-import-file').setInputFiles({name:'glossary.csv',mimeType:'text/csv',buffer:Buffer.isBuffer(data)?data:Buffer.from(data)});}
async function download(page,format='csv') {
  await openTransfer(page,'export');
  await page.locator('#gls-export-format').selectOption(format);
  const wait=page.waitForEvent('download');await page.locator('#gls-export-btn').click();return fs.readFile(await (await wait).path(),'utf8');
}
const quote=value=>'"'+value.replaceAll('"','""')+'"';
const parsed=text=>Papa.parse(text,{delimiter:',',skipEmptyLines:true}).data;
const mutation=page=>page.waitForResponse(r=>r.request().method()==='PUT' && r.url().endsWith('/glossary'));
async function holdFileRead(page) {
  await page.evaluate(()=>{
    const original=File.prototype.arrayBuffer;
    window.glossaryOriginalArrayBuffer=original;window.glossaryFileReadStarted=false;
    File.prototype.arrayBuffer=function(){window.glossaryFileReadStarted=true;return new Promise((resolve,reject)=>{window.finishGlossaryFileRead=()=>original.call(this).then(resolve,reject);});};
  });
}
async function releaseFileRead(page) {await page.evaluate(async()=>{File.prototype.arrayBuffer=window.glossaryOriginalArrayBuffer;await window.finishGlossaryFileRead();});}

test('large glossary imports and exports all pages, preserving IDs, notes and literal multiline cells after reopening',async({page},info)=>{
  const fixture=await start(page),rows=Array.from({length:1000},(_,i)=>['Term '+i,'Translation '+i]);
  rows[999]=['Zażółć 😀; "quoted" <literal>','First line\nSecond, line'];
  const imported=mutation(page);await upload(page,'\ufeff'+rows.map(row=>row.map(quote).join(';')).join('\r\n'));
  expect((await imported).status()).toBe(200);await expect(page.locator('#glossary-list .gls-item')).toHaveCount(10);
  expect(await page.locator('#glossary-pagination button').count()).toBeLessThanOrEqual(7);
  await page.locator('#glossary-pagination button').last().click();
  await expect(page.locator('#glossary-list .gls-term')).toHaveText(rows[999][0]);await expect(page.locator('#glossary-list .gls-trans')).toHaveText(rows[999][1]);
  await expect(page.locator('#glossary-list literal')).toHaveCount(0);
  const afterImport=await state(page,fixture.id);expect(afterImport.terms).toHaveLength(1001);expect(afterImport.terms[0]).toEqual(existing);
  expect(afterImport.terms[1000]).toMatchObject({term:rows[999][0],translation:rows[999][1],notes:''});
  await page.locator('#glossary-pagination button').first().click();await page.locator('[data-edit-id="existing"]').click();
  await page.locator('#gls-trans').fill('Edited on first page');const edited=mutation(page);await page.locator('#gls-submit-btn').click();expect((await edited).status()).toBe(200);
  await expect(page.locator('#gls-submit-btn')).toBeEnabled();
  const exported=await download(page);expect(parsed(exported)).toEqual([['Existing','Edited on first page'],...rows]);
  const saved=await state(page,fixture.id);expect(saved.terms[0]).toEqual({...existing,translation:'Edited on first page'});
  expect(saved.terms.map(row=>row.id)).toEqual(afterImport.terms.map(row=>row.id));expect(JSON.parse(await download(page,'json')).terms).toEqual(saved.terms);
  for(const theme of ['light','dark']) {
    await page.setViewportSize({width:320,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    expect(await page.locator('#glossary-modal').evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('glossary-'+theme+'-320.png'),animations:'disabled'});
  }
  await editor(page,fixture.folder);await expect(page.locator('#glossary-list .gls-item')).toHaveCount(10);await page.locator('#glossary-pagination button').last().click();
  await expect(page.locator('#glossary-list .gls-trans')).toHaveText(rows[999][1]);expect(await download(page)).toBe(exported);
  const removed=mutation(page);await page.locator('#glossary-list [data-delete-id]').last().click();expect((await removed).status()).toBe(200);
  await expect(page.locator('#glossary-list .gls-item')).toHaveCount(10);expect(parsed(await download(page))).toEqual([['Existing','Edited on first page'],...rows.slice(0,-1)]);
  await editor(page,fixture.folder);await page.locator('#glossary-pagination button').last().click();await expect(page.locator('#glossary-list .gls-item')).toHaveCount(10);
  await expect(page.locator('#glossary-list .gls-term').last()).toHaveText(rows[998][0]);expect((await state(page,fixture.id)).terms).toHaveLength(1000);
});

test('invalid files never partially append or save, and the same file can be selected again',async({page})=>{
  const fixture=await start(page),baseline=await state(page,fixture.id);
  const cases=[['Valid,ok\nBroken',/Invalid CSV/i],['Valid,ok\nToo,many,columns',/Invalid CSV/i],['Valid,ok\n"Broken,x',/Invalid CSV/i],['New,a\nNew,b',/Duplicate/i],['Existing,overwrite',/Duplicate/i],[',missing term',/cannot be empty/i],['',/empty/i],[Buffer.from([0xff]),/UTF-8/i],[Buffer.alloc(4*1024*1024+1,65),/Limit/i],['a,'+'b'.repeat(100001),/Limit/i],[Array.from({length:10001},(_,i)=>`Term ${i},x`).join('\n'),/Limit/i],['a,b;c',/Ambiguous/i]];
  const writes=[];page.on('request',request=>{if(request.method()==='PUT'&&request.url().endsWith('/glossary'))writes.push(request.postDataJSON());});
  for(const [data,message] of cases) {
    await upload(page,data);await expect(page.locator('#ed-toast')).toContainText(message);await expect(page.locator('#gls-submit-btn')).toBeEnabled();await expect(page.locator('#gls-import-btn')).toBeEnabled();
    await expect(page.locator('#glossary-list .gls-term')).toHaveText('Existing');expect(await state(page,fixture.id)).toEqual(baseline);
  }
  expect(writes).toHaveLength(0);
  const imported=mutation(page);await upload(page,'New,valid');expect((await imported).status()).toBe(200);await expect(page.locator('#glossary-list .gls-item')).toHaveCount(2);await expect(page.locator('#gls-import-btn')).toBeEnabled();
  const saved=await state(page,fixture.id);expect(saved.terms[0]).toEqual(existing);
  await upload(page,'New,valid');await expect(page.locator('#ed-toast')).toContainText(/Duplicate/i);expect(await state(page,fixture.id)).toEqual(saved);expect(writes).toHaveLength(1);
});

test('a pending file read blocks edits and cannot enter a reopened or another project view',async({page,context})=>{
  const fixture=await start(page),baseline=await state(page,fixture.id),writes=[];
  page.on('request',request=>{if(request.method()==='PUT'&&request.url().endsWith('/glossary'))writes.push(request.postDataJSON());});
  await holdFileRead(page);await upload(page,'Late,translation');await expect.poll(()=>page.evaluate(()=>window.glossaryFileReadStarted)).toBe(true);
  await expect(page.locator('#gls-submit-btn')).toBeDisabled();await expect(page.locator('#gls-term')).toBeDisabled();await expect(page.locator('#gls-import-btn')).toBeDisabled();
  await page.evaluate(()=>ScriptNekoEditor.actions.submitGlossaryTerm());expect(await state(page,fixture.id)).toEqual(baseline);
  await closeTransfer(page,'import');await projectTab(page,'editor');await projectTab(page,'glossary');await expect(page.locator('#gls-import-btn')).toBeEnabled();await releaseFileRead(page);
  await expect(page.locator('#glossary-list .gls-term')).toHaveText('Existing');expect(await state(page,fixture.id)).toEqual(baseline);expect(writes).toHaveLength(0);
  await holdFileRead(page);await upload(page,'Wrong project,late');await expect.poll(()=>page.evaluate(()=>window.glossaryFileReadStarted)).toBe(true);
  const other=await page.evaluate(()=>scriptNekoApi.request('/__fixture_hook',{json:{}}));
  // Keep the suspended document alive so its delayed File promise resolves
  // while a different real project is open in the same browser session.
  await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
  const otherPage=await context.newPage();await otherPage.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  try {
    const otherId=await editor(otherPage,other.folder),otherBaseline=await state(otherPage,otherId);await releaseFileRead(page);
    expect(await state(otherPage,otherId)).toEqual(otherBaseline);expect(await state(otherPage,fixture.id)).toEqual(baseline);expect(writes).toHaveLength(0);
    await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));await expect(page.locator('#gls-import-btn')).toBeEnabled();await expect(page.locator('#glossary-list .gls-term')).toHaveText('Existing');
    await page.evaluate(()=>{File.prototype.arrayBuffer=()=>Promise.reject(new Error('Synthetic disk failure'));});
    await upload(page,'Failed,read');await expect(page.locator('#ed-toast')).toContainText('Synthetic disk failure');await expect(page.locator('#gls-submit-btn')).toBeEnabled();await expect(page.locator('#gls-import-btn')).toBeEnabled();
    expect(await state(page,fixture.id)).toEqual(baseline);expect(writes).toHaveLength(0);
  } finally {await otherPage.close();await page.evaluate(()=>{File.prototype.arrayBuffer=window.glossaryOriginalArrayBuffer;});}
});

test('a conflict retains the complete import for export and exact retry until a successful explicit reload',async({page})=>{
  const fixture=await start(page),before=await state(page,fixture.id);await holdFileRead(page);await upload(page,'Imported,unsaved');await expect.poll(()=>page.evaluate(()=>window.glossaryFileReadStarted)).toBe(true);
  const remote={...existing,notes:'New note from another editor'};
  const saved=await page.evaluate(({id,revision,terms})=>scriptNekoApi.result('/api/v1/projects/'+id+'/glossary',{method:'PUT',json:{revision,terms}}),{id:fixture.id,revision:before.revision,terms:[remote]});expect(saved.success).toBe(true);
  const writes=[];page.on('request',request=>{if(request.method()==='PUT'&&request.url().endsWith('/glossary'))writes.push(request.postDataJSON());});
  const rejected=mutation(page);await releaseFileRead(page);expect((await rejected).status()).toBe(409);
  await expect(page.locator('#gls-transfer-status')).toContainText('The glossary changed');await expect(page.locator('#gls-retry-save-btn')).toBeVisible();await expect(page.locator('#gls-import-reload-btn')).toBeVisible();
  await expect(page.locator('#gls-submit-btn')).toBeDisabled();await expect(page.locator('#gls-import-btn')).toBeDisabled();
  const current=await state(page,fixture.id);expect(current.terms).toEqual([remote]);
  const draft=JSON.parse(await download(page,'json')).terms;expect(draft[0]).toEqual(existing);expect(draft[1]).toMatchObject({term:'Imported',translation:'unsaved',notes:''});
  expect(parsed(await download(page))).toEqual([['Existing','Saved'],['Imported','unsaved']]);await expect(page.locator('#gls-transfer-status')).toContainText('The glossary changed');
  const retry=mutation(page);await page.locator('#gls-retry-save-btn').click();expect((await retry).status()).toBe(409);
  expect(writes).toHaveLength(2);expect(writes[1]).toEqual(writes[0]);expect(writes[0]).toEqual({revision:before.revision,terms:draft});expect(await state(page,fixture.id)).toEqual(current);
  // Failed reloads leave the only recoverable imported payload intact.
  await page.route('**/api/v1/projects/*/glossary',route=>route.request().method()==='GET'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic reload failure'})}):route.continue());
  await page.locator('#gls-import-reload-btn').click();await expect(page.locator('#ed-toast')).toContainText('Could not reload');expect(JSON.parse(await download(page,'json')).terms).toEqual(draft);await expect(page.locator('#gls-retry-save-btn')).toBeVisible();
  await page.unroute('**/api/v1/projects/*/glossary');
  const loaded=page.waitForResponse(r=>r.request().method()==='GET'&&r.url().endsWith('/glossary'));await page.locator('#gls-import-reload-btn').click();expect((await loaded).status()).toBe(200);
  await expect(page.locator('#gls-import-reload-btn')).toBeHidden();await expect(page.locator('#gls-retry-save-btn')).toBeHidden();await expect(page.locator('#gls-submit-btn')).toBeEnabled();await expect(page.locator('#gls-import-btn')).toBeEnabled();
  expect(parsed(await download(page))).toEqual([['Existing','Saved']]);expect(JSON.parse(await download(page,'json')).terms).toEqual([remote]);expect(await state(page,fixture.id)).toEqual(current);expect(writes).toHaveLength(2);
});
