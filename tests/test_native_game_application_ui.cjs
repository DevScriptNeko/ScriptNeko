'use strict';
// Native directory selection, exports, application and launching are all intercepted HTTP.
// No OS picker, installed directory, executable or paid provider is ever accessed.
const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_NATIVE_APPLICATION_ORIGIN;
const pattern='**/api/v1/projects/*/game-installation**';
async function setup(page,{directory=null,executable=null,recovery=false}={}){
    const commands=[],reads=[],errors=[],operations=new Map();
    const state={directory:directory?{name:directory}:null,executable:executable?{filename:executable}:null,
        application:null,nextDirectory:'Synthetic game',nextExecutable:'Synthetic game.exe',lostAck:false,abortBeforeAdmission:false,cancelLostAck:false,
        revision:'a'.repeat(64),generation:0,launchOutcome:'launched',nativeLaunchAttempts:0};
    const recoveryReceipt={success:true,operation_id:'f'.repeat(32),kind:'apply',state:'recovery_required',revision:3,
        progress:{phase:'recovery_required'},result:null,launch_game:false,launch:null,include_images:false,cancellation_requested:false,
        error:{code:'recovery_required',message:'Synthetic interrupted operation'}};
    if(recovery)state.application=recoveryReceipt;
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>{
        localStorage.setItem('gtr_lang','en');
        Object.defineProperty(window,'showDirectoryPicker',{value:undefined,configurable:true});
    });
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    const current=()=>({success:true,available:true,revision:state.revision,
        directory:state.directory,executable:state.executable,application:state.application});
    const changed=()=>{state.revision=(++state.generation).toString(16).padStart(64,'0');};
    function operation(kind,id,request={}){
        let release;
        const gate=new Promise(resolve=>release=resolve);
        const base={success:true,operation_id:id,kind,revision:1,error:null};
        const initial=['apply','recover'].includes(kind)
            ?{...base,state:'preparing',progress:{phase:kind==='apply'?'exporting':'restoring',done:0,total:2},result:null,
                launch_game:kind==='apply'&&request.launch_game===true,launch:null,include_images:kind==='apply'&&request.include_images===true,cancellation_requested:false}
            :{...base,state:kind==='launch'?'launching':'selecting',binding:kind==='folder'?state.directory:state.executable};
        const filesystemResult={status:kind==='recover'?'recovered':'completed',changed:1,backup:request.backup??true};
        const op={id,kind,receipt:initial,gate,streams:0,
            phase(phase){
                op.receipt={...op.receipt,state:'running',revision:op.receipt.revision+1,progress:{phase,done:1,total:2}};
                state.application=op.receipt;
            },
            cancelled(){
                expect(op.receipt.cancellation_requested).toBe(true);
                op.receipt={...op.receipt,state:'cancelled',revision:op.receipt.revision+1,
                    progress:{phase:'cancelled'},result:null,error:null,launch:null};
                state.application=op.receipt;release();
            },
            launching(){
                expect(kind).toBe('apply');expect(request.launch_game).toBe(true);
                op.receipt={...initial,state:'launching',revision:op.receipt.revision+1,
                    progress:{phase:'launching'},result:filesystemResult};state.application=op.receipt;
            },
            finish({failed=false,errorCode='permission_denied'}={}){
                if(['selected','launched','completed','failed','cancelled'].includes(op.receipt.state))return;
                if(op.receipt.cancellation_requested&&!['committing','launching'].includes(op.receipt.progress.phase))return op.cancelled();
                const revision=op.receipt.revision+1;
                if(kind==='folder'){
                    if(state.directory?.name!==state.nextDirectory)state.executable=null;
                    state.directory={name:state.nextDirectory};
                    changed();
                    op.receipt={...initial,state:'selected',revision,binding:state.directory};
                }else if(kind==='selection'){
                    state.executable={filename:state.nextExecutable};
                    state.directory??={name:state.nextDirectory};
                    changed();
                    op.receipt={...initial,state:'selected',revision,binding:state.executable};
                }else if(kind==='launch')op.receipt={...initial,state:'launched',revision,binding:state.executable};
                else{
                    let launch=null;
                    if(request.launch_game&&!failed){
                        state.nativeLaunchAttempts++;
                        launch={operation_id:'9'.repeat(32),state:state.launchOutcome,
                            error:state.launchOutcome==='launched'?null:{code:state.launchOutcome==='failed'?'launch_failed':'uncertain',message:'Synthetic launch outcome'}};
                    }
                    op.receipt={...initial,state:failed?'failed':'completed',revision,
                        progress:{phase:failed?'checking':'completed',done:2,total:2},
                        result:failed?null:filesystemResult,launch,
                        error:failed?{code:errorCode,message:errorCode==='export_failed'?'Synthetic verified export failure'
                            :errorCode==='storage_full'?'Synthetic storage exhaustion':'Synthetic denied write'}:null};
                    state.application=op.receipt;
                }
                release();
            }};
        operations.set(id,op);
        if(['apply','recover'].includes(kind))state.application=initial;
        return op;
    }
    page.on('close',()=>{for(const op of operations.values())op.finish();});
    await page.route(pattern,async route=>{
        const request=route.request(),path=new URL(request.url()).pathname;
        const base=path.match(/^\/api\/v1\/projects\/[^/]+\/game-installation/)?.[0];
        if(!base)return route.abort();
        const suffix=path.slice(base.length),method=request.method();
        if(method==='GET')reads.push(suffix);else commands.push({suffix,method,body:request.postDataJSON()});
        if(method==='GET'&&suffix==='')return route.fulfill({json:current()});
        const kinds={'/directory-selections':'folder','/executable-selections':'selection','/applications':'apply','/recoveries':'recover','/launches':'launch'};
        const cancel=suffix.match(/^\/applications\/([a-f0-9]{32})\/cancel$/);
        if(method==='POST'&&cancel){
            expect(request.postDataJSON()).toEqual({});
            const op=operations.get(cancel[1]);
            if(!op)return route.fulfill({status:404,json:{success:false,code:'not_found',error:'Unknown synthetic application'}});
            if(['preparing','running'].includes(op.receipt.state)&&!['committing','rolling_back'].includes(op.receipt.progress.phase)){
                op.receipt={...op.receipt,cancellation_requested:true,revision:op.receipt.revision+1};state.application=op.receipt;
            }
            if(state.cancelLostAck){state.cancelLostAck=false;return route.abort('failed');}
            return route.fulfill({status:['preparing','running'].includes(op.receipt.state)?202:200,json:op.receipt});
        }
        if(method==='POST'&&kinds[suffix]){
            if(suffix==='/applications'&&(typeof request.postDataJSON().launch_game!=='boolean'
                ||typeof request.postDataJSON().include_images!=='boolean'
                ||request.postDataJSON().launch_game&&!state.executable)){
                return route.fulfill({status:400,json:{success:false,code:'invalid',error:'Explicit launch choice and remembered executable required'}});
            }
            if(['/applications','/recoveries','/launches'].includes(suffix)&&request.postDataJSON().location_revision!==state.revision){
                return route.fulfill({status:409,json:{success:false,code:'binding_changed',error:'Synthetic stale installation binding'}});
            }
            if(suffix==='/applications'&&state.abortBeforeAdmission){state.abortBeforeAdmission=false;return route.abort('failed');}
            const op=operation(kinds[suffix],request.postDataJSON().operation_id,request.postDataJSON());
            if(op.kind==='apply'&&state.lostAck){op.finish();return route.abort('failed');}
            return route.fulfill({status:202,json:op.receipt});
        }
        const match=suffix.match(/^\/(?:operations|applications)\/([a-f0-9]{32})(\/events)?$/);
        const op=match&&operations.get(match[1]);
        if(method==='GET'&&op){
            if(!match[2])return route.fulfill({json:op.receipt});
            op.streams++;await op.gate;
            try{return await route.fulfill({contentType:'text/event-stream',headers:{'Cache-Control':'no-cache'},
                body:'event: progress\ndata: '+JSON.stringify(op.receipt)+'\n\n'});}catch{return;}
        }
        return route.fulfill({status:404,json:{success:false,code:'not_found',error:'No synthetic installation operation'}});
    });
    // An incorrect browser fallback must never prepare a real fixture export.
    await page.route('**/api/v1/projects/*/game-assets/exports',route=>route.fulfill({status:500,
        json:{success:false,code:'invalid',error:'Unexpected browser export in a native-only test'}}));
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    return {state,commands,reads,errors,operations,last:()=>[...operations.values()].at(-1),
        startExternalApplication:()=>operation('apply','e'.repeat(32),{backup:true,launch_game:false,include_images:false})};
}
async function revealTools(page){
    const toggle=page.locator('#mobile-tools-toggle');
    if(await toggle.isVisible()&&await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();
}
async function open(page,type){
    await revealTools(page);
    if(type==='launch'&&!await page.locator('#game-apply-menu').isVisible())await page.locator('#game-apply-toggle').click();
    const menu=page.locator('#game-'+type+'-menu');
    if(!await menu.isVisible())await page.locator('#game-'+type+'-toggle').click();
    await expect(menu).toBeVisible();
}
async function select(page,f,type){
    await open(page,type==='folder'?'apply':'launch');
    const previous=f.commands.length;
    await page.locator(type==='folder'?'#game-apply-folder':'#game-launch-choose').click();
    await expect.poll(()=>f.commands.length).toBe(previous+1);
    const op=f.last();await expect.poll(()=>op.streams).toBeGreaterThan(0);
    op.finish();
    if(type==='folder')await expect(page.locator('#game-apply-folder-name')).toHaveText(f.state.nextDirectory);
    else await expect(page.locator('#game-launch-name')).toHaveText(f.state.nextExecutable);
    return op;
}
function safeCommands(commands){
    for(const command of commands){
        expect(command.method).toBe('POST');
        if(/^\/applications\/[a-f0-9]{32}\/cancel$/.test(command.suffix)){expect(command.body).toEqual({});continue;}
        expect(command.body.operation_id).toMatch(/^[a-f0-9]{32}$/);
        const write=['/applications','/recoveries','/launches'].includes(command.suffix);
        expect(Object.keys(command.body).sort()).toEqual(command.suffix==='/applications'?['backup','include_images','launch_game','location_revision','operation_id']
            :write?['location_revision','operation_id']:['operation_id']);
        if(write)expect(command.body.location_revision).toMatch(/^[a-f0-9]{64}$/);
        if(command.suffix==='/applications')expect(typeof command.body.launch_game).toBe('boolean');
        if(command.suffix==='/applications')expect(typeof command.body.include_images).toBe('boolean');
    }
}

test('native cancel keeps observing the same application until rollback acknowledges cancellation, including reload',async({page},info)=>{
    const f=await setup(page,{directory:'Synthetic game',executable:'Synthetic game.exe'});
    await open(page,'apply');await page.locator('#game-apply-launch').check();await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.last()?.streams).toBe(1);const op=f.last();
    await page.locator('#game-apply-toggle').click();
    for(const width of [1366,390])for(const theme of ['light','dark']){
        await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        const meter=page.locator('#game-apply-meter'),button=page.locator('#game-apply-cancel');
        await expect(meter).toBeVisible();await expect(button).toBeEnabled();
        const box=await meter.boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);expect(box.y).toBeGreaterThanOrEqual(0);
        expect(box.x+box.width).toBeLessThanOrEqual(width+1);expect(box.y+box.height).toBeLessThanOrEqual(845);
        expect(await meter.evaluate(element=>element.scrollWidth<=element.clientWidth+1)).toBe(true);
        await meter.screenshot({path:info.outputPath('cancel-meter-'+width+'-'+theme+'.png'),animations:'disabled'});
    }
    await page.setViewportSize({width:1366,height:844});
    await page.locator('#game-apply-cancel').click();
    await expect.poll(()=>f.commands.filter(value=>value.suffix.endsWith('/cancel')).length).toBe(1);
    await expect(page.locator('#game-apply-cancel')).toBeDisabled();
    await expect(page.locator('#game-apply-progress-text')).toContainText(/cancell|restor/i);
    expect(op.receipt.state).toBe('preparing');expect(op.receipt.cancellation_requested).toBe(true);
    await expect(page.locator('#game-apply-status')).not.toHaveAttribute('data-phase','cancelled');
    await page.locator('#game-apply-cancel').dispatchEvent('click');
    expect(f.commands.filter(value=>value.suffix.endsWith('/cancel'))).toHaveLength(1);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect.poll(()=>op.streams).toBe(2);
    await expect(page.locator('#game-apply-cancel')).toBeDisabled();
    expect(f.commands.filter(value=>value.suffix==='/applications')).toHaveLength(1);
    expect(f.commands.filter(value=>value.suffix.endsWith('/cancel'))).toHaveLength(1);
    op.cancelled();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','cancelled');
    await expect(page.locator('#game-apply-progress-text')).toContainText(/cancelled/i);
    await expect(page.locator('#game-apply-cancel')).toBeHidden();
    expect(f.state.nativeLaunchAttempts).toBe(0);expect(f.commands.some(value=>value.suffix==='/launches')).toBe(false);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('lost cancellation acknowledgement never claims work stopped or retries the cancel automatically',async({page})=>{
    const f=await setup(page,{directory:'Synthetic game'});await open(page,'apply');await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.last()?.streams).toBe(1);const op=f.last();op.phase('applying');f.state.cancelLostAck=true;
    await page.locator('#game-apply-cancel').click();
    await expect(page.locator('#game-apply-status')).toContainText(/confirm|still|observ/i);
    await expect(page.locator('#game-apply-status')).not.toHaveAttribute('data-phase','cancelled');
    expect(op.receipt.cancellation_requested).toBe(true);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await expect.poll(()=>op.streams).toBe(2);
    expect(f.commands.filter(value=>value.suffix.endsWith('/cancel'))).toHaveLength(1);
    op.cancelled();await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','cancelled');
    expect(f.commands.filter(value=>value.suffix==='/applications')).toHaveLength(1);safeCommands(f.commands);expect(f.errors).toEqual([]);
});

for(const phase of ['committing','launching'])test('native cancellation is disabled after the '+phase+' cutoff and completion stays successful',async({page})=>{
    const f=await setup(page,{directory:'Synthetic game',executable:'Synthetic game.exe'});
    await open(page,'apply');await page.locator('#game-apply-launch').check();await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.last()?.streams).toBe(1);const op=f.last();
    if(phase==='launching')op.launching();else op.phase(phase);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await expect.poll(()=>op.streams).toBe(2);
    await expect(page.locator('#game-apply-cancel')).toBeVisible();await expect(page.locator('#game-apply-cancel')).toBeDisabled();
    await page.locator('#game-apply-cancel').dispatchEvent('click');
    expect(f.commands.some(value=>value.suffix.endsWith('/cancel'))).toBe(false);
    op.finish();await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    await expect(page.locator('#game-apply-status')).toContainText(/started|launched/i);
    expect(f.state.nativeLaunchAttempts).toBe(1);expect(f.commands.some(value=>value.suffix==='/launches')).toBe(false);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('native menus fit desktop/mobile and remember a folder before selecting the EXE without implicit commands',async({page},info)=>{
    const f=await setup(page);
    for(const width of [1366,390])for(const theme of ['light','dark']){
        await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await open(page,'apply');await expect(page.locator('#game-apply-backup')).toBeChecked();
        await expect(page.locator('#game-apply-folder')).toBeEnabled();
        await expect(page.locator('#game-apply-confirm')).toBeDisabled();
        const box=await page.locator('#game-apply-menu').boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x+box.width).toBeLessThanOrEqual(width+1);
        expect(await page.locator('#game-apply-folder').evaluate(button=>{
            const r=button.getBoundingClientRect();return button.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
        })).toBe(true);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath('native-menu-'+width+'-'+theme+'.png'),animations:'disabled'});
        await page.locator('#game-apply-toggle').click();
    }
    expect(f.commands).toEqual([]);
    await select(page,f,'folder');await select(page,f,'executable');
    await open(page,'apply');await expect(page.locator('#game-apply-folder-name')).toHaveText('Synthetic game');
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await open(page,'apply');await expect(page.locator('#game-apply-folder-name')).toHaveText('Synthetic game');
    await open(page,'launch');await expect(page.locator('#game-launch-name')).toHaveText('Synthetic game.exe');
    expect(f.commands.map(c=>c.suffix)).toEqual(['/directory-selections','/executable-selections']);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('EXE selection supplies the Apply folder and changing that folder refreshes the shared executable binding',async({page})=>{
    const f=await setup(page);await select(page,f,'executable');
    await open(page,'apply');await expect(page.locator('#game-apply-folder-name')).toHaveText('Synthetic game');
    await expect(page.locator('#game-apply-confirm')).toBeEnabled();
    f.state.nextDirectory='Another synthetic installation';await select(page,f,'folder');
    await open(page,'launch');await expect(page.locator('#game-launch-confirm')).toBeDisabled();
    await expect(page.locator('#game-launch-name')).not.toHaveText('Synthetic game.exe');
    expect(f.commands.map(c=>c.suffix)).toEqual(['/executable-selections','/directory-selections']);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('applying uses the default backup, keeps resident progress and resumes the same SSE operation after reload',async({page})=>{
    const f=await setup(page,{directory:'Remembered game',executable:'Remembered.exe'});
    await open(page,'apply');await expect(page.locator('#game-apply-backup')).toBeChecked();
    await expect(page.locator('#game-apply-images')).toBeChecked();
    await page.locator('#game-apply-confirm').click();await expect.poll(()=>f.operations.size).toBe(1);
    const op=f.last();await expect.poll(()=>op.streams).toBe(1);
    await expect(page.locator('#game-apply-progress')).toBeVisible();
    await page.locator('#game-apply-toggle').click();await expect(page.locator('#game-apply-menu')).toBeHidden();
    await expect(page.locator('#game-apply-progress')).toBeVisible();
    await open(page,'launch');await expect(page.locator('#game-launch-confirm')).toBeDisabled();
    expect(f.commands).toEqual([{suffix:'/applications',method:'POST',body:{operation_id:op.id,backup:true,include_images:true,launch_game:false,location_revision:f.state.revision}}]);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect.poll(()=>f.reads.includes('/applications/'+op.id)).toBe(true);
    await expect.poll(()=>op.streams).toBe(2);
    await expect(page.locator('#game-apply-progress')).toBeVisible();
    await open(page,'launch');await expect(page.locator('#game-launch-confirm')).toBeDisabled();
    expect(f.commands).toHaveLength(1);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    await expect(page.locator('#game-launch-confirm')).toBeEnabled();
    expect(f.commands).toHaveLength(1);safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('an unconfirmed application acknowledgement is checked by GET without issuing another apply command',async({page})=>{
    const f=await setup(page,{directory:'Remembered game'});f.state.lostAck=true;
    await open(page,'apply');await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.operations.size).toBe(1);const op=f.last();
    await expect(page.locator('#game-apply-recover')).toBeVisible();
    await expect(page.locator('#game-apply-recover')).toBeEnabled();
    await page.locator('#game-apply-recover').click();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    expect(f.reads).toContain('/applications/'+op.id);
    expect(f.commands.filter(c=>c.suffix==='/applications')).toHaveLength(1);
    expect(f.commands.filter(c=>c.suffix==='/recoveries')).toHaveLength(0);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('an application lost before admission requires GET404 and an explicit retry of the exact persisted request after reload',async({page})=>{
    const f=await setup(page,{directory:'Remembered game',executable:'Remembered.exe'});f.state.abortBeforeAdmission=true;
    await open(page,'apply');await page.locator('#game-apply-backup').uncheck();
    await page.locator('#game-apply-images').uncheck();
    await page.locator('#game-apply-launch').check();
    await page.locator('#game-apply-confirm').click();await expect.poll(()=>f.commands.length).toBe(1);
    const original=structuredClone(f.commands[0]);
    expect(original.body.backup).toBe(false);expect(original.body.include_images).toBe(false);
    expect(original.body.launch_game).toBe(true);expect(f.operations.size).toBe(0);
    await expect(page.locator('#game-apply-recover')).toBeVisible();
    await page.locator('#game-apply-recover').click();
    await expect(page.locator('#game-apply-recover')).toHaveAttribute('data-i18n','gameLaunch.retryOriginal');
    expect(f.reads).toContain('/applications/'+original.body.operation_id);
    expect(f.commands).toHaveLength(1);expect(f.operations.size).toBe(0);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await open(page,'apply');
    await expect(page.locator('#game-apply-recover')).toHaveAttribute('data-i18n','gameLaunch.retryOriginal');
    await expect(page.locator('#game-apply-backup')).not.toBeChecked();
    await expect(page.locator('#game-apply-images')).not.toBeChecked();
    await expect(page.locator('#game-apply-launch')).toBeChecked();
    expect(f.reads.filter(path=>path==='/applications/'+original.body.operation_id).length).toBeGreaterThanOrEqual(2);
    expect(f.commands).toHaveLength(1);expect(f.operations.size).toBe(0);
    await page.locator('#game-apply-recover').click();await expect.poll(()=>f.commands.length).toBe(2);
    expect(f.commands[1]).toEqual(original);expect(f.operations.size).toBe(1);
    const op=f.last();await expect.poll(()=>op.streams).toBe(1);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    expect(f.commands).toHaveLength(2);expect(f.operations.size).toBe(1);expect(op.receipt.result.backup).toBe(false);
    expect(f.state.nativeLaunchAttempts).toBe(1);expect(f.commands.some(command=>command.suffix==='/launches')).toBe(false);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('opening a cached menu observes an application started in another tab without issuing commands',async({page})=>{
    const f=await setup(page,{directory:'Remembered game'});
    await open(page,'apply');await expect(page.locator('#game-apply-confirm')).toBeEnabled();
    await page.locator('#game-apply-toggle').click();
    const op=f.startExternalApplication();await open(page,'apply');
    await expect.poll(()=>f.reads.includes('/applications/'+op.id)).toBe(true);
    await expect.poll(()=>op.streams).toBe(1);
    await expect(page.locator('#game-apply-confirm')).toBeDisabled();
    await expect(page.locator('#game-apply-images')).not.toBeChecked();await expect(page.locator('#game-apply-images')).toBeDisabled();
    expect(f.commands).toEqual([]);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    expect(f.commands).toEqual([]);expect(f.errors).toEqual([]);
});

test('image rebuilding selection defaults on and a disabled choice is preserved by read-only resume',async({page})=>{
    const f=await setup(page,{directory:'Remembered game'});await open(page,'apply');
    await expect(page.locator('#game-apply-images')).toBeChecked();await expect(page.locator('#game-apply-images')).toBeEnabled();
    await page.locator('#game-apply-images').uncheck();await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.operations.size).toBe(1);const op=f.last();await expect.poll(()=>op.streams).toBe(1);
    expect(f.commands[0].body.include_images).toBe(false);expect(op.receipt.include_images).toBe(false);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await open(page,'apply');
    await expect(page.locator('#game-apply-images')).not.toBeChecked();await expect(page.locator('#game-apply-images')).toBeDisabled();
    expect(f.reads).toContain('/applications/'+op.id);expect(f.commands).toHaveLength(1);
    await expect.poll(()=>op.streams).toBe(2);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    expect(f.commands).toHaveLength(1);safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('an interrupted application offers recovery but sends no recovery command before explicit confirmation',async({page})=>{
    const f=await setup(page,{directory:'Remembered game',recovery:true});
    await open(page,'apply');await expect(page.locator('#game-apply-recover')).toBeVisible();
    await expect(page.locator('#game-apply-confirm')).toBeDisabled();
    await expect(page.locator('#game-apply-folder')).toBeDisabled();expect(f.commands).toEqual([]);
    await expect(page.locator('#game-apply-images')).toBeDisabled();
    await page.locator('#game-apply-recover').click();await expect.poll(()=>f.operations.size).toBe(1);
    const op=f.last();await expect.poll(()=>op.streams).toBe(1);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    await expect(page.locator('#game-apply-confirm')).toBeEnabled();
    await expect(page.locator('#game-apply-meter')).toContainText(await page.locator('#game-apply-status').innerText());
    expect(f.commands.map(c=>c.suffix)).toEqual(['/recoveries']);safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('a native application error is visible and does not silently retry the operation',async({page})=>{
    const f=await setup(page,{directory:'Remembered game'});
    await open(page,'apply');await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.operations.size).toBe(1);const op=f.last();await expect.poll(()=>op.streams).toBe(1);
    op.finish({failed:true});await expect(page.locator('#game-apply-status')).toHaveAttribute('data-error','');
    await expect(page.locator('#game-apply-status')).toContainText(/permission|access|allow|folder/i);
    await expect(page.locator('#game-apply-confirm')).toBeEnabled();expect(f.commands).toHaveLength(1);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('a stale tab cannot apply to a newly selected installation before explicitly refreshing its selection',async({page})=>{
    const f=await setup(page,{directory:'Original selected game'});
    await open(page,'apply');await expect(page.locator('#game-apply-confirm')).toBeEnabled();
    f.state.directory={name:'Changed in another tab'};f.state.revision='b'.repeat(64);
    await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.commands.length).toBe(1);
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-error','');
    expect(f.commands[0].body.location_revision).toBe('a'.repeat(64));
    expect(f.operations.size).toBe(0);
    await page.locator('#game-apply-toggle').click();await open(page,'apply');
    await expect(page.locator('#game-apply-folder-name')).toHaveText('Changed in another tab');
    await page.locator('#game-apply-confirm').click();await expect.poll(()=>f.commands.length).toBe(2);
    expect(f.commands[1].body.location_revision).toBe('b'.repeat(64));
    const op=f.last();await expect.poll(()=>op.streams).toBe(1);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('after-apply launch defaults off and remains unavailable until an executable is remembered',async({page})=>{
    const f=await setup(page,{directory:'Remembered game'});await open(page,'apply');
    await expect(page.locator('#game-apply-launch')).not.toBeChecked();await expect(page.locator('#game-apply-launch')).toBeDisabled();
    await expect(page.locator('#game-apply-launch-option')).toHaveAttribute('title',/EXE|executable|Run game/i);
    await select(page,f,'executable');await open(page,'apply');
    await expect(page.locator('#game-apply-launch')).toBeEnabled();await expect(page.locator('#game-apply-launch')).not.toBeChecked();
    await page.locator('#game-apply-confirm').click();await expect.poll(()=>f.operations.size).toBe(2);
    const op=f.last();expect(f.commands.at(-1).body.launch_game).toBe(false);await expect.poll(()=>op.streams).toBe(1);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    expect(f.state.nativeLaunchAttempts).toBe(0);expect(f.commands.some(c=>c.suffix==='/launches')).toBe(false);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('after-apply launch is observed through its durable application receipt and never creates a client launch POST',async({page})=>{
    const f=await setup(page,{directory:'Remembered game',executable:'Remembered.exe'});
    await open(page,'apply');await page.locator('#game-apply-launch').check();await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.operations.size).toBe(1);const op=f.last();await expect.poll(()=>op.streams).toBe(1);
    expect(f.commands[0].body.launch_game).toBe(true);expect(f.state.nativeLaunchAttempts).toBe(0);
    op.launching();await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect.poll(()=>f.reads.includes('/applications/'+op.id)).toBe(true);
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','launching');
    await open(page,'apply');await expect(page.locator('#game-apply-launch')).toBeChecked();
    await expect(page.locator('#game-apply-confirm')).toBeDisabled();expect(f.commands).toHaveLength(1);
    await expect.poll(()=>op.streams).toBe(2);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    await expect(page.locator('#game-apply-status')).toContainText(/applied/i);
    await expect(page.locator('#game-apply-status')).toContainText(/started|launched/i);
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-launch-state','launched');
    expect(f.state.nativeLaunchAttempts).toBe(1);expect(f.commands.map(c=>c.suffix)).toEqual(['/applications']);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await open(page,'apply');
    expect(f.state.nativeLaunchAttempts).toBe(1);expect(f.commands.map(c=>c.suffix)).toEqual(['/applications']);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

for(const outcome of ['failed','uncertain'])test('after-apply launch outcome '+outcome+' preserves successful translation and does not retry',async({page})=>{
    const f=await setup(page,{directory:'Remembered game',executable:'Remembered.exe'});f.state.launchOutcome=outcome;
    await open(page,'apply');await page.locator('#game-apply-launch').check();await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.operations.size).toBe(1);const op=f.last();await expect.poll(()=>op.streams).toBe(1);op.finish();
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-phase','completed');
    await expect(page.locator('#game-apply-status')).toContainText(/applied/i);
    await expect(page.locator('#game-apply-status')).toContainText(outcome==='failed'?/could|fail|did not|couldn't/i:/may|uncertain|confirm/i);
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-launch-state',outcome);
    expect(op.receipt.state).toBe('completed');expect(op.receipt.error).toBe(null);
    expect(f.state.nativeLaunchAttempts).toBe(1);expect(f.commands.map(c=>c.suffix)).toEqual(['/applications']);
    safeCommands(f.commands);expect(f.errors).toEqual([]);
});

test('after-apply launch is skipped when the filesystem application fails',async({page})=>{
    const f=await setup(page,{directory:'Remembered game',executable:'Remembered.exe'});
    await open(page,'apply');await page.locator('#game-apply-launch').check();await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.operations.size).toBe(1);const op=f.last();await expect.poll(()=>op.streams).toBe(1);op.finish({failed:true});
    await expect(page.locator('#game-apply-status')).toHaveAttribute('data-error','');
    expect(f.state.nativeLaunchAttempts).toBe(0);expect(op.receipt.launch).toBe(null);
    expect(f.commands.map(c=>c.suffix)).toEqual(['/applications']);safeCommands(f.commands);expect(f.errors).toEqual([]);
});

for(const [errorCode,messageKey]of [['export_failed','gameApply.exportFailed'],['storage_full','gameApply.diskSpace'],['bc1_alpha_ambiguous','gameAssets.bc1AlphaUnsupported'],['bc1_palette_unsupported','gameAssets.bc1PaletteUnsupported']])
test('application error '+errorCode+' remains fully visible on desktop/mobile and restores read-only after reload',async({page})=>{
    const f=await setup(page,{directory:'Remembered game',executable:'Remembered.exe'});
    await open(page,'apply');await page.locator('#game-apply-launch').check();await page.locator('#game-apply-confirm').click();
    await expect.poll(()=>f.operations.size).toBe(1);const op=f.last();await expect.poll(()=>op.streams).toBe(1);
    op.finish({failed:true,errorCode});
    async function fullMessage(width){
        await page.setViewportSize({width,height:844});await open(page,'apply');
        const status=page.locator('#game-apply-status'),meter=page.locator('#game-apply-meter'),text=page.locator('#game-apply-progress-text');
        await expect(status).toHaveAttribute('data-i18n',messageKey);
        await expect(status).toHaveAttribute('data-error','');await expect(meter).toBeVisible();
        await expect(meter).toHaveAttribute('data-error','true');await expect(text).toHaveText(await status.textContent());
        const box=await meter.boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);expect(box.y).toBeGreaterThanOrEqual(0);
        expect(box.x+box.width).toBeLessThanOrEqual(width+1);expect(box.y+box.height).toBeLessThanOrEqual(845);
        const content=await text.evaluate(element=>({width:element.clientWidth,scrollWidth:element.scrollWidth,
            height:element.clientHeight,scrollHeight:element.scrollHeight,whiteSpace:getComputedStyle(element).whiteSpace}));
        expect(content.whiteSpace).not.toBe('nowrap');expect(content.scrollWidth).toBeLessThanOrEqual(content.width+1);
        expect(content.scrollHeight).toBeLessThanOrEqual(content.height+1);
    }
    await fullMessage(1366);await fullMessage(390);
    expect(f.commands.map(c=>c.suffix)).toEqual(['/applications']);expect(f.state.nativeLaunchAttempts).toBe(0);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect(page.locator('#game-apply-meter')).toBeVisible();
    await fullMessage(390);await fullMessage(1366);
    await expect(page.locator('#game-apply-recover')).toBeHidden();
    expect(f.commands.map(c=>c.suffix)).toEqual(['/applications']);expect(f.operations.size).toBe(1);
    expect(f.state.nativeLaunchAttempts).toBe(0);safeCommands(f.commands);expect(f.errors).toEqual([]);
});
