'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN,url='https://mcp-fixture.trycloudflare.com';
async function setup(page,{width=1280,enabled=true,theme='dark',language='pl'}={}) {
    await page.setViewportSize({width,height:900});
    await page.context().route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    const mock={enabled,status:'stopped',url:null,starts:0,statuses:0,commands:[]};
    await page.route('**/api/v1/settings/plugins',async route=>{
        const response=await route.fetch(),value=await response.json();
        const plugin=value.plugins.find(plugin=>plugin.id==='cloudflare_quick_tunnel');plugin.enabled=mock.enabled;plugin.error=null;
        await route.fulfill({response,json:value});
    });
    await page.route('**/api/v1/plugins/cloudflare_quick_tunnel/actions/*',async route=>{
        const action=route.request().url().split('/').at(-1);
        if(!mock.enabled)return route.fulfill({status:404,json:{success:false,error:'Plugin disabled'}});
        if(action==='start'){mock.starts++;mock.status='running';mock.url=url;}
        else if(action==='status')mock.statuses++;
        else throw Error('MCP must not send a stop or another tunnel action');
        return route.fulfill({json:{success:true,result:{status:mock.status,url:mock.url,error:null}}});
    });
    page.on('request',request=>{if(request.url().endsWith('/api/v1/settings/global')&&request.method()==='PATCH')mock.commands.push(request.postDataJSON());});
    await page.goto(origin+'/__audit_login?user=1');await page.goto(origin+'/#tab=settings');
    await page.evaluate(({language,theme})=>{I18N.setLang(language);document.documentElement.dataset.theme=theme;},{language,theme});
    if(width<700)await page.locator('#global-settings-section').selectOption('mcp');else await page.locator('[data-global-settings-tab="mcp"]').click();
    await expect(page.locator('#mcp-settings-save')).toBeEnabled();
    if(enabled){await expect(page.locator('#mcp-tunnel')).toBeVisible();await expect(page.locator('#mcp-tunnel-generate')).toBeEnabled();}
    return mock;
}
for(const width of [1280,390])test('Cloudflare generator fills only the origin and preserves explicit MCP save at '+width+'px',async({page})=>{
    const mock=await setup(page,{width,theme:width===390?'light':'dark'});
    await page.locator('#mcp-enabled').uncheck();
    const initial=await page.locator('#mcp-public-url').inputValue();
    await page.locator('#mcp-tunnel-generate').click();await expect(page.locator('#mcp-tunnel-origin')).toHaveValue(url);
    await expect(page.locator('#mcp-public-url')).toHaveValue(initial);expect(mock.commands).toEqual([]);expect(mock.starts).toBe(1);
    await page.locator('#mcp-tunnel-use').click();await expect(page.locator('#mcp-public-url')).toHaveValue(url);
    await expect(page.locator('#mcp-enabled')).not.toBeChecked();expect(mock.commands).toEqual([]);
    await expect(page.locator('#mcp-tunnel-status')).toContainText('Zapisz ustawienia MCP');
    await page.locator('#mcp-settings-save').click();await expect(page.locator('#mcp-settings-status')).toContainText('zapisane');
    expect(mock.commands).toHaveLength(1);expect(mock.commands[0].values.MCP.public_url).toBe(url);expect(mock.commands[0].values.MCP.enabled).toBe(false);
    await expect(page.locator('#mcp-endpoint')).toHaveValue('');
    const box=await page.locator('#mcp-tunnel').boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width+1);
    await page.screenshot({path:'.artifacts/mcp-tunnel-'+width+'.png',fullPage:true});
});
test('an inactive Quick Tunnel is hidden even though Turnstile remains available',async({page})=>{
    const mock=await setup(page,{enabled:false});await expect(page.locator('#mcp-tunnel')).toBeHidden();expect(mock.starts).toBe(0);expect(mock.statuses).toBe(0);
});
test('plugin disabled after generation cannot populate the MCP origin',async({page})=>{
    const mock=await setup(page);await page.locator('#mcp-tunnel-generate').click();await expect(page.locator('#mcp-tunnel-origin')).toHaveValue(url);
    const initial=await page.locator('#mcp-public-url').inputValue();mock.enabled=false;
    await page.locator('#mcp-tunnel-use').click();await expect(page.locator('#mcp-tunnel')).toBeHidden();await expect(page.locator('#mcp-public-url')).toHaveValue(initial);expect(mock.commands).toEqual([]);
});
test('unconfirmed start only offers reconciliation and never automatically starts again',async({page})=>{
    const mock=await setup(page);
    await page.route('**/api/v1/plugins/cloudflare_quick_tunnel/actions/start',route=>{mock.starts++;mock.status='running';mock.url=url;return route.fulfill({status:503,json:{success:false,error:'Fixture response lost'}});});
    await page.locator('#mcp-tunnel-generate').click();await expect(page.locator('#mcp-tunnel-status')).toContainText('niepotwierdzony');
    await expect(page.locator('#mcp-tunnel-use')).toBeDisabled();expect(mock.starts).toBe(1);
    await page.locator('#mcp-tunnel-refresh').click();await expect(page.locator('#mcp-tunnel-origin')).toHaveValue(url);expect(mock.starts).toBe(1);expect(mock.commands).toEqual([]);
});
test('unknown settings receipt retains the exact pending command and blocks tunnel actions',async({page})=>{
    const mock=await setup(page);await page.locator('#mcp-tunnel-generate').click();await expect(page.locator('#mcp-tunnel-origin')).toHaveValue(url);
    await page.locator('#mcp-tunnel-use').click();await expect(page.locator('#mcp-public-url')).toHaveValue(url);
    let saves=0;await page.route('**/api/v1/settings/global',async route=>{
        if(route.request().method()!=='PATCH'||++saves>1)return route.fallback();
        const read=await page.request.get(origin+'/api/v1/settings/global'),snapshot=await read.json(),command=route.request().postDataJSON();
        return route.fulfill({json:{...snapshot,values:{...snapshot.values,...command.values},operation_id:'wrong-operation-identity',replayed:false}});
    });
    await page.locator('#mcp-settings-save').click();await expect(page.locator('#mcp-settings-status')).toContainText('niepotwierdzony');
    await expect(page.locator('#mcp-tunnel-generate')).toBeDisabled();await expect(page.locator('#mcp-tunnel-use')).toBeDisabled();await expect(page.locator('#mcp-public-url')).toBeDisabled();
    await page.locator('#mcp-settings-save').click();await expect(page.locator('#mcp-settings-status')).toContainText('zapisane');
    expect(mock.commands).toHaveLength(2);expect(mock.commands[1]).toEqual(mock.commands[0]);expect(mock.starts).toBe(1);
});
test('existing host tunnel is reused and MCP URL becomes origin plus /mcp after saving',async({page})=>{
    const mock=await setup(page,{language:'en'});mock.status='running';mock.url=url;
    await page.locator('#mcp-tunnel-generate').click();await expect(page.locator('#mcp-tunnel-origin')).toHaveValue(url);expect(mock.starts).toBe(0);
    await page.locator('#mcp-tunnel-use').click();await expect(page.locator('#mcp-public-url')).toHaveValue(url);await page.locator('#mcp-enabled').check();
    await page.locator('#mcp-settings-save').click();await expect(page.locator('#mcp-endpoint')).toHaveValue(url+'/mcp');
    await page.locator('#mcp-enabled').uncheck();await page.locator('#mcp-settings-save').click();await expect(page.locator('#mcp-endpoint')).toHaveValue('');
});
