'use strict';
// Every native chooser and process launch is intercepted HTTP. Never opens an
// OS picker, invokes an executable, or reads an installed game's directory.
const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_GAME_LAUNCH_ORIGIN;
const basePattern='**/api/v1/projects/*/game-installation**';
async function setup(page,{available=true,binding=null,user=1}={}){
    const errors=[],commands=[],reads=[],operations=new Map();
    const state={available,binding:binding?{filename:binding}:null,directory:binding?{name:'Synthetic game folder'}:null,
        revision:'a'.repeat(64),generation:0,nextSelection:'selected',lostLaunchAck:false,abortBeforeAdmission:false,
        selectionNumber:0,rejectNext:null};
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    const capabilities=()=>({success:true,available:state.available,revision:state.available?state.revision:null,
        directory:state.available?state.directory:null,executable:state.available?state.binding:null,application:null});
    const changed=()=>{state.revision=(++state.generation).toString(16).padStart(64,'0');};
    function createOperation(kind,id){
        let release,streamReady;
        const gate=new Promise(resolve=>release=resolve),stream=new Promise(resolve=>streamReady=resolve);
        const selected=kind==='selection'?'Synthetic game '+(++state.selectionNumber)+'.exe':null;
        const initial={success:true,operation_id:id,kind,state:kind==='selection'?'selecting':'launching',revision:1,binding:state.binding,error:null};
        const op={id,kind,gate,stream,streamReady,receipt:initial,
            finish(){
                if(op.receipt.revision>1)return;
                const terminal=kind==='selection'?state.nextSelection:'launched';
                if(terminal==='selected'){
                    state.binding={filename:selected};state.directory??={name:'Synthetic game folder'};changed();
                }
                op.receipt={...initial,state:terminal,revision:2,binding:state.binding};release();
            }};
        operations.set(id,op);return op;
    }
    page.on('close',()=>{for(const operation of operations.values())operation.finish();});
    await page.route(basePattern,async route=>{
        const request=route.request(),url=new URL(request.url()),path=url.pathname;
        const base=path.match(/^\/api\/v1\/projects\/[^/]+\/game-installation/)?.[0];
        if(!base)return route.abort();
        const suffix=path.slice(base.length),method=request.method();
        if(method==='GET')reads.push(suffix);
        else commands.push({suffix,method,body:request.postDataJSON()});
        if(method==='GET'&&suffix==='')return route.fulfill({json:capabilities()});
        if(method==='DELETE'&&suffix==='/executable'){
            state.binding=null;changed();return route.fulfill({json:capabilities()});
        }
        if(method==='POST'&&['/executable-selections','/launches'].includes(suffix)){
            if(state.rejectNext){const rejection=state.rejectNext;state.rejectNext=null;
                return route.fulfill({status:rejection.status,json:{success:false,code:rejection.code,error:'Synthetic definite rejection before an operation exists'}});}
            const command=request.postDataJSON(),kind=suffix==='/executable-selections'?'selection':'launch';
            if(kind==='launch'&&state.abortBeforeAdmission){state.abortBeforeAdmission=false;return route.abort('failed');}
            if(kind==='launch'&&command.location_revision!==state.revision){
                return route.fulfill({status:409,json:{success:false,code:'location_changed',error:'Synthetic stale installation revision'}});
            }
            const op=createOperation(kind,command.operation_id);
            if(kind==='launch'&&state.lostLaunchAck){op.finish();return route.abort('failed');}
            return route.fulfill({status:202,json:op.receipt});
        }
        const match=suffix.match(/^\/operations\/([a-f0-9]{32})(\/events)?$/),op=match&&operations.get(match[1]);
        if(method==='GET'&&op){
            if(!match[2])return route.fulfill({json:op.receipt});
            op.streamReady();await op.gate;if(page.isClosed())return;
            return route.fulfill({contentType:'text/event-stream',headers:{'Cache-Control':'no-cache'},
                body:'event: progress\ndata: '+JSON.stringify(op.receipt)+'\n\n'});
        }
        return route.fulfill({status:404,json:{success:false,code:'not_found',error:'No synthetic operation'}});
    });
    if(user!==1){
        await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
        await page.evaluate(async()=>{
            const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
            await scriptNekoApi.request('/api/v1/projects/'+config.PROJECT_ID+'/members/2/roles',{method:'PUT',json:{roles:['translator']}});
        });
    }
    await page.goto(origin+'/__fixture_login?user='+user);await page.evaluate(()=>scriptNekoTestDOM.ready());
    return {errors,commands,reads,state,operations,last:()=>[...operations.values()].at(-1)};
}
async function revealTools(page){
    const toggle=page.locator('#mobile-tools-toggle');
    if(await toggle.isVisible()&&await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();
}
async function openMenu(page){
    await revealTools(page);
    if(!await page.locator('#game-apply-menu').isVisible())await page.locator('#game-apply-toggle').click();
    await page.locator('#game-launch-toggle').click();
    await expect(page.locator('#game-launch-menu')).toBeVisible();
}
async function choose(page,f){
    const count=f.operations.size;await page.locator('#game-launch-choose').click();
    await expect.poll(()=>f.operations.size).toBe(count+1);const operation=f.last();
    await operation.stream;return operation;
}
function noExecutablePaths(commands){
    for(const command of commands){
        if(command.method==='DELETE'){expect(command.suffix).toBe('/executable');expect(command.body).toEqual({});continue;}
        expect(Object.keys(command.body).sort()).toEqual(command.suffix==='/launches'?['location_revision','operation_id']:['operation_id']);
        expect(command.body.operation_id).toMatch(/^[a-f0-9]{32}$/);
        if(command.suffix==='/launches')expect(command.body.location_revision).toMatch(/^[a-f0-9]{64}$/);
    }
}

test('launch menu fits all layouts; choosing is explicit, binding persists, and launching requires another click',async({page},info)=>{
    const f=await setup(page);await expect(page.locator('#game-launch-toggle')).toBeHidden();
    await expect(page.locator('.v3-topbar .sn-toolbar-launch')).toHaveCount(0);
    await expect(page.locator('#game-apply-menu #game-launch-toggle')).toHaveCount(1);
    const views=[...[1366,900,390].flatMap(width=>['light','dark'].map(theme=>({width,theme,language:'en'}))),
        {width:1170,theme:'dark',language:'pl'},{width:390,theme:'dark',language:'pl'}];
    for(const {width,theme,language}of views){
        await page.setViewportSize({width,height:844});
        await page.evaluate(async({theme,language})=>{document.documentElement.dataset.theme=theme;await I18N.setLang(language);},{theme,language});
        await openMenu(page);await expect(page.locator('#game-launch-choose')).toBeEnabled();
        await expect(page.locator('#game-launch-confirm')).toBeDisabled();
        const box=await page.locator('#game-launch-menu').boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width+1);
        expect(await page.locator('#game-launch-choose').evaluate(button=>{
            const rect=button.getBoundingClientRect();return button.contains(document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2));
        })).toBe(true);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath('launch-menu-'+(language==='pl'?'pl-':'')+width+'-'+theme+'.png'),animations:'disabled'});
        await page.locator('#game-launch-toggle').click();await expect(page.locator('#game-launch-menu')).toBeHidden();
    }
    expect(f.commands).toEqual([]);await openMenu(page);
    const selection=await choose(page,f);await expect(page.locator('#game-launch-choose')).toBeDisabled();
    expect(f.commands.map(command=>command.suffix)).toEqual(['/executable-selections']);
    selection.finish();await expect(page.locator('#game-launch-name')).toContainText('Synthetic game 1.exe');
    await expect(page.locator('#game-launch-confirm')).toBeEnabled();expect(f.commands).toHaveLength(1);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await openMenu(page);
    await expect(page.locator('#game-launch-name')).toContainText('Synthetic game 1.exe');expect(f.commands).toHaveLength(1);
    // The application component publishes its pending filesystem operation via
    // aria-busy; launch must honor that boundary without needing a second write.
    await page.locator('#game-apply-menu').evaluate(menu=>menu.setAttribute('aria-busy','true'));
    await expect(page.locator('#game-launch-confirm')).toBeDisabled();expect(f.commands).toHaveLength(1);
    await page.locator('#game-apply-menu').evaluate(menu=>menu.setAttribute('aria-busy','false'));
    await expect(page.locator('#game-launch-confirm')).toBeEnabled();
    await page.locator('#game-launch-confirm').click();await expect.poll(()=>f.operations.size).toBe(2);
    const launch=f.last();await launch.stream;await expect(page.locator('#game-launch-confirm')).toBeDisabled();launch.finish();
    await expect(page.locator('#game-launch-confirm')).toBeEnabled();expect(f.commands.map(command=>command.suffix)).toEqual(['/executable-selections','/launches']);
    await expect(page.locator('#game-launch-status')).toHaveAttribute('data-i18n','gameLaunch.state.launched');
    await expect(page.locator('#game-launch-status')).toBeInViewport({ratio:0.98});
    const second=await choose(page,f);second.finish();await expect(page.locator('#game-launch-name')).toContainText('Synthetic game 2.exe');
    await page.locator('#game-launch-forget').click();await expect.poll(()=>f.state.binding).toBe(null);
    await expect(page.locator('#game-launch-confirm')).toBeDisabled();noExecutablePaths(f.commands);expect(f.errors).toEqual([]);
});

test('cancelled chooser preserves binding; uncertain launch acknowledgements are reconciled by GET without relaunching',async({page})=>{
    const f=await setup(page,{binding:'Already chosen.exe'});await openMenu(page);await expect(page.locator('#game-launch-confirm')).toBeEnabled();
    f.state.nextSelection='cancelled';const selection=await choose(page,f);selection.finish();
    await expect(page.locator('#game-launch-choose')).toBeEnabled();await expect(page.locator('#game-launch-name')).toContainText('Already chosen.exe');
    expect(f.commands.map(command=>command.suffix)).toEqual(['/executable-selections']);
    for(const rejection of [{status:409,code:'conflict'},{status:429,code:'limit'}]){
        const before=f.commands.length;f.state.rejectNext=rejection;await page.locator('#game-launch-choose').click();
        await expect.poll(()=>f.commands.length).toBe(before+1);await expect(page.locator('#game-launch-choose')).toBeEnabled();
        await expect(page.locator('#game-launch-reconcile')).toBeHidden();expect(f.operations.size).toBe(1);
    }
    f.state.lostLaunchAck=true;await page.locator('#game-launch-confirm').click();
    await expect(page.locator('#game-launch-reconcile')).toBeVisible();
    const launch=f.last(),before=f.commands.length;
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await openMenu(page);
    expect(f.commands).toHaveLength(before);
    await expect.poll(()=>f.reads.includes('/operations/'+launch.id)).toBe(true);
    await expect(page.locator('#game-launch-reconcile')).toBeHidden();await expect(page.locator('#game-launch-confirm')).toBeEnabled();
    expect(f.reads).toContain('/operations/'+launch.id);expect(f.commands.filter(command=>command.suffix==='/launches')).toHaveLength(1);
    noExecutablePaths(f.commands);expect(f.errors).toEqual([]);
});

test('unavailable durable storage blocks native POST; remote availability disables native actions',async({page})=>{
    const f=await setup(page);await openMenu(page);await expect(page.locator('#game-launch-choose')).toBeEnabled();
    await page.evaluate(()=>{
        const original=Storage.prototype.setItem;
        Storage.prototype.setItem=function(key,value){
            if(this===sessionStorage&&String(key).includes('game-launch'))throw new DOMException('Synthetic storage denial','QuotaExceededError');
            return original.call(this,key,value);
        };
    });
    await page.locator('#game-launch-choose').click();await expect(page.locator('#game-launch-status')).toContainText(/storage|save|preserve/i);
    expect(f.commands).toEqual([]);
    f.state.available=false;await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await openMenu(page);
    await expect(page.locator('#game-launch-choose')).toBeDisabled();await expect(page.locator('#game-launch-confirm')).toBeDisabled();
    await expect(page.locator('#game-launch-status')).toContainText(/local|direct|computer|available|desktop/i);
    expect(f.commands).toEqual([]);expect(f.errors).toEqual([]);
});

test('a launch lost before admission needs an explicit same-ID original-intent retry after 404',async({page})=>{
    const f=await setup(page,{binding:'Already chosen.exe'});await openMenu(page);
    await expect(page.locator('#game-launch-confirm')).toBeEnabled();
    f.state.abortBeforeAdmission=true;await page.locator('#game-launch-confirm').click();
    await expect(page.locator('#game-launch-reconcile')).toBeVisible();
    await expect.poll(()=>f.commands.length).toBe(1);expect(f.operations.size).toBe(0);
    const original=f.commands[0].body;
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await openMenu(page);
    await expect(page.locator('#game-launch-status')).toHaveAttribute('data-i18n','gameLaunch.notAdmittedPrompt');
    await expect(page.locator('#game-launch-reconcile')).toHaveAttribute('data-i18n','gameLaunch.retryOriginal');
    expect(f.commands).toHaveLength(1);expect(f.operations.size).toBe(0);
    await page.locator('#game-launch-reconcile').click();
    await expect.poll(()=>f.operations.size).toBe(1);
    const launch=f.last();await launch.stream;
    expect(f.commands).toHaveLength(2);expect(f.commands[1].body).toEqual(original);
    expect(launch.id).toBe(original.operation_id);launch.finish();
    await expect(page.locator('#game-launch-reconcile')).toBeHidden();
    await expect(page.locator('#game-launch-confirm')).toBeEnabled();
    noExecutablePaths(f.commands);expect(f.errors).toEqual([]);
});

test('retry never substitutes another tabs new installation revision and old incomplete intents remain read-only',async({page})=>{
    const f=await setup(page,{binding:'Game A.exe'});await openMenu(page);
    await expect(page.locator('#game-launch-confirm')).toBeEnabled();
    f.state.abortBeforeAdmission=true;await page.locator('#game-launch-confirm').click();
    await expect(page.locator('#game-launch-reconcile')).toBeVisible();
    const original=f.commands[0].body;
    await page.locator('#game-launch-reconcile').click();
    await expect(page.locator('#game-launch-reconcile')).toHaveAttribute('data-i18n','gameLaunch.retryOriginal');
    f.state.binding={filename:'Game B.exe'};f.state.revision='b'.repeat(64);
    await page.locator('#game-launch-reconcile').click();
    await expect(page.locator('#game-launch-reconcile')).toBeHidden();
    expect(f.commands).toHaveLength(2);expect(f.commands[1].body).toEqual(original);expect(f.operations.size).toBe(0);
    await expect(page.locator('#game-launch-status')).toHaveAttribute('data-i18n','gameApply.locationChanged');
    // A pre-revision operational receipt can still be checked, but its missing
    // immutable context must never be invented from the current installation.
    await page.evaluate(operation=>{
        const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        const scope=ScriptNekoBrowserScope.editor(document,config.PROJECT_ID);
        const key=ScriptNekoBrowserScope.key(scope,'game-launch',1);
        sessionStorage.setItem(key,JSON.stringify({operation_id:operation.operation_id,kind:'launch'}));
    },original);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await openMenu(page);
    await expect(page.locator('#game-launch-status')).toHaveAttribute('data-i18n','gameLaunch.unconfirmed');
    await expect(page.locator('#game-launch-reconcile')).toHaveAttribute('data-i18n','gameLaunch.reconcile');
    await page.locator('#game-launch-reconcile').click();
    await expect(page.locator('#game-launch-status')).toHaveAttribute('data-i18n','gameLaunch.unconfirmed');
    expect(f.commands).toHaveLength(2);expect(f.operations.size).toBe(0);expect(f.errors).toEqual([]);
});

test('a member without admin rights receives no native game-launch control',async({page})=>{
    const f=await setup(page,{user:2});await expect(page.locator('#game-launch-toggle')).toHaveCount(0);
    expect(f.commands).toEqual([]);expect(f.errors).toEqual([]);
});
