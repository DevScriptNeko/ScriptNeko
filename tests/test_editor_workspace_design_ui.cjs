'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20315';
// Native scrollbar dragging must be observable, rather than tested by assigning
// scrollTop or using the mouse wheel (a different input path).
test.use({launchOptions:{ignoreDefaultArgs:['--hide-scrollbars']}});
async function dragNativeScrollbar(page,selector) {
  const scroller=page.locator(selector);await scroller.scrollIntoViewIfNeeded();
  const track=await scroller.evaluate(node=>{
    node.scrollTop=0;const r=node.getBoundingClientRect(),s=getComputedStyle(node);
    const gutter=node.offsetWidth-node.clientWidth-parseFloat(s.borderLeftWidth)-parseFloat(s.borderRightWidth);
    const thumb=Math.max(20,node.clientHeight*node.clientHeight/node.scrollHeight);
    return {gutter,overflow:node.scrollHeight-node.clientHeight,
      x:r.right-parseFloat(s.borderRightWidth)-gutter/2,y:r.top+node.clientTop+thumb/2,
      distance:Math.min(80,(node.clientHeight-thumb)/2)};
  });
  expect(track.gutter).toBeGreaterThan(0);expect(track.overflow).toBeGreaterThan(20);expect(track.distance).toBeGreaterThan(5);
  await page.mouse.move(track.x,track.y);await page.mouse.down();
  try {await page.mouse.move(track.x,track.y+track.distance,{steps:8});}finally{await page.mouse.up();}
  await expect.poll(()=>scroller.evaluate(node=>node.scrollTop)).toBeGreaterThan(5);
}
async function start(page,width=1440) {
  await page.setViewportSize({width,height:1000});
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).toBeVisible();await page.evaluate(()=>I18N.setLang('pl'));return errors;
}
async function highlightGeometry(page) {
  const geometry=await page.evaluate(()=>{
    const input=document.getElementById('tgt-ta'),backdrop=document.getElementById('tgt-backdrop');
    const a=getComputedStyle(input),b=getComputedStyle(backdrop),ar=input.getBoundingClientRect(),br=backdrop.getBoundingClientRect();
    const properties=['fontFamily','fontSize','lineHeight','letterSpacing','padding','boxSizing','textIndent','wordBreak','whiteSpace'];
    return {a:properties.map(key=>a[key]),b:properties.map(key=>b[key]),widths:[input.clientWidth,backdrop.clientWidth],
      bounds:[ar.x,ar.y,ar.width,ar.height,br.x,br.y,br.width,br.height]};
  });
  expect(geometry.a).toEqual(geometry.b);expect(geometry.widths[0]).toBe(geometry.widths[1]);
  for(let index=0;index<4;index++)expect(Math.abs(geometry.bounds[index]-geometry.bounds[index+4])).toBeLessThanOrEqual(1);
}
async function footerGeometry(page,info,label) {
  const geometry=await page.locator('.sn-dialogue-footer').evaluate(footer=>{
    const bounds=node=>{const r=node.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom};};
    const card=footer.closest('.sn-dialogue-card');
    const controls=Array.from(footer.querySelectorAll('button,a,summary,[role="button"]'))
      .filter(node=>node.getClientRects().length&&getComputedStyle(node).visibility!=='hidden')
      .map(node=>({name:node.id||node.textContent.trim(),...bounds(node)}));
    return {card:bounds(card),footer:bounds(footer),
      resources:bounds(document.querySelector('#v3-editor-panel .v2-tab-panel')),controls};
  });
  await info.attach(label,{body:Buffer.from(JSON.stringify(geometry,null,2)),contentType:'application/json'});
  expect(geometry.controls.length).toBeGreaterThan(0);
  for(const control of geometry.controls) {
    expect(control.top,control.name).toBeGreaterThanOrEqual(geometry.footer.top);
    expect(control.bottom,control.name).toBeLessThanOrEqual(geometry.footer.bottom+1);
    expect(control.bottom,control.name).toBeLessThanOrEqual(geometry.card.bottom+1);
    expect(control.left,control.name).toBeGreaterThanOrEqual(geometry.card.left);
    expect(control.right,control.name).toBeLessThanOrEqual(geometry.card.right+1);
  }
  expect(geometry.resources.top).toBeGreaterThanOrEqual(geometry.card.bottom);
}
for(const width of [1440,1280,390,320]) test(`approved editor layout at ${width}px preserves options, catalogue and highlight geometry`,async({page},info)=>{
  const errors=await start(page,width);
  for(const theme of ['light','dark']) {
    await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await highlightGeometry(page);
    await expect(page.getByRole('region',{name:await page.evaluate(()=>I18N.t('editor.resources')),exact:true})).toBeVisible();
    const fields=await page.evaluate(()=>{
      const target=document.getElementById('tgt-ta'),source=document.getElementById('src-ta');
      const a=target.getBoundingClientRect(),b=source.getBoundingClientRect();
      return {sameCard:target.closest('.sn-dialogue-card')===source.closest('.sn-dialogue-card'),
        targetBottom:a.bottom,sourceTop:b.top,targetLeft:a.left,sourceLeft:b.left,
        targetFont:parseFloat(getComputedStyle(target).fontSize),sourceFont:parseFloat(getComputedStyle(source).fontSize),
        fieldSwitches:document.querySelectorAll('.field-switch,.mobile-field-tabs').length};
    });
    expect(fields.sameCard).toBe(true);await expect(page.locator('#src-ta')).toBeVisible();
    if(width>=1025)await footerGeometry(page,info,'footer-'+theme+'-'+width);
    if(width<1025){
      expect(fields.sourceTop).toBeGreaterThan(fields.targetBottom);
      expect(Math.abs(fields.targetLeft-fields.sourceLeft)).toBeLessThanOrEqual(1);
      expect(fields.targetFont).toBeGreaterThanOrEqual(16);expect(fields.sourceFont).toBeGreaterThanOrEqual(16);
      expect(fields.fieldSwitches).toBe(0);
      for(const selector of ['#btn-prev','#btn-next','#mobile-options-toggle','#v2-tab-tm']) {
        expect((await page.locator(selector).boundingBox()).height).toBeGreaterThanOrEqual(44);
      }
    }
    await page.screenshot({path:info.outputPath('editor-'+theme+'-'+width+'.png'),fullPage:true});
  }
  if(width<1025) {
    await page.locator('#mobile-options-toggle').click();
    await expect(page.locator('#editor-options-dialog')).toBeVisible();
    await expect(page.locator('#editor-options-font')).toHaveText('18 px');
    await page.locator('#editor-options-dialog [onclick*="changeFontSize(1)"]').click();
    await expect(page.locator('#editor-options-font')).toHaveText('19 px');
    await page.locator('#editor-options-spellcheck').check();await expect(page.locator('#tgt-ta')).toHaveAttribute('spellcheck','true');
    await page.locator('#editor-options-tags').uncheck();await expect(page.locator('#tag-highlight-chk')).not.toBeChecked();
    await page.keyboard.press('Escape');await expect(page.locator('#editor-options-dialog')).toBeHidden();
  } else {
    await expect(page.locator('#mobile-options-toggle')).toBeHidden();
    await page.locator('.sn-dialogue-footer [onclick*="changeFontSize(1)"]').click();
    await expect(page.locator('#editor-options-font')).toHaveText('19 px');
  }
  if(width<1025)await page.locator('#mobile-files-toggle').click();
  await page.locator('#editor-file-search').fill('file-absent');await expect(page.locator('#file-list .file-item')).toHaveCount(0);
  await page.locator('#editor-file-search').fill('dialogue');await expect(page.locator('#file-list .file-item')).toHaveCount(1);
  await page.locator('#editor-file-search').fill('');
  if(width<1025)await page.keyboard.press('Escape');
  for(const pane of ['tm','glossary','ai','comments','history','attach']) {
    // Inline glossary is offered only when the current source contains a known term.
    if(pane==='glossary'&&!await page.locator('#v2-tab-glossary').isVisible())continue;
    await expect(page.locator('#v2-tab-'+pane)).toBeVisible();
    await page.locator('#v2-tab-'+pane).click();await expect(page.locator('#v2-tab-'+pane)).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#v2-pane-'+pane)).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    const resources=await page.locator('#v2-pane-'+pane).evaluate(node=>{
      const pane=node.getBoundingClientRect(),region=node.closest('[role="region"]').getBoundingClientRect();
      return {height:pane.height,withinRegion:pane.top>=region.top&&pane.bottom<=region.bottom+1,overflow:getComputedStyle(node).overflowY};
    });
    expect(resources.height).toBeGreaterThanOrEqual(width>=1025?100:150);
    expect(resources.withinRegion).toBe(true);expect(resources.overflow).toBe(pane==='glossary'?'hidden':'auto');
  }
  await page.locator('#btn-focus-mode').click();await expect(page.locator('#v3-sidebar')).toBeHidden();
  await expect(page.locator('#btn-next')).toBeVisible();await expect(page.locator('#v2-pane-attach')).toBeVisible();
  await expect(page.locator('#src-ta')).toBeVisible();await highlightGeometry(page);
  await page.locator('#focus-exit-btn').click();await expect(page.locator('body')).not.toHaveClass(/focus-mode/);
  if(width>=1025){
    await page.locator('#v3-sidebar-collapse').click();await expect(page.locator('html')).toHaveClass(/v3-sidebar-collapsed/);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await highlightGeometry(page);
    await page.screenshot({path:info.outputPath('editor-collapsed-'+width+'.png'),fullPage:true});
  }
  expect(errors).toEqual([]);
});
test('approved editor layout confines resources to the available desktop viewport',async({page},info)=>{
  const errors=await start(page,1440);
  for(const height of [1000,900,720,600]) {
    await page.setViewportSize({width:1440,height});
    const layout=await page.evaluate(()=>{
      const resource=document.querySelector('#v3-editor-panel .v2-tab-panel').getBoundingClientRect();
      const card=document.querySelector('.sn-dialogue-card').getBoundingClientRect();
      const scroller=document.querySelector('.dlg-body-scroll');
      return {pageHeight:document.documentElement.scrollHeight,resourceTop:resource.top,resourceBottom:resource.bottom,
        cardBottom:card.bottom,cardHeight:card.height,overflow:getComputedStyle(scroller).overflowY};
    });
    expect(layout.pageHeight).toBeLessThanOrEqual(height+1);
    expect(layout.cardHeight).toBeLessThan(430);
    expect(layout.resourceTop).toBeGreaterThanOrEqual(layout.cardBottom);
    if(height>=720)expect(layout.resourceBottom).toBeLessThanOrEqual(height);
    expect(layout.overflow).toBe('auto');
    await page.locator('.v2-tab-panel').scrollIntoViewIfNeeded();
    await expect(page.locator('#v2-tab-ai')).toBeInViewport();
    await page.locator('#v2-tab-ai').click();await page.locator('#btn-ai-translate').scrollIntoViewIfNeeded();
    await expect(page.locator('#btn-ai-translate')).toBeInViewport();
    await page.locator('#v2-tab-tm').click();
    await page.screenshot({path:info.outputPath('editor-viewport-'+height+'.png'),fullPage:true});
    await page.locator('.dlg-body-scroll').evaluate(node=>node.scrollTop=0);
  }
  await page.setViewportSize({width:1440,height:900});await page.locator('#btn-focus-mode').click();
  expect(await page.evaluate(()=>document.documentElement.scrollHeight)).toBeLessThanOrEqual(901);
  expect((await page.locator('.v2-tab-panel').boundingBox()).y+(await page.locator('.v2-tab-panel').boundingBox()).height).toBeLessThanOrEqual(900);
  await highlightGeometry(page);await page.locator('#focus-exit-btn').click();
  for(const width of [390,960]) {
    await page.setViewportSize({width,height:800});
    const panel=page.locator('.v2-tab-panel');await expect(panel).toBeVisible();
    expect((await panel.boundingBox()).height).toBeLessThanOrEqual(400);
    await page.locator('#v2-tab-comments').click();
    // Long content must remain reachable without making the resource card taller.
    await page.locator('#comments-list').evaluate(node=>{
      for(let index=0;index<20;index++){const p=document.createElement('p');p.textContent='Long comment '+index+' '+('tekst '.repeat(30));node.append(p);}
    });
    expect((await panel.boundingBox()).height).toBeLessThanOrEqual(400);
    await page.locator('#comment-input').scrollIntoViewIfNeeded();await expect(page.locator('#comment-input')).toBeInViewport();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  }
  expect(errors).toEqual([]);
});

test('approved editor layout keeps highlights aligned while typing, scrolling and resizing',async({page},info)=>{
  const errors=await start(page,1440),original=await page.locator('#tgt-ta').inputValue();
  await page.locator('#tag-highlight-chk').check();
  const text=Array.from({length:40},(_,index)=>`{color}Linia ${index+1}{/color} [wait] Długi dialog z polskimi znakami: ąęśćłóźż.`).join('\n');
  expect(await page.evaluate(text=>scriptNekoTestDOM.saveCurrent(text),text)).toBe(true);
  await expect(page.locator('#tgt-backdrop .hl-tag')).toHaveCount(120);
  for(const width of [1440,768,390]) {
    await page.setViewportSize({width,height:1000});await highlightGeometry(page);
    await page.locator('#src-ta').scrollIntoViewIfNeeded();await expect(page.locator('#src-ta')).toBeVisible();
    if(width<1025)expect(await page.evaluate(()=>document.getElementById('src-ta').getBoundingClientRect().top>document.getElementById('tgt-ta').getBoundingClientRect().bottom)).toBe(true);
    await page.locator('#tgt-ta').evaluate(node=>{node.scrollTop=100;node.dispatchEvent(new Event('scroll'));});
    expect(await page.evaluate(()=>document.getElementById('tgt-ta').scrollTop)).toBe(100);
    expect(await page.evaluate(()=>document.getElementById('tgt-backdrop').scrollTop)).toBe(100);
    // A native resize writes an inline height; the wrapper and highlight layer
    // must follow it without overlapping the controls below the field.
    await page.locator('#tgt-ta').evaluate(node=>node.style.height='410px');
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await highlightGeometry(page);
    const resized=await page.locator('#tgt-ta').evaluate(node=>({
      bottom:node.getBoundingClientRect().bottom,wrapBottom:node.parentElement.getBoundingClientRect().bottom,
      controlsTop:node.closest('.dlg-col').querySelector('.ta-row-controls').getBoundingClientRect().top
    }));
    expect(Math.abs(resized.bottom-resized.wrapBottom)).toBeLessThanOrEqual(1);
    expect(resized.controlsTop).toBeGreaterThanOrEqual(resized.bottom);
    await page.screenshot({path:info.outputPath('editor-typing-resize-'+width+'.png'),fullPage:true});
    await page.locator('#tgt-ta').evaluate(node=>node.style.height='190px');
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await highlightGeometry(page);
    await page.locator('#tgt-ta').evaluate(node=>node.style.removeProperty('height'));
    await highlightGeometry(page);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  }
  expect(await page.evaluate(original=>scriptNekoTestDOM.saveCurrent(original),original)).toBe(true);
  expect(errors).toEqual([]);
});

for(const width of [1440,390]) test(`approved editor layout renders populated resources and retains actions at ${width}px`,async({page},info)=>{
  const errors=await start(page,width);
  const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_ai',{method:'POST',json:{}}));
  await page.addInitScript(()=>{
    window.editorResourceFixtureSynced=false;
    document.addEventListener('editor:file-selected',event=>{
      if(event.detail.background)window.editorResourceFixtureSynced=true;
    });
  });
  await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await expect(page.locator('#tgt-ta')).toBeVisible();await expect(page.locator('#src-ta')).toHaveText('Hello');
  await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
  await expect.poll(()=>page.evaluate(()=>window.editorResourceFixtureSynced)).toBe(true);
  await page.evaluate(()=>I18N.setLang('pl'));
  // Seed through the canonical API; initial background document discovery can
  // still rebind the editor after its foreground readiness event.
  const seeded=await page.evaluate(async()=>{
    const entry=await scriptNekoTestHTTP.current();
    return scriptNekoTestHTTP.patch(entry,{changes:{target_text:'Cześć'},expected_revision:entry.revision,operation_id:scriptNekoApi.operationId()});
  });
  expect(seeded.success,JSON.stringify(seeded)).toBe(true);
  await page.reload();await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
  await expect.poll(()=>page.evaluate(()=>window.editorResourceFixtureSynced)).toBe(true);
  await expect(page.locator('#tgt-ta')).toHaveValue('Cześć');await expect(page.locator('#tgt-ta')).toBeVisible();
  // Present an unsaved value without starting autosave: the committed memory
  // must remain stable while this test inspects and applies its real card.
  await page.evaluate(()=>{
    document.getElementById('tgt-ta').value='Samodzielna wersja robocza';
    return ScriptNekoEditor.actions.refreshTM('Hello','Samodzielna wersja robocza');
  });
  await expect(page.locator('#tm-inline .tm-card')).toHaveCount(1);
  await expect(page.locator('#tm-inline .tm-tgt')).toHaveText('Cześć');
  await expect(page.locator('#tm-inline .tm-src')).toHaveText('Hello');
  await page.locator('#tm-inline .tm-card').click();await expect(page.locator('#tgt-ta')).toHaveValue('Cześć');
  expect(await page.evaluate(()=>scriptNekoTestDOM.saveCurrent('Druga wersja tłumaczenia'))).toBe(true);
  await page.locator('#v2-tab-ai').click();await page.locator('#editor-ai-provider').selectOption('phrasebook');
  await page.locator('#btn-ai-translate').click();await expect(page.locator('#ai-ta')).toHaveValue('Cześć');
  await expect(page.locator('#tgt-ta')).toHaveValue('Druga wersja tłumaczenia');
  await page.locator('#v2-tab-comments').click();
  for(const comment of ['Sprawdź ton tej wypowiedzi.','Dłuższy komentarz: '+('czytelny tekst '.repeat(20)),'Tekst literalny <img src=x onerror=alert(1)>']) {
    await page.locator('#comment-input').fill(comment);await page.locator('#v2-pane-comments [onclick="ScriptNekoEditor.actions.postComment()"] ').click();
    await expect(page.locator('#comments-list .comment-body').filter({hasText:comment})).toHaveCount(1);
  }
  await expect(page.locator('#comments-list img')).toHaveCount(0);
  await page.locator('#v2-tab-history').click();await expect(page.locator('#history-list .hist-item')).not.toHaveCount(0);
  await expect(page.locator('#history-list')).toContainText('Druga wersja tłumaczenia');
  await page.locator('#v2-tab-attach').click();
  const png=await page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=640;canvas.height=360;const ctx=canvas.getContext('2d');ctx.fillStyle='#8170db';ctx.fillRect(0,0,640,360);return canvas.toDataURL('image/png').split(',')[1];});
  await page.locator('#attach-file-input').setInputFiles({name:'resource-preview.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  await expect(page.locator('#draw-modal')).toBeVisible();await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();
  await expect(page.locator('#draw-modal')).toBeHidden();await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(1);
  for(const theme of ['light','dark']) {
    await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    // The workspace owns no exterior frame; each actual card keeps its own border.
    await expect(page.locator('.editor-main')).toHaveCSS('border-top-width','0px');
    await expect(page.locator('.editor-main')).toHaveCSS('box-shadow','none');
    for(const pane of ['tm','ai','comments','history','attach']) {
      await page.locator('#v2-tab-'+pane).click();const selected=page.locator('#v2-pane-'+pane);
      await expect(selected).toBeVisible();
      await selected.evaluate(node=>node.scrollTop=0);
      if(width>1024&&theme==='light'&&pane==='comments')await dragNativeScrollbar(page,'#v2-pane-comments');
      expect(await selected.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
      if(width>1024)expect(await page.evaluate(()=>document.documentElement.scrollHeight)).toBeLessThanOrEqual(1001);
      await page.locator('.v2-tab-panel').screenshot({path:info.outputPath('resources-'+pane+'-'+theme+'-'+width+'.png'),animations:'disabled'});
    }
  }
  await page.locator('.attach-thumb-open').click();await expect(page.locator('#attach-gallery-img')).toBeVisible();
  await page.keyboard.press('Escape');await expect(page.locator('#attach-gallery-modal')).toBeHidden();
  await page.locator('#v2-tab-ai').click();await page.locator('#btn-ai-copy').click();await expect(page.locator('#tgt-ta')).toHaveValue('Cześć');
  expect(errors).toEqual([]);
});

test('AI start preview cancels without a command and job details retain the inline history when closed',async({page},info)=>{
  const errors=await start(page,390);await projectTab(page,'translator');
  await expect(page.locator('#v3-translator-file-rows tr')).not.toHaveCount(0);
  let commands=0;page.on('request',request=>{if(new URL(request.url()).pathname==='/api/v1/job-queue/start'&&request.method()==='POST')commands++;});
  await page.locator('#v3-translator-primary').click();await expect(page.locator('#v3-translator-start-dialog')).toBeVisible();
  await expect(page.locator('#v3-translator-start-details')).toContainText('Fixture');
  await page.screenshot({path:info.outputPath('translator-start-mobile.png'),fullPage:true});
  await page.locator('#v3-translator-start-dialog [data-translator-start-cancel]').last().click();
  await expect(page.locator('#v3-translator-start-dialog')).toBeHidden();expect(commands).toBe(0);
  const row=page.locator('#v3-translator-file-rows tr').first();await row.locator('summary').click();
  await row.locator('[data-translation-logs]').click();await expect(page.locator('#v3-translator-job-dialog')).toBeVisible();
  await expect(page.locator('#v3-translator-job-dialog #v3-translator-log-file')).toBeVisible();
  await page.screenshot({path:info.outputPath('translator-job-mobile.png'),fullPage:true});
  await page.keyboard.press('Escape');await expect(page.locator('#v3-translator-job-dialog #v3-translator-logs-panel')).toHaveCount(0);
  await expect(page.locator('.v3-translator-insights #v3-translator-logs-panel')).toBeVisible();
  if(!await row.locator('details').evaluate(node=>node.open))await row.locator('summary').click();
  await row.locator('[data-translation-logs]').click();
  await page.locator('#v3-translator-job-actions [data-translation-file]').click();
  await expect(page.locator('#v3-editor-panel')).toBeVisible();await expect(page.locator('#v3-translator-job-dialog')).toBeHidden();
  expect(errors).toEqual([]);
});

test('project activity belongs to project tools and loads real events across desktop and mobile layouts',async({page},info)=>{
  const errors=await start(page,1440);
  const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_ai',{method:'POST',json:{}}));
  expect(fixture.folder).toMatch(/^AiFixture[a-f0-9]{8}$/);
  await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await chooseFile(page,'a.json');
  expect(await page.evaluate(()=>scriptNekoTestHTTP.request('/activity?limit=30&offset=0'))).toMatchObject({success:true,total:0,edits:[]});
  const writes=await page.evaluate(async()=>{
    const entry=await scriptNekoTestHTTP.current(),results=[];
    for(let index=0;index<31;index++)results.push(await scriptNekoTestHTTP.request('/entries/'+entry.id+'/comments','POST',{text:'Activity literal <'+index+'>',operation_id:scriptNekoApi.operationId()}));
    return results.map(result=>result.success);
  });expect(writes).toEqual(Array(31).fill(true));
  await expect(page.locator('#user-dropdown [onclick*="openHistoryPanel"]')).toHaveCount(0);
  await projectTab(page,'tasks');await expect(page.locator('#project-activity-btn')).toHaveCount(1);await page.locator('#project-activity-btn').click();
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
  await expect(page.locator('#history-edits-list .edit-card')).toHaveCount(30);
  await dragNativeScrollbar(page,'#history-panel');
  const more=page.locator('#history-panel .mobile-load-more');await expect(more).toBeVisible();
  const nextPage=page.waitForResponse(response=>{
    const url=new URL(response.url());return url.pathname.endsWith('/activity')&&url.searchParams.get('offset')==='30';
  });
  // Bringing the final control into view already triggers the activity owner's
  // infinite scroll. Wait for that real page instead of clicking a removed button.
  await more.scrollIntoViewIfNeeded();const nextResponse=await nextPage;
  expect(nextResponse.status()).toBe(200);
  expect(await nextResponse.json()).toMatchObject({success:true,total:31,edits:[expect.any(Object)]});
  await expect(page.locator('#history-edits-list .edit-card')).toHaveCount(31);await expect(more).toBeHidden();
  await expect(page.locator('#history-edits-list')).toContainText('Activity literal <0>');await expect(page.locator('#history-edits-list literal')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('editor-activity-desktop.png'),fullPage:true});
  await page.locator('.edit-card-file').first().click();await expect(page.locator('#history-panel')).toBeHidden();await expect(page.locator('#tgt-ta')).toBeVisible();
  for(const width of [390,320])for(const theme of ['light','dark']){
    await page.setViewportSize({width,height:900});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    await projectTab(page,'editor');await page.locator('#mobile-tools-toggle').click();
    const button=page.locator('#project-activity-btn');await expect(button).toBeVisible();
    expect(await button.evaluate(node=>{const box=node.getBoundingClientRect();return box.width>0&&box.height>=44&&box.left>=0&&box.right<=innerWidth+1;})).toBe(true);
    await button.click();await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
    await expect(page.locator('#mobile-tools-toggle')).toHaveAttribute('aria-expanded','false');
    await expect(page.locator('#history-panel')).toBeVisible();await expect(page.locator('#history-edits-list .edit-card')).toHaveCount(30);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('project-activity-'+width+'-'+theme+'.png'),fullPage:true});
    await page.locator('#history-panel [onclick*="closeHistoryPanel"]').click();await expect(page.locator('#history-panel')).toBeHidden();
  }
  await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2','PUT',null,{responseType:'empty'}));
  const access=await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2/roles','PUT',{roles:['editor']}));expect(access.roles).toEqual(['editor']);
  await page.request.get(origin+'/__fixture_login?user=2',{maxRedirects:0});expect((await page.goto(origin+'/editor/'+fixture.folder+'/')).status()).toBe(200);await page.evaluate(()=>scriptNekoTestDOM.ready());
  await expect(page.locator('#project-activity-btn')).toHaveCount(0);await expect(page.locator('#user-dropdown [onclick*="openHistoryPanel"]')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('attachment annotation and gallery fit both widths and confirmed deletion keeps its actual entry owner',async({page},info)=>{
  const errors=await start(page,390);await page.locator('#v2-tab-attach').click();
  const png=await page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=640;canvas.height=360;const ctx=canvas.getContext('2d');ctx.fillStyle='#8170db';ctx.fillRect(0,0,640,360);return canvas.toDataURL('image/png').split(',')[1];});
  await page.locator('#attach-file-input').setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  await expect(page.locator('#draw-modal')).toBeVisible();
  for(const width of [320,1440]) {
    await page.setViewportSize({width,height:1000});
    expect(await page.locator('#draw-modal .draw-modal-box').evaluate(node=>node.getBoundingClientRect().right<=innerWidth+1)).toBe(true);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('annotation-'+width+'.png'),fullPage:true});
  }
  await page.locator('#draw-tool-text').click();await page.locator('#draw-canvas').click({position:{x:30,y:30}});
  await page.locator('.draw-text-input').fill('Actual annotation');
  await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();await expect(page.locator('#draw-modal')).toBeHidden();
  await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(1);await page.locator('.attach-thumb-open').click();
  await expect(page.locator('#attach-gallery-img')).toBeVisible();
  await page.setViewportSize({width:320,height:900});await page.screenshot({path:info.outputPath('attachment-gallery-mobile.png'),fullPage:true});
  await page.locator('.attach-gallery-delete').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();
  await page.locator('.sn-confirm-dialog .sn-dialog-actions button').first().click();await expect(page.locator('#attach-gallery-modal')).toBeVisible();
  await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(1);
  await page.locator('.attach-gallery-delete').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();
  await page.locator('.sn-confirm-dialog .sn-dialog-actions button').last().click();
  await expect(page.locator('#attach-gallery-modal')).toBeHidden();await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('standalone translator retains project files and commands in the shared light and dark style',async({page},info)=>{
  const errors=await start(page,1440);await page.goto(origin+'/translator/Fixture/');
  await expect(page.locator('.file-table')).toBeVisible();
  await expect(page.locator('.ts-progress-label')).toHaveText('Tłumaczenie AI');
  for(const width of [1440,320])for(const theme of ['light','dark']) {
    await page.setViewportSize({width,height:1000});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    const palette=await page.evaluate(()=>{const node=document.createElement('span');node.style.color='var(--text)';node.style.backgroundColor='var(--surface)';document.body.append(node);const style=getComputedStyle(node),value={text:style.color,background:style.backgroundColor};node.remove();return value;});
    await expect(page.locator('.translator-stats-sidebar')).toHaveCSS('color',palette.text);
    await expect(page.locator('.translator-stats-sidebar')).toHaveCSS('background-color',palette.background);
    await expect(page.locator('.btn-theme-toggle svg')).toHaveCSS('width','18px');
    await page.screenshot({path:info.outputPath('standalone-translator-'+width+'-'+theme+'.png'),fullPage:true});
  }
  await expect(page.locator('#global-start-stop-btn')).toBeVisible();expect(errors).toEqual([]);
});

test('file assignment retains stage eligibility and fits the mobile file drawer',async({page},info)=>{
  const errors=await start(page,320);
  const seeded=await page.evaluate(()=>scriptNekoApi.result('/__fixture_workflow',{method:'POST',json:{}}));expect(seeded.fixture).toBe(true);
  await page.goto(origin+'/editor/WorkflowFixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());await chooseFile(page,'a.json');
  await page.locator('#mobile-files-toggle').click();await page.locator('#file-list .file-item').filter({hasText:'a.json'}).locator('.fl-menu-btn').click();
  await expect(page.locator('#assign-dropdown .assign-opt').first()).toBeVisible();
  const menu=page.locator('#assign-dropdown');expect(await menu.evaluate(node=>{const box=node.getBoundingClientRect();return box.left>=0&&box.right<=innerWidth&&box.bottom<=innerHeight;})).toBe(true);
  await expect(menu.locator('select')).toHaveCount(0);await expect(menu).not.toContainText('Inactive');
  expect(await menu.locator('.assign-opt').evaluateAll(nodes=>nodes.every(node=>node.getBoundingClientRect().height>=44))).toBe(true);
  await page.screenshot({path:info.outputPath('assignment-mobile.png'),fullPage:true});await page.keyboard.press('Escape');
  await expect(menu).not.toHaveClass(/show/);expect(errors).toEqual([]);
});
