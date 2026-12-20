'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..');

test('native directory picker mounts the real wizard on desktop and mobile without path ambiguity or overflow',async()=>{
 const directory=path.join(root,'.artifacts','native-sdk-tests','browser-input-'+require('node:crypto').randomUUID());
 fs.mkdirSync(directory,{recursive:true});
 for(let index=0;index<300;index++){
  const folder=path.join(directory,'data',String(index));fs.mkdirSync(folder,{recursive:true});fs.writeFileSync(path.join(folder,'scene.ks'),'Hello');
 }
 fs.mkdirSync(path.join(directory,'save'));fs.writeFileSync(path.join(directory,'save','slot.sav'),'excluded');
 const profile={profile_id:'fixture:browser',version:'1.0.0',name:'Native fixture',engine:'Fixture engine',edition:'Synthetic',
  description:'Synthetic native files. Select their root folder.',availability:{read:true,write:true},
  sources:Array.from({length:393},(_,index)=>({name:'data/'+index+'/scene.ks'}))};
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const html=fs.readFileSync(path.join(root,'appearance/neko/project-wizard.html'),'utf8').replace(/{%[\s\S]*?%}/g,'').replace(/{{[\s\S]*?}}/g,'');
  await page.setContent('<html class="neko-base neko-workspace neko-tools" data-neko-page="dashboard" lang="en" data-theme="dark"><body class="v3-app">'+html+'</body></html>');
  await page.addStyleTag({path:path.join(root,'appearance/neko/theme.css')});
  await page.evaluate(({profile,messages})=>{
   window.scriptNekoApi={request:async()=>({items:[profile]})};
   window.ScriptNekoWizardBridge={read:()=>null,write:async(owner,data)=>{window.nativeTestDraft=data;return true;},onReady:()=>()=>{}};
   window.t=(key,values={})=>(messages[key]||key).replace(/\{(\w+)\}/g,(_,name)=>String(values[name]??name));
   document.getElementById('new-project-wizard').classList.add('active');
   document.documentElement.style.setProperty('--wizard-step-count','4');
  },{profile,messages:JSON.parse(fs.readFileSync(path.join(root,'locales/en.json'),'utf8')).messages});
  await page.addScriptTag({path:path.join(root,'static/game-assets.js')});
  await page.evaluate(()=>window.ScriptNekoGameAssets.reset());
  await expect(page.locator('#np-source-locale')).toHaveCount(1);
  await expect(page.locator('#np-target-locale')).toHaveCount(1);
  await expect(page.locator('#np-step-1 #np-source-locale')).toBeVisible();
  await expect(page.locator('#np-step-1 #np-target-locale')).toBeVisible();
  await expect(page.locator('#np-step-3 #np-source-locale')).toHaveCount(0);
  await expect(page.locator('#np-mode-manual')).toBeChecked();
  // This isolated module fixture has no wizard controller; mount its Files step.
  await page.evaluate(()=>{
   const basics=document.getElementById('np-step-1'),files=document.getElementById('np-step-10');
   basics.style.display='none';basics.classList.remove('active');
   files.style.display='flex';files.classList.add('active');
  });
  await expect(page.locator('#np-game-assets')).toBeVisible();
  await page.locator('#np-game-assets').evaluate(node=>node.open=true);
  await page.locator('#np-game-enabled').check();
  await page.locator('#np-game-profile').selectOption(profile.profile_id);
  await expect(page.locator('#np-game-choose-directory')).toBeEnabled();
  await expect(page.locator('.sn-game-import-source-pickers')).toBeHidden();
  await page.locator('#np-game-directory').setInputFiles(directory);
  await expect(page.locator('#np-game-file-list li')).toHaveCount(300);
  assert.equal(await page.evaluate(()=>window.nativeTestDraft.files.length),300);
  assert.equal(await page.locator('#np-game-file-list').evaluate(node=>node.clientHeight<=220),true);
  for(const [name,viewport] of [['desktop',{width:1440,height:1000}],['mobile',{width:390,height:844}]]){
   await page.setViewportSize(viewport);
   await page.locator('#np-game-choose-directory').scrollIntoViewIfNeeded();
   const box=await page.locator('#np-game-choose-directory').boundingBox();
   assert(box && box.width>40 && box.x>=0 && box.x+box.width<=viewport.width);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,name+' horizontal overflow');
   await page.screenshot({path:path.join(root,'.artifacts/native-sdk-tests','wizard-'+name+'.png')});
  }
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
 // Fixtures are tiny and deliberately retained under the excluded artifact
 // directory, alongside the screenshots, for diagnosis of directory uploads.
});
