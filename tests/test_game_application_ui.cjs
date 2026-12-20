'use strict';
// Real OPFS handles and streamed browser writes against tiny synthetic bytes.
// No OS picker, installed game, production data or translation provider is used.
const {test,expect}=require('./editor_ui_public.cjs');
const {createHash,randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_GAME_APPLICATION_ORIGIN;
const original='Original inert game archive.\n',translated='Localized inert game archive.\n';
const hash=text=>createHash('sha256').update(text).digest('hex');
const sourceImport='b'.repeat(32);
async function setup(page,{wrongFolder=false,unsupported=false,user=1}={}){
    const directory='game-application-ui-'+randomUUID(),errors=[],requests=[],selections=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(({directory,initial,unsupported})=>{
        localStorage.setItem('gtr_lang','en');
        if(unsupported){Object.defineProperty(window,'showDirectoryPicker',{value:undefined,configurable:true});return;}
        window.showDirectoryPicker=async()=>{
            const root=await navigator.storage.getDirectory(),folder=await root.getDirectoryHandle(directory,{create:true});
            const file=await folder.getFileHandle('game.dat',{create:true}),writer=await file.createWritable();
            await writer.write(initial);await writer.close();return folder;
        };
    },{directory,initial:wrongFolder?'Unrelated installation.\n':original,unsupported});
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    // This suite exercises the explicit remote-browser capability path.
    await page.route('**/api/v1/projects/*/game-installation',route=>route.fulfill({json:{
        success:true,available:false,revision:null,directory:null,executable:null,application:null}}));
    await page.route('**/api/v1/projects/*/game-assets',route=>route.fulfill({json:{available:true}}));
    await page.route('**/api/v1/projects/*/game-assets/application-plan',route=>{
        const id=new URL(route.request().url()).pathname.split('/')[4];
        return route.fulfill({json:{schema_version:1,project_id:id,source_import_id:sourceImport,fingerprint:'c'.repeat(64),
            files:[{name:'game.dat',path:'game.dat',size:Buffer.byteLength(original),sha256:hash(original)}]}});
    });
    let releaseExport,exportOperation,readyStream,exportCancelled=false,exportStreams=0,cancelLostAck=false;
    const exportGate=new Promise(resolve=>releaseExport=resolve),streamRequested=new Promise(resolve=>readyStream=resolve);
    const ready=(id,operation,include_images)=>({import_id:operation,source_import_id:sourceImport,kind:'export',state:'ready',revision:2,
        selection:{include_images},
        project:{id,folder:'Fixture',name:'Fixture'},outputs:[{name:'game.dat',size:Buffer.byteLength(translated),sha256:hash(translated)}]});
    await page.route('**/api/v1/projects/*/game-assets/exports',route=>{
        const id=new URL(route.request().url()).pathname.split('/')[4],body=route.request().postDataJSON();
        expect(Object.keys(body).sort()).toEqual(['include_images','operation_id']);expect(typeof body.include_images).toBe('boolean');
        exportOperation={id,operation:body.operation_id,include_images:body.include_images};requests.push('prepare');selections.push(body.include_images);
        return route.fulfill({json:{...ready(id,body.operation_id,body.include_images),state:'preparing',revision:1,outputs:[],progress:{phase:'export',done:0,total:1}}});
    });
    await page.route('**/api/v1/projects/*/game-assets/exports/*/cancel',route=>{
        expect(route.request().method()).toBe('POST');expect(route.request().postDataJSON()).toEqual({});
        expect(new URL(route.request().url()).pathname).toContain('/exports/'+exportOperation.operation+'/cancel');
        requests.push('cancel');exportCancelled=true;
        if(cancelLostAck){cancelLostAck=false;return route.abort('failed');}
        return route.fulfill({json:{...ready(exportOperation.id,exportOperation.operation,exportOperation.include_images),
            state:'cancelling',revision:2,outputs:[],progress:{phase:'cancelling'}}});
    });
    await page.route('**/api/v1/game-assets/imports/*/events',async route=>{
        exportStreams++;readyStream();await exportGate;
        const receipt=ready(exportOperation.id,exportOperation.operation,exportOperation.include_images);
        if(exportCancelled)Object.assign(receipt,{state:'cancelled',revision:3,outputs:[],progress:{phase:'cancelled'}});
        try{await route.fulfill({status:200,contentType:'text/event-stream',headers:{'Cache-Control':'no-cache'},
            body:'event: progress\ndata: '+JSON.stringify(receipt)+'\n\n'});}catch{/* Cancelling detaches the first observer and follows the cancellation receipt. */}
    });
    await page.route('**/api/v1/projects/*/game-assets/exports/*/files/game.dat',route=>{
        requests.push('download');return route.fulfill({status:200,contentType:'application/octet-stream',body:translated});
    });
    if(user!==1){
        await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
        await page.evaluate(async()=>{
            const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
            await scriptNekoApi.request('/api/v1/projects/'+config.PROJECT_ID+'/members/2/roles',{method:'PUT',json:{roles:['translator']}});
        });
    }
    await page.goto(origin+'/__fixture_login?user='+user);await page.evaluate(()=>scriptNekoTestDOM.ready());
    const id=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
    return {directory,errors,requests,selections,id,releaseExport,streamRequested,streams:()=>exportStreams,
        loseNextCancelAcknowledgement:()=>{cancelLostAck=true;}};
}
async function files(page,directory){
    return page.evaluate(async directory=>{
        const root=await navigator.storage.getDirectory(),result={};let folder;
        try{folder=await root.getDirectoryHandle(directory);}catch{return result;}
        async function walk(handle,prefix=''){
            for await(const [name,item]of handle.entries()){
                try{
                    if(item.kind==='directory')await walk(item,prefix+name+'/');
                    else result[prefix+name]=await(await item.getFile()).text();
                }catch(error){
                    // Progress observations can race removal of temporary staging files.
                    // Missing entries are retried by expect.poll; other failures stay visible.
                    if(error.name!=='NotFoundError')throw error;
                }
            }
        }
        await walk(folder);return result;
    },directory);
}
async function revealTools(page){
    const toggle=page.locator('#mobile-tools-toggle');
    if(await toggle.isVisible()&&await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();
}

test('apply menu fits desktop and mobile; streamed export applies with a verified default backup',async({page},info)=>{
    const f=await setup(page);await expect(page.locator('#game-apply-toggle')).toBeVisible();
    for(const width of [1366,900,390])for(const theme of ['light','dark']){
        await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await revealTools(page);
        await page.locator('#game-apply-toggle').click();await expect(page.locator('#game-apply-menu')).toBeVisible();
        await expect(page.locator('#game-apply-backup')).toBeChecked();
        await expect(page.locator('#game-apply-images')).toBeChecked();await expect(page.locator('#game-apply-images')).toBeEnabled();
        await expect(page.locator('#game-apply-launch')).not.toBeChecked();await expect(page.locator('#game-apply-launch')).toBeDisabled();
        const box=await page.locator('#game-apply-menu').boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x+box.width).toBeLessThanOrEqual(width+1);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        expect(await page.locator('#game-apply-confirm').evaluate(button=>{
            const rect=button.getBoundingClientRect();return button.contains(document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2));
        })).toBe(true);
        await page.screenshot({path:info.outputPath('apply-menu-'+width+'-'+theme+'.png'),animations:'disabled'});
        await page.locator('#game-apply-toggle').click();await expect(page.locator('#game-apply-menu')).toBeHidden();
    }
    await page.locator('#game-apply-toggle').click();await page.locator('#game-apply-folder').click();
    await expect(page.locator('#game-apply-confirm')).toBeEnabled();await page.locator('#game-apply-confirm').click();
    await f.streamRequested;await expect(page.locator('#game-apply-progress')).toBeVisible();
    expect((await files(page,f.directory))['game.dat']).toBe(original);
    await expect(page.locator('#game-apply-confirm')).toBeDisabled();f.releaseExport();
    await expect.poll(async()=>(await files(page,f.directory))['game.dat']).toBe(translated);
    await expect.poll(async()=>Object.keys(await files(page,f.directory)).some(path=>/^\.scriptneko\/operations\/[^/]+\/receipt\.json$/.test(path))).toBe(true);
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    const result=await files(page,f.directory),backup=Object.entries(result).find(([path])=>/^\.scriptneko\/operations\/[^/]+\/originals\/0\.bin$/.test(path));
    expect(backup?.[1]).toBe(original);expect(result['.scriptneko/state-'+f.id+'.json']).toBeTruthy();
    expect(result['.scriptneko/application.json']).toBeUndefined();expect(f.requests).toEqual(['prepare','download']);expect(f.errors).toEqual([]);
});

test('a folder with different source bytes is rejected without changing its files',async({page})=>{
    const f=await setup(page,{wrongFolder:true});await expect(page.locator('#game-apply-toggle')).toBeVisible();
    await page.locator('#game-apply-toggle').click();await page.locator('#game-apply-folder').click();
    await expect(page.locator('#game-apply-confirm')).toBeEnabled();
    f.releaseExport();await page.locator('#game-apply-confirm').click();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','error');
    await expect(page.locator('#game-apply-status')).toContainText(/folder|source|changed|match|installation/i);
    const result=await files(page,f.directory);expect(result['game.dat']).toBe('Unrelated installation.\n');
    expect(Object.keys(result).filter(path=>path!=='game.dat')).toEqual([]);expect(f.errors).toEqual([]);
});

test('unsupported directory APIs explain the limitation and do not start an export',async({page})=>{
    const f=await setup(page,{unsupported:true});await expect(page.locator('#game-apply-toggle')).toBeVisible();
    await page.locator('#game-apply-toggle').click();await expect(page.locator('#game-apply-menu')).toBeVisible();
    await expect(page.locator('#game-apply-confirm')).toBeDisabled();await expect(page.locator('#game-apply-folder')).toBeDisabled();
    await expect(page.locator('#game-apply-launch')).not.toBeChecked();await expect(page.locator('#game-apply-launch')).toBeDisabled();
    await expect(page.locator('#game-apply-status')).toContainText(/browser|support|Chrome|Edge/i);
    expect(f.requests).toEqual([]);expect(await files(page,f.directory)).toEqual({});expect(f.errors).toEqual([]);
});

test('a non-admin project member is not offered filesystem application controls',async({page})=>{
    const f=await setup(page,{user:2});await expect(page.locator('#game-apply-toggle')).toHaveCount(0);
    expect(f.requests).toEqual([]);expect(f.errors).toEqual([]);
});

test('remote browser application keeps image selection enabled and sends an explicit false export mode',async({page})=>{
    const f=await setup(page);await revealTools(page);await page.locator('#game-apply-toggle').click();
    const images=page.locator('#game-apply-images');await expect(images).toBeChecked();await expect(images).toBeEnabled();
    await images.uncheck();await expect(page.locator('#game-apply-images-help')).toBeVisible();
    await page.locator('#game-apply-folder').click();await page.locator('#game-apply-confirm').click();
    await f.streamRequested;expect(f.selections).toEqual([false]);f.releaseExport();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    expect(f.requests).toEqual(['prepare','download']);expect(f.errors).toEqual([]);
});

test('remote cancel stops its exact export and waits for worker acknowledgement without touching game bytes',async({page})=>{
    const f=await setup(page);await revealTools(page);await page.locator('#game-apply-toggle').click();
    await page.locator('#game-apply-folder').click();await page.locator('#game-apply-confirm').click();
    await f.streamRequested;await expect(page.locator('#game-apply-cancel')).toBeVisible();
    await page.locator('#game-apply-cancel').click();await expect.poll(()=>f.requests).toEqual(['prepare','cancel']);
    await expect.poll(()=>f.streams()).toBe(2);
    await expect(page.locator('#game-apply-cancel')).toBeDisabled();
    await expect(page.locator('#game-apply-status')).not.toHaveAttribute('data-phase','cancelled');
    await expect(page.locator('#game-apply-progress-text')).toContainText(/cancell/i);
    await page.locator('#game-apply-cancel').dispatchEvent('click');expect(f.requests).toEqual(['prepare','cancel']);
    expect(await files(page,f.directory)).toEqual({'game.dat':original});
    f.releaseExport();await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','cancelled');
    await expect(page.locator('#game-apply-cancel')).toBeHidden();await expect(page.locator('#game-apply-confirm')).toBeEnabled();
    expect(await files(page,f.directory)).toEqual({'game.dat':original});expect(f.requests).toEqual(['prepare','cancel']);expect(f.errors).toEqual([]);
});

test('an unconfirmed remote cancellation blocks new applies until an explicit retry confirms the same export stopped',async({page})=>{
    const f=await setup(page);await revealTools(page);await page.locator('#game-apply-toggle').click();
    await page.locator('#game-apply-folder').click();await page.locator('#game-apply-confirm').click();await f.streamRequested;
    f.loseNextCancelAcknowledgement();await page.locator('#game-apply-cancel').click();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-i18n','gameApply.cancelUnconfirmed');
    await expect(page.locator('#game-apply-confirm')).toBeDisabled();await expect(page.locator('#game-apply-folder')).toBeDisabled();
    await expect(page.locator('#game-apply-cancel')).toBeEnabled();
    expect(f.requests).toEqual(['prepare','cancel']);expect(await files(page,f.directory)).toEqual({'game.dat':original});
    await page.locator('#game-apply-cancel').click();await expect.poll(()=>f.requests).toEqual(['prepare','cancel','cancel']);
    await expect.poll(()=>f.streams()).toBe(2);await expect(page.locator('#game-apply-cancel')).toBeDisabled();
    f.releaseExport();await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','cancelled');
    await expect(page.locator('#game-apply-confirm')).toBeEnabled();expect(await files(page,f.directory)).toEqual({'game.dat':original});
    expect(f.requests).toEqual(['prepare','cancel','cancel']);expect(f.errors).toEqual([]);
});
