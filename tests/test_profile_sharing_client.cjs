// SPDX-License-Identifier: GPL-3.0-only
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const acorn=require('acorn');
const {chromium}=require('@playwright/test');
const {profileZip}=require('../static/plugin-settings.js');
const identity='profile_owned:first',filename='profile_shared_'+'a'.repeat(24)+'-1.2.3.zip';
function response(body='PK-owned-fixture',extra={}){
    return new Response(body,{headers:{'Content-Type':'application/zip','Content-Disposition':`attachment; filename=${filename}`,...extra}});
}

test('selected profile uses authenticated bounded binary route and safe download filename',async()=>{
    const controller=new AbortController();let call;
    const result=await profileZip({raw:async(...args)=>{call=args;return response();}},identity,controller.signal);
    assert.equal(call[0],'/api/v1/settings/game-profiles/profile_owned%3Afirst/source.zip');
    assert.equal(call[1].credentials,'same-origin');assert.equal(call[1].redirect,'error');
    assert.equal(call[1].signal,controller.signal);assert.equal(result.filename,filename);
    assert.equal(result.blob.type,'application/zip');assert.equal(await result.blob.text(),'PK-owned-fixture');
});

test('HTML, unsafe filename, empty body, HTTP denial and invalid identity cannot download',async()=>{
    for(const value of [response('HTML',{'Content-Type':'text/html'}),response('owned',{'Content-Disposition':'attachment; filename=../../private.zip'}),response(''),new Response('{"error":"No access"}',{status:403})]){
        await assert.rejects(profileZip({raw:async()=>value},identity));
    }
    let calls=0;await assert.rejects(profileZip({raw:async()=>{calls++;return response();}},'../../private'));
    assert.equal(calls,0);
});

test('oversized stream cancels and releases its reader; failed transport stays a failure',async()=>{
    let cancelled=false,released=false;
    const value={ok:true,headers:new Headers({'Content-Type':'application/zip','Content-Disposition':`attachment; filename="${filename}"`}),body:{getReader:()=>({
        read:async()=>({done:false,value:new Uint8Array(32*1024*1024+1)}),
        cancel:async()=>{cancelled=true;},releaseLock:()=>{released=true;}
    })}};
    await assert.rejects(profileZip({raw:async()=>value},identity));
    assert.equal(cancelled,true);assert.equal(released,true);
    await assert.rejects(profileZip({raw:async()=>{throw new Error('offline');}},identity),/offline/);
});

test('catalog selected-profile action is localized, downloads one ZIP and recovers after failure',async()=>{
    const source=fs.readFileSync(require.resolve('../static/plugin-settings.js'),'utf8');
    let paint;
    function walk(node){if(!node||typeof node!=='object')return;if(node.type==='FunctionDeclaration'&&node.id?.name==='paintProfiles')paint=source.slice(node.start,node.end);for(const value of Object.values(node)){if(Array.isArray(value))value.forEach(walk);else if(value&&typeof value==='object')walk(value);}}
    walk(acorn.parse(source,{ecmaVersion:'latest'}));assert.ok(paint);
    const browser=await chromium.launch({headless:true});
    try{
        const page=await browser.newPage({acceptDownloads:true});
        await page.setContent('<main id="profiles"></main>');
        await page.addScriptTag({content:`
            const root=window,list=document.getElementById('profiles'),catalog=[{id:'profile_owned'}];
            const node=(tag,cls='')=>{const value=document.createElement(tag);value.className=cls;return value;};
            const icon=()=>document.createElement('span'),profileMetadata=()=>[],openConfiguration=()=>{};
            const labels={'pluginCatalog.downloadProfile':'Télécharger le profil ZIP','pluginCatalog.shareScope':'Un seul profil ; aucun fichier de jeu.','pluginCatalog.profileDownloading':'Préparation…','pluginCatalog.profileDownloaded':'Profil téléchargé','pluginCatalog.profileDownloadFailed':'Échec du téléchargement'};
            const text=key=>labels[key]||key;window.requests=[];
            const profileZip=async(api,id)=>{window.requests.push(id);return await new Promise((resolve,reject)=>window.finishDownload=ok=>ok?resolve({blob:new Blob(['owned ZIP'],{type:'application/zip'}),filename:'${filename}'}):reject(new Error('offline')));};
            ${paint}
            paintProfiles([{profile_id:'profile_owned:first',plugin_id:'profile_owned',name:'Owned profile',catalog_state:'indexed',enabled:false}]);
        `});
        const button=page.getByRole('button',{name:'Télécharger le profil ZIP'}),status=page.getByRole('status');
        assert.match(await page.locator('main').innerText(),/Un seul profil/);
        await button.focus();await page.keyboard.press('Enter');
        assert.equal(await button.isDisabled(),true);assert.equal(await status.innerText(),'Préparation…');
        const downloadPromise=page.waitForEvent('download');await page.evaluate(()=>window.finishDownload(true));
        const download=await downloadPromise;assert.equal(download.suggestedFilename(),filename);
        await page.waitForFunction(()=>!document.querySelector('[data-profile-download]').disabled);
        assert.equal(await status.innerText(),'Profil téléchargé');
        await button.click();await page.evaluate(()=>window.finishDownload(false));
        await page.waitForFunction(()=>!document.querySelector('[data-profile-download]').disabled);
        assert.equal(await status.innerText(),'Échec du téléchargement');
        assert.deepEqual(await page.evaluate(()=>requests),[identity,identity]);
    }finally{await browser.close();}
});
