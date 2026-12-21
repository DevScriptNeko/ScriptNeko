'use strict';
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');

test('project translator owns its destination through lost ACK, then actual pause and resume leave another project running',async({page,browserName})=>{
    // Seven real project visits and two reloads each fetch the editor again
    // with routing enabled. Keep the individual state and ACK checks bounded.
    if(browserName==='webkit')test.setTimeout(150000);
    await page.setViewportSize({width:360,height:800});
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await handleDialogs(page, dialog=>dialog.accept());
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/');
    await page.waitForFunction(()=>Object.keys(window.__projectsCache || {}).length>0);
    const importProject=({name,prefix})=>page.evaluate(async({bytes,name,prefix})=>{
        const folder=prefix+crypto.randomUUID().replace(/-/g,'');
        const form=new FormData();form.set('name',name);form.set('folder',folder);
        form.set('upload_id',crypto.randomUUID().replace(/-/g,''));
        form.set('file',new Blob([new Uint8Array(bytes)],{type:'application/zip'}),'synthetic.zip');
        return (await scriptNekoApi.request('/api/v1/projects/imports',{method:'POST',body:form})).project;
    },{bytes:[...zip],name,prefix});
    const openProject=async project=>{
        await page.goto(origin+'/editor/'+encodeURIComponent(project.folder)+'/?project_id='+project.id+'#tab=translator');
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','translator');
        await expect(page.locator('#v3-translator-files')).toHaveAttribute('aria-busy','false');
    };
    const primary=()=>page.locator('#v3-translator-primary');
    const clickPrimary=async()=>{
        await expect(primary()).toBeEnabled();
        await primary().click();
        if(await page.locator('#v3-translator-start-dialog').isVisible())await page.locator('#v3-translator-start-confirm').click();
    };
    const current=project=>page.evaluate(async id=>(await scriptNekoApi.request('/api/v1/projects/'+id+'/translation-job?file_key=dialogue.json')).job,project.id);
    const metadata=project=>page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id),project.id);
    const startAndWaitForReceipt=async project=>{
        // The job can be queued before the browser has received the final
        // manifest ACK. Navigating then leaves a pending command in storage
        // and correctly disables controls in the other project.
        const [receipt]=await Promise.all([
            page.waitForResponse(async response=>{
                const request=response.request();
                return request.method()==='POST'&&response.url()===origin+'/api/v1/job-queue/start'&&
                    request.postDataJSON().project_id===project.id&&
                    (!response.ok()||(await response.json()).state!=='pending');
            },{timeout:10000}),
            clickPrimary()
        ]);
        expect(receipt.status()).toBe(200);
        expect(await receipt.json()).toMatchObject({success:true,state:'completed',project_id:project.id,
            operation_id:receipt.request().postDataJSON().operation_id});
        await expect(page.locator('#v3-translator-pending')).toBeHidden();
        await expect(primary()).toHaveText('Pause translation');
        await expect(primary()).toBeEnabled();
        await expect.poll(async()=> (await current(project))?.state).toBe('queued');
    };
    let selected,other;
    try {
        selected=await importProject({name:'Scoped selected',prefix:'ScopedSelected-'});
        await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/finalize',{json:{templates:['fixture']}}),selected.id);
        other=await importProject({name:'Scoped other',prefix:'ScopedOther-'});
        await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/finalize',{json:{templates:['fixture']}}),other.id);
        await openProject(selected);
        let initial=null,startRequests=0;
        await page.route('**/api/v1/job-queue/start',async route=>{
            startRequests++;initial=route.request().postDataJSON();
            const response=await route.fetch();expect(response.status()).toBe(200);
            expect((await response.json()).project_id).toBe(selected.id);
            await route.abort('connectionfailed');
        },{times:1});
        await clickPrimary();
        await expect(page.locator('#v3-translator-pending')).toBeVisible();
        await expect(page.locator('#v3-translator-pending')).toContainText('project and identity remain fixed');
        expect(initial.project_id).toBe(selected.id);
        expect(await current(other)).toBeNull();expect(await current(selected)).toBeNull();
        await page.reload();await expect(primary()).toHaveText('Continue confirmed scope');
        const before=startRequests;
        await page.route('**/api/v1/job-queue/start',async route=>{startRequests++;await route.continue();});
        await openProject(other);
        await expect(page.locator('#v3-translator-pending')).toContainText('another project');
        await expect(primary()).toBeDisabled();
        expect(startRequests).toBe(before);expect(await current(other)).toBeNull();
        await openProject(selected);
        await page.route('**/api/v1/job-queue/start',async route=>{
            expect(route.request().postDataJSON()).toEqual(initial);await route.fallback();
        },{times:1});
        await startAndWaitForReceipt(selected);
        expect(await current(other)).toBeNull();
        await openProject(other);await expect(primary()).toBeEnabled();await startAndWaitForReceipt(other);
        await openProject(selected);await expect(primary()).toHaveText('Pause translation');
        let pauseCommand=null,pauseRequests=0;
        await page.route('**/api/v1/job-queue/pause',async route=>{
            pauseRequests++;pauseCommand=route.request().postDataJSON();
            const response=await route.fetch();expect(response.status()).toBe(200);
            expect((await response.json()).project_id).toBe(selected.id);
            await route.abort('connectionfailed');
        },{times:1});
        await clickPrimary();
        await expect.poll(async()=> (await current(selected))?.state).toBe('paused');
        expect((await current(other)).state).toBe('queued');
        await expect(page.locator('#v3-translator-pending')).toContainText('pause response was not confirmed');
        expect(pauseCommand.project_id).toBe(selected.id);expect((await metadata(selected)).status).toBe('active');
        await page.reload();await expect(primary()).toHaveText('Confirm pending pause');
        await page.route('**/api/v1/job-queue/pause',async route=>{
            pauseRequests++;expect(route.request().postDataJSON()).toEqual(pauseCommand);await route.continue();
        });
        const pauseBefore=pauseRequests;
        await openProject(other);
        await expect(page.locator('#v3-translator-pending')).toContainText('another project');
        await expect(primary()).toBeDisabled();
        expect(pauseRequests).toBe(pauseBefore);expect((await current(other)).state).toBe('queued');
        expect((await metadata(other)).status).toBe('active');
        await openProject(selected);
        // The queue pause ACK precedes the separate project status update.
        const [paused]=await Promise.all([
            page.waitForResponse(r=>r.request().method()==='PATCH'&&r.url()===origin+'/api/v1/projects/'+selected.id+'/status',{timeout:10000}),
            clickPrimary()
        ]);
        expect(paused.status()).toBe(200);
        await expect(page.locator('#v3-translator-pending')).toBeHidden();
        expect((await metadata(selected)).status).toBe('paused');
        // A running provider call exposes a boolean stop request in the real jobs DTO.
        const stoppingProjection=async route=>{
            const response=await route.fetch(),snapshot=await response.json();
            for(const job of snapshot.items){job.state='running';job.cancel_requested=true;}
            await route.fulfill({response,json:snapshot});
        };
        await page.route('**/api/v1/jobs?**',stoppingProjection);
        await page.locator('#v3-translator-refresh').click();
        await expect(primary()).toHaveText('Pausing…');await expect(primary()).toBeDisabled();
        await page.unroute('**/api/v1/jobs?**',stoppingProjection);
        await page.locator('#v3-translator-refresh').click();
        await expect(primary()).toHaveText('Resume translation');await startAndWaitForReceipt(selected);
        expect((await current(other)).state).toBe('queued');
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    } finally {
        for(const project of [selected,other].filter(Boolean))await page.evaluate(async id=>{
            const job=(await scriptNekoApi.request('/api/v1/projects/'+id+'/translation-job?file_key=dialogue.json')).job;
            if(job&&job.state!=='cancelled')await scriptNekoApi.request('/api/v1/jobs/'+job.id+'/cancel',{
                json:{revision:job.revision,operation_id:scriptNekoApi.operationId(),confirm_retry:false}});
            await scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',json:{delete_folder:true},responseType:'empty'});
        },project.id);
    }
});
