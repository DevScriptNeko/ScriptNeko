'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {chooseFile,readCatalog}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20420';
const row=(page,key)=>page.locator('#file-list').getByRole('button',{name:key,exact:true,includeHidden:true});

async function start(page,width){
    await page.setViewportSize({width,height:width===390?844:900});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    // Seed through the authenticated request context. Opening an unrelated
    // editor first interrupts its startup requests during navigation on WebKit.
    const login=await page.request.get(origin+'/__fixture_login');
    expect(login.status()).toBe(200);
    const token=(await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
    const prepared=await page.request.post(origin+'/__fixture_queries',{headers:{'X-CSRF-Token':token},data:{}});
    expect(prepared.status()).toBe(200);
    expect((await prepared.json()).fixture).toBe(true);
    await page.goto(origin+'/editor/QueryFixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await chooseFile(page,'a.json');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    const files=await readCatalog(page),requests=[];
    const observe=request=>{if(request.method()==='GET'&&new URL(request.url()).pathname.endsWith('/files'))requests.push(request.url());};
    page.on('request',observe);
    return {errors,files,requests,stop:()=>page.off('request',observe)};
}
async function openFiles(page){
    const toggle=page.locator('#mobile-files-toggle');
    if(await toggle.isVisible()&&await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();
}
async function active(page,key){
    await expect(row(page,key)).toHaveAttribute('aria-pressed','true');
    await expect(row(page,key)).toHaveClass(/(?:^| )active(?: |$)/);
    for(const other of ['a.json',"Bob's.json",'pages.json'].filter(value=>value!==key)){
        await expect(row(page,other)).toHaveAttribute('aria-pressed','false');
        await expect(row(page,other)).not.toHaveClass(/(?:^| )active(?: |$)/);
    }
}
function gate(){
    let resolve,released=false;const promise=new Promise(done=>resolve=done);
    const release=()=>{if(released)return;released=true;clearTimeout(timer);resolve();};
    const timer=setTimeout(release,20000);
    return {promise,release,get released(){return released;}};
}
async function heldRead(page,documentId,{fail=false}={}){
    const blocked=gate();let held=false,finished=false;
    await page.route('**/documents/'+documentId+'/entries?*',async route=>{
        const response=await route.fetch();expect(response.status()).toBe(200);held=true;
        await blocked.promise;
        try{await route.fulfill(fail?{status:503,json:{success:false,error:'Synthetic selection read failure'}}:{response});}
        finally{finished=true;}
    },{times:1});
    return {promise:blocked.promise,release:blocked.release,get released(){return blocked.released;},get held(){return held;},get finished(){return finished;}};
}
async function sameRows(handles){for(const handle of handles)expect(await handle.evaluate(node=>node.isConnected)).toBe(true);}

for(const width of [1440,390]){
    test('known file selection immediately updates its existing row while entries are pending at '+width+'px',async({page})=>{
        const state=await start(page,width),bob=state.files.find(file=>file.file_key==="Bob's.json"),hold=await heldRead(page,bob.document_id);
        await openFiles(page);const handles=await page.locator('#file-list .file-item').elementHandles();
        try{
            await row(page,"Bob's.json").click();await expect.poll(()=>hold.held).toBe(true);
            expect(hold.released).toBe(false);await active(page,"Bob's.json");
            await sameRows(handles);await expect(row(page,"Bob's.json")).toBeFocused();
            expect(state.requests).toEqual([]);await expect(page.locator('#placeholder-area')).toContainText('Loading');
            hold.release();await expect(page.locator('#src-ta')).toContainText('Beta first');
            await sameRows(handles);await active(page,"Bob's.json");expect(state.requests).toEqual([]);
            if(width===1440)await expect(row(page,"Bob's.json")).toBeFocused();
            else await expect(page.locator('#mobile-files-toggle')).toHaveAttribute('aria-expanded','false');
            expect(state.errors).toEqual([]);
        }finally{hold.release();await page.unrouteAll({behavior:'wait'});state.stop();}
    });

    test('a late B file response cannot replace the newer C selection at '+width+'px',async({page})=>{
        const state=await start(page,width),bob=state.files.find(file=>file.file_key==="Bob's.json"),hold=await heldRead(page,bob.document_id);
        await openFiles(page);const handles=await page.locator('#file-list .file-item').elementHandles();
        try{
            await row(page,"Bob's.json").click();await expect.poll(()=>hold.held).toBe(true);await active(page,"Bob's.json");
            await chooseFile(page,'pages.json');await active(page,'pages.json');
            await expect(page.locator('#src-ta')).toContainText('Paged source 0');await expect(page.locator('#meta-key')).toHaveText('p0');
            expect(hold.released).toBe(false);
            hold.release();await page.unrouteAll({behavior:'wait'});await expect.poll(()=>hold.finished).toBe(true);
            await active(page,'pages.json');await expect(page.locator('#src-ta')).toContainText('Paged source 0');
            await expect(page.locator('#meta-key')).toHaveText('p0');await sameRows(handles);
            expect(state.requests).toEqual([]);expect(state.errors).toEqual([]);
        }finally{hold.release();await page.unrouteAll({behavior:'wait'});state.stop();}
    });

    test('a failed B read keeps B selected and permits recovery to A at '+width+'px',async({page})=>{
        const state=await start(page,width),bob=state.files.find(file=>file.file_key==="Bob's.json"),hold=await heldRead(page,bob.document_id,{fail:true});
        await openFiles(page);const handles=await page.locator('#file-list .file-item').elementHandles();
        try{
            await row(page,"Bob's.json").click();await expect.poll(()=>hold.held).toBe(true);await active(page,"Bob's.json");
            hold.release();
            const failure=page.locator('#placeholder-area');
            await expect(failure.locator('strong')).toHaveText("Bob's.json");
            await expect(failure).toContainText('Could not load this file.');
            await expect(failure).not.toContainText('Synthetic selection read failure');
            await expect(failure.getByRole('button',{name:'Retry',exact:true})).toBeVisible();
            await active(page,"Bob's.json");await sameRows(handles);expect(state.requests).toEqual([]);
            await chooseFile(page,'a.json');await active(page,'a.json');await expect(page.locator('#src-ta')).toContainText('Alpha first');
            await sameRows(handles);expect(state.requests).toEqual([]);expect(state.errors).toEqual([]);
        }finally{hold.release();await page.unrouteAll({behavior:'wait'});state.stop();}
    });

    test('returning to A restores its unsaved draft without refetching the catalogue at '+width+'px',async({page})=>{
        const state=await start(page,width),a=state.files.find(file=>file.file_key==='a.json'),blocked=gate();let writing=false;
        await page.route('**/documents/'+a.document_id+'/entries/*',async route=>{
            if(route.request().method()!=='PATCH')return route.continue();
            writing=true;await blocked.promise;
            if(!page.isClosed())await route.abort('failed');
        });
        try{
            const draft='Unsaved selection draft '+width;
            await page.locator('#tgt-ta').fill(draft);
            await chooseFile(page,"Bob's.json");await expect.poll(()=>writing).toBe(true);await active(page,"Bob's.json");
            await expect(page.locator('#src-ta')).toContainText('Beta first');
            await chooseFile(page,'a.json');await active(page,'a.json');
            await expect(page.locator('#src-ta')).toContainText('Alpha first');await expect(page.locator('#tgt-ta')).toHaveValue(draft);
            expect(blocked.released).toBe(false);expect(state.requests).toEqual([]);expect(state.errors).toEqual([]);
        }finally{
            // pagehide flushes the draft again. Keep the write blocked and its
            // page-scoped route installed until the editor is closed.
            try{await page.close({runBeforeUnload:false});}
            finally{blocked.release();state.stop();}
        }
    });
}
