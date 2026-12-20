'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const denied=/\/api\/v1\/projects\/[^/]+\/(?:tasks|configuration|members|guest-link|translation-(?:attempts|suggestions|jobs)|statistics|chat|hook-index)(?:[/?]|$)/;

for(const signedIn of [false,true])test((signedIn?'signed-in nonmember':'anonymous')+' link visitor gets only editor and read-only glossary without forbidden reads',async({page,browser},info)=>{
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    const id=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID),base='/api/v1/projects/'+id;
    const setup=await page.evaluate(async base=>{
        const glossary=await scriptNekoApi.request(base+'/glossary');
        await scriptNekoApi.request(base+'/glossary',{method:'PUT',json:{revision:glossary.revision,terms:[{id:scriptNekoApi.operationId(),term:'Hot',translation:'Gorąco',notes:'Test context'}]}});
        const link=await scriptNekoApi.request(base+'/guest-link');
        return scriptNekoApi.request(base+'/guest-link',{method:'POST',json:{revision:link.revision,expires_in_days:7}});
    },base);
    const password='Synthetic-link-outsider-password-123!';
    // Earlier account tests may grant the seeded member access. Create an
    // actual nonmember instead of relying on another file's account state.
    const account=signedIn ? await page.evaluate(password=>scriptNekoApi.request('/api/v1/users',{method:'POST',json:{username:'Link outsider '+crypto.randomUUID(),password,role:'translator'}}),password) : null;
    const context=await browser.newContext({viewport:{width:1440,height:900}}),guest=await context.newPage();
    const requests=[],errors=[],failed=[];
    await context.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await context.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    guest.on('request',request=>requests.push(request.url()));guest.on('pageerror',error=>errors.push(error.message));
    guest.on('response',response=>{if(response.url().includes(base+'/')&&response.status()>=400)failed.push({url:response.url(),status:response.status()});});
    try{
        if(signedIn){
            await guest.goto(origin+'/login');
            await guest.locator('[name=username]').fill(account.username);await guest.locator('[name=password]').fill(password);
            await guest.locator('button[type=submit]').click();await expect(guest).not.toHaveURL(/\/login/);
        }
        await guest.goto(origin+setup.entry_path+'#token='+setup.token);
        await guest.waitForURL(url=>url.pathname.endsWith('/Fixture/')&&!url.hash);await guest.evaluate(()=>scriptNekoTestDOM.ready());
        const config=await guest.evaluate(()=>scriptNekoTestHTTP.config());
        expect(config.guestLinkOnly).toBe(true);expect(config.isLoggedIn).toBe(signedIn);
        expect(config.USER_ID).toBe(signedIn?account.id:null);if(signedIn)expect(config.username).toBe(account.username);
        expect([config.SERVER_PYTHON,config.SERVER_APPDIR,config.SERVER_DATADIR]).toEqual(['','','']);expect(config.LOCAL_OVERLAY_ALLOWED).toBe(false);
        expect(await guest.locator('.v3-nav [data-v3-tab]').evaluateAll(nodes=>nodes.map(node=>node.dataset.v3Tab))).toEqual(['editor','glossary']);
        await expect(guest.locator('#tgt-ta')).toBeEditable();
        await expect(guest.locator('#hook-toolbar-badge')).not.toBeVisible();await expect(guest.locator('#v2-tab-ai')).not.toBeVisible();
        await expect(guest.locator('#chat-bell')).toHaveCount(0);await expect(guest.locator('#notif-bell')).toHaveCount(0);
        await expect(guest.locator('button[onclick*="openTaskFromEntry"]')).toHaveCount(0);
        await guest.evaluate(async()=>{
            await ScriptNekoEditor.actions.openTasks();await ScriptNekoEditor.actions.refreshTasks();
            ScriptNekoEditor.actions.openTaskFromEntry();ScriptNekoEditor.actions.switchV2Tab('ai');
        });
        await expect(guest.locator('#v2-tab-tm')).toHaveClass(/active/);
        for(const tab of ['tasks','translator','characters','statistics','settings']){
            await guest.evaluate(tab=>{location.hash='tab='+tab;},tab);
            await expect(guest.locator('body')).toHaveAttribute('data-v3-tab','editor');
            await expect.poll(()=>new URL(guest.url()).hash).toBe('#tab=editor');
        }
        await guest.goto(origin+'/editor/Fixture/?project_id='+id+'&task=999#tab=tasks');
        await guest.evaluate(()=>scriptNekoTestDOM.ready());await expect(guest.locator('body')).toHaveAttribute('data-v3-tab','editor');
        expect(new URL(guest.url()).searchParams.has('task')).toBe(false);
        await guest.locator('#tgt-ta').fill('Link bounds '+(signedIn?'account':'guest'));
        expect(await guest.evaluate(()=>scriptNekoTestDOM.saveCurrent(document.getElementById('tgt-ta').value))).toBe(true);
        await projectTab(guest,'glossary');await expect(guest.locator('#glossary-list .gls-term')).toHaveText('Hot');
        await expect(guest.locator('#glossary-list .gls-trans')).toHaveText('Gorąco');
        for(const selector of ['#gls-form','#gls-open-import-btn','#gls-open-export-btn','#gls-bulk-delete-btn','#gls-select-all'])await expect(guest.locator(selector)).not.toBeVisible();
        await expect(guest.locator('#glossary-list [data-edit-id],#glossary-list [data-delete-id],#glossary-list [data-select-id]')).toHaveCount(0);
        await guest.locator('#gls-search').fill('Hot');await expect(guest.locator('#glossary-list .gls-item')).toHaveCount(1);
        await guest.locator('#gls-sort').selectOption('az');await expect(guest.locator('#glossary-list .gls-term')).toHaveText('Hot');
        await guest.evaluate(()=>ScriptNekoEditor.actions.submitGlossaryTerm());
        for(const width of [1440,390,320])for(const theme of ['light','dark']){
            await guest.setViewportSize({width,height:900});await guest.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            expect(await guest.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await guest.screenshot({path:info.outputPath('guest-glossary-'+width+'-'+theme+'.png')});
        }
        await projectTab(guest,'editor');
        for(const name of ['comments','history','attach','tm']){
            await guest.locator('#v2-tab-'+name).click();await expect(guest.locator('#v2-pane-'+name)).toHaveClass(/active/);
        }
        await guest.waitForTimeout(1200);
        expect(requests.filter(url=>denied.test(url))).toEqual([]);expect(failed).toEqual([]);expect(errors).toEqual([]);
        expect(requests.some(url=>url.includes(setup.token))).toBe(false);
    }finally{await context.close();}
});
