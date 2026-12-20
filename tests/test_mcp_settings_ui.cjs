'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
for(const viewport of [{width:1280,height:800},{width:390,height:844}]) {
    test('MCP settings and personal connections are usable at '+viewport.width+'px',async({page})=>{
        await page.setViewportSize(viewport);
        await page.context().route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
        await page.goto(origin+'/__audit_login?user=1');
        await page.goto(origin+'/#tab=settings');
        await page.evaluate(()=>I18N.setLang('pl'));
        if(viewport.width<700)await page.locator('#global-settings-section').selectOption('mcp');
        else await page.locator('[data-global-settings-tab="mcp"]').click();
        await expect(page.locator('#settings-mcp')).toBeVisible();
        await expect(page.locator('#mcp-enabled')).toBeEnabled();
        await expect(page.locator('#mcp-connections-status')).toContainText('Brak aktywnych');
        await page.locator('#mcp-public-url').fill('https://mcp.example.test');
        await page.locator('#mcp-enabled').check();
        await page.locator('#mcp-settings-save').click();
        await expect(page.locator('#mcp-settings-status')).toContainText('zapisane');
        await expect(page.locator('#mcp-endpoint')).toHaveValue('https://mcp.example.test/mcp');
        await page.locator('#mcp-settings-reload').click();
        await expect(page.locator('#mcp-enabled')).toBeChecked();
        const rect=await page.locator('#mcp-settings-form').boundingBox();
        expect(rect.x).toBeGreaterThanOrEqual(0);
        expect(rect.x+rect.width).toBeLessThanOrEqual(viewport.width+1);
        await page.evaluate(()=>document.documentElement.dataset.theme='dark');
        await page.screenshot({path:'.artifacts/security-audit-2026-10-11/mcp-settings-'+viewport.width+'.png',fullPage:true});
        await page.locator('#mcp-enabled').uncheck();
        await page.locator('#mcp-settings-save').click();
        await expect(page.locator('#mcp-settings-status')).toContainText('zapisane');
        await expect(page.locator('#mcp-endpoint')).toHaveValue('');
        await page.route('**/api/v1/self/mcp-connections',route=>route.fulfill({json:{items:[
            {id:'a'.repeat(32),client_name:'Read fixture',project_ids:['1'.repeat(32)],scopes:['scriptneko:read']},
            {id:'b'.repeat(32),client_name:'Write fixture',project_ids:['1'.repeat(32)],scopes:['scriptneko:read','scriptneko:write']}
        ]}}));
        await page.locator('#mcp-settings-reload').click();
        await expect(page.locator('#mcp-connections')).toContainText('Tylko odczyt');
        await expect(page.locator('#mcp-connections')).toContainText('Odczyt i edycja');
    });
    test('MCP edit consent is explicit and fits '+viewport.width+'px',async({page})=>{
        await page.setViewportSize(viewport);
        await page.context().route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
        await page.goto(origin+'/__audit_login?user=1');
        await page.goto(origin+'/__audit_mcp_consent_preview');
        await page.evaluate(()=>I18N.setLang('pl'));
        const write=page.locator('input[name="allow_write"]');
        await expect(write).toBeVisible();
        await expect(write).not.toBeChecked();
        await write.check();
        await expect(write).toBeChecked();
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
        await expect(write).not.toBeChecked();
        const rect=await page.locator('.mcp-consent').boundingBox();
        expect(rect.x).toBeGreaterThanOrEqual(0);
        expect(rect.x+rect.width).toBeLessThanOrEqual(viewport.width+1);
        await page.evaluate(()=>document.documentElement.dataset.theme='dark');
        await page.screenshot({path:'.artifacts/mcp-write-consent-'+viewport.width+'.png',fullPage:true});
    });
}
