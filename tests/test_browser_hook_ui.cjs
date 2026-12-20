const {test,expect}=require('./editor_ui_transport.cjs');
const {start,enabled,settings,closeSettings,indexRead}=require('./editor_ui_hook.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {projectTools,projectTab}=require('./editor_ui_public.cjs');

async function translate(page,text) {
    const refreshed=indexRead(page);await page.locator('#tgt-ta').fill(text);
    await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);
    const index=await refreshed;expect(index.entries.some(row=>row.target_text===text)).toBe(true);return index;
}

test('browser hook matches source and target across files and refreshes a native saved target',async({page})=>{
    const {send}=await start(page);
    send('Alpha first');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    send('Beta second');await expect(page.locator('#src-ta')).toContainText('Beta second');
    send('Target only');await expect(page.locator('#src-ta')).toContainText('Alpha second');
    const refreshed=indexRead(page);
    await page.locator('#tgt-ta').fill('Unique saved hook target');await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);
    expect((await refreshed).entries.some(row=>row.target_text==='Unique saved hook target')).toBe(true);
    send('Alpha first');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    send('Unique saved hook target');await expect(page.locator('#src-ta')).toContainText('Alpha second');
    await settings(page);await page.locator('#hook-match-target').uncheck();await closeSettings(page);
    send('Alpha first');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    send('Unique saved hook target');await expect(page.locator('#hook-match-status')).toContainText('No match');
    await expect(page.locator('#src-ta')).toContainText('Alpha first');
});

test('obsolete index replies and denied refresh cannot restore retained matching data',async({page})=>{
    const {send}=await start(page);let release,held=false;
    const heldIndex=async route=>{
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    };
    await page.route('**/hook-index?*',heldIndex,{times:1});
    try {
        await enabled(page,false);await settings(page);await page.locator('#hook-enabled-toggle').check();
        await expect.poll(()=>held).toBe(true);await closeSettings(page);
        send('Beta first');
        await enabled(page,false);await enabled(page,true);
        await enabled(page,false);
        await page.route('**/hook-index?*',route=>route.fulfill({status:403,json:{success:false,code:'forbidden',error:'Synthetic revoked grant'}}),{times:1});
        await settings(page);const denied=indexRead(page,403);await page.locator('#hook-enabled-toggle').check();await denied;
        await expect(page.locator('#ed-toast')).toContainText('Synthetic revoked grant');await closeSettings(page);
        // Keep the independently installed synthetic Luna authority and
        // external-request guard; only this owned read is being released.
        release();await page.unroute('**/hook-index?*',heldIndex);
        send('Target only');await expect(page.locator('#hook-last-text')).toHaveText('Target only');
        await expect(page.locator('#src-ta')).toContainText('Alpha first');await enabled(page,false);
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

for(const action of ['disable','manual'])test(`slow automatic hook navigation yields to ${action}`,async({page})=>{
    const {send}=await start(page);let release,held=false;
    await page.route('**/documents/*/entries?*',async route=>{
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try {
        send('Beta first');await expect.poll(()=>held).toBe(true);
        if(action==='disable')await enabled(page,false);
        else {await page.locator('#src-ta').click();await page.keyboard.press('ArrowRight');}
        release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#src-ta')).toContainText(action==='disable'?'Alpha first':'Alpha second');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

test('native sync refresh publishes a fresh index and hook can select the current canonical row',async({page})=>{
    const {send}=await start(page);send('Beta first');await expect(page.locator('#src-ta')).toContainText('Beta first');
    await projectTools(page);
    const refreshed=indexRead(page);await page.locator('#sync-btn').click();await refreshed;
    await expect(page.locator('#sync-btn')).toBeEnabled();
    await projectTab(page,'editor');
    send('Alpha second');await expect(page.locator('#src-ta')).toContainText('Alpha second');
    send('Beta second');await expect(page.locator('#src-ta')).toContainText('Beta second');
});

test('a loading index retains only the latest text-output line',async({page})=>{
    const {send}=await start(page);let release,held=false;
    await page.route('**/hook-index?*',async route=>{
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try {
        await enabled(page,false);await settings(page);await page.locator('#hook-enabled-toggle').check();await expect.poll(()=>held).toBe(true);
        send('Beta first');send('Beta second');send('Alpha second');await closeSettings(page);
        await expect(page.locator('#src-ta')).toContainText('Alpha first');
        release();await page.unrouteAll({behavior:'wait'});await expect(page.locator('#src-ta')).toContainText('Alpha second');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

test('buffered messages replace an obsolete file read with the newest line',async({page})=>{
    const {send}=await start(page);let release,held=false;
    await page.route('**/documents/*/entries?*',async route=>{
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try {
        send('Beta first');await expect.poll(()=>held).toBe(true);
        send('Beta second');send('Alpha second');release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#src-ta')).toContainText('Alpha second');
        await expect(page.locator('#hook-last-text')).toHaveText('Alpha second');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

for(const malformed of ['invalid-id','duplicate-id'])test(`a ${malformed} hook index cannot publish partially validated rows`,async({page})=>{
    const {send}=await start(page);await enabled(page,false);
    await page.route('**/hook-index?*',async route=>{
        const response=await route.fetch(),body=await response.json();
        if(malformed==='invalid-id')body.entries[1].id='foreign';
        else body.entries[1].id=body.entries[0].id;
        await route.fulfill({response,json:body});
    },{times:1});
    await enabled(page,true);await expect(page.locator('#ed-toast')).toContainText(await page.evaluate(()=>I18N.t('hook.invalidIndex')));
    send('Target only');await expect(page.locator('#hook-last-text')).toHaveText('Target only');
    await expect(page.locator('#src-ta')).toContainText('Alpha first');
});

test('hook matching keeps width normalization, fuzzy punctuation and dropped Polish characters',async({page})=>{
    const {send}=await start(page);
    send('Ｂｅｔａ　ｓｅｃｏｎｄ');await expect(page.locator('#src-ta')).toContainText('Beta second');
    send('Paged source 23!');await expect(page.locator('#src-ta')).toContainText('Paged source 23');
    await chooseFile(page,'a.json');await page.locator('#src-ta').click();await page.keyboard.press('ArrowRight');
    await translate(page,'Mała piękność wygląda');
    send('Alpha first');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    send('Maa pikno wyglda');await expect(page.locator('#src-ta')).toContainText('Alpha second');
    await expect(page.locator('#tgt-ta')).toHaveValue('Mała piękność wygląda');
    await translate(page,'猫は静かに眠っている。');
    send('Alpha first');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    send('。');await expect(page.locator('#hook-match-status')).toContainText('No match');
    await expect(page.locator('#src-ta')).toContainText('Alpha first');
    send('猫は静かに眠っている。');await expect(page.locator('#src-ta')).toContainText('Alpha second');
});

test('saved duplicate translations use recent scene context and reset it on native file selection',async({page})=>{
    const {send}=await start(page);
    await translate(page,'Sequence Alpha');await page.locator('#src-ta').click();await page.keyboard.press('ArrowRight');
    await translate(page,'Shared reply');await chooseFile(page,"Bob's.json");
    await translate(page,'Sequence Beta');await page.locator('#src-ta').click();await page.keyboard.press('ArrowRight');
    const index=await translate(page,'Shared reply');
    const duplicates=index.entries.filter(row=>row.target_text==='Shared reply');expect(duplicates).toHaveLength(2);
    // Canonical index order is binary file_key order; the visual catalogue is
    // sorted differently. Verify context overrides its earlier duplicate.
    expect(duplicates[0].file_key).toBe("Bob's.json");await chooseFile(page,'pages.json');
    send('Sequence Alpha');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    send('Shared reply');await expect(page.locator('#src-ta')).toContainText('Alpha second');
    await chooseFile(page,'pages.json');send('Shared reply');await expect(page.locator('#src-ta')).toContainText(duplicates[0].source_text);
    await expect(page.locator('#tgt-ta')).toHaveValue('Shared reply');
});

test('native hook endpoint settings reconnect with one socket and reject the old endpoint callbacks',async({page})=>{
    const {connections,send}=await start(page,{observeSockets:true});
    await page.evaluate(()=>scriptNekoHookSocketProbe.capture(0));
    await settings(page);await page.locator('#hook-port').fill('2334');await page.locator('[onclick="ScriptNekoEditor.actions.saveLunaHookSettings()"] ').click();
    await expect.poll(()=>connections.length).toBe(2);await expect.poll(()=>connections[0].closed).toBe(true);
    expect(connections[1].url).toBe('ws://127.0.0.1:2334/api/ws/text/origin');await closeSettings(page);
    send('Alpha second');await expect(page.locator('#src-ta')).toContainText('Alpha second');
    await page.evaluate(()=>scriptNekoHookSocketProbe.replay(0,'Beta first'));
    await expect(page.locator('#src-ta')).toContainText('Alpha second');await expect(page.locator('#hook-status-text')).toHaveText('Connected');
    expect(connections.filter(row=>!row.closed)).toHaveLength(1);
});
