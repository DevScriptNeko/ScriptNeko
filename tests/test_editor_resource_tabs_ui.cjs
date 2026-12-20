'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20330';
const resourceNames=['tm','ai','comments','history','attach','glossary'];
const inlineRows=page=>page.locator('#inline-glossary-list .igls-item');
const term=(id,source,translation='',notes='')=>({id,term:source,translation,notes});
const baselineTerms=[term('alpha','Alpha','Alfa','Common opening'),term('absent','Absent term','Ukryty termin','Not present in this dialogue'),
    term('literal','<img src=x onerror="window.inlineXss=1">','<svg onload="window.inlineXss=2">','Literal <script>window.inlineXss=3</script>')];
async function ready(page){await page.evaluate(()=>scriptNekoTestDOM.ready());await expect(page.locator('#tgt-ta')).toBeVisible();}
async function createFixture(page){
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));
    expect(fixture.folder).toMatch(/^HookFixture/);return fixture.folder;
}
async function start(page,{width=1440,height=900}={}){
    await page.setViewportSize({width,height});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login');await ready(page);
    const folder=await createFixture(page);await page.goto(origin+'/editor/'+folder+'/');await ready(page);
    await chooseFile(page,'a.json');await page.evaluate(()=>I18N.setLang('en'));
    return {errors,folder};
}
async function api(page,method='GET',json=null){
    const result=await page.evaluate(({method,json})=>scriptNekoTestHTTP.request('/glossary',method,json),{method,json});
    expect(result.success).toBe(true);return result;
}
async function replace(page,terms){const before=await api(page);await api(page,'PUT',{revision:before.revision,terms});await refresh(page);}
async function refresh(page){await page.evaluate(()=>ScriptNekoEditor.actions.refreshGlossary());await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');}
async function selected(page,name){
    await expect(page.locator('.v2-tab[aria-selected="true"]')).toHaveCount(1);
    await expect(page.locator('#v2-tab-'+name)).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#v2-pane-'+name)).toHaveClass(/\bactive\b/);
}
async function select(page,name){await page.locator('#v2-tab-'+name).click();await selected(page,name);}
async function transition(page,name){await page.evaluate(name=>window.dispatchEvent(new PageTransitionEvent(name,{persisted:true})),name);}

test('dialogue resources keep all six explicit choices across next, previous and file selection',async({page})=>{
    const {errors}=await start(page);await replace(page,baselineTerms);
    expect(await page.locator('.v2-tab-bar .v2-tab').evaluateAll(nodes=>nodes.map(node=>node.id.replace('v2-tab-','')))).toEqual(resourceNames);
    for(const name of resourceNames){
        await chooseFile(page,'a.json');await select(page,name);
        await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('a1');await selected(page,name);
        await expect(page.locator('#comments-list')).toHaveAttribute('aria-busy','false');await selected(page,name);
        await page.locator('#btn-prev').click();await expect(page.locator('#meta-key')).toHaveText('a0');await selected(page,name);
        await chooseFile(page,"Bob's.json");await selected(page,name);
        await expect(page.locator('#src-ta')).toContainText('Beta first');
        await expect(page.locator('#comments-list')).toHaveAttribute('aria-busy','false');await selected(page,name);
    }
    expect(errors).toEqual([]);
});

test('dialogue resources ignore delayed comments and history after another entry and user choice',async({page})=>{
    const {errors}=await start(page),entries=await page.evaluate(()=>scriptNekoTestHTTP.entries());
    const destination=entries.find(row=>row.unit_id==='a1'),held=new Set(),releases=[];
    await page.route('**/entries/'+destination.id+'/**',async route=>{
        const url=new URL(route.request().url()),kind=url.pathname.endsWith('/comments')?'comments':url.pathname.endsWith('/history')?'history':null;
        if(route.request().method()!=='GET'||!kind||held.has(kind))return route.fallback();
        const response=await route.fetch(),json=await response.json();held.add(kind);
        if(kind==='comments')for(const row of json.comments||[])row.comment_text='STALE COMMENT MUST NOT PAINT';
        if(kind==='history')json.history=[{username:'Stale author',new_text:'STALE HISTORY MUST NOT PAINT',edited_at:'2026-10-10T00:00:00Z'}];
        await new Promise(resolve=>releases.push(resolve));await route.fulfill({response,json});
    });
    try{
        await select(page,'comments');await page.locator('#btn-next').click();await expect.poll(()=>held.size).toBe(2);
        await select(page,'attach');await page.locator('#btn-prev').click();await expect(page.locator('#meta-key')).toHaveText('a0');
        for(const release of releases)release();await page.unrouteAll({behavior:'wait'});
        await expect(page.locator('#comments-list')).toHaveAttribute('aria-busy','false');await selected(page,'attach');
        await expect(page.locator('#comments-list')).not.toContainText('STALE COMMENT');await expect(page.locator('#history-list')).not.toContainText('STALE HISTORY');
        expect(errors).toEqual([]);
    }finally{for(const release of releases)release();await page.unrouteAll({behavior:'wait'});}
});

test('dialogue resources restore the chosen tab on reload, isolate projects and reject unavailable choices',async({page})=>{
    const {errors,folder}=await start(page);await select(page,'glossary');await page.reload();await ready(page);await selected(page,'glossary');
    const other=await createFixture(page);await page.goto(origin+'/editor/'+other+'/');await ready(page);await selected(page,'tm');
    await select(page,'history');await page.goto(origin+'/editor/'+folder+'/');await ready(page);await selected(page,'glossary');
    await page.evaluate(()=>{
        ScriptNekoEditor.actions.switchV2Tab('not-a-resource');
        const ai=document.getElementById('v2-tab-ai');ai.hidden=true;ScriptNekoEditor.actions.switchV2Tab('ai');ai.hidden=false;
    });await selected(page,'glossary');
    await page.reload();await ready(page);await selected(page,'glossary');expect(errors).toEqual([]);
});

test('dialogue resources preserve the user choice through suspension, focus and project navigation',async({page})=>{
    const {errors}=await start(page);await select(page,'comments');
    await transition(page,'pagehide');await transition(page,'pageshow');await selected(page,'comments');
    await page.locator('#btn-focus-mode').click();await expect(page.locator('body')).toHaveClass(/\bfocus-mode\b/);await selected(page,'comments');
    await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('a1');await selected(page,'comments');
    await page.locator('#focus-exit-btn').click();await expect(page.locator('body')).not.toHaveClass(/\bfocus-mode\b/);await selected(page,'comments');
    await projectTab(page,'glossary');await projectTab(page,'editor');await selected(page,'comments');
    await page.goBack();await expect(page.locator('body')).toHaveAttribute('data-v3-tab','glossary');
    await page.goForward();await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');await selected(page,'comments');expect(errors).toEqual([]);
});

test('dialogue resources glossary shows all terms and searches source, translation and notes as literal read-only content',async({page})=>{
    const {errors}=await start(page);await replace(page,baselineTerms);await select(page,'glossary');
    const writes=[];page.on('request',request=>{if(new URL(request.url()).pathname.endsWith('/glossary')&&request.method()!=='GET')writes.push(request.method());});
    await expect(inlineRows(page)).toHaveCount(3);await expect(page.locator('#inline-glossary-summary')).toContainText('3');
    await page.locator('#inline-glossary-search').fill('UKRYTY');await expect(inlineRows(page)).toHaveCount(1);await expect(inlineRows(page)).toContainText('Absent term');
    await page.locator('#inline-glossary-search').fill('opening');await expect(inlineRows(page)).toHaveCount(1);await expect(inlineRows(page)).toContainText('Alpha');
    await page.locator('#inline-glossary-search').fill('onerror');await expect(inlineRows(page)).toHaveCount(1);await inlineRows(page).click();
    await expect(page.locator('#inline-glossary-detail')).toContainText(baselineTerms[2].term);await expect(page.locator('#inline-glossary-detail')).toContainText(baselineTerms[2].translation);
    await expect(page.locator('#inline-glossary-detail')).toContainText(baselineTerms[2].notes);await expect(page.locator('#v2-pane-glossary img,#v2-pane-glossary svg[onload],#v2-pane-glossary script')).toHaveCount(0);
    expect(await page.evaluate(()=>window.inlineXss)).toBeUndefined();
    await page.locator('#inline-glossary-search').fill('no result');await expect(inlineRows(page)).toHaveCount(0);await expect(page.locator('#inline-glossary-empty')).toBeVisible();await selected(page,'glossary');
    await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('a1');await expect(page.locator('#inline-glossary-search')).toHaveValue('no result');await selected(page,'glossary');
    await expect(page.locator('#v2-pane-glossary [data-edit-id],#v2-pane-glossary [data-delete-id],#v2-pane-glossary input:not([type="search"])')).toHaveCount(0);
    expect(writes).toEqual([]);expect(errors).toEqual([]);
});

test('dialogue resources glossary keeps its query and canonical selection on refresh with bounded pages',async({page})=>{
    const {errors}=await start(page),terms=Array.from({length:66},(_,index)=>term('term-'+index,'Travel '+String(index).padStart(2,'0'),'Target '+index,'Route '+index));
    await replace(page,terms);await select(page,'glossary');await expect(inlineRows(page)).toHaveCount(50);
    await page.locator('#inline-glossary-next').click();await expect(inlineRows(page)).toHaveCount(16);await inlineRows(page).last().click();
    const picked=await inlineRows(page).last().getAttribute('data-inline-glossary-id');
    await refresh(page);await expect(inlineRows(page)).toHaveCount(16);await expect(page.locator('#inline-glossary-list button[data-inline-glossary-id="'+picked+'"]')).toHaveAttribute('aria-pressed','true');
    await page.locator('#inline-glossary-search').fill('Travel 5');await expect(inlineRows(page)).toHaveCount(10);await inlineRows(page).last().click();
    const selectedId=await inlineRows(page).last().getAttribute('data-inline-glossary-id');
    await replace(page,terms.map(row=>row.id===selectedId?{...row,translation:'Confirmed live change'}:row));
    await expect(page.locator('#inline-glossary-search')).toHaveValue('Travel 5');await expect(inlineRows(page)).toHaveCount(10);
    await expect(page.locator('#inline-glossary-list button[data-inline-glossary-id="'+selectedId+'"]')).toHaveAttribute('aria-pressed','true');await expect(page.locator('#inline-glossary-detail')).toContainText('Confirmed live change');
    await selected(page,'glossary');expect(errors).toEqual([]);
});

test('dialogue resources discard a stale glossary read on resume without resetting search or the chosen tab',async({page})=>{
    const {errors}=await start(page);await replace(page,[term('stale','Travel pass','Fresh resumed glossary','Keep query')]);await select(page,'glossary');
    await page.locator('#inline-glossary-search').fill('Travel');let held=false,release;
    await page.route('**/api/v1/projects/*/glossary',async route=>{
        if(route.request().method()!=='GET'||held||route.request().headers()['x-scriptneko-test-observation']==='1')return route.fallback();
        const response=await route.fetch(),json=await response.json();json.terms[0].translation='STALE GLOSSARY MUST NOT PAINT';held=true;
        await new Promise(resolve=>release=resolve);await route.fulfill({response,json});
    });
    try{
        const reading=page.evaluate(()=>ScriptNekoEditor.actions.refreshGlossary());await expect.poll(()=>held).toBe(true);
        await select(page,'attach');await transition(page,'pagehide');await transition(page,'pageshow');
        await expect(page.locator('#inline-glossary-detail')).toContainText('Fresh resumed glossary');release();await reading;await page.unrouteAll({behavior:'wait'});
        await selected(page,'attach');await expect(page.locator('#inline-glossary-search')).toHaveValue('Travel');await expect(page.locator('#inline-glossary-detail')).not.toContainText('STALE GLOSSARY');
        await select(page,'glossary');await expect(inlineRows(page)).toHaveCount(1);expect(errors).toEqual([]);
    }finally{release?.();await page.unrouteAll({behavior:'wait'});}
});

test('dialogue resources glossary read errors retain the query and snapshot and offer a read-only retry',async({page})=>{
    const {errors}=await start(page);await replace(page,[term('known','Travel pass','Saved snapshot','Keep')]);await select(page,'glossary');
    await page.locator('#inline-glossary-search').fill('Travel');let failed=true,reads=0;
    await page.route('**/api/v1/projects/*/glossary',route=>{
        if(route.request().method()==='GET'){reads++;if(failed)return route.fulfill({status:503,json:{success:false,error:'Synthetic glossary unavailable'}});}
        return route.fallback();
    });
    await refresh(page);await expect(page.locator('#inline-glossary-reload')).toBeVisible();await expect(inlineRows(page)).toHaveCount(1);
    await expect(page.locator('#inline-glossary-detail')).toContainText('Saved snapshot');await expect(page.locator('#inline-glossary-search')).toHaveValue('Travel');
    failed=false;const count=reads;await page.locator('#inline-glossary-reload').click();await expect.poll(()=>reads).toBeGreaterThan(count);
    await expect(page.locator('#inline-glossary-reload')).toBeHidden();await expect(page.locator('#inline-glossary-search')).toHaveValue('Travel');await selected(page,'glossary');expect(errors).toEqual([]);
});

for(const theme of ['dark','light'])test('dialogue resources glossary has bounded internal scrolling on desktop and mobile in '+theme,async({page},info)=>{
    const {errors}=await start(page),names=[['Travel pass','Bilet podróżny'],['Bus station','Dworzec autobusowy'],['Day trip','Wycieczka jednodniowa'],['Tour guide','Przewodnik'],['Suitcase','Walizka'],['Departure','Odjazd'],['Arrival','Przyjazd'],['Reservation','Rezerwacja']];
    const terms=Array.from({length:72},(_,index)=>term('trip-'+index,index<names.length?names[index][0]:'Journey '+index,index<names.length?names[index][1]:'Podróż '+index,'A travel term used throughout the story. Preserve the agreed translation in dialogue.'));
    terms[71]=term('trip-71','UnbrokenSource'.repeat(40),'UnbrokenTranslation'.repeat(40),('Long literal context paragraph\n').repeat(20));
    await replace(page,terms);await select(page,'glossary');await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    for(const [width,height] of [[1440,900],[1280,720],[390,844],[320,720]]){
        await page.setViewportSize({width,height});await page.locator('#v2-pane-glossary').scrollIntoViewIfNeeded();
        await expect.poll(()=>page.locator('#v2-tab-glossary').evaluate(tab=>{
            const bar=tab.closest('.v2-tab-bar').getBoundingClientRect(),button=tab.getBoundingClientRect();
            return button.left>=bar.left-1&&button.right<=bar.right+1;
        })).toBe(true);
        const search=page.locator('#inline-glossary-search');await expect(search).toBeVisible();await search.scrollIntoViewIfNeeded();
        const searchBox=await search.boundingBox();expect(searchBox.x).toBeGreaterThanOrEqual(0);expect(searchBox.x+searchBox.width).toBeLessThanOrEqual(width+1);
        await page.locator('#inline-glossary-list').evaluate(node=>{node.scrollTop=0;});
        await inlineRows(page).first().click();
        await expect(inlineRows(page).first()).toHaveAttribute('aria-pressed','true');
        const geometry=await page.locator('#inline-glossary-list').evaluate(node=>{
            const rect=element=>{const box=element.getBoundingClientRect();return {x:box.x,y:box.y,width:box.width,height:box.height,left:box.left,right:box.right,top:box.top,bottom:box.bottom};};
            const textRect=element=>{const range=document.createRange();range.selectNodeContents(element);return rect(range);};
            const selected=node.querySelector('.igls-item[aria-pressed=true]'),next=selected.closest('.igls-list-row').nextElementSibling.querySelector('.igls-term');
            return {height:node.clientHeight,scroll:node.scrollHeight,width:node.clientWidth,scrollWidth:node.scrollWidth,overflow:getComputedStyle(node).overflowY,
                scale:Number(getComputedStyle(document.documentElement).getPropertyValue('--appearance-scale')),
                viewport:{width:innerWidth,height:innerHeight},panel:rect(node.closest('.v2-tab-panel')),list:rect(node),selected:rect(selected),
                selectedTerm:textRect(selected.querySelector('.igls-term')),selectedTranslation:textRect(selected.querySelector('.igls-trans')),nextTerm:textRect(next)};
        });
        await info.attach('glossary-readability-'+theme+'-'+width,{body:JSON.stringify(geometry,null,2),contentType:'application/json'});
        expect(Number.isFinite(geometry.scale)&&geometry.scale>0).toBe(true);
        // The approved Oct20 mock fixes desktop resources at225 reference pixels;
        // actual term rectangles prove usability inside it, independent of CSS minima.
        const expectedScale=width>1024?Math.min(height/941,width/1440):1;
        expect(geometry.scale).toBeCloseTo(expectedScale,8);
        if(width>1024)expect(Math.abs(geometry.panel.height/geometry.scale-225)).toBeLessThanOrEqual(1);
        for(const visible of [geometry.selected,geometry.selectedTerm,geometry.selectedTranslation,geometry.nextTerm]){
            expect(visible.width).toBeGreaterThan(0);expect(visible.height).toBeGreaterThan(0);
            expect(visible.left).toBeGreaterThanOrEqual(geometry.list.left-1);expect(visible.right).toBeLessThanOrEqual(geometry.list.right+1);
            expect(visible.top).toBeGreaterThanOrEqual(geometry.list.top-1);expect(visible.bottom).toBeLessThanOrEqual(geometry.list.bottom+1);
        }
        expect(geometry.height).toBeLessThan(height);expect(geometry.scroll).toBeGreaterThan(geometry.height);expect(geometry.scrollWidth).toBeLessThanOrEqual(geometry.width+1);expect(geometry.overflow).toMatch(/auto|scroll/);
        await page.locator('#inline-glossary-list').evaluate(node=>{node.scrollTop=node.scrollHeight;});await expect.poll(()=>page.locator('#inline-glossary-list').evaluate(node=>node.scrollTop)).toBeGreaterThan(0);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.locator('#inline-glossary-list').evaluate(node=>{node.scrollTop=0;});
        await page.screenshot({path:info.outputPath('dialogue-glossary-'+theme+'-'+width+'.png'),animations:'disabled'});
        await page.locator('.v2-tab-panel').screenshot({path:info.outputPath('resource-panel-'+theme+'-'+width+'.png'),animations:'disabled'});
        await page.locator('#inline-glossary-next').click();await inlineRows(page).last().click();
        expect(await page.locator('#inline-glossary-detail').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        await page.locator('#inline-glossary-detail').evaluate(node=>{
            node.scrollTop=node.scrollHeight;window.resourceDetailDOMProbe={node:node.firstElementChild,scroll:node.scrollTop};
        });
        expect(await page.evaluate(()=>window.resourceDetailDOMProbe.scroll)).toBeGreaterThan(0);
        await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('a1');
        expect(await page.locator('#inline-glossary-detail').evaluate(node=>node.firstElementChild===window.resourceDetailDOMProbe.node)).toBe(true);
        expect(await page.locator('#inline-glossary-detail').evaluate(node=>node.scrollTop)).toBe(await page.evaluate(()=>window.resourceDetailDOMProbe.scroll));
        await refresh(page);expect(await page.locator('#inline-glossary-detail').evaluate(node=>node.scrollTop)).toBe(await page.evaluate(()=>window.resourceDetailDOMProbe.scroll));
        await page.locator('#btn-prev').click();await expect(page.locator('#meta-key')).toHaveText('a0');
        await page.locator('#inline-glossary-prev').click();
    }
    expect(errors).toEqual([]);
});
