'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
async function start(page,width,theme){
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.setViewportSize({width,height:844});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_batch',{method:'POST',json:{}}));expect(fixture.folder).toMatch(/^BatchFixture/);
    await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(theme=>{I18N.setLang('en');document.documentElement.dataset.theme=theme;},theme);
    await chooseFile(page,'a.json');await expect(page.locator('#dlg-counter')).toHaveText('1 / 2');
    const png=await page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=1000;canvas.height=600;
        const draw=canvas.getContext('2d');draw.fillStyle='#6954b7';draw.fillRect(0,0,1000,600);draw.fillStyle='#dcd3ff';draw.fillRect(100,100,800,400);
        return canvas.toDataURL('image/png').split(',')[1];});
    return {png,errors};
}
async function centered(page,owner){
    const dialog=await owner.boundingBox(),stage=owner.locator('.sn-image-viewport'),bounds=await stage.boundingBox(),image=await stage.locator('img').boundingBox();
    expect(dialog.x).toBeGreaterThanOrEqual(0);expect(dialog.y).toBeGreaterThanOrEqual(0);
    const size=page.viewportSize();expect(dialog.x+dialog.width).toBeLessThanOrEqual(size.width+1);expect(dialog.y+dialog.height).toBeLessThanOrEqual(size.height+1);
    expect(Math.abs(dialog.x+dialog.width/2-size.width/2)).toBeLessThan(1);
    expect(Math.abs(dialog.y+dialog.height/2-size.height/2)).toBeLessThan(1);
    expect(Math.abs(image.x+image.width/2-bounds.x-bounds.width/2)).toBeLessThan(1);
    expect(Math.abs(image.y+image.height/2-bounds.y-bounds.height/2)).toBeLessThan(1);
    expect(image.width).toBeGreaterThan(0);expect(image.width).toBeLessThanOrEqual(bounds.width+1);expect(image.height).toBeLessThanOrEqual(bounds.height+1);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
}
async function exercise(page,owner,width){
    const stage=owner.locator('.sn-image-viewport'),image=stage.locator('img');await expect(image).toHaveJSProperty('naturalWidth',1000);
    await centered(page,owner);const original=await image.boundingBox();
    await owner.locator('[data-image-action="in"]').click();await expect.poll(async()=>Math.round((await image.boundingBox()).width)).toBe(Math.round(original.width*1.5));
    const before=await image.boundingBox(),area=await stage.boundingBox();
    await page.mouse.move(area.x+area.width/2,area.y+area.height/2);await page.mouse.down();await page.mouse.move(area.x+area.width/2+50,area.y+area.height/2);await page.mouse.up();
    expect((await image.boundingBox()).x-before.x).toBeGreaterThan(40);
    await owner.locator('[data-image-action="fit"]').click();await centered(page,owner);
    await stage.focus();await page.keyboard.press('+');expect((await image.boundingBox()).width).toBeGreaterThan(original.width);await page.keyboard.press('0');await centered(page,owner);
    if(width>600){await page.mouse.move(area.x+area.width/2,area.y+area.height/2);await page.mouse.wheel(0,-180);
        await expect.poll(async()=>(await image.boundingBox()).width).toBeGreaterThan(original.width);await owner.locator('[data-image-action="fit"]').click();
    }else{
        const session=await page.context().newCDPSession(page),x=area.x+area.width/2,y=area.y+area.height/2;
        const points=span=>[{id:1,x:x-span,y},{id:2,x:x+span,y}];
        try{await session.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:points(30)});
            await session.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:points(65)});
            await session.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
            await expect.poll(async()=>(await image.boundingBox()).width).toBeGreaterThan(original.width*1.8);
        }finally{await session.detach();}
        await owner.locator('[data-image-action="fit"]').click();
    }
    await centered(page,owner);
}
for(const [width,theme] of [[1280,'dark'],[390,'light']]){
    test('dialogue PNG supports zoom, pan, fit and clean reopening at '+width+'px',async({page},info)=>{
        const {png,errors}=await start(page,width,theme);
        const uploaded=await page.evaluate(async png=>{
            const entry=await scriptNekoTestHTTP.current(),body=new FormData(),bytes=Uint8Array.from(atob(png),value=>value.charCodeAt(0));
            body.append('file',new Blob([bytes],{type:'image/png'}),'dialogue-scene.png');body.append('operation_id',scriptNekoOperationId());
            return scriptNekoTestHTTP.request('/entries/'+entry.id+'/attachments','POST',null,{body});
        },png);expect(uploaded.success).toBe(true);
        await page.locator('#v2-tab-attach').click();await expect(page.locator('#attach-list .attach-thumb-open')).toHaveCount(1);
        await page.locator('#attach-list .attach-thumb-open').click();const owner=page.locator('#attach-gallery-modal .attach-gallery-box');
        await exercise(page,owner,width);await page.screenshot({path:info.outputPath('dialogue-preview-'+width+'-'+theme+'.png')});
        await page.locator('#attach-gallery-modal .modal-close').click();await expect(page.locator('#attach-gallery-modal')).toBeHidden();
        await page.locator('#attach-list .attach-thumb-open').click();await expect(owner.locator('img')).toHaveJSProperty('naturalWidth',1000);await centered(page,owner);
        await owner.locator('[data-image-action="in"]').click();await expect(owner.locator('output')).toHaveText('150%');
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));await expect(page.locator('#attach-gallery-modal')).toBeHidden();
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));expect(errors).toEqual([]);
    });
    test('task PNG is centered and uses the same zoom controls at '+width+'px',async({page},info)=>{
        const {png,errors}=await start(page,width,theme);await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());
        await page.locator('#tasks-new-btn').click();await page.locator('#tasks-new-title').fill('Image preview fixture');await page.locator('#tasks-new-body').fill('A real PNG attachment.');
        await page.locator('#tasks-new-media [data-post-files]').setInputFiles({name:'task-scene.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
        await page.locator('#tasks-new-view .tasks-form-actions .btn-editor-primary').click();await expect(page.locator('#tasks-detail-title')).toHaveText('Image preview fixture');
        const open=page.locator('#tasks-root-attachments [data-preview-attachment]');await open.click();const owner=page.locator('dialog.sn-post-preview');
        await exercise(page,owner,width);await page.screenshot({path:info.outputPath('task-preview-'+width+'-'+theme+'.png')});
        await owner.locator('.sn-post-preview-close').click();await expect(owner).toBeHidden();await expect(open).toBeFocused();
        await open.click();await expect(owner.locator('img')).toHaveJSProperty('naturalWidth',1000);await centered(page,owner);
        await owner.locator('[data-image-action="in"]').click();await expect(owner.locator('output')).toHaveText('150%');
        await page.keyboard.press('Escape');await expect(owner).toBeHidden();expect(errors).toEqual([]);
    });
}
