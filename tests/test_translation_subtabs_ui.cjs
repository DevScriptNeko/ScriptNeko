'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {openGlobalSettings,translationSection}=require('./settings_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20328';

test('Translation visibly distinguishes the selected inner tab in both themes and at desktop/mobile widths',async({page},info)=>{
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/');await openGlobalSettings(page);
    for(const width of [1440,390,320])for(const theme of ['light','dark']){
        await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        for(const name of ['defaults','providers','presets']){
            await translationSection(page,name);
            const selected=page.locator('#settings-translation [data-global-translation-tab="'+name+'"]');
            await selected.hover();
            // Both the old and new selection transition their background on hover.
            // At the midpoint WebKit can paint the two tabs the same colour.
            const tabs=await page.locator('#settings-translation [data-global-translation-tab]').evaluateAll(async nodes=>{
                const transitions=nodes.flatMap(node=>node.getAnimations())
                    .filter(animation=>animation.transitionProperty==='background-color');
                await Promise.allSettled(transitions.map(animation=>animation.finished));
                return nodes.map(node=>({
                    name:node.dataset.globalTranslationTab,selected:node.getAttribute('aria-selected')==='true',
                    background:getComputedStyle(node).backgroundColor,color:getComputedStyle(node).color,
                }));
            });
            const active=tabs.find(node=>node.selected);expect(tabs.filter(node=>node.selected)).toHaveLength(1);
            expect(active.name).toBe(name);
            expect(active.color).toBe('rgb(255, 255, 255)');
            for(const other of tabs.filter(node=>!node.selected))expect(active.background).not.toBe(other.background);
        }
        await page.screenshot({path:info.outputPath('translation-active-'+theme+'-'+width+'.png'),animations:'disabled'});
    }
});
