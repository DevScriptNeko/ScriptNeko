/* Canonical character portraits: isolated fixtures, revision checks and durable retries. */
'use strict';
const {test,expect,projectTab,projectCharactersSection}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20259';
const speaker='Bob\'s "<literal>"';
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=','base64');
async function start(page,width=390){
 await page.setViewportSize({width,height:900});await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
 await page.evaluate(()=>scriptNekoApi.request('/__fixture_avatars',{method:'POST',json:{}}));await page.goto(origin+'/editor/AvatarFixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 await page.evaluate(async()=>{
  const id=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID,base='/api/v1/projects/'+id;
  const config=await scriptNekoApi.request(base+'/configuration'),inventory=await scriptNekoApi.request(base+'/speakers');
  const characters=inventory.speakers.map(value=>({id:config.characters.find(character=>character.speakers.includes(value.speaker))?.id || crypto.randomUUID().replaceAll('-',''),name:value.speaker,gender:'N',desc:'',aliases:[],speakers:[value.speaker],external_refs:[]}));
  await scriptNekoApi.request(base+'/configuration',{method:'PATCH',json:{revision:config.revision,characters}});
 });
}
async function open(page){
 await openCharactersOnly(page);
 await page.locator('#v3-config-character-list [data-character-choice]').filter({has:page.getByText(speaker,{exact:true})}).click();
 await expect(page.locator('.avatar-row')).toHaveCount(3);await expect(row(page)).toBeVisible();
 // The portrait loads lazily. Selecting a character can leave its row below the mobile viewport.
 // Reopening refreshes the list. Resolve and scroll the current row in one browser turn.
 await row(page).evaluate(node=>node.scrollIntoView({block:'nearest'}));
 await expect(row(page)).toBeInViewport();
}
const row=page=>page.locator('.avatar-row').filter({has:page.getByText(speaker,{exact:true})});
const upload=page=>row(page).locator('input').setInputFiles({name:'portrait.png',mimeType:'image/png',buffer:png});
const path='**/api/v1/projects/*/characters/*/portrait';

test('quoted character portrait updates the mapped speaker without losing an unsaved dialogue',async({page})=>{
 await start(page);await page.locator('#tgt-ta').fill('My unsaved translation');await open(page);await upload(page);
 await expect(row(page).locator('label')).toContainText('Replace');await expect(row(page).locator('img')).toHaveJSProperty('naturalWidth',1);
 expect(await row(page).locator('img').getAttribute('src')).toMatch(/\/characters\/[a-f0-9]{32}\/portrait\/thumbnail\?revision=[a-f0-9]{64}$/);
 await expect(row(page).locator('literal')).toHaveCount(0);await projectTab(page,'editor');await expect(page.locator('#tgt-ta')).toHaveValue('My unsaved translation');
});
test('portrait list failure retries and malformed canonical identities never render',async({page})=>{
 await start(page);await page.route('**/api/v1/projects/*/characters',route=>route.fulfill({status:503,json:{success:false,error:'Synthetic character failure'}}),{times:1});await openCharactersOnly(page);
 await expect(page.locator('#avatar-list')).toContainText('Synthetic character failure');await page.locator('#avatar-list button').click();await expect(page.locator('.avatar-row')).toHaveCount(3);
 await projectTab(page,'editor');await page.route('**/api/v1/projects/*/characters',route=>route.fulfill({json:{success:true,characters:[{id:'folder-alias',name:'Bob',portrait:null}]}}),{times:1});await openCharactersOnly(page);
 await expect(page.locator('.avatar-row')).toHaveCount(0);await page.locator('#avatar-list button').click();await expect(page.locator('.avatar-row')).toHaveCount(3);
});
async function openCharactersOnly(page){
 await projectCharactersSection(page,'list');
 const details=page.locator('.sn-characters-portrait-tools');if(!await details.evaluate(node=>node.open))await details.locator(':scope > summary').click();
}
test('pending portrait upload stays disabled after reopening and duplicate events do not repeat the write',async({page})=>{
 await start(page);await open(page);let held=false,release,writes=0;
 await page.route(path,async route=>{if(route.request().method()!=='PUT')return route.continue();writes++;held=true;await new Promise(resolve=>release=resolve);return route.continue();});
 try{await upload(page);await expect.poll(()=>held).toBe(true);await row(page).locator('input').dispatchEvent('change');await expect(row(page).locator('input')).toBeDisabled();
  await projectTab(page,'editor');await page.locator('#tgt-ta').fill('Other draft');await open(page);await expect(row(page).locator('input')).toBeDisabled();release();
  await expect(row(page).locator('input')).toBeEnabled();await expect(row(page).locator('img')).toHaveJSProperty('naturalWidth',1);expect(writes).toBe(1);await projectTab(page,'editor');await expect(page.locator('#tgt-ta')).toHaveValue('Other draft');
 }finally{release?.();await page.unroute(path);}
});
test('lost portrait acknowledgement retains the file and retries the same revision and operation',async({page})=>{
 await start(page);await open(page);let command,attempts=0;
 await page.route(path,async route=>{if(route.request().method()!=='PUT')return route.continue();attempts++;const body=route.request().postDataBuffer();
  const text=body.toString('latin1'),operation=/name="operation_id"\r\n\r\n([^\r]+)/.exec(text)[1],revision=/name="revision"\r\n\r\n([^\r]+)/.exec(text)[1];
  if(attempts===1){command={operation,revision};await route.fetch();return route.abort();}
  expect({operation,revision}).toEqual(command);return route.continue();
 });
 await upload(page);await expect(row(page).locator('input')).toBeDisabled();await expect(row(page).getByRole('button',{name:'Retry',exact:true})).toBeVisible();
 await row(page).getByRole('button',{name:'Retry',exact:true}).click();await expect(row(page).locator('input')).toBeEnabled();await expect(row(page).locator('img')).toHaveJSProperty('naturalWidth',1);expect(attempts).toBe(2);
});
test('invalid image preserves the current portrait and configuration context',async({page})=>{
 await start(page);await open(page);
 const accepted=page.waitForResponse(response=>response.request().method()==='PUT'&&new URL(response.url()).pathname.endsWith('/portrait'));
 await upload(page);expect((await accepted).status()).toBe(200);await expect(row(page).locator('input')).toBeEnabled();
 await expect(row(page).locator('img')).toHaveJSProperty('naturalWidth',1);const previous=await row(page).locator('img').getAttribute('src');
 await page.locator('#v3-config-characters [data-character="desc"]').first().fill('Keep my character draft');
 const rejected=page.waitForResponse(response=>response.request().method()==='PUT'&&response.url().includes('/portrait'));
 await row(page).locator('input').setInputFiles({name:'broken.png',mimeType:'image/png',buffer:Buffer.from('broken image')});expect((await rejected).status()).toBe(400);
 await expect(row(page).locator('input')).toBeEnabled();await expect(row(page).locator('img')).toHaveAttribute('src',previous);await expect(page.locator('#v3-config-characters [data-character="desc"]').first()).toHaveValue('Keep my character draft');
});
for(const width of [390,1280])test('portrait picker keyboard cancellation and accessible replacement at '+width+'px',async({page})=>{
 // Keep interception active across both keyboard gestures and cancellation.
 const pickers=[];
 page.on('filechooser',picker=>pickers.push(picker));
 await start(page,width);await open(page);
 const control=row(page).locator('label'),input=row(page).locator('input');
 const character=await row(page).getAttribute('data-character-id');
 expect(character).toMatch(/^[a-f0-9]{32}$/);
 const uploads=[];
 page.on('response',response=>{
  if(response.request().method()==='PUT'&&new URL(response.url()).pathname.endsWith('/characters/'+character+'/portrait'))uploads.push(response.status());
 });
 await expect(input).toBeEnabled();await control.focus();await expect(control).toBeFocused();
 await page.keyboard.press('Enter');
 await expect.poll(()=>pickers.length).toBe(1);
 await pickers[0].setFiles([]);await expect(control).toBeFocused();
 expect(uploads).toEqual([]);
 await page.keyboard.press('Space');
 await expect.poll(()=>pickers.length).toBe(2);
 await pickers[1].setFiles({name:'keyboard.png',mimeType:'image/png',buffer:png});
 // Earlier cases may already have the same portrait and accessible name.
 await expect.poll(()=>uploads).toEqual([200]);await expect(input).toBeEnabled();
 await expect(row(page).locator('img')).toHaveJSProperty('naturalWidth',1);await expect(control).toHaveAccessibleName('Replace: '+speaker);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
});
