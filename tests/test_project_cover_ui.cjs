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
    await page.goto(url);await page.evaluate(()=>scriptNekoTestDOM.ready());
    await projectTab(page,'settings');await projectSettingsSection(page,'general');
    await expect(page.locator('#v3-project-cover')).toBeVisible();
}

test('project cover uploads original PNG, appears on project cards, stays read-only for members and removes through real HTTP',async({page,browser})=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.setViewportSize({width:390,height:844});
    await page.addInitScript(()=>{if(localStorage.getItem('gtr_lang')===null)localStorage.setItem('gtr_lang','en');});
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await login(page,1);
    await page.goto(origin+'/');
    await page.waitForFunction(()=>Object.values(window.__projectsCache||{}).some(p=>p.folder==='Fixture'));
    const folder='CoverGUI-'+randomUUID(),name='Cover GUI fixture';
    let projectId,member;
    try {
        const project=await page.evaluate(async({folder,name})=>scriptNekoApi.request('/api/v1/projects',{method:'POST',json:{folder,name,templates:['fixture']}}),{folder,name});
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
        await page.goto(origin+'/');
        const card=page.locator('.project-section[data-project-id="'+projectId+'"]');
        await expect(card.locator('.v3-project-cover img')).toHaveAttribute('src',source);
        await card.scrollIntoViewIfNeeded();
        await expect.poll(()=>card.locator('.v3-project-cover img').evaluate(node=>node.complete&&node.naturalWidth>0)).toBe(true);
        await page.evaluate(async id=>scriptNekoApi.request('/api/v1/projects/'+id+'/members/2/roles',{method:'PUT',json:{roles:['translator']}}),projectId);
        member=await browser.newPage({viewport:{width:390,height:844}});
        await member.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
        await login(member,2);await settings(member,url);
        await expect(member.locator('#v3-cover-form')).toHaveCount(0);
        await expect(member.locator('#v3-cover-file')).toHaveCount(0);
        await expect(member.locator('#v3-cover-image')).toHaveAttribute('src',source);
        await expect.poll(()=>member.locator('#v3-cover-image').evaluate(node=>node.complete&&node.naturalWidth>0)).toBe(true);
        await member.goto(origin+'/');
        await expect(member.locator('.project-section[data-project-id="'+projectId+'"] .v3-project-cover img')).toHaveAttribute('src',source);
        await settings(page,url);await expect(page.locator('#v3-cover-remove')).toBeEnabled();
        const removal=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint&&response.request().method()==='DELETE');
        await handleDialogs(page, dialog=>dialog.accept(), {once:true});await page.locator('#v3-cover-remove').click();
        const removed=await removal;expect(removed.status()).toBe(200);expect((await removed.json()).cover).toBeNull();
        await expect(page.locator('#v3-cover-image')).toBeHidden();await expect(page.locator('#v3-cover-empty')).toBeVisible();
        await expect(page.locator('#v3-cover-status')).toHaveText('Okładka usunięta.');
        await page.goto(origin+'/');await expect(card).toBeVisible();await expect(card.locator('.v3-project-cover img')).toHaveCount(0);
        expect(errors).toEqual([]);
    } finally {
        await member?.close();
        if(projectId){await page.goto(origin+'/');await page.evaluate(id=>scriptNekoApi.request('/api/v1/projects/'+id,{method:'DELETE',json:{delete_folder:true},responseType:'empty'}),projectId);}
    }
});
