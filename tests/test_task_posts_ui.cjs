'use strict';
/* These cases use real disposable HTTP/database/media routes, not fixture DTOs. */
const {test,expect}=require('./editor_ui_transport.cjs');
const fs=require('node:fs/promises');
const path=require('node:path');
const execFile=require('node:util').promisify(require('node:child_process').execFile);
const {chooseFile}=require('./editor_ui_files.cjs');
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');
const {taskTab,taskPanel,selectTaskTab}=require('./task_detail_tabs_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAFAAAAA8CAIAAAB+RarbAAAAdklEQVR4nOXOMQEAMAyAMIbySp+L9iAK8oahRGIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkxuvAtg/zlwF4IS5kjgAAAABJRU5ErkJggg==','base64');
const gif=Buffer.from('R0lGODlhUAA8AIEAAAAA/wAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQADAAAACwAAAAAUAA8AAAIcQABCBxIsKDBgwgTKlzIsKHDhxAjSpxIsaLFixgzatzIsaPHjyBDihxJsqTJkyhTqlzJsqXLlzBjypxJs6bNmzhz6tzJs6fPn0CDCh1KtKjRo0iTKl3KtKnTp1CjSp1KtarVq1izat3KtavXr2DDvgwIACH5BAEMAAEALAAAAABQADwAgf8AAAAAAAAAAAAAAAhxAAEIHEiwoMGDCBMqXMiwocOHECNKnEixosWLGDNq3Mixo8ePIEOKHEmypMmTKFOqXMmypcuXMGPKnEmzps2bOHPq3Mmzp8+fQIMKHUq0qNGjSJMqXcq0qdOnUKNKnUq1qtWrWLNq3cq1q9evYMO+DAgAOw==','base64');
const image={name:'scene 日本語.png',mimeType:'image/png',buffer:png};
const animation={name:'reaction.gif',mimeType:'image/gif',buffer:gif};
const archive={name:'Notes <img src=x>.zip',mimeType:'application/zip',buffer:Buffer.from('Synthetic downloadable ZIP fixture')};
const rootMedia=page=>page.locator('#tasks-root-attachments');
const replies=page=>page.locator('#tasks-comments-list [data-reply-id]');

async function login(page,user=1,folder='Fixture'){
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login?user='+user);
    await page.goto(origin+'/editor/'+folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));
}
async function start(page){
    await page.setViewportSize({width:1440,height:900});await login(page);
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_batch',{method:'POST',json:{}}));
    await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));await chooseFile(page,'a.json');
    await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());return fixture;
}
async function newTask(page,{title='Media task',body='Original post 😀 <img src=x onerror=alert(1)>',files=[]}={}){
    await page.locator('#tasks-new-btn').click();await page.locator('#tasks-new-title').fill(title);
    await page.locator('#tasks-new-body').fill(body);
    if(files.length)await page.locator('#tasks-new-media [data-post-files]').setInputFiles(files);
    await page.locator('#tasks-new-labels').fill('Review');await page.locator('#tasks-new-add-label').click();
    await page.locator('#tasks-new-view .tasks-form-actions .btn-editor-primary').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    const id=Number(new URL(page.url()).hash.match(/task=(\d+)/)?.[1]);expect(id).toBeGreaterThan(0);return id;
}
async function authoritative(page,id){return page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),id);}
async function open(page,id){await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);await expect(page.locator('#tasks-detail-title')).toBeVisible();}
async function chooseReaction(region,emoji){
    const primary=region.locator('[data-reaction-primary]');await primary.focus();await primary.press('ArrowDown');
    await expect(region.locator('[data-reaction-picker]')).toBeVisible();
    await region.locator('[data-reaction-option="'+emoji+'"]').click();
    await expect(primary).toHaveAttribute('aria-pressed','true');
    await expect(region.locator('[data-reaction-picker]')).toBeHidden();
}
async function noOverflow(page){
    const documentBounds=await page.evaluate(()=>({scrollWidth:document.documentElement.scrollWidth,innerWidth}));
    expect(documentBounds.scrollWidth<=documentBounds.innerWidth+1,JSON.stringify(documentBounds)).toBe(true);
    for(const selector of ['#tasks-detail-view','#tasks-root-attachments','#tasks-comments-list','#tasks-detail-view .comment-form']){
        const facts=await page.locator(selector).evaluate(node=>{
            const rect=element=>{const r=element.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height};};
            const box=element=>{const style=getComputedStyle(element);return {tag:element.tagName,className:element.className,...rect(element),scrollWidth:element.scrollWidth,clientWidth:element.clientWidth,display:style.display,gap:style.gap,gridColumn:style.gridColumn,gridTemplateColumns:style.gridTemplateColumns,flexWrap:style.flexWrap,minWidth:style.minWidth};};
            return {viewport:{width:innerWidth,height:innerHeight},theme:document.documentElement.dataset.theme,node:box(node),children:[...node.children].map(box),tools:[...node.querySelectorAll('.sn-post-tools')].map(element=>({...box(element),buttons:[...element.querySelectorAll('button')].map(box)}))};
        });
        expect(facts.node.scrollWidth<=facts.node.clientWidth+1,JSON.stringify({selector,...facts})).toBe(true);
    }
}
async function noInnerTaskScroll(page){
    const owners=await page.locator('#tasks-detail-view').evaluate(view=>[view,...view.querySelectorAll('*')].filter(node=>{
        if(!(node instanceof HTMLElement)||!node.clientHeight||node.tagName==='TEXTAREA'||node.closest('[popover]'))return false;
        return ['auto','scroll'].includes(getComputedStyle(node).overflowY)&&node.scrollHeight>node.clientHeight+1;
    }).map(node=>node.id||node.className));
    expect(owners,'post files do not add a nested vertical scroll').toEqual([]);
}
async function archiveContents(filename){
    const python=path.join(__dirname,'..',process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
    const script=[
        'import base64, json, sys, zipfile',
        'with zipfile.ZipFile(sys.argv[1]) as archive:',
        '    print(json.dumps({"corrupt": archive.testzip(), "files": [{"name": item.filename, "data": base64.b64encode(archive.read(item)).decode("ascii")} for item in archive.infolist() if not item.is_dir()]}))'
    ].join('\n');
    const result=await execFile(python,['-c',script,filename],{maxBuffer:1024*1024});return JSON.parse(result.stdout);
}

test('post/reply media and two-account reactions are persisted, safe and readable at laptop/mobile sizes',async({page,browser},info)=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    const fixture=await start(page),id=await newTask(page,{files:[image,archive]});
    const member=await browser.newPage();
    try{
        await expect(page.locator('#tasks-comments-pagination')).toBeHidden();
        await expect(rootMedia(page)).toBeVisible();
        await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
        await expect(taskPanel(page,'attachments')).toBeHidden();
        await expect(taskTab(page,'attachments')).toContainText('2');
        await expect(rootMedia(page).locator('[data-attachment-id]')).toHaveCount(2);
        await expect(rootMedia(page).locator('.sn-post-extension')).toHaveText('ZIP');
        await expect(rootMedia(page)).toContainText(archive.name);
        await expect(page.locator('#tasks-detail-body img')).toHaveCount(0);
        await expect(page.locator('#tasks-detail-body')).toContainText('<img src=x onerror=alert(1)>');
        const ordering=await page.evaluate(()=>{
            const body=document.getElementById('tasks-detail-body'),media=document.getElementById('tasks-root-attachments');
            return Boolean(body.compareDocumentPosition(media)&Node.DOCUMENT_POSITION_FOLLOWING);
        });expect(ordering).toBe(true);
        await expect(page.locator('.v3-task-hero #tasks-root-attachments')).toHaveCount(1);
        await expect(taskPanel(page,'attachments').locator('#tasks-root-attachments')).toHaveCount(0);
        await expect(page.locator('#tasks-detail-hero-progress')).toHaveCount(0);
        expect(await page.locator('#tasks-attachments-list').count()).toBe(0);
        const data=await authoritative(page,id);expect(data.success).toBe(true);expect(data.task.attachments).toHaveLength(2);
        const attachment=data.task.attachments.find(row=>row.filename===image.name);
        const thumbnail=await page.request.get(origin+`/api/v1/projects/${await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID)}/tasks/${id}/attachments/${attachment.id}/thumbnail`);
        expect(thumbnail.status()).toBe(200);expect(thumbnail.headers()['content-type']).toMatch(/^image\/webp/);
        expect(thumbnail.headers()['cache-control']).toContain('no-store');
        await selectTaskTab(page,'discussion');
        await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2','PUT',{}));
        await login(member,2,fixture.folder);await open(member,id);
        await member.locator('#tasks-comment-input').fill('Reply 日本語 😀');
        await member.locator('#tasks-reply-media [data-post-images]').setInputFiles(animation);
        await expect(member.locator('#tasks-reply-media [data-pending-file]')).toHaveCount(1);
        await member.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
        await expect(replies(member)).toHaveCount(1);await expect(replies(page)).toHaveCount(1);
        await expect(page.locator('#tasks-comments-pagination')).toBeHidden();
        await expect(member.locator('#tasks-comments-pagination')).toBeHidden();
        await expect(taskTab(page,'attachments')).toContainText('3');
        await selectTaskTab(page,'attachments');
        await expect(taskPanel(page,'attachments').locator('[data-attachment-id]')).toHaveCount(3);
        await expect(page.locator('#tasks-reply-attachments > [data-task-post="root"] [data-attachment-id]')).toHaveCount(2);
        await expect(page.locator('#tasks-reply-attachments > :not([data-task-post="root"]) [data-attachment-id]')).toHaveCount(1);
        await expect(page.locator('#tasks-reply-attachments')).toContainText(animation.name);
        const downloaded=page.waitForEvent('download');
        await rootMedia(page).locator('[data-attachment-id]').filter({hasText:archive.name}).locator('.sn-post-attachment-open').click();
        const download=await downloaded;expect(download.suggestedFilename()).toMatch(/^Notes .*\.zip$/);
        expect(await fs.readFile(await download.path())).toEqual(archive.buffer);
        await selectTaskTab(page,'discussion');
        const reply=replies(member).first();await expect(reply).toContainText('Reply 日本語 😀');
        await expect(reply.locator('[data-media-type="image/gif"]')).toHaveCount(1);
        await expect(reply.locator('[data-media-type="image/gif"] img')).toHaveAttribute('src',/\/thumbnail$/);
        await reply.locator('[data-preview-attachment]').click();
        await expect(member.locator('dialog.sn-post-preview')).toBeVisible();
        await expect(member.locator('dialog.sn-post-preview .sn-image-viewport > img')).toHaveAttribute('src',/\/preview$/);
        await member.locator('.sn-post-preview-close').click();
        await expect(member.locator('dialog.sn-post-preview')).toBeHidden();
        // Playing a GIF is an explicit user action; initial cards use still derivatives.
        await expect(page.locator('#tasks-root-reactions')).toBeVisible();
        const rootThumb=page.locator('#tasks-root-reactions [data-reaction-primary]');
        await expect(rootThumb.locator('.sn-post-reaction-glyph svg')).toHaveCount(1);
        await expect(rootThumb.locator('.sn-post-reaction-glyph')).not.toContainText('👍');
        await rootThumb.click();await expect(rootThumb).toHaveAttribute('aria-pressed','true');
        await expect(rootThumb.locator('.sn-post-reaction-glyph svg')).toHaveCount(0);
        await expect(rootThumb.locator('.sn-post-reaction-glyph')).toContainText('👍');
        await member.locator('#tasks-root-reactions [data-reaction-primary]').click();
        await expect(member.locator('#tasks-root-reactions [data-reaction-primary]')).toHaveAttribute('aria-pressed','true');
        await expect.poll(async()=>{
            const current=await authoritative(page,id);return current.task.reactions.find(row=>row.reaction==='👍')?.count;
        }).toBe(2);
        // Live transport has already proved delivery. Freeze further hints for
        // the keyboard/geometry assertions so a replacement control cannot
        // receive the key intended for its just-removed predecessor.
        await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
        await member.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
        await open(page,id);await page.locator('#tasks-root-reactions [data-reaction-names]').hover();
        await expect(page.locator('#tasks-root-reactions [data-reaction-users]')).toContainText('fixture-admin');
        await expect(page.locator('#tasks-root-reactions [data-reaction-users]')).toContainText('fixture-member');
        await page.locator('#tasks-root-reactions [data-reaction-names]').focus();
        await expect(page.locator('#tasks-root-reactions [data-reaction-users]')).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(page.locator('#tasks-root-reactions [data-reaction-users]')).toBeHidden();
        await chooseReaction(replies(page).first(),'❤️');
        await expect(replies(page).first().locator('[data-reaction-primary]')).toHaveAttribute('aria-pressed','true');
        expect((await authoritative(page,id)).task.reactions.find(row=>row.reaction==='👍').count).toBe(2);
        for(const theme of ['light','dark'])for(const width of [1440,1280,390,320]){
            await page.setViewportSize({width,height:width<400?844:900});
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await selectTaskTab(page,'attachments');
            await expect(rootMedia(page)).toBeVisible();await expect(page.locator('#tasks-reply-attachments')).toBeVisible();
            await noOverflow(page);
            await page.screenshot({path:info.outputPath('attachments-'+theme+'-'+width+'.png'),animations:'disabled',fullPage:true});
            await selectTaskTab(page,'discussion');
            await page.locator('#tasks-root-reactions [data-reaction-names]').click();
            const names=page.locator('#tasks-root-reactions [data-reaction-users]');
            await expect(names).toBeVisible();
            const bounds=await names.boundingBox();expect(bounds.x).toBeGreaterThanOrEqual(0);
            expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1);
            await noOverflow(page);
            await page.screenshot({path:info.outputPath('names-'+theme+'-'+width+'.png'),animations:'disabled',fullPage:true});
            await page.keyboard.press('Escape');await expect(names).toBeHidden();
            await noOverflow(page);await page.screenshot({path:info.outputPath('posts-'+theme+'-'+width+'.png'),animations:'disabled',fullPage:true});
        }
        await rootThumb.click();await expect(rootThumb).toHaveAttribute('aria-pressed','false');
        expect((await authoritative(page,id)).task.reactions.find(row=>row.reaction==='👍').count).toBe(1);
        await expect(rootThumb.locator('.sn-post-reaction-glyph')).toContainText('👍');
        await expect(rootThumb.locator('.sn-post-reaction-glyph svg')).toHaveCount(0);
        expect(errors).toEqual([]);
    }finally{await member.close();}
});

test('root post files are compact below the text, download correctly and refresh after removal',async({page},info)=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));await start(page);
    const longArchive={...archive,name:'Review notes for the first chapter, dialogue style and terminology — '+('translation-quality-'.repeat(5))+'.zip'};
    const files=[image,animation,longArchive],id=await newTask(page,{title:'Attachments in the original post',files});
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    const section=page.locator('.v3-task-hero .v3-task-post-attachments');
    const heading=page.locator('#tasks-root-attachments-heading'),downloadAll=page.locator('#tasks-root-attachments-download');
    await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
    await expect(taskPanel(page,'attachments')).toBeHidden();await expect(section).toBeVisible();
    await expect(rootMedia(page).locator('[data-attachment-id]')).toHaveCount(3);await expect(heading).toContainText('3');
    expect(await page.evaluate(()=>Boolean(document.getElementById('tasks-detail-body').compareDocumentPosition(document.getElementById('tasks-root-attachments'))&Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
    const replyFile={name:'Reply review.txt',mimeType:'text/plain',buffer:Buffer.from('This file belongs to a reply, not the root archive')};
    await page.locator('#tasks-comment-input').fill('A reply with a separate file');
    await page.locator('#tasks-reply-media [data-post-files]').setInputFiles(replyFile);
    await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await expect(replies(page)).toHaveCount(1);await expect(taskTab(page,'attachments')).toContainText('4');
    const stored=await authoritative(page,id);expect(stored.task.attachments).toHaveLength(3);
    for(const file of files){
        const record=stored.task.attachments.find(row=>row.filename===file.name);expect(record).toBeTruthy();
        const tile=rootMedia(page).locator('[data-attachment-id="'+record.id+'"]');
        await expect(tile.locator('.sn-post-attachment-footer')).toHaveCount(1);
        await expect(tile.locator('.sn-post-filename')).toHaveText(file.name);
        await expect(tile.locator('.sn-post-filename')).toHaveAttribute('title',file.name);
        await expect(tile.locator('.sn-post-attachment-open')).toHaveAttribute('href',/\/content$/);
        await expect(tile.locator('.sn-post-attachment-open svg')).toHaveCount(1);
    }
    const zipRecord=stored.task.attachments.find(row=>row.filename===longArchive.name);
    const zipTile=rootMedia(page).locator('[data-attachment-id="'+zipRecord.id+'"]');
    await expect(zipTile.locator('.sn-post-extension')).toHaveText('ZIP');
    const singleEvent=page.waitForEvent('download');await zipTile.locator('.sn-post-attachment-open').click();
    const single=await singleEvent;expect(single.suggestedFilename()).toMatch(/\.zip$/);
    expect(await fs.readFile(await single.path())).toEqual(longArchive.buffer);
    await expect(downloadAll).toBeVisible();
    const batchEvent=page.waitForEvent('download');await downloadAll.click();const batch=await batchEvent;
    expect(batch.suggestedFilename()).toBe(`task_${id}_attachments.zip`);
    const packed=await archiveContents(await batch.path());expect(packed.corrupt).toBe(null);expect(packed.files).toHaveLength(3);
    expect(packed.files.map(file=>file.data).sort()).toEqual(files.map(file=>file.buffer.toString('base64')).sort());
    expect(packed.files.map(file=>path.extname(file.name)).sort()).toEqual(['.gif','.png','.zip']);
    for(const file of [image,animation]){
        const record=stored.task.attachments.find(row=>row.filename===file.name);
        const preview=rootMedia(page).locator('[data-attachment-id="'+record.id+'"] [data-preview-attachment]');
        await expect(preview.locator('img')).toHaveAttribute('src',/\/thumbnail$/);
        await preview.click();await expect(page.locator('dialog.sn-post-preview')).toBeVisible();
        await expect(page.locator('dialog.sn-post-preview .sn-image-viewport > img')).toHaveAttribute('src',/\/preview$/);
        await page.locator('.sn-post-preview-close').click();await expect(page.locator('dialog.sn-post-preview')).toBeHidden();
    }
    for(const theme of ['light','dark'])for(const width of [1440,1280,390,320]){
        await page.setViewportSize({width,height:width<400?844:900});
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await noOverflow(page);await noInnerTaskScroll(page);await expect(rootMedia(page)).toBeVisible();
        for(const tile of await rootMedia(page).locator('[data-attachment-id]').all()){
            const bounds=await tile.boundingBox(),preview=await tile.locator('.sn-post-attachment-preview').boundingBox();
            expect(bounds.width,'files stay compact beside the post').toBeLessThanOrEqual(180);
            expect(preview.height,'post images use small thumbnails').toBeLessThanOrEqual(96);
            expect(await tile.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
            const download=tile.locator('.sn-post-attachment-open');await download.scrollIntoViewIfNeeded();
            if(width<400){const target=await download.boundingBox();expect(target.width).toBeGreaterThanOrEqual(44);expect(target.height).toBeGreaterThanOrEqual(44);}
        }
        await page.evaluate(()=>scrollTo(0,0));
        await page.screenshot({path:info.outputPath('root-files-'+theme+'-'+width+'.png'),animations:'disabled',fullPage:true});
    }
    for(let index=0;index<files.length;index++){
        const record=stored.task.attachments.find(row=>row.filename===files[index].name);
        await handleDialogs(page,dialog=>dialog.accept(),{once:true});
        await rootMedia(page).locator('[data-delete-attachment="'+record.id+'"]').click();
        const remaining=files.length-index-1;
        await expect(rootMedia(page).locator('[data-attachment-id]')).toHaveCount(remaining);
        expect((await authoritative(page,id)).task.attachments).toHaveLength(remaining);
        await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
        await expect(taskTab(page,'attachments')).toContainText(String(remaining+1));
        if(remaining)await expect(heading).toContainText(String(remaining));else await expect(section).toBeHidden();
        await selectTaskTab(page,'attachments');
        await expect(taskPanel(page,'attachments').locator('[data-attachment-id]')).toHaveCount(remaining+1);
        await selectTaskTab(page,'discussion');
    }
    await expect(replies(page).first().locator('[data-attachment-id]')).toHaveCount(1);
    await handleDialogs(page,dialog=>dialog.accept(),{once:true});
    await replies(page).first().locator('[data-delete-attachment]').click();
    await expect(replies(page).first().locator('[data-attachment-id]')).toHaveCount(0);
    await expect(page.locator('#tasks-detail-attachment-count')).toHaveText('0');await expect(section).toBeHidden();
    await selectTaskTab(page,'attachments');await expect(taskPanel(page,'attachments').locator('[data-attachment-id]')).toHaveCount(0);
    const comments=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id+'/comments'),id);
    expect(comments.comments[0].attachments).toEqual([]);expect(errors).toEqual([]);clearDialogHandlers(page);
});

test('new post composer inserts emoji at the caret and removes files before atomic submit',async({page},info)=>{
    await start(page);await page.locator('#tasks-new-btn').click();await page.locator('#tasks-new-title').fill('Composer keyboard');
    for(const selector of ['[data-media-emoji]','[data-media-add]']){
        const tool=page.locator('#tasks-new-media '+selector);await expect(tool.locator('svg')).toHaveCount(1);
        expect(await tool.getAttribute('aria-label')).toBeTruthy();
    }
    const body=page.locator('#tasks-new-body');await body.fill('BeforeAfter');
    await body.evaluate(node=>{node.focus();node.setSelectionRange(6,6);});
    await page.locator('#tasks-new-media [data-media-emoji]').click();
    await page.locator('#tasks-new-media [data-emoji="😀"]').click();
    await expect(body).toHaveValue('Before😀After');
    await page.locator('#tasks-new-media [data-post-files]').setInputFiles([image,archive]);
    await expect(page.locator('#tasks-new-media [data-pending-file]')).toHaveCount(2);
    for(const theme of ['light','dark']){
        await page.setViewportSize({width:320,height:844});
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        for(const selector of ['#tasks-new-view','#tasks-new-media']){
            expect(await page.locator(selector).evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        }
        await page.screenshot({path:info.outputPath('composer-'+theme+'-320.png'),animations:'disabled',fullPage:true});
    }
    await page.locator('#tasks-new-media [data-remove-file="1"]').focus();await page.keyboard.press('Enter');
    await expect(page.locator('#tasks-new-media [data-pending-file]')).toHaveCount(1);
    await page.locator('#tasks-new-view .tasks-form-actions .btn-editor-primary').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('Composer keyboard');
    await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
    await expect(rootMedia(page).locator('[data-attachment-id]')).toHaveCount(1);
    await expect(page.locator('#tasks-detail-body')).toHaveText('Before😀After');
    await expect(page.locator('#tasks-reply-media [data-pending-file]')).toHaveCount(0);
});

test('lost reply acknowledgement preserves the draft and retries one post with its original image',async({page})=>{
    await start(page);const id=await newTask(page,{title:'Lost acknowledgement'});
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    const commandIds=[];let calls=0;
    await page.route(new RegExp('/tasks/'+id+'/comments$'),async route=>{
        if(route.request().method()!=='POST')return route.fallback();
        commandIds.push(route.request().postData().match(/"operation_id":"([^"]+)"/)[1]);calls++;
        if(calls===1){await route.fetch();return route.abort('failed');}return route.continue();
    });
    const text='Keep this draft 😀',input=page.locator('#tasks-comment-input');
    await input.fill(text);await page.locator('#tasks-reply-media [data-post-files]').setInputFiles(image);
    const send=page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]');
    await send.click();await expect(send).toBeEnabled();await expect(input).toHaveValue(text);
    await expect(page.locator('#tasks-reply-media [data-pending-file]')).toHaveCount(1);
    expect((await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id+'/comments'),id)).total).toBe(1);
    await send.click();await expect(replies(page)).toHaveCount(1);await expect(input).toHaveValue('');
    await expect(page.locator('#tasks-reply-media [data-pending-file]')).toHaveCount(0);
    expect(calls).toBe(2);expect(commandIds[0]).toBe(commandIds[1]);
    const data=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id+'/comments'),id);
    expect(data.total).toBe(1);expect(data.comments[0].attachments).toHaveLength(1);
    const project=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID),attachment=data.comments[0].attachments[0];
    const download=await page.request.get(origin+`/api/v1/projects/${project}/tasks/${id}/attachments/${attachment.id}/content`);
    expect(download.status()).toBe(200);expect(await download.body()).toEqual(png);
});

test('linked dialogue appears beside the title and remains keyboard navigable',async({page})=>{
    await start(page);const entry=await page.evaluate(()=>scriptNekoTestHTTP.current());
    await page.evaluate(()=>ScriptNekoEditor.actions.openTaskFromEntry());
    await page.locator('#tasks-new-title').fill('Related dialogue');await page.locator('#tasks-new-body').fill('Review the source');
    await page.locator('#tasks-new-view .tasks-form-actions .btn-editor-primary').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('Related dialogue');
    await expect(page.locator('#tasks-detail-context-section')).toBeVisible();
    await expect(page.locator('#tasks-detail-hero-progress')).toHaveCount(0);
    await expect(page.locator('.v3-task-post-heading #tasks-detail-context-section')).toHaveCount(1);
    await expect(page.locator('.v3-task-details-card #tasks-detail-context-section')).toHaveCount(0);
    await page.locator('#tasks-detail-context').focus();await page.keyboard.press('Enter');
    await expect(page.locator('#tgt-ta')).toBeVisible();
    expect((await page.evaluate(()=>scriptNekoTestHTTP.current())).id).toBe(entry.id);
});

test('one reaction control offers a hover, keyboard and real touch picker',async({page,browser},info)=>{
    const fixture=await start(page),id=await newTask(page,{title:'Reaction picker'});
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    const region=page.locator('#tasks-root-reactions'),primary=region.locator('[data-reaction-primary]');
    const picker=region.locator('[data-reaction-picker]');
    await expect(primary).toHaveCount(1);await expect(primary).toHaveAttribute('aria-haspopup','menu');
    await expect(picker).toBeHidden();await expect(picker.locator('[data-reaction-option]')).toHaveCount(8);
    await expect(primary.locator('.sn-post-reaction-glyph svg')).toHaveCount(1);
    await primary.hover();await expect(picker).toBeVisible();
    expect(await picker.evaluate(node=>node.matches(':popover-open'))).toBe(true);
    await primary.focus();await page.keyboard.press('Escape');await expect(picker).toBeHidden();
    await primary.press('ArrowDown');await expect(picker).toBeVisible();
    await page.keyboard.press('End');await expect(picker.locator('[data-reaction-option="🙏"]')).toBeFocused();
    await page.keyboard.press('Home');await expect(picker.locator('[data-reaction-option="👍"]')).toBeFocused();
    await page.keyboard.press('ArrowRight');await expect(picker.locator('[data-reaction-option="❤️"]')).toBeFocused();
    await page.keyboard.press('Enter');await expect(primary).toHaveAttribute('aria-pressed','true');
    await expect(primary).toBeFocused();await expect(picker).toBeHidden();
    expect((await authoritative(page,id)).task.reactions.map(row=>row.reaction)).toEqual(['❤️']);
    await primary.press('Enter');await expect(primary).toHaveAttribute('aria-pressed','false');
    expect((await authoritative(page,id)).task.reactions).toEqual([]);
    await expect(primary.locator('.sn-post-reaction-glyph svg')).toHaveCount(1);
    const context=await browser.newContext({viewport:{width:320,height:844},hasTouch:true,isMobile:true});
    const phone=await context.newPage();
    try{
        await login(phone,1,fixture.folder);await phone.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());await open(phone,id);
        const touchRegion=phone.locator('#tasks-root-reactions'),touchPrimary=touchRegion.locator('[data-reaction-primary]');
        for(const [theme,emoji] of [['light','🎉'],['dark','🙏']]){
            await phone.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await touchPrimary.tap();await expect(touchRegion.locator('[data-reaction-picker]')).toBeVisible();
            const box=await touchRegion.locator('[data-reaction-picker]').boundingBox();
            expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(321);
            await touchRegion.locator('[data-reaction-option="'+emoji+'"]').tap();
            await expect(touchPrimary).toHaveAttribute('aria-pressed','true');
            await expect(touchRegion.locator('[data-reaction-picker]')).toBeHidden();
            expect((await authoritative(phone,id)).task.reactions.map(row=>row.reaction)).toEqual([emoji]);
            await noOverflow(phone);await phone.screenshot({path:info.outputPath('reaction-touch-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
    }finally{await context.close();}
});

test('reply mentions search current participants, insert at the caret and notify only eligible recipients',async({page,browser},info)=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    const fixture=await start(page),id=await newTask(page,{title:'Mention participants',body:'Scoped team discussion'});
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    const toggle=surface=>surface.locator('#tasks-reply-media [data-media-mention]');
    const picker=surface=>surface.locator('#tasks-reply-media [data-mention-panel]');
    const search=surface=>picker(surface).locator('[data-mention-search]');
    const options=surface=>picker(surface).locator('[data-mention-user]');
    const alerts=surface=>surface.evaluate(()=>scriptNekoApi.request('/api/v1/notifications'));
    await toggle(page).click();await expect(picker(page)).toBeVisible();
    await search(page).fill('fixture-member');await expect(options(page)).toHaveCount(0);
    await search(page).press('Escape');await expect(picker(page)).toBeHidden();
    await expect(page.locator('#tasks-comment-input')).toBeFocused();
    await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2','PUT',{}));
    const inactive=await page.evaluate(()=>scriptNekoApi.request('/api/v1/users/2/activation',{method:'PUT',json:{active:false}}));
    expect(inactive.is_active).toBe(false);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());await open(page,id);
    const workflowMembers=await page.evaluate(()=>scriptNekoTestHTTP.request('/workflow/members'));
    expect(workflowMembers.users.find(user=>user.id===2)).toMatchObject({username:'fixture-member'});
    expect(Boolean(workflowMembers.users.find(user=>user.id===2).is_active)).toBe(false);
    await toggle(page).click();await expect(picker(page)).toBeVisible();
    await search(page).fill('fixture-member');await expect(options(page)).toHaveCount(0);
    await search(page).press('Escape');await expect(picker(page)).toBeHidden();
    const active=await page.evaluate(()=>scriptNekoApi.request('/api/v1/users/2/activation',{method:'PUT',json:{active:true}}));
    expect(active.is_active).toBe(true);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());await open(page,id);
    const member=await browser.newPage(),phoneContext=await browser.newContext({viewport:{width:320,height:844},hasTouch:true,isMobile:true});
    const phone=await phoneContext.newPage();phone.on('pageerror',error=>errors.push(error.message));
    try{
        await login(member,2,fixture.folder);await member.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
        expect((await alerts(member)).notifications.filter(row=>row.task_id===id)).toHaveLength(0);
        await login(phone,1,fixture.folder);await phone.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());await open(phone,id);
        const project=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
        const keyboardInput=page.locator('#tasks-comment-input');
        await keyboardInput.fill('');await keyboardInput.focus();
        await keyboardInput.dispatchEvent('compositionstart');await page.keyboard.insertText('@mem');
        await expect(picker(page)).toBeHidden();await expect(keyboardInput).toHaveValue('@mem');
        await keyboardInput.dispatchEvent('keydown',{key:'Enter',code:'Enter',isComposing:true,keyCode:229,bubbles:true});
        await expect(keyboardInput).toHaveValue('@mem');await expect(replies(page)).toHaveCount(0);
        await keyboardInput.dispatchEvent('compositionend');await expect(picker(page)).toBeVisible();
        await keyboardInput.dispatchEvent('keydown',{key:'Enter',code:'Enter',isComposing:true,keyCode:229,bubbles:true});
        await expect(keyboardInput).toHaveValue('@mem');await expect(picker(page)).toBeVisible();
        await keyboardInput.press('Home');await expect(picker(page)).toBeHidden();await expect(keyboardInput).toHaveValue('@mem');
        await keyboardInput.fill('Before @mem');await expect(picker(page)).toBeVisible();
        await keyboardInput.press('ArrowLeft');await expect(picker(page)).toBeHidden();await expect(keyboardInput).toHaveValue('Before @mem');
        await keyboardInput.fill('Before @mem');await expect(picker(page)).toBeVisible();
        await keyboardInput.evaluate(node=>node.setSelectionRange(0,0));await expect(picker(page)).toBeHidden();
        await expect(keyboardInput).toHaveValue('Before @mem');await expect(replies(page)).toHaveCount(0);
        let count=0;
        for(const surface of [page,phone])for(const theme of ['light','dark']){
            await surface.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            const input=surface.locator('#tasks-comment-input');await input.fill('Before After');
            await input.evaluate(node=>{node.focus();node.setSelectionRange(7,7);});
            if(surface===phone)await toggle(surface).tap();
            else if(theme==='dark')await surface.keyboard.insertText('@mem');
            else await toggle(surface).click();
            await expect(picker(surface)).toBeVisible();expect(await picker(surface).evaluate(node=>node.matches(':popover-open'))).toBe(true);
            await search(surface).fill('No such participant');await expect(options(surface)).toHaveCount(0);
            await search(surface).fill('member');const option=picker(surface).locator('[data-mention-user="2"]');
            await expect(options(surface)).toHaveCount(1);await expect(option).toContainText('fixture-member');
            const rect=await picker(surface).boundingBox(),width=surface.viewportSize().width;
            expect(rect.x).toBeGreaterThanOrEqual(0);expect(rect.x+rect.width).toBeLessThanOrEqual(width+1);
            await surface.screenshot({path:info.outputPath('mention-picker-'+width+'-'+theme+'.png'),animations:'disabled',fullPage:surface===phone});
            if(surface===phone)await option.tap();else {
                await search(surface).press('ArrowDown');await expect(search(surface)).toBeFocused();
                await expect(option).toHaveAttribute('aria-selected','true');
                await expect(search(surface)).toHaveAttribute('aria-activedescendant',await option.getAttribute('id'));
                await search(surface).press('Enter');
            }
            const expected='Before @"fixture-member" After';await expect(input).toHaveValue(expected);
            await expect(input).toBeFocused();await expect(picker(surface)).toBeHidden();
            expect(await input.evaluate(node=>[node.selectionStart,node.selectionEnd])).toEqual([expected.indexOf('After'),expected.indexOf('After')]);
            await input.press('End');await surface.keyboard.insertText(' @"fixture-admin" @"fixture-member"');
            const posted=expected+' @"fixture-admin" @"fixture-member"';
            await surface.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();count++;
            await expect(replies(surface)).toHaveCount(count);await expect(replies(surface).last()).toContainText(posted);
            await expect(surface.locator('#tasks-comments-pagination')).toBeHidden();
            const notifications=(await alerts(member)).notifications.filter(row=>row.task_id===id);
            expect(notifications).toHaveLength(count);
            expect(notifications[0]).toMatchObject({target_kind:'task',task_id:id,project_id:project,from_user_id:1,target_available:true});
            expect(notifications[0].message).toContain('fixture-member');
            expect((await alerts(surface)).notifications.filter(row=>row.task_id===id)).toHaveLength(0);
            const saved=await surface.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id+'/comments'),id);
            expect(saved.comments.at(-1).body).toBe(posted);
        }
        await page.evaluate(()=>scriptNekoApi.request('/api/v1/projects/'+scriptNekoTestHTTP.config().PROJECT_ID+'/members/2',{method:'DELETE',responseType:'empty'}));
        await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());await open(page,id);
        await toggle(page).click();await expect(picker(page)).toBeVisible();
        await search(page).fill('fixture-member');await expect(options(page)).toHaveCount(0);
        await search(page).press('Escape');await expect(picker(page)).toBeHidden();
        const revokedAlerts=(await alerts(member)).notifications.filter(row=>row.task_id===id).map(row=>row.id);
        await page.locator('#tasks-comment-input').fill('Revoked @"fixture-member" @"fixture-admin"');
        await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
        await expect(replies(page)).toHaveCount(count+1);
        expect((await alerts(member)).notifications.filter(row=>row.task_id===id).map(row=>row.id)).toEqual(revokedAlerts);
        expect((await alerts(page)).notifications.filter(row=>row.task_id===id)).toHaveLength(0);
        expect(errors).toEqual([]);
    }finally{await member.close();await phoneContext.close();}
});

test('editing a task atomically adds original files and retries one command after a lost acknowledgement',async({page},info)=>{
    await start(page);const id=await newTask(page,{title:'Edit media acknowledgement',body:'Initial task'});
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    const commandIds=[];let calls=0;
    await page.route(new RegExp('/tasks/'+id+'$'),async route=>{
        if(route.request().method()!=='PATCH')return route.fallback();
        expect(route.request().headers()['content-type']).toContain('multipart/form-data');
        commandIds.push(route.request().postData().match(/"operation_id":"([^"]+)"/)[1]);calls++;
        if(calls===1){await route.fetch();return route.abort('failed');}return route.continue();
    });
    await page.locator('#tasks-detail-edit-btn').click();
    const body=page.locator('#tasks-edit-body'),save=page.locator('#tasks-edit-save');
    await body.fill('Edited task 😀');await page.locator('#tasks-edit-media [data-post-files]').setInputFiles([image,archive]);
    await expect(page.locator('#tasks-edit-media [data-pending-file]')).toHaveCount(2);
    for(const theme of ['light','dark']){
        await page.setViewportSize({width:320,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        expect(await page.locator('#tasks-edit-view .sn-task-form-dialog').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath('edit-media-'+theme+'-320.png'),fullPage:true,animations:'disabled'});
    }
    await save.click();await expect(save).toBeEnabled();await expect(body).toHaveValue('Edited task 😀');
    await expect(page.locator('#tasks-edit-media [data-pending-file]')).toHaveCount(2);
    const committed=await authoritative(page,id);expect(committed.task.body).toBe('Edited task 😀');expect(committed.task.attachments).toHaveLength(2);
    await save.click();await expect(page.locator('#tasks-edit-view')).toBeHidden();
    await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
    await expect(rootMedia(page).locator('[data-attachment-id]')).toHaveCount(2);
    await expect(page.locator('#tasks-detail-body')).toHaveText('Edited task 😀');
    expect(calls).toBe(2);expect(commandIds[0]).toBe(commandIds[1]);
    const data=await authoritative(page,id);expect(data.task.attachments).toHaveLength(2);
    const project=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
    for(const original of [image,archive]){
        const attachment=data.task.attachments.find(row=>row.filename===original.name);expect(attachment).toBeTruthy();
        const download=await page.request.get(origin+`/api/v1/projects/${project}/tasks/${id}/attachments/${attachment.id}/content`);
        expect(download.status()).toBe(200);expect(await download.body()).toEqual(original.buffer);
    }
    await page.setViewportSize({width:1280,height:720});await noOverflow(page);
    await rootMedia(page).scrollIntoViewIfNeeded();
    await expect(rootMedia(page)).toBeInViewport({ratio:0.99});
    await expect(page.locator('.v3-task-hero #tasks-root-attachments')).toHaveCount(1);
    await expect(taskPanel(page,'attachments').locator('#tasks-root-attachments')).toHaveCount(0);
    await page.screenshot({path:info.outputPath('edited-media-1280.png'),animations:'disabled'});
});

test('an edit revision conflict preserves text and staged files until an explicit reload',async({page})=>{
    await start(page);const id=await newTask(page,{title:'Edit conflict',body:'Original body'});
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    await page.locator('#tasks-detail-edit-btn').click();await page.locator('#tasks-edit-body').fill('Local unsaved edit');
    await page.locator('#tasks-edit-media [data-post-files]').setInputFiles(image);
    const concurrent=await page.evaluate(async id=>{
        const latest=await scriptNekoTestHTTP.request('/tasks/'+id);
        return scriptNekoTestHTTP.request('/tasks/'+id,'PATCH',{body:'Concurrent edit',expected_revision:latest.task.revision,operation_id:scriptNekoApi.operationId()});
    },id);expect(concurrent.success).toBe(true);
    await page.locator('#tasks-edit-save').click();await expect(page.locator('#tasks-edit-reload')).toBeVisible();
    await expect(page.locator('#tasks-edit-body')).toHaveValue('Local unsaved edit');
    await expect(page.locator('#tasks-edit-media [data-pending-file]')).toHaveCount(1);
    expect((await authoritative(page,id)).task.attachments).toEqual([]);
    await handleDialogs(page,dialog=>dialog.dismiss(),{once:true});await page.locator('#tasks-edit-reload').click();
    await expect(page.locator('.sn-confirm-dialog[open]')).toHaveCount(0);
    await expect(page.locator('#tasks-edit-body')).toHaveValue('Local unsaved edit');
    await expect(page.locator('#tasks-edit-media [data-pending-file]')).toHaveCount(1);
    await handleDialogs(page,dialog=>dialog.accept(),{once:true});await page.locator('#tasks-edit-reload').click();
    await expect(page.locator('#tasks-edit-body')).toHaveValue('Concurrent edit');
    await expect(page.locator('#tasks-edit-media [data-pending-file]')).toHaveCount(0);
    await page.locator('#tasks-edit-body').fill('Resolved local edit');
    await page.locator('#tasks-edit-media [data-post-files]').setInputFiles(image);await page.locator('#tasks-edit-save').click();
    await expect(page.locator('#tasks-edit-view')).toBeHidden();
    await expect(rootMedia(page).locator('[data-attachment-id]')).toHaveCount(1);
    const persisted=await authoritative(page,id);expect(persisted.task.body).toBe('Resolved local edit');expect(persisted.task.attachments).toHaveLength(1);
    clearDialogHandlers(page);
});


test('the image action accepts JPG PNG and GIF while the separate attachment action still accepts ZIP',async({page})=>{
    await start(page);await page.locator('#tasks-new-btn').click();await page.locator('#tasks-new-title').fill('Image picker formats');
    const media=page.locator('#tasks-new-media'),picker=media.locator('[data-post-images]');
    await expect(media.locator('[data-media-images]')).toHaveAttribute('aria-label','Add JPG/PNG/GIF images');await expect(media.locator('[data-media-images] svg')).toHaveCount(1);
    await expect(picker).toHaveAttribute('accept','image/jpeg,image/png,image/gif,.jpg,.jpeg,.png,.gif');
    await picker.setInputFiles(archive);await expect(media.locator('[data-pending-file]')).toHaveCount(0);await expect(media.locator('.sn-post-media-status')).toHaveText('Choose JPG, PNG or GIF images.');
    const jpeg={name:'localized.jpg',mimeType:'image/jpeg',buffer:Buffer.from('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAMABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDzSiiivpT7A//Z','base64')};
    await picker.setInputFiles([image,jpeg,animation]);await expect(media.locator('[data-pending-file]')).toHaveCount(3);await expect(media.locator('[data-pending-file] img')).toHaveCount(2);
    await media.locator('[data-post-files]').setInputFiles(archive);await expect(media.locator('[data-pending-file]')).toHaveCount(4);
    await page.locator('#tasks-new-view .tasks-form-actions .btn-editor-primary').click();await expect(page.locator('#tasks-detail-title')).toHaveText('Image picker formats');
    const id=Number(new URL(page.url()).hash.match(/task=(\d+)/)?.[1]),saved=await authoritative(page,id);expect(saved.task.attachments.filter(file=>file.is_image).map(file=>file.media_type).sort()).toEqual(['image/gif','image/jpeg','image/png']);expect(saved.task.attachments.find(file=>file.filename===archive.name).is_image).toBe(false);await expect(rootMedia(page).locator('[data-attachment-id]')).toHaveCount(4);
    const downloaded=page.waitForEvent('download');await rootMedia(page).locator('[data-attachment-id]').filter({hasText:archive.name}).locator('.sn-post-attachment-open').click();expect(await fs.readFile(await (await downloaded).path())).toEqual(archive.buffer);
});
