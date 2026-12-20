'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),{execFileSync}=require('node:child_process');
const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),project='c'.repeat(32),{MODULES}=require('../static/module-access-settings.js');
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
const html=execFileSync(python,['-c',"from pathlib import Path; from jinja2 import Template; print(Template(Path('appearance/neko/module-access-settings.html').read_text(encoding='utf-8')).render(sn_icon=lambda value: ''))"],{cwd:root,encoding:'utf8'});
const messages=JSON.parse(fs.readFileSync(path.join(root,'locales/pl.json'),'utf8')).messages;
const styles=['appearance/neko/theme.css','static/module-access-settings.css'].map(file=>fs.readFileSync(path.join(root,file),'utf8')).join('\n');
const scripts=['api-client.js','browser-scope.js','module-access-settings.js'].map(file=>fs.readFileSync(path.join(root,'static',file),'utf8'));
const all=()=>Object.fromEntries(MODULES.map(code=>[code,true]));
let browser;test.before(async()=>{browser=await chromium.launch({headless:true});});test.after(async()=>{await browser?.close();});
async function fixture({width=1440,theme='dark',lost=false}={}) {
    const context=await browser.newContext({viewport:{width,height:900}}),page=await context.newPage(),errors=[];
    const states=new Map([['accounts/7',{success:true,kind:'account',subject_id:7,revision:1,modules:all()}],['accounts/1',{success:true,kind:'account',subject_id:1,revision:0,modules:all()}],['projects/'+project,{success:true,kind:'project',subject_id:project,revision:2,modules:all()}]]);
    const state={calls:[],states,receipts:new Map(),lost};
    const markup=`<!doctype html><html class="neko-base neko-workspace neko-tools" data-theme="${theme}" lang="pl"><head><meta charset="utf-8"><meta name="scriptneko-installation-id" content="fixture"><meta name="scriptneko-user-id" content="1"><style>${styles}</style></head><body class="v3-app" style="background:var(--bg);padding:20px"><main class="sn-settings" style="max-width:1120px;margin:0 auto">${html}</main>${scripts.slice(0,2).map(script=>'<script>'+script+'</script>').join('')}<script>window.I18N={t:key=>(${JSON.stringify(messages)})[key]||key};document.querySelectorAll('[data-i18n]').forEach(node=>node.textContent=I18N.t(node.dataset.i18n));let next=0;window.scriptNekoApi=ScriptNekoApi.createClient({fetch:window.fetch.bind(window),baseUrl:location.origin,id:()=> (++next).toString(16).padStart(32,'0')});</script><script>${scripts[2]}</script><script>document.addEventListener('DOMContentLoaded',()=>ScriptNekoModuleAccessSettings.load());</script></body></html>`;
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('http://module-access.test/**',async route=>{
        const request=route.request(),url=new URL(request.url()),json=(value,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});
        if(url.pathname==='/settings')return route.fulfill({status:200,contentType:'text/html',body:markup});
        if(url.pathname==='/api/v1/users')return json({items:[{id:7,username:'tłumacz',role:'translator'},{id:1,username:'admin',role:'admin'}],total:2});
        if(url.pathname==='/api/v1/projects')return json({items:[{id:project,name:'Island'}],total:1});
        const key=url.pathname.split('/module-access/')[1],before=states.get(key);
        if(!before)return json({success:false,code:'not_found'},404);
        if(request.method()==='GET')return json(before);
        const body=request.postDataJSON();state.calls.push({key,body});
        if(state.receipts.has(body.operation_id))return json(state.receipts.get(body.operation_id));
        if(body.revision!==before.revision)return json({success:false,code:'revision_conflict'},409);
        const after={...before,revision:before.revision+1,modules:body.modules};states.set(key,after);state.receipts.set(body.operation_id,after);
        if(state.lost){state.lost=false;return route.abort('connectionreset');}
        return json(after);
    });
    await page.goto('http://module-access.test/settings');await expect(page.locator('[data-module-access="tasks"]')).toBeEnabled();
    return {page,state,errors,close:()=>context.close()};
}
test('account ceilings and project switches save independently with complete module maps',async()=>{
    const f=await fixture();try{
        await f.page.locator('[data-module-access="tasks"]').uncheck();await f.page.locator('#module-access-save').click();
        await expect(f.page.locator('#module-access-status')).toHaveText(messages['moduleAccess.saved']);
        assert.equal(f.state.states.get('accounts/7').modules.tasks,false);assert.equal(f.state.states.get('projects/'+project).modules.tasks,true);
        await f.page.locator('[data-module-access-scope="projects"]').click();await expect(f.page.locator('[data-module-access="graphics"]')).toBeEnabled();
        await f.page.locator('[data-module-access="graphics"]').uncheck();await f.page.locator('#module-access-save').click();
        await expect(f.page.locator('#module-access-status')).toHaveText(messages['moduleAccess.saved']);assert.equal(f.state.states.get('projects/'+project).modules.graphics,false);
        assert.equal(f.state.calls.length,2);
        const expected=['dialogues','tasks','translation','characters','glossary','statistics','graphics','movies','chat','ai_chat','notes'].sort();
        for(const call of f.state.calls){
            assert.deepEqual(Object.keys(call.body.modules).sort(),expected);
            assert.equal(call.body.modules.movies,true);
        }
        await expect(f.page.locator('.sn-module-access-ai-hint')).toContainText('zgody w projekcie');
        const out=path.join(root,'.artifacts/module-access-ui');fs.mkdirSync(out,{recursive:true});await f.page.screenshot({path:path.join(out,'project-modules-dark.png'),fullPage:true});assert.deepEqual(f.errors,[]);
    }finally{await f.close();}
});
test('compact mobile module settings stay inside the viewport and administrator ceilings are read-only',async()=>{
    const f=await fixture({width:390,theme:'light'});try{
        assert.equal(await f.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
        await f.page.locator('#module-access-selection').selectOption('1');await expect(f.page.locator('#module-access-explanation')).toHaveText(messages['moduleAccess.adminHint']);
        await expect(f.page.locator('#module-access-save')).toBeDisabled();await expect(f.page.locator('[data-module-access="tasks"]')).toBeDisabled();assert.deepEqual(f.errors,[]);
        const out=path.join(root,'.artifacts/module-access-ui');fs.mkdirSync(out,{recursive:true});await f.page.screenshot({path:path.join(out,'account-modules-mobile-light.png'),fullPage:true});
    }finally{await f.close();}
});
test('lost acknowledgement survives page reload and retries the identical permission command',async()=>{
    const f=await fixture({lost:true});try{
        await f.page.locator('[data-module-access="chat"]').uncheck();await f.page.locator('#module-access-save').click();
        await expect(f.page.locator('#module-access-status')).toHaveText(messages['moduleAccess.pending']);await expect(f.page.locator('[data-module-access="chat"]')).toBeDisabled();
        await f.page.reload();await expect(f.page.locator('#module-access-status')).toHaveText(messages['moduleAccess.pending']);await f.page.locator('#module-access-save').click();
        await expect(f.page.locator('#module-access-status')).toHaveText(messages['moduleAccess.saved']);assert.deepEqual(f.state.calls[0],f.state.calls[1]);assert.equal(f.state.states.get('accounts/7').modules.chat,false);assert.deepEqual(f.errors,[]);
    }finally{await f.close();}
});
test('revision conflict reloads canonical permissions and does not silently overwrite them',async()=>{
    const f=await fixture();try{
        await f.page.locator('[data-module-access="tasks"]').uncheck();const current=f.state.states.get('accounts/7');current.revision=9;current.modules.glossary=false;
        await f.page.locator('#module-access-save').click();await expect(f.page.locator('#module-access-status')).toHaveText(messages['moduleAccess.conflict']);
        await expect(f.page.locator('[data-module-access="tasks"]')).toBeChecked();await expect(f.page.locator('[data-module-access="glossary"]')).not.toBeChecked();assert.equal(f.state.calls.length,1);assert.deepEqual(f.errors,[]);
    }finally{await f.close();}
});
test('switching scopes retains unsaved local edits until the administrator saves or reloads',async()=>{
    const f=await fixture();try{
        await f.page.locator('[data-module-access="notes"]').uncheck();await f.page.locator('[data-module-access-scope="projects"]').click();await expect(f.page.locator('[data-module-access="notes"]')).toBeEnabled();
        await f.page.locator('[data-module-access-scope="accounts"]').click();await expect(f.page.locator('[data-module-access="notes"]')).not.toBeChecked();await expect(f.page.locator('#module-access-status')).toHaveText(messages['moduleAccess.unsaved']);assert.equal(f.state.calls.length,0);
    }finally{await f.close();}
});
