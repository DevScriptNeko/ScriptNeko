
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const {test,expect}=require('./editor_ui_transport.cjs');
const {chooseFile,readCatalog}=require('./editor_ui_files.cjs');
async function start(page) {
    await page.setViewportSize({width:1280,height:900});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await handleDialogs(page, dialog=>dialog.accept());
    await page.goto('http://127.0.0.1:20136/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_batch',{method:'POST',json:{}}));
    await page.goto(`http://127.0.0.1:20136/editor/${fixture.folder}/`);await page.evaluate(()=>scriptNekoTestDOM.ready());await chooseFile(page,'a.json');await expect(page.locator('#tgt-ta')).toBeVisible();
    await settings(page);
}
async function settings(page) {
    await projectTab(page,'settings');
    await page.locator('[data-project-settings-tab="tools"]').click();await expect(page.locator('#settings-pane-bulk')).toBeVisible();
}
async function preview(page) {
    await page.locator('#bulk-find').fill('Cat');await page.locator('#bulk-replace').fill('Batch resumed');
    await page.locator('[onclick="ScriptNekoEditor.actions.previewBulkReplace()"] ').click();await expect(page.locator('#bulk-apply-btn')).toBeVisible();
}
async function transition(page,name) {await page.evaluate(name=>window.dispatchEvent(new PageTransitionEvent(name,{persisted:true})),name);}
async function entries(page) {
    const file=(await readCatalog(page)).find(row=>row.file_key==='a.json');
    const result=await page.evaluate(file=>{const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);return scriptNekoApi.result(`/api/v1/projects/${config.PROJECT_ID}/documents/${file.document_id}/entries`);},file);
    expect(result.success).toBe(true);return result.dialogues;
}

for(const uncertain of [false,true]) test(`batch ${uncertain?'lost':'valid'} receipt through suspension keeps canonical revisions and ${uncertain?'exact retry':'one command'}`,async({page})=>{
    await start(page);await preview(page);const bodies=[];let held=false,release;
    await page.route('**/batch-edits/replace/apply',async route=>{
        bodies.push(route.request().postDataJSON());const response=await route.fetch();expect(response.status()).toBe(200);
        if(bodies.length!==1)return route.fulfill({response});held=true;await new Promise(resolve=>release=resolve);
        return uncertain?route.abort():route.fulfill({response});
    });
    try {
        await page.locator('#bulk-apply-btn').click();await expect.poll(()=>held).toBe(true);const committed=await entries(page);
        await transition(page,'pagehide');await transition(page,'pageshow');release();
        if(uncertain){
            await expect(page.locator('#bulk-apply-btn')).toHaveText('Retry');await expect(page.locator('#bulk-apply-btn')).toBeEnabled();
            const command=await page.evaluate(()=>scriptNekoTestStorage.batch().records.replace.command);expect(command).toEqual(bodies[0]);
            expect(bodies).toHaveLength(1);await page.locator('#bulk-apply-btn').click();
            await expect(page.locator('#bulk-apply-btn')).toBeHidden();expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
        } else {await expect(page.locator('#bulk-apply-btn')).toBeHidden();expect(bodies).toHaveLength(1);}
        expect(await entries(page)).toEqual(committed);
        expect(await page.evaluate(()=>scriptNekoTestStorage.batch().records.replace)).toBeUndefined();
        await projectTab(page,'editor');
        await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
        await expect(page.locator('#settings-modal')).toBeHidden();
        await expect(page.locator('#tgt-ta')).toHaveValue('Batch resumed target 0');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

test('a held preview from the suspended epoch cannot replace a fresh plan',async({page})=>{
    await start(page);let held=false,release;
    await page.route('**/batch-edits/replace/preview',async route=>{
        const response=await route.fetch();if(held)return route.fulfill({response});held=true;
        await new Promise(resolve=>release=resolve);await route.fulfill({response});
    });
    try {
        await page.locator('#bulk-find').fill('Cat');await page.locator('#bulk-replace').fill('Old preview');
        await page.locator('[onclick="ScriptNekoEditor.actions.previewBulkReplace()"] ').click();await expect.poll(()=>held).toBe(true);
        await transition(page,'pagehide');await transition(page,'pageshow');await expect(page.locator('#bulk-replace')).toBeEnabled();
        await page.locator('#bulk-replace').fill('Fresh preview');await page.locator('[onclick="ScriptNekoEditor.actions.previewBulkReplace()"] ').click();
        await expect(page.locator('#bulk-result')).toContainText('Fresh preview');release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#bulk-result')).toContainText('Fresh preview');await expect(page.locator('#bulk-result')).not.toContainText('Old preview');
        expect((await entries(page))[0].target_text).toBe('Cat target 0');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});
