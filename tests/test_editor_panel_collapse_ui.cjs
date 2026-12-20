'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20331';
const workspace=page=>page.locator('#v3-editor-panel');
const button=(page,panel)=>page.locator('#editor-'+panel+'-collapse');
const content=(page,panel)=>page.locator('#editor-'+panel+'-content');
async function ready(page){await page.evaluate(()=>scriptNekoTestDOM.ready());await expect(page.locator('#tgt-ta')).toBeVisible();}
async function createFixture(page){
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));
    expect(fixture.folder).toMatch(/^HookFixture/);return fixture.folder;
}
async function start(page){
    await page.setViewportSize({width:1440,height:900});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login');await ready(page);
    const folder=await createFixture(page);await page.goto(origin+'/editor/'+folder+'/');await ready(page);
    await chooseFile(page,'a.json');await page.evaluate(()=>I18N.setLang('en'));return {errors,folder};
}
async function collapsed(page,panel,value=true){
    await expect(button(page,panel)).toHaveAttribute('aria-expanded',String(!value));
    await expect(button(page,panel)).toHaveAttribute('aria-controls','editor-'+panel+'-content');
    if(value)await expect(content(page,panel)).toBeHidden();else await expect(content(page,panel)).toBeVisible();
    if(value)await expect(workspace(page)).toHaveClass(new RegExp('\\bsn-'+panel+'-collapsed\\b'));
    else await expect(workspace(page)).not.toHaveClass(new RegExp('\\bsn-'+panel+'-collapsed\\b'));
}
async function toggle(page,panel,value=true){await button(page,panel).click();await collapsed(page,panel,value);}
async function selectResource(page,name){
    await page.locator('#v2-tab-'+name).click();
    await expect(page.locator('#v2-tab-'+name)).toHaveAttribute('aria-selected','true');
}
async function glossary(page){
    const result=await page.evaluate(async()=>{
        const before=await scriptNekoTestHTTP.request('/glossary');
        return scriptNekoTestHTTP.request('/glossary','PUT',{revision:before.revision,terms:[
            {id:'travel',term:'Travel pass',translation:'Bilet podróżny',notes:'Keep this translation.'},
            {id:'station',term:'Station',translation:'Dworzec',notes:'Not a character name.'}
        ]});
    });expect(result.success).toBe(true);
    await page.evaluate(()=>ScriptNekoEditor.actions.refreshGlossary());
    await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');
    await selectResource(page,'glossary');await page.locator('#inline-glossary-search').fill('travel');
}
async function transition(page,name){await page.evaluate(name=>window.dispatchEvent(new PageTransitionEvent(name,{persisted:true})),name);}

test('panel collapse reclaims desktop space and preserves the translation, glossary query and selection',async({page})=>{
    const {errors}=await start(page);await glossary(page);
    const term=page.locator('#inline-glossary-list [data-inline-glossary-id="travel"]');await term.click();
    await page.locator('#tgt-ta').fill('Translation draft stays intact while panels are folded.');
    const beforeMain=await page.locator('.editor-main').boundingBox(),beforeCard=await page.locator('.sn-dialogue-card').boundingBox();
    await toggle(page,'files');
    const afterMain=await page.locator('.editor-main').boundingBox(),rail=await page.locator('#editor-files').boundingBox();
    expect(rail.width).toBeLessThanOrEqual(48);expect(rail.width).toBeGreaterThan(30);expect(afterMain.width-beforeMain.width).toBeGreaterThan(120);
    await toggle(page,'resources');
    await expect.poll(async()=>(await page.locator('.sn-dialogue-card').boundingBox()).height-beforeCard.height).toBeGreaterThan(80);
    const foldedHeight=(await page.locator('.v2-tab-panel').boundingBox()).height;
    expect(foldedHeight).toBeGreaterThanOrEqual(36);expect(foldedHeight).toBeLessThan(64);
    await expect(page.locator('#tgt-ta')).toHaveValue('Translation draft stays intact while panels are folded.');
    await toggle(page,'resources',false);await toggle(page,'files',false);
    await expect(page.locator('#inline-glossary-search')).toHaveValue('travel');await expect(term).toHaveAttribute('aria-pressed','true');
    await expect(page.locator('#v2-tab-glossary')).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#tgt-ta')).toHaveValue('Translation draft stays intact while panels are folded.');expect(errors).toEqual([]);
});

test('panel collapse restores each project preference after reload and keeps other projects independent',async({page})=>{
    const {errors,folder}=await start(page);await selectResource(page,'history');
    await toggle(page,'files');await toggle(page,'resources');await page.reload();await ready(page);
    await collapsed(page,'files');await collapsed(page,'resources');
    const other=await createFixture(page);await page.goto(origin+'/editor/'+other+'/');await ready(page);
    await collapsed(page,'files',false);await collapsed(page,'resources',false);
    await toggle(page,'resources');await page.goto(origin+'/editor/'+folder+'/');await ready(page);
    await collapsed(page,'files');await collapsed(page,'resources');await toggle(page,'resources',false);
    await expect(page.locator('#v2-tab-history')).toHaveAttribute('aria-selected','true');
    await page.goto(origin+'/editor/'+other+'/');await ready(page);await collapsed(page,'files',false);await collapsed(page,'resources');expect(errors).toEqual([]);
});

test('panel collapse survives dialogue navigation and focus and binds one toggle after repeated BFCache resumes',async({page})=>{
    const {errors}=await start(page);await glossary(page);await toggle(page,'files');await toggle(page,'resources');
    await page.evaluate(()=>{window.focusButtonIcon=document.querySelector('#btn-focus-mode > svg');window.focusButtonLabel=document.querySelector('#btn-focus-mode > .sn-focus-label');});
    await expect(page.locator('#btn-focus-mode > svg')).toHaveCount(1);
    await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('a1');await collapsed(page,'files');await collapsed(page,'resources');
    await page.locator('#btn-focus-mode').click();await expect(page.locator('body')).toHaveClass(/\bfocus-mode\b/);
    await expect(page.locator('#btn-focus-mode')).toHaveAttribute('aria-pressed','true');
    await expect(page.locator('#btn-focus-mode > .sn-focus-label')).toHaveText(await page.evaluate(()=>I18N.t('editor.exitFocus')));
    await page.evaluate(()=>I18N.setLang('pl'));
    await expect(page.locator('#btn-focus-mode > .sn-focus-label')).toHaveText(await page.evaluate(()=>I18N.t('editor.exitFocus')));
    await expect(page.locator('#btn-focus-mode')).toHaveAttribute('aria-label',await page.evaluate(()=>I18N.t('editor.exitFocus')));
    await expect(page.locator('#btn-focus-mode > svg')).toHaveCount(1);
    await collapsed(page,'resources');await button(page,'resources').click();await collapsed(page,'resources',false);
    await expect(page.locator('#inline-glossary-search')).toHaveValue('travel');
    await page.locator('#focus-exit-btn').click();await expect(page.locator('body')).not.toHaveClass(/\bfocus-mode\b/);
    await expect(page.locator('#btn-focus-mode')).toHaveAttribute('aria-pressed','false');
    await expect(page.locator('#btn-focus-mode > .sn-focus-label')).toHaveText(await page.evaluate(()=>I18N.t('editor.focusMode')));
    await collapsed(page,'files');await collapsed(page,'resources',false);
    for(let index=0;index<3;index++){await transition(page,'pagehide');await transition(page,'pageshow');}
    expect(await page.evaluate(()=>({icon:window.focusButtonIcon===document.querySelector('#btn-focus-mode > svg'),label:window.focusButtonLabel===document.querySelector('#btn-focus-mode > .sn-focus-label')}))).toEqual({icon:true,label:true});
    await toggle(page,'resources');await toggle(page,'resources',false);await toggle(page,'files',false);await toggle(page,'files');
    await page.locator('#btn-prev').click();await expect(page.locator('#meta-key')).toHaveText('a0');
    await expect(page.locator('#v2-tab-glossary')).toHaveAttribute('aria-selected','true');await expect(page.locator('#inline-glossary-search')).toHaveValue('travel');expect(errors).toEqual([]);
});

test('panel collapse leaves the mobile file drawer usable with a saved desktop collapse and folds mobile resources',async({page})=>{
    const {errors,folder}=await start(page);await toggle(page,'files');
    await page.setViewportSize({width:390,height:844});await page.reload();await ready(page);
    const drawer=page.locator('#mobile-files-toggle');await drawer.click();await expect(drawer).toHaveAttribute('aria-expanded','true');
    await expect(page.locator('#editor-file-search')).toBeVisible();await expect(page.locator('#file-list').getByRole('button',{name:'a.json',exact:true})).toBeVisible();
    await page.locator('#editor-files [data-mobile-close]').click();await expect(drawer).toHaveAttribute('aria-expanded','false');
    await chooseFile(page,"Bob's.json");await expect(page.locator('#src-ta')).toContainText('Beta first');
    await selectResource(page,'comments');await toggle(page,'resources');await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('b1');
    await collapsed(page,'resources');await toggle(page,'resources',false);await expect(page.locator('#v2-tab-comments')).toHaveAttribute('aria-selected','true');
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await page.setViewportSize({width:1440,height:900});await page.goto(origin+'/editor/'+folder+'/');await ready(page);await collapsed(page,'files');expect(errors).toEqual([]);
});

for(const theme of ['dark','light'])test('panel collapse controls fit desktop and mobile and support the keyboard in '+theme,async({page},info)=>{
    const {errors}=await start(page);await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    for(const [width,height] of [[1280,720],[390,844]]){
        await page.setViewportSize({width,height});
        await button(page,'resources').scrollIntoViewIfNeeded();await button(page,'resources').focus();await page.keyboard.press('Enter');await collapsed(page,'resources');
        await expect(button(page,'resources')).toBeFocused();
        const resources=await page.locator('.v2-tab-panel').boundingBox(),control=await button(page,'resources').boundingBox();
        const scale=width>1024?Math.min(height/941,width/1440):1;
        expect(resources.height).toBeGreaterThanOrEqual(36*scale);expect(resources.height).toBeLessThan(64*scale);
        expect(control.width).toBeGreaterThanOrEqual(28*scale);expect(control.height).toBeGreaterThanOrEqual(28*scale);
        expect(control.x).toBeGreaterThanOrEqual(0);expect(control.x+control.width).toBeLessThanOrEqual(width+1);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath('editor-folded-'+theme+'-'+width+'.png'),animations:'disabled'});
        await page.keyboard.press('Space');await collapsed(page,'resources',false);
        if(width>1000){
            await button(page,'files').focus();await page.keyboard.press('Enter');await collapsed(page,'files');await expect(button(page,'files')).toBeFocused();
            const rail=await page.locator('#editor-files').boundingBox(),fileButton=await button(page,'files').boundingBox();
            expect(fileButton.x).toBeGreaterThanOrEqual(rail.x);expect(fileButton.x+fileButton.width).toBeLessThanOrEqual(rail.x+rail.width+1);
            const icon=await button(page,'files').locator('svg').boundingBox();
            expect(icon.x).toBeGreaterThanOrEqual(fileButton.x);expect(icon.x+icon.width).toBeLessThanOrEqual(fileButton.x+fileButton.width);
            expect(icon.y).toBeGreaterThanOrEqual(fileButton.y);expect(icon.y+icon.height).toBeLessThanOrEqual(fileButton.y+fileButton.height);
            await page.screenshot({path:info.outputPath('editor-files-rail-'+theme+'-'+width+'.png'),animations:'disabled'});
            await page.keyboard.press('Space');await collapsed(page,'files',false);
        }
    }
    expect(errors).toEqual([]);
});
