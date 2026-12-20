'use strict';
// Chromium IndexedDB structured-clones real OPFS capabilities. No native picker or game is used.
const {test:base,expect}=require('@playwright/test');
const path=require('node:path');
const fs=require('node:fs/promises'),os=require('node:os');
const test=base.extend({context:async({playwright},use)=>{
    const temporary=await fs.mkdtemp(path.join(os.tmpdir(),'scriptneko-directory-store-'));
    const context=await playwright.chromium.launchPersistentContext(temporary,{headless:true});
    try{await use(context);}finally{
        await context.close();
        const parent=path.resolve(os.tmpdir()),resolved=path.resolve(temporary);
        if(path.dirname(resolved)!==parent||!path.basename(resolved).startsWith('scriptneko-directory-store-'))throw Error('Unsafe test cleanup path');
        await fs.rm(resolved,{recursive:true,force:true});
    }
}});
const source=path.resolve(__dirname,'../static/game-directory-store.js');
const scopeSource=path.resolve(__dirname,'../static/browser-scope.js');
const applicationSource=path.resolve(__dirname,'../static/editor-game-application.js');
const origin='http://127.0.0.1:20390';
async function load(page){await page.addScriptTag({path:source});}
async function fixture(page){
    await page.route(origin+'/**',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><title>Directory capability test</title>'}));
    await page.goto(origin+'/directory-capability');await load(page);
}

test('a structured-cloned directory capability survives reload and still identifies the same directory',async({page})=>{
    await fixture(page);
    const saved=await page.evaluate(async()=>{
        const root=await navigator.storage.getDirectory(),handle=await root.getDirectoryHandle('synthetic-game',{create:true});
        const file=await handle.getFileHandle('inert.txt',{create:true}),writer=await file.createWritable();
        await writer.write('Synthetic fixture, never a game.');await writer.close();
        const store=ScriptNekoGameDirectoryStore.create({indexedDB,key:'scriptneko:game-directory:v1:["installation","account","1","project"]'});
        return {empty:await store.get(),selected:(await store.set(handle)).permission};
    });
    expect(saved).toEqual({empty:null,selected:'granted'});
    await page.reload();await load(page);
    expect(await page.evaluate(async()=>{
        const store=ScriptNekoGameDirectoryStore.create({indexedDB,key:'scriptneko:game-directory:v1:["installation","account","1","project"]'});
        const selected=await store.get(),root=await navigator.storage.getDirectory(),same=await root.getDirectoryHandle('synthetic-game');
        return {same:await selected.handle.isSameEntry(same),permission:selected.permission,
            content:await(await(await selected.handle.getFileHandle('inert.txt')).getFile()).text()};
    })).toEqual({same:true,permission:'granted',content:'Synthetic fixture, never a game.'});
});

test('scope isolates accounts, installations and projects; forgetting one does not remove another',async({page})=>{
    await fixture(page);
    expect(await page.evaluate(async()=>{
        const root=await navigator.storage.getDirectory(),one=await root.getDirectoryHandle('one',{create:true}),two=await root.getDirectoryHandle('two',{create:true});
        const key=scope=>'scriptneko:game-directory:v1:'+JSON.stringify(scope);
        const a=ScriptNekoGameDirectoryStore.create({indexedDB,key:key(['installation','account','1','project'])});
        const b=ScriptNekoGameDirectoryStore.create({indexedDB,key:key(['installation','account','2','project'])});
        const c=ScriptNekoGameDirectoryStore.create({indexedDB,key:key(['installation','account','1','other-project'])});
        const d=ScriptNekoGameDirectoryStore.create({indexedDB,key:key(['other-installation','account','1','project'])});
        await a.set(one);await b.set(two);
        const isolated=[(await a.get()).handle.name,(await b.get()).handle.name,await c.get(),await d.get()];
        await a.clear();return {isolated,cleared:await a.get(),other:(await b.get()).handle.name};
    })).toEqual({isolated:['one','two',null,null],cleared:null,other:'two'});
});

test('restoring prompt, revoked or stale permission never requests access or drops the remembered handle',async({page})=>{
    await fixture(page);
    expect(await page.evaluate(async()=>{
        const root=await navigator.storage.getDirectory(),handle=await root.getDirectoryHandle('revocable',{create:true});
        const store=ScriptNekoGameDirectoryStore.create({indexedDB,key:'permission-fixture'});await store.set(handle);
        const descriptor=Object.getOwnPropertyDescriptor(FileSystemHandle.prototype,'queryPermission');
        const request=Object.getOwnPropertyDescriptor(FileSystemHandle.prototype,'requestPermission');
        let state='prompt',requests=0;
        Object.defineProperty(FileSystemHandle.prototype,'queryPermission',{configurable:true,value:async()=>{
            if(state==='stale')throw new DOMException('Synthetic removed directory','NotFoundError');return state;
        }});
        Object.defineProperty(FileSystemHandle.prototype,'requestPermission',{configurable:true,value:async()=>{requests++;throw Error('Must not request permission');}});
        try{
            const prompt=await store.get();state='denied';const denied=await store.get();state='stale';const stale=await store.get();
            state='granted';const granted=await store.get();
            return {prompt:prompt.permission,denied:denied.permission,stale:stale.permission,granted:granted.permission,
                requests,same:await granted.handle.isSameEntry(handle)};
        }finally{
            Object.defineProperty(FileSystemHandle.prototype,'queryPermission',descriptor);
            Object.defineProperty(FileSystemHandle.prototype,'requestPermission',request);
        }
    })).toEqual({prompt:'prompt',denied:'denied',stale:'denied',granted:'granted',requests:0,same:true});
});

test('failed persistence reports failure and keeps the previous capability',async({page})=>{
    await fixture(page);
    expect(await page.evaluate(async()=>{
        const root=await navigator.storage.getDirectory(),handle=await root.getDirectoryHandle('retained',{create:true});
        const store=ScriptNekoGameDirectoryStore.create({indexedDB,key:'atomic-fixture'});await store.set(handle);
        // This has the required interface but cannot be structured-cloned. Real IDB must reject it.
        const uncloneable={kind:'directory',name:'invalid',getDirectoryHandle(){},getFileHandle(){},isSameEntry(){},async queryPermission(){return 'granted';}};
        let failure;try{await store.set(uncloneable);}catch(error){failure=error.code;}
        const after=(await store.get()).handle;
        const put=IDBObjectStore.prototype.put;
        IDBObjectStore.prototype.put=function(){throw new DOMException('Synthetic quota exhaustion','QuotaExceededError');};
        let quota;try{await store.set(handle);}catch(error){quota=error.code;}finally{IDBObjectStore.prototype.put=put;}
        return {failure,quota,same:await after.isSameEntry(handle),retained:(await store.get()).handle.name};
    })).toEqual({failure:'directory_store_failed',quota:'directory_store_failed',same:true,retained:'retained'});
});

test('malformed saved records fail visibly and remain available for explicit forgetting',async({page})=>{
    await fixture(page);
    expect(await page.evaluate(async()=>{
        const store=ScriptNekoGameDirectoryStore.create({indexedDB,key:'malformed-fixture'});await store.clear();
        await new Promise((resolve,reject)=>{
            const opening=indexedDB.open('scriptneko-game-directories',1);opening.onerror=()=>reject(opening.error);
            opening.onsuccess=()=>{const db=opening.result,tx=db.transaction('directories','readwrite');
                tx.objectStore('directories').put({version:99,handle:'untrusted-path'},'malformed-fixture');
                tx.oncomplete=()=>{db.close();resolve();};tx.onabort=()=>{db.close();reject(tx.error);};};
        });
        let failure;try{await store.get();}catch(error){failure=error.code;}
        await store.clear();return {failure,empty:await store.get()};
    })).toEqual({failure:'directory_store_invalid',empty:null});
});

test('queued changes finish in invocation order and an invalid capability cannot poison later operations',async({page})=>{
    await fixture(page);
    expect(await page.evaluate(async()=>{
        const root=await navigator.storage.getDirectory(),handle=await root.getDirectoryHandle('ordered',{create:true});
        const store=ScriptNekoGameDirectoryStore.create({indexedDB,key:'ordered-fixture'});
        let invalid;try{await store.set({kind:'file',name:'not-a-directory'});}catch(error){invalid=error.code;}
        const save=store.set(handle),read=store.get(),clear=store.clear(),empty=store.get();
        return {invalid,saved:(await save).handle.name,read:(await read).handle.name,cleared:await clear,empty:await empty};
    })).toEqual({invalid:'directory_store_invalid',saved:'ordered',read:'ordered',cleared:undefined,empty:null});
});

async function mountBrowserApplication(page,{permission='granted'}={}){
    await fixture(page);
    await page.setContent(`<!doctype html><meta name="scriptneko-installation-id" content="fixture-installation"><meta name="scriptneko-user-id" content="1">
        <div id="game-apply"><button id="game-apply-toggle">Apply</button><section id="game-apply-menu" hidden>
        <span id="game-apply-folder-name"></span><button id="game-apply-folder">Choose folder</button>
        <input id="game-apply-backup" type="checkbox" checked><button id="game-apply-confirm">Apply</button>
        <label><input id="game-apply-images" type="checkbox" checked>Include localized images</label><small id="game-apply-images-help" hidden></small>
        <label id="game-apply-launch-option"><input id="game-apply-launch" type="checkbox">Run game</label>
        <button id="game-apply-recover" hidden>Recover</button><output id="game-apply-status"></output></section></div>
        <div id="game-apply-meter" hidden><progress id="game-apply-progress"></progress><span id="game-apply-progress-text"></span><button id="game-apply-cancel" hidden></button></div>`);
    await page.addScriptTag({path:scopeSource});await page.addScriptTag({path:applicationSource});
    await page.evaluate(async permission=>{
        const project='a'.repeat(32),root=await navigator.storage.getDirectory(),handle=await root.getDirectoryHandle('remembered-game',{create:true});
        const key=ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.editor(document,project),'game-directory',1);
        await ScriptNekoGameDirectoryStore.create({indexedDB,key}).set(handle);
        const state=window.directoryFixture={inspect:0,applied:0,requests:0,pickers:0,startIn:null,permission,key};
        Object.defineProperty(FileSystemHandle.prototype,'queryPermission',{configurable:true,value:async()=>state.permission});
        Object.defineProperty(FileSystemHandle.prototype,'requestPermission',{configurable:true,value:async()=>{state.requests++;state.permission='granted';return 'granted';}});
        window.showDirectoryPicker=async options=>{
            state.pickers++;
            const remembered=await ScriptNekoGameDirectoryStore.create({indexedDB,key}).get();
            state.startIn=!!options.startIn&&await options.startIn.isSameEntry(remembered.handle);
            return root.getDirectoryHandle('replacement-'+state.pickers,{create:true});
        };
        const plan={schema_version:1,project_id:project,source_import_id:'b'.repeat(32),fingerprint:'c'.repeat(64),
            files:[{name:'inert.dat',path:'inert.dat',size:1,sha256:'d'.repeat(64)}]};
        const ready={import_id:'e'.repeat(32),source_import_id:plan.source_import_id,state:'ready',outputs:[],project:{id:project},selection:{include_images:true}};
        window.ScriptNekoGameApplication={create:()=>({
            async inspect(){state.inspect++;return {pending:false};},
            async apply(){state.applied++;return {status:'completed',changed:0,backup:true};}
        })};
        window.ScriptNekoNativeGameExport={createClient:()=>({async prepare(_project,_operation,options){ready.selection.include_images=options.include_images;return ready;},async wait(){return ready;},downloads(){return [];}})};
        window.sha256={create(){}};
        window.directoryFixtureView=ScriptNekoEditorGameApplication.mount({document,window,projectId:project,
            api:{async request(){return structuredClone(plan);},operationId:()=>'e'.repeat(32)},translate:key=>key});
    },permission);
    await page.locator('#game-apply-toggle').click();
    await expect(page.locator('#game-apply-folder-name')).toHaveText('remembered-game');
    await expect(page.locator('#game-apply-launch')).not.toBeChecked();await expect(page.locator('#game-apply-launch')).toBeDisabled();
}

test('browser apply restores the saved folder, starts its picker there, and preserves the old selection after persistence failure',async({page})=>{
    await mountBrowserApplication(page);
    await expect.poll(()=>page.evaluate(()=>directoryFixture.inspect)).toBe(1);
    expect(await page.evaluate(()=>({pickers:directoryFixture.pickers,requests:directoryFixture.requests}))).toEqual({pickers:0,requests:0});
    await page.locator('#game-apply-folder').click();
    await expect(page.locator('#game-apply-folder-name')).toHaveText('replacement-1');
    expect(await page.evaluate(()=>directoryFixture.startIn)).toBe(true);
    await page.evaluate(()=>{
        window.directoryFixtureOriginalPut=IDBObjectStore.prototype.put;
        IDBObjectStore.prototype.put=function(){throw new DOMException('Synthetic quota failure','QuotaExceededError');};
    });
    try{
        await page.locator('#game-apply-folder').click();
        await expect(page.locator('#game-apply-status')).toHaveText('gameApply.rememberFailed');
        await expect(page.locator('#game-apply-folder-name')).toHaveText('replacement-1');
    }finally{await page.evaluate(()=>{IDBObjectStore.prototype.put=window.directoryFixtureOriginalPut;});}
    expect(await page.evaluate(async()=>({stored:(await ScriptNekoGameDirectoryStore.create({indexedDB,key:directoryFixture.key}).get()).handle.name,
        inspect:directoryFixture.inspect,requests:directoryFixture.requests}))).toEqual({stored:'replacement-1',inspect:2,requests:0});
});

test('browser apply never requests restored prompt permission until an explicit Apply click',async({page})=>{
    await mountBrowserApplication(page,{permission:'prompt'});
    await expect(page.locator('#game-apply-status')).toHaveText('gameApply.permission');
    expect(await page.evaluate(()=>({inspect:directoryFixture.inspect,requests:directoryFixture.requests,pickers:directoryFixture.pickers})))
        .toEqual({inspect:0,requests:0,pickers:0});
    await page.locator('#game-apply-confirm').click();
    await expect(page.locator('#game-apply-status')).toHaveText('gameApply.noChanges');
    expect(await page.evaluate(()=>({inspect:directoryFixture.inspect,requests:directoryFixture.requests,applied:directoryFixture.applied})))
        .toEqual({inspect:1,requests:1,applied:1});
});
