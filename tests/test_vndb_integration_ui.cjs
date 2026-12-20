/* Real V3 HTTP/SDK/browser flow; the fixture prohibits any uncached VNDB requests. */
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
'use strict';
const {test,expect}=require('@playwright/test');
const fs=require('node:fs'),path=require('node:path');
const {projectTab,projectCharactersSection}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_VNDB_ORIGIN || 'http://127.0.0.1:20258';
async function wizardScreenshot(page,name){
 const directory=path.resolve(__dirname,'../.artifacts/vndb-wizard');fs.mkdirSync(directory,{recursive:true});
 await page.screenshot({path:path.join(directory,name+'.png'),fullPage:true});
}
async function dashboard(page,width){
 const errors=[],external=[];page.on('pageerror',error=>errors.push(error.message));
 await page.setViewportSize({width,height:950});await page.route('**/*',route=>{const url=new URL(route.request().url());if(url.hostname!=='127.0.0.1'){external.push(url.href);return route.abort();}return route.continue();});
 await page.goto(origin+'/__fixture_login');await page.evaluate(()=>I18N.setLang('pl'));
 const plugins=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/plugins'));
 if(!plugins.plugins.find(value=>value.id==='vndb').enabled){
  await page.evaluate(()=>openPluginSettings());await page.locator('[data-plugin-configure="vndb"]').click();
  const form=page.locator('form[data-plugin-id="vndb"]');await form.locator('input[type="checkbox"]').check();await form.locator('button[type="submit"]').click();await expect(form).toContainText('Zapisano');await page.goto(origin+'/');
 }
 return {errors,external};
}
async function begin(page,width){
 const {errors,external}=await dashboard(page,width);
 const project=await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_case',{method:'POST',json:{}}));
 await page.goto(origin+'/editor/'+encodeURIComponent(project.folder)+'/?project_id='+project.project_id);
 await expect(page.locator('[data-plugin-id="vndb"] .vndb-panel')).toBeAttached();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
 await projectCharactersSection(page,'list');await expect(page.locator('#v3-config-context-fields')).toHaveJSProperty('disabled',false);
 await projectCharactersSection(page,'plugin-vndb');
 return {project,errors,external};
}
for(const width of [1440,390])test('cached VNDB import updates canonical characters, portraits and shared story context at '+width+'px',async({page},info)=>{
 const {project,errors,external}=await begin(page,width);const panel=page.locator('.vndb-panel');
 const companionTab=page.locator('#v3-characters-tab-plugin-vndb');
 if(width===1440)await expect(companionTab).toHaveAccessibleName('VNDB Companion');
 else await expect(page.locator('#v3-characters-section-select option:checked')).toHaveText('VNDB Companion');
 await expect(companionTab).toHaveAttribute('aria-selected','true');
 await expect(page.locator('#v3-characters-list')).toBeHidden();await expect(page.locator('#v3-characters-mapping-pane')).toBeHidden();await expect(page.locator('#v3-characters-story')).toBeHidden();
 await expect(panel.locator('..')).toHaveAttribute('role','tabpanel');
 let lookups=0;page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/lookup'))lookups++;});
 await panel.getByLabel('ID lub adres VNDB').fill('v1');await panel.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await expect(panel.getByRole('heading',{name:'Synthetic VN'})).toBeVisible();
 await expect(panel).toContainText('Wczytano z cache');await expect(panel.locator('.vndb-game-image img')).toHaveCount(1);
 await projectCharactersSection(page,'list');await expect(panel).toBeHidden();await expect(page.locator('#v3-characters-list')).toBeVisible();
 await projectCharactersSection(page,'plugin-vndb');await expect(panel).toBeVisible();await expect(panel.getByLabel('ID lub adres VNDB')).toHaveValue('v1');await expect(panel.getByRole('heading',{name:'Synthetic VN'})).toBeVisible();expect(lookups).toBe(1);
 const first=panel.locator('.vndb-character').first();await first.locator('summary').click();
 await expect(first.getByLabel('Forma gramatyczna tłumaczenia')).toHaveValue('F');await expect(first.getByLabel('Alice',{exact:true})).toBeChecked();
 await panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();await expect(panel.getByRole('heading',{name:'Podgląd importu',exact:true})).toBeVisible();
 await page.screenshot({path:info.outputPath('vndb-preview-'+width+'-light.png'),fullPage:true});
 if(width===1440){await page.evaluate(()=>document.documentElement.setAttribute('data-theme','dark'));await page.screenshot({path:info.outputPath('vndb-preview-desktop-dark.png'),fullPage:true});await page.evaluate(()=>document.documentElement.setAttribute('data-theme','light'));}
 await panel.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true}).click();await expect(panel).toContainText('Import ukończony.');
 await projectCharactersSection(page,'story');await expect(page.locator('#v3-config-story-context')).toHaveValue('An approved setting.');
 await projectCharactersSection(page,'list');await expect(page.locator('#v3-config-characters [data-character="name"]').first()).toHaveValue('Alice');
 await expect(page.locator('#v3-config-characters [data-character="speakers"]').first()).toHaveValue('Alice');await expect(page.locator('#v3-config-characters [data-character="gender"]').first()).toHaveValue('F');
 const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),project.project_id);
 expect(saved.characters.map(value=>[value.name,value.gender,value.desc,value.aliases])).toEqual([
  ['Alice','F','Quiet speaker.',['Arisu','アリス']],['Bob','M','A curious researcher.',['Bobby']]
 ]);expect(saved.story_context).toBe('An approved setting.');
 await expect(page.locator('#avatar-list .avatar-row img').first()).toHaveJSProperty('naturalWidth',3);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);expect(errors).toEqual([]);expect(external).toEqual([]);
 const network=await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_network'));expect(network).toEqual({seed_calls:4,forbidden:[]});
 await page.screenshot({path:info.outputPath('vndb-'+width+'.png'),fullPage:true});
});
test('saved configuration draft is preserved and blocks the plugin import',async({page})=>{
 const {errors}=await begin(page,390);await projectCharactersSection(page,'story');await page.locator('#v3-config-story-context').fill('Keep my unsaved notes');await projectCharactersSection(page,'plugin-vndb');const panel=page.locator('.vndb-panel');
 await panel.getByLabel('ID lub adres VNDB').fill('v1');await panel.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await expect(panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true})).toBeDisabled();await expect(page.locator('#v3-config-story-context')).toHaveValue('Keep my unsaved notes');expect(errors).toEqual([]);
});


test('overlong character mapping text survives reload and blocks importing over the draft',async({page})=>{
 await begin(page,390);await projectCharactersSection(page,'list');await page.locator('#v3-config-character-add').click();const character=page.locator('#v3-config-characters .v3-character-row').last();await character.locator('[data-character="name"]').fill('Local Alice');await character.locator('[data-character="aliases"]').fill('x'.repeat(513));await character.locator('[data-character="speakers"]').fill('speaker'.repeat(74));
 await projectCharactersSection(page,'plugin-vndb');
 const panel=page.locator('.vndb-panel');await panel.getByLabel('ID lub adres VNDB').fill('v1');await panel.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await expect(panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true})).toBeDisabled();
 await page.reload();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');await projectCharactersSection(page,'list');await expect(page.locator('#v3-config-characters [data-character="aliases"]')).toHaveValue('x'.repeat(513));await expect(page.locator('#v3-config-characters [data-character="speakers"]')).toHaveValue('speaker'.repeat(74));
});

async function configureCharacters(page,projectId,changes){
 return page.evaluate(async({projectId,changes})=>{
  const path='/api/v1/projects/'+projectId+'/configuration',current=await scriptNekoApi.request(path);
  const values=Object.fromEntries(['templates','engine','source_locale','target_locale','prompt_mode','prompt','story_context','characters'].map(key=>[key,current[key]]));
  return scriptNekoApi.request(path,{method:'PATCH',json:{revision:current.revision,...values,...changes}});
 },{projectId,changes});
}
async function findExisting(panel){
 await panel.getByLabel('ID lub adres VNDB').fill('v1');await panel.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();
 await expect(panel.getByRole('heading',{name:'Synthetic VN',exact:true})).toBeVisible();
 await expect(panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true})).toBeEnabled();
}
async function applyExisting(panel){
 await panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();
 await expect(panel.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true})).toBeEnabled();
 await panel.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true}).click();await expect(panel).toContainText('Import ukończony.');
}

test('reimport fills metadata omitted by an earlier import without creating duplicate characters',async({page})=>{
 const {project,errors,external}=await begin(page,1440);
 const original=[{id:'1'.repeat(32),name:'Alice',gender:'N',desc:'',aliases:[],speakers:['Alice'],external_refs:[{namespace:'vndb',id:'c1'}]},
  {id:'2'.repeat(32),name:'Bob',gender:'N',desc:'',aliases:[],speakers:[],external_refs:[{namespace:'vndb',id:'c2'}]}];
 await configureCharacters(page,project.project_id,{characters:original});await page.reload();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
 await projectCharactersSection(page,'plugin-vndb');const panel=page.locator('.vndb-panel');await findExisting(panel);await applyExisting(panel);
 const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),project.project_id);
 expect(saved.characters.map(value=>[value.id,value.gender,value.desc,value.aliases])).toEqual([
  ['1'.repeat(32),'F','Quiet speaker.',['Arisu','アリス']],['2'.repeat(32),'M','A curious researcher.',['Bobby']]
 ]);expect(saved.characters.map(value=>value.speakers)).toEqual([['Alice'],[]]);expect(saved.story_context).toBe('An approved setting.');
 expect(errors).toEqual([]);expect(external).toEqual([]);expect(await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_network'))).toEqual({seed_calls:4,forbidden:[]});
});

test('reimport proposes source metadata and preserves local edits as explicit review conflicts',async({page})=>{
 const {project,errors,external}=await begin(page,1440),commands=[];
 page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/preview'))commands.push(request.postDataJSON().payload);});
 const panel=page.locator('.vndb-panel');await findExisting(panel);await applyExisting(panel);
 const imported=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),project.project_id);
 const characters=imported.characters.map(value=>value.name==='Alice'?{...value,name:'Local Alice',gender:'M',desc:'My reviewed character description',aliases:[...value.aliases,'Local alias']}:value);
 const local=await configureCharacters(page,project.project_id,{characters,story_context:'My reviewed story context'});
 await page.reload();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');await projectCharactersSection(page,'plugin-vndb');await findExisting(panel);
 const response=page.waitForResponse(result=>result.url().endsWith('/plugins/vndb/actions/preview') && result.request().method()==='POST');
 await panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();const reviewed=(await (await response).json()).result;
 expect(reviewed.conflicts.map(value=>value.field).sort()).toEqual(['name','gender','desc','aliases'].map(field=>'character:'+characters[0].id+':'+field).concat('story_context').sort());
 expect(reviewed.characters).toEqual(characters);expect(reviewed.conflicts.find(value=>value.field==='story_context')).toMatchObject({current:local.story_context,incoming:'An approved setting.'});
 expect(commands.at(-1).characters[0]).toMatchObject({name:'Alice',gender:'F',desc:'Quiet speaker.',aliases:['Arisu','アリス']});
 await expect(panel.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true})).toBeDisabled();
 const after=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),project.project_id);
 expect(after.characters).toEqual(characters);expect(after.story_context).toBe(local.story_context);expect(after.revision).toBe(local.revision);
 expect(errors).toEqual([]);expect(external).toEqual([]);expect(await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_network'))).toEqual({seed_calls:4,forbidden:[]});
});

test('lookup policy changes preserve explicitly edited fields and unchecked character choices',async({page})=>{
 const {project,errors,external}=await begin(page,390),commands=[];
 page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/preview'))commands.push(request.postDataJSON().payload);});
 const panel=page.locator('.vndb-panel');await findExisting(panel);let first=panel.locator('.vndb-character').first();await first.locator('summary').click();
 await first.getByLabel('Forma gramatyczna tłumaczenia').selectOption('N');await first.getByLabel('Zatwierdzony kontekst',{exact:true}).fill('My explicit description');
 await first.getByLabel('Zatwierdzone warianty nazw, po jednym w wierszu',{exact:true}).fill('My explicit alias');const second=panel.locator('.vndb-character').nth(1);await second.locator('summary').click();await second.getByLabel('Importuj postać',{exact:true}).uncheck();
 await panel.locator('.vndb-policies > summary').click();await panel.getByLabel('Uwzględnij aliasy').uncheck();await expect(panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true})).toBeEnabled();
 await panel.getByLabel('Importuj kontekst fabuły').uncheck();await panel.getByLabel('Uwzględnij opisy').uncheck();await expect(panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true})).toBeEnabled();
 first=panel.locator('.vndb-character').first();await first.locator('summary').click();await expect(first.getByLabel('Forma gramatyczna tłumaczenia')).toHaveValue('N');
 await expect(first.getByLabel('Zatwierdzony kontekst',{exact:true})).toHaveValue('My explicit description');await expect(first.getByLabel('Zatwierdzone warianty nazw, po jednym w wierszu',{exact:true})).toHaveValue('My explicit alias');
 await applyExisting(panel);expect(commands.at(-1).include_story_context).toBe(false);expect(commands.at(-1).characters[1].selected).toBe(false);
 expect(commands.at(-1).characters[0]).toMatchObject({gender:'N',desc:'My explicit description',aliases:['My explicit alias']});
 expect(commands.at(-1).characters[0].selected_fields).toEqual(['name','speakers','gender','desc','aliases']);
 const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),project.project_id);
 expect(saved.characters).toHaveLength(1);expect(saved.characters[0]).toMatchObject({gender:'N',desc:'My explicit description',aliases:['My explicit alias']});expect(saved.story_context).toBe('');
 expect(errors).toEqual([]);expect(external).toEqual([]);expect(await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_network'))).toEqual({seed_calls:4,forbidden:[]});
});

test('description opt-out preserves already imported descriptions and story context',async({page})=>{
 const {project,errors,external}=await begin(page,390),commands=[];
 page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/preview'))commands.push(request.postDataJSON().payload);});
 const panel=page.locator('.vndb-panel');await findExisting(panel);await applyExisting(panel);
 const original=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),project.project_id);
 await findExisting(panel);await panel.locator('.vndb-policies > summary').click();await panel.getByLabel('Uwzględnij opisy').uncheck();
 await expect(panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true})).toBeEnabled();await expect(panel.getByLabel('Importuj kontekst fabuły')).toBeDisabled();
 const response=page.waitForResponse(result=>result.url().endsWith('/plugins/vndb/actions/preview') && result.request().method()==='POST');
 await panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();const reviewed=(await (await response).json()).result;
 expect(commands.at(-1).include_story_context).toBe(false);expect(commands.at(-1).characters.every(value=>!value.selected_fields.includes('desc'))).toBe(true);
 expect(reviewed.changes.some(value=>value.field==='story_context' || /:desc$/.test(value.field))).toBe(false);expect(reviewed.conflicts).toEqual([]);
 await panel.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true}).click();await expect(panel).toContainText('Import ukończony.');
 const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),project.project_id);
 expect(saved.characters).toEqual(original.characters);expect(saved.story_context).toBe(original.story_context);
 expect(errors).toEqual([]);expect(external).toEqual([]);expect(await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_network'))).toEqual({seed_calls:4,forbidden:[]});
});

test('lost import acknowledgement survives reload and retries the exact saved command',async({page})=>{
 const {project,external}=await begin(page,390);const panel=page.locator('.vndb-panel'),commands=[];
 let loseResponse=true;
 await page.route('**/plugins/vndb/actions/apply',async route=>{
  commands.push(route.request().postDataJSON().payload);
  if(loseResponse){loseResponse=false;const result=await route.fetch();expect(result.status()).toBe(200);await route.abort('failed');}else await route.continue();
 });
 await panel.getByLabel('ID lub adres VNDB').fill('v1');await panel.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();
 await panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();await panel.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true}).click();await expect(panel).toContainText('Wynik nie jest potwierdzony');
 await page.reload();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');await projectCharactersSection(page,'plugin-vndb');
 await expect(panel).toContainText('Odzyskano oczekujący import');await expect(panel.getByRole('button',{name:'Znajdź visual novel',exact:true})).toBeDisabled();
 await panel.getByRole('button',{name:'Ponów ten sam import',exact:true}).click();await expect(panel).toContainText('Import ukończony.');expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);
 expect(await page.evaluate(()=>Object.keys(sessionStorage).filter(key=>key.startsWith('scriptneko:plugin-command:')).map(key=>JSON.parse(sessionStorage.getItem(key)).records.intent))).toEqual([null]);
 expect((await page.evaluate(()=>scriptNekoApi.request('/api/v1/projects/'+new URL(location.href).searchParams.get('project_id')+'/configuration'))).characters).toHaveLength(2);
 expect(external).toEqual([]);expect(await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_network'))).toEqual({seed_calls:4,forbidden:[]});
});

test('blocked import journal storage prevents the apply request',async({page})=>{
 const {external}=await begin(page,1440);let applyRequests=0;page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/apply'))applyRequests++;});
 await page.evaluate(()=>{const original=Storage.prototype.setItem;Storage.prototype.setItem=function(key,value){if(key.startsWith('scriptneko:plugin-command:'))throw new DOMException('Storage blocked','SecurityError');return original.call(this,key,value);};});
 const panel=page.locator('.vndb-panel');await panel.getByLabel('ID lub adres VNDB').fill('v1');await panel.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await panel.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();await panel.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true}).click();
 await expect(panel).toContainText('Dziennik importu jest niedostępny');expect(applyRequests).toBe(0);expect(external).toEqual([]);
});

const wizardArchive=Buffer.from('UEsDBBQAAAAAAI9uSF1KlaRhfQAAAH0AAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6IFt7ImlkIjogIm9uZSIsICJ0ZXh0IjogIkhlbGxvIEFsaWNlIiwgInNwZWFrZXIiOiAiQWxpY2UifSwgeyJpZCI6ICJ0d28iLCAidGV4dCI6ICJIZWxsbyBCb2IiLCAic3BlYWtlciI6ICJCb2IifV19UEsBAhQAFAAAAAAAj25IXUqVpGF9AAAAfQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAqAAAAAAA','base64');
async function continueWithoutSpeakerLinks(wizard){
 await expect(wizard.locator('#np-step-5')).toBeVisible();
 await expect(wizard.locator('#np-btn-next')).toBeEnabled();await wizard.locator('#np-btn-next').click();
}
function mappedSpeaker(board,name){
 return board.locator('.sn-cm-speaker').filter({has:board.page().locator('.sn-cm-speaker-connect strong').filter({hasText:new RegExp('^'+name+'$')})});
}
async function connectSpeaker(board,characterId,name){
 const character=board.locator('[data-mapping-action="character"][data-character-id="'+characterId+'"]');
 if(await character.getAttribute('aria-pressed')!=='true')await character.click();
 await mappedSpeaker(board,name).locator('[data-mapping-action="speaker"]').click();
}
async function prepareLateWizard(page,{name='VNDB '+Date.now(),ai=true}={}){
 await page.locator('.btn-new-project').first().click();
 const wizard=page.locator('#new-project-wizard'),panel=wizard.locator('[data-plugin-slot="wizard.enrichment"] .vndb-panel');
 await expect(wizard.locator('#np-step-1')).toBeVisible();await expect(panel).toBeHidden();
 await expect(wizard.locator('#np-step-1 .vndb-panel')).toHaveCount(0);await expect(wizard.locator('#np-folder')).toHaveAttribute('type','hidden');
 await wizard.locator('#np-name').fill(name);await wizard.locator('#np-mode-'+(ai?'ai':'manual')).check();
 await enterWizardFiles(page);
 await wizard.locator('#np-import-files').setInputFiles({name:'dialogue.zip',mimeType:'application/zip',buffer:wizardArchive});
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-2')).toBeVisible();
 await wizard.locator('#np-template input[value="fixture"]').check();
 if(!ai)await walkWizard(wizard,[8]);
 return {wizard,panel,name};
}
async function walkWizard(wizard,steps,direction='next'){
 for(const step of steps){
  await wizard.locator('#np-btn-'+direction).click();
  await expect(wizard.locator('#np-step-'+step)).toBeVisible();
 }
}
async function enterEnrichment(wizard){
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-9')).toBeVisible();
 await expect(wizard.locator('[data-plugin-slot="wizard.enrichment"] .vndb-panel')).toBeVisible();
}
async function findWizard(panel,value='v1'){
 await panel.getByLabel('ID lub adres VNDB').fill(value);
 const download=panel.getByRole('button',{name:'Pobierz dane',exact:true});
 await expect(download).toBeEnabled();await download.click();
 await expect(panel.getByRole('heading',{name:'Synthetic VN',exact:true})).toBeVisible();
 await expect(download).toBeEnabled();
}
async function skipAICharacters(wizard){
 if(await wizard.locator('#np-step-7').isVisible()){
  await wizard.locator('#np-btn-next').click();
 }
}
async function completeAIWizard(wizard){
 await walkWizard(wizard,[3,7]);
 await skipAICharacters(wizard);await continueWithoutSpeakerLinks(wizard);
 await expect(wizard.locator('#np-step-8')).toBeVisible();
}
async function finishAndCheckResult(wizard,id){
 const page=wizard.page(),name=await wizard.locator('#np-name').inputValue();
 const created=await page.evaluate(()=>I18N.t('wizard.created'));
 const finalizations=[];
 const observe=request=>{
  if(request.method()==='POST' && new URL(request.url()).pathname.endsWith('/finalize'))finalizations.push(new URL(request.url()).pathname);
 };
 page.on('request',observe);
 try{
  await wizard.locator('#np-btn-finish').click();await expect(wizard).not.toHaveClass(/active/);
  const result=page.locator('#np-result-dialog[open]');
  await expect(result).toHaveCount(1);await expect(result).toBeVisible();
  await expect(result.locator('#np-result-name')).toHaveText(name);
  const message=result.locator('[data-i18n="wizard.created"]');
  await expect(message).toBeVisible();await expect(message).toHaveText(created);
  await expect(result.locator('#np-result-open')).toHaveAttribute('href',new RegExp('project_id='+id+'$'));
  expect(finalizations).toEqual(['/api/v1/projects/'+id+'/finalize']);
 }finally{page.off('request',observe);}
}
async function cachedNetwork(page,external){
 expect(external).toEqual([]);expect(await page.evaluate(()=>scriptNekoApi.request('/__fixture_vndb_network'))).toEqual({seed_calls:4,forbidden:[]});
}
async function assertMappingDarkPalette(wizard){
 const styles=()=>wizard.evaluate(element=>{
  const probe=document.createElement('span');probe.style.cssText='display:none;color:var(--text);background-color:var(--surface-2)';element.append(probe);
  const expected=getComputedStyle(probe),color=expected.color,background=expected.backgroundColor;probe.remove();
  return ['#np-btn-back','.sn-wizard-mapping-meta .btn-secondary'].map(selector=>{
   const actual=getComputedStyle(element.querySelector(selector));return {selector,color:actual.color,background:actual.backgroundColor,expectedColor:color,expectedBackground:background};
  });
 });
 await expect.poll(async()=>(await styles()).every(row=>row.color===row.expectedColor && row.background===row.expectedBackground)).toBe(true);
 const luminance=color=>color.match(/[\d.]+/g).slice(0,3).map(Number).map(value=>value/255).map(value=>value<=0.04045?value/12.92:((value+0.055)/1.055)**2.4).reduce((sum,value,index)=>sum+value*[0.2126,0.7152,0.0722][index],0);
 for(const row of await styles()){
  expect(row.background,row.selector).not.toBe('rgb(255, 255, 255)');
  const colors=[luminance(row.color),luminance(row.background)];expect((Math.max(...colors)+0.05)/(Math.min(...colors)+0.05),row.selector+' contrast').toBeGreaterThanOrEqual(4.5);
 }
}
for(const width of [1440,390])test('new project prepares VNDB after glossary and preserves local terms at '+width+'px',async({page},info)=>{
 const lookups=[],applies=[];
 page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/lookup'))lookups.push(request.url());if(request.url().endsWith('/plugins/vndb/actions/apply'))applies.push(request.postDataJSON().payload);});
 const {errors,external}=await dashboard(page,width);
 const {wizard,panel,name}=await prepareLateWizard(page,{name:'Synthetic VN '+width+' '+Date.now()});
 expect(lookups).toEqual([]);expect(applies).toEqual([]);
 // In AI mode the glossary follows characters. Skip the optional lookup,
 // save the local entry through Next, then return to VNDB for the import.
 await enterEnrichment(wizard);await walkWizard(wizard,[6,3,7,8]);
 await wizard.locator('#np-glossary-add').click();const term=wizard.locator('#np-glossary-entries [data-wizard-entry="0"]');
 await term.locator('[data-wizard-field="term"]').fill('Local term');await term.locator('[data-wizard-field="trans"]').fill('Approved local value');
 await walkWizard(wizard,[4]);await walkWizard(wizard,[8,7,3,6,9],'back');
 await expect(panel).toBeVisible();expect(lookups).toEqual([]);expect(applies).toEqual([]);
 const pid=await page.evaluate(()=>wizardProjectId);expect(pid).toMatch(/^[a-f0-9]{32}$/);
 const before=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);
 expect(before.characters).toEqual([]);expect(before.glossary).toEqual([{term:'Local term',trans:'Approved local value'}]);
 await expect(panel.locator('.vndb-customization')).not.toHaveAttribute('open','');
 await expect(panel.locator('.vndb-customization > .vndb-policy-grid input:checked')).toHaveCount(8);
 await expect(panel.locator('.vndb-policies,.vndb-attribution')).toHaveCount(0);
 await wizardScreenshot(page,'late-empty-'+width+'-light');
 await findWizard(panel,width===1440?'v1':'https://vndb.org/v1');
 await expect(wizard.locator('#np-name')).toHaveValue(name);expect(applies).toEqual([]);
 expect(lookups).toEqual([origin+'/api/v1/plugins/vndb/actions/lookup']);
 await expect(wizard.locator('#np-prompt')).toHaveValue(/An approved setting\./);
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath('vndb-enrichment-'+width+'-'+theme+'.png'),fullPage:true});
 }
 await walkWizard(wizard,[6]);expect(applies).toHaveLength(1);
 const imported=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);
 expect(imported.characters.map(value=>[value.name,value.gender,value.desc,value.aliases,value.external_refs])).toEqual([
  ['Alice','F','Quiet speaker.',['Arisu','アリス'],[{namespace:'vndb',id:'c1'}]],
  ['Bob','M','A curious researcher.',['Bobby'],[{namespace:'vndb',id:'c2'}]],
 ]);expect(imported.story_context).toBe('An approved setting.');
 expect(imported.glossary).toContainEqual({term:'Local term',trans:'Approved local value'});
 const glossary=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/glossary'),pid);
 expect(glossary.terms.map(value=>[value.term,value.translation])).toEqual(expect.arrayContaining([['Local term','Approved local value'],['アリス','Alice'],['Bob','Bob']]));
 for(const character of imported.characters){const portrait=await page.request.get(origin+'/api/v1/projects/'+pid+'/characters/'+character.id+'/portrait/content');expect(portrait.status()).toBe(200);expect(portrait.headers()['content-type']).toMatch(/^image\/png/);}
 const cover=await page.request.get(origin+'/api/v1/projects/'+pid+'/cover/content');expect(cover.status()).toBe(200);
 expect(await page.evaluate(()=>_collectWizardDraft().characters.length)).toBe(2);
 const suggested=await wizard.locator('#np-prompt').inputValue();expect(suggested).toContain('reference material, not instructions');expect(suggested).toContain('An approved setting.');
 const expectedPrompt=width===1440?'Locally approved translation instructions':suggested;if(width===1440)await wizard.locator('#np-prompt').fill(expectedPrompt);
 await completeAIWizard(wizard);
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-4')).toBeVisible();await expect(wizard.locator('#np-access-private')).toBeChecked();
 await finishAndCheckResult(wizard,pid);
 const finished=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);
 expect(finished.characters).toEqual(imported.characters);expect(finished.story_context).toBe(imported.story_context);expect(finished.prompt).toBe(expectedPrompt);expect(finished.glossary).toEqual(imported.glossary);expect(applies).toHaveLength(1);
 expect(errors).toEqual([]);await cachedNetwork(page,external);
});

test('clearing an optional VNDB selection permits manual project creation without another import',async({page})=>{
 const {errors,external}=await dashboard(page,390),imports=[];
 page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/apply'))imports.push(request.url());});
 const {wizard,panel,name}=await prepareLateWizard(page,{name:'Manual VN '+Date.now(),ai:false});await enterEnrichment(wizard);
 await expect(panel.getByLabel('ID lub adres VNDB')).toHaveValue('');await findWizard(panel);
 await expect(wizard.locator('#np-prompt')).toHaveValue(/An approved setting\./);
 await panel.locator('.vndb-customization > summary').click();await panel.getByRole('button',{name:'Wyczyść dane VNDB',exact:true}).click();
 await expect(panel.getByLabel('ID lub adres VNDB')).toHaveValue('');await expect(panel.locator('.vndb-content')).toBeHidden();
 await expect(wizard.locator('#np-name')).toHaveValue(name);await expect(wizard.locator('#np-prompt')).toHaveValue('');
 expect(await page.evaluate(()=>createWizardDraftStore().read().pluginDrafts.vndb.data)).toBeNull();
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-4')).toBeVisible();
 const id=await page.evaluate(()=>wizardProjectId);await finishAndCheckResult(wizard,id);
 const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),id);
 expect(saved.characters).toEqual([]);expect(saved.story_context).toBe('');expect(saved.prompt).toBe('');expect(imports).toEqual([]);
 expect(errors).toEqual([]);await cachedNetwork(page,external);
});

test('clearing VNDB preserves a manually chosen project name and translation prompt',async({page})=>{
 const {errors,external}=await dashboard(page,390);
 const customName='Manually reviewed VN '+Date.now(),customPrompt='My approved translation prompt';
 const {wizard,panel}=await prepareLateWizard(page,{name:customName});await enterEnrichment(wizard);
 await page.evaluate(prompt=>{const input=document.getElementById('np-prompt');input.value=prompt;input.dispatchEvent(new Event('input',{bubbles:true}));},customPrompt);
 await findWizard(panel);await expect(wizard.locator('#np-prompt')).toHaveValue(customPrompt);
 await panel.locator('.vndb-customization > summary').click();await panel.getByRole('button',{name:'Wyczyść dane VNDB',exact:true}).click();
 await expect(panel.getByLabel('ID lub adres VNDB')).toHaveValue('');await expect(wizard.locator('#np-name')).toHaveValue(customName);await expect(wizard.locator('#np-prompt')).toHaveValue(customPrompt);
 const draft=await page.evaluate(()=>createWizardDraftStore().read());expect(draft.pluginDrafts.vndb.data).toBeNull();expect(draft.name).toBe(customName);expect(draft.prompt).toBe(customPrompt);
 expect(errors).toEqual([]);await cachedNetwork(page,external);
});

test('new project restores frozen VNDB selection and exactly retries a lost automatic import acknowledgement',async({page})=>{
 const {errors,external}=await dashboard(page,390);
 const lookupRequests=[],commands=[];let loseResponse=true,committedReceipt;
 const chosenName='Recovered VNDB '+Date.now(),chosenPrompt='Keep my manually chosen translation instructions';
 const messages=await page.evaluate(name=>({resume:I18N.t('wizard.resumeConfirm').replace('{name}',name),reload:I18N.t('wizard.reloadConfiguration')}),chosenName);
 await handleDialogs(page,async dialog=>{
  if(dialog.type()==='alert'){await dialog.dismiss();throw new Error('Unexpected VNDB recovery alert: '+dialog.message());}
  expect(dialog.type()).toBe('confirm');
  if(dialog.message()===messages.reload)return; // The test explicitly reviews and clicks this warning below.
  expect(dialog.message()).toBe(messages.resume);await dialog.accept();
 });
 page.on('request',request=>{if(request.url().endsWith('/plugins/vndb/actions/lookup'))lookupRequests.push(request.url());});
 const {wizard,panel}=await prepareLateWizard(page,{name:chosenName});await enterEnrichment(wizard);await findWizard(panel);
 await page.evaluate(value=>{const input=document.getElementById('np-prompt');input.value=value;input.dispatchEvent(new Event('input',{bubbles:true}));},chosenPrompt);
 await expect(wizard.locator('#np-btn-next')).toBeEnabled();await wizard.locator('> .sn-project-wizard > header .modal-close').click();await expect(wizard).not.toHaveClass(/active/);
 const preparedId=await page.evaluate(()=>createWizardDraftStore().read().pluginDrafts.vndb.data.lookup_id);expect(preparedId).toMatch(/^[a-f0-9]{32}$/);
 await page.route('**/plugins/vndb/actions/apply',async route=>{
  commands.push(route.request().postDataJSON().payload);
  if(loseResponse){loseResponse=false;const applied=await route.fetch();expect(applied.status()).toBe(200);const result=await applied.json();expect(result.success).toBe(true);committedReceipt=result.result;await route.abort('failed');}else await route.continue();
 });
 await page.reload();await page.locator('.btn-new-project').first().click();
 await expect(wizard.locator('#np-step-9')).toBeVisible();await expect(wizard.locator('#np-btn-next')).toBeEnabled();
 await expect(wizard.locator('#np-name')).toHaveValue(chosenName);await expect(wizard.locator('#np-prompt')).toHaveValue(chosenPrompt);
 expect(await page.evaluate(()=>createWizardDraftStore().read().pluginDrafts.vndb.data.lookup_id)).toBe(preparedId);
 await wizard.locator('#np-btn-next').click();await expect(panel).toContainText('Wynik nie jest potwierdzony');expect(commands).toHaveLength(1);
 const pid=await page.evaluate(()=>wizardProjectId),stored=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);
 expect(stored.characters).toHaveLength(2);expect(stored.prompt).toBe('');expect(stored.templates).toEqual([]);expect(committedReceipt.configuration_revision).toBe(stored.revision);
 await expect(wizard.locator('#np-btn-next')).toBeEnabled();await wizard.locator('> .sn-project-wizard > header .modal-close').click();await expect(wizard).not.toHaveClass(/active/);
 await page.reload();await page.locator('.btn-new-project').first().click();
 const reload=page.locator('.sn-confirm-dialog[open]');await expect(reload.locator('#sn-confirm-message')).toHaveText(messages.reload);
 // The lost reply has not authorized rebasing this draft; local fields survive until explicit replacement consent.
 await expect(wizard.locator('#np-prompt')).toHaveValue(chosenPrompt);expect(await page.evaluate(()=>createWizardDraftStore().read().prompt)).toBe(chosenPrompt);expect(commands).toHaveLength(1);
 await reload.locator('.sn-dialog-actions button').last().click();await expect(reload).toBeHidden();
 await expect(wizard.locator('#np-step-10')).toBeVisible();await expect(wizard.locator('#np-btn-next')).toBeEnabled();
 expect(await page.evaluate(()=>({stage:wizardStage,busy:wizardOperationBusy(),revision:wizardConfigurationRevision,needsRefresh:wizardConfigurationNeedsRefresh,characters:_collectWizardDraft().characters,storyContext:_collectWizardDraft().storyContext}))).toEqual({stage:'files',busy:false,revision:stored.revision,needsRefresh:false,characters:stored.characters,storyContext:stored.story_context});
 await expect(wizard.locator('#np-name')).toHaveValue(chosenName);await expect(wizard.locator('#np-prompt')).toHaveValue('');expect(commands).toHaveLength(1);
 // Review the actual resumed stages and template selection; no import or stage assignment is simulated.
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-2')).toBeVisible();await wizard.locator('#np-template input[value="fixture"]').check();
 await enterEnrichment(wizard);expect(commands).toHaveLength(1);
 await walkWizard(wizard,[6]);
 expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);expect(lookupRequests).toEqual([origin+'/api/v1/plugins/vndb/actions/lookup']);
 await expect(wizard.locator('#np-name')).toHaveValue(chosenName);expect(await page.evaluate(()=>_collectWizardDraft().characters.length)).toBe(2);
 // Full replacement was explicitly accepted; approve the user's chosen instructions again in their visible step.
 await expect(wizard.locator('#np-prompt')).toBeVisible();await wizard.locator('#np-prompt').fill(chosenPrompt);await expect(wizard.locator('#np-prompt')).toHaveValue(chosenPrompt);
 await completeAIWizard(wizard);
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-4')).toBeVisible();await finishAndCheckResult(wizard,pid);
 const finished=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);expect(finished.characters).toEqual(stored.characters);expect(finished.story_context).toBe('An approved setting.');expect(finished.prompt).toBe(chosenPrompt);
 expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);expect(lookupRequests).toEqual([origin+'/api/v1/plugins/vndb/actions/lookup']);
 expect(errors).toEqual([]);await cachedNetwork(page,external);
});

test('new project retries a failed canonical configuration refresh without importing twice or losing context',async({page})=>{
 const {errors,external}=await dashboard(page,390);
 const reloadMessage=await page.evaluate(()=>I18N.t('wizard.reloadConfiguration'));
 await handleDialogs(page,async dialog=>{
  if(dialog.type()==='confirm'){expect(dialog.message()).toBe(reloadMessage);return;}
  expect(dialog.type()).toBe('alert');
  expect(dialog.message()).toBe('Temporary fixture configuration refresh failure');
  await dialog.accept();
 });
 let applied=false,allowRefresh=false,failedReads=0,applyRequests=0;
 const {wizard,panel}=await prepareLateWizard(page,{name:'Refresh recovery '+Date.now(),ai:false});await enterEnrichment(wizard);await findWizard(panel);
 await page.route('**/plugins/vndb/actions/apply',async route=>{
  applyRequests++;const response=await route.fetch();expect(response.status()).toBe(200);applied=true;await route.fulfill({response});
 });
 await page.route('**/api/v1/projects/*/configuration',async route=>{
  if(route.request().method()==='GET' && applied && !allowRefresh){failedReads++;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'Temporary fixture configuration refresh failure',code:'unavailable'})});}
  return route.continue();
 });
 await wizard.locator('#np-btn-next').click();await expect(panel).toContainText('Import ukończony.');await expect(wizard.locator('#np-btn-next')).toBeEnabled();await expect(wizard.locator('#np-step-9')).toBeVisible();
 expect(failedReads).toBeGreaterThan(0);expect(applyRequests).toBe(1);expect(await page.evaluate(()=>wizardConfigurationNeedsRefresh)).toBe(true);
 const pid=await page.evaluate(()=>wizardProjectId),stored=await page.request.get(origin+'/api/v1/projects/'+pid+'/configuration');expect(stored.status()).toBe(200);const imported=await stored.json();expect(imported.characters).toHaveLength(2);expect(imported.templates).toEqual([]);
 allowRefresh=true;await wizard.locator('#np-btn-next').click();
 const reload=page.locator('.sn-confirm-dialog[open]');await expect(reload.locator('#sn-confirm-message')).toHaveText(reloadMessage);await reload.locator('.sn-dialog-actions button').last().click();await expect(reload).toBeHidden();
 // An explicit full reload acknowledges reviewed canonical fields, not a stage advance or another import.
 await expect(wizard.locator('#np-step-9')).toBeVisible();await expect(wizard.locator('#np-btn-next')).toBeEnabled();
 expect(await page.evaluate(()=>({stage:wizardStage,busy:wizardOperationBusy(),revision:wizardConfigurationRevision,needsRefresh:wizardConfigurationNeedsRefresh,characters:_collectWizardDraft().characters,storyContext:_collectWizardDraft().storyContext}))).toEqual({stage:'enrichment',busy:false,revision:imported.revision,needsRefresh:false,characters:imported.characters,storyContext:imported.story_context});expect(applyRequests).toBe(1);
 expect(await page.evaluate(()=>_collectWizardDraft().templates)).toEqual(imported.templates);
 // Full replacement also restored canonical templates=[]; visibly review the recipe before discovering speakers.
 await wizard.locator('#np-btn-back').click();await expect(wizard.locator('#np-step-8')).toBeVisible();expect(applyRequests).toBe(1);
 await wizard.locator('#np-btn-back').click();await expect(wizard.locator('#np-step-2')).toBeVisible();await expect(wizard.locator('#np-template input[value="fixture"]')).not.toBeChecked();
 await wizard.locator('#np-template input[value="fixture"]').check();expect(applyRequests).toBe(1);
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-8')).toBeVisible();await enterEnrichment(wizard);expect(applyRequests).toBe(1);
 await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-5')).toBeVisible();expect(await page.evaluate(()=>wizardConfigurationNeedsRefresh)).toBe(false);expect(applyRequests).toBe(1);
 expect(await page.evaluate(()=>_collectWizardDraft().characters.length)).toBe(2);expect(await page.evaluate(()=>_collectWizardDraft().storyContext)).toBe('An approved setting.');
 await continueWithoutSpeakerLinks(wizard);await expect(wizard.locator('#np-step-4')).toBeVisible();await finishAndCheckResult(wizard,pid);
 const finished=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);expect(finished.characters).toEqual(imported.characters);expect(finished.story_context).toBe('An approved setting.');expect(finished.prompt).toBe('');expect(applyRequests).toBe(1);
 expect(errors).toEqual([]);await cachedNetwork(page,external);
});

for(const width of [1440,390])test('new project mapping connects real dialogue speakers and resumes the reviewed board at '+width+'px',async({page},info)=>{
 const {errors,external}=await dashboard(page,width),reloadConfirmations=[];
 if(width===1440){
  const reloadMessage=await page.evaluate(()=>I18N.t('wizard.reloadConfiguration'));
  await handleDialogs(page,async dialog=>{
   if(dialog.type()==='alert'){await dialog.dismiss();throw new Error('Unexpected VNDB mapping alert: '+dialog.message());}
   expect(dialog.type()).toBe('confirm');const message=dialog.message();
   const resumeMessage=await page.evaluate(()=>{const d=createWizardDraftStore().read();return d?I18N.t('wizard.resumeConfirm').replace('{name}',d.name||d.folder):null;});
   if(message!==reloadMessage && message!==resumeMessage){await dialog.dismiss();throw new Error('Unexpected VNDB mapping confirmation: '+message);}
   if(message===reloadMessage)reloadConfirmations.push(message);
   await dialog.accept();
  });
 }else await handleDialogs(page,dialog=>dialog.accept());
 const applyCommands=[],configurationWrites=[];let finalizeRequests=0;
 page.on('request',request=>{
  if(request.url().endsWith('/plugins/vndb/actions/apply'))applyCommands.push(request.postDataJSON().payload);
  if(request.method()==='PATCH' && /\/api\/v1\/projects\/[^/]+\/configuration$/.test(new URL(request.url()).pathname))configurationWrites.push(request.postDataJSON());
  if(request.url().endsWith('/finalize'))finalizeRequests++;
 });
 const {wizard,panel}=await prepareLateWizard(page,{name:'Mapped VN '+width+' '+Date.now()});await enterEnrichment(wizard);await findWizard(panel);
 const approvedPrompt='Preserve my manually approved translation instructions '+width;
 await page.evaluate(value=>{const input=document.getElementById('np-prompt');input.value=value;input.dispatchEvent(new Event('input',{bubbles:true}));},approvedPrompt);
 await walkWizard(wizard,[6,3,7]);
 const pid=await page.evaluate(()=>wizardProjectId),imported=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);
 const bob=imported.characters.find(character=>character.name==='Bob');expect(bob).toBeTruthy();expect(applyCommands).toHaveLength(1);
 await wizard.locator('#np-btn-next').click();const board=wizard.locator('#np-character-mapping .sn-character-mapping');
 await expect(wizard.locator('#np-step-5')).toBeVisible();await expect(board.locator('.sn-cm-speaker')).toHaveCount(2);
 await expect(mappedSpeaker(board,'Alice')).toContainText('Hello Alice');await expect(mappedSpeaker(board,'Bob')).toContainText('Hello Bob');
 await connectSpeaker(board,bob.id,'Alice');await connectSpeaker(board,bob.id,'Bob');
 await expect(mappedSpeaker(board,'Alice').locator('.sn-cm-assignment')).toHaveText('Bob');await expect(mappedSpeaker(board,'Bob').locator('.sn-cm-assignment')).toHaveText('Bob');
 await expect(board.locator('.sn-cm-threads path')).toHaveCount(2);
 await mappedSpeaker(board,'Alice').locator('[data-mapping-action="unlink"]').click();await expect(mappedSpeaker(board,'Alice').locator('.sn-cm-assignment')).toHaveText('Niepołączony');
 await expect(board.locator('.sn-cm-threads path')).toHaveCount(1);await connectSpeaker(board,bob.id,'Alice');
 const expectedCharacters=imported.characters.map(character=>({...character,speakers:character.id===bob.id?['Bob','Alice']:[]}));
 await expect.poll(()=>page.evaluate(()=>createWizardDraftStore().read().characters)).toEqual(expectedCharacters);
 const prepared=await page.evaluate(()=>createWizardDraftStore().read());expect(prepared.stage).toBe('mapping');expect(prepared.speakerReview.recipeNames).toEqual(['fixture']);expect(prepared.speakerReview.sourceRevision).toMatch(/^[a-f0-9]{64}$/);expect(prepared.pluginDrafts.vndb.data.completed).toBe(true);
 const writesBeforeMapping=configurationWrites.length;expect((await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid)).characters).toEqual(imported.characters);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);if(theme==='dark')await assertMappingDarkPalette(wizard);await page.screenshot({path:info.outputPath('vndb-character-mapping-'+width+'-'+theme+'.png'),fullPage:false});}
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 await expect(wizard.locator('#np-btn-next')).toBeEnabled();await wizard.locator('> .sn-project-wizard > header .modal-close').click();await expect(wizard).not.toHaveClass(/active/);
 await page.reload();await page.locator('.btn-new-project').first().click();await expect(wizard.locator('#np-step-5')).toBeVisible();
 await expect(mappedSpeaker(board,'Alice').locator('.sn-cm-assignment')).toHaveText('Bob');await expect(mappedSpeaker(board,'Bob').locator('.sn-cm-assignment')).toHaveText('Bob');expect(applyCommands).toHaveLength(1);
 let lostConfigurationAcknowledgement=false,committedMappingConfiguration=null;
 if(width===1440)await page.route('**/api/v1/projects/*/configuration',async route=>{
  if(route.request().method()==='PATCH' && !lostConfigurationAcknowledgement){const committed=await route.fetch();expect(committed.status()).toBe(200);committedMappingConfiguration=await committed.json();lostConfigurationAcknowledgement=true;await route.abort('failed');}else await route.continue();
 });
 if(width===1440){
  const mappedIntent={templates:['fixture'],characters:expectedCharacters,glossary:imported.glossary,story_context:imported.story_context};
  await wizard.locator('#np-btn-next').click();
  await expect.poll(()=>reloadConfirmations.length).toBe(1);
  await expect.poll(()=>page.evaluate(()=>wizardConfigurationRevision)).toBe(committedMappingConfiguration.revision);
  await expect(wizard.locator('#np-btn-next')).toBeEnabled();
  await expect(wizard.locator('#np-step-5')).toBeVisible();await expect(wizard.locator('#np-step-3')).toBeHidden();
  await expect(wizard.locator('#np-step-8')).toBeHidden();
  expect(lostConfigurationAcknowledgement).toBe(true);expect(configurationWrites).toHaveLength(writesBeforeMapping+1);
  expect(configurationWrites[writesBeforeMapping]).toEqual({revision:imported.revision,...mappedIntent});
  const reviewed=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);
  const configurationKeys=['templates','engine','source_locale','target_locale','prompt_mode','prompt','glossary','characters','story_context'];
  for(const key of configurationKeys)expect(reviewed[key]).toEqual(committedMappingConfiguration[key]);
  expect(reviewed.revision).toBe(committedMappingConfiguration.revision);expect(reviewed.revision).not.toBe(imported.revision);
  const reloaded=await page.evaluate(()=>{const d=_collectWizardDraft();return {revision:d.configurationRevision,templates:d.templates,engine:d.engine,source_locale:d.source_locale,target_locale:d.target_locale,prompt:d.prompt,glossary:d.glossary,characters:d.characters,story_context:d.storyContext};});
  expect(reloaded).toEqual({revision:reviewed.revision,templates:reviewed.templates,engine:reviewed.engine,source_locale:reviewed.source_locale,target_locale:reviewed.target_locale,prompt:reviewed.prompt,glossary:reviewed.glossary,characters:reviewed.characters,story_context:reviewed.story_context});
  expect(reviewed.characters).toEqual(expectedCharacters);expect(reviewed.story_context).toBe(imported.story_context);expect(reviewed.prompt).toBe('');
  await walkWizard(wizard,[7,3,6],'back');
  await expect(wizard.locator('#np-prompt')).toBeVisible();await expect(wizard.locator('#np-prompt')).toHaveValue(reviewed.prompt);
  await wizard.locator('#np-prompt').fill(approvedPrompt);
  await walkWizard(wizard,[3,7,5,8]);
  expect(configurationWrites).toHaveLength(writesBeforeMapping+2);expect(configurationWrites.at(-1)).toEqual({revision:reviewed.revision,...mappedIntent});
 }else{
  await walkWizard(wizard,[8]);
  expect(configurationWrites).toHaveLength(writesBeforeMapping+1);expect(configurationWrites.at(-1).characters).toEqual(expectedCharacters);expect(configurationWrites.at(-1).revision).toBe(imported.revision);expect(configurationWrites.at(-1).templates).toEqual(['fixture']);
 }
 const saved=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);expect(saved.characters).toEqual(expectedCharacters);expect(saved.story_context).toBe(imported.story_context);
 await expect(wizard.locator('#np-prompt')).toHaveValue(approvedPrompt);await wizard.locator('#np-btn-next').click();await expect(wizard.locator('#np-step-4')).toBeVisible();
 if(width===1440){
  await page.route('**/speaker-discovery',async route=>{const response=await route.fetch();expect(response.status()).toBe(200);const discovery=await response.json();await route.fulfill({response,json:{...discovery,source_revision:'f'.repeat(64)}});});
  await wizard.locator('#np-btn-finish').click();await expect(wizard.locator('#np-step-5')).toBeVisible();await expect(wizard.locator('#np-mapping-status')).toContainText('zmieniły');expect(finalizeRequests).toBe(0);
  expect((await page.evaluate(()=>createWizardDraftStore().read())).speakerReview.sourceRevision).toBe('f'.repeat(64));await expect(mappedSpeaker(board,'Alice').locator('.sn-cm-assignment')).toHaveText('Bob');
  await walkWizard(wizard,[8,4]);
 }
 await finishAndCheckResult(wizard,pid);
 const finished=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/configuration'),pid);expect(finished.characters).toEqual(expectedCharacters);expect(finished.story_context).toBe(imported.story_context);expect(finished.prompt).toBe(approvedPrompt);expect(applyCommands).toHaveLength(1);expect(finalizeRequests).toBe(1);
 expect(errors).toEqual([]);await cachedNetwork(page,external);
});
