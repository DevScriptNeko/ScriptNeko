/* Source review tests use the real controller/component, a local fixture and no remote transport. */
'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('@playwright/test');
const base=path.resolve(__dirname,'..');
const english=JSON.parse(fs.readFileSync(path.join(base,'locales/en.json'),'utf8')).messages;
const character={id:'a'.repeat(32),name:'Alice',gender:'F',desc:'Manual context',aliases:['アリス'],speakers:['retained'],external_refs:[]};
const inventory={success:true,project_id:'b'.repeat(32),configuration_revision:'c'.repeat(64),source_revision:'d'.repeat(64),recipe_names:['fixture'],
 speakers:[{id:'1'.repeat(64),speaker:'Alice',count:2,file_count:1,samples:[{file_key:'dialogue.json',source:'Hello!'}]},{id:'2'.repeat(64),speaker:'アリス',count:1,file_count:1,samples:[{file_key:'dialogue.json',source:'こんにちは'}]}],
 files:[{file_key:'dialogue.json',status:'parsed',recipe_name:'fixture',count:4}],summary:{files_total:1,files_parsed:1,files_failed:0,dialogues_total:4,unknown_speaker_dialogues:1}};
const html=`<!doctype html><html><body class="v3-app"><section id="v3-characters-workspace">
 <select id="v3-characters-section-select"><option value="list">List</option><option value="mapping">Mapping</option><option value="story">Story</option></select>
 <div role="tablist"><button data-characters-tab="list">List</button><button data-characters-tab="mapping">Mapping</button><button data-characters-tab="story">Story</button></div>
 <div data-characters-section="list">Character form</div><div data-characters-section="story" hidden>Story context</div>
 <div data-characters-section="mapping" hidden><button id="v3-character-mapping-scan">Scan</button><p id="v3-character-mapping-summary"></p><p id="v3-character-mapping-status"></p>
 <div id="v3-character-mapping-warning" hidden><p>Incomplete files</p><p id="v3-character-mapping-unknown"></p><label><input id="v3-character-mapping-acknowledge" type="checkbox">Review incomplete files</label></div><div id="v3-character-mapping"></div></div>
 <div id="v3-characters-imports" hidden><div data-plugin-slot="characters.import"></div></div><div class="sn-settings-savebar"><button>Save characters</button></div>
 </section></body></html>`;
async function fixture(browser,{admin=true,width=1000,held=false}={}){
 const page=await browser.newPage({viewport:{width,height:900}}),requests=[];
 await page.route('**/*',route=>{
  const url=route.request().url();requests.push(url);
  if(url==='http://127.0.0.1:20911/fixture')return route.fulfill({body:html,contentType:'text/html'});
  // The real theme owns a local @font-face; keep this asset offline as well.
  if(url==='http://127.0.0.1:20911/InterVariable.woff2')return route.fulfill({body:fs.readFileSync(path.join(base,'appearance/neko/InterVariable.woff2')),contentType:'font/woff2'});
  return route.abort();
 });
 await page.goto('http://127.0.0.1:20911/fixture');
 await page.addStyleTag({content:'body{font:14px system-ui;margin:0;padding:12px}button,input{font:inherit}'+fs.readFileSync(path.join(base,'appearance/neko/theme.css'),'utf8')});
 await page.addScriptTag({path:path.join(base,'static/character-mapping.js')});
 await page.addScriptTag({path:path.join(base,'static/project-character-workspace.js')});
 await page.evaluate(({admin,held,english,character,inventory})=>{
  window.I18N={t:(key,values={})=>(english[key] || key).replace(/\{(\w+)\}/g,(_,name)=>String(values[name] ?? ''))};
  window.testState={active:true,blocked:false,revision:inventory.configuration_revision,recipes:['fixture'],characters:[character],response:inventory,requiresReview:false,held,reads:[],changes:[],busy:[],events:[],releases:[],fail:false};
  document.addEventListener('v3:show-tab',event=>{window.testState.events.push(event.detail);window.workspace.resume();});
  const state=window.testState;
  window.workspace=window.ScriptNekoProjectCharacterWorkspace.create({document,window,isAdmin:admin,projectId:inventory.project_id,
   read:async(path,options)=>{state.reads.push({path,json:options.json,signal:options.signal});if(state.held)await new Promise(resolve=>state.releases.push(resolve));if(state.fail)throw Object.assign(Error('Test read failed'),{code:'invalid_response'});return structuredClone(state.response);},
   revision:()=>state.revision,recipes:()=>state.recipes,characters:()=>state.characters,requiresReview:()=>state.requiresReview,avatars:()=>({}),active:()=>state.active,blocked:()=>state.blocked,
   applyCharacters:characters=>{state.characters=structuredClone(characters);state.changes.push(characters);},onBusy:()=>state.busy.push(window.workspace.busy),errorText:error=>'Read failure: '+error.code});
  window.workspace.setSpeakers(['Indexed only']);window.workspace.resume();
 },{admin,held,english,character,inventory});
 return {page,requests};
}
const map=page=>page.getByRole('button',{name:'Mapping',exact:true}).click();
const characterButton=page=>page.getByRole('button',{name:'Select character Alice',exact:true});
const speakerButton=(page,name)=>page.getByRole('button',{name:'Connect speaker '+name,exact:true});

test('late metadata plugins receive independent character tabs and mobile options without remounting their draft controls',async()=>{
 const browser=await chromium.launch();try{const {page,requests}=await fixture(browser,{width:390});
  const tabs=page.locator('[data-characters-tab]'),options=page.locator('#v3-characters-section-select option');
  assert.equal(await tabs.count(),3);assert.equal(await options.count(),3);assert.equal(await page.locator('#v3-characters-imports').isVisible(),false);
  assert.equal(await page.locator('.sn-settings-savebar').isVisible(),true);
  await page.evaluate(()=>{
   const slot=document.querySelector('[data-plugin-slot="characters.import"]');
   window.metadataPanels=['vndb-companion','manual-metadata'].map((id,index)=>{
    const panel=document.createElement('section');panel.dataset.pluginId=id;
    const heading=document.createElement('h3'),label=document.createElement('span');label.textContent=index?'Manual metadata':'VNDB Companion';heading.append(label);
    const input=document.createElement('input');input.id='metadata-draft-'+id;input.value='Unsaved '+id;input.addEventListener('input',()=>{testState.pluginInputEvents=(testState.pluginInputEvents || 0)+1;});
    panel.append(heading,input);slot.append(panel);return {panel,input,label};
   });
  });
  const vndbTab=page.getByRole('tab',{name:'VNDB Companion',exact:true});await vndbTab.waitFor();
  assert.equal(await tabs.count(),5);assert.equal(await options.count(),5);
  assert.deepEqual(await options.allTextContents(),['List','Mapping','Story','VNDB Companion','Manual metadata']);
  await vndbTab.click();assert.equal(await page.locator('#v3-characters-section-select').inputValue(),'plugin-vndb-companion');
  assert.equal(await vndbTab.getAttribute('aria-selected'),'true');assert.equal(await page.locator('.sn-settings-savebar').isVisible(),false);
  assert.equal(await page.locator('[data-plugin-id="manual-metadata"]').isVisible(),false);
  const input=page.locator('#metadata-draft-vndb-companion');await input.fill('A draft kept while changing tabs');
  for(const section of ['list','mapping','story']){
   await page.locator('#v3-characters-section-select').selectOption(section);
   if(section==='mapping')await speakerButton(page,'Alice').waitFor();
   assert.equal(await page.locator('#v3-characters-imports').isVisible(),false);
   assert.equal(await page.locator('.sn-settings-savebar').isVisible(),true);
  }
  await page.locator('#v3-characters-section-select').selectOption('plugin-vndb-companion');
  await page.evaluate(()=>{workspace.suspend();workspace.resume();});
  assert.equal(await page.locator('#v3-characters-section-select').inputValue(),'plugin-vndb-companion');
  assert.equal(await input.inputValue(),'A draft kept while changing tabs');assert.equal(await input.isVisible(),true);
  assert.equal(await page.evaluate(()=>metadataPanels.every(({panel,input})=>panel===document.querySelector('[data-plugin-id="'+panel.dataset.pluginId+'"]') && input===panel.querySelector('input'))),true);
  assert.equal(await page.evaluate(()=>testState.pluginInputEvents),1);
  await page.evaluate(()=>{metadataPanels[0].label.textContent='VNDB — dane postaci';document.dispatchEvent(new Event('i18n:changed'));});
  const translatedTab=page.getByRole('tab',{name:'VNDB — dane postaci',exact:true});await translatedTab.waitFor();
  assert.equal(await page.locator('#v3-characters-section-select option[value="plugin-vndb-companion"]').innerText(),'VNDB — dane postaci');
  assert.equal(await translatedTab.getAttribute('aria-selected'),'true');assert.equal(await input.inputValue(),'A draft kept while changing tabs');
  await page.locator('#v3-characters-section-select').selectOption('plugin-manual-metadata');
  assert.equal(await page.locator('[data-plugin-id="manual-metadata"]').isVisible(),true);assert.equal(await input.isVisible(),false);
  await page.locator('#v3-characters-section-select').selectOption('plugin-vndb-companion');
  await page.evaluate(()=>metadataPanels[0].panel.remove());await translatedTab.waitFor({state:'detached'});
  assert.equal(await page.locator('#v3-characters-section-select').inputValue(),'list');
  assert.equal(await page.locator('[data-characters-tab="list"]').getAttribute('aria-selected'),'true');
  assert.equal(await page.locator('#v3-characters-section-select option[value="plugin-vndb-companion"]').count(),0);
  assert.equal(await page.locator('#v3-characters-imports').isVisible(),false);assert.equal(await page.locator('.sn-settings-savebar').isVisible(),true);
  await page.evaluate(()=>metadataPanels[1].panel.remove());await page.locator('[data-characters-tab="plugin-manual-metadata"]').waitFor({state:'detached'});
  assert.equal(await tabs.count(),3);assert.equal(await options.count(),3);assert.equal(await page.evaluate(()=>testState.changes.length),0);
  await page.evaluate(()=>document.querySelector('[data-plugin-slot="characters.import"]').append(metadataPanels[1].panel));
  await page.locator('[data-characters-tab="plugin-manual-metadata"]').waitFor();
  await page.evaluate(()=>workspace.dispose());await page.locator('[data-characters-tab="plugin-manual-metadata"]').waitFor({state:'detached'});
  assert.equal(await tabs.count(),3);assert.equal(await options.count(),3);
  assert.equal(await page.evaluate(()=>metadataPanels[1].panel.isConnected && metadataPanels[1].input===metadataPanels[1].panel.querySelector('input')),true);
  const allowed=new Set(['http://127.0.0.1:20911/fixture','http://127.0.0.1:20911/InterVariable.woff2']);
  assert.ok(requests.every(url=>allowed.has(url)), JSON.stringify(requests));
 }finally{await browser.close();}
});

test('manual and CSV characters connect independently of metadata plugins, using live draft fields',async()=>{
 const browser=await chromium.launch();try{const {page,requests}=await fixture(browser,{width:390,held:true});
  assert.equal(await page.evaluate(()=>testState.reads.length),0);await map(page);
  await page.evaluate(()=>{testState.characters[0].desc='Edited while source read was pending';testState.held=false;testState.releases.shift()();});
  await page.waitForFunction(()=>!workspace.busy);await characterButton(page).click();await speakerButton(page,'Alice').click();await speakerButton(page,'アリス').click();
  const saved=await page.evaluate(()=>testState.characters);assert.deepEqual(saved[0].speakers,['retained','Alice','アリス']);assert.equal(saved[0].desc,'Edited while source read was pending');assert.deepEqual(saved[0].external_refs,[]);
  assert.equal(await page.locator('#v3-character-mapping-unknown').innerText(),english['wizard.characterMapping.unknownSpeakers'].replace('{count}','1'));
  assert.ok(requests.every(url=>url.startsWith('http://127.0.0.1:20911/')));
 }finally{await browser.close();}
});

test('members inspect indexed labels but never scan or change characters',async()=>{
 const browser=await chromium.launch();try{const {page}=await fixture(browser,{admin:false});await map(page);await speakerButton(page,'Indexed only').waitFor();
  assert.equal(await page.locator('#v3-character-mapping-scan').isVisible(),false);assert.equal(await characterButton(page).isDisabled(),true);
  assert.deepEqual(await page.evaluate(()=>({reads:testState.reads.length,changes:testState.changes.length})),{reads:0,changes:0});
 }finally{await browser.close();}
});

test('read-only members can search and page through the whole cast while every mutation stays blocked',async()=>{
 const browser=await chromium.launch();try{const {page}=await fixture(browser,{admin:false});
  await page.evaluate(({character})=>{
   testState.characters=Array.from({length:102},(_,index)=>({...structuredClone(character),id:index.toString(16).padStart(32,'0'),name:index?'Citizen'+index:'Alice',aliases:[],speakers:index?[]:['Label000']}));
   workspace.setSpeakers(Array.from({length:131},(_,index)=>'Label'+String(index).padStart(3,'0')));workspace.render();
  },{character});await map(page);
  await page.getByRole('button',{name:'Next characters',exact:true}).click();await page.getByRole('button',{name:'Select character Citizen101',exact:true}).waitFor();
  await page.getByRole('button',{name:'Next speakers',exact:true}).click();await speakerButton(page,'Label130').waitFor();
  assert.equal(await speakerButton(page,'Label130').isDisabled(),true);await page.getByRole('searchbox',{name:'Search speakers…',exact:true}).fill('Label000');
  assert.equal(await page.locator('.sn-cm-speaker').count(),1);await page.getByRole('searchbox',{name:'Search characters…',exact:true}).fill('Alice');
  const before=await page.evaluate(()=>structuredClone(testState.characters));
  await page.evaluate(()=>{for(const action of ['character','speaker','unlink','suggest']){const button=document.querySelector('[data-mapping-action="'+action+'"]');button.disabled=false;button.dispatchEvent(new MouseEvent('click',{bubbles:true}));}});
  assert.deepEqual(await page.evaluate(()=>testState.characters),before);assert.equal(await page.evaluate(()=>testState.changes.length),0);assert.equal(await page.evaluate(()=>testState.reads.length),0);
  await page.evaluate(()=>{testState.blocked=true;workspace.render();});assert.equal(await page.getByRole('searchbox',{name:'Search speakers…',exact:true}).isDisabled(),true);
 }finally{await browser.close();}
});

test('normal settings saves work after suspension, source changes require a deliberate review and next save',async()=>{
 const browser=await chromium.launch();try{const {page}=await fixture(browser);
  await page.evaluate(()=>workspace.suspend());assert.equal(await page.evaluate(()=>workspace.beforeSave()),true);assert.equal(await page.evaluate(()=>testState.reads.length),0);
  await page.evaluate(()=>workspace.resume());await map(page);await speakerButton(page,'Alice').waitFor();await characterButton(page).click();await speakerButton(page,'Alice').click();
  await page.evaluate(()=>{workspace.suspend();testState.response.source_revision='e'.repeat(64);});
  assert.equal(await page.evaluate(()=>workspace.beforeSave()),false);assert.equal(await page.locator('#v3-characters-section-select').inputValue(),'mapping');
  assert.deepEqual(await page.evaluate(()=>testState.characters[0].speakers),['retained','Alice']);assert.deepEqual(await page.evaluate(()=>testState.events),[{tab:'characters'}]);
  assert.equal(await page.evaluate(()=>workspace.beforeSave()),true);assert.equal(await page.evaluate(()=>testState.reads.length),3);
 }finally{await browser.close();}
});

test('restored or manually entered nonempty bindings require a fresh source review before their first save',async()=>{
 const browser=await chromium.launch();try{const {page}=await fixture(browser);
  await page.evaluate(()=>{workspace.suspend();testState.characters[0].speakers.push('Alice');testState.requiresReview=true;});
  assert.equal(await page.evaluate(()=>workspace.beforeSave()),false);assert.equal(await page.evaluate(()=>testState.reads.length),1);
  assert.deepEqual(await page.evaluate(()=>testState.events),[{tab:'characters'}]);assert.equal(await page.locator('#v3-characters-section-select').inputValue(),'mapping');
  assert.deepEqual(await page.evaluate(()=>testState.characters[0].speakers),['retained','Alice']);assert.equal(await page.evaluate(()=>testState.changes.length),0);
  assert.equal(await page.evaluate(()=>workspace.beforeSave()),true);assert.equal(await page.evaluate(()=>testState.reads.length),2);
 }finally{await browser.close();}
});

test('partial inventories need acknowledgement and preserve it only for the same source',async()=>{
 const browser=await chromium.launch();try{const {page}=await fixture(browser);
  await page.evaluate(()=>{testState.response.files.push({file_key:'bad.json',status:'error',recipe_name:null,count:0,code:'parse_error'});testState.response.summary.files_total=2;testState.response.summary.files_failed=1;});
  await map(page);await speakerButton(page,'Alice').waitFor();assert.equal(await page.evaluate(()=>workspace.beforeSave()),false);
  assert.equal(await page.locator('.sn-characters-scan-errors').innerText(),'bad.json');await page.locator('#v3-character-mapping-acknowledge').check();assert.equal(await page.evaluate(()=>workspace.beforeSave()),true);
  await page.evaluate(()=>testState.response.source_revision='e'.repeat(64));assert.equal(await page.evaluate(()=>workspace.beforeSave()),false);assert.equal(await page.locator('#v3-character-mapping-acknowledge').isChecked(),false);
 }finally{await browser.close();}
});

test('suspension aborts stale reads and a new epoch never adopts their result',async()=>{
 const browser=await chromium.launch();try{const {page}=await fixture(browser,{held:true});await map(page);
  await page.evaluate(()=>workspace.suspend());assert.equal(await page.evaluate(()=>testState.reads[0].signal.aborted),true);assert.equal(await page.evaluate(()=>workspace.busy),false);
  await page.evaluate(()=>workspace.resume());assert.equal(await page.evaluate(()=>testState.reads.length),2);
  await page.evaluate(()=>{testState.releases.shift()();});assert.equal(await page.evaluate(()=>workspace.busy),true);
  await page.evaluate(()=>{testState.held=false;testState.releases.shift()();});await speakerButton(page,'Alice').waitFor();assert.equal(await page.evaluate(()=>workspace.busy),false);
  assert.deepEqual(await page.evaluate(()=>testState.busy),[true,false,true,false]);
 }finally{await browser.close();}
});

test('invalid acknowledgements and changing live configuration fail closed without replacing draft mappings',async()=>{
 const browser=await chromium.launch();try{const {page}=await fixture(browser);await map(page);await speakerButton(page,'Alice').waitFor();
  await page.evaluate(()=>testState.response.speakers[0].speaker=null);assert.equal(await page.evaluate(()=>workspace.beforeSave()),false);assert.equal(await page.locator('#v3-character-mapping-status').innerText(),'Read failure: invalid_response');assert.deepEqual(await page.evaluate(()=>testState.characters),[character]);
  await page.evaluate(({inventory})=>{testState.response=inventory;testState.held=true;window.saving=workspace.beforeSave();testState.recipes=['other'];testState.releases.shift()();},{inventory});
  assert.equal(await page.evaluate(()=>saving),false);assert.equal(await page.locator('#v3-character-mapping-status').innerText(),english['wizard.characterMapping.changed']);assert.deepEqual(await page.evaluate(()=>testState.characters),[character]);
 }finally{await browser.close();}
});
