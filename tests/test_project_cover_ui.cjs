'use strict';
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {createHash,randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20237';
// Real PNG with valid chunk CRCs, decoded by the production upload policy.
const image=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNAAAAEElEQVR4nGP8zwAFTDAGAwATKQED8NgHhAAAAABJRU5ErkJggg==','base64');

async function login(page,user){
    // Keep the session cookie without starting editor reads for Fixture.
    const response=await page.request.get(origin+'/__fixture_login?user='+user,{maxRedirects:0});
    expect(response.status()).toBe(302);
}
async function settings(page,url){
    // Finish the local overlay probe before leaving the editor. WebKit can
    // report a cancelled fetch as a page error during dashboard navigation.
    const projectId=new URL(url).searchParams.get('project_id');
    const prepareUrl=origin+'/api/v1/projects/'+projectId+'/local-devices/native-prepare';
    const prepared=page.waitForResponse(r=>r.url()===prepareUrl&&r.request().method()==='POST');
    await page.goto(url);await page.evaluate(()=>scriptNekoTestDOM.ready());
    const response=await prepared;
    expect([200,503]).toContain(response.status());
    expect(await response.finished()).toBeNull();
    await projectTab(page,'settings');await projectSettingsSection(page,'general');
    await expect(page.locator('#v3-project-cover')).toBeVisible();
}

test('project cover uploads original PNG, appears on project cards, stays read-only for members and removes through real HTTP',async({page,browser})=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.setViewportSize({width:390,height:844});
    await page.addInitScript(()=>{if(localStorage.getItem('gtr_lang')===null)localStorage.setItem('gtr_lang','en');});
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await login(page,1);
    // A dashboard keeps polling. Check each state in its own tab so
    // opening the editor never cancels a pending dashboard request.
    const dashboards=[];
    async function dashboardTab(){
        const tab=await page.context().newPage();
        dashboards.push(tab);
        tab.on('pageerror',error=>errors.push(error.message));
        await tab.setViewportSize({width:390,height:844});
        await tab.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
        await tab.goto(origin+'/');
        await tab.waitForFunction(()=>Object.values(window.__projectsCache||{}).some(p=>p.folder==='Fixture'));
        return tab;
    }
    const dashboard=await dashboardTab();
    const folder='CoverGUI-'+randomUUID(),name='Cover GUI fixture';
    let projectId,member;
    try {
        const project=await dashboard.evaluate(async({folder,name})=>scriptNekoApi.request('/api/v1/projects',{method:'POST',json:{folder,name,templates:['fixture']}}),{folder,name});
        projectId=project.id;expect(projectId).toMatch(/^[a-f0-9]{32}$/);
        const url=origin+'/editor/'+encodeURIComponent(folder)+'/?project_id='+projectId;
        const endpoint='/api/v1/projects/'+projectId+'/cover';
        await settings(page,url);await expect(page.locator('#v3-cover-file')).toBeEnabled();
        await expect(page.locator('#v3-cover-empty')).toBeVisible();
        await expect(page.locator('#v3-cover-title')).toHaveText('Project cover');
        await page.locator('#v3-cover-file').setInputFiles({name:'cover.png',mimeType:'image/png',buffer:image});
        await expect(page.locator('#v3-cover-image')).toHaveAttribute('src',/^blob:/);
        await expect.poll(()=>page.locator('#v3-cover-image').evaluate(node=>node.complete&&node.naturalWidth>0)).toBe(true);
        await expect(page.locator('#v3-cover-save')).toBeEnabled();
        // Language changes relabel the selected draft without destroying it.
        await page.evaluate(()=>I18N.setLang('pl'));
        await expect(page.locator('#v3-cover-save')).toHaveText('Zapisz okładkę');
        await expect(page.locator('#v3-cover-image')).toHaveAttribute('src',/^blob:/);
        const write=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint&&response.request().method()==='PUT');
        await page.locator('#v3-cover-save').click();
        const response=await write;expect(response.status()).toBe(200);const saved=await response.json();
        expect(saved.operation_id).toMatch(/^[A-Za-z0-9_-]{16,128}$/);
        expect(saved.cover).toMatchObject({mime:'image/png',size:image.length,sha256:createHash('sha256').update(image).digest('hex')});
        const source=endpoint+'/thumbnail?revision='+saved.cover.revision;
        await expect(page.locator('#v3-cover-status')).toHaveText('Okładka zapisana.');
        await expect(page.locator('#v3-cover-image')).toHaveAttribute('src',source);
        const thumbnail=await page.request.get(origin+source);
        expect(thumbnail.status()).toBe(200);expect(thumbnail.headers()['content-type']).toMatch(/^image\/webp/);
        expect(thumbnail.headers()['cache-control']).toContain('no-store');
        await expect(page.locator('#v3-cover-image')).toHaveJSProperty('naturalWidth',3);
        await expect(page.locator('#v3-cover-image')).toHaveJSProperty('naturalHeight',2);
        const content=await page.request.get(origin+endpoint+'/content?revision='+saved.cover.revision);
        expect(content.status()).toBe(200);expect(await content.body()).toEqual(image);
        expect(content.headers()['cache-control']).toContain('no-store');
        const savedDashboard=await dashboardTab();
        const card=savedDashboard.locator('.project-section[data-project-id="'+projectId+'"]');
        await expect(card.locator('.v3-project-cover img')).toHaveAttribute('src',source);
        await card.scrollIntoViewIfNeeded();
        await expect.poll(()=>card.locator('.v3-project-cover img').evaluate(node=>node.complete&&node.naturalWidth>0)).toBe(true);
        await dashboard.evaluate(async id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/2/roles',{method:'PUT',json:{roles:['translator']}}),projectId);
        member=await browser.newPage({viewport:{width:390,height:844}});
        await member.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
        await login(member,2);await settings(member,url);
        await expect(member.locator('#v3-cover-form')).toHaveCount(0);
        await expect(member.locator('#v3-cover-file')).toHaveCount(0);
        await expect(member.locator('#v3-cover-image')).toHaveAttribute('src',source);
        await expect.poll(()=>member.locator('#v3-cover-image').evaluate(node=>node.complete&&node.naturalWidth>0)).toBe(true);
        await member.goto(origin+'/');
        await expect(member.locator('.project-section[data-project-id="'+projectId+'"] .v3-project-cover img')).toHaveAttribute('src',source);
        await page.bringToFront();
        await settings(page,url);await expect(page.locator('#v3-cover-remove')).toBeEnabled();
        const removal=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint&&response.request().method()==='DELETE');
        await handleDialogs(page, dialog=>dialog.accept(), {once:true});await page.locator('#v3-cover-remove').click();
        const removed=await removal;expect(removed.status()).toBe(200);expect((await removed.json()).cover).toBeNull();
        await expect(page.locator('#v3-cover-image')).toBeHidden();await expect(page.locator('#v3-cover-empty')).toBeVisible();
        await expect(page.locator('#v3-cover-status')).toHaveText('Okładka usunięta.');
        const updated=(await dashboardTab()).locator('.project-section[data-project-id="'+projectId+'"]');
        await expect(updated).toBeVisible();await expect(updated.locator('.v3-project-cover img')).toHaveCount(0);
        expect(errors).toEqual([]);
    } finally {
        await member?.close();
        if(projectId)await dashboard.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',json:{delete_folder:true},responseType:'empty'}),projectId);
        await Promise.all(dashboards.map(tab=>tab.close()));
    }
});
