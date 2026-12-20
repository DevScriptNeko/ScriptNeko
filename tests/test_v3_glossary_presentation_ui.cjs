'use strict';
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const fs=require('node:fs/promises');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20246';
const pattern='**/api/v1/projects/*/glossary';
const state=page=>api(page);
async function api(page,method='GET',json=null){
    const result=await page.evaluate(({method,json})=>{
        const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        return scriptNekoApi.result('/api/v1/projects/'+config.PROJECT_ID+'/glossary',{method,...(json?{json}:{})});
    },{method,json});
    expect(result.success).toBe(true);return result;
}
async function replace(page,terms){const snapshot=await state(page);return api(page,'PUT',{revision:snapshot.revision,terms});}
async function refresh(page){
    await projectTab(page,'editor');await projectTab(page,'glossary');
    await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');
}
async function start(page,{mobile=false}={}){
    await page.setViewportSize(mobile?{width:360,height:900}:{width:1440,height:1000});
    await page.context().route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.context().route(/\/(local-devices|local-overlay-windows|tunnel)(\/|$)/,route=>route.abort());
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.goto(origin+'/__fixture_login');await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    await page.evaluate(()=>I18N.setLang('en'));
    const baseline=await state(page);await replace(page,[]);await projectTab(page,'glossary');
    await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');await expect(page.locator('#gls-empty-state')).toBeVisible();
    expect(await page.locator('#gls-search').evaluate(input=>parseFloat(getComputedStyle(input).paddingLeft))).toBeGreaterThanOrEqual(42);
    expect(await page.locator('#glossary-modal').innerText()).not.toMatch(/(?:v3\.)?glossary\.[a-zA-Z]/);
    return {baseline,errors};
}
async function restore(page,baseline){await page.unroute(pattern);await replace(page,baseline.terms);}
const writes=page=>page.waitForResponse(response=>response.request().method()==='PUT'&&response.url().endsWith('/glossary'));
async function exportJSON(page){
    await page.locator('#gls-open-export-btn').click();await page.locator('#gls-export-format').selectOption('json');const downloading=page.waitForEvent('download');await page.locator('#gls-export-btn').click();
    const download=await downloading;expect(download.suggestedFilename()).toBe('glossary.json');return JSON.parse(await fs.readFile(await download.path(),'utf8'));
}

test('desktop glossary cards match both themes and the labelled form creates, edits and deletes literal multiline data',async({page},info)=>{
    const {baseline,errors}=await start(page);
    try{
        await expect(page.locator('#gls-workspace-title,.v3-glossary-heading')).toHaveCount(0);
        await expect(page.locator('.v3-glossary-workspace')).toHaveAttribute('aria-label','Glossary');
        await expect(page.locator('#gls-sort')).toHaveValue('newest');await expect(page.locator('#gls-list-count')).toHaveText('0 terms');
        await expect(page.locator('#gls-notes')).toHaveJSProperty('tagName','TEXTAREA');await expect(page.getByLabel('Term',{exact:true})).toHaveAttribute('id','gls-term');
        const list=await page.locator('.v3-glossary-list-card').boundingBox(),form=await page.locator('.v3-glossary-form-card').boundingBox();
        expect(form.x).toBeGreaterThan(list.x+list.width);expect(Math.abs(list.y-form.y)).toBeLessThan(1);expect(list.width).toBeGreaterThan(form.width);
        await expect(page.locator('#gls-empty-state > :is(svg,img,picture), #gls-empty-state a')).toHaveCount(0);
        await expect(page.locator('#gls-empty-title')).toBeInViewport();
        await expect(page.locator('#gls-empty-add-btn')).toBeInViewport();
        await expect(page.locator('#gls-empty-import-btn')).toBeInViewport();
        for(const theme of ['light','dark']){
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await page.screenshot({path:info.outputPath('glossary-empty-desktop-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
        await page.locator('#gls-empty-add-btn').click();await expect(page.locator('#gls-term')).toBeFocused();
        await page.locator('#gls-term').fill('Alpha <literal>');await page.locator('#gls-trans').fill('Target "quote"');
        const notes='Context <img src=x onerror=alert(1)>\nSecond line';await page.locator('#gls-notes').fill(notes);
        const added=writes(page);await page.locator('#gls-trans').press('Enter');expect((await added).status()).toBe(200);
        await expect(page.locator('#gls-term')).toHaveValue('');await expect(page.locator('#gls-empty-state')).toBeHidden();
        await expect(page.locator('.gls-term')).toHaveText('Alpha <literal>');await expect(page.locator('.gls-notes')).toHaveText(notes);await expect(page.locator('#glossary-list img,#glossary-list literal')).toHaveCount(0);
        const saved=await state(page);expect(saved.terms).toHaveLength(1);expect(saved.terms[0]).toMatchObject({term:'Alpha <literal>',translation:'Target "quote"',notes});
        await page.locator('[data-edit-id]').click();await expect(page.locator('#gls-form-hint')).toContainText('Editing a saved term');
        const editedNotes=notes+'\nEdited';await page.locator('#gls-notes').fill(editedNotes);const edited=writes(page);await page.locator('#gls-submit-btn').click();expect((await edited).status()).toBe(200);
        const changed=await state(page);expect(changed.terms).toEqual([{...saved.terms[0],notes:editedNotes}]);
        for(const theme of ['light','dark']){
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await page.screenshot({path:info.outputPath('glossary-populated-desktop-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
        await handleDialogs(page, dialog=>dialog.accept(), {once:true});const deleted=writes(page);await page.locator('[data-delete-id]').click();expect((await deleted).status()).toBe(200);
        await expect(page.locator('#gls-empty-state')).toBeVisible();await expect(page.locator('#gls-list-count')).toHaveText('0 terms');expect((await state(page)).terms).toEqual([]);expect(errors).toEqual([]);
    }finally{await restore(page,baseline);}
});

test('mobile glossary search, honest sorting and selection operate across pages and bulk delete only the selected canonical IDs',async({page},info)=>{
    const {baseline,errors}=await start(page,{mobile:true});
    const terms=[{id:'zzz-oldest',term:'Zebra',translation:'Oldest row',notes:'First saved'},
        {id:'middle-id',term:'Apple',translation:'Must survive',notes:'Keep this note'},
        ...Array.from({length:11},(_,i)=>({id:i===10?'aaa-latest':'match-'+i,term:'Match '+String(i).padStart(2,'0'),translation:'Target '+i,notes:'Note '+i}))];
    try{
        await replace(page,terms);await refresh(page);await expect(page.locator('.gls-term').first()).toHaveText('Match 10');
        await page.locator('#gls-sort').selectOption('az');await expect(page.locator('.gls-term').first()).toHaveText('Apple');
        await page.locator('#gls-sort').selectOption('za');await expect(page.locator('.gls-term').first()).toHaveText('Zebra');
        await page.locator('#gls-sort').selectOption('stored');await expect(page.locator('.gls-term').first()).toHaveText('Zebra');
        await page.locator('#gls-sort').selectOption('newest');await page.locator('#gls-search').fill('Match');
        await expect(page.locator('#gls-list-count')).toHaveText('11 of 13 terms');await expect(page.locator('.gls-item')).toHaveCount(10);
        const checkbox=page.locator('.gls-select').first();await checkbox.focus();await checkbox.press('Space');await expect(checkbox).toBeFocused();
        await expect(page.locator('#gls-select-all')).toHaveJSProperty('indeterminate',true);await expect(page.locator('#gls-bulk-delete-btn')).toContainText('(1)');
        await page.locator('#gls-select-all').check();await expect(page.locator('#gls-bulk-delete-btn')).toContainText('(11)');
        await page.locator('#glossary-pagination button').last().click();await expect(page.locator('.gls-term')).toHaveText('Match 00');await expect(page.locator('.gls-select')).toBeChecked();
        await page.locator('#gls-search').fill('Zebra');await expect(page.locator('#gls-select-all')).not.toBeChecked();await expect(page.locator('#gls-bulk-delete-btn')).toContainText('(11)');
        await page.locator('#gls-select-all').check();await expect(page.locator('#gls-bulk-delete-btn')).toContainText('(12)');
        await page.locator('#gls-search').fill('no matching literal <none>');await expect(page.locator('#gls-empty-title')).toHaveText('No matching terms');
        await page.locator('#gls-clear-search-btn').click();await expect(page.locator('#gls-search')).toHaveValue('');await expect(page.locator('#gls-search')).toBeFocused();
        await expect(page.locator('#gls-select-all')).toHaveJSProperty('indeterminate',true);
        for(const theme of ['light','dark']){
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await page.screenshot({path:info.outputPath('glossary-mobile-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
        await handleDialogs(page, dialog=>{expect(dialog.message()).toContain('12');return dialog.accept();}, {once:true});const deleted=writes(page);await page.locator('#gls-bulk-delete-btn').click();expect((await deleted).status()).toBe(200);
        expect((await state(page)).terms).toEqual([terms[1]]);await expect(page.locator('#gls-list-count')).toHaveText('1 terms');await expect(page.locator('#gls-bulk-delete-btn')).toBeDisabled();
        expect(errors).toEqual([]);
    }finally{await restore(page,baseline);}
});

test('a failed glossary read exposes a working keyboard retry without discarding the edited form or publishing an empty glossary',async({page})=>{
    const {baseline,errors}=await start(page);let failed=true,reads=0;
    try{
        await replace(page,[{id:'retained-row',term:'Known term',translation:'Saved',notes:'Original'}]);await refresh(page);
        await page.locator('[data-edit-id]').click();await page.locator('#gls-trans').fill('My retained draft');
        await page.route(pattern,route=>{if(route.request().method()==='GET'){reads++;if(failed)return route.fulfill({status:503,json:{success:false,error:'Synthetic unavailable glossary'}});}return route.fallback();});
        await refresh(page);await expect(page.locator('#gls-list-status')).toContainText('Could not load');await expect(page.locator('#gls-reload-btn')).toBeVisible();
        await expect(page.locator('.gls-trans')).toHaveText('Saved');await expect(page.locator('#gls-trans')).toHaveValue('My retained draft');
        const retry=page.locator('#gls-reload-btn');await retry.focus();const first=reads;await retry.press('Enter');await expect.poll(()=>reads).toBeGreaterThan(first);await expect(retry).toBeFocused();
        failed=false;await retry.press('Enter');await expect(retry).toBeHidden();await expect(page.locator('#gls-sort')).toBeFocused();
        await expect(page.locator('#gls-trans')).toHaveValue('My retained draft');const submitted=writes(page);await page.locator('#gls-submit-btn').click();expect((await submitted).status()).toBe(200);
        expect((await state(page)).terms[0].translation).toBe('My retained draft');expect(errors).toEqual([]);
    }finally{await restore(page,baseline);}
});

test('a confirmed form write settles a pending read indicator and its late snapshot cannot replace the saved term',async({page})=>{
    const {baseline,errors}=await start(page);let held=false,release;
    try{
        await replace(page,[{id:'held-read',term:'Known term',translation:'Before',notes:'Keep'}]);await refresh(page);
        await page.locator('[data-edit-id]').click();await page.locator('#gls-trans').fill('Confirmed own edit');
        await page.route(pattern,async route=>{
            if(route.request().method()!=='GET'||held)return route.fallback();
            const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);return route.fulfill({response});
        });
        await projectTab(page,'editor');await projectTab(page,'glossary');await expect.poll(()=>held).toBe(true);
        await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','true');
        const saved=writes(page);await page.locator('#gls-submit-btn').click();expect((await saved).status()).toBe(200);
        await expect(page.locator('.gls-trans')).toHaveText('Confirmed own edit');await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');
        await expect(page.locator('#gls-list-status')).toBeEmpty();await expect(page.locator('#gls-term')).toHaveValue('');
        const accepted=await state(page);expect(accepted.terms).toEqual([{id:'held-read',term:'Known term',translation:'Confirmed own edit',notes:'Keep'}]);
        const lateRead=page.waitForResponse(response=>response.request().method()==='GET'&&response.url().endsWith('/glossary'));
        release();await (await lateRead).finished();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('.gls-trans')).toHaveText('Confirmed own edit');await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');
        expect(await state(page)).toEqual(accepted);expect(errors).toEqual([]);
    }finally{release?.();await restore(page,baseline);}
});

test('empty-state import retains its exact recoverable payload across tabs and a lost ACK while JSON export preserves notes',async({page})=>{
    const {baseline,errors}=await start(page,{mobile:true}),bodies=[];let drop=true;
    const terms=[{term:'Imported <literal>',translation:'Pierwsze tłumaczenie',notes:'Context\nSecond line'},
        {term:'Another term',translation:'Quoted "target"',notes:'Notes stay in JSON'}];
    try{
        await page.route(pattern,async route=>{
            if(route.request().method()!=='PUT')return route.fallback();bodies.push(route.request().postDataJSON());const response=await route.fetch();
            if(drop){drop=false;expect(response.status()).toBe(200);return route.abort('failed');}return route.fulfill({response});
        });
        await page.locator('#gls-empty-import-btn').click();const chooser=page.waitForEvent('filechooser');await page.locator('#gls-import-btn').click();const filechooser=await chooser;
        await handleDialogs(page, dialog=>dialog.accept(), {once:true});await filechooser.setFiles({name:'glossary.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({format:'scriptneko-glossary',version:1,terms}))});
        await expect(page.locator('#gls-retry-save-btn')).toBeVisible();await expect(page.locator('#gls-submit-btn')).toBeDisabled();
        const committed=await state(page);expect(committed.terms.map(({term,translation,notes})=>({term,translation,notes}))).toEqual(terms);
        expect((await exportJSON(page)).terms).toEqual(bodies[0].terms);
        await refresh(page);await expect(page.locator('#gls-retry-save-btn')).toBeVisible();await expect(page.locator('#gls-import-btn')).toBeDisabled();
        expect((await exportJSON(page)).terms).toEqual(bodies[0].terms);
        const retried=writes(page);await page.locator('#gls-retry-save-btn').click();expect((await retried).status()).toBe(200);await expect(page.locator('#gls-retry-save-btn')).toBeHidden();
        expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);expect(await state(page)).toEqual(committed);await expect(page.locator('#glossary-list literal')).toHaveCount(0);
        await expect(page.locator('#gls-list-count')).toHaveText('2 terms');expect(errors).toEqual([]);
    }finally{await restore(page,baseline);}
});
