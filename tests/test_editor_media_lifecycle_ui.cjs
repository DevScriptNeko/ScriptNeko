const {test, expect} = require('./editor_ui_transport.cjs');
const {chooseFile, readCatalog} = require('./editor_ui_files.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

function observeMediaResources() {
    const registrations = new Map(), urls = new Set();
    const add = EventTarget.prototype.addEventListener, remove = EventTarget.prototype.removeEventListener;
    EventTarget.prototype.addEventListener = function(type, listener, options) {
        const entries = registrations.get(this) || [];
        if (!entries.some(entry => entry.type === type && entry.listener === listener)) entries.push({type,listener});
        registrations.set(this,entries); return add.call(this,type,listener,options);
    };
    EventTarget.prototype.removeEventListener = function(type,listener,options) {
        registrations.set(this,(registrations.get(this)||[]).filter(entry => entry.type!==type || entry.listener!==listener));
        return remove.call(this,type,listener,options);
    };
    const create = URL.createObjectURL.bind(URL), revoke = URL.revokeObjectURL.bind(URL);
    URL.createObjectURL = blob => {const url=create(blob);urls.add(url);return url;};
    URL.revokeObjectURL = url => {urls.delete(url);revoke(url);};
    window.mediaResourceEvidence = () => ({
        font: (registrations.get(document.getElementById('draw-font-size')) || []).filter(entry => entry.type==='input').length,
        urls: urls.size
    });
}
function holdUploadReceipt(forged) {
    const fetch = window.fetch.bind(window);
    window.mediaReceiptEvidence = {operations:[],statuses:[],held:false};
    window.fetch = async (url,options) => {
        if (options?.method!=='POST' || !String(url).endsWith('/attachments')) return fetch(url,options);
        const evidence=window.mediaReceiptEvidence;
        evidence.operations.push(options.body.get('operation_id'));
        const response=await fetch(url,options);evidence.statuses.push(response.status);
        if (evidence.operations.length!==1) return response;
        evidence.held=true;
        await new Promise(resolve=>window.releaseMediaReceipt=resolve);
        if (!forged) return response;
        const receipt=await response.json();receipt.operation_id='forged-operation';
        return new Response(JSON.stringify(receipt),{status:response.status,headers:{'Content-Type':'application/json'}});
    };
}
async function start(page) {
    await page.setViewportSize({width:1280,height:900});
    await page.route('**/*',route=> {
        const url=new URL(route.request().url());
        return url.hostname==='127.0.0.1' || (url.protocol==='blob:' && url.origin===origin) ? route.continue() : route.abort();
    });
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(() => scriptNekoTestDOM.ready());
    const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_hook', {method:'POST',json:{}}));
    expect(fixture.folder).toMatch(/^HookFixture/);
    await page.goto(`${origin}/editor/${fixture.folder}/`);
    await page.evaluate(() => scriptNekoTestDOM.ready());
    await chooseFile(page, 'a.json');
    await expect(page.locator('#dlg-counter')).toHaveText('1 / 2');
    await expect(page.locator('#btn-next')).toBeEnabled();
    await expect.poll(()=>page.evaluate(()=>scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
    const fileKey=await page.locator('#file-list .file-item.active').getAttribute('data-file-key');
    const file=(await readCatalog(page)).find(row=>row.file_key===fileKey);
    expect(file.document_id).toMatch(/^[a-f0-9]{32}$/);
    const entries=await page.evaluate(documentId=>{
        const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        return scriptNekoApi.result(`/api/v1/projects/${config.PROJECT_ID}/documents/${documentId}/entries`);
    },file.document_id);
    expect(entries.success).toBe(true);expect(entries.dialogues).toHaveLength(2);
    return entries.dialogues;
}
async function attachments(page,entryId) {
    const response=await page.evaluate(entryId=>{
        const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        return scriptNekoApi.result(`/api/v1/projects/${config.PROJECT_ID}/entries/${entryId}/attachments`);
    },entryId);
    expect(response.success).toBe(true);return response.attachments;
}
async function drawing(page) {
    const png=await page.evaluate(()=>{
        const image=document.createElement('canvas');image.width=240;image.height=120;
        const context=image.getContext('2d');context.fillStyle='#857de9';context.fillRect(0,0,240,120);
        return image.toDataURL('image/png').split(',')[1];
    });
    await page.locator('#v2-tab-attach').click();
    await page.locator('#attach-file-input').setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
    await expect(page.locator('#draw-modal')).toBeVisible();
}
async function transition(page,name,persisted=true) {
    await page.evaluate(({name,persisted})=>window.dispatchEvent(new PageTransitionEvent(name,{persisted})),{name,persisted});
}

const mediaLifecycleTest=test.extend({
    drawingLifecycle:[async({page},use)=>{
        await page.addInitScript(observeMediaResources);
        const entries=await start(page),before=await attachments(page,entries[0].id);
        await drawing(page);
        await use({page,before});
    },{timeout:60000}]
});

// Preparation uses its own bounded fixture; twenty cycles, upload and final
// attachment/resource checks keep the unchanged ordinary 60-second test budget.
mediaLifecycleTest('drawing text survives 20 persisted transitions with one font listener and no object URL leak',async({drawingLifecycle:{page,before}})=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.locator('#draw-tool-text').click();await page.locator('#draw-canvas').click({position:{x:30,y:30}});
    await page.locator('.draw-text-input').fill('Keep this caption');
    expect(await page.evaluate(()=>mediaResourceEvidence())).toEqual({font:1,urls:0});
    for(let cycle=0;cycle<20;cycle++) {
        await transition(page,'pagehide');expect(await page.evaluate(()=>mediaResourceEvidence())).toEqual({font:0,urls:0});
        await transition(page,'pageshow');expect(await page.evaluate(()=>mediaResourceEvidence())).toEqual({font:1,urls:0});
        await expect(page.locator('.draw-text-input')).toHaveValue('Keep this caption');
        // Complete the polling handshake before suspending again so pagehide can close its transport.
        await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id),
            {intervals: [100, 200]}).toMatch(/^[a-f0-9]{32}$/);
    }
    await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();await expect(page.locator('#draw-modal')).toBeHidden();
    expect(await page.evaluate(()=>mediaResourceEvidence())).toEqual({font:0,urls:0});
    await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(before.length+1);
    await transition(page,'pagehide',false);expect(await page.evaluate(()=>mediaResourceEvidence())).toEqual({font:0,urls:0});expect(errors).toEqual([]);
});

for(const forged of [false,true]) test(`resumed drawing ${forged ? 'rejects a forged receipt and retries one operation' : 'settles a held receipt without replay or painting another entry'}`,async({page})=>{
    await page.addInitScript(holdUploadReceipt,forged);const entries=await start(page);
    const before=await attachments(page,entries[0].id), otherBefore=await attachments(page,entries[1].id);await drawing(page);
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    try {
        await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
        await expect.poll(()=>page.evaluate(()=>mediaReceiptEvidence.held)).toBe(true);
        await transition(page,'pagehide');await transition(page,'pageshow');
        // The command belongs to the original entry even after navigation.
        await page.keyboard.press('ArrowRight');await expect(page.locator('#dlg-counter')).toHaveText('2 / 2');
        await page.evaluate(()=>releaseMediaReceipt());
        if (forged) {
            await expect(page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]')).toHaveText('Retry upload');
            await expect(page.locator('#draw-color')).toBeDisabled();
            await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
        }
        await expect(page.locator('#draw-modal')).toBeHidden();
        await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(otherBefore.length);
        const evidence=await page.evaluate(()=>mediaReceiptEvidence);
        expect(evidence.statuses).toEqual(forged ? [200,200] : [200]);
        expect(new Set(evidence.operations).size).toBe(1);
        expect((await attachments(page,entries[0].id)).length).toBe(before.length+1);
        expect(await attachments(page,entries[1].id)).toEqual(otherBefore);
        expect(errors).toEqual([]);
    } finally {await page.evaluate(()=>window.releaseMediaReceipt?.());await page.unrouteAll({behavior:'wait'});}
});
