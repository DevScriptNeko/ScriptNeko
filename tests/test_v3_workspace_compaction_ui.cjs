'use strict';
const {test,expect,leaveWorkspace,projectTab}=require('./editor_ui_public.cjs');
test.afterEach(leaveWorkspace);
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20237';

async function start(page,width=1440,height=900) {
    await page.setViewportSize({width,height});
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.goto(origin+'/__fixture_login');
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    await page.evaluate(()=>I18N.setLang('en'));
    return errors;
}

test('source import tools leave the editor toolbar and Hook is a native rectangular button',async({page})=>{
    const errors=await start(page);
    await expect(page.locator('.sidebar-hd #sync-btn,.sidebar-hd #import-review-btn')).toHaveCount(0);
    const hook=page.locator('#hook-toolbar-badge');
    await expect(hook).toHaveJSProperty('tagName','BUTTON');
    const geometry=await hook.evaluate(node=>({radius:parseFloat(getComputedStyle(node).borderRadius),height:node.getBoundingClientRect().height}));
    expect(geometry.radius).toBeLessThan(geometry.height/2);
    await hook.press('Enter');await expect(page.locator('#hook-settings-modal')).toBeVisible();
    await page.keyboard.press('Escape');
    await projectTab(page,'settings');await page.locator('#project-settings-tab-tools').click();
    await expect(page.locator('#project-import-tools #sync-btn')).toBeVisible();
    await expect(page.locator('#project-import-tools #import-review-btn')).toHaveAccessibleName('Review import');
    await expect(page.locator('#import-review-btn [data-i18n]')).toHaveText('Review import');
    await expect(page.locator('#import-review-btn')).not.toHaveText(/^i$/);
    expect(errors).toEqual([]);
});

test('glossary fits desktop heights without form scrolling while its actual term list scrolls independently',async({page},info)=>{
    const errors=await start(page);
    const id=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
    const path='/api/v1/projects/'+id+'/glossary';
    const baseline=await page.evaluate(path=>scriptNekoApi.request(path),path);
    try {
        const terms=Array.from({length:25},(_,i)=>({id:'compact-'+i,term:'Term '+i,translation:'Translation '+i,notes:'Line 1\nLine 2'}));
        await page.evaluate(({path,terms,revision})=>scriptNekoApi.request(path,{method:'PUT',json:{terms,revision}}),{path,terms,revision:baseline.revision});
        await projectTab(page,'glossary');await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');
        await expect(page.locator('.v3-glossary-heading')).toHaveCount(0);
        await expect(page.locator('.gls-term').first()).toHaveText('Term 24');
        await expect(page.locator('.gls-notes').first()).toHaveText('Line 1\nLine 2');
        let listNeededScrolling=false;
        for(const size of [{width:1440,height:900},{width:1100,height:700},{width:1440,height:600}]) {
            await page.setViewportSize(size);
            for(const theme of ['light','dark']) {
                await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
                const bounds=await page.evaluate(()=>{
                    const list=document.getElementById('glossary-list'),form=document.querySelector('.v3-glossary-form-card');
                    return {bottom:document.getElementById('glossary-modal').getBoundingClientRect().bottom,
                        width:document.documentElement.scrollWidth,documentHeight:document.documentElement.scrollHeight,
                        listScroll:list.scrollHeight,listHeight:list.clientHeight,listBottom:list.getBoundingClientRect().bottom,listOverflow:getComputedStyle(list).overflowY,
                        formBottom:form.getBoundingClientRect().bottom,formScroll:form.scrollHeight,formHeight:form.clientHeight};
                });
                expect(bounds.bottom).toBeLessThanOrEqual(size.height);
                expect(bounds.formBottom).toBeLessThanOrEqual(size.height);
                expect(bounds.documentHeight).toBeLessThanOrEqual(size.height+1);
                expect(bounds.width).toBeLessThanOrEqual(size.width+1);
                expect(bounds.listBottom).toBeLessThanOrEqual(size.height+1);
                expect(['auto','scroll']).toContain(bounds.listOverflow);expect(bounds.listHeight).toBeGreaterThan(40);
                // Compact terms can fit the large viewport. Short screens must
                // still exercise the actual independent scroll container.
                expect(bounds.listScroll).toBeGreaterThanOrEqual(bounds.listHeight);
                listNeededScrolling ||= bounds.listScroll>bounds.listHeight;
                expect(bounds.formScroll,JSON.stringify({size,theme,bounds})).toBeLessThanOrEqual(bounds.formHeight+1);
                await page.locator('#gls-notes').fill('A form draft stays usable at this height.');
                await expect(page.locator('#gls-submit-btn')).toBeVisible();
                await info.attach('compact-glossary-'+size.width+'x'+size.height+'-'+theme+'.json',{body:JSON.stringify(bounds,null,2),contentType:'application/json'});
                await page.screenshot({path:info.outputPath('compact-glossary-'+size.width+'x'+size.height+'-'+theme+'.png'),animations:'disabled'});
            }
        }
        expect(listNeededScrolling,'A short desktop viewport must scroll the actual term list').toBe(true);
        expect(errors).toEqual([]);
    } finally {
        const current=await page.evaluate(path=>scriptNekoApi.request(path),path);
        await page.evaluate(({path,terms,revision})=>scriptNekoApi.request(path,{method:'PUT',json:{terms,revision}}),{path,terms:baseline.terms,revision:current.revision});
    }
});

test('translator keeps its stable project action beside the desktop filter and below the mobile filter',async({page},info)=>{
    const errors=await start(page);await projectTab(page,'translator');
    await expect(page.locator('#v3-translator-summary,[data-translator-metric]')).toHaveCount(0);
    await expect(page.locator('.v3-translator .v3-panel-heading,#v3-translator-provider,#v3-translator-settings')).toHaveCount(0);
    const action=page.locator('.v3-translator-toolbar > .v3-translator-project-controls #v3-translator-primary');
    await expect(action).toBeVisible();
    for(const width of [1440,768,721,720,360,320]) {
        await page.setViewportSize({width,height:900});
        for(const theme of ['light','dark']) {
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            for(const language of ['en','pl']) {
                await page.evaluate(language=>I18N.setLang(language),language);
                const geometry=await page.evaluate(()=>{
                    const rect=id=>document.getElementById(id).getBoundingClientRect().toJSON();
                    return {filter:rect('v3-translator-filter'),start:rect('v3-translator-primary'),
                        toolbar:document.querySelector('.v3-translator-toolbar').getBoundingClientRect().toJSON(),
                        width:document.documentElement.scrollWidth,compact:matchMedia('(max-width: 720px)').matches};
                });
                const detail=JSON.stringify({width,theme,language,geometry});
                // A non-overlay scrollbar can put a 721px window below the CSS breakpoint.
                if(width<=720 || (width===721 && geometry.compact)) {
                    expect(geometry.start.top,detail).toBeGreaterThan(geometry.filter.bottom);
                    for(const control of [geometry.filter,geometry.start]) {
                        expect(Math.abs(control.left-geometry.toolbar.left),detail).toBeLessThanOrEqual(1);
                        expect(Math.abs(control.right-geometry.toolbar.right),detail).toBeLessThanOrEqual(1);
                        expect(control.height,detail).toBeGreaterThanOrEqual(width<=650?44:36);
                    }
                } else {
                    expect(geometry.start.left,detail).toBeGreaterThanOrEqual(geometry.filter.right);
                    expect(Math.abs(geometry.start.bottom-geometry.filter.bottom),detail).toBeLessThanOrEqual(1);
                }
                expect(geometry.start.top,detail).toBeGreaterThanOrEqual(geometry.toolbar.top);
                expect(geometry.start.right,detail).toBeLessThanOrEqual(geometry.toolbar.right+1);
                expect(geometry.start.height,detail).toBeGreaterThanOrEqual(width<=1024?44:38);
                expect(geometry.width).toBeLessThanOrEqual(width+1);
                await info.attach('compact-translator-'+width+'-'+theme+'-'+language+'.json',{body:JSON.stringify(geometry,null,2),contentType:'application/json'});
                await page.screenshot({path:info.outputPath('compact-translator-'+width+'-'+theme+'-'+language+'.png'),fullPage:true,animations:'disabled'});
            }
        }
    }
    // Refreshing the file catalogue preserves the control and its listeners.
    await page.evaluate(()=>{window.__translatorPrimary=document.getElementById('v3-translator-primary');});
    await page.locator('#v3-translator-refresh').click();
    await expect(page.locator('#v3-translator-files')).toHaveAttribute('aria-busy','false');
    expect(await page.evaluate(()=>window.__translatorPrimary===document.getElementById('v3-translator-primary'))).toBe(true);
    expect(errors).toEqual([]);
});

test('dialogue toolbar gives hook and navigation the same height in desktop and mobile themes',async({page},info)=>{
    const errors=await start(page);await projectTab(page,'editor');
    for(const width of [1440,390]) {
        await page.setViewportSize({width,height:900});
        if(width===390) {
            await page.locator('#mobile-options-toggle').click();
            await expect(page.locator('#editor-options-dialog')).toBeVisible();
            await page.locator('#editor-options-dialog [data-editor-options-close]').click();
            await expect(page.locator('#editor-options-dialog')).not.toBeVisible();
        }
        for(const theme of ['light','dark']) {
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await expect(page.locator('#hook-toolbar-badge')).toBeVisible();
            // Navigation is in the search toolbar; Luna/Overlay/Focus are in
            // the dialogue footer. Compare peers inside their actual toolbar.
            const groups=await page.evaluate(()=>[
                {parent:'.editor-toolbar',ids:['btn-prev','btn-next']},
                {parent:'.sn-dialogue-footer',ids:['hook-toolbar-badge','overlay-quick-btn','btn-focus-mode']}
            ].map(group=>({...group,controls:group.ids.map(id=>{
                const control=document.getElementById(id),rect=control.getBoundingClientRect();
                return {id,height:rect.height,left:rect.left,right:rect.right,radius:getComputedStyle(control).borderRadius,inside:!!control.closest(group.parent)};
            })})));
            for(const group of groups) {
                const detail=JSON.stringify({width,theme,group});
                expect(group.controls.every(control=>control.inside),detail).toBe(true);
                expect(Math.max(...group.controls.map(control=>control.height))-Math.min(...group.controls.map(control=>control.height)),detail).toBeLessThanOrEqual(1);
                expect(group.controls.every(control=>control.height>=(width<1024?44:32)),detail).toBe(true);
                expect(group.controls.every(control=>control.left>=0&&control.right<=width+1),detail).toBe(true);
                await page.locator(group.parent).screenshot({path:info.outputPath((group.parent==='.editor-toolbar'?'navigation':'tools')+'-'+width+'-'+theme+'.png'),animations:'disabled'});
            }
            const hook=groups[1].controls[0];expect(parseFloat(hook.radius)).toBeLessThan(hook.height/2);
            await info.attach('toolbar-groups-'+width+'-'+theme+'.json',{body:JSON.stringify(groups,null,2),contentType:'application/json'});
        }
    }
    expect(errors).toEqual([]);
});
