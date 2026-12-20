// SPDX-License-Identifier: GPL-3.0-only
// Full browser journeys on a disposable library fixture with one synthetic VP8 clip.
const {test,expect}=require('@playwright/test');
const path=require('node:path');
const fs=require('node:fs');
const {randomUUID}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const sample=Buffer.from(fs.readFileSync(path.join(__dirname,'fixtures/wizard-vp8.webm.b64'),'ascii'),'base64');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
async function enter(page) {
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
    await handleDialogs(page,dialog=>dialog.accept());
    await page.request.get(origin+'/__fixture_login',{maxRedirects:0});
    await page.goto(origin+'/');
    await page.locator('.btn-new-project').first().click();
    await page.locator('#np-name').fill('Videos-'+randomUUID());
    await page.locator('#np-btn-next').click();
    await expect(page.locator('#np-step-10')).toBeVisible();
    await expect(page.locator('#np-import-video')).toBeDisabled();
}
async function advance(page) {
    const current=await page.locator('#new-project-wizard .editor-step.active').getAttribute('id');
    await page.locator('#np-btn-next').click();
    await expect(page.locator('#'+current)).toBeHidden({timeout:24000});
}
async function finish(page, receipt) {
    if(await page.locator('#np-step-2').isVisible()){
        await page.locator('#np-template input[value="fixture"]').check();
        await advance(page);
    }
    await expect(page.locator('#np-step-8')).toBeVisible();
    await advance(page);
    await page.locator('#np-btn-finish').click();
    await expect(page.locator('#np-result-dialog')).toBeVisible();
    const id=receipt?.id || await page.evaluate(()=>wizardProjectId);
    const folder=receipt?.folder || await page.evaluate(()=>currentWizardFolder);
    await page.goto(origin+'/editor/'+encodeURIComponent(folder)+'/?project_id='+id);
    await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
    await page.locator('#v3-sidebar a[data-v3-tab="movies"]').click();
    await expect(page.locator('#movies-workspace')).toBeVisible();
}
async function verifyCatalog(page,enabled){
    const select=page.locator('#movies-catalog');
    await expect(select.locator('option')).toHaveCount(enabled?2:1);
    if(!enabled)return;
    await expect(select).toContainText('Intro.webm');
    await select.selectOption({index:1});
    await expect.poll(()=>page.locator('#movies-video').evaluate(v=>v.duration)).toBe(5);
}
function libraryImports(page){
    const sent=[];
    page.on('request',request=>{
        if(request.method()==='POST'&&request.url().endsWith('/local-game-library/imports'))sent.push(request.postDataJSON());
    });
    return sent;
}
async function selectVideoGame(page){
    const game=page.locator('#np-library-list .sn-game-library-game').filter({hasText:'Synthetic Steam'});
    const [content]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith('/local-game-library/content')&&!r.request().postDataJSON().progress_only),
        game.click()
    ]);
    expect((await content.json()).counts).toEqual({dialogue:1,image:1,video:1});
    // The picker renders its selected row after the verification callback settles.
    await expect(game).toHaveAttribute('aria-pressed','true');
    await expect(page.locator('#np-step-10')).toBeVisible();
    await expect(page.locator('#np-import-video')).toBeEnabled();
}
for (const enabled of [true,false]) {
    test('installed game finds only the registered video, selected = '+enabled,async({page},info)=>{
        await enter(page);
        const sent=libraryImports(page);
        await selectVideoGame(page);
        for (const kind of ['dialogue','image','video']){
            await expect(page.locator('#np-import-'+kind)).toBeChecked();
            await expect(page.locator('#np-count-'+kind)).toHaveText('1');
        }
        await page.screenshot({path:info.outputPath('library.png'),animations:'disabled'});
        if(!enabled)await page.locator('#np-import-video').uncheck();
        await expect(page.locator('#np-btn-next')).toBeEnabled();
        expect(sent).toHaveLength(0);
        await advance(page);
        expect(sent).toEqual([expect.objectContaining({videos:enabled,import_kinds:['dialogue','image']})]);
        await finish(page);
        await verifyCatalog(page,enabled);
    });
    for(const zipped of [false,true])test((zipped?'ZIP':'loose')+' video never enters a source upload, selected = '+enabled,async({page},info)=>{
        await enter(page);
        await page.locator('#np-source-manual').click();
        const files=[
            {name:'story.json',mimeType:'application/json',buffer:Buffer.from('{"entries":[{"id":"one","text":"Hello"}]}')},
            {name:'Intro.webm',mimeType:'video/webm',buffer:sample}
        ];
        const archive=require('./wizard_video_archive.cjs');
        await page.locator('#np-import-files').setInputFiles(zipped?
            {name:'game.zip',mimeType:'application/zip',buffer:archive(files.map(f=>[f.name,f.buffer,0]))}:files);
        await expect(page.locator('#np-import-video')).toBeChecked();
        await expect(page.locator('#np-count-video')).toHaveText('1');
        await expect(page.locator('#np-count-dialogue')).toHaveText('1');
        await expect(page.locator('#np-count-image')).toHaveText('0');
        await page.screenshot({path:info.outputPath(zipped?'zip.png':'loose.png'),animations:'disabled'});
        if(!enabled)await page.locator('#np-import-video').uncheck();
        const upload=page.waitForResponse(r=>r.url().endsWith('/projects/imports'));
        await advance(page);
        const r=await upload;
        expect(r.request().postDataBuffer().includes(sample)).toBe(false);
        const receipt=await r.json();
        expect(receipt.files).toEqual(['story.json']);
        await finish(page,receipt.project);
        await verifyCatalog(page,enabled);
        const record=await page.evaluate(id=>window.ScriptNekoWizardVideos.load(id),receipt.project.id);
        expect(record.enabled).toBe(enabled);
        expect(record.items).toHaveLength(enabled?1:0);
    });
}

for(const clear of [true,false])test((clear?'clearing':'replacing')+' a selection with clips restores auto-import for a game without clips',async({page})=>{
    await enter(page);
    const sent=libraryImports(page);
    await selectVideoGame(page);
    if(clear){
        await page.locator('#np-input-clear').click();
        await expect(page.locator('#np-import-video')).toBeDisabled();
        await expect(page.locator('#np-import-video')).not.toBeChecked();
        await expect(page.locator('#np-library-list [aria-pressed="true"]')).toHaveCount(0);
    }else await page.locator('#np-import-video').uncheck();
    await page.locator(clear?'#np-import-image':'#np-import-dialogue').uncheck();
    await expect(page.locator('#np-btn-next')).toBeEnabled();
    expect(sent).toHaveLength(0);
    await page.locator('#np-library-list .sn-game-library-game').filter({hasText:'Synthetic GOG'}).click();
    await expect(page.locator('#np-step-8')).toBeVisible({timeout:24000});
    expect(sent).toEqual([expect.objectContaining({import_kinds:[clear?'dialogue':'image']})]);
    expect(sent[0]).not.toHaveProperty('videos');
});
