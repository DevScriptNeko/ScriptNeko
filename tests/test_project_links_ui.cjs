'use strict';
const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {continueWizardCollections,selectWizardArchive,submitWizardArchive}=require('./wizard_context_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
const api=(page,path,options)=>page.evaluate(({path,options})=>scriptNekoApi.request(path,options),{path,options});
async function init(page) {
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await handleDialogs(page,dialog=>dialog.accept());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
}
async function access(page) {
    await projectTab(page,'settings');await projectSettingsSection(page,'access');
    await expect(page.locator('#project-link-create')).toBeEnabled();
}
async function createWizard(page) {
    await page.goto(origin+'/');await page.locator('.btn-new-project').first().click();
    await page.locator('#np-name').fill('Link UI '+Date.now());
    await selectWizardArchive(page,origin,zip,'dialogue.zip');
    await submitWizardArchive(page,origin);
    await page.locator('#np-template input[value="fixture"]').check();
    await page.locator('#np-btn-next').click();await continueWizardCollections(page);await expect(page.locator('#np-step-4')).toBeVisible();
}
async function noOverflow(page,selector) {
    expect(await page.evaluate(selector=>{
        const rect=document.querySelector(selector).getBoundingClientRect();
        return {page:document.documentElement.scrollWidth<=innerWidth+1,dialog:rect.left>=-1&&rect.right<=innerWidth+1&&rect.top>=-1&&rect.bottom<=innerHeight+1};
    },selector)).toEqual({page:true,dialog:true});
}

test('link management opens editing without login and revokes an already open guest',async({page,browser},info)=>{
    await init(page);
    const id=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID),base='/api/v1/projects/'+id;
    // The guest-policy suite can leave this shared fixture password-protected.
    // Exercise link-only access with neither a password nor open folder access.
    const policy=await api(page,base+'/guest-access');
    const reset=await api(page,base+'/guest-access',{method:'PATCH',json:{
        revision:policy.revision,allow_guest_edit:false,password:'',
        download_allow_user:policy.download_allow_user,download_allow_guest:false
    }});
    expect(reset).toMatchObject({success:true,allow_guest_edit:false,has_password:false,download_allow_guest:false});
    await access(page);
    await page.locator('#project-link-days').selectOption('7');await page.locator('#project-link-create').click();
    await expect(page.locator('#project-link-result')).toBeVisible();
    const shared=await page.locator('#project-link-value').inputValue(),secret=new URL(shared).hash.slice('#token='.length);
    expect(secret).toMatch(/^[A-Za-z0-9_-]{43}$/);
    const status=await api(page,base+'/guest-link');expect(status.enabled).toBe(true);expect(status).not.toHaveProperty('token');
    for(const width of [1440,390,320])for(const theme of ['light','dark']) {
        await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await page.locator('#project-link-card').scrollIntoViewIfNeeded();
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath('link-settings-'+width+'-'+theme+'.png'),mask:[page.locator('#project-link-value')]});
    }
    const context=await browser.newContext(),guest=await context.newPage(),fresh=await browser.newContext(),outsider=await fresh.newPage();
    const guestRequests=[];
    await context.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await fresh.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    guest.on('request',request=>guestRequests.push(request.url()));
    try {
        await outsider.goto(shared.split('#')[0]);await expect(outsider.locator('#project-name')).toBeVisible();
        await expect(outsider.locator('[data-i18n="guest.linkRequired"]')).toBeVisible();
        expect((await outsider.request.get(origin+base+'/files')).status()).toBe(401);
        await guest.goto(shared);await guest.waitForURL(url=>url.pathname.endsWith('/Fixture/')&&!url.hash);await guest.evaluate(()=>scriptNekoTestDOM.ready());
        await expect(guest.locator('#tgt-ta')).toBeEditable();
        expect(guestRequests.some(url=>url.includes(secret))).toBe(false);
        expect(await guest.evaluate(secret=>JSON.stringify({...localStorage,...sessionStorage}).includes(secret),secret)).toBe(false);
        for(const path of ['/tasks','/configuration','/guest-link','/translation-attempts']) expect((await guest.request.get(origin+base+path)).status()).toBeGreaterThanOrEqual(400);
        await guest.locator('#tgt-ta').fill('Link visitor translation');
        await expect.poll(()=>guest.evaluate(async()=>{const entry=await scriptNekoTestHTTP.current();return entry?.target_text;})).toBe('Link visitor translation');
        await page.locator('#project-link-revoke').click();await expect(page.locator('#project-link-status')).toContainText(/odwołany|wyłączony/);
        expect((await guest.request.get(origin+base+'/files')).status()).toBe(401);
        await guest.locator('#tgt-ta').fill('Blocked after revoke');
        await expect(guest.locator('#save-indicator')).toContainText('Save not confirmed. Your text is still in the editor. Project access denied');
        await expect(guest.locator('#save-indicator').getByRole('button', {name: 'Retry'})).toBeEnabled();
        await expect(guest.locator('#tgt-ta')).toHaveValue('Blocked after revoke');
        await guest.goto(shared);await expect(guest.locator('#error-msg')).toContainText(/link/i);expect(new URL(guest.url()).hash).toBe('');
        await expect(page.locator('#project-link-value')).toHaveValue('');
    } finally {await context.close();await fresh.close();}
});

test('selected people is a nested dialogue with stable desktop and mobile geometry',async({page},info)=>{
    await init(page);await createWizard(page);
    const main=page.locator('#new-project-wizard > .sn-project-wizard');
    await expect(page.locator('label:has(#np-access-team) strong')).toHaveText('Wybrane osoby');
    await page.locator('#np-access-team').check();await expect(page.locator('#np-members-dialog')).toBeVisible();
    expect(await main.getAttribute('inert')).not.toBeNull();await expect(page.locator('#np-member-filter')).toBeFocused();
    await page.locator('#np-members [data-member-select="2"]').check();
    for(const width of [1440,390,320])for(const theme of ['light','dark']) {
        await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await noOverflow(page,'#np-members-dialog');
        expect(await page.locator('#np-member-filter').isVisible()).toBe(true);
        await page.screenshot({path:info.outputPath('selected-people-'+width+'-'+theme+'.png')});
    }
    await page.keyboard.press('Escape');await expect(page.locator('#np-members-dialog')).not.toBeVisible();await expect(main).not.toHaveAttribute('inert','');
    await expect(page.locator('#np-access-team')).toBeChecked();await expect(page.locator('#np-members-summary')).toContainText(/1|Fixture/);
    await page.locator('#np-members-open').click();await expect(page.locator('#np-members [data-member-select="2"]')).toBeChecked();
    await page.locator('#np-members-apply').click();await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
    await expect(page.locator('#np-btn-finish')).toBeEnabled();
});

test('wizard link and tunnel are created once after finalization and no secret enters its draft',async({page},info)=>{
    await init(page);
    const commands=[];let tunnelStarts=0,tunnelStatuses=0;
    page.on('request',request=>{if(request.method()==='POST'&&/\/(finalize|guest-link)$/.test(new URL(request.url()).pathname))commands.push(new URL(request.url()).pathname.split('/').pop());});
    await page.route('**/api/v1/plugins/cloudflare_quick_tunnel/actions/*',async route=>{
        const action=new URL(route.request().url()).pathname.split('/').pop();
        if(action==='start')tunnelStarts++;else if(action==='status')tunnelStatuses++;
        await route.fulfill({json:{success:true,result:{status:action==='start'?'starting':'running',url:action==='start'?null:'https://ui-fixture.trycloudflare.com',error:null}}});
    });
    await createWizard(page);await page.locator('#np-access-link').check();await expect(page.locator('#np-link-options')).toBeVisible();
    await page.locator('#np-tunnel-requested').check();await page.locator('#np-link-days').selectOption('30');
    // Finalization, tunnel startup/polling and guest-link publication are
    // separate real requests. Await the owned publication, then its dialog.
    const publication=page.waitForResponse(response=>response.request().method()==='POST'
      &&/\/api\/v1\/projects\/[^/]+\/guest-link$/.test(new URL(response.url()).pathname));
    expect(commands).toEqual([]);await page.locator('#np-btn-finish').click();
    expect((await publication).status()).toBe(200);
    await expect(page.locator('#np-result-dialog')).toBeVisible();
    await expect(page.locator('#np-result-link')).toHaveValue(/^https:\/\/ui-fixture\.trycloudflare\.com\//);
    const url=await page.locator('#np-result-link').inputValue(),secret=new URL(url).hash.slice('#token='.length);
    expect(commands).toEqual(['finalize','guest-link']);expect(tunnelStarts).toBe(1);expect(tunnelStatuses).toBeGreaterThan(0);
    expect(await page.evaluate(secret=>JSON.stringify({...localStorage,...sessionStorage}).includes(secret),secret)).toBe(false);
    for(const width of [1440,390,320])for(const theme of ['light','dark']) {
        await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await noOverflow(page,'#np-result-dialog');await page.screenshot({path:info.outputPath('link-result-'+width+'-'+theme+'.png'),mask:[page.locator('#np-result-link')]});
    }
    await page.locator('#np-result-close').click();await expect(page.locator('#np-result-link')).toHaveValue('');
});

test('lost token acknowledgement requires reload and an explicit replacement; closing clears the secret',async({page})=>{
    await init(page);await access(page);
    let commands=0,lost=true;
    await page.route('**/api/v1/projects/*/guest-link',async route=>{
        if(route.request().method()!=='POST')return route.continue();
        commands++;
        if(lost){lost=false;expect((await route.fetch()).status()).toBe(200);return route.abort();}
        return route.continue();
    });
    await page.locator('#project-link-create').click();
    // Controls are already disabled during the rotation confirmation. Wait for
    // the actual POST and the failed acknowledgement before testing recovery.
    await expect.poll(()=>commands).toBe(1);
    await expect(page.locator('#project-link-reload')).toBeEnabled();
    await expect(page.locator('#project-link-create')).toBeDisabled();
    await expect(page.locator('#project-link-status')).not.toBeEmpty();
    expect(commands).toBe(1);await expect(page.locator('#project-link-value')).toHaveValue('');
    await page.locator('#project-link-reload').click();await expect(page.locator('#project-link-create')).toBeEnabled();
    await expect(page.locator('#project-link-create')).toHaveText('Wygeneruj nowy link');
    expect(commands).toBe(1);
    await page.locator('#project-link-create').click();await expect(page.locator('#project-link-result')).toBeVisible();expect(commands).toBe(2);
    await projectTab(page,'editor');await expect(page.locator('#project-link-value')).toHaveValue('');
    await access(page);await expect(page.locator('#project-link-result')).toBeHidden();
});
