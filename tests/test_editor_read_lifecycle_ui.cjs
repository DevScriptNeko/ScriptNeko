const {test,expect}=require('./editor_ui_transport.cjs');
const {start,transition}=require('./editor_ui_hook.cjs');

test('twenty suspended index reads abort their native transport and a fresh hook text still navigates',async({page},info)=>{
    await page.addInitScript(()=>{
        const nativeFetch=window.fetch.bind(window),calls=[];
        window.fetch=async(input,init)=>{
            const url=new URL(input instanceof Request?input.url:input,location.href);
            if(!url.pathname.endsWith('/hook-index'))return nativeFetch(input,init);
            const signal=init?.signal??(input instanceof Request?input.signal:null);
            const call={id:new Headers(init?.headers).get('X-Request-ID'),aborted:!!signal?.aborted,settled:false,status:null};
            calls.push(call);const onAbort=()=>{call.aborted=true;};
            signal?.addEventListener('abort',onAbort,{once:true});
            try {const response=await nativeFetch(input,init);call.status=response.status;return response;}
            finally {call.settled=true;signal?.removeEventListener('abort',onAbort);}
        };
        window.hookIndexTransportEvidence=()=>calls.map(call=>({...call}));
    });
    const {connections,send}=await start(page,{observeSockets:true});
    let armed=false,stopped=false;const held=[],releases=[];
    await page.route('**/hook-index?*',async route=>{
        if(!armed)return route.fallback();
        armed=false;const id=route.request().headers()['x-request-id'];
        const response=await route.fetch();expect(response.status()).toBe(200);
        held.push({id,status:response.status()});
        if(!stopped)await new Promise(resolve=>releases.push(resolve));
        await route.fulfill({response});
    });
    try {
        await transition(page,'pagehide');
        for(let cycle=0;cycle<20;cycle++){
            armed=true;await transition(page,'pageshow');
            await expect.poll(()=>held.length).toBe(cycle+1);
            await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(1);
            await transition(page,'pagehide');
            const id=held[cycle].id;
            await expect.poll(()=>page.evaluate(id=>hookIndexTransportEvidence().find(call=>call.id===id),id))
                .toMatchObject({id,aborted:true,settled:true});
            await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(0);
            expect(await page.evaluate(()=>scriptNekoHookSocketProbe.state().every(row=>row.callbacks===0))).toBe(true);
            releases[cycle]();
        }
        armed=false;await transition(page,'pageshow');
        await expect(page.locator('#hook-status-text')).toHaveText('Connected');
        send('Alpha second');await expect(page.locator('#src-ta')).toContainText('Alpha second');
        await transition(page,'pagehide',false);
        await expect.poll(()=>connections.filter(row=>!row.closed).length).toBe(0);
        expect(connections).toHaveLength(22);
    } finally {
        const calls=await page.evaluate(()=>hookIndexTransportEvidence());
        await info.attach('hook-index-abort-evidence',{body:Buffer.from(JSON.stringify({held,calls})),contentType:'application/json'});
        stopped=true;for(const release of releases)release();await page.unrouteAll({behavior:'wait'});
    }
});
