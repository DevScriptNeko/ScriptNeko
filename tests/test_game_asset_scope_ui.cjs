'use strict';
// The real native browser owner with inert local metadata. This test does not
// upload an archive, load a game or claim a native host/corpus acceptance.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),{createHash}=require('node:crypto');
const {chromium}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),digest=createHash('sha256').update('scene').digest('hex');
const profile={profile_id:'fixture:scope',version:'1.0.0',name:'Synthetic scope',engine:'Inert fixture',edition:'Browser only',
 vndb_id:'v123',sources:[{name:'scene.int',sha256:digest}],availability:{read:true,write:true}};

test('native browser scope survives source scans and cannot replace a submitted operation',async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage();
  const html=fs.readFileSync(path.join(root,'appearance/neko/project-wizard.html'),'utf8').replace(/{%[\s\S]*?%}/g,'').replace(/{{[\s\S]*?}}/g,'');
  await page.setContent('<!doctype html><html><body>'+html+'</body></html>');
  await page.evaluate(({profile,digest})=>{
   window.scopeWrites=[];window.scopeDraft=null;window.scopeStorage=true;window.scopeCommands=[];
   window.scriptNekoApi={request:async(path)=>{if(path==='/api/v1/game-assets/profiles')return {items:[profile]};window.scopeCommands.push(path);throw Error('Unexpected transport');}};
   window.ScriptNekoWizardBridge={read:()=>structuredClone(window.scopeDraft),
    write:async(_owner,value)=>{if(!window.scopeStorage)return false;window.scopeDraft=structuredClone(value);window.scopeWrites.push(structuredClone(value));return true;},
    onReady:(_owner,callback)=>{window.scopeReady=callback;return ()=>{};}};
   window.t=key=>key;window.scopeHash=async()=>digest;
  },{profile,digest});
  // Mount explicitly so source hashing has a deterministic, inert test port.
  const source=fs.readFileSync(path.join(root,'static/game-assets.js'),'utf8');
  await page.evaluate(source=>{
   const module={exports:{}};new Function('module',source)(module);
   window.scopeModule=module.exports;
   window.scopeWizard=module.exports.mount({document,api:window.scriptNekoApi,bridge:window.ScriptNekoWizardBridge,
    translate:window.t,hashFile:window.scopeHash});
  },source);
  assert.deepEqual(await page.evaluate(()=>window.scopeWizard.readDraft().import_kinds),['dialogue','image']);
  assert.equal(await page.evaluate(()=>window.scopeWizard.readDraft().schema_version),3);
  await page.evaluate(()=>window.scopeWizard.reset(null,{import_kinds:['image']}));
  assert.deepEqual(await page.evaluate(()=>window.scopeWizard.readDraft().import_kinds),['image']);
  assert.equal(await page.evaluate(()=>window.scopeWrites.length),0);
  await page.evaluate(()=>{const copy=window.scopeWizard.readDraft();copy.import_kinds[0]='dialogue';});
  assert.deepEqual(await page.evaluate(()=>window.scopeWizard.readDraft().import_kinds),['image']);
  assert.equal(await page.evaluate(()=>window.scopeWizard.setImportKinds(['dialogue'])),true);
  assert.deepEqual(await page.evaluate(()=>window.scopeDraft.import_kinds),['dialogue']);
  const rejected=await page.evaluate(async()=>{
   window.scopeStorage=false;try{await window.scopeWizard.setImportKinds(['image']);return null;}catch(error){return error.code;}finally{window.scopeStorage=true;}
  });
  assert.equal(rejected,'wizard.draft.storage');assert.deepEqual(await page.evaluate(()=>window.scopeWizard.readDraft().import_kinds),['dialogue']);
  assert.equal(await page.evaluate(async()=>{
   const result=await window.scopeWizard.selectInputFiles([new File(['scene'],'scene.int')]);return result.matched;
  }),true);
  assert.deepEqual(await page.evaluate(()=>window.scopeWizard.readDraft().import_kinds),['dialogue']);
  assert.deepEqual(await page.evaluate(()=>window.scopeWizard.selectedProfile()),
   {profile_id:profile.profile_id,version:profile.version,vndb_id:'v123'});
  await page.evaluate(()=>{window.scopeWizard.selectedProfile().vndb_id='v999';});
  assert.equal(await page.evaluate(()=>window.scopeWizard.selectedProfile().vndb_id),'v123');
  const pending={...await page.evaluate(()=>window.scopeModule.emptyDraft()),enabled:true,profile_id:profile.profile_id,profile_version:profile.version,
   operation_id:'a'.repeat(32),import_id:'a'.repeat(32),name:'Native scope',folder:'native-scope',source_locale:'en',target_locale:'pl',
   import_kinds:['image'],files:[{name:'scene.int',size:5,last_modified:0}],state:'submitted'};
  await page.evaluate(value=>{window.scopeWizard.reset(value);window.scopeDraft=structuredClone(value);},pending);
  const before=await page.evaluate(()=>window.scopeWrites.length);
  assert.equal(await page.evaluate(()=>window.scopeWizard.setImportKinds(['image'])),true);
  for(const action of ['setter','import','reset','ready']){
   const code=await page.evaluate(async action=>{
    try{
     if(action==='setter')await window.scopeWizard.setImportKinds(['dialogue']);
     if(action==='import')await window.scopeWizard.importFiles({name:'Native scope',folder:'native-scope',source_locale:'en',target_locale:'pl',import_kinds:['dialogue']});
     if(action==='reset')window.scopeWizard.reset(window.scopeDraft,{import_kinds:['dialogue']});
     if(action==='ready')await window.scopeReady({projectId:'b'.repeat(32),source_locale:'en',target_locale:'pl',import_kinds:['dialogue']});
     return null;
    }catch(error){return error.code;}
   },action);
   assert.equal(code,'gameAssets.sameSelection',action);
  }
  assert.deepEqual(await page.evaluate(()=>window.scopeWizard.readDraft().import_kinds),['image']);
  assert.equal(await page.evaluate(()=>window.scopeWrites.length),before);
  assert.deepEqual(await page.evaluate(()=>window.scopeCommands),[]);
 }finally{await browser.close();}
});
