'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {openGlobalSettings,closeGlobalSettings,globalSection}=require('./settings_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20335';
const endpoint='/api/v1/settings/spelling';
const localNative={local:true,available:true,platform:'windows',reason:'',dictionaries:[
    {language:'en-US',name:'English (United States)'},{language:'pl-PL',name:'Polski'}]};
const remoteNative={local:false,available:false,platform:'windows',reason:'remote',dictionaries:[]};

// The fixture owns disposable accounts and databases. Only the OS-dependent
// dictionary inventory is replaced; saves exercise the real authenticated API.
async function nativeInventory(page,native=localNative){
    await page.route('**'+endpoint,async route=>{
        if(route.request().method()!=='GET')return route.continue();
        const response=await route.fetch();
        if(!response.ok())return route.fulfill({response});
        const body=await response.json();
        await route.fulfill({response,json:{...body,native}});
    });
}
async function login(page,user=1,path='/'){
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login?user='+user);
    await page.goto(origin+path);
}
const read=page=>page.evaluate(path=>scriptNekoApi.request(path),endpoint);
const write=(page,values)=>page.evaluate(async({path,values})=>{
    const snapshot=await scriptNekoApi.request(path);
    return scriptNekoApi.request(path,{method:'PATCH',json:{revision:snapshot.revision,
        operation_id:scriptNekoApi.operationId(),values}});
},{path:endpoint,values});
async function open(page){
    await openGlobalSettings(page);await globalSection(page,'spellcheck');
    await expect(page.locator('#spelling-save')).toBeEnabled();
}
async function save(page){
    const response=page.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().method()==='PATCH');
    await page.locator('#spelling-save').click();
    const result=await (await response).json();
    expect(result.success).toBe(true);
    await expect(page.locator('#spelling-save')).toBeEnabled();
    return result;
}

test('spelling settings render with selected tabs and contained controls in desktop/mobile and both themes',async({page},info)=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await nativeInventory(page);await login(page);await selectTheme(page,'neko');await open(page);
    for(const theme of ['light','dark'])for(const width of [1440,390,320]){
        await page.setViewportSize({width,height:900});
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await globalSection(page,'general');await globalSection(page,'spellcheck');
        await expect(page.locator('[data-global-settings-tab="spellcheck"]')).toHaveAttribute('aria-selected','true');
        await expect(page.locator('#settings-spellcheck')).toHaveAttribute('aria-labelledby','settings-tab-spellcheck');
        expect(await page.locator('#settings-modal').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        expect(await page.locator('#settings-spellcheck').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        for(const id of ['spelling-enabled','spelling-language','spelling-refresh','spelling-download','spelling-save']){
            const bounds=await page.locator('#'+id).boundingBox();
            expect(bounds).not.toBeNull();expect(bounds.x).toBeGreaterThanOrEqual(0);
            expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1);
        }
        await page.screenshot({path:info.outputPath('spelling-'+theme+'-'+width+'.png'),animations:'disabled',fullPage:true});
    }
    expect(errors).toEqual([]);
});

test('ordinary members can set spelling while remote native dictionary controls remain unavailable',async({page})=>{
    await nativeInventory(page,remoteNative);await login(page,2);await open(page);
    await expect(page.locator('[data-global-settings-tab="translation"]')).toHaveCount(0);
    await expect(page.locator('#spelling-enabled')).toBeEnabled();
    await expect(page.locator('#spelling-download')).toBeDisabled();
    await expect(page.locator('#spelling-native-state')).toContainText(/remote|computer|browser/i);
    await page.locator('#spelling-enabled').check();
    await page.locator('#spelling-language').selectOption('');
    const result=await save(page);expect(result.values).toEqual({enabled:true,language:''});
    expect((await read(page)).values).toEqual({enabled:true,language:''});
});

test('one account spelling policy follows projects while other accounts keep their own settings',async({page})=>{
    await nativeInventory(page);await login(page);await write(page,{enabled:false,language:''});await open(page);
    await page.locator('#spelling-enabled').check();await page.locator('#spelling-language').selectOption('pl-PL');
    await save(page);await closeGlobalSettings(page);
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_relay',{method:'POST',json:{}}));
    expect(fixture.fixture).toBe(true);
    await page.goto(origin+'/editor/RelayFixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect(page.locator('#tgt-ta')).toHaveJSProperty('spellcheck',true);
    await expect(page.locator('#tgt-ta')).toHaveAttribute('lang','pl-PL');
    await expect(page.locator('#overlay-quick-btn')).toBeVisible();
    await page.locator('#overlay-quick-btn').click();
    const editorOptions=page.locator('#overlay-settings-menu');
    await expect(editorOptions).toBeVisible();
    await expect(page.locator('#overlay-quick-btn')).toHaveAttribute('aria-expanded','true');
    const editorSpelling=editorOptions.locator('#settings-spellcheck-toggle');
    await expect(editorSpelling).toBeChecked();
    // The editor keeps the acknowledged policy while a save is in flight.
    // Click the user's control and wait for the confirmed result.
    await editorSpelling.click();
    await expect(editorSpelling).not.toBeChecked();
    await expect(page.locator('#tgt-ta')).toHaveJSProperty('spellcheck',false);
    expect((await read(page)).values).toEqual({enabled:false,language:'pl-PL'});
    await page.goto(origin+'/__fixture_relay_login');
    await write(page,{enabled:false,language:'en-US'});await page.goto(origin+'/');await open(page);
    await expect(page.locator('#spelling-enabled')).not.toBeChecked();await expect(page.locator('#spelling-language')).toHaveValue('en-US');
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await open(page);
    await expect(page.locator('#spelling-enabled')).not.toBeChecked();await expect(page.locator('#spelling-language')).toHaveValue('pl-PL');
});

test('a selected missing dictionary is kept visible and inventory refresh preserves unsaved edits',async({page})=>{
    await nativeInventory(page);await login(page);await write(page,{enabled:true,language:'fr-CA'});await open(page);
    await expect(page.locator('#spelling-language')).toHaveValue('fr-CA');
    await expect(page.locator('#spelling-language option[value="fr-CA"]')).toHaveCount(1);
    await page.locator('#spelling-enabled').uncheck();
    await page.locator('#spelling-refresh').click();
    await expect(page.locator('#spelling-save')).toBeEnabled();
    await expect(page.locator('#spelling-enabled')).not.toBeChecked();await expect(page.locator('#spelling-language')).toHaveValue('fr-CA');
    expect((await read(page)).values).toEqual({enabled:true,language:'fr-CA'});
});

test('concurrent spelling saves retain the losing draft and require explicit reload',async({page,context})=>{
    await nativeInventory(page);await login(page);await write(page,{enabled:false,language:''});await open(page);
    const other=await context.newPage();await nativeInventory(other);await other.goto(origin+'/');await open(other);
    await other.locator('#spelling-language').selectOption('en-US');
    await page.locator('#spelling-enabled').check();await page.locator('#spelling-language').selectOption('pl-PL');await save(page);
    // A dictionary refresh must not silently rebase an unsaved settings draft
    // onto somebody else's changes. The losing save still needs a conflict.
    const refreshed=other.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().method()==='GET');
    await other.locator('#spelling-refresh').click();await refreshed;
    const failed=other.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().method()==='PATCH');
    await other.locator('#spelling-save').click();expect((await failed).status()).toBe(409);
    await expect(other.locator('#spelling-language')).toHaveValue('en-US');
    await expect(other.locator('#spelling-enabled')).not.toBeChecked();
    await expect(other.locator('#spelling-reload')).toBeVisible();
    expect((await read(page)).values).toEqual({enabled:true,language:'pl-PL'});
    await handleDialogs(other,dialog=>dialog.accept());await other.locator('#spelling-reload').click();
    await expect(other.locator('#spelling-language')).toHaveValue('pl-PL');await expect(other.locator('#spelling-enabled')).toBeChecked();
});

test('an initial read failure cannot save empty settings and supports explicit retry',async({page})=>{
    let fail=true,patches=0;
    await login(page);await write(page,{enabled:true,language:'pl-PL'});
    await page.route('**'+endpoint,async route=>{
        if(route.request().method()==='PATCH'){patches++;return route.continue();}
        if(fail)return route.fulfill({status:503,json:{success:false,error:'Synthetic spelling read outage'}});
        const response=await route.fetch();await route.fulfill({response,json:{...await response.json(),native:localNative}});
    });
    await openGlobalSettings(page);await globalSection(page,'spellcheck');
    await expect(page.locator('#spelling-save')).toBeDisabled();
    await expect(page.locator('#spelling-status')).not.toHaveText('');expect(patches).toBe(0);
    fail=false;await page.locator('#spelling-reload').click();
    await expect(page.locator('#spelling-save')).toBeEnabled();await expect(page.locator('#spelling-language')).toHaveValue('pl-PL');
    expect(patches).toBe(0);
});

test('lost spelling save acknowledgement retries the identical operation without applying another change',async({page})=>{
    await nativeInventory(page);await login(page);await write(page,{enabled:false,language:''});await open(page);
    const commands=[];let committed;
    await page.route('**'+endpoint,async route=>{
        if(route.request().method()!=='PATCH')return route.fallback();
        commands.push(route.request().postDataJSON());
        if(commands.length===1){const response=await route.fetch();committed=await response.json();return route.abort('failed');}
        return route.continue();
    });
    await page.locator('#spelling-enabled').check();await page.locator('#spelling-language').selectOption('pl-PL');
    await page.locator('#spelling-save').click();await expect(page.locator('#spelling-save')).toContainText(/retry/i);
    await expect(page.locator('#spelling-save')).toBeEnabled();
    expect(commands).toHaveLength(1);expect(committed.success).toBe(true);
    const response=page.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().method()==='PATCH');
    await page.locator('#spelling-save').click();const replay=await (await response).json();
    expect(replay.replayed).toBe(true);expect(replay.revision).toBe(committed.revision);expect(commands).toHaveLength(2);
    expect(commands[1]).toEqual(commands[0]);expect((await read(page)).values).toEqual({enabled:true,language:'pl-PL'});
});
