/* Reuses the host-owned Quick Tunnel. No MCP configuration or tunnel stop command. */
(function(root, factory) {
    const api=factory();
    if(typeof module==='object'&&module.exports)module.exports=api;
    else root.ScriptNekoMcpTunnelClient=api;
})(globalThis,function() {
    'use strict';
    const pluginId='cloudflare_quick_tunnel';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
    /** @param {string} key */
    const invalid=key=>Object.assign(new Error(key),{messageKey:key,code:'invalid_acknowledgement',uncertain:true});
    /** @param {unknown} value */
    function origin(value) {
        if(typeof value!=='string'||!/^https:\/\/[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.trycloudflare\.com$/.test(value))throw invalid('mcp.tunnel.invalidResponse');
        return value;
    }
    /** @param {unknown} response @returns {import('../docs/mcp-tunnel-client.d.ts').TunnelState} */
    function state(response) {
        if(!object(response)||response.success!==true||!object(response.result))throw invalid('mcp.tunnel.invalidResponse');
        const value=response.result;
        if(Object.keys(value).length!==3||typeof value.status!=='string'||!['stopped','starting','running','error'].includes(value.status)
            ||!(value.error===null||typeof value.error==='string')||!(value.url===null||typeof value.url==='string'))throw invalid('mcp.tunnel.invalidResponse');
        if(value.status==='running')origin(value.url);
        else if(value.url!==null)throw invalid('mcp.tunnel.invalidResponse');
        return Object.freeze({status:/** @type {import('../docs/mcp-tunnel-client.d.ts').TunnelState['status']} */(value.status),url:/** @type {string|null} */(value.url),error:/** @type {string|null} */(value.error)});
    }
    /** @param {import('../docs/mcp-tunnel-client.d.ts').TunnelClientPorts} ports */
    function createClient({request}) {
        /** @type {Promise<import('../docs/mcp-tunnel-client.d.ts').TunnelState>|null} */let startFlight=null;
        async function available() {
            const response=await request('/api/v1/settings/plugins');
            if(!object(response)||response.success!==true||!Array.isArray(response.plugins))throw invalid('mcp.tunnel.invalidResponse');
            const plugin=response.plugins.find(value=>object(value)&&value.id===pluginId);
            if(!object(plugin)||plugin.enabled!==true||plugin.error||!Array.isArray(plugin.actions))return false;
            const actions=plugin.actions;
            return ['start','status'].every(action=>actions.some(value=>object(value)&&value.id===action&&value.scope==='global'));
        }
        async function authorize() {
            if(!await available())throw Object.assign(new Error('mcp.tunnel.unavailable'),{messageKey:'mcp.tunnel.unavailable',code:'plugin_unavailable'});
        }
        /** @param {'start'|'status'} action */async function action(action) {
            return state(await request('/api/v1/plugins/'+pluginId+'/actions/'+action,{method:'POST',json:{payload:{}},timeoutMs:120000}));
        }
        async function status() {await authorize();return action('status');}
        function start() {
            if(startFlight)return startFlight;
            startFlight=(async()=>{
                // Resolve any earlier uncertain start through a read. Never blindly replay tunnel creation.
                const current=await status();
                return ['running','starting'].includes(current.status)?current:action('start');
            })().finally(()=>{startFlight=null;});
            return startFlight;
        }
        async function use() {
            const current=await status();
            if(current.status!=='running')throw Object.assign(new Error('mcp.tunnel.notRunning'),{messageKey:'mcp.tunnel.notRunning',code:'tunnel_not_running'});
            return origin(current.url);
        }
        return Object.freeze({available,status,start,use});
    }
    return Object.freeze({createClient});
});
