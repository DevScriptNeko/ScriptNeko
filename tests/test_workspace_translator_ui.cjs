'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {installTransport}=require('./editor_ui_transport.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20245';
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
const pageErrors=new WeakMap();
test.beforeEach(async({page})=>{await installTransport(page);pageErrors.set(page,editorPageErrors(page,origin));});
test.afterEach(async({page})=>{expect(pageErrors.get(page)).toEqual([]);});
async function clickProjectControl(page) {
    await page.locator('#v3-translator-primary').click();
    if(await page.locator('#v3-translator-start-dialog').isVisible())await page.locator('#v3-translator-start-confirm').click();
}
async function answerConfirmation(page,accepted) {
    await expect(page.locator('.sn-confirm-dialog')).toBeVisible();
    await page.locator('.sn-confirm-dialog .sn-dialog-actions button').nth(accepted?1:0).click();
}
async function login(page,user=1,project=null) {
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    expect((await page.request.get(origin+'/__fixture_login?user='+user,{maxRedirects:0})).status()).toBe(302);
    await page.goto(project?origin+'/editor/'+encodeURIComponent(project.folder)+'/?project_id='+project.id:origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
}
// Editor readiness precedes the optional, deferred native overlay request.
// Finish that request before a reload or removal of the temporary project.
async function withOverlayPreparation(page, navigate) {
    const prepared=page.waitForResponse(r=>r.request().method()==='POST'&&r.url().startsWith(origin+'/api/v1/projects/')&&r.url().endsWith('/local-devices/native-prepare'));
    await navigate();
    const response=await prepared;
    expect(response.url()).toBe(origin+'/api/v1/projects/'+await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID)+'/local-devices/native-prepare');
    // The local native service is unavailable on the Linux runner.
    expect([200,503]).toContain(response.status());
    expect(await response.finished()).toBeNull();
}
async function importProject(page,name) {
    return page.evaluate(async({bytes,name})=>{
        const form=new FormData();form.set('name',name);form.set('folder','WorkspaceTranslator-'+crypto.randomUUID().replace(/-/g,''));
        form.set('upload_id',crypto.randomUUID().replace(/-/g,''));form.set('file',new Blob([new Uint8Array(bytes)],{type:'application/zip'}),'synthetic.zip');
        return (await scriptNekoApi.request('/api/v1/projects/imports',{method:'POST',body:form})).project;
    },{bytes:[...zip],name});
}
async function finalize(page,project) {await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/finalize',{json:{templates:['fixture']}}),project.id);}
async function cleanup(page,projects) {
    for(const project of projects.filter(Boolean))await page.evaluate(async id=>{
        const scope=await scriptNekoApi.request('/api/v1/job-queue/pause-scope?project_id='+id);
        if(scope.pending_starts)await scriptNekoApi.request('/api/v1/job-queue/pause',{json:{project_id:id,revision:scope.revision,operation_id:scriptNekoApi.operationId()}});
        const jobs=await scriptNekoApi.request('/api/v1/jobs?project_id='+id+'&per_page=100');
        if(jobs.total>100)throw new Error('Cleanup exceeds the explicitly bounded synthetic scenario');
        for(const job of jobs.items)if(job.state!=='cancelled')await scriptNekoApi.request('/api/v1/jobs/'+job.id+'/cancel',{json:{revision:job.revision,operation_id:scriptNekoApi.operationId(),confirm_retry:false}});
        await scriptNekoApi.request('/__fixture_translator_stop_workers',{json:{project_id:id}});
        await scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',json:{delete_folder:true},responseType:'empty'});
    },project.id);
}
async function openProject(page,project) {
    await page.goto(origin+'/editor/'+encodeURIComponent(project.folder)+'/?project_id='+project.id+'#tab=translator');
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab','translator');
    await expect(page.locator('#v3-translator-files')).toHaveAttribute('aria-busy','false');
    await expect(page.locator('#v3-translator-files [data-file-key="dialogue.json"]')).toBeVisible();
}
const job=(page,id)=>page.evaluate(async id=>(await scriptNekoApi.request('/api/v1/projects/'+id+'/translation-job?file_key=dialogue.json')).job,id);
const metadata=(page,id)=>page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id),id);

test('file action menu stays square, centered and keyboard operable in light/dark layouts',async({page},info)=>{
    // Let the first editor complete its polling handshake before replacing it.
    // A cancelled join can leave the next editor waiting for a reconnect.
    await withOverlayPreparation(page,()=>login(page));
    await translationReady(page);
    const project=await importProject(page,'Menu layout regression');
    try{
        await finalize(page,project);
        await withOverlayPreparation(page,()=>openProject(page,project));
        await translatorStartup(page);
        const menuTrigger=page.locator('#v3-translator-file-rows tr[data-file-key="dialogue.json"] .v3-translator-more>summary');
        await menuTrigger.focus();
        await expect(menuTrigger).toBeFocused();
        await page.evaluate(()=>document.dispatchEvent(new CustomEvent('i18n:changed')));
        await expect(menuTrigger).toBeFocused();
        for(const theme of ['light','dark'])for(const width of [1440,1280,390,320]){
            await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            const row=page.locator('#v3-translator-file-rows tr[data-file-key="dialogue.json"]'),trigger=row.locator('.v3-translator-more>summary'),icon=trigger.locator('svg');
            await expect(trigger).toBeVisible();await expect(icon).toHaveCount(1);await expect(icon.locator('circle')).toHaveCount(3);await expect(trigger).toHaveText('');
            const {buttonBox,iconBox,cell}=await trigger.evaluate(node=>({buttonBox:node.getBoundingClientRect().toJSON(),iconBox:node.querySelector('svg').getBoundingClientRect().toJSON(),cell:node.closest('td').getBoundingClientRect().toJSON()}));
            expect(buttonBox.width).toBeCloseTo(width<=1024?44:36,1);expect(buttonBox.height).toBeCloseTo(buttonBox.width,1);
            expect(buttonBox.x+buttonBox.width).toBeLessThanOrEqual(cell.x+cell.width+.1);
            expect(Math.abs(buttonBox.x+buttonBox.width/2-iconBox.x-iconBox.width/2)).toBeLessThan(1);
            expect(Math.abs(buttonBox.y+buttonBox.height/2-iconBox.y-iconBox.height/2)).toBeLessThan(1);
            await trigger.press('Space');await expect(row.locator('.v3-translator-more')).toHaveAttribute('open','');
            await expect(row.locator('.v3-translator-more-menu')).toBeVisible();
            await trigger.press('Space');await expect(row.locator('.v3-translator-more')).not.toHaveAttribute('open','');
            // Let the popover finish closing before the next viewport change.
            await expect(row.locator('.v3-translator-more-menu')).toBeHidden();
            await page.screenshot({path:info.outputPath('file-menu-'+theme+'-'+width+'.png')});
        }
    }finally{await cleanup(page,[project]);}
});
async function openRowEditor(page,row) {
    const visible=row.locator('[data-translation-file]');
    if(!await visible.isVisible())await row.locator('summary').click();
    await visible.click();
}
async function addSources(page,id,count,unitsPerFile=1) {
    return page.evaluate(async({id,count,unitsPerFile})=>{
        const {files}=await scriptNekoApi.request('/__fixture_translator_sources',{json:{project_id:id,count,...(unitsPerFile===1?{}:{units_per_file:unitsPerFile})}});
        const result=await scriptNekoApi.request('/api/v1/projects/'+id+'/document-sync',{json:{sources:files.map(source_key=>({source_key}))}});
        if(result.results.length!==count||result.results.some(item=>item.status!=='synchronized'))throw new Error('The synthetic sources were not accepted through the canonical document sync');
        return files;
    },{id,count,unitsPerFile});
}
async function fileJob(page,id,file) {return page.evaluate(({id,file})=>scriptNekoApi.request('/api/v1/projects/'+id+'/translation-job?'+new URLSearchParams({file_key:file})),{id,file});}
async function createAttemptHistory(page,id,sources) {
    return page.evaluate(async({id,sources})=>{
        const histories={};
        for(const [file,count]of sources) {
            await scriptNekoApi.request('/api/v1/projects/'+id+'/translation-jobs',{json:{file_key:file,previous_job_id:null,revision:null,operation_id:scriptNekoApi.operationId(),action:'create',confirm_retry:false}});
            histories[file]=await scriptNekoApi.request('/__fixture_translator_attempts',{json:{project_id:id,file_key:file,count}});
        }
        return histories;
    },{id,sources});
}

async function seedBatchStates(page,id,states,{file='scene-00.json',recordRaw=true}={}) {
    return page.evaluate(({id,states,file,recordRaw})=>scriptNekoApi.request('/__fixture_translator_batch_history',
        {json:{project_id:id,file_key:file,states,...(recordRaw?{}:{record_raw:false})}}),{id,states,file,recordRaw});
}

async function translationHints(page,id,{file='scene-00.json',count=1,area='logs'}={}) {
    return page.evaluate(({id,file,count,area})=>scriptNekoApi.request('/__fixture_translator_hints',
        {json:{project_id:id,file_key:file,count,area}}),{id,file,count,area});
}
async function translationReady(page) {
    // A single join ACK is allowed 5s after the connection is established.
    // Wait across transport setup and a possible reconnect, and report which
    // project actually joined if the handshake never completes.
    const projectId=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
    await expect.poll(()=>page.evaluate(()=>{
        const live=window.ScriptNekoTranslationLive,probe=window.scriptNekoTransportProbe;
        let ready=false;
        if(live){const remove=live.subscribe(status=>{ready=status.ready;});remove();}
        return {ready,project:live?.projectId,joined:probe?.join()?.project_id,connected:probe?.socket()?.connected};
    }),{timeout:15000}).toEqual({ready:true,project:projectId,joined:projectId,connected:true});
}
function translationReadCounts(page,id) {
    const counts={logs:0,snapshots:0,private:0};
    page.on('request',request=>{
        const url=new URL(request.url());
        if(url.pathname==='/api/v1/projects/'+id+'/translation-batches')counts.logs++;
        if(url.pathname==='/api/v1/jobs'&&url.searchParams.get('project_id')===id)counts.snapshots++;
        if(/\/api\/v1\/jobs\/[^/]+\/(batches|attempts)\//.test(url.pathname))counts.private++;
    });return counts;
}
async function translatorStartup(page) {
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await translationReady(page);
    // Joining can enqueue an immediate catalogue refresh while both regions
    // are briefly idle. Complete an explicit read before operating on a row.
    await settledTranslationReads(page);
    const feed=page.waitForResponse(response=>new URL(response.url()).pathname.endsWith('/translation-batches')&&response.request().method()==='GET');
    await page.locator('#v3-translator-refresh').click();
    expect((await feed).status()).toBe(200);
    await settledTranslationReads(page);
}
async function settledTranslationReads(page) {
    await expect(page.locator('#v3-translator-files')).toHaveAttribute('aria-busy','false');
    await expect(page.locator('#v3-translator-log-entries')).toHaveAttribute('aria-busy','false');
}

async function prepareBatches(page,project,states,{batchSize=2}={}) {
    await addSources(page,project.id,1,states.length*batchSize);
    return page.evaluate(async({id,states,batchSize})=>{
        const configuration=await scriptNekoApi.request('/api/v1/projects/'+id+'/configuration');
        await scriptNekoApi.request('/api/v1/projects/'+id+'/configuration',{method:'PATCH',json:{revision:configuration.revision,
            characters:[{id:'1'.repeat(32),name:'Setsuna',gender:'F',desc:'',aliases:[],speakers:['Setsuna-file'],external_refs:[]},
                {id:'2'.repeat(32),name:'Karen <literal> 日本語',gender:'F',desc:'',aliases:[],speakers:['Karen-file'],external_refs:[]}]}});
        const global=await scriptNekoApi.request('/api/v1/settings/global');
        const temporary=await scriptNekoApi.request('/api/v1/settings/global',{method:'PATCH',json:{revision:global.revision,
            operation_id:scriptNekoApi.operationId(),values:{BATCH_SIZE:batchSize}}});
        let receipt;
        try {
            receipt=await scriptNekoApi.request('/api/v1/projects/'+id+'/translation-jobs',{json:{file_key:'scene-00.json',
                previous_job_id:null,revision:null,operation_id:scriptNekoApi.operationId(),action:'create',confirm_retry:false}});
        }finally {
            await scriptNekoApi.request('/api/v1/settings/global',{method:'PATCH',json:{revision:temporary.revision,
                operation_id:scriptNekoApi.operationId(),values:{BATCH_SIZE:global.values.BATCH_SIZE}}});
        }
        return scriptNekoApi.request('/__fixture_translator_batch_history',{json:{project_id:id,file_key:'scene-00.json',states}});
    },{id:project.id,states,batchSize});
}

const batchCard=(page,id)=>page.locator('#v3-translator-log-entries article[data-batch-id="'+id+'"]');
async function openBatch(page,id) {
    const disclosure=batchCard(page,id).locator('details.v3-translator-batch');
    if(!await disclosure.evaluate(node=>node.open))await disclosure.locator('summary.v3-translator-batch-toggle').click();
    await expect(disclosure.locator('table[data-batch-translations]')).toBeVisible();return disclosure;
}
async function openBatchTechnical(page,id) {
    const disclosure=await openBatch(page,id),technical=disclosure.locator('details.v3-translator-batch-technical');
    if(!await technical.evaluate(node=>node.open))await technical.locator('summary').click();return technical;
}

test('translator owns project start and pause receipts across lost ACK, reload and resume; other project stays queued',async({page},testInfo)=>{
    await page.setViewportSize({width:360,height:800});await withOverlayPreparation(page,()=>login(page));
    let selected,other;
    try {
        selected=await importProject(page,'Translator selected');await finalize(page,selected);
        other=await importProject(page,'Translator other');await finalize(page,other);
        await page.evaluate(async id=>{
            const command={project_id:id,operation_id:scriptNekoApi.operationId()};
            for(let step=0;step<5;step++) {const receipt=await scriptNekoApi.request('/api/v1/job-queue/start',{json:command});if(receipt.state!=='pending')return receipt;}
            throw new Error('Synthetic single-file manifest did not finish');
        },other.id);
        await withOverlayPreparation(page,()=>openProject(page,selected));
        let startBody=null;
        await page.route('**/api/v1/job-queue/start',async route=>{
            startBody=route.request().postDataJSON();expect(startBody.project_id).toBe(selected.id);
            expect((await route.fetch()).status()).toBe(200);await route.abort('connectionfailed');
        },{times:1});
        await clickProjectControl(page);
        await expect(page.locator('#v3-translator-pending')).toContainText('project and identity remain fixed');
        expect(await job(page,selected.id)).toBeNull();expect((await job(page,other.id)).state).toBe('queued');
        await settledTranslationReads(page);
        await withOverlayPreparation(page,()=>page.reload());await expect(page.locator('#v3-translator-primary')).toHaveText('Continue confirmed scope');
        await page.route('**/api/v1/job-queue/start',async route=>{expect(route.request().postDataJSON()).toEqual(startBody);await route.continue();},{times:1});
        await clickProjectControl(page);await expect.poll(async()=>(await job(page,selected.id))?.state).toBe('queued');
        let pauseBody=null;
        await page.route('**/api/v1/job-queue/pause',async route=>{
            pauseBody=route.request().postDataJSON();expect(pauseBody.project_id).toBe(selected.id);
            expect((await route.fetch()).status()).toBe(200);await route.abort('connectionfailed');
        },{times:1});
        await expect(page.locator('#v3-translator-primary')).toHaveText('Pause translation');await clickProjectControl(page);
        await expect(page.locator('#v3-translator-pending')).toContainText('pause response was not confirmed');
        expect((await job(page,selected.id)).state).toBe('paused');expect((await metadata(page,selected.id)).status).toBe('active');
        expect((await job(page,other.id)).state).toBe('queued');
        await settledTranslationReads(page);
        await withOverlayPreparation(page,()=>page.reload());await expect(page.locator('#v3-translator-primary')).toHaveText('Confirm pending pause');
        await page.route('**/api/v1/job-queue/pause',async route=>{expect(route.request().postDataJSON()).toEqual(pauseBody);await route.continue();},{times:1});
        // The queue receipt can change the label before the project PATCH commits.
        const paused=page.waitForResponse(r=>r.request().method()==='PATCH'&&r.url()===origin+'/api/v1/projects/'+selected.id+'/status');
        await clickProjectControl(page);await expect(page.locator('#v3-translator-primary')).toHaveText('Resume translation');
        expect((await paused).status()).toBe(200);
        expect((await metadata(page,selected.id)).status).toBe('paused');
        const stopping=async route=>{const response=await route.fetch(),data=await response.json();for(const item of data.items){item.state='running';item.cancel_requested=true;}await route.fulfill({response,json:data});};
        await page.route('**/api/v1/jobs?**',stopping);await page.locator('#v3-translator-refresh').click();
        await expect(page.locator('#v3-translator-primary')).toHaveText('Pausing…');await expect(page.locator('#v3-translator-primary')).toBeDisabled();
        await page.unroute('**/api/v1/jobs?**',stopping);await page.locator('#v3-translator-refresh').click();
        const resume=page.locator('#v3-translator-primary');
        await expect(resume).toHaveText('Resume translation');await expect(resume).toBeEnabled();
        await settledTranslationReads(page);
        // Reconcile the same snapshot between press and release. A replaced
        // SVG can swallow a real click even though the label did not change.
        const glyph=resume.locator('svg');
        await glyph.scrollIntoViewIfNeeded();
        const position=await glyph.boundingBox();expect(position).not.toBeNull();
        await page.mouse.move(position.x+position.width/2,position.y+position.height/2);
        await page.mouse.down();
        try {
            const refreshed=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname==='/api/v1/projects/'+selected.id+'/translation-batches');
            await page.locator('#v3-translator-refresh').evaluate(button=>button.click());
            expect((await refreshed).status()).toBe(200);
            await settledTranslationReads(page);
        } finally {await page.mouse.up();}
        await expect(page.locator('#v3-translator-start-dialog')).toBeVisible();
        const resumed=page.waitForResponse(r=>r.request().method()==='PATCH'&&r.url()===origin+'/api/v1/projects/'+selected.id+'/status');
        await page.locator('#v3-translator-start-confirm').click();
        expect((await resumed).status()).toBe(200);
        await expect.poll(async()=>(await job(page,selected.id)).state).toBe('queued');expect((await job(page,other.id)).state).toBe('queued');
        expect((await metadata(page,selected.id)).status).toBe('active');
        await expect(page.locator('#v3-translator-files')).toContainText('AI: 0 / 1 units');
        await page.locator('#v3-translator-search').fill('absent');await expect(page.locator('#v3-translator-files')).toContainText('No files match');
        await page.locator('#v3-translator-search').fill('dialogue');await page.locator('#v3-translator-filter').selectOption('queued');
        await expect(page.locator('#v3-translator-filter-count')).toHaveText('1 / 1 files');
        for(const theme of ['light','dark']) {
            await page.evaluate(theme=>{localStorage.setItem('gtr_theme',theme);document.documentElement.dataset.theme=theme;},theme);
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await page.screenshot({path:testInfo.outputPath('translator-'+theme+'-360.png'),fullPage:true});
        }
    }finally {await cleanup(page,[selected,other]);}
});

test('member translator is a real read-only file view and opens the selected file in editor without requesting admin jobs',async({page,browser})=>{
    await page.setViewportSize({width:390,height:844});
    // Keep the fixture owner signed in separately. Replacing a live editor
    // document during a role switch interrupts its pending background reads.
    const owner=await browser.newPage();
    owner.on('pageerror',error=>pageErrors.get(page).push(error.message));
    let id,existed;
    try {
    await installTransport(owner);await login(owner);
    id=await owner.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
    const expectedTranslation=await owner.evaluate(async()=>{
        const catalogue=await scriptNekoTestHTTP.request('/files');
        const selected=catalogue.files.find(file=>file.file_key==='dialogue.json');
        const entries=await scriptNekoTestHTTP.readDocument(selected);return entries.dialogues[0].target_text;
    });
    existed=await owner.evaluate(async id=>(await scriptNekoApi.request('/api/v1/projects/'+id+'/members')).items.some(user=>user.id===2),id);
    if(!existed)await owner.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/2',{method:'PUT',responseType:'empty'}),id);
    let administrativeReads=0,mutations=0;
    page.on('request',request=>{const url=new URL(request.url());if(url.pathname==='/api/v1/jobs'||url.pathname.endsWith('/translation-batches'))administrativeReads++;if(url.pathname.startsWith('/api/v1/job-queue/'))mutations++;});
    await login(page,2);
    await projectTab(page,'translator');await expect(page.locator('#v3-translator-files [data-file-key="dialogue.json"]')).toBeVisible();
    await expect(page.locator('#v3-translator-permissions')).toContainText('available to administrators');
    await expect(page.locator('#v3-translator-primary')).toBeHidden();await expect(page.locator('#v3-translator-pause')).toBeHidden();
    await expect(page.locator('#v3-translator-settings')).toHaveCount(0);await expect(page.locator('#v3-translator-filter')).toBeHidden();
    await expect(page.locator('#v3-translator-files')).toContainText('Saved translations: 2 / 2 units');
    await page.locator('[data-translation-file="dialogue.json"]').click();await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
    await expect(page.locator('#mobile-current-file')).toHaveText('dialogue.json');
    await expect(page.locator('#tgt-ta')).toHaveValue(expectedTranslation);
    await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.fileKey())).toBe('dialogue.json');
    expect(administrativeReads).toBe(0);expect(mutations).toBe(0);
    }finally {
        try {
            if(existed===false)await owner.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/2',{method:'DELETE',responseType:'empty'}),id);
        }finally{await owner.close();}
    }
});

test('translator retries a failed project read and ignores a late response after leaving its tab',async({page})=>{
    await login(page);const projectId=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
    const requested=[];page.on('request',request=>{const url=new URL(request.url());if(url.pathname==='/api/v1/jobs')requested.push(url.searchParams.get('project_id'));});
    const outage=route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic catalogue unavailable'})});
    await page.route('**/api/v1/projects/'+projectId+'/files',outage);
    await projectTab(page,'translator');await expect(page.locator('#v3-translator-status')).toContainText('Could not refresh');
    await expect(page.locator('#v3-translator-primary')).toBeDisabled();await page.unroute('**/api/v1/projects/'+projectId+'/files',outage);await page.locator('#v3-translator-refresh').click();
    await expect(page.locator('#v3-translator-files [data-file-key="dialogue.json"]')).toBeVisible();await expect(page.locator('#v3-translator-primary')).toBeEnabled();
    let release;const barrier=new Promise(resolve=>{release=resolve;});let held;
    const received=new Promise(resolve=>{held=resolve;});
    await page.route('**/api/v1/jobs?**',async route=>{const response=await route.fetch();held();await barrier;await route.fulfill({response});},{times:1});
    await page.locator('#v3-translator-refresh').click();await received;await projectTab(page,'editor');release();
    await expect(page.locator('#v3-translator-panel')).toBeHidden();await projectTab(page,'translator');
    await expect(page.locator('#v3-translator-files [data-file-key="dialogue.json"]')).toBeVisible();
    expect(requested.length).toBeGreaterThan(0);expect(requested.every(id=>id===projectId)).toBe(true);
});

test('a retained start from another project blocks translator controls without changing its destination',async({page})=>{
    await login(page);let selected,other;
    try {
        selected=await importProject(page,'Retained translator');await finalize(page,selected);
        other=await importProject(page,'Unrelated translator');await finalize(page,other);
        await openProject(page,selected);
        let starts=0;
        await page.route('**/api/v1/job-queue/start',async route=>{starts++;expect(route.request().postDataJSON().project_id).toBe(selected.id);expect((await route.fetch()).status()).toBe(200);await route.abort('connectionfailed');},{times:1});
        await clickProjectControl(page);await expect(page.locator('#v3-translator-pending')).toBeVisible();
        await openProject(page,other);await expect(page.locator('#v3-translator-pending')).toContainText('another project');
        await expect(page.locator('#v3-translator-primary')).toBeDisabled();await expect(page.locator('#v3-translator-pending a')).toHaveAttribute('href','/');
        expect(starts).toBe(1);expect(await job(page,other.id)).toBeNull();expect((await metadata(page,other.id)).status).toBe('active');
    }finally {await cleanup(page,[selected,other]);}
});

test('translator can pause a start still awaiting its manifest response and keeps the original operation for final receipt',async({page})=>{
    await login(page);let selected,release;
    try {
        selected=await importProject(page,'In-flight translator');await finalize(page,selected);await openProject(page,selected);
        const commands=[];
        page.on('request',request=>{
            if(/^\/api\/v1\/job-queue\/(start|pause)$/.test(new URL(request.url()).pathname))commands.push(request);
        });
        const order=()=>commands.map(request=>request.method()+' '+new URL(request.url()).pathname.split('/').pop());
        let received;const requestSeen=new Promise(resolve=>{received=resolve;});const barrier=new Promise(resolve=>{release=resolve;});
        await page.route('**/api/v1/job-queue/start',async route=>{
            const response=await route.fetch();received(response);await barrier;await route.fulfill({response});
        },{times:1});
        await clickProjectControl(page);const initial=await requestSeen;
        expect(order()).toEqual(['POST start']);
        const original=commands[0].postDataJSON();
        expect(original).toMatchObject({project_id:selected.id,operation_id:expect.any(String)});
        expect(initial.status()).toBe(200);
        expect(await initial.json()).toMatchObject({...original,success:true,state:'pending'});
        await expect(page.locator('#v3-translator-primary')).toBeDisabled();await expect(page.locator('#v3-translator-pause')).toBeEnabled();
        await page.locator('#v3-translator-pause').click();await expect.poll(async()=>(await metadata(page,selected.id)).status).toBe('paused');
        expect(order()).toEqual(['POST start','POST pause']);
        const pause=commands[1].postDataJSON(),paused=await commands[1].response();
        expect(pause.project_id).toBe(selected.id);expect(pause.operation_id).not.toBe(original.operation_id);
        expect(paused.status()).toBe(200);
        expect(await paused.json()).toMatchObject({...pause,success:true,interrupted_starts:1});
        expect(await job(page,selected.id)).toBeNull();
        // Pause and the released start each refresh the list and rebuild the controls.
        await expect(page.locator('#v3-translator-files')).toHaveAttribute('aria-busy','false');
        await expect(page.locator('#v3-translator-logs-refresh')).toBeEnabled();
        release();
        await expect(page.locator('#v3-translator-primary')).toHaveText('Continue confirmed scope');await expect(page.locator('#v3-translator-primary')).toBeEnabled();
        await expect(page.locator('#v3-translator-refresh')).toBeEnabled();
        await expect(page.locator('#v3-translator-logs-refresh')).toBeEnabled();
        expect(order()).toEqual(['POST start','POST pause']);
        await page.route('**/api/v1/job-queue/start',async route=>{expect(route.request().postDataJSON()).toEqual(original);await route.continue();},{times:1});
        await clickProjectControl(page);await expect(page.locator('#v3-translator-primary')).toHaveText('Resume translation');
        expect(await job(page,selected.id)).toBeNull();expect((await metadata(page,selected.id)).status).toBe('paused');
        expect(order()).toEqual(['POST start','POST pause','POST start']);
        expect(commands[2].postDataJSON()).toEqual(original);
        const final=await commands[2].response();
        expect(final.status()).toBe(200);
        expect(await final.json()).toMatchObject({...original,success:true,state:'interrupted'});
    }finally {release?.();await cleanup(page,[selected]);}
});

test('translator displays only the newest real job after a file reset and preserves the active list state',async({page})=>{
    await login(page);let selected;
    try {
        selected=await importProject(page,'Translator job history');await finalize(page,selected);await openProject(page,selected);
        const committed=page.waitForResponse(async response=>response.url()===origin+'/api/v1/job-queue/start'&&response.request().postDataJSON()?.project_id===selected.id&&response.status()===200&&(await response.json()).state==='completed');
        await clickProjectControl(page);await committed;
        await expect.poll(async()=>(await job(page,selected.id))?.state).toBe('queued');
        const original=await job(page,selected.id);
        await page.evaluate(async original=>scriptNekoApi.request('/api/v1/jobs/'+original.id+'/cancel',{json:{revision:original.revision,operation_id:scriptNekoApi.operationId(),confirm_retry:false}}),original);
        const cancelled=await job(page,selected.id);
        const replaced=await page.evaluate(async({id,previous})=>scriptNekoApi.request('/api/v1/projects/'+id+'/translation-jobs',{
            json:{file_key:'dialogue.json',action:'reset',previous_job_id:previous.id,revision:previous.revision,operation_id:scriptNekoApi.operationId(),confirm_retry:true}}),{id:selected.id,previous:cancelled});
        expect(replaced.job.id).not.toBe(original.id);
        await page.locator('#v3-translator-refresh').click();
        const row=page.locator('#v3-translator-files [data-file-key="dialogue.json"]');await expect(row).toHaveAttribute('data-job-id',replaced.job.id);
        await expect(row.locator('[data-state]')).toHaveText('Queued');await expect(page.locator('#v3-translator-file-rows tr')).toHaveCount(1);
        await expect(page.locator('#v3-translator-file-rows tr[data-job-id="'+original.id+'"]')).toHaveCount(0);
        await expect(page.locator('#v3-translator-primary')).toHaveText('Pause translation');
        const listed=await page.evaluate(id=>scriptNekoApi.request('/api/v1/jobs?project_id='+id),selected.id);
        expect(listed.total).toBe(1);expect(listed.items[0].id).toBe(replaced.job.id);
    }finally {await cleanup(page,[selected]);}
});

test('translator opens an accepted new source after the editor catalogue was initially loaded, even when its first refresh is superseded',async({page})=>{
    await login(page);
    // Editor readiness precedes the final document-sync batch and its catalogue refresh.
    // Finish that independent scan before creating a source absent from the editor.
    await page.waitForFunction(()=>document.getElementById('sync-btn')?.getAttribute('aria-busy')==='false');
    await projectTab(page,'translator');await expect(page.locator('#v3-translator-files [data-file-key="dialogue.json"]')).toBeVisible();
    const name='submission-translator-'+require('node:crypto').randomUUID().replace(/[-0-9]/g,''),file=name+'.json';
    await page.evaluate(name=>scriptNekoApi.request('/__fixture_submission_source',{json:{name}}),name);
    const accepted=await page.evaluate(async file=>{
        const id=scriptNekoTestHTTP.config().PROJECT_ID,base='/api/v1/projects/'+id;
        const {plan}=await scriptNekoApi.request(base+'/import-plans',{json:{source_key:file}});
        if(!plan.id||plan.changes.length!==1||plan.changes[0].kind!=='new')throw new Error('Expected a new source unit for explicit import');
        const receipt=await scriptNekoApi.request(base+'/import-plans/'+plan.id+'/apply',{json:{choices:Object.fromEntries(plan.changes.map(change=>[change.key,'import']))}});
        return {projectId:id,documentId:plan.document_id,receipt};
    },file);
    expect(accepted.receipt.success).toBe(true);
    await page.locator('#v3-translator-refresh').click();
    // Prior scenarios may have added more than one page of accepted sources.
    // Find the new source through the actual public search control.
    await page.locator('#v3-translator-search').fill(file);
    const row=page.locator('#v3-translator-file-rows tr').filter({has:page.getByRole('heading',{name:file,exact:true})});
    await expect(row).toBeVisible();
    // The translator owns its own catalogue. Its read must not accidentally
    // populate the editor catalogue: hold the editor's first cache-miss read,
    // supersede it through the real public catalogue owner, then release R1.
    let release,seen;const barrier=new Promise(resolve=>{release=resolve;}),received=new Promise(resolve=>{seen=resolve;});
    const catalogue='**/api/v1/projects/'+accepted.projectId+'/files';
    const reads=[];page.on('request',request=>{if(new URL(request.url()).pathname==='/api/v1/projects/'+accepted.projectId+'/files')reads.push(request);});
    await page.route(catalogue,async route=>{const response=await route.fetch();seen(response);await barrier;await route.fulfill({response});},{times:1});
    try{
        await openRowEditor(page,row);const first=await received;
        expect(reads).toHaveLength(1);expect(first.status()).toBe(200);
        const documentRow=expect.objectContaining({file_key:file,document_id:accepted.documentId});
        expect((await first.json()).files).toContainEqual(documentRow);
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','translator');
        const refreshed=await page.evaluate(()=>ScriptNekoEditor.actions.refreshFiles());
        expect(refreshed.success).toBe(true);
        expect(refreshed.files).toContainEqual(documentRow);
        expect(reads).toHaveLength(2); // Held R1 plus the accepted newer R2, without retries.
        expect(reads.map(request=>request.method())).toEqual(['GET','GET']);
        expect((await reads[1].response()).status()).toBe(200);
        release();
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
        await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.fileKey())).toBe(file);
        await expect(page.locator('#meta-key')).toHaveText('submission-unit');
        await expect(page.locator('#src-ta')).toContainText('Synthetic submission');
        // The superseded selection consumes R2 instead of amplifying requests.
        expect(reads).toHaveLength(2);
    }finally{release();}
});

test('translator reports an actual file read failure and keeps its panel open instead of navigating silently',async({page})=>{
    await login(page);await projectTab(page,'translator');await expect(page.locator('#v3-translator-files [data-file-key="dialogue.json"]')).toBeVisible();
    const unavailable=route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic selected document unavailable'})});
    await page.route('**/api/v1/projects/*/documents/*/entries*',unavailable);
    await openRowEditor(page,page.locator('#v3-translator-file-rows tr[data-file-key="dialogue.json"]'));
    await expect(page.locator('#v3-translator-status')).toContainText('Could not open the selected file');
    await expect(page.locator('body')).toHaveAttribute('data-v3-tab','translator');
    await expect(page.locator('[data-translation-file="dialogue.json"]')).toBeEnabled();
    await page.unroute('**/api/v1/projects/*/documents/*/entries*',unavailable);
});

test('retained translator start replays its exact command during a failed catalogue read while fresh controls remain blocked',async({page})=>{
    await login(page);let selected;
    try {
        selected=await importProject(page,'Translator read recovery');await finalize(page,selected);await openProject(page,selected);
        let original;
        await page.route('**/api/v1/job-queue/start',async route=>{original=route.request().postDataJSON();expect((await route.fetch()).status()).toBe(200);await route.abort('connectionfailed');},{times:1});
        await clickProjectControl(page);await expect(page.locator('#v3-translator-pending')).toBeVisible();
        const outage=route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic retained catalogue outage'})});
        await page.route('**/api/v1/projects/'+selected.id+'/files',outage);await page.locator('#v3-translator-refresh').click();
        await expect(page.locator('#v3-translator-status')).toContainText('Could not refresh');
        await expect(page.locator('#v3-translator-primary')).toHaveText('Continue confirmed scope');await expect(page.locator('#v3-translator-primary')).toBeEnabled();
        await expect(page.locator('#v3-translator-pause')).toBeDisabled();
        const requests=[];await page.route('**/api/v1/job-queue/start',async route=>{requests.push(route.request().postDataJSON());expect(requests.at(-1)).toEqual(original);await route.continue();});
        const committed=page.waitForResponse(async response=>response.url()===origin+'/api/v1/job-queue/start'&&response.status()===200&&(await response.json()).state==='completed');
        await clickProjectControl(page);await committed;
        expect((await job(page,selected.id)).state).toBe('queued');expect(requests).toEqual([original]);
        await expect(page.locator('#v3-translator-pending')).toBeHidden();await expect(page.locator('#v3-translator-primary')).toBeDisabled();
        await page.unroute('**/api/v1/projects/'+selected.id+'/files',outage);await page.locator('#v3-translator-refresh').click();
        await expect(page.locator('#v3-translator-primary')).toHaveText('Pause translation');await expect(page.locator('#v3-translator-primary')).toBeEnabled();
    }finally {await cleanup(page,[selected]);}
});

test('retained translator pause replays an actual running-job pause receipt despite its cancel request, then waits for the safe stop',async({page})=>{
    await withOverlayPreparation(page,()=>login(page));let selected;
    try {
        selected=await importProject(page,'Translator running recovery');await finalize(page,selected);
        await withOverlayPreparation(page,()=>openProject(page,selected));
        const committed=page.waitForResponse(async response=>response.url()===origin+'/api/v1/job-queue/start'&&response.status()===200&&(await response.json()).state==='completed');
        await clickProjectControl(page);await committed;
        await page.evaluate(id=>scriptNekoApi.request('/__fixture_translator_job_state',{json:{project_id:id,state:'running'}}),selected.id);
        await page.locator('#v3-translator-refresh').click();await expect(page.locator('#v3-translator-primary')).toHaveText('Pause translation');
        let original,receipt;
        await page.route('**/api/v1/job-queue/pause',async route=>{
            original=route.request().postDataJSON();const response=await route.fetch();expect(response.status()).toBe(200);receipt=await response.json();
            expect(receipt).toMatchObject({project_id:selected.id,affected:1,paused:0,pause_requested:1,replayed:false});await route.abort('connectionfailed');
        },{times:1});
        await clickProjectControl(page);await expect(page.locator('#v3-translator-pending')).toBeVisible();
        expect((await job(page,selected.id))).toMatchObject({state:'running',cancel_requested:true});expect((await metadata(page,selected.id)).status).toBe('active');
        // The pause acknowledgment is lost, but its live update can still
        // start a file-list read. Let that finish before replacing the document.
        await settledTranslationReads(page);
        await withOverlayPreparation(page,()=>page.reload());await expect(page.locator('#v3-translator-files')).toContainText('Pausing…');
        await expect(page.locator('#v3-translator-primary')).toHaveText('Confirm pending pause');await expect(page.locator('#v3-translator-primary')).toBeEnabled();
        await page.route('**/api/v1/job-queue/pause',async route=>{
            expect(route.request().postDataJSON()).toEqual(original);const response=await route.fetch();expect(response.status()).toBe(200);
            expect(await response.json()).toEqual({...receipt,replayed:true});await route.fulfill({response});
        },{times:1});
        await clickProjectControl(page);await expect.poll(async()=>(await metadata(page,selected.id)).status).toBe('paused');
        await expect(page.locator('#v3-translator-primary')).toHaveText('Pausing…');await expect(page.locator('#v3-translator-primary')).toBeDisabled();
        expect((await job(page,selected.id))).toMatchObject({state:'running',cancel_requested:true});
        await page.evaluate(id=>scriptNekoApi.request('/__fixture_translator_job_state',{json:{project_id:id,state:'paused'}}),selected.id);
        await page.locator('#v3-translator-refresh').click();await expect(page.locator('#v3-translator-primary')).toHaveText('Resume translation');await expect(page.locator('#v3-translator-primary')).toBeEnabled();
        await settledTranslationReads(page);
    }finally {
        if(selected&&(await job(page,selected.id))?.state==='running')await page.evaluate(id=>scriptNekoApi.request('/__fixture_translator_job_state',{json:{project_id:id,state:'paused'}}),selected.id);
        await cleanup(page,[selected]);
    }
});

test('translator table paginates real files and selected commands change only those files, with row pause and resume',async({page})=>{
    await login(page);let selected;
    try{
        selected=await importProject(page,'Paginated translator');await finalize(page,selected);await addSources(page,selected.id,21);await openProject(page,selected);
        const rows=page.locator('#v3-translator-file-rows tr');await expect(rows).toHaveCount(10);await expect(page.locator('#v3-translator-page-label')).toHaveText('1 / 3');
        await expect(page.locator('#v3-translator-selection')).toBeHidden();
        await page.locator('[data-select-file="scene-00.json"]').check();await page.locator('#v3-translator-page-next').click();
        await expect(page.locator('#v3-translator-page-label')).toHaveText('2 / 3');await page.locator('[data-select-file="scene-11.json"]').check();
        await expect(page.locator('#v3-translator-selected-count')).toHaveText('Selected files: 2');
        await expect(page.locator('#v3-translator-selection')).toBeVisible();
        await page.locator('#v3-translator-search').fill('scene-00');await expect(rows).toHaveCount(1);await expect(page.locator('#v3-translator-page-label')).toHaveText('1 / 1');
        const submissions=[];page.on('request',request=>{if(new URL(request.url()).pathname==='/api/v1/projects/'+selected.id+'/translation-jobs')submissions.push(request.postDataJSON());});
        await page.locator('#v3-translator-selected-start').click();
        await expect(page.locator('#v3-translator-selected-count')).toHaveText('Selected files: 0');
        await expect(page.locator('#v3-translator-selection')).toBeHidden();
        expect(submissions.map(command=>command.file_key)).toEqual(['scene-00.json','scene-11.json']);expect(new Set(submissions.map(command=>command.operation_id)).size).toBe(2);
        expect((await fileJob(page,selected.id,'scene-00.json')).job.state).toBe('queued');expect((await fileJob(page,selected.id,'scene-11.json')).job.state).toBe('queued');expect((await fileJob(page,selected.id,'dialogue.json')).job).toBeNull();
        await page.locator('[data-select-file="scene-00.json"]').check();await page.locator('#v3-translator-selected-pause').click();
        await expect(page.locator('#v3-translator-file-rows [data-state]')).toHaveText('Paused');
        expect((await fileJob(page,selected.id,'scene-11.json')).job.state).toBe('queued');
        await page.locator('[data-command-file="scene-00.json"][data-file-command="resume"]').click();
        await expect(page.locator('#v3-translator-file-rows [data-state]')).toHaveText('Queued');
        await page.locator('#v3-translator-page-size').selectOption('25');await page.locator('#v3-translator-search').fill('');await expect(rows).toHaveCount(22);
        await page.locator('#v3-translator-select-page').check();await expect(page.locator('#v3-translator-selected-count')).toHaveText('Selected files: 22');
        await page.locator('#v3-translator-selection-clear').click();await expect(page.locator('#v3-translator-selected-count')).toHaveText('Selected files: 0');
        await expect(page.locator('#v3-translator-selection')).toBeHidden();
    }finally{await cleanup(page,[selected]);}
});

test('translator file command replays its frozen lost ACK after reload and a failed read; cancel and restart require actual confirmation',async({page})=>{
    await withOverlayPreparation(page,()=>login(page));let selected;
    try{
        selected=await importProject(page,'Per-file receipt');await finalize(page,selected);
        await withOverlayPreparation(page,()=>openProject(page,selected));
        await translatorStartup(page);
        let original,receipt;
        await page.route('**/api/v1/projects/'+selected.id+'/translation-jobs',async route=>{original=route.request().postDataJSON();const response=await route.fetch();expect(response.status()).toBe(200);receipt=await response.json();await route.abort('connectionfailed');},{times:1});
        await page.locator('[data-file-command="start"][data-command-file="dialogue.json"]').click();
        await expect.poll(() => receipt?.job?.id).toBeTruthy();
        await expect(page.locator('#v3-translator-pending')).toContainText('command response was not confirmed');
        await expect(page.locator('#v3-translator-primary')).toBeDisabled();expect((await fileJob(page,selected.id,'dialogue.json')).job.id).toBe(receipt.job.id);
        const outage=route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic catalogue outage'})});
        await settledTranslationReads(page);
        await page.route('**/api/v1/projects/'+selected.id+'/files',outage);
        await withOverlayPreparation(page,()=>page.reload());
        await expect(page.locator('#v3-translator-status')).toContainText('Could not refresh');
        await page.evaluate(()=>scriptNekoTestDOM.ready());
        await translationReady(page);await settledTranslationReads(page);
        const retry=page.locator('#v3-translator-pending [data-pending-file-action="retry"]');await expect(retry).toBeEnabled();
        let replay;
        await page.route('**/api/v1/projects/'+selected.id+'/translation-jobs',async route=>{expect(route.request().postDataJSON()).toEqual(original);const response=await route.fetch();replay=await response.json();await route.fulfill({response});},{times:1});
        await retry.press('Enter');await expect(page.locator('#v3-translator-pending')).toBeHidden();expect(replay.replayed).toBe(true);expect(replay.job.id).toBe(receipt.job.id);
        await expect(page.locator('#v3-translator-primary')).toBeDisabled();
        // A live join and replay both invalidate the catalogue. Finish the
        // failed reads before requesting the authoritative queued row.
        await translationReady(page);await settledTranslationReads(page);
        await page.unroute('**/api/v1/projects/'+selected.id+'/files',outage);await page.locator('#v3-translator-refresh').click();
        const row=page.locator('#v3-translator-file-rows tr[data-file-key="dialogue.json"]');await expect(row.locator('[data-state]')).toHaveText('Queued');
        const confirmCommand=async(command,accepted)=>{
            await settledTranslationReads(page);
            const button=row.locator('[data-file-command="'+command+'"]');
            if(!await row.locator('details').evaluate(details=>details.open))await row.locator('summary').click();
            await expect(button).toBeVisible();await expect(button).toBeEnabled();
            await button.click();await answerConfirmation(page,accepted);
            await expect(page.locator('.sn-confirm-dialog')).toBeHidden();
        };
        await confirmCommand('cancel',true);await expect(row.locator('[data-state]')).toHaveText('Cancelled');
        await confirmCommand('reset',false);
        await expect(row.locator('[data-state]')).toHaveText('Cancelled');
        expect((await fileJob(page,selected.id,'dialogue.json')).job.id).toBe(receipt.job.id);
        await confirmCommand('reset',true);await expect(row.locator('[data-state]')).toHaveText('Queued');
        expect((await fileJob(page,selected.id,'dialogue.json')).job.id).not.toBe(receipt.job.id);
        await settledTranslationReads(page);
    }finally{await cleanup(page,[selected]);}
});

test('translator project batch hints update retries before the full snapshot and preserve log DOM and scroll',async({page},testInfo)=>{
    await login(page);let selected;
    try {
        selected=await importProject(page,'Live project batches');await finalize(page,selected);
        const history=await prepareBatches(page,selected,Array(22).fill('error'));
        await createAttemptHistory(page,selected.id,[['dialogue.json',2]]);
        const latest=history.records[21];let snapshots=0,privateReads=0;
        page.on('request',request=>{const path=new URL(request.url()).pathname;if(path==='/api/v1/jobs'&&new URL(request.url()).searchParams.get('project_id')===selected.id)snapshots++;if(/\/api\/v1\/jobs\/[^/]+\/(batches|attempts)\//.test(path))privateReads++;});
        await openProject(page,selected);
        await translationReady(page);await settledTranslationReads(page);await page.waitForTimeout(350);
        // Joining during the initial read schedules one reconciliation after the debounce.
        // Its /files and metadata reads can still be in flight before /jobs is requested.
        await settledTranslationReads(page);
        expect(snapshots).toBeGreaterThanOrEqual(1);expect(snapshots).toBeLessThanOrEqual(2);
        const beforeSnapshots=snapshots;
        const entries=page.locator('#v3-translator-log-entries article[data-batch-id]');
        await expect(entries).toHaveCount(20);await expect(page.locator('#v3-translator-log-page')).toHaveText('1 / 2');
        const feed=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/translation-batches?page=1&per_page=20&filter=all'),selected.id);
        expect(feed.file_key).toBeNull();expect(feed.total).toBe(23);expect(new Set(feed.items.map(item=>item.batch_id)).size).toBe(20);
        expect(privateReads).toBe(0);expect(await entries.locator('details.v3-translator-batch').evaluateAll(items=>items.every(item=>!item.open))).toBe(true);
        const started=Date.now();
        const retried=await seedBatchStates(page,selected.id,[...Array(21).fill('error'),'sent']);
        await expect(batchCard(page,latest.batch_id).locator('[data-batch-state]')).toHaveText('Sent',{timeout:6000});
        const elapsed=Date.now()-started;expect(elapsed).toBeLessThan(9000);expect(snapshots).toBe(beforeSnapshots);
        expect(retried.records[21].batch_id).toBe(latest.batch_id);expect(retried.records[21].number).toBe(2);
        await expect(entries).toHaveCount(20);await expect(batchCard(page,latest.batch_id)).toHaveCount(1);
        await page.evaluate(()=>{const logs=document.getElementById('v3-translator-log-entries');logs.scrollTop=120;window.__retainedBatchCards=[...logs.children];window.__retainedBatchScroll=logs.scrollTop;});
        expect(await page.locator('#v3-translator-log-entries').evaluate(node=>node.scrollHeight>node.clientHeight&&node.scrollTop>0)).toBe(true);
        const refreshed=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/projects/'+selected.id+'/translation-batches'&&response.status()===200);
        await translationHints(page,selected.id);await refreshed;
        await expect(page.locator('#v3-translator-log-entries')).toHaveAttribute('aria-busy','false');
        expect(await page.evaluate(()=>{const logs=document.getElementById('v3-translator-log-entries');return logs.children.length===window.__retainedBatchCards.length&&[...logs.children].every((node,index)=>node===window.__retainedBatchCards[index])&&logs.scrollTop===window.__retainedBatchScroll;})).toBe(true);
        expect(privateReads).toBe(0);expect(snapshots).toBe(beforeSnapshots);
        await testInfo.attach('project-batch-feed.json',{body:JSON.stringify({elapsedMs:elapsed,fullSnapshotsBefore:beforeSnapshots,fullSnapshotsAfter:snapshots,totalBatches:feed.total,retryNumber:retried.records[21].number},null,2),contentType:'application/json'});
    }finally{await cleanup(page,[selected]);}
});

test('translator ignores batch hints while inactive or hidden and rejects late batch responses',async({page},testInfo)=>{
    await login(page);let selected,release;
    try {
        selected=await importProject(page,'Visibility batches');await finalize(page,selected);
        const history=await prepareBatches(page,selected,['sent','sent','sent']),realId=history.records[2].batch_id;
        const counts={logs:0,snapshots:0};
        page.on('request',request=>{const url=new URL(request.url());if(url.pathname==='/api/v1/projects/'+selected.id+'/translation-batches')counts.logs++;if(url.pathname==='/api/v1/jobs'&&url.searchParams.get('project_id')===selected.id)counts.snapshots++;});
        await openProject(page,selected);const entries=page.locator('#v3-translator-log-entries article[data-batch-id]');
        await translationReady(page);await settledTranslationReads(page);
        await expect(entries.first()).toHaveAttribute('data-batch-id',realId);
        const batches='**/api/v1/projects/'+selected.id+'/translation-batches?**';
        async function holdOneResponse(marker) {
            let seen,completed;const received=new Promise(resolve=>{seen=resolve;}),finished=new Promise(resolve=>{completed=resolve;});
            const barrier=new Promise(resolve=>{release=resolve;});
            await page.route(batches,async route=>{const response=await route.fetch(),data=await response.json();data.items[0].batch_id=marker;seen();await barrier;try{await route.fulfill({response,json:data});}catch{}finally{completed();}},{times:1});
            await translationHints(page,selected.id);
            await received;return {finished};
        }
        const {finished:leftResponse}=await holdOneResponse('late-after-editor');
        await projectTab(page,'editor');release();await leftResponse;const inactiveCounts={...counts};await translationHints(page,selected.id,{count:10,area:'workspace'});await page.waitForTimeout(1250);
        expect(counts).toEqual(inactiveCounts);await expect(page.locator('[data-batch-id="late-after-editor"]')).toHaveCount(0);
        await projectTab(page,'translator');await expect(entries.first()).toHaveAttribute('data-batch-id',realId);
        const {finished:hiddenResponse}=await holdOneResponse('late-after-hidden');
        await page.evaluate(()=>{window.__translatorTestHidden=true;Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.__translatorTestHidden});document.dispatchEvent(new Event('visibilitychange'));});
        release();await hiddenResponse;const hiddenCounts={...counts};await translationHints(page,selected.id,{count:10,area:'workspace'});await page.waitForTimeout(1250);
        expect(counts).toEqual(hiddenCounts);await expect(page.locator('[data-batch-id="late-after-hidden"]')).toHaveCount(0);
        await expect(entries.first()).toHaveAttribute('data-batch-id',realId);
        await page.evaluate(()=>{window.__translatorTestHidden=false;document.dispatchEvent(new Event('visibilitychange'));});
        await expect.poll(()=>counts.logs).toBeGreaterThan(hiddenCounts.logs);await expect.poll(()=>counts.snapshots).toBeGreaterThan(hiddenCounts.snapshots);
        await expect(entries.first()).toHaveAttribute('data-batch-id',realId);
        await testInfo.attach('translator-batch-hint-lifecycle.json',{body:JSON.stringify({inactiveCounts,hiddenCounts,resumedCounts:counts},null,2),contentType:'application/json'});
    }finally{release?.();await page.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));});await cleanup(page,[selected]);}
});

test('translator keeps repeated opening lifecycle events idempotent during and after a delayed initial read',async({page},testInfo)=>{
    await login(page);let selected,release,opening;
    try {
        selected=await importProject(page,'Idempotent translator initialization');await finalize(page,selected);
        await prepareBatches(page,selected,['sent']);const counts=translationReadCounts(page,selected.id);
        let seen,done;const received=new Promise(resolve=>{seen=resolve;}),finished=new Promise(resolve=>{done=resolve;});
        const barrier=new Promise(resolve=>{release=resolve;});
        await page.route('**/api/v1/jobs?**',async route=>{
            if(new URL(route.request().url()).searchParams.get('project_id')!==selected.id){await route.continue();return;}
            const response=await route.fetch();seen();await barrier;try{await route.fulfill({response});}catch{}finally{done();}
        },{times:1});
        opening=openProject(page,selected);await received;await translationReady(page);
        await expect(page.locator('#v3-translator-files')).toHaveAttribute('aria-busy','true');
        const replayOpening=()=>{
            for(let index=0;index<5;index++) {
                window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:false}));
                document.dispatchEvent(new CustomEvent('v3:tab-changed',{detail:{scope:'project',tab:'translator'}}));
            }
        };
        await page.evaluate(replayOpening);await page.waitForTimeout(350);expect(counts.snapshots).toBe(1);
        release();await finished;await opening;await settledTranslationReads(page);await page.waitForTimeout(700);await settledTranslationReads(page);
        // One post-join reconciliation is valid when the initial read began
        // before subscription. Repeated openings must not keep it running.
        expect(counts.snapshots).toBeGreaterThanOrEqual(1);expect(counts.snapshots).toBeLessThanOrEqual(2);expect(counts.logs).toBe(counts.snapshots);
        const settled={...counts};await page.evaluate(replayOpening);await page.waitForTimeout(900);expect(counts).toEqual(settled);
        await expect(page.locator('#v3-translator-log-entries article[data-batch-id]')).toHaveCount(1);
        await testInfo.attach('translation-idempotent-opening.json',{body:JSON.stringify({settled,afterRepeatedEvents:counts},null,2),contentType:'application/json'});
    }finally{release?.();await opening?.catch(()=>{});await cleanup(page,[selected]);}
});

test('translator uses real cross-session batch hints, coalesces bursts and reconnects once without idle or member reads',async({page,browser},testInfo)=>{
    await withOverlayPreparation(page,()=>login(page));let selected,producer,member,release;
    try {
        selected=await importProject(page,'Realtime batch observers');await finalize(page,selected);
        const history=await prepareBatches(page,selected,['sent','sent']);
        await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/2',{method:'PUT',responseType:'empty'}),selected.id);
        const counts=translationReadCounts(page,selected.id);
        await withOverlayPreparation(page,()=>openProject(page,selected));
        await translationReady(page);await settledTranslationReads(page);await page.waitForTimeout(350);
        await page.evaluate(()=>{window.__translationHints=[];scriptNekoTransportProbe.socket().on('translation_changed',hint=>window.__translationHints.push(hint));});
        producer=await browser.newPage();await installTransport(producer);await login(producer);await openProject(producer,selected);await translationReady(producer);await projectTab(producer,'editor');
        member=await browser.newPage();await installTransport(member);await login(member,2,selected);const memberReads=translationReadCounts(member,selected.id);
        await openProject(member,selected);await translationReady(member);
        await member.evaluate(()=>{window.__translationHints=[];scriptNekoTransportProbe.socket().on('translation_changed',hint=>window.__translationHints.push(hint));});
        const idle={...counts};await page.waitForTimeout(1400);expect(counts).toEqual(idle);
        const first=history.records[0];await seedBatchStates(producer,selected.id,['translated','sent']);
        await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Translated');await settledTranslationReads(page);await page.waitForTimeout(350);
        expect(counts.logs).toBe(idle.logs+1);expect(counts.snapshots).toBe(idle.snapshots);expect(counts.private).toBe(0);
        const beforeBurst={...counts},hintsBefore=await page.evaluate(()=>window.__translationHints.length);
        // Freeze only the debounce clock: authorization and delivery continue
        // through the real server socket, so a slow CI host cannot split a
        // single ten-event burst into multiple 250 ms scheduling windows.
        const burstClock=new Date();await page.clock.install({time:burstClock});await page.clock.pauseAt(new Date(burstClock.getTime()+100));
        await translationHints(producer,selected.id,{count:10});
        await expect.poll(()=>page.evaluate(()=>window.__translationHints.length)).toBe(hintsBefore+10);
        await page.clock.runFor(249);expect(counts).toEqual(beforeBurst);
        await page.clock.runFor(1);await expect.poll(()=>counts.logs).toBe(beforeBurst.logs+1);await settledTranslationReads(page);await page.clock.resume();await page.waitForTimeout(400);
        expect(counts).toEqual({...beforeBurst,logs:beforeBurst.logs+1});
        // A hint received during an existing read queues one follow-up instead
        // of aborting it or losing a mutation that committed after its snapshot.
        let seen,done;const received=new Promise(resolve=>{seen=resolve;}),finished=new Promise(resolve=>{done=resolve;});
        const barrier=new Promise(resolve=>{release=resolve;});
        await page.route('**/api/v1/projects/'+selected.id+'/translation-batches?**',async route=>{
            const response=await route.fetch();seen();await barrier;try{await route.fulfill({response});}catch{}finally{done();}
        },{times:1});
        const inFlight={...counts};await translationHints(producer,selected.id);await received;
        const pendingHints=await page.evaluate(()=>window.__translationHints.length);await translationHints(producer,selected.id,{count:10});
        await expect.poll(()=>page.evaluate(()=>window.__translationHints.length)).toBe(pendingHints+10);
        await page.waitForTimeout(350);expect(counts.logs).toBe(inFlight.logs+1);release();await finished;
        await expect.poll(()=>counts.logs).toBe(inFlight.logs+2);await settledTranslationReads(page);await page.waitForTimeout(400);
        expect(counts).toEqual({...inFlight,logs:inFlight.logs+2});
        const disconnected={...counts};await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
        await seedBatchStates(producer,selected.id,['saving','sent']);
        await page.evaluate(()=>scriptNekoTransportProbe.socket().connect());await translationReady(page);
        await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Saving');await settledTranslationReads(page);await page.waitForTimeout(400);
        expect(counts).toEqual({...disconnected,logs:disconnected.logs+1,snapshots:disconnected.snapshots+1});
        expect(memberReads).toEqual({logs:0,snapshots:0,private:0});expect(await member.evaluate(()=>window.__translationHints)).toEqual([]);
        const delivered=await page.evaluate(()=>window.__translationHints);
        expect(delivered.length).toBeGreaterThanOrEqual(23);
        expect(delivered.every(hint=>Object.keys(hint).sort().join(',')==='area,batch_id,job_id,project_id'&&hint.project_id===selected.id&&hint.job_id===history.job_id&&hint.area==='logs')).toBe(true);
        await testInfo.attach('translation-realtime-counts.json',{body:JSON.stringify({idle,beforeBurst,inFlight,reconnected:counts,memberReads,receivedHints:delivered.length},null,2),contentType:'application/json'});
    }finally{release?.();await producer?.close();await member?.close();await cleanup(page,[selected]);}
});

test('translator recovers missed disconnected hints through bounded fallback and stops all reads while hidden or off tab',async({page,browser},testInfo)=>{
    await login(page);let selected,producer;
    try {
        selected=await importProject(page,'Disconnected batch recovery');await finalize(page,selected);
        const history=await prepareBatches(page,selected,['sent']),first=history.records[0];
        const counts=translationReadCounts(page,selected.id);
        await openProject(page,selected);await translationReady(page);await settledTranslationReads(page);await page.waitForTimeout(350);
        producer=await browser.newPage();await login(producer);
        const clock=new Date();await page.clock.install({time:clock});await page.clock.pauseAt(new Date(clock.getTime()+100));
        await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());const disconnected={...counts};
        await seedBatchStates(producer,selected.id,['translated']);await page.clock.runFor(4999);
        expect(counts).toEqual(disconnected);await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Sent');
        await page.clock.runFor(1);await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Translated');await settledTranslationReads(page);
        expect(counts).toEqual({...disconnected,logs:disconnected.logs+1,snapshots:disconnected.snapshots+1});
        await page.evaluate(()=>{window.__translatorTestHidden=true;Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.__translatorTestHidden});document.dispatchEvent(new Event('visibilitychange'));});
        const hidden={...counts};await seedBatchStates(producer,selected.id,['saving']);await page.clock.runFor(65000);expect(counts).toEqual(hidden);
        await page.evaluate(()=>{window.__translatorTestHidden=false;document.dispatchEvent(new Event('visibilitychange'));});
        await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Saving');await settledTranslationReads(page);
        expect(counts).toEqual({...hidden,logs:hidden.logs+1,snapshots:hidden.snapshots+1});
        await projectTab(page,'editor');const inactive={...counts};await seedBatchStates(producer,selected.id,['error']);await page.clock.runFor(65000);expect(counts).toEqual(inactive);
        await projectTab(page,'translator');await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Error');await settledTranslationReads(page);
        expect(counts).toEqual({...inactive,logs:inactive.logs+1,snapshots:inactive.snapshots+1});
        await testInfo.attach('translation-offline-recovery-counts.json',{body:JSON.stringify({disconnected,hidden,inactive,resumed:counts},null,2),contentType:'application/json'});
    }finally{await page.evaluate(()=>{delete document.hidden;});await producer?.close();await cleanup(page,[selected]);}
});

test('translator paginates batches rather than retries and keeps filters, failed reads and selected-file history readable',async({page},testInfo)=>{
    await login(page);let selected,release;
    try {
        selected=await importProject(page,'Batch history <literal>');await finalize(page,selected);
        const states=Array.from({length:21},(_,index)=>['translated','error','sent'][index%3]);
        const history=await prepareBatches(page,selected,states);
        await createAttemptHistory(page,selected.id,[['dialogue.json',25]]);
        await openProject(page,selected);await page.locator('#v3-translator-log-file').selectOption('scene-00.json');
        const entries=page.locator('#v3-translator-log-entries article[data-batch-id]');
        await expect(entries).toHaveCount(20);await expect(page.locator('#v3-translator-log-page')).toHaveText('1 / 2');
        await page.locator('#v3-translator-log-next').click();await expect(entries).toHaveCount(1);await expect(page.locator('#v3-translator-log-page')).toHaveText('2 / 2');
        await page.locator('#v3-translator-log-filter').selectOption('error');await expect(entries).toHaveCount(7);
        expect(await entries.locator('[data-batch-state]').allTextContents()).toEqual(Array(7).fill('Error'));
        await page.locator('#v3-translator-log-filter').selectOption('success');await expect(entries).toHaveCount(7);
        expect(await entries.locator('[data-batch-state]').allTextContents()).toEqual(Array(7).fill('Translated'));
        const batches='**/api/v1/projects/'+selected.id+'/translation-batches?**';
        const outage=route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic history outage'})});
        await page.route(batches,outage);await page.locator('#v3-translator-logs-refresh').click();await expect(page.locator('#v3-translator-log-status')).toContainText('Could not load');
        const retained=await entries.evaluateAll(rows=>rows.map(row=>row.dataset.batchId));
        await page.evaluate(()=>I18N.setLang('pl'));await expect(page.locator('#v3-translator-log-status')).toContainText('Nie udało się');
        expect(await entries.locator('[data-batch-state]').allTextContents()).toEqual(Array(7).fill('Przetłumaczono'));
        expect(await entries.evaluateAll(rows=>rows.map(row=>row.dataset.batchId))).toEqual(retained);
        await page.locator('#v3-translator-log-file').selectOption('dialogue.json');await expect(entries).toHaveCount(0);
        await page.unroute(batches,outage);await page.locator('#v3-translator-logs-refresh').click();await expect(page.locator('#v3-translator-log-status')).toHaveText('');
        await page.locator('#v3-translator-log-filter').selectOption('all');await expect(entries).toHaveCount(1);
        const singleFeed=await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/translation-batches?file_key=dialogue.json&page=1&per_page=20&filter=all'),selected.id);
        expect(singleFeed.total).toBe(1);expect(singleFeed.items[0].attempts_total).toBe(25);await expect(page.locator('#v3-translator-log-page')).toHaveText('1 / 1');
        await page.locator('#v3-translator-log-file').selectOption('scene-00.json');await expect(entries).toHaveCount(20);
        let seen;const received=new Promise(resolve=>{seen=resolve;}),barrier=new Promise(resolve=>{release=resolve;});
        await page.route(batches,async route=>{const response=await route.fetch();seen();await barrier;try{await route.fulfill({response});}catch{}},{times:1});
        await page.locator('#v3-translator-log-filter').selectOption('success');await received;await page.locator('#v3-translator-log-file').selectOption('dialogue.json');
        await expect(entries).toHaveCount(0);release();await expect(entries).toHaveCount(0);
        await page.locator('#v3-translator-log-filter').selectOption('all');await expect(entries).toHaveCount(1);
        await openFileTranslationDetails(page,'scene-00.json');await expect(page.locator('#v3-translator-job-dialog #v3-translator-logs-panel')).toBeVisible();
        await expect(page.locator('#v3-translator-job-details')).toContainText(history.job_id);await expect(page.locator('#v3-translator-job-details h4')).toHaveText('scene-00.json');
        await page.locator('#v3-translator-job-close').click();await expect(page.locator('#v3-translator-job-dialog')).toBeHidden();
        await expect(page.locator('.v3-translator-insights #v3-translator-logs-panel')).toBeVisible();
        await page.locator('#v3-translator-log-file').selectOption('');await expect(entries).toHaveCount(20);
        for(const theme of ['light','dark'])for(const width of [1440,390,320]) {
            await page.setViewportSize({width,height:1000});await page.evaluate(theme=>{localStorage.setItem('gtr_theme',theme);document.documentElement.dataset.theme=theme;},theme);
            await page.locator('#v3-translator-search').fill(width<1024?'scene':'');await page.evaluate(()=>window.scrollTo(0,0));
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            const controls=await page.locator('#v3-translator-panel button,#v3-translator-panel select,#v3-translator-panel summary').evaluateAll(items=>items.map(item=>({label:item.getAttribute('aria-label')||item.textContent,rect:item.getBoundingClientRect().toJSON()})).filter(item=>item.rect.width>0&&item.rect.height>0));
            expect(controls.filter(item=>item.rect.width<(width<1024?43.5:30)||item.rect.height<(width<1024?43.5:30))).toEqual([]);
            await testInfo.attach('batch-feed-'+theme+'-'+width+'.json',{body:JSON.stringify(controls,null,2),contentType:'application/json'});
            await page.screenshot({path:testInfo.outputPath('batch-feed-'+theme+'-'+width+'.png'),fullPage:true});
        }
    }finally{release?.();await cleanup(page,[selected]);}
});

async function openFileTranslationDetails(page,file='dialogue.json') {
    const row=page.locator('#v3-translator-file-rows tr[data-file-key="'+file+'"]');
    const logs=row.locator('[data-translation-logs="'+file+'"]');
    // A refresh can replace the row between pointer down and activation.
    // Retry only opening the disclosure, never the history request itself.
    await expect(async()=>{
        if(!await row.locator('details').evaluate(details=>details.open))await row.locator('summary').click({timeout:2000});
        await expect(logs).toBeVisible({timeout:1000});
    }).toPass({timeout:5000});
    const [scopedRead]=await Promise.all([
        page.waitForResponse(response=>{
            const url=new URL(response.url());return url.pathname.endsWith('/translation-batches')&&url.searchParams.get('file_key')===file&&url.searchParams.get('per_page')==='20'&&response.status()===200;
        }),
        logs.click({timeout:5000}),
    ]);
    await expect(page.locator('#v3-translator-job-dialog')).toBeVisible();
    expect((await scopedRead.json()).file_key).toBe(file);
    await expect(page.locator('#v3-translator-log-entries')).toHaveAttribute('aria-busy','false');
}

// Compare inside the page and clear the textarea synchronously. An unexpected
// paste must never reach the test logs, assertion messages or attachments.
function installExchangeProbe(node,{windowsWebKit,expected}) {
    const id=crypto.randomUUID(),keyboard='ScriptNeko keyboard '+id,api='ScriptNeko API '+id+'\n日本語 🐈';
    const probe=document.createElement('textarea');
    probe.dataset.clipboardProbe=id;probe.value=keyboard;
    probe.setAttribute('aria-label','Synthetic native clipboard qualification');
    const normalized=expected.replace(/\r\n/g,'\n');
    probe.addEventListener('input',()=>{
        const value=probe.value.replace(/\r\n/g,'\n');
        probe.value='';
        probe.dataset.result=value===keyboard?'keyboard':value===api?'api':
            !value?'empty':value===normalized?'payload':'unexpected';
    });
    node.append(probe);
    if(windowsWebKit){
        // A distinct write from a trusted button click exercises the same API
        // as the application independently of the keyboard clipboard path.
        const button=document.createElement('button');
        button.type='button';button.dataset.clipboardControl=id;button.textContent='Synthetic API clipboard control';
        button.addEventListener('click',async()=>{
            try{await navigator.clipboard.writeText(api);button.dataset.result='fulfilled';}
            catch{button.dataset.result='rejected';}
        },{once:true});
        node.append(button);
    }
    return id;
}

function observeExchangeWrite(expected) {
    const clipboard=navigator.clipboard,original=clipboard.writeText;
    const descriptor=Object.getOwnPropertyDescriptor(clipboard,'writeText');
    const state={calls:0,exact:false,fulfilled:false};
    Object.defineProperty(clipboard,'writeText',{configurable:true,value:function(...args){
        state.calls++;state.exact=args.length===1&&args[0]===expected;
        const result=Reflect.apply(original,this,args);
        result.then(()=>{state.fulfilled=true;},()=>{state.fulfilled=false;});
        return result;
    }});
    return {state,restore(){
        if(descriptor)Object.defineProperty(clipboard,'writeText',descriptor);
        else delete clipboard.writeText;
    }};
}

async function expectNativeExchangeCopy(page,context,browserName,technical,expected,testInfo) {
    if(browserName==='chromium')await context.grantPermissions(['clipboard-read','clipboard-write'],{origin});
    const windowsWebKit=browserName==='webkit'&&process.platform==='win32';
    const copy=technical.locator('[data-exchange-copy="raw"]');
    await expect(copy).toHaveAttribute('aria-label',/.+/);
    const marker=await technical.evaluate(installExchangeProbe,{windowsWebKit,expected});
    const probe=technical.locator('[data-clipboard-probe="'+marker+'"]');
    const control=technical.locator('[data-clipboard-control="'+marker+'"]');
    async function paste(previous,allowKeyboardOnly=false) {
        let result,attempts=0,onlyKeyboard=true;
        const read=async()=>{
            await probe.evaluate(node=>{node.value='';node.dataset.result='empty';node.focus();});
            await probe.press('ControlOrMeta+V');
            result=await probe.getAttribute('data-result');attempts++;
            if(result!=='keyboard')onlyKeyboard=false;
            // Only repeated, exact returns of our keyboard marker qualify as
            // split clipboard paths. An unknown value is never retried.
            if(allowKeyboardOnly&&onlyKeyboard&&attempts>=4)return true;
            return !(windowsWebKit&&result==='empty'||browserName==='webkit'&&result===previous);
        };
        if(!await read())await expect.poll(read).toBe(true);
        return result;
    }
    let observer;
    try {
        await probe.selectText();await probe.press('ControlOrMeta+C');
        expect(await paste()).toBe('keyboard');
        let previous='keyboard';
        if(windowsWebKit){
            await control.click();await expect(control).toHaveAttribute('data-result','fulfilled');
            previous=await paste('keyboard',true);
            expect(['api','keyboard']).toContain(previous);
            observer=await page.evaluateHandle(observeExchangeWrite,expected);
        }
        const copied=await page.evaluate(()=>I18N.t('v3.translator.exchangeCopied'));
        await copy.click();await expect(copy).toHaveText(copied);
        const actual=await paste(previous,windowsWebKit&&previous==='keyboard');
        if(observer)expect(await observer.evaluate(item=>item.state)).toEqual({calls:1,exact:true,fulfilled:true});
        if(windowsWebKit&&previous==='keyboard'&&actual==='keyboard'){
            testInfo.annotations.push({type:'clipboard-limit',description:'Windows WebKit verified the exact writeText call. Native paste retained the keyboard marker after both API writes.'});
            await testInfo.attach('windows-webkit-clipboard.json',{contentType:'application/json',body:JSON.stringify({
                platform:'win32',browser:'webkit',keyboardRoundTrip:true,controlWriteFulfilled:true,
                applicationWriteExact:true,applicationWriteFulfilled:true,nativePasteVerified:false
            })});
        }else expect(actual).toBe('payload');
    } finally {
        if(observer){await observer.evaluate(item=>item.restore());await observer.dispose();}
        if(windowsWebKit)await control.evaluate(node=>node.remove());
        await probe.evaluate(node=>node.remove());await copy.focus();await expect(copy).toBeFocused();
    }
}

test('translator batch bars follow one lifecycle and expose frozen matching rows before lazy technical messages on desktop and mobile',async({page,context,browserName},testInfo)=>{
    await login(page);let selected;
    try {
        selected=await importProject(page,'Friendly batch lifecycle');await finalize(page,selected);
        const history=await prepareBatches(page,selected,['sent','translated','error','translated']);
        const [first,narrator,failed,older]=history.records;
        const file=(await page.request.get(origin+'/api/v1/projects/'+selected.id+'/files')).ok();expect(file).toBe(true);
        const entriesBefore=await page.evaluate(async id=>{const files=await scriptNekoApi.request('/api/v1/projects/'+id+'/files');const file=files.files.find(item=>item.file_key==='scene-00.json');return (await scriptNekoApi.request('/api/v1/projects/'+id+'/documents/'+file.document_id+'/entries?limit=100&offset=0')).dialogues;},selected.id);
        const reads={batches:0,attempts:0};
        page.on('request',request=>{const path=new URL(request.url()).pathname;if(/\/api\/v1\/jobs\/[^/]+\/batches\//.test(path))reads.batches++;if(/\/api\/v1\/jobs\/[^/]+\/attempts\//.test(path))reads.attempts++;});
        await openProject(page,selected);await page.evaluate(()=>I18N.setLang('pl'));await openFileTranslationDetails(page,'scene-00.json');
        const cards=page.locator('#v3-translator-log-entries article[data-batch-id]');await expect(cards).toHaveCount(4);
        expect(reads).toEqual({batches:0,attempts:0});expect(await cards.locator('details.v3-translator-batch').evaluateAll(items=>items.every(item=>!item.open))).toBe(true);
        const number=(await page.request.get(origin+'/api/v1/projects/'+selected.id+'/translation-batches?file_key=scene-00.json')).json();
        const stableNumber=(await number).items.find(item=>item.batch_id===first.batch_id).batch_number;
        await expect(batchCard(page,first.batch_id).locator('summary.v3-translator-batch-toggle')).toContainText('Paczka #'+stableNumber);
        await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Wysłano');
        const friendly=await openBatch(page,first.batch_id);expect(reads).toEqual({batches:1,attempts:0});
        await expect(friendly.locator('thead')).toContainText('Postać');await expect(friendly.locator('thead')).toContainText('Wysłano');await expect(friendly.locator('thead')).toContainText('Tłumaczenie');
        const rows=friendly.locator('tbody tr[data-row-id]');await expect(rows).toHaveCount(2);
        await expect(rows.nth(0).locator('[data-table-col="speaker"]')).toHaveText('Setsuna');await expect(rows.nth(1).locator('[data-table-col="speaker"]')).toHaveText('Karen <literal> 日本語');
        await expect(rows.nth(0).locator('[data-table-col="source"]')).toHaveText('Source 000: Hello <b>literal & 日本語 🐈</b>');
        expect(await friendly.locator('img,script').count()).toBe(0);
        const technical=await openBatchTechnical(page,first.batch_id);await expect(technical.locator('pre[data-exchange-block="system"]')).toBeVisible();
        expect(reads).toEqual({batches:1,attempts:1});
        const exchange=(await (await page.request.get(origin+'/api/v1/jobs/'+history.job_id+'/attempts/'+first.attempt_id)).json());
        expect(await technical.locator('pre[data-exchange-block="system"]').evaluate(node=>node.textContent)).toBe(exchange.request.system);
        expect(await technical.locator('pre[data-exchange-block="user"]').evaluate(node=>node.textContent)).toBe(exchange.request.user);
        await expect(technical.locator('pre[data-exchange-block="raw"]')).toHaveCount(0);
        await seedBatchStates(page,selected.id,['saving','translated','error','translated']);
        await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Zapisywanie',{timeout:6000});
        await expect(rows.nth(0).locator('[data-table-col="target"]')).toHaveText('PL · line-000 · Source 000: Hello <b>literal & 日本語 🐈</b>');
        await expect(rows.nth(1).locator('[data-table-col="target"]')).toHaveText('PL · line-001 · Source 001: Hello <b>literal & 日本語 🐈</b>');
        await expect(technical.locator('pre[data-exchange-block="raw"]')).toContainText('line-001::');
        const received=(await (await page.request.get(origin+'/api/v1/jobs/'+history.job_id+'/attempts/'+first.attempt_id)).json());
        expect(received.response.text.startsWith('line-001::')).toBe(true);
        expect(await technical.locator('pre[data-exchange-block="raw"]').evaluate(node=>node.textContent)).toBe(received.response.text);
        await expectNativeExchangeCopy(page,context,browserName,technical,received.response.text,testInfo);
        await seedBatchStates(page,selected.id,['translated','translated','error','translated']);
        await expect(batchCard(page,first.batch_id).locator('[data-batch-state]')).toHaveText('Przetłumaczono',{timeout:6000});
        await expect(cards).toHaveCount(4);await expect(batchCard(page,first.batch_id)).toHaveCount(1);await expect(batchCard(page,first.batch_id).locator('summary.v3-translator-batch-toggle')).toContainText('Paczka #'+stableNumber);
        const retry=await seedBatchStates(page,selected.id,['translated','translated','sent','translated']);
        expect(retry.records[2].number).toBe(2);expect(retry.records[2].batch_id).toBe(failed.batch_id);
        await expect(batchCard(page,failed.batch_id).locator('[data-batch-state]')).toHaveText('Wysłano',{timeout:6000});await expect(cards).toHaveCount(4);
        const narration=await openBatch(page,narrator.batch_id);await expect(narration.locator('[data-row-id="line-002"] [data-table-col="speaker"]')).toHaveText('Narrator');
        await expect(narration.locator('[data-row-id="line-003"] [data-table-col="speaker"]')).toHaveText('Unknown-file');
        // Updating current metadata does not reinterpret the historical request.
        await page.evaluate(async id=>{const config=await scriptNekoApi.request('/api/v1/projects/'+id+'/configuration');await scriptNekoApi.request('/api/v1/projects/'+id+'/configuration',{method:'PATCH',json:{revision:config.revision,characters:config.characters.map(character=>({...character,name:character.name==='Setsuna'?'Changed current name':character.name}))}});},selected.id);
        await page.locator('#v3-translator-logs-refresh').click();await expect(page.locator('#v3-translator-log-entries')).toHaveAttribute('aria-busy','false');await expect(rows.nth(0).locator('[data-table-col="speaker"]')).toHaveText('Setsuna');
        await friendly.evaluate(node=>{window.__retainedFriendlyTable=node.querySelector('table');window.__retainedBatchRaw=node.querySelector('[data-exchange-block="raw"]');});
        await page.locator('#v3-translator-logs-refresh').click();await expect(page.locator('#v3-translator-log-entries')).toHaveAttribute('aria-busy','false');
        expect(await friendly.evaluate(node=>node.querySelector('table')===window.__retainedFriendlyTable&&node.querySelector('[data-exchange-block="raw"]')===window.__retainedBatchRaw)).toBe(true);
        await seedBatchStates(page,selected.id,['translated','translated','sent','translated'],{recordRaw:false});
        const oldTechnical=await openBatchTechnical(page,older.batch_id);await expect(oldTechnical.locator('.v3-translator-exchange-notice')).toContainText('nie');
        await expect(oldTechnical.locator('pre[data-exchange-block="raw"]')).toHaveCount(0);await expect(oldTechnical.locator('pre[data-exchange-block="parsed"]')).toContainText('line-006');
        await oldTechnical.locator('summary').click();await technical.locator('summary').click();
        for(const theme of ['light','dark'])for(const width of [1440,390,320]) {
            await page.setViewportSize({width,height:width===1440?1000:844});await page.evaluate(theme=>{localStorage.setItem('gtr_theme',theme);document.documentElement.dataset.theme=theme;},theme);
            await friendly.scrollIntoViewIfNeeded();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            const geometry=await friendly.evaluate(node=>({card:node.getBoundingClientRect().toJSON(),table:node.querySelector('table').getBoundingClientRect().toJSON(),caption:node.querySelector('caption.v3-translator-batch-file').getBoundingClientRect().toJSON(),rows:[...node.querySelectorAll('tbody td')].map(cell=>({column:cell.dataset.tableCol,rect:cell.getBoundingClientRect().toJSON()})),controls:[...node.querySelectorAll('summary,select,button')].map(control=>({label:control.getAttribute('aria-label')||control.textContent,rect:control.getBoundingClientRect().toJSON()})).filter(control=>control.rect.width>0&&control.rect.height>0)}));
            expect(geometry.table.right).toBeLessThanOrEqual(width+1);expect(geometry.rows.every(cell=>cell.rect.width>0&&cell.rect.right<=width+1)).toBe(true);
            if(width<1024) {
                expect(geometry.caption.width).toBeGreaterThanOrEqual(geometry.table.width-1);
                expect(geometry.caption.right).toBeLessThanOrEqual(geometry.table.right+1);
                expect(geometry.caption.height).toBeLessThanOrEqual(32);
                expect(geometry.controls.filter(control=>control.rect.width<43.5||control.rect.height<43.5)).toEqual([]);
            }
            await testInfo.attach('friendly-batch-'+theme+'-'+width+'.json',{body:JSON.stringify(geometry,null,2),contentType:'application/json'});
            await page.screenshot({path:testInfo.outputPath('friendly-batch-'+theme+'-'+width+'.png'),fullPage:true});
        }
        const entriesAfter=await page.evaluate(async id=>{const files=await scriptNekoApi.request('/api/v1/projects/'+id+'/files');const file=files.files.find(item=>item.file_key==='scene-00.json');return (await scriptNekoApi.request('/api/v1/projects/'+id+'/documents/'+file.document_id+'/entries?limit=100&offset=0')).dialogues;},selected.id);
        expect(entriesAfter).toEqual(entriesBefore);await page.locator('#v3-translator-job-close').click();
    }finally{await cleanup(page,[selected]);}
});

test('translator batch technical history pages over one hundred retries and rejects stale detail reads without issuing job commands',async({page})=>{
    await withOverlayPreparation(page,()=>login(page));let selected,release;
    try {
        selected=await importProject(page,'Batch technical history and read failure');await finalize(page,selected);
        const history=await prepareBatches(page,selected,Array(21).fill('sent'));
        const initial=await createAttemptHistory(page,selected.id,[['dialogue.json',100]]);
        const extra=await page.evaluate(id=>scriptNekoApi.request('/__fixture_translator_attempts',{json:{project_id:id,file_key:'dialogue.json',count:3}}),selected.id);
        const file=(await fileJob(page,selected.id,'dialogue.json')).job;
        const feed=(await (await page.request.get(origin+'/api/v1/projects/'+selected.id+'/translation-batches?file_key=dialogue.json')).json());
        expect(feed.total).toBe(1);const retryBatch=feed.items[0];expect(retryBatch.attempts_total).toBe(103);
        await withOverlayPreparation(page,()=>openProject(page,selected));await openFileTranslationDetails(page);
        const technical=await openBatchTechnical(page,retryBatch.batch_id);
        const chooser=technical.locator('select[data-batch-attempt]');await expect(chooser.locator('option')).toHaveCount(100);await expect(chooser).toHaveValue(extra.records[2].id);
        await expect(technical.locator('[data-batch-attempt-pagination]')).toHaveText('1 / 2');
        await technical.locator('[data-batch-attempt-page="next"]').click();await expect(chooser.locator('option')).toHaveCount(3);await expect(technical.locator('[data-batch-attempt-pagination]')).toHaveText('2 / 2');
        expect(new Set(await chooser.locator('option').evaluateAll(options=>options.map(option=>option.value)))).toEqual(new Set(initial['dialogue.json'].records.slice(0,3).map(record=>record.id)));
        await technical.locator('[data-batch-attempt-page="previous"]').click();await expect(chooser.locator('option')).toHaveCount(100);await expect(page.locator('#v3-translator-log-entries article[data-batch-id]')).toHaveCount(1);
        let mutations=0;page.on('request',request=>{if(request.method()!=='GET'&&new URL(request.url()).pathname.startsWith('/api/v1/jobs/'))mutations++;});
        await page.locator('#v3-translator-log-file').selectOption('scene-00.json');await expect(page.locator('#v3-translator-log-entries article[data-batch-id]')).toHaveCount(20);
        const latest=history.records[20];let fail=true;
        await page.route('**/api/v1/jobs/'+history.job_id+'/batches/'+latest.batch_id+'?**',async route=>{if(fail){await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({success:false,error:'Synthetic batch detail outage'})});}else await route.continue();});
        const latestDisclosure=batchCard(page,latest.batch_id).locator('details.v3-translator-batch');await latestDisclosure.locator('summary.v3-translator-batch-toggle').click();
        const retry=latestDisclosure.locator('[data-batch-retry]');await expect(retry).toBeVisible();fail=false;await retry.click();await expect(latestDisclosure.locator('table[data-batch-translations]')).toBeVisible();
        await page.locator('#v3-translator-log-next').click();await expect(page.locator('#v3-translator-log-page')).toHaveText('2 / 2');
        const oldest=history.records[0];let seen,done;const held=new Promise(resolve=>{seen=resolve;}),finished=new Promise(resolve=>{done=resolve;}),barrier=new Promise(resolve=>{release=resolve;});
        await page.route('**/api/v1/jobs/'+history.job_id+'/batches/'+oldest.batch_id+'?**',async route=>{const response=await route.fetch(),data=await response.json();data.rows[0].source='obsolete-batch-detail';seen();await barrier;try{await route.fulfill({response,json:data});}catch{}finally{done();}},{times:1});
        await batchCard(page,oldest.batch_id).locator('summary.v3-translator-batch-toggle').click();await held;
        await page.locator('#v3-translator-log-file').selectOption('dialogue.json');await expect(page.locator('#v3-translator-log-entries article[data-batch-id]')).toHaveCount(1);
        release();await finished;await expect(page.locator('#v3-translator-log-entries')).not.toContainText('obsolete-batch-detail');await expect(batchCard(page,oldest.batch_id)).toHaveCount(0);
        expect(mutations).toBe(0);expect(file.id).toBe(retryBatch.job_id);
    }finally{release?.();await cleanup(page,[selected]);}
});
