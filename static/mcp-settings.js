/* Remote MCP administration and personal grants; no credentials in storage. */
(function(root) {
    'use strict';
    let lastTunnelAction='status';
    let snapshot=null, pending=null, busy=false;
    let tunnel=null, tunnelEnabled=false, tunnelBusy=false, tunnelState=null, tunnelTimer=null, tunnelDelay=2000, tunnelGeneration=0;
    const el=id=>document.getElementById(id), t=(key)=>root.I18N?.t(key) || key;
    const fields=['mcp-enabled','mcp-public-url','mcp-redirects','mcp-client-metadata'];
    const status=(id,value)=>{if(el(id))el(id).textContent=value;};
    const validSnapshot=value=>/^[a-f0-9]{64}$/.test(value?.revision)&&value.values?.MCP&&value.runtime&&typeof value.runtime.mcp_endpoint==='string';
    const sameSettings=(actual,expected)=>actual?.enabled===expected.enabled&&actual.public_url===expected.public_url
        &&['allowed_redirect_uris','allowed_client_metadata_urls'].every(key=>Array.isArray(actual[key])&&JSON.stringify(actual[key])===JSON.stringify(expected[key]));
    function countLines(){
        for(const id of ['mcp-redirects','mcp-client-metadata']){
            const box=el(id), counter=box?.nextElementSibling;
            if(counter?.classList.contains('sn-uri-count'))counter.textContent=t('mcp.settings.count')+' '+box.value.split(/\r?\n/).filter(s=>s.trim()).length;
        }
    }
    function controls() {
        countLines();
        for(const id of fields)if(el(id))el(id).disabled=busy || !snapshot || !!pending || tunnelBusy;
        if(el('mcp-settings-save'))el('mcp-settings-save').disabled=busy || !snapshot || tunnelBusy;
        if(el('mcp-settings-reload'))el('mcp-settings-reload').disabled=busy || tunnelBusy;
        const locked=busy||!snapshot||!!pending||tunnelBusy||!tunnelEnabled;
        for(const id of ['mcp-tunnel-generate','mcp-tunnel-refresh'])if(el(id))el(id).disabled=locked;
        if(el('mcp-tunnel-use'))el('mcp-tunnel-use').disabled=locked||tunnelState?.status!=='running';
    }
    const tunnelVisible=()=>!document.hidden&&!el('settings-mcp')?.hidden&&el('settings-mcp')?.classList.contains('active');
    function stopTunnelPoll(){clearTimeout(tunnelTimer);tunnelTimer=null;}
    function tunnelStatusText(state) {
        switch(state) {
        case 'stopped':return t('mcp.tunnel.stopped');
        case 'starting':return t('mcp.tunnel.starting');
        case 'running':return t('mcp.tunnel.running');
        case 'error':return t(lastTunnelAction==='status'?'mcp.tunnel.statusError':'mcp.tunnel.error');
        }
    }
    function renderTunnel() {
        if(!el('mcp-tunnel'))return;
        el('mcp-tunnel').hidden=!tunnelEnabled;
        const running=tunnelState?.status==='running';
        el('mcp-tunnel-link').hidden=!running;
        el('mcp-tunnel-origin').value=running?tunnelState.url:'';
        el('mcp-tunnel-status')?.setAttribute?.('data-state',tunnelState?.status || '');
        if(tunnelState)status('mcp-tunnel-status',tunnelStatusText(tunnelState.status)+(tunnelState.error?' '+tunnelState.error:''));
        controls();
    }
    function tunnelFailure(error) {
        if(error.code==='plugin_unavailable'||[401,403,404].includes(error.status)){tunnelEnabled=false;tunnelState=null;stopTunnelPoll();renderTunnel();}
        el('mcp-tunnel-status')?.setAttribute?.('data-state','error');
        status('mcp-tunnel-status',error.messageKey?t(error.messageKey):error.message);
        if(!tunnelEnabled)status('mcp-settings-status',error.messageKey?t(error.messageKey):error.message);
    }
    function scheduleTunnelPoll() {
        stopTunnelPoll();
        if(tunnelVisible()&&tunnelEnabled&&tunnelState?.status==='starting') {
            tunnelTimer=setTimeout(()=>void refreshTunnel(false),tunnelDelay);tunnelDelay=Math.min(tunnelDelay*2,15000);
        }
    }
    async function refreshTunnel(reset=true) {
        if(!tunnel||tunnelBusy||busy||pending)return;
        const generation=++tunnelGeneration;tunnelBusy=true;if(reset)tunnelDelay=2000;controls();
        try {lastTunnelAction='status';const state=await tunnel.status();if(generation===tunnelGeneration){tunnelState=state;renderTunnel();}}
        catch(error){if(generation===tunnelGeneration)tunnelFailure(error);}
        finally{if(generation===tunnelGeneration){tunnelBusy=false;controls();scheduleTunnelPoll();}}
    }
    async function loadTunnel() {
        if(!el('mcp-tunnel')||!root.ScriptNekoMcpTunnelClient)return;
        tunnel ||= root.ScriptNekoMcpTunnelClient.createClient({request:(...args)=>root.scriptNekoApi.request(...args)});
        stopTunnelPoll();const generation=++tunnelGeneration;tunnelBusy=true;tunnelEnabled=false;tunnelState=null;renderTunnel();
        try {
            const enabled=await tunnel.available();if(generation!==tunnelGeneration)return;
            tunnelEnabled=enabled;renderTunnel();
            if(enabled){lastTunnelAction='status';const state=await tunnel.status();if(generation===tunnelGeneration){tunnelState=state;renderTunnel();}}
        }catch(error){if(generation===tunnelGeneration)tunnelFailure(error);}
        finally{if(generation===tunnelGeneration){tunnelBusy=false;controls();scheduleTunnelPoll();}}
    }
    async function generateTunnel() {
        if(!tunnel||tunnelBusy||busy||pending||!snapshot||!tunnelEnabled)return;
        stopTunnelPoll();const generation=++tunnelGeneration;tunnelBusy=true;tunnelDelay=2000;controls();status('mcp-tunnel-status',t('mcp.tunnel.starting'));
        try {lastTunnelAction='start';const state=await tunnel.start();if(generation===tunnelGeneration){tunnelState=state;renderTunnel();}}
        catch(error){if(generation===tunnelGeneration){tunnelState=null;renderTunnel();tunnelFailure(error);if(tunnelEnabled&&(!error.status||error.uncertain||error.status>=500))status('mcp-tunnel-status',t('mcp.tunnel.uncertain'));}}
        finally{if(generation===tunnelGeneration){tunnelBusy=false;controls();scheduleTunnelPoll();}}
    }
    async function useTunnel() {
        if(!tunnel||tunnelBusy||busy||pending||!snapshot||!tunnelEnabled)return;
        stopTunnelPoll();const generation=++tunnelGeneration;tunnelBusy=true;controls();
        try {
            const origin=await tunnel.use();if(generation!==tunnelGeneration||pending)return;
            el('mcp-public-url').value=origin;status('mcp-tunnel-status',t('mcp.tunnel.saveRequired'));
        }catch(error){if(generation===tunnelGeneration){tunnelState=null;renderTunnel();tunnelFailure(error);}}
        finally{if(generation===tunnelGeneration){tunnelBusy=false;controls();}}
    }
    async function connections() {
        const box=el('mcp-connections'); if(!box)return;
        try {
            const result=await root.scriptNekoApi.request('/api/v1/self/mcp-connections');
            box.replaceChildren();
            for(const item of result.items) {
                const row=document.createElement('div'); row.className='sn-settings-row';
                const copy=document.createElement('div');copy.className='sn-settings-row-copy';
                const title=document.createElement('strong'); title.textContent=item.client_name || item.client_id;
                const projects=document.createElement('small');projects.textContent=t('mcp.settings.projects')+': '+(item.project_ids || []).length;
                copy.append(title,projects);
                const access=document.createElement('span');access.textContent=t(item.scopes.includes('scriptneko:write')?'mcp.settings.writeAccess':'mcp.settings.readAccess');copy.append(document.createElement('br'),access);
                const revoke=document.createElement('button');revoke.type='button';revoke.className='btn btn-secondary';revoke.textContent=t('mcp.settings.revoke');
                revoke.addEventListener('click',async()=>{
                    revoke.disabled=true;
                    try {await root.scriptNekoApi.request('/api/v1/self/mcp-connections/'+encodeURIComponent(item.id),{method:'DELETE',json:{}});await connections();}
                    catch(error){status('mcp-connections-status',error.message);revoke.disabled=false;}
                });row.append(copy,revoke);box.append(row);
            }
            status('mcp-connections-status',result.items.length?'':t('mcp.settings.noConnections'));
        } catch(error){status('mcp-connections-status',error.message);}
    }
    async function load() {
        if(!el('settings-mcp'))return;
        await connections();
        if(!el('mcp-settings-form') || busy || tunnelBusy)return;
        busy=true;controls();
        try {
            const result=await root.scriptNekoApi.request('/api/v1/settings/global');
            if(!validSnapshot(result))throw Object.assign(new Error(t('mcp.settings.invalidResponse')),{uncertain:true});
            snapshot=result;
            if(!pending) {
                const value=snapshot.values.MCP;
                el('mcp-enabled').checked=value.enabled;el('mcp-public-url').value=value.public_url;
                el('mcp-redirects').value=value.allowed_redirect_uris.join('\n');
                el('mcp-client-metadata').value=value.allowed_client_metadata_urls.join('\n');
            }
            el('mcp-endpoint').value=snapshot.runtime.mcp_endpoint;
            status('mcp-settings-status',pending?t('mcp.settings.retry'):snapshot.runtime.mcp_available?'':t('mcp.settings.install'));
        }catch(error){status('mcp-settings-status',error.message);}
        finally{busy=false;controls();}
        if(snapshot)await loadTunnel();
    }
    async function save(event) {
        event.preventDefault();if(busy || !snapshot || tunnelBusy)return;
        const lines=id=>el(id).value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
        if(!pending)pending={revision:snapshot.revision,operation_id:root.scriptNekoApi.operationId(),values:{MCP:{
            enabled:el('mcp-enabled').checked,public_url:el('mcp-public-url').value.trim().replace(/\/$/,''),
            allowed_redirect_uris:lines('mcp-redirects'),allowed_client_metadata_urls:lines('mcp-client-metadata')}}};
        busy=true;controls();
        try {
            const result=await root.scriptNekoApi.request('/api/v1/settings/global',{method:'PATCH',json:pending});
            if(!validSnapshot(result)||result.success!==true||result.operation_id!==pending.operation_id||typeof result.replayed!=='boolean'||!sameSettings(result.values.MCP,pending.values.MCP))throw Object.assign(new Error(t('mcp.settings.invalidResponse')),{uncertain:true});
            snapshot=result;pending=null;
            el('mcp-endpoint').value=snapshot.runtime.mcp_endpoint;status('mcp-settings-status',t('mcp.settings.saved'));
        }catch(error){
            if(!error.uncertain)pending=null;
            status('mcp-settings-status',error.message+(pending?' '+t('mcp.settings.retry'):''));
        }finally{busy=false;controls();scheduleTunnelPoll();}
    }
    document.addEventListener('DOMContentLoaded',()=>{
        el('mcp-settings-form')?.addEventListener('submit',save);
        el('mcp-settings-reload')?.addEventListener('click',load);
        el('mcp-tunnel-generate')?.addEventListener('click',generateTunnel);
        el('mcp-tunnel-refresh')?.addEventListener('click',()=>void refreshTunnel());
        el('mcp-tunnel-use')?.addEventListener('click',useTunnel);
        const section=el('settings-mcp');
        if(section)new MutationObserver(()=>{if(!tunnelVisible())stopTunnelPoll();else scheduleTunnelPoll();}).observe(section,{attributes:true,attributeFilter:['hidden','class']});
        document.addEventListener('visibilitychange',()=>{if(!tunnelVisible())stopTunnelPoll();else scheduleTunnelPoll();});
        document.addEventListener('i18n:changed',renderTunnel);
        for(const id of ['mcp-redirects','mcp-client-metadata'])el(id)?.addEventListener('input',countLines);
    });
    root.ScriptNekoMcpSettings=Object.freeze({load});
})(globalThis);
