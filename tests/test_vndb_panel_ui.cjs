/* Offline browser acceptance: saved VNDB metadata only; every network request is intercepted. */
'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('@playwright/test');
const vndbDir=path.resolve(__dirname,'../plugins/integrations/vndb');
const cached=filename=>JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/vndb',filename),'utf8'));
const vn=cached('vn-v211.json').results[0];
const characters=cached('characters-v211.json').results.filter(row=>row.vns.some(link=>link.id==='v211' && link.spoiler===0)).map(row=>({source_id:row.id,name:row.name,original_name:row.original,aliases:[],description:'Context for '+row.name,gender_hint:row.id==='c23'?'F':'M',grammar_hint:'',role:row.vns.find(link=>link.id==='v211').role,spoiler:0,image:row.image,source_url:'https://vndb.org/'+row.id}));
const snapshot={success:true,project_id:'a'.repeat(32),revision:'b'.repeat(64),characters:[],story_context:'',speakers:[{id:'c'.repeat(64),speaker:characters[0].name,character_id:null,has_avatar:false}],glossary:{revision:'d'.repeat(64),terms:[]},cover:{revision:'e'.repeat(64),cover:null},provenance:[]};
const metadata={lookup_id:'f'.repeat(32),source:{namespace:'vndb',id:'v211',url:'https://vndb.org/v211'},game:{id:'v211',title:vn.title,cover:vn.image,description:'Cached story context'},suggested_prompt:'Starter prompt for '+vn.title,characters,releases:[{id:'r1',title:'Original',languages:['ja']}],mapping:{proposals:[{source_id:characters[0].source_id,speaker:characters[0].name}],ambiguous:[],unmatched:[]},excluded_spoilers:3,cache:{cached:true,fetched_at:'2026-10-08T10:00:00Z'}};
const locales=Object.fromEntries(['en','pl'].map(lang=>[lang,JSON.parse(fs.readFileSync(path.join(vndbDir,'locales',lang+'.json'),'utf8')).messages]));
const html='<!doctype html><html><head><style>:root{--text:#27283d;--muted:#66677b;--border:#dedbea;--surface:#fff;--primary:#7965ee;--input-bg:#fcfbff}body{margin:0;padding:16px;font:14px system-ui;background:#f8f7fc}.dark{--text:#efedf7;--muted:#a9a5bc;--border:#343041;--surface:#201d2c;--input-bg:#171520;background:#15131e}main{max-width:1080px;margin:auto}.btn-editor{border:1px solid var(--border);padding:9px 13px;border-radius:8px;background:var(--surface);color:var(--text)}.btn-editor-primary{background:var(--primary);color:white}.btn-editor:disabled{opacity:.45}</style></head><body><main><div data-plugin-slot="characters.import"></div><div data-plugin-slot="wizard.enrichment"></div></main></body></html>';
async function fixture(browser,{width=1280,dark=false,surface='editor',uncertain=false,wizardData=null,storage=true,journalProblem=false}={}){
 const page=await browser.newPage({viewport:{width,height:900}}),requests=[];
 await page.route('**/*',route=>{requests.push(route.request().url());return route.fulfill({status:200,contentType:'text/html',body:html});});
 await page.goto('http://127.0.0.1:20888/fixture');
 await page.evaluate(({snapshot,metadata,locales,dark,surface,uncertain,wizardData,storage,journalProblem})=>{
  if(dark)document.body.classList.add('dark');window.testCalls=[];window.testLang='pl';window.testState={ready:true,dirty:false,busy:false};window.testAllow=true;window.testApplyCount=0;window.testEvents=[];const journals=new Map();window.testWizardData=wizardData;window.testWizardStorage=storage;window.testSuggestions=[];window.testWizardBusy=[];window.testReady=null;window.testMetadata=structuredClone(metadata);window.testSnapshot=structuredClone(snapshot);
  const host={surface,wizard:{read:()=>structuredClone(window.testWizardData),write:async value=>{if(!window.testWizardStorage)return false;const encoded=JSON.stringify(value);if(new TextEncoder().encode(encoded).byteLength>256*1024)throw Error('Too large');const reject=item=>{if(item && typeof item==='object')for(const val of Object.values(item)){if(val===undefined)throw Error('Undefined draft field');reject(val);}};reject(value);window.testWizardData=structuredClone(value);return true;},suggest:async value=>{window.testSuggestions.push(value);return true;},busy:value=>window.testWizardBusy.push(value),onReady:callback=>{window.testReady=callback;return ()=>{};}},projectId:surface==='dashboard'?null:snapshot.project_id,
   t:(key,values={})=>(locales[window.testLang][key] || locales.en[key] || key).replace(/\{(\w+)\}/g,(_,name)=>String(values[name] ?? '')),
   mount:(title,{slot})=>{const panel=document.createElement('section');panel.className='plugin-extension-panel';panel.dataset.pluginId='vndb';const heading=document.createElement('h3');heading.textContent=title;const body=document.createElement('div');panel.append(heading,body);document.querySelector('[data-plugin-slot="'+slot+'"]').append(panel);return body;},
   projectState:()=>window.testState,beforeEnrichmentApply:()=>window.testAllow,
   commandJournal:(name,{projectId,validate})=>{
    const key=projectId+':'+name;if(journals.has(key))return journals.get(key);let intent=null;
    const journal={read:()=>structuredClone(intent),write:value=>{if(!validate(value))return false;intent=structuredClone(value);return true;},clear:()=>{intent=null;return true;},problem:()=>journalProblem?'blocked':null};journals.set(key,journal);return journal;
   },
   enrichmentApplyState:(projectId,busy)=>window.testEvents.push({kind:'busy',projectId,busy}),
   enrichmentApplied:snapshot=>window.testEvents.push({kind:'applied',snapshot}),
   on:(name,listener)=>{document.addEventListener(name,event=>listener(event.detail));return ()=>{};},onDispose:()=>{},
   action:async(name,payload,options)=>{
    window.testCalls.push({name,payload:JSON.parse(JSON.stringify(payload)),options});
    if(name==='state')return structuredClone(window.testSnapshot);if(name==='lookup')return {...structuredClone(window.testMetadata),mapping:{proposals:[],ambiguous:[],unmatched:[]}};if(name==='prepare')return structuredClone(window.testMetadata);
    if(name==='image')return {mime:'image/png',data:'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII='};
    if(name==='preview')return {success:true,project_id:snapshot.project_id,preview_id:'1'.repeat(32),characters:payload.characters.filter(value=>value.selected).map((value,index)=>({id:String(index+1).padStart(32,'0'),name:value.name,gender:value.gender,desc:value.desc,aliases:value.aliases,speakers:value.speakers,external_refs:[{namespace:'vndb',id:value.source_id}]})),changes:[{field:'characters',before:0,after:payload.characters.filter(value=>value.selected).length}],conflicts:[]};
    if(name==='apply'){
     ++window.testApplyCount;if(uncertain && window.testApplyCount===1)throw Object.assign(new Error('Lost acknowledgement'),{uncertain:true});
     return {...snapshot,operation_id:payload.operation_id,changes:[{field:'characters'}]};
    }
   }
  };
  window.ScriptNeko={register:(id,setup)=>{if(id!=='vndb')throw Error('Unexpected plugin');setup(host);}};
 },{snapshot,metadata,locales,dark,surface,uncertain,wizardData,storage,journalProblem});
 await page.addStyleTag({path:path.join(vndbDir,'panel.css')});await page.addScriptTag({path:path.join(vndbDir,'panel.js')});
 return {page,requests};
}
async function find(page){await page.getByLabel('ID lub adres VNDB').fill('https://vndb.org/v211');await page.getByRole('button',{name:/^(?:Znajdź visual novel|Pobierz dane)$/}).click();await page.getByRole('heading',{name:vn.title}).waitFor();}

test('VNDB cached metadata previews work in light/dark desktop/mobile without contacting VNDB',async()=>{
 const browser=await chromium.launch();
 try{for(const width of [1280,390])for(const dark of [false,true]){
  const {page,requests}=await fixture(browser,{width,dark});await find(page);
  assert.equal(await page.locator('.vndb-character').count(),characters.length);assert.equal(await page.locator('.vndb-policies input:checked').count(),3);
  await page.locator('.vndb-game-image img').waitFor();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  const first=page.locator('.vndb-character').first();await first.locator('summary').click();
  await page.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();await page.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true}).click();await page.getByText('Import ukończony.',{exact:false}).waitFor();
  const calls=await page.evaluate(()=>window.testCalls),preview=calls.find(value=>value.name==='preview');assert.equal(preview.payload.lookup_id,metadata.lookup_id);assert.equal(preview.payload.characters[0].gender,characters[0].gender_hint);assert.deepEqual(preview.payload.characters[0].speakers,[characters[0].name]);
  assert.equal(calls.find(value=>value.name==='lookup').payload.include_aliases,true);assert.equal(calls.find(value=>value.name==='lookup').payload.include_descriptions,true);
  assert.equal(calls.find(value=>value.name==='lookup').payload.include_spoilers,true);assert.equal(preview.payload.glossary_names,true);
  assert.equal(preview.payload.include_story_context,true);assert.deepEqual(preview.payload.characters[0].selected_fields,['name','speakers','gender','desc','aliases']);
  assert.ok(calls.some(value=>value.name==='image'));assert.ok(requests.every(url=>url.startsWith('http://127.0.0.1:20888/')));await page.close();
 }}finally{await browser.close();}
});
test('dirty project drafts block imports, and an uncertain result retries the identical operation',async()=>{
 const browser=await chromium.launch();
 try{const {page}=await fixture(browser,{uncertain:true});await find(page);
  await page.evaluate(()=>{window.testState.dirty=true;document.dispatchEvent(new CustomEvent('project:configuration-state',{detail:{projectId:'a'.repeat(32)}}));});assert.equal(await page.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).isDisabled(),true);
  await page.evaluate(()=>{window.testState.dirty=false;document.dispatchEvent(new CustomEvent('project:configuration-state',{detail:{projectId:'a'.repeat(32)}}));});
  await page.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();await page.getByRole('button',{name:'Zastosuj zatwierdzone zmiany',exact:true}).click();await page.getByRole('button',{name:'Ponów ten sam import'}).waitFor();
  await page.getByRole('button',{name:'Ponów ten sam import'}).click();await page.getByText('Import ukończony.',{exact:false}).waitFor();
  const result=await page.evaluate(()=>({calls:window.testCalls.filter(value=>value.name==='apply'),events:window.testEvents}));assert.equal(result.calls.length,2);assert.deepEqual(result.calls[0].payload,result.calls[1].payload);assert.deepEqual(result.events.filter(value=>value.kind==='busy').map(value=>value.busy),[true,false,true,false]);
 }finally{await browser.close();}
});

test('download defaults include rated and unrated CDN images while rejecting unapproved image hosts',async()=>{
 const browser=await chromium.launch();try{
  const {page}=await fixture(browser);
  await page.evaluate(()=>{
   const image={url:'https://t.vndb.org/ch/01/1.jpg',sexual:2,violence:2,votecount:0};
   window.testMetadata.game.cover=image;window.testMetadata.characters[0].image=image;
   window.testMetadata.characters[1].image={...image,url:'https://unapproved.invalid/image.jpg'};
  });await find(page);const first=page.locator('.vndb-character').first(),second=page.locator('.vndb-character').nth(1);
  await first.locator('summary').click();assert.equal(await first.getByLabel('Importuj portret',{exact:true}).isChecked(),true);
  assert.equal(await page.getByLabel('Importuj okładkę').isChecked(),true);await first.locator('.vndb-portrait img').waitFor();
  await second.locator('summary').click();assert.equal(await second.getByLabel('Importuj portret',{exact:true}).isChecked(),false);assert.equal(await second.getByLabel('Importuj portret',{exact:true}).isDisabled(),true);
  await page.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();
  const command=await page.evaluate(()=>window.testCalls.find(value=>value.name==='preview').payload);
  assert.equal(command.include_cover,true);assert.equal(command.include_portraits,true);assert.equal(command.characters[0].portrait,true);assert.equal(command.characters[1].portrait,false);
 }finally{await browser.close();}
});

test('same-VN lookup preserves hidden deselections and resets them for a different VN',async()=>{
 const browser=await chromium.launch();try{
  const {page}=await fixture(browser);await find(page);const firstId=characters[0].source_id;
  const first=page.locator('.vndb-character').first();await first.locator('summary').click();await first.getByLabel('Importuj postać',{exact:true}).uncheck();
  await page.evaluate(id=>{window.testMetadata.characters=window.testMetadata.characters.filter(row=>row.source_id!==id);},firstId);
  await page.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await page.waitForFunction(count=>document.querySelectorAll('.vndb-character').length===count,characters.length-1);
  await page.evaluate(rows=>{window.testMetadata.characters=rows;},characters);
  await page.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await page.waitForFunction(count=>document.querySelectorAll('.vndb-character').length===count,characters.length);
  await page.locator('.vndb-character').first().locator('summary').click();assert.equal(await page.locator('.vndb-character').first().getByLabel('Importuj postać',{exact:true}).isChecked(),false);
  await page.evaluate(()=>{window.testMetadata.game.id='v999';window.testMetadata.game.title='A different visual novel';});
  await page.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await page.getByRole('heading',{name:'A different visual novel',exact:true}).waitFor();
  await page.locator('.vndb-character').first().locator('summary').click();assert.equal(await page.locator('.vndb-character').first().getByLabel('Importuj postać',{exact:true}).isChecked(),true);
 }finally{await browser.close();}
});

test('same-VN lookup preserves exclusive speaker reassignment and an unavailable explicit target',async()=>{
 const browser=await chromium.launch();try{
  const {page}=await fixture(browser),targetId='9'.repeat(32);
  await page.evaluate(id=>{window.testSnapshot.characters=[{id,name:'Local character',gender:'N',desc:'',aliases:[],speakers:[],external_refs:[]}];},targetId);
  await find(page);const first=page.locator('.vndb-character').first(),second=page.locator('.vndb-character').nth(1);
  await first.locator('summary').click();await first.getByLabel('Postać projektu').selectOption(targetId);
  await second.locator('summary').click();await second.getByLabel(characters[0].name,{exact:true}).check();
  assert.equal(await first.getByLabel(characters[0].name,{exact:true}).isChecked(),false);
  await page.evaluate(()=>{window.testSnapshot.characters=[];});
  await page.locator('.vndb-policies > summary').click();await page.getByLabel('Uwzględnij aliasy').uncheck();
  await page.waitForFunction(()=>document.querySelector('.vndb-character select option[disabled]'));
  await page.locator('.vndb-character').first().locator('summary').click();
  assert.equal(await first.getByLabel('Postać projektu').inputValue(),targetId);
  assert.equal(await first.getByLabel('Postać projektu').locator('option:checked').textContent(),locales.pl.targetUnavailable);
  assert.equal(await first.getByLabel(characters[0].name,{exact:true}).isChecked(),false);
  await second.locator('summary').click();assert.equal(await second.getByLabel(characters[0].name,{exact:true}).isChecked(),true);
  await page.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();
  const preview=await page.evaluate(()=>window.testCalls.find(value=>value.name==='preview').payload);
  assert.equal(preview.characters[0].target_id,targetId);assert.deepEqual(preview.characters[0].speakers,[]);assert.deepEqual(preview.characters[1].speakers,[characters[0].name]);
 }finally{await browser.close();}
});

test('explicit reassignment overrides a hidden default owner and survives an optional unlink',async()=>{
 const browser=await chromium.launch();try{for(const unlink of [false,true]){
  const {page}=await fixture(browser);await find(page);const firstId=characters[0].source_id,label=characters[0].name;
  await page.evaluate(id=>{window.testMetadata.characters=window.testMetadata.characters.filter(row=>row.source_id!==id);},firstId);
  await page.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await page.waitForFunction(count=>document.querySelectorAll('.vndb-character').length===count,characters.length-1);
  const newOwner=page.locator('.vndb-character').first();await newOwner.locator('summary').click();await newOwner.getByLabel(label,{exact:true}).check();
  if(unlink)await newOwner.getByLabel(label,{exact:true}).uncheck();
  await page.evaluate(rows=>{window.testMetadata.characters=rows;},characters);
  await page.getByRole('button',{name:'Znajdź visual novel',exact:true}).click();await page.waitForFunction(count=>document.querySelectorAll('.vndb-character').length===count,characters.length);
  await page.locator('.vndb-character').first().locator('summary').click();assert.equal(await page.locator('.vndb-character').first().getByLabel(label,{exact:true}).isChecked(),false);
  await page.locator('.vndb-character').nth(1).locator('summary').click();assert.equal(await page.locator('.vndb-character').nth(1).getByLabel(label,{exact:true}).isChecked(),!unlink);
  await page.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).click();
  const values=await page.evaluate(()=>window.testCalls.find(value=>value.name==='preview').payload.characters);
  assert.deepEqual(values[0].speakers,[]);assert.deepEqual(values[1].speakers,unlink?[]:[label]);await page.close();
 }}finally{await browser.close();}
});
test('wizard stores prepared metadata and imports it through the canonical project lifecycle',async()=>{
 const browser=await chromium.launch();try{for(const width of [1280,390]){
  const {page,requests}=await fixture(browser,{surface:'dashboard',width});assert.equal(await page.getByRole('button',{name:'Pobierz dane',exact:true}).isDisabled(),false);
  await find(page);await page.waitForFunction(()=>window.testSuggestions.length===1);
  assert.equal(await page.locator('.vndb-customization').getAttribute('open'),null);
  assert.equal(await page.locator('.vndb-characters').isVisible(),false);
  assert.ok(await page.locator('.vndb-panel').evaluate(node=>node.getBoundingClientRect().height)<520);
  const before=await page.evaluate(()=>({calls:window.testCalls,suggestions:window.testSuggestions,draft:window.testWizardData}));
  assert.equal(before.calls.filter(value=>['state','prepare','preview','apply'].includes(value.name)).length,0);
  assert.equal(before.calls.find(value=>value.name==='lookup').options,undefined);assert.equal(before.suggestions[0].name,vn.title);assert.ok(before.suggestions[0].prompt);
  assert.equal(before.draft.lookup_id,metadata.lookup_id);assert.equal(before.draft.projectId,null);
  assert.equal(await page.getByRole('button',{name:'Przejrzyj zmiany',exact:true}).isVisible(),false);
  assert.equal(await page.locator('.vndb-customization > .vndb-policy-grid input[type="checkbox"]:checked').count(),8);
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  const result=await page.evaluate(()=>({calls:window.testCalls,draft:window.testWizardData,busy:window.testWizardBusy}));
  const preview=result.calls.find(value=>value.name==='preview');assert.equal(preview.options.projectId,'a'.repeat(32));
  assert.equal(preview.payload.include_cover,true);assert.equal(preview.payload.include_portraits,true);assert.equal(preview.payload.include_story_context,true);
  assert.equal(preview.payload.glossary_names,true);assert.equal(before.calls.find(value=>value.name==='lookup').payload.include_spoilers,true);
  assert.equal(preview.payload.characters.every(value=>value.selected),true);assert.equal(preview.payload.characters[0].gender,characters[0].gender_hint);
  assert.equal(preview.payload.characters[0].desc,characters[0].description);assert.deepEqual(preview.payload.characters[0].speakers,[characters[0].name]);
  assert.equal(result.draft.completed,true);assert.equal(result.draft.projectId,'a'.repeat(32));assert.equal(result.calls.filter(value=>value.name==='apply').length,1);
  assert.ok(result.calls.filter(value=>['lookup','image'].includes(value.name)).every(value=>value.options===undefined));
  assert.ok(requests.every(url=>url.startsWith('http://127.0.0.1:20888/')));assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  assert.equal(await page.evaluate(()=>window.testCalls.filter(value=>value.name==='apply').length),1);await page.close();
 }}finally{await browser.close();}
});

test('late wizard enrichment binds an existing draft and imports only on continuation',async()=>{
 const browser=await chromium.launch();try{
  const {page,requests}=await fixture(browser,{surface:'dashboard'});
  assert.equal(await page.locator('[data-plugin-slot="wizard.enrichment"] .vndb-panel').count(),1);
  assert.equal(await page.locator('[data-plugin-slot="wizard.start"]').count(),0);
  await page.evaluate(()=>document.dispatchEvent(new CustomEvent('wizard:project-changed',{detail:{projectId:'a'.repeat(32),active:true}})));
  assert.equal(await page.evaluate(()=>window.testCalls.length),0);
  await find(page);
  let calls=await page.evaluate(()=>window.testCalls);
  assert.equal(calls.filter(value=>value.name==='state').length,1);
  assert.equal(calls.filter(value=>value.name==='prepare').length,1);
  assert.equal(calls.some(value=>['preview','apply'].includes(value.name)),false);
  assert.ok(calls.filter(value=>['state','prepare'].includes(value.name)).every(value=>value.options.projectId==='a'.repeat(32)));
  assert.equal(await page.evaluate(()=>window.testWizardData.projectId),'a'.repeat(32));
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  calls=await page.evaluate(()=>window.testCalls);
  assert.equal(calls.filter(value=>value.name==='apply').length,1);
  assert.equal(await page.evaluate(()=>window.testWizardData.completed),true);
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  assert.equal(await page.evaluate(()=>window.testCalls.filter(value=>value.name==='apply').length),1);
  assert.ok(requests.every(url=>url.startsWith('http://127.0.0.1:20888/')));
 }finally{await browser.close();}
});

test('wizard restores the frozen selection without lookup and preserves edited fields',async()=>{
 const browser=await chromium.launch();try{
  const saved={version:1,lookup_id:metadata.lookup_id,identifier:'v211',sourceIdentifier:'v211',projectId:null,completed:false,skipped:false,
   policy:{include_spoilers:false,include_aliases:true,include_descriptions:true,include_cover:true,include_portraits:true,include_story_context:true,glossary_names:false,images:true},
   characters:characters.map((row,index)=>({source_id:row.source_id,selected:index===0,edited:index===0?['name','gender','desc','aliases']:[],...(index===0?{name:'My character',gender:'F',desc:'My approved context',aliases:['My alias']}: {})}))};
  const {page}=await fixture(browser,{surface:'dashboard',wizardData:saved});
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  const calls=await page.evaluate(()=>window.testCalls),preview=calls.find(value=>value.name==='preview');
  assert.equal(calls.filter(value=>value.name==='lookup').length,0);assert.equal(preview.payload.characters.filter(value=>value.selected).length,1);
  assert.equal(preview.payload.characters[0].name,'My character');assert.equal(preview.payload.characters[0].gender,'F');assert.equal(preview.payload.characters[0].desc,'My approved context');assert.deepEqual(preview.payload.characters[0].aliases,['My alias']);
  await page.close();
  const fresh=await fixture(browser,{surface:'dashboard'});await find(fresh.page);
  await fresh.page.locator('.vndb-customization > summary').click();
  const first=fresh.page.locator('.vndb-character').first();await first.locator('summary').click();
  await first.getByLabel('Zatwierdzony kontekst',{exact:true}).fill('Reviewed custom context');
  assert.equal(await fresh.page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  assert.equal(await fresh.page.evaluate(()=>window.testCalls.find(value=>value.name==='preview').payload.characters[0].desc),'Reviewed custom context');
  const optedOut=structuredClone(saved);optedOut.policy.include_descriptions=false;
  const restored=await fixture(browser,{surface:'dashboard',wizardData:optedOut});
  assert.equal(await restored.page.getByLabel('Importuj kontekst fabuły').isDisabled(),true);
  assert.equal(await restored.page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  const optedOutPreview=await restored.page.evaluate(()=>window.testCalls.find(value=>value.name==='preview').payload);
  assert.equal(optedOutPreview.include_story_context,false);assert.equal(optedOutPreview.characters[0].desc,'My approved context');
  assert.ok(optedOutPreview.characters[0].selected_fields.includes('desc'));
 }finally{await browser.close();}
});

test('wizard presents one compact optional lookup and all download choices start selected',async()=>{
 const browser=await chromium.launch();try{for(const width of [1280,390])for(const dark of [false,true]){
  const {page}=await fixture(browser,{surface:'dashboard',width,dark});
  assert.equal(await page.locator('.vndb-wizard > .vndb-muted').count(),1);
  assert.equal(await page.locator('.vndb-customization').getAttribute('open'),null);
  assert.equal(await page.locator('.vndb-customization > .vndb-policy-grid input:checked').count(),8);
  assert.equal(await page.locator('.vndb-policies').count(),0);assert.equal(await page.locator('.vndb-attribution').count(),0);
  assert.equal(await page.getByRole('button',{name:'Kontynuuj bez VNDB'}).count(),0);
  assert.equal(await page.getByRole('button',{name:'Wyczyść dane VNDB'}).isVisible(),false);
  assert.equal(await page.locator('.vndb-wizard').evaluate(node=>node.getBoundingClientRect().height<180),true);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  assert.equal(await page.evaluate(()=>window.testCalls.length),0);await page.close();
 }}finally{await browser.close();}
});

test('native profile ID prefills optional VNDB input and only Download performs a lookup',async()=>{
 const browser=await chromium.launch();try{
  const {page,requests}=await fixture(browser,{surface:'dashboard'});
  const announce=profile=>page.evaluate(gameProfile=>document.dispatchEvent(new CustomEvent('wizard:project-changed',
   {detail:{projectId:null,active:true,gameProfile}})),profile);
  await announce({profile_id:'fixture:first',version:'1.0.0',vndb_id:'v123'});
  assert.equal(await page.getByLabel('ID lub adres VNDB').inputValue(),'v123');
  assert.equal(await page.evaluate(()=>window.testWizardData),null);
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  assert.equal(await page.evaluate(()=>window.testCalls.length),0);
  await announce({profile_id:'fixture:second',version:'1.0.0',vndb_id:'v211'});
  assert.equal(await page.getByLabel('ID lub adres VNDB').inputValue(),'v211');
  assert.equal(await page.evaluate(()=>window.testCalls.length),0);
  await page.getByRole('button',{name:'Pobierz dane',exact:true}).click();
  await page.getByRole('heading',{name:vn.title}).waitFor();
  assert.equal(await page.evaluate(()=>window.testCalls.filter(value=>value.name==='lookup').length),1);
  assert.equal(await page.evaluate(()=>window.testCalls.find(value=>value.name==='lookup').payload.identifier),'v211');
  assert.ok(requests.every(url=>url.startsWith('http://127.0.0.1:20888/')));
 }finally{await browser.close();}
});

test('native profile prefill preserves manual and prepared VNDB choices and rejects malformed IDs',async()=>{
 const browser=await chromium.launch();try{
  const {page}=await fixture(browser,{surface:'dashboard'});
  await page.evaluate(()=>document.dispatchEvent(new CustomEvent('wizard:project-changed',
   {detail:{projectId:null,active:true,gameProfile:{profile_id:'fixture:bad',version:'1.0.0',vndb_id:'v123\n'}}})));
  assert.equal(await page.getByLabel('ID lub adres VNDB').inputValue(),'');
  await page.getByLabel('ID lub adres VNDB').fill('v999');
  await page.waitForFunction(()=>window.testWizardData?.identifier==='v999');
  await page.waitForTimeout(850);
  assert.equal(await page.evaluate(()=>window.testCalls.length),0);
  await page.evaluate(()=>document.dispatchEvent(new CustomEvent('wizard:project-changed',
   {detail:{projectId:null,active:true,gameProfile:{profile_id:'fixture:new',version:'1.0.0',vndb_id:'v123'}}})));
  assert.equal(await page.getByLabel('ID lub adres VNDB').inputValue(),'v999');
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  assert.equal(await page.evaluate(()=>window.testCalls.length),0);
  await find(page);
  await page.evaluate(()=>document.dispatchEvent(new CustomEvent('wizard:project-changed',
   {detail:{projectId:'a'.repeat(32),active:true,gameProfile:{profile_id:'fixture:new',version:'1.0.0',vndb_id:'v123'}}})));
  assert.equal(await page.getByLabel('ID lub adres VNDB').inputValue(),'https://vndb.org/v211');
  await page.getByLabel('ID lub adres VNDB').fill('v999');
  await page.waitForFunction(()=>window.testWizardData?.identifier==='v999');
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),false);
  assert.equal(await page.evaluate(()=>window.testCalls.filter(value=>value.name==='lookup').length),1);
 }finally{await browser.close();}
});

test('wizard blocks unsafe drafts and uncertain imports, supports an exact retry and explicit reset',async()=>{
 const browser=await chromium.launch();try{
  const {page}=await fixture(browser,{surface:'dashboard',uncertain:true});await find(page);
  await page.locator('.vndb-customization > summary').click();
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),false);
  assert.equal(await page.getByRole('button',{name:'Wyczyść dane VNDB'}).isDisabled(),true);
  assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  const calls=await page.evaluate(()=>window.testCalls.filter(value=>value.name==='apply'));assert.equal(calls.length,2);assert.deepEqual(calls[0].payload,calls[1].payload);
  await page.evaluate(()=>window.testWizardData.projectId='2'.repeat(32));assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),false);
  assert.equal(await page.evaluate(()=>window.testCalls.filter(value=>value.name==='apply').length),2);
  await page.getByRole('button',{name:'Wyczyść dane VNDB'}).click();assert.equal(await page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  assert.equal(await page.evaluate(()=>window.testWizardData),null);
  await page.close();
  const blocked=await fixture(browser,{surface:'dashboard',storage:false});await find(blocked.page);
  assert.equal(await blocked.page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),false);assert.equal(await blocked.page.evaluate(()=>window.testCalls.filter(value=>value.name==='apply').length),0);
 }finally{await browser.close();}
});


test('wizard rejects corrupt selections and reconciles journal problems before accepting completion',async()=>{
 const browser=await chromium.launch();try{
  const malformed=await fixture(browser,{surface:'dashboard',wizardData:{version:1}});
  assert.equal(await malformed.page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),false);
  assert.equal(await malformed.page.evaluate(()=>window.testCalls.length),0);
  await malformed.page.locator('.vndb-customization > summary').click();await malformed.page.getByRole('button',{name:'Wyczyść dane VNDB'}).click();
  assert.equal(await malformed.page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),true);
  const completed={version:1,lookup_id:metadata.lookup_id,identifier:'v211',sourceIdentifier:'v211',projectId:'a'.repeat(32),completed:true,skipped:false,
   policy:{include_spoilers:false,include_aliases:true,include_descriptions:true,include_cover:true,include_portraits:true,include_story_context:true,glossary_names:false,images:true},characters:[]};
  const blocked=await fixture(browser,{surface:'dashboard',wizardData:completed,journalProblem:true});
  assert.equal(await blocked.page.evaluate(()=>window.testReady({projectId:'a'.repeat(32)})),false);
  assert.equal(await blocked.page.evaluate(()=>window.testCalls.length),0);
 }finally{await browser.close();}
});
