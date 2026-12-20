/* A disposable HTTP listener emulates a trusted TLS proxy for UI-only tests.
 * Real transport/certificate/Origin acceptance is tested by verify_team_tls.py.
 */
'use strict';
async function installSyntheticTLSProxy(context,origin) {
    await context.route('**/*',async route=>{
        if(new URL(route.request().url()).origin!==origin)return route.abort();
        const headers=await route.request().allHeaders();
        if(headers['x-forwarded-proto']==='https'&&headers.origin){
            // Chromium regenerates Origin after route header overrides. Relay
            // at the simulated proxy boundary so the backend sees the matching
            // public scheme; preserve redirects instead of following them.
            const response=await route.fetch({headers:{...headers,origin:origin.replace(/^http:/,'https:')},maxRedirects:0});
            return route.fulfill({response});
        }
        return route.fallback();
    });
}
module.exports={installSyntheticTLSProxy};
