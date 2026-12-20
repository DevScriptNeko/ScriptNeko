const {test,expect}=require('./editor_ui_transport.cjs');
const {start,transition}=require('./editor_ui_hook.cjs');

test('Luna sync remains enabled after the editor is reloaded',async({page})=>{
    const {connections}=await start(page);
    await page.reload();
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(1);
    await page.locator('#hook-toolbar-badge').click();
    await expect(page.locator('#hook-enabled-toggle')).toBeChecked();
    await page.locator('#hook-enabled-toggle').setChecked(false);
    await page.reload();
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(0);
});

test('a synced hook index processes current text without waiting for an invalidated file read',async({page})=>{
    const {send}=await start(page);
    let release,held=false,stopped=false;
    await page.route('**/documents/*/entries?*',async route=>{
        const response=await route.fetch();expect(response.status()).toBe(200);held=true;
        if(!stopped)await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try {
        send('Beta first');await expect.poll(()=>held).toBe(true);
        const fresh=page.waitForResponse(response=>response.url().includes('/hook-index?')&&response.status()===200);
        await page.evaluate(()=>ScriptNekoEditor.actions.syncAll());await fresh;
        send('Alpha second');
        await expect(page.locator('#src-ta')).toContainText('Alpha second');
        release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#src-ta')).toContainText('Alpha second');
        await expect(page.locator('#file-list [aria-pressed="true"]')).toHaveAttribute('data-file-key','a.json');
    } finally {stopped=true;release?.();await page.unrouteAll({behavior:'wait'});}
});

test('a current native text waiting for index survives realtime disconnect and authorized refresh',async({page},info)=>{
    const {connections,send}=await start(page,{observeSockets:true});
    let allowFresh=false,stopped=false,markHeld;
    const releases=[];
    const held=new Promise(resolve=>markHeld=resolve);
    await page.route('**/hook-index?*',async route=>{
        const hold=!allowFresh;
        const response=await route.fetch();expect(response.status()).toBe(200);
        if(hold&&!stopped){markHeld();await new Promise(resolve=>releases.push(resolve));}
        await route.fulfill({response});
    });
    try {
        await transition(page,'pagehide');await transition(page,'pageshow');
        await held;
        await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(1);
        await expect.poll(()=>page.evaluate(()=>scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
        send('Alpha second');
        await expect.poll(()=>page.evaluate(()=>scriptNekoHookSocketProbe.events().filter(row=>row.type==='message'&&row.text==='Alpha second').length)).toBe(1);
        await expect(page.locator('#src-ta')).toContainText('Alpha first');
        // Only the raw transport is disconnected; no hook owner or writer is exposed.
        expect(await page.evaluate(()=>{const socket=scriptNekoTransportProbe.socket(),wasConnected=socket.connected;socket.disconnect();return wasConnected;})).toBe(true);
        const refreshed=page.waitForResponse(response=>response.url().includes('/hook-index?')&&response.status()===200);
        allowFresh=true;
        await page.evaluate(()=>scriptNekoTransportProbe.socket().connect());
        await refreshed;
        await expect(page.locator('#src-ta')).toContainText('Alpha second');
        stopped=true;for(const release of releases)release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#src-ta')).toContainText('Alpha second');
    } finally {
        const evidence=await page.evaluate(()=>({events:scriptNekoHookSocketProbe.events(),sockets:scriptNekoHookSocketProbe.state(),
            source:document.getElementById('src-ta').textContent,preview:document.getElementById('hook-last-text').textContent}));
        await info.attach('hook-disconnect-evidence',{body:Buffer.from(JSON.stringify(evidence)),contentType:'application/json'});
        stopped=true;for(const release of releases)release();await page.unrouteAll({behavior:'wait'});
    }
});

test('a slow hook read cannot navigate after native A to B to A selection',async({page})=>{
    const {send}=await start(page);send('Alpha first');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    let release,held=false;
    await page.route('**/documents/*/entries?*',async route=>{
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try {
        send('Beta first');await expect.poll(()=>held).toBe(true);
        await page.locator('#src-ta').click();await page.keyboard.press('ArrowRight');await expect(page.locator('#src-ta')).toContainText('Alpha second');
        await page.keyboard.press('ArrowLeft');await expect(page.locator('#src-ta')).toContainText('Alpha first');
        release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#src-ta')).toContainText('Alpha first');
        await expect(page.locator('#file-list [aria-pressed="true"]')).toHaveAttribute('data-file-key','a.json');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

test('hook suspension closes its WebSocket and resume restores the saved connection',async({page})=>{
    const {connections,send}=await start(page);send('Alpha first');await expect(page.locator('#src-ta')).toContainText('Alpha first');
    await transition(page,'pagehide');
    await expect.poll(()=>connections.filter(row=>!row.closed).length,{timeout:3000}).toBe(0);
    await transition(page,'pageshow');
    await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(1);
    expect(connections).toHaveLength(2);
    await transition(page,'pagehide',false);
    await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(0);
});

test('20 hook suspend and resume cycles detach old callbacks and restore the connection',async({page},testInfo)=>{
    const {connections,send}=await start(page,{observeSockets:true});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    const evidence={reads:[],cycles:[]}, pending=[];
    const responseListener=response=>{
        const url=new URL(response.url());
        if (!url.pathname.endsWith('/hook-index') && !url.pathname.endsWith('/entries')) return;
        const item={time:Date.now(),path:url.pathname+url.search,status:response.status()};
        evidence.reads.push(item);
        pending.push(response.json().then(body=>{
            item.success=body.success;item.count=(body.entries || body.dialogues || []).length;
        }).catch(error=>{item.error=error.message;}));
    };
    page.on('response',responseListener);
    // Observe DOM mutations passively so diagnostics do not add waits to the cycle.
    await page.evaluate(()=>{
        const ids=['hook-status-text','hook-last-text','hook-match-status','src-ta','dlg-counter'];
        const read=()=>Object.fromEntries(ids.map(id=>[id,document.getElementById(id)?.textContent]));
        const events=[{time:Date.now(),dom:read()}];
        const observer=new MutationObserver(()=>events.push({time:Date.now(),dom:read()}));
        for (const id of ids) observer.observe(document.getElementById(id),{childList:true,subtree:true,characterData:true});
        const transportEvents=[],socket=scriptNekoTransportProbe.socket();
        const connected=()=>transportEvents.push({time:Date.now(),event:'connect'});
        const disconnected=()=>transportEvents.push({time:Date.now(),event:'disconnect'});
        socket.on('connect',connected);socket.on('disconnect',disconnected);
        window.hookLifecycleDOMEvidence={events,observer,read,transportEvents,
            cleanup:()=>{socket.off('connect',connected);socket.off('disconnect',disconnected);}};
    });
    try {
    for(let cycle=0;cycle<20;cycle++) {
        const index=connections.length-1;
        await page.evaluate(index=>scriptNekoHookSocketProbe.capture(index),index);
        await transition(page,'pagehide');await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(0);
        expect(await page.evaluate(()=>scriptNekoHookSocketProbe.state().every(row=>row.callbacks===0))).toBe(true);
        await transition(page,'pageshow');
        await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(1);
        await expect(page.locator('#hook-status-text')).toHaveText('Connected');
        await page.evaluate(index=>scriptNekoHookSocketProbe.replay(index,'Beta first'),index);
        await expect(page.locator('#hook-status-text')).toHaveText('Connected');
        await expect(page.locator('#src-ta')).toContainText('Alpha first');
        // The native hook can open before Socket.IO has joined the project.
        // Finish that handshake before suspending again so the next cycle
        // does not strand a pending polling transport on the fixture server.
        await expect.poll(()=>page.evaluate(()=>scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
        evidence.cycles.push({cycle,time:Date.now(),connections:connections.map(row=>({url:row.url,closed:row.closed}))});
    }
    expect(connections).toHaveLength(21);send('Alpha second');evidence.sentCurrentTextAt=Date.now();
    await expect(page.locator('#src-ta')).toContainText('Alpha second');
    await transition(page,'pagehide',false);await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(0);
    expect(await page.evaluate(()=>scriptNekoHookSocketProbe.state().every(row=>row.callbacks===0))).toBe(true);
    expect(errors).toEqual([]);
    } finally {
        evidence.dom=await page.evaluate(()=>{
            const probe=window.hookLifecycleDOMEvidence;probe.observer.disconnect();probe.cleanup();
            return {events:probe.events,final:probe.read(),sockets:scriptNekoHookSocketProbe.state(),
                socketEvents:scriptNekoHookSocketProbe.events(),transportEvents:probe.transportEvents};
        });
        page.off('response',responseListener);await Promise.all(pending);
        await testInfo.attach('hook-lifecycle-evidence',{body:Buffer.from(JSON.stringify({...evidence,errors},null,2)),contentType:'application/json'});
    }
});

test('a held pre-suspension read does not block the resumed hook or publish late navigation',async({page})=>{
    const {connections,send}=await start(page);let release,held=false;
    await page.route('**/documents/*/entries?*',async route=>{
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    },{times:1});
    try {
        send('Beta first');await expect.poll(()=>held).toBe(true);await transition(page,'pagehide');await transition(page,'pageshow');
        await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(1);send('Alpha second');
        await expect(page.locator('#src-ta')).toContainText('Alpha second');
        release();await page.unrouteAll({behavior:'wait'});await expect(page.locator('#src-ta')).toContainText('Alpha second');
    } finally {release?.();await page.unrouteAll({behavior:'wait'});}
});

test('a closed hook endpoint reconnects once and rejects callbacks captured from the old socket',async({page})=>{
    const {connections,send}=await start(page,{observeSockets:true});
    await page.evaluate(()=>scriptNekoHookSocketProbe.capture(0));
    connections[0].closed=true;await connections[0].socket.close({code:1000,reason:'Synthetic local endpoint restart'});
    await expect.poll(()=>connections.length).toBe(2);await expect(page.locator('#hook-status-text')).toHaveText('Connected');
    send('Alpha second');await expect(page.locator('#src-ta')).toContainText('Alpha second');
    await page.evaluate(()=>scriptNekoHookSocketProbe.replay(0,'Beta first'));
    await expect(page.locator('#src-ta')).toContainText('Alpha second');await expect(page.locator('#hook-status-text')).toHaveText('Connected');
    expect(connections.filter(row=>!row.closed)).toHaveLength(1);
    expect(await page.evaluate(()=>scriptNekoHookSocketProbe.state()[0].callbacks)).toBe(0);
});
