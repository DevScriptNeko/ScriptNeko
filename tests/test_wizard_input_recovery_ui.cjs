'use strict';
// Real ordinary import commands on an isolated application. Native profile
// facts are inert browser fixtures; no game or executable is opened or run.
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
const {createHash,randomUUID}=require('node:crypto');
const fs=require('node:fs/promises'),path=require('node:path');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
const loose=[{name:'dialogue.json',mimeType:'application/json',buffer:Buffer.from('{"entries":[{"id":"one","text":"Hello"}]}')},
 {name:'interface.csv',mimeType:'text/csv',buffer:Buffer.from('id,source\none,Hello\n')}];
const profile={profile_id:'fixture:recovery',version:'1.0.0',name:'Synthetic matched native',engine:'Inert fixture',edition:'Recovery test',
 sources:[{name:'scene.int',sha256:createHash('sha256').update('scene').digest('hex')}],availability:{read:true,write:true}};

async function start(page,name){
 const errors=[],nativeCommands=[];page.on('pageerror',error=>errors.push(error.message));
 page.on('request',request=>{if(['POST','PUT','PATCH','DELETE'].includes(request.method()) && /\/game-assets\/imports(?:\/|$)/.test(new URL(request.url()).pathname))nativeCommands.push(new URL(request.url()).pathname);});
 await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
 await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:[profile]}}));
 await handleDialogs(page,dialog=>dialog.accept());
 await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
 await page.locator('.btn-new-project').first().click();await page.locator('#np-name').fill(name);
 await enterWizardFiles(page);
 await expect.poll(()=>page.evaluate(()=>ScriptNekoGameAssets.load().then(items=>items.length))).toBe(1);
 return {errors,nativeCommands};
}
async function chooseOriginal(page,kind){
 if(kind==='zip')await page.locator('#np-import-files').setInputFiles({name:'dialogue.zip',mimeType:'application/zip',buffer:zip});
 else await page.locator('#np-import-files').setInputFiles(loose);
 await expect.poll(()=>page.evaluate(()=>wizardInputBusy)).toBe(false);
 await expect(page.locator('#np-btn-next')).toBeEnabled();
}
function uploadId(request){
 const body=request.postDataBuffer()?.toString('latin1') || '';
 const match=/name="upload_id"\r\n\r\n([a-f0-9]{32})\r\n/.exec(body);
 expect(match,'canonical upload_id in multipart command').not.toBeNull();return match[1];
}

for(const kind of ['zip','files'])test('lost ordinary '+kind+' acknowledgement cannot switch to a detected native import',async({page},info)=>{
 const name='Recovery-'+kind+'-'+randomUUID(),{errors,nativeCommands}=await start(page,name);
 const uploads=[],receipts=[];let accepted;
 const firstAccepted=new Promise(resolve=>accepted=resolve);
 await page.route('**/api/v1/projects/imports',async route=>{
  uploads.push(uploadId(route.request()));const response=await route.fetch();
  expect(response.status()).toBe(uploads.length===1?201:200);const receipt=await response.json();receipts.push(receipt);
  if(uploads.length===1){accepted(receipt);await route.abort('failed');}
  else await route.fulfill({response});
 });
 await chooseOriginal(page,kind);await page.locator('#np-btn-next').click();
 const original=await firstAccepted;
 await expect(page.locator('#np-btn-next')).toBeEnabled();await expect(page.locator('#np-step-10')).toBeVisible();
 const intent=await page.evaluate(()=>structuredClone(wizardUploadIntent));expect(intent?.sha256).toMatch(/^[a-f0-9]{64}$/);
 expect(await page.evaluate(()=>wizardProjectId)).toBe('');expect(uploads).toHaveLength(1);

 // The server accepted this import, but the browser has only its operation ID.
 // Closing must show one resumable draft, not a second card for the same import.
 await page.locator('#new-project-wizard > .sn-project-wizard > .modal-header .modal-close').click();
 await page.evaluate(()=>fetchStatusSnapshot());
 const draftCard=page.locator('.draft-section').filter({has:page.locator('.project-name').filter({hasText:name})});
 await expect(draftCard).toHaveCount(1);
 await draftCard.locator('[data-project-action="resume-draft"]').click();
 await expect(page.locator('#np-step-10')).toBeVisible();
 expect(await page.evaluate(()=>wizardUploadIntent)).toEqual(intent);

 // This folder would confirm the available native profile if it were a new
 // project choice. During an uncertain ordinary command it is merely another
 // loose selection, whose different digest must never replace that command.
 const folder=info.outputPath('MatchedNativeGame');await fs.mkdir(folder,{recursive:true});
 await fs.writeFile(path.join(folder,'scene.int'),'scene');
 await fs.writeFile(path.join(folder,'dialogue.json'),'{"entries":[{"id":"different","text":"Different source"}]}');
 await page.locator('#np-import-directory').setInputFiles(folder);
 await expect.poll(()=>page.evaluate(()=>wizardInputBusy)).toBe(false);
 await expect(page.locator('#np-game-enabled')).not.toBeChecked();
 await expect(page.locator('#np-game-enabled')).toBeDisabled();
 expect(await page.evaluate(()=>wizardInputSelection.files.map(item=>item.path))).toEqual(['dialogue.json']);
 await page.locator('#np-btn-next').click();await expect(page.locator('#np-btn-next')).toBeEnabled();
 expect(await page.evaluate(()=>wizardUploadIntent)).toEqual(intent);expect(uploads).toHaveLength(1);expect(nativeCommands).toEqual([]);

 await chooseOriginal(page,kind);
 const retry=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/projects/imports' && response.request().method()==='POST');
 await page.locator('#np-btn-next').click();expect((await retry).status()).toBe(200);
 await expect(page.locator('#np-step-2')).toBeVisible();
 expect(uploads).toEqual([uploads[0],uploads[0]]);expect(receipts.map(receipt=>receipt.project.id)).toEqual([original.project.id,original.project.id]);
 expect(await page.evaluate(()=>wizardProjectId)).toBe(original.project.id);expect(nativeCommands).toEqual([]);
 const projects=await page.evaluate(async name=>(await scriptNekoApi.request('/api/v1/projects?limit=100')).items.filter(project=>project.name===name),name);
 expect(projects).toHaveLength(1);expect(projects[0].id).toBe(original.project.id);expect(errors).toEqual([]);
 await fs.writeFile(info.outputPath('recovery-proof.json'),JSON.stringify({kind,upload_ids:uploads,project_id:original.project.id,native_commands:nativeCommands,projects:projects.length},null,2));
});

test('a ready graphics-only frontend fact permits saving a glossary with no dialogue recipes',async({page})=>{
 const {errors,nativeCommands}=await start(page,'Graphics-only-guard-'+randomUUID());
 await chooseOriginal(page,'zip');await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-2')).toBeVisible();
 expect(await page.evaluate(()=>getSelectedTemplateNames('np-template'))).toEqual([]);
 // Scope: exercise the root navigation/save guard using a stubbed ready
 // graphics-only fact and its configuration receipt. This is not a native
 // workspace or a native host proof. A normal imported project cannot receive
 // empty dialogue recipes, so do not pretend it is native at the HTTP service.
 const projectId=await page.evaluate(()=>wizardProjectId);
 const configuration=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),projectId);
 let command=null;
 await page.route('**/api/v1/projects/'+projectId+'/configuration',async route=>{
  if(route.request().method()!=='PATCH')return route.continue();
  command=route.request().postDataJSON();
  return route.fulfill({json:{...configuration,...command,revision:'c'.repeat(64)}});
 });
 await page.evaluate(()=>{
  const original=window.ScriptNekoGameAssets;
  window.ScriptNekoGameAssets=Object.freeze({...original,isGraphicsOnly:()=>true});
  updateWizardUI();
 });
 await expect(page.locator('#np-step-8')).toBeVisible();await page.locator('#np-glossary-add').click();
 const term=page.locator('#np-glossary-entries [data-wizard-entry="0"]');
 await term.locator('[data-wizard-field="term"]').fill('Menu');await term.locator('[data-wizard-field="trans"]').fill('Localized menu');
 const patch=page.waitForResponse(response=>/\/api\/v1\/projects\/[^/]+\/configuration$/.test(new URL(response.url()).pathname) && response.request().method()==='PATCH');
 await page.locator('#np-btn-next').click();const saved=await patch;expect(saved.status()).toBe(200);
 const receipt=await saved.json();expect(receipt.templates).toEqual([]);expect(receipt.glossary).toEqual([{term:'Menu',trans:'Localized menu'}]);
 expect(command).toEqual(expect.objectContaining({templates:[],glossary:[{term:'Menu',trans:'Localized menu'}]}));
 await expect(page.locator('#np-step-4')).toBeVisible();
 expect(await page.evaluate(()=>wizardContextDirty())).toBe(false);expect(nativeCommands).toEqual([]);expect(errors).toEqual([]);
});
