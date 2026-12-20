'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20325';
const statuses=['all','untranslated','translated','edited','approved'];

async function start(page,{width=1440,workflow=false}={}) {
    await page.setViewportSize({width,height:900});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/editor/Fixture/');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await page.evaluate(workflow=>scriptNekoApi.result(workflow?'/__fixture_workflow':'/__fixture_hook',{
        method:'POST',json:{}
    }),workflow);
    expect(workflow?fixture.fixture:typeof fixture.folder==='string').toBe(true);
    await page.goto(origin+'/editor/'+(workflow?'WorkflowFixture':fixture.folder)+'/');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await chooseFile(page,'a.json');
    return errors;
}
async function openFiles(page) {
    const toggle=page.locator('#mobile-files-toggle');
    if(await toggle.isVisible()&&await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();
}
const rows=page=>page.locator('#file-list .file-item');
const fileRow=(page,key)=>page.locator('#file-list').getByRole('button',{name:key,exact:true,includeHidden:true});
async function counts(page) {
    await expect(page.locator('#editor-file-total')).toHaveText('3');
    expect(await page.locator('#editor-file-status option').evaluateAll(options=>options.map(option=>({
        value:option.value,count:Number(option.title.match(/\((\d+)\)$/)?.[1])
    })))).toEqual(statuses.map((value,index)=>({value,count:[3,1,1,1,0][index]})));
    expect(await page.locator('#editor-file-status option').evaluateAll(options=>options.slice(1).map(option=>Number(option.textContent.match(/\((\d+)\)$/)?.[1])))).toEqual([1,1,1,0]);
}
function appearanceScale(geometry) {
    expect(Number.isFinite(geometry.appearanceScale)).toBe(true);
    expect(geometry.appearanceScale).toBeGreaterThan(0);
    // The approved Sakura reference is 1440x941 with 41px desktop rows.
    // Measure the independent viewport scale, never the row's own min-height.
    const expected=geometry.viewportWidth<=1024?1:Math.min(geometry.viewportHeight/941,geometry.viewportWidth/1440);
    expect(geometry.appearanceScale).toBeCloseTo(expected,8);
    return geometry.appearanceScale;
}

test('compact file status selector combines catalogue counts, filename search, mine and advanced filters',async({page})=>{
    const errors=await start(page);
    const status=page.locator('#editor-file-status'),search=page.locator('#editor-file-search');
    await counts(page);
    await expect(status).toHaveValue('all');
    await status.selectOption('translated');
    await expect(rows(page)).toHaveCount(1);
    await expect(fileRow(page,'a.json')).toHaveAttribute('aria-pressed','true');
    await search.fill('Bob');
    await expect(rows(page)).toHaveCount(0);
    await counts(page);
    await expect(status).toHaveValue('translated');
    await search.fill('');
    await page.locator('#editor-file-filter-toggle').click();
    await page.locator('#editor-file-mine').check();
    await page.locator('#af-apply').click();
    await expect(rows(page)).toHaveCount(1);
    await status.selectOption('edited');
    await expect(rows(page)).toHaveCount(0);
    await page.locator('#editor-file-mine').uncheck();
    await page.locator('#af-apply').click();
    await expect(fileRow(page,"Bob's.json")).toBeVisible();
    await page.locator('#af-comments').check();
    await page.locator('#af-apply').click();
    await expect(rows(page)).toHaveCount(1);
    await status.selectOption('all');
    await expect(rows(page)).toHaveCount(2);
    await search.fill(' PAGES ');
    await expect(rows(page)).toHaveCount(0);
    await page.locator('#af-reset').click();
    await expect(fileRow(page,'pages.json')).toBeVisible();
    await search.fill('');
    await expect(rows(page)).toHaveCount(3);
    await status.selectOption('approved');
    await expect(rows(page)).toHaveCount(0);
    await status.selectOption('untranslated');
    await expect(rows(page)).toHaveCount(1);
    await fileRow(page,'pages.json').click();
    await expect(fileRow(page,'pages.json')).toHaveAttribute('aria-pressed','true');
    await page.evaluate(()=>ScriptNekoEditor.actions.refreshFiles());
    await expect(status).toHaveValue('untranslated');
    await expect(fileRow(page,'pages.json')).toHaveAttribute('aria-pressed','true');
    await counts(page);
    for(const language of ['pl','en']) {
        await page.evaluate(language=>I18N.setLang(language),language);
        await expect(status.locator('option[value="all"]')).toHaveText(language==='pl'?'Wszystkie':'All');
        await expect(status).toHaveValue('untranslated');
        await expect(fileRow(page,'pages.json')).toHaveAttribute('aria-pressed','true');
        await counts(page);
    }
    expect(errors).toEqual([]);
});

for(const width of [1440,390])test('compact file rows retain mouse, Enter, Space and assignment menu focus at '+width+'px',async({page})=>{
    const errors=await start(page,{width,workflow:true});
    await openFiles(page);
    const bob=fileRow(page,"Bob's.json");
    await bob.click();
    await expect(bob).toHaveAttribute('aria-pressed','true');
    for(const key of ['Enter','Space']) {
        await chooseFile(page,'a.json');
        await openFiles(page);
        await bob.press(key);
        await expect(bob).toHaveAttribute('aria-pressed','true');
        await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.fileKey())).toBe("Bob's.json");
        if(width===390)await expect(page.locator('#mobile-files-toggle')).toHaveAttribute('aria-expanded','false');
    }
    await chooseFile(page,'a.json');
    await openFiles(page);
    const trigger=bob.locator('.fl-menu-btn');
    await bob.focus();
    await page.keyboard.press('Tab');
    await expect(trigger).toBeFocused();
    await trigger.press('Enter');
    await expect(page.locator('#assign-dropdown')).toHaveClass(/show/);
    await expect(trigger).toHaveAttribute('aria-expanded','true');
    await expect(page.locator('#assign-dropdown .assign-opt').first()).toBeFocused();
    await expect(fileRow(page,'a.json')).toHaveAttribute('aria-pressed','true');
    await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.fileKey())).toBe('a.json');
    await page.keyboard.press('Escape');
    await expect(trigger).toBeFocused();
    await expect(trigger).toHaveAttribute('aria-expanded','false');
    expect(errors).toEqual([]);
});

function observeStatusResources() {
    const listeners=new Map(),add=EventTarget.prototype.addEventListener,remove=EventTarget.prototype.removeEventListener;
    EventTarget.prototype.addEventListener=function(type,listener,options) {
        if(type==='change'&&this.id==='editor-file-status') {
            if(!listeners.has(this))listeners.set(this,new Set());
            listeners.get(this).add(listener);
        }
        return add.call(this,type,listener,options);
    };
    EventTarget.prototype.removeEventListener=function(type,listener,options) {
        if(type==='change'&&this.id==='editor-file-status')listeners.get(this)?.delete(listener);
        return remove.call(this,type,listener,options);
    };
    window.compactFileStatusListeners=()=>listeners.get(document.getElementById('editor-file-status'))?.size||0;
}
test('compact file status lifecycle releases its handler and restores the retained filter after BFCache resume',async({page})=>{
    await page.addInitScript(observeStatusResources);
    const errors=await start(page);
    const status=page.locator('#editor-file-status');
    await status.selectOption('translated');
    await page.locator('#editor-file-search').fill('a.json');
    for(let cycle=0;cycle<3;cycle++) {
        expect(await page.evaluate(()=>compactFileStatusListeners())).toBe(1);
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
        expect(await page.evaluate(()=>compactFileStatusListeners())).toBe(0);
        await status.selectOption('all');
        await expect(rows(page)).toHaveCount(1);
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
        await expect(status).toHaveValue('translated');
        await expect(page.locator('#editor-file-search')).toHaveValue('a.json');
        await expect(fileRow(page,'a.json')).toHaveAttribute('aria-pressed','true');
    }
    await page.locator('#editor-file-search').fill('');
    await status.selectOption('edited');
    await expect(rows(page)).toHaveCount(1);
    await expect(fileRow(page,"Bob's.json")).toBeVisible();
    await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false})));
    expect(await page.evaluate(()=>compactFileStatusListeners())).toBe(0);
    expect(errors).toEqual([]);
});

for(const width of [1440,390])for(const theme of ['light','dark'])test('compact file density keeps filename and entry count on one line at '+width+'px in '+theme,async({page},info)=>{
    const errors=await start(page,{width});
    await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;I18N.setLang('pl');},theme);
    await openFiles(page);
    const longName="日本語 Bob's <literal> & "+'LongFileName'.repeat(20)+'.json';
    await page.route('**/api/v1/projects/*/files',async route=>{
        const response=await route.fetch(),result=await response.json();
        result.files=result.files.map(file=>file.file_key==='pages.json'?{...file,file_key:longName}:file);
        await route.fulfill({response,json:result});
    });
    await page.evaluate(()=>ScriptNekoEditor.actions.refreshFiles());
    await expect(rows(page)).toHaveCount(3);
    await counts(page);
    await expect(page.locator('#file-list .file-meta')).toHaveCount(0);
    await expect(page.locator('#file-list .fl-file-label').filter({hasText:longName})).toHaveText(longName);
    await expect(page.locator('#file-list img')).toHaveCount(0);
    await expect(page.locator('#editor-files [onclick*="changeFileListSize"]')).toHaveCount(0);
    await expect(page.locator('#editor-files .sidebar-hd-btn')).toHaveCount(0);
    {
        const layout=await rows(page).evaluateAll(rows=>({
            appearanceScale:Number(getComputedStyle(document.documentElement).getPropertyValue('--appearance-scale')),
            viewportWidth:innerWidth,viewportHeight:innerHeight,
            rows:rows.map(row=>{
            const label=row.querySelector('.fl-file-label'),count=row.querySelector('.fl-entry-count');
            const box=row.getBoundingClientRect(),filename=label.getBoundingClientRect(),entries=count.getBoundingClientRect();
            return {height:box.height,overflows:row.scrollWidth>row.clientWidth+1,
                aligned:Math.abs(filename.y+filename.height/2-entries.y-entries.height/2),
                count:count.textContent,nowrap:getComputedStyle(label).whiteSpace};
        })}));
        await info.attach('compact-file-density-'+width+'-'+theme+'.json',{
            body:JSON.stringify({...layout,rows:layout.rows.map(row=>({...row,normalizedHeight:row.height/layout.appearanceScale}))},null,2),contentType:'application/json'
        });
        const scale=appearanceScale(layout);
        expect(layout.rows.map(row=>row.count)).toEqual(['2','2','25']);
        for(const row of layout.rows) {
            if(width===390) {
                expect(row.height).toBeLessThanOrEqual(46);
                expect(row.height).toBeGreaterThanOrEqual(44);
            } else expect(Math.abs(row.height/scale-41)).toBeLessThanOrEqual(1);
            expect(row.overflows).toBe(false);
            expect(row.aligned).toBeLessThanOrEqual(2);
            expect(row.nowrap).toBe('nowrap');
        }
        expect(await page.locator('#editor-files').evaluate(panel=>panel.scrollWidth<=panel.clientWidth+1)).toBe(true);
    }
    await expect(page.locator('.sp-pill[data-ps]')).toHaveCount(0);
    await page.locator('#editor-files').screenshot({path:info.outputPath('compact-files-'+width+'-'+theme+'.png'),animations:'disabled'});
    expect(errors).toEqual([]);
});

test('compact file project groups keep real entry counts and keyboard selection at desktop and mobile widths',async({page},info)=>{
    const errors=await start(page);
    const group=await page.evaluate(()=>scriptNekoTestHTTP.request('/file-groups','POST',{
        name:'Compact grouped files',file_keys:['pages.json'],operation_id:scriptNekoApi.operationId()
    }));
    expect(group.success,group.error).toBe(true);
    await page.evaluate(()=>ScriptNekoEditor.actions.refreshFileGroups());
    const header=page.locator('#ghd-'+group.group_id),row=page.locator('#gfiles-'+group.group_id+' .file-item');
    await header.press('Enter');
    await expect(header).toHaveAttribute('aria-expanded','true');
    await expect(row).toHaveAccessibleName('pages.json');
    await expect(row.locator('.fl-file-label')).toHaveText('pages.json');
    await expect(row.locator('.fl-entry-count')).toHaveText('25');
    await expect(row.locator('.fl-file-icon')).toHaveCount(1);
    await expect(row).toHaveAttribute('title',/0\/25 \(0%\)/);
    for(const width of [1440,390]) {
        await page.setViewportSize({width,height:900});
        await openFiles(page);
        const geometry=await row.evaluate(row=>{
            const name=row.querySelector('.fl-file-label').getBoundingClientRect(),count=row.querySelector('.fl-entry-count').getBoundingClientRect();
            return {height:row.getBoundingClientRect().height,overflow:row.scrollWidth>row.clientWidth+1,
                appearanceScale:Number(getComputedStyle(document.documentElement).getPropertyValue('--appearance-scale')),
                viewportWidth:innerWidth,viewportHeight:innerHeight,
                alignment:Math.abs(name.y+name.height/2-count.y-count.height/2)};
        });
        await info.attach('compact-group-density-'+width+'.json',{
            body:JSON.stringify({...geometry,normalizedHeight:geometry.height/geometry.appearanceScale},null,2),contentType:'application/json'
        });
        const scale=appearanceScale(geometry);
        if(width===390) {
            expect(geometry.height).toBeGreaterThanOrEqual(44);
            expect(geometry.height).toBeLessThanOrEqual(46);
        } else {
            expect(geometry.height/scale).toBeGreaterThanOrEqual(40);
            expect(geometry.height/scale).toBeLessThanOrEqual(42);
        }
        expect(geometry.overflow).toBe(false);
        expect(geometry.alignment).toBeLessThanOrEqual(2);
        await row.focus();
        await page.evaluate(()=>ScriptNekoEditor.actions.refreshFileGroups());
        await expect(row).toBeFocused();
        await expect(header).toHaveAttribute('aria-expanded','true');
    }
    await page.locator('#editor-files').screenshot({path:info.outputPath('compact-groups-mobile.png'),animations:'disabled'});
    await row.press('Space');
    await expect.poll(()=>page.evaluate(()=>scriptNekoTestHTTP.fileKey())).toBe('pages.json');
    await expect(fileRow(page,'pages.json')).toHaveAttribute('aria-pressed','true');
    expect(errors).toEqual([]);
});
