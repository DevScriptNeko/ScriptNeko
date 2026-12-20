'use strict';
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20313';
async function local(page){
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    return errors;
}
const fits=page=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1);
test('approved authentication stays readable in both themes on desktop and narrow phones',async({page},info)=>{
    const errors=await local(page);
    for(const width of [1440,390,320]) for(const theme of ['light','dark']){
        await page.setViewportSize({width,height:900});
        await page.addInitScript(theme=>localStorage.setItem('gtr_theme',theme),theme);
        await page.goto(origin+'/login?next='+encodeURIComponent('/#tab=settings'));await expect(page.locator('#login-username')).toBeVisible();
        await expect(page.locator('html')).toHaveAttribute('data-theme',theme);
        await expect(page.locator('form[data-session-command=login]')).toHaveAttribute('action','/api/v1/session/login');
        await expect(page.locator('[name=next]')).toHaveValue('/#tab=settings');
        await expect(page.locator('[data-ui-language-select]')).toBeVisible();
        expect(await fits(page)).toBe(true);
        expect(await page.locator('html').evaluate(node=>getComputedStyle(node).getPropertyValue('--primary').trim())).not.toBe('');
        expect(await page.locator('.btn-login').evaluate(node=>getComputedStyle(node).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)');
        expect(await page.locator('#login-username').evaluate(node=>getComputedStyle(node).borderTopStyle)).toBe('solid');
        const fields=await page.locator('.sn-auth-form input:not([type=hidden]),.sn-auth-language select').evaluateAll(nodes=>nodes.map(node=>({width:node.getBoundingClientRect().width,size:parseFloat(getComputedStyle(node).fontSize)})));
        expect(fields.every(field=>field.width>0&&(width>760||field.size>=16))).toBe(true);
        await page.screenshot({path:info.outputPath('login-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
    }
    await page.locator('#login-username').fill('Unknown fixture account');await page.locator('#login-password').fill('intentionally invalid');
    await page.locator('.btn-login').click();await expect(page.locator('form [role=alert]')).not.toBeEmpty();
    await expect(page.locator('#login-password')).toHaveValue('');expect(await fits(page)).toBe(true);expect(errors).toEqual([]);
});
test('manual and AI wizard paths keep provider and prompt steps readable across desktop and narrow layouts',async({page},info)=>{
    test.setTimeout(120000);
    const errors=await local(page),writes=[],scans=[];
    await page.request.get(origin+'/__fixture_login',{maxRedirects:0});await page.goto(origin+'/');
    await handleDialogs(page,dialog=>dialog.accept());
    await page.route('**/api/v1/**',route=>{
        const request=route.request(),method=request.method();
        // Each visit to Files may discover installed games. Only this empty
        // metadata query is exempt. edit_preview supplies an isolated library.
        if(method==='POST' && request.url()===origin+'/api/v1/local-game-library/scan'
            && request.headers()['content-type']==='application/json' && request.postData()==='{}'){
            // Leaving Files can cancel its browser read. Check the real server
            // response even when the picker has already closed.
            const scan=route.fetch({maxRedirects:0}).then(async response=>{
                expect(response.status()).toBe(200);
                expect((await response.json()).success).toBe(true);
                await route.fulfill({response});
            });
            scans.push(scan);
            return scan;
        }
        if(!['GET','HEAD'].includes(method))writes.push([method,request.url()]);
        return route.fallback();
    });
    await page.locator('.btn-new-project').click();await expect(page.locator('#np-mode-manual')).toBeChecked();
    await page.locator('#np-name').fill('Wizard layout preview');
    const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
    await enterWizardFiles(page);
    await page.locator('#np-import-files').setInputFiles({name:'layout.zip',mimeType:'application/zip',buffer:zip});
    await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-2')).toBeVisible();
    await page.locator('#np-template input[value="fixture"]').check();
    await expect(page.locator('#np-optional-context,#np-chars-table,#np-glossary-table,#np-story-context')).toHaveCount(0);
    await page.locator('#np-btn-back').click();
    await page.locator('#np-btn-back').click();
    async function contained(mode,step,width,theme){
        await expect(page.locator('#np-step-'+step)).toBeVisible();
        await expect(page.locator('#np-step-indicator-'+step)).toHaveAttribute('aria-current','step');
        await expect.poll(()=>page.locator('.sn-project-wizard-progress').evaluate(progress=>{
            const rail=progress.getBoundingClientRect(),active=progress.querySelector('[aria-current="step"]').getBoundingClientRect();
            return active.left>=rail.left-1 && active.right<=rail.right+1;
        })).toBe(true);
        expect(await fits(page)).toBe(true);
        if(step===2)expect(await page.locator('#np-template').evaluate(node=>node.getBoundingClientRect().height)).toBeGreaterThanOrEqual(48);
        if(step===6)expect(await page.locator('#np-prompt').evaluate(node=>node.getBoundingClientRect().height)).toBeGreaterThanOrEqual(100);
        const outside=await page.locator('#new-project-wizard').evaluate(overlay=>[...overlay.querySelectorAll('input:not([type=hidden]):not([type=file]),select,textarea,button')].filter(node=>node.getClientRects().length).filter(node=>{const r=node.getBoundingClientRect();return r.left<-.5||r.right>innerWidth+.5;}).map(node=>node.id||node.className));
        expect(outside).toEqual([]);
        await page.screenshot({path:info.outputPath('wizard-'+mode+'-'+step+'-'+width+'-'+theme+'.png'),animations:'disabled'});
    }
    for(const width of [1440,390,320])for(const theme of ['light','dark'])for(const mode of ['manual','ai']){
        await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await page.locator('#np-mode-'+mode).check();
        await expect(page.locator('#new-project-wizard .wizard-progress [role=listitem]:visible')).toHaveCount(mode==='manual'?5:8);
        await contained(mode,1,width,theme);
        await page.locator('#np-btn-next').click();await contained(mode,10,width,theme);
        await page.locator('#np-btn-next').click();await contained(mode,2,width,theme);
        await page.locator('#np-btn-next').click();
        if(mode==='ai'){
            await contained(mode,6,width,theme);await page.locator('#np-prompt').fill('Unsent AI <literal> instructions');await page.locator('#np-btn-next').click();
            await contained(mode,3,width,theme);await expect(page.locator('#np-prompt')).toBeHidden();await page.locator('#np-btn-next').click();
            await contained(mode,7,width,theme);await page.locator('#np-btn-next').click();
        }else await expect(page.locator('#np-engine')).toBeHidden();
        await contained(mode,8,width,theme);await page.locator('#np-btn-next').click();
        await contained(mode,4,width,theme);await expect(page.locator('#np-access-private')).toBeChecked();
        for(let back=0;back<(mode==='ai'?7:4);back++)await page.locator('#np-btn-back').click();
    }
    await enterWizardFiles(page);
    await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-2')).toBeVisible();
    await page.keyboard.press('Escape');await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
    const draft=await page.evaluate(()=>createWizardDraftStore().read());
    expect(draft.characters).toEqual([]);expect(draft.glossary).toEqual([]);
    await Promise.all(scans);
    expect(writes).toEqual([['POST',origin+'/api/v1/projects/imports']]);expect(errors).toEqual([]);
});
test('mobile project status and layout controls share the same canonical presentation',async({page,browser},info)=>{
    const errors=await local(page);await page.setViewportSize({width:320,height:844});
    await page.request.get(origin+'/__fixture_login',{maxRedirects:0});await page.goto(origin+'/');
    await expect(page.locator('.project-section[data-folder=Fixture]')).toBeVisible();
    await handleDialogs(page,dialog=>dialog.accept());
    const suffix=randomUUID().replaceAll('-',''),draftName='Controls draft '+suffix;
    let owned,member,draftCreated=false;
    const count=async kind=>Number(await page.locator('[data-project-filter-count="'+kind+'"]').textContent());
    async function selectFilter(value){
        await page.locator('[data-project-status-select]').selectOption(value);
        await expect(page.locator('[data-project-status-select]')).toHaveValue(value);
        expect(await page.locator('[data-project-filter]').evaluateAll((nodes,value)=>nodes.every(node=>
            node.getAttribute('aria-pressed')===String(node.dataset.projectFilter===value)),value)).toBe(true);
        const projection=await page.evaluate(kind=>({
            count:Number(document.querySelector('[data-project-filter-count="'+kind+'"]').textContent),
            visible:[...document.querySelectorAll('#projects-container .project-section')].filter(node=>node.getClientRects().length>0).length
        }),value);
        expect(projection.visible).toBe(projection.count);
    }
    try{
        await page.evaluate(()=>fetchStatusSnapshot());
        const before={all:await count('all'),tasks:await count('tasks'),drafts:await count('drafts')};
        owned=await page.evaluate(({folder,name})=>scriptNekoApi.request('/api/v1/projects',{
            method:'POST',json:{folder,name,templates:['fixture']}}),
        {folder:'DashboardControls-'+suffix,name:'Controls '+suffix});
        await page.evaluate(()=>fetchStatusSnapshot());
        const card=page.locator('.project-section[data-project-id="'+owned.id+'"]');
        await expect(card).toBeVisible();await expect(card).toHaveAttribute('data-project-open-tasks','0');
        await selectFilter('tasks');await expect(card).toBeHidden();
        await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id+'/tasks',{
            method:'POST',json:{command_version:2,title:'Owned controls task',operation_id:scriptNekoApi.operationId()}}),owned.id);
        await page.evaluate(()=>fetchStatusSnapshot());
        await expect(card).toBeVisible();expect(await count('tasks')).toBe(before.tasks+1);
        await expect(card).toHaveAttribute('data-project-open-tasks','1');

        await page.locator('.btn-new-project').click();await page.locator('#np-name').fill(draftName);
        await page.keyboard.press('Escape');await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
        await expect.poll(()=>page.evaluate(()=>createWizardDraftStore().read()?.name)).toBe(draftName);
        draftCreated=true;await page.evaluate(()=>fetchStatusSnapshot());
        const draft=page.locator('.draft-section[data-project-name="'+draftName+'"]');
        await selectFilter('drafts');await expect(draft).toBeVisible();await expect(card).toBeHidden();
        expect(await count('drafts')).toBe(before.drafts+1);
        await selectFilter('all');await expect(card).toBeVisible();await expect(draft).toBeVisible();
        expect(await count('all')).toBe(before.all+2);

        const entry=card.locator('a[data-card-entry]'),editorUrl=origin+'/editor/'+owned.folder+'/?project_id='+owned.id;
        await expect(entry).toHaveAttribute('href','/editor/'+owned.folder+'/?project_id='+owned.id);
        await expect(entry.locator('a,button,input,select,textarea')).toHaveCount(0);
        await entry.click({position:{x:5,y:5}});await expect(page).toHaveURL(editorUrl);
        await expect(page.locator('#v3-sidebar')).toHaveAttribute('data-project-id',owned.id);
        await expect.poll(()=>page.evaluate(id=>window.ScriptNekoProjectHistory?.read()[id]||0,owned.id)).toBeGreaterThan(0);
        await page.goBack();await expect(card).toBeVisible();await selectFilter('recent');
        await expect(card).toBeVisible();
        expect(await page.evaluate(id=>ScriptNekoProjectHistory.read()[id],owned.id)).toBeGreaterThan(0);
        await page.evaluate(()=>fetchStatusSnapshot());await page.evaluate(()=>I18N.setLang('pl'));
        await page.evaluate(()=>fetchStatusSnapshot());
        await expect(page.locator('[data-project-status-select]')).toHaveValue('recent');
        await expect(page.locator('[data-project-filter="recent"]')).toHaveAttribute('aria-pressed','true');
        await expect(card).toBeVisible();expect(await count('recent')).toBeGreaterThan(0);
        await entry.focus();await expect(entry).toBeFocused();await page.keyboard.press('Enter');
        await expect(page).toHaveURL(editorUrl);await page.goBack();await expect(card).toBeVisible();
        await selectFilter('all');await page.evaluate(()=>I18N.setLang('en'));
    await expect(page.locator('.v3-translation-tools [data-project-layout]')).toHaveCount(0);
    for(const width of [390,320])for(const theme of ['light','dark']){
        await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        const control=page.locator('.v3-project-controls .sn-project-mobile-layout');await expect(control).toBeVisible();
        await expect(page.locator('.v3-translation-tools')).toHaveCount(0);
        for(const layout of ['grid','list']){
            await control.locator('[data-project-layout='+layout+']').click();
            await expect(page.locator('#projects-container')).toHaveAttribute('data-layout',layout);
            expect(await page.locator('[data-project-layout='+layout+']').evaluateAll(nodes=>nodes.every(node=>node.getAttribute('aria-pressed')==='true'))).toBe(true);
        }
        expect(await control.evaluate(node=>{const box=node.getBoundingClientRect();return box.left>=0&&box.right<=innerWidth+1;})).toBe(true);
        expect(await fits(page)).toBe(true);
        await page.screenshot({path:info.outputPath('project-controls-'+width+'-'+theme+'.png'),fullPage:true});
    }
    member=await browser.newPage();const memberErrors=await local(member);
    await member.request.get(origin+'/__fixture_login?user=2',{maxRedirects:0});await member.goto(origin+'/my-projects');
    await expect(member.locator('.project-section[data-project-id="'+owned.id+'"]')).toHaveCount(0);
    for(const width of [390,320])for(const theme of ['light','dark']){
        await member.setViewportSize({width,height:844});await member.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await expect(member.locator('.sn-project-desktop-layout')).toBeHidden();
        const control=member.locator('.v3-project-controls .sn-project-mobile-layout');await expect(control).toBeVisible();
        await control.locator('[data-project-layout=grid]').click();await expect(member.locator('#projects-container')).toHaveAttribute('data-layout','grid');
        expect(await fits(member)).toBe(true);
    }
    expect(memberErrors).toEqual([]);expect(errors).toEqual([]);
    }finally{
        await member?.close();
        if(owned||draftCreated){
            await page.goto(origin+'/');
            if(draftCreated){
                const draft=page.locator('.draft-section[data-project-name="'+draftName+'"]');
                if(await draft.count()){
                    await draft.locator('[data-project-action="delete-draft"]').click();
                    await expect(draft).toHaveCount(0);
                }
            }
            if(owned)await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{
                method:'DELETE',json:{delete_folder:true},responseType:'empty'}),owned.id);
        }
    }
});
test('guest access keeps the actual password flow and literal project name in the approved layout',async({page,browser},info)=>{
    await local(page);await page.request.get(origin+'/__fixture_login',{maxRedirects:0});await page.goto(origin+'/');
    await page.evaluate(()=>scriptNekoApi.request('/__fixture_guest',{json:{}}));
    const guest=await browser.newContext();
    try{
        const tab=await guest.newPage(),errors=await local(tab);
        for(const width of [1440,320]) for(const theme of ['light','dark']){
            await tab.setViewportSize({width,height:900});await tab.addInitScript(theme=>localStorage.setItem('gtr_theme',theme),theme);
            await tab.goto(origin+'/editor/GuestFixture/');
            await expect(tab.locator('#password-input')).toBeVisible();
            await expect(tab.locator('#project-name')).toContainText('Guest <literal> project');
            await expect(tab.locator('literal')).toHaveCount(0);
            expect(await fits(tab)).toBe(true);
            expect(await tab.locator('.btn-login').evaluate(node=>getComputedStyle(node).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)');
            await tab.screenshot({path:info.outputPath('guest-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
        await tab.locator('#password-input').fill('wrong fixture password');await tab.locator('#submit-btn').click();
        await expect(tab.locator('#error-msg')).not.toBeEmpty();await expect(tab.locator('#submit-btn')).toBeEnabled();
        const projectId=await tab.evaluate(()=>JSON.parse(document.getElementById('page-bootstrap').textContent).projectId);
        await tab.locator('#password-input').fill('fixture-guest-password');await tab.locator('#submit-btn').click();
        await tab.waitForURL(origin+'/editor/GuestFixture/?project_id='+encodeURIComponent(projectId));
        await expect(tab.locator('[data-account-open]')).toHaveCount(0);expect(errors).toEqual([]);
    } finally{await guest.close();}
});
