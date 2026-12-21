'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20247';
async function editor(page,width=1440) {
    await page.setViewportSize({width,height:900});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/editor/Fixture/');
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    await page.evaluate(()=>I18N.setLang('pl'));return errors;
}
async function request(page,path,method='GET',json) {
    return page.evaluate(({path,method,json})=>scriptNekoApi.request(path,{method,...(json?{json}:{})}),{path,method,json});
}
test('editor header keeps account tools while the sole task badge belongs to the sidebar',async({page})=>{
    const errors=await editor(page);
    await expect(page.locator('.v3-topbar [onclick*="openTasks"],.v3-topbar [onclick*="openGlossary"],.v3-topbar [onclick*="openSettingsModal"]')).toHaveCount(0);
    await expect(page.locator('#tasks-badge')).toHaveCount(1);
    await expect(page.locator('#v3-sidebar [data-v3-tab="tasks"] #tasks-badge')).toHaveCount(1);
    await expect(page.locator('.sidebar-hd #sync-btn,.sidebar-hd #import-review-btn')).toHaveCount(0);
    await page.locator('#user-avatar-btn').click();
    await expect(page.locator('#user-dropdown [data-account-open]')).toBeVisible();
    await page.locator('#user-avatar-btn').click();
    const id=await page.evaluate(()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent).PROJECT_ID);
    const base='/api/v1/projects/'+id+'/tasks';
    const created=await page.evaluate(base=>scriptNekoApi.request(base,{json:{command_version:2,title:'Sidebar badge '+Date.now(),body:'A real task for the layout check',assigned_to:null,operation_id:scriptNekoApi.operationId()}}),base);
    expect(created.success).toBe(true);
    try {
        const row=await request(page,base+'/'+created.task_id);
        await projectTab(page,'tasks');
        await expect(page.locator('#tasks-list-body').getByRole('button',{name:row.task.title,exact:true})).toBeVisible();
        const list=await request(page,base+'?limit=20&offset=0');
        await expect(page.locator('#tasks-badge')).toHaveText(String(list.counts.open_count));
        await expect(page.locator('#tasks-badge')).toBeVisible();
    }finally {
        const row=await request(page,base+'/'+created.task_id);
        await page.evaluate(({base,id,revision})=>scriptNekoApi.request(base+'/'+id,{method:'DELETE',json:{expected_revision:revision,operation_id:scriptNekoApi.operationId()}}),{base,id:created.task_id,revision:row.task.revision});
    }
    expect(errors).toEqual([]);
});
test('desktop notes expand from the right, persist through reload and retain centered maximize',async({page},info)=>{
    const errors=await editor(page);
    await expect(page.locator('#sticky-body')).toHaveAttribute('inert','');
    await page.locator('#sticky-tab').click();
    await expect(page.locator('#sticky-tab')).toHaveAttribute('aria-expanded','true');
    await expect(page.locator('#sticky-body')).not.toHaveAttribute('inert','');
    await page.locator('#sticky-ta').fill('Right notes <literal> #54.660');
    for(const theme of ['light','dark']) {
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await expect.poll(async()=>{
            const box=await page.locator('#sticky-notes-panel').boundingBox();return Math.abs(box.x+box.width-(1440-12));
        }).toBeLessThanOrEqual(1);
        const box=await page.locator('#sticky-notes-panel').boundingBox();
        expect(box.y).toBeGreaterThanOrEqual(12);expect(box.y+box.height).toBeLessThanOrEqual(900-12);
        await page.screenshot({path:info.outputPath('notes-right-'+theme+'.png'),animations:'disabled'});
    }
    await page.reload();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    await expect(page.locator('#sticky-ta')).toHaveValue('Right notes <literal> #54.660');
    await page.locator('#sticky-maximize-btn').click();
    await expect(page.locator('#sticky-notes-panel')).toHaveClass(/maximized/);
    const expanded=await page.locator('#sticky-notes-panel').boundingBox();
    expect(Math.abs(expanded.x+expanded.width/2-720)).toBeLessThanOrEqual(1);
    await page.keyboard.press('Escape');
    await expect(page.locator('#sticky-notes-panel')).not.toHaveClass(/maximized/);
    await page.locator('#sticky-inner [onclick="ScriptNekoEditor.actions.toggleStickyNotes()"] ').click();
    await expect(page.locator('#sticky-tab')).toHaveAttribute('aria-expanded','false');
    await expect(page.locator('#sticky-body')).toHaveAttribute('inert','');
    await expect(page.locator('#sticky-tab')).toBeFocused();
    expect(errors).toEqual([]);
});
test('mobile notes retain their full sheet and the file drawer omits project import tools',async({page},info)=>{
    const errors=await editor(page,360);
    await page.locator('#mobile-files-toggle').click();
    await expect(page.locator('#import-review-btn')).toBeHidden();
    await expect(page.locator('#sync-btn')).toBeHidden();
    await page.keyboard.press('Escape');
    await page.locator('#mobile-notes-toggle').click();
    await expect(page.locator('#sticky-ta')).toBeVisible();
    await page.locator('#sticky-ta').fill('Mobile right drawer note');
    await expect(page.locator('#sticky-tab')).toHaveAttribute('aria-expanded','true');
    for(const theme of ['light','dark']) {
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        const box=await page.locator('#sticky-notes-panel').boundingBox();
        expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(360);
        await page.screenshot({path:info.outputPath('notes-mobile-'+theme+'.png'),animations:'disabled'});
    }
    await page.keyboard.press('Escape');
    await expect(page.locator('#mobile-notes-toggle')).toBeFocused();
    await expect(page.locator('#sticky-body')).toHaveAttribute('inert','');
    await page.locator('#mobile-notes-toggle').click();
    await expect(page.locator('#sticky-ta')).toHaveValue('Mobile right drawer note');
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    expect(errors).toEqual([]);
});

test('scaling a focused translation keeps the field and selection in view on short screens',async({page})=>{
    const errors=await editor(page);
    await chooseFile(page,'dialogue.json');
    const field=page.locator('#tgt-ta');
    await expect(field).not.toHaveValue('');
    const original=await field.inputValue();
    await field.focus();
    await field.evaluate(input=>input.setSelectionRange(1,3));
    for(const [width,height] of [[960,412],[768,304],[640,232],[853,480],[1440,900]]){
        await page.setViewportSize({width,height});
        await expect(field).toBeInViewport({ratio:0.99});
        await expect(field).toBeFocused();
        await expect(field).toHaveValue(original);
        expect(await field.evaluate(node=>[node.selectionStart,node.selectionEnd])).toEqual([1,3]);
    }
    expect(errors).toEqual([]);
});

test('a short file drawer reveals the selected dialogue without stealing focus from other controls',async({page})=>{
    const errors=await editor(page,640);
    await page.setViewportSize({width:640,height:360});
    await chooseFile(page,'dialogue.json');
    const field=page.locator('#tgt-ta');
    await expect(field).toBeInViewport({ratio:0.99});
    const search=page.locator('#search-input');
    await search.click();
    await page.setViewportSize({width:640,height:300});
    await expect(search).toBeFocused();
    await expect(search).toBeInViewport();
    expect(errors).toEqual([]);
});
