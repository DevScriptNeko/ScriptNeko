const {test,expect}=require('./editor_ui_transport.cjs');
const {start,openPiP,simulatePiP,observeOverlayIntervals,transition}=require('./editor_ui_overlay.cjs');

test('a held PiP creation cannot mount a window after its opener is suspended',async({page})=>{
    await page.addInitScript(simulatePiP);await start(page);await page.evaluate(()=>scriptNekoPiPProbe.hold(true));
    const opening=page.waitForEvent('popup');await page.evaluate(()=>ScriptNekoEditor.actions.openOverlaySettings());await page.locator('#overlay-toggle-btn').click();const popup=await opening;
    await popup.waitForLoadState('load');
    try {
        await transition(page,'pagehide');await page.evaluate(()=>scriptNekoPiPProbe.release());
        await expect.poll(()=>popup.isClosed()).toBe(true);
        await transition(page,'pageshow');await expect(page.locator('#tgt-ta')).toBeVisible();
    } finally {if(!popup.isClosed())await popup.close();}
});

test('standalone suspension owns one geometry interval and final disposal cancels it',async({page})=>{
    await page.addInitScript(observeOverlayIntervals);const fixture=await start(page);
    await page.goto(`${process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136'}/editor/${fixture.folder}/?standalone_overlay=1`);await expect(page.locator('#ov-tgt')).toBeVisible();
    expect(await page.evaluate(()=>scriptNekoOverlayResourceProbe())).toBe(1);
    await transition(page,'pagehide');expect(await page.evaluate(()=>scriptNekoOverlayResourceProbe())).toBe(0);
    await transition(page,'pageshow');expect(await page.evaluate(()=>scriptNekoOverlayResourceProbe())).toBe(1);
    await transition(page,'pagehide',false);expect(await page.evaluate(()=>scriptNekoOverlayResourceProbe())).toBe(0);
});

test('repeated open gestures share a held PiP request',async({page})=>{
    await page.addInitScript(simulatePiP);await start(page);await page.evaluate(()=>scriptNekoPiPProbe.hold(true));
    const opening=page.waitForEvent('popup');await page.evaluate(()=>ScriptNekoEditor.actions.openOverlaySettings());await page.locator('#overlay-toggle-btn').click();const popup=await opening;
    await popup.waitForLoadState('load');
    try {
        await page.evaluate(()=>ScriptNekoEditor.actions.openOverlaySettings());await page.locator('#overlay-toggle-btn').click();expect(await page.evaluate(()=>scriptNekoPiPProbe.count())).toBe(1);
        await page.evaluate(()=>scriptNekoPiPProbe.release());await expect(popup.locator('#ov-tgt')).toBeVisible();
    } finally {if(!popup.isClosed())await popup.close();}
});

test('20 standalone resume cycles keep one geometry timer and one action per click',async({page})=>{
    await page.addInitScript(observeOverlayIntervals);const fixture=await start(page);
    await page.goto(`${process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136'}/editor/${fixture.folder}/?standalone_overlay=1`);await expect(page.locator('#ov-tgt')).toBeVisible();
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    for(let cycle=0;cycle<20;cycle++) {
        await transition(page,'pagehide');expect(await page.evaluate(()=>scriptNekoOverlayResourceProbe())).toBe(0);
        await transition(page,'pageshow');expect(await page.evaluate(()=>scriptNekoOverlayResourceProbe())).toBe(1);
        await page.locator('#ov-gear').click();await expect(page.locator('#ov-gear')).toHaveAttribute('aria-expanded','true');
        await page.keyboard.press('Escape');await expect(page.locator('#ov-gear')).toHaveAttribute('aria-expanded','false');
    }
    await page.locator('#ov-next').click();await expect(page.locator('#ov-counter')).toHaveText('2 / 2');
    await transition(page,'pagehide',false);expect(await page.evaluate(()=>scriptNekoOverlayResourceProbe())).toBe(0);
    expect(errors).toEqual([]);
});

test('closing PiP commits the bound draft promptly and reopening preserves it offline',async({page})=>{
    await page.addInitScript(simulatePiP);await start(page);
    await page.route('**/api/v1/projects/*/documents/*/entries/*',route=>route.request().method()==='PATCH'?route.abort():route.continue());
    let popup=await openPiP(page);
    try {
        await popup.locator('#ov-tgt').fill('Owned offline PiP draft');await popup.close();
        await expect(page.locator('#tgt-ta')).toHaveValue('Owned offline PiP draft');
        expect(await page.evaluate(()=>Object.values(scriptNekoTestStorage.editor().records)[0].content)).toBe('Owned offline PiP draft');
        popup=await openPiP(page);await expect(popup.locator('#ov-tgt')).toHaveValue('Owned offline PiP draft');
    } finally {if(!popup.isClosed())await popup.close();}
});

test('a held receipt from closed PiP preserves newer typing in its reopened window and settles both intents once',async({page})=>{
    await page.addInitScript(simulatePiP);await start(page);await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    const requests=[];let release,held=false;
    await page.route('**/api/v1/projects/*/documents/*/entries/*',async route=>{
        if(route.request().method()!=='PATCH')return route.continue();
        requests.push({...route.request().postDataJSON(),path:new URL(route.request().url()).pathname});const response=await route.fetch();expect(response.status()).toBe(200);
        if(requests.length===1){held=true;await new Promise(resolve=>release=resolve);}
        await route.fulfill({response});
    });
    let popup=await openPiP(page);
    try {
        const entryId=Number(await popup.locator('#ov-tgt').getAttribute('data-entry-id'));expect(entryId).toBeGreaterThan(0);
        await popup.locator('#ov-tgt').fill('Original closed-window intent');await popup.locator('#ov-tgt').press('Control+Enter');await expect.poll(()=>held).toBe(true);
        await popup.close();popup=await openPiP(page);await expect(popup.locator('#ov-tgt')).toHaveValue('Original closed-window intent');
        await popup.locator('#ov-tgt').fill('Newer reopened-window intent');await popup.locator('#ov-tgt').press('Control+Enter');
        expect(requests).toHaveLength(1);release();await expect.poll(()=>requests.length).toBe(2);
        await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);
        await expect(page.locator('#save-indicator')).toHaveText(await page.evaluate(()=>I18N.t('common.saved')));await expect(page.locator('#tgt-ta')).toHaveValue('Newer reopened-window intent');
        await expect(popup.locator('#ov-tgt')).toHaveValue('Newer reopened-window intent');await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-dirty','0');
        expect(requests.map(body=>body.changes.target_text)).toEqual(['Original closed-window intent','Newer reopened-window intent']);
        expect(requests.every(body=>body.path.endsWith(`/entries/${entryId}`))).toBe(true);
        expect(requests[0].operation_id).not.toBe(requests[1].operation_id);
        const entries=await page.evaluate(()=>{
            const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
            return scriptNekoApi.result(`/api/v1/projects/${config.PROJECT_ID}/hook-index?limit=500&offset=0`);
        });
        expect(entries.entries.find(row=>row.id===entryId)?.target_text).toBe('Newer reopened-window intent');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});if(!popup.isClosed())await popup.close();}
});

test('a late standalone registration releases only its old binding after suspend and cannot replace the resumed title',async({page})=>{
    const fixture=await start(page);let release,held=false;const registrations=[],commands=[];
    await page.context().route('**/local-overlay-windows{,/**}',async route=>{
        const body=route.request().postDataJSON();
        if(body.action) {const id=route.request().url().split('/').pop();commands.push({id,...body});return route.fulfill({json:{success:true,window_id:id,...body}});}
        const id=String(registrations.length+1).repeat(32);registrations.push(id);
        if(registrations.length===1){held=true;await new Promise(resolve=>release=resolve);}
        return route.fulfill({json:{success:true,window_id:id,title:`ScriptNeko Overlay [${id}]`}});
    });
    try {
        await page.goto(`${process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136'}/editor/${fixture.folder}/?standalone_overlay=1`);await expect(page.locator('#ov-tgt')).toBeVisible();await expect.poll(()=>held).toBe(true);
        // Chromium keepalive can bypass browser routes. Observe and fulfill the
        // public raw transport handoff synchronously, so no OS command escapes.
        await page.evaluate(()=>{
            const api=window.scriptNekoApi;window.scriptNekoWindowDisposals=[];
            window.scriptNekoApi={...api,raw:(path,options)=>{
                if(path.includes('/local-overlay-windows/')) {
                    window.scriptNekoWindowDisposals.push({id:path.split('/').pop(),...JSON.parse(options.body),keepalive:options.keepalive});
                    return Promise.resolve(new Response('{}',{status:200}));
                }
                return api.raw(path,options);
            }};
        });
        await transition(page,'pagehide');await transition(page,'pageshow');await expect.poll(()=>registrations.length).toBe(2);
        await expect(page).toHaveTitle(`ScriptNeko Overlay [${registrations[1]}]`);release();
        await expect.poll(()=>page.evaluate(id=>scriptNekoWindowDisposals.filter(command=>command.id===id&&command.action==='release'&&command.keepalive).length,registrations[0])).toBe(1);
        await expect(page).toHaveTitle(`ScriptNeko Overlay [${registrations[1]}]`);
        expect(commands.some(command=>command.id===registrations[0]&&command.action!=='release')).toBe(false);
        await transition(page,'pagehide',false);
        await expect.poll(()=>page.evaluate(id=>scriptNekoWindowDisposals.filter(command=>command.id===id&&command.action==='release'&&command.keepalive).length,registrations[1])).toBe(1);
    } finally {release?.();await page.context().unrouteAll({behavior:'wait'});}
});

test('a PiP receipt settles while its opener is suspended and its closed frame is replaced on resume without replay',async({page})=>{
    await page.addInitScript(simulatePiP);await start(page);await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    let release,held=false,completed=false;const requests=[];
    await page.route('**/api/v1/projects/*/documents/*/entries/*',async route=>{
        if(route.request().method()!=='PATCH')return route.continue();
        requests.push(route.request().postDataJSON());const response=await route.fetch();expect(response.status()).toBe(200);
        held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});completed=true;
    });
    let popup=await openPiP(page);
    try {
        await popup.locator('#ov-tgt').fill('Settled with suspended opener');await popup.locator('#ov-tgt').press('Control+Enter');await expect.poll(()=>held).toBe(true);
        await transition(page,'pagehide');await popup.close();release();await expect.poll(()=>completed).toBe(true);
        await expect.poll(()=>page.evaluate(()=>Object.keys(scriptNekoTestStorage.editor().records).length)).toBe(0);
        await transition(page,'pageshow');await expect(page.locator('#tgt-ta')).toHaveValue('Settled with suspended opener');await expect(page.locator('#tgt-ta')).not.toHaveClass(/dirty/);
        popup=await openPiP(page);await expect(popup.locator('#ov-tgt')).toHaveValue('Settled with suspended opener');await expect(popup.locator('#ov-tgt')).toHaveAttribute('data-dirty','0');
        expect(requests).toHaveLength(1);
    } finally {release?.();await page.unrouteAll({behavior:'wait'});if(!popup.isClosed())await popup.close();}
});
