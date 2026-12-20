'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20326';
const fileRows=page=>page.locator('#file-list .file-item');
async function start(page,{width=1440,height=900}={}) {
    await page.setViewportSize({width,height});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/editor/Fixture/');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));
    await page.goto(origin+'/editor/'+fixture.folder+'/');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await chooseFile(page,'a.json');
    await page.evaluate(()=>I18N.setLang('en'));
    return errors;
}
async function openFiles(page) {
    const trigger=page.locator('#mobile-files-toggle');
    if(await trigger.isVisible()&&await trigger.getAttribute('aria-expanded')!=='true')await trigger.click();
}
async function openFilters(page) {
    await openFiles(page);
    if(await page.locator('#editor-file-filter-toggle').getAttribute('aria-expanded')!=='true')await page.locator('#editor-file-filter-toggle').click();
}
async function savedNote(page,text) {
    await expect.poll(()=>page.evaluate(()=>{
        const key=ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.editor(document,scriptNekoTestHTTP.config().PROJECT_ID),'notes',1);
        return JSON.parse(localStorage.getItem(key)||'null')?.content;
    })).toBe(text);
    await expect(page.locator('#sticky-ft')).toBeHidden();
}
async function injectPresence(page,index) {
    await expect.poll(()=>page.evaluate(()=>scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);
    await page.evaluate(async index=>{
        const snapshot=scriptNekoTransportProbe.delivered('presence.v1.snapshot').payload||scriptNekoTransportProbe.join().snapshot;
        const entry=(await scriptNekoTestHTTP.entries())[index];
        scriptNekoTransportProbe.inject('presence.v1.snapshot',{...snapshot,revision:snapshot.revision+10,
            users:[{participant_id:'user:987',name:'Other',color:'#aa2211',is_admin:false,user_id:987,
                file_key:entry.file_key,document_id:entry.document_id,entry_id:entry.id}]});
    },index);
}

test('filter design keeps draft switches and author separate from applied search, status and mine criteria',async({page})=>{
    const errors=await start(page);
    // This newly created project has no members. Supply an eligible reviewer to
    // exercise the public members response, instead of relying on seeded names.
    await page.route('**/workflow/members',async route=>{
        const response=await route.fetch(),result=await response.json();
        result.users=[{id:987,username:'Review author',role:'translator'}];
        await route.fulfill({response,json:result});
    },{times:1});
    await page.evaluate(()=>ScriptNekoEditor.actions.refreshProjectUsers());
    await openFilters(page);
    await expect(fileRows(page)).toHaveCount(3);
    await page.locator('#af-comments').check();
    await page.locator('#editor-file-mine').check();
    await expect(fileRows(page)).toHaveCount(3);
    await expect(page.locator('#af-match-info')).toHaveText('');
    await page.locator('#af-apply').click();
    await expect(fileRows(page)).toHaveCount(1);
    await expect(fileRows(page).first()).toHaveAccessibleName('a.json');
    await page.locator('#editor-file-status').selectOption('edited');
    await expect(fileRows(page)).toHaveCount(0);
    await page.locator('#editor-file-mine').uncheck();
    await expect(fileRows(page)).toHaveCount(0);
    await page.locator('#af-apply').click();
    await expect(fileRows(page)).toHaveCount(1);
    await expect(fileRows(page).first()).toHaveAccessibleName("Bob's.json");
    await page.locator('#editor-file-search').fill('a.json');
    await expect(fileRows(page)).toHaveCount(0);
    await page.locator('#af-reset').click();
    await expect(page.locator('#editor-file-search')).toHaveValue('a.json');
    await expect(page.locator('#editor-file-status')).toHaveValue('edited');
    await expect(fileRows(page)).toHaveCount(0);
    await page.locator('#editor-file-search').fill('');
    await page.locator('#editor-file-status').selectOption('all');
    await expect(fileRows(page)).toHaveCount(3);
    await expect(page.locator('#af-editedby-user option')).toHaveCount(2);
    await page.locator('#af-editedby-user').selectOption('Review author');
    await expect(fileRows(page)).toHaveCount(3);
    await page.locator('#af-apply').click();
    await expect(fileRows(page)).toHaveCount(0);
    await page.locator('#af-reset').click();
    await expect(page.locator('#af-editedby-user')).toHaveValue('');
    await expect(fileRows(page)).toHaveCount(3);
    expect(errors).toEqual([]);
});

test('filter design presence updates retain applied criteria while its switch is only a draft',async({page})=>{
    const errors=await start(page);
    await openFilters(page);
    await page.locator('#af-comments').check();
    await page.locator('#af-being-edited').check();
    await injectPresence(page,0);
    await expect(fileRows(page)).toHaveCount(3);
    await page.locator('#af-apply').click();
    await expect(fileRows(page)).toHaveCount(0);
    await page.locator('#af-being-edited').uncheck();
    await injectPresence(page,1);
    await expect(fileRows(page)).toHaveCount(1);
    await expect(page.locator('#af-match-info')).toContainText('1 / 2');
    await injectPresence(page,0);
    await expect(fileRows(page)).toHaveCount(0);
    await page.locator('#af-reset').click();
    await expect(fileRows(page)).toHaveCount(3);
    expect(errors).toEqual([]);
});

test('filter design count badges use bounded cached reads and hide a failed count without changing the view',async({page})=>{
    const errors=await start(page),requests=[];
    page.on('request',request=>{
        const url=new URL(request.url());
        if(url.pathname.endsWith('/dialogue-matches')&&url.searchParams.get('limit')==='1')requests.push({url,method:request.method()});
    });
    await page.route('**/dialogue-matches?*limit=1*',async route=>{
        const url=new URL(route.request().url());
        if(url.searchParams.get('with_attachments')==='1')return route.fulfill({status:503,json:{success:false,error:'Synthetic badge failure'}});
        return route.continue();
    });
    await openFilters(page);
    const comments=page.locator('[data-filter-count="with_comments"]');
    await expect(comments).toBeVisible();
    await expect(comments).toHaveText('2');
    await expect(page.locator('[data-filter-count="with_attachments"]')).toBeHidden();
    await expect(fileRows(page)).toHaveCount(3);
    const count=requests.length;
    expect(count).toBeGreaterThanOrEqual(3);
    expect(count).toBeLessThanOrEqual(4);
    expect(requests.every(request=>request.method==='GET'&&request.url.searchParams.get('limit')==='1')).toBe(true);
    await page.locator('#editor-file-filter-toggle').click();
    await openFilters(page);
    // A deliberate reopen may retry a failed badge; successful totals stay cached.
    await expect.poll(()=>requests.length).toBe(count+1);
    expect(requests.at(-1).url.searchParams.get('with_attachments')).toBe('1');
    await page.waitForTimeout(1300);
    expect(requests).toHaveLength(count+1);
    await expect(fileRows(page)).toHaveCount(3);
    expect(errors).toEqual([]);
});

test('notes redesign keeps local saving, character count, confirmed clearing and Done without blurring the editor',async({page})=>{
    const errors=await start(page);
    await page.locator('#sticky-tab').click();
    const panel=page.locator('#sticky-notes-panel'),field=page.locator('#sticky-ta');
    await expect(panel).toHaveClass(/open/);
    await expect(field).toBeFocused();
    await expect(page.locator('#sticky-clear')).toBeDisabled();
    await field.fill('A😀B');
    await expect(page.locator('#sticky-count')).toContainText(/^3\b/);
    await savedNote(page,'A😀B');
    await expect(page.locator('#sticky-title,#sticky-save-state,.sticky-hd,.sticky-privacy,.sn-notes-privacy')).toHaveCount(0);
    const background=await page.locator('.editor-main').evaluate(element=>{
        const styles=getComputedStyle(element);return {filter:styles.filter,backdrop:styles.backdropFilter};
    });
    expect(background.filter).not.toMatch(/blur\(/);
    expect(background.backdrop).not.toMatch(/blur\(/);
    await handleDialogs(page,dialog=>dialog.dismiss(),{once:true});
    await page.locator('#sticky-clear').click();
    await expect(field).toHaveValue('A😀B');
    await handleDialogs(page,dialog=>dialog.accept(),{once:true});
    await page.locator('#sticky-clear').click();
    await expect(field).toHaveValue('');
    await expect(page.locator('#sticky-count')).toContainText(/^0\b/);
    await expect(page.locator('#sticky-clear')).toBeDisabled();
    await field.fill('Local private notes <literal>');
    await savedNote(page,'Local private notes <literal>');
    await page.locator('#sticky-maximize-btn').click();
    await expect(panel).toHaveClass(/maximized/);
    await page.locator('#sticky-done').click();
    await expect(panel).not.toHaveClass(/open/);
    await page.reload();
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.locator('#sticky-tab').click();
    await expect(field).toHaveValue('Local private notes <literal>');
    await savedNote(page,'Local private notes <literal>');
    expect(errors).toEqual([]);
});

for(const theme of ['light','dark'])test('filter design and notes fit desktop and mobile widths in '+theme,async({page},info)=>{
    const errors=await start(page);
    await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    for(const [width,height] of [[1440,900],[1280,720],[390,844],[320,720]]) {
        await page.setViewportSize({width,height});
        await openFilters(page);
        await expect(page.locator('#editor-files [onclick*="changeFileListSize"]')).toHaveCount(0);
        await expect(page.locator('#adv-filter-panel input[type="checkbox"]')).toHaveCount(6);
        for(const selector of ['#editor-file-status','#editor-file-filter-toggle','#editor-file-search',
            '#af-editedby-user','#af-apply','#af-reset']) {
            const control=page.locator(selector);
            await expect(control).toBeVisible();
            await control.scrollIntoViewIfNeeded();
            const box=await control.boundingBox();
            expect(box.x).toBeGreaterThanOrEqual(0);
            expect(box.x+box.width).toBeLessThanOrEqual(width+1);
            expect(box.y+box.height).toBeLessThanOrEqual(height+1);
        }
        expect(await page.locator('#editor-files').evaluate(element=>element.scrollWidth<=element.clientWidth+1)).toBe(true);
        await page.locator('#editor-files').screenshot({path:info.outputPath('filters-'+width+'-'+theme+'.png'),animations:'disabled'});
        if(width<1025)await page.keyboard.press('Escape');
        const launcher=page.locator(width<1025?'#mobile-notes-toggle':'#sticky-tab');
        await launcher.click();
        await expect(page.locator('#sticky-notes-panel')).toHaveClass(/open/);
        await page.locator('#sticky-notes-panel').evaluate(async panel=>{
            await Promise.all(panel.getAnimations({subtree:true}).map(animation=>animation.finished.catch(()=>{})));
        });
        for(const selector of ['#sticky-ta','#sticky-clear','#sticky-count','#sticky-done']) {
            await expect(page.locator(selector)).toBeVisible();
            const box=await page.locator(selector).boundingBox();
            expect(box.x).toBeGreaterThanOrEqual(0);
            expect(box.x+box.width).toBeLessThanOrEqual(width+1);
            expect(box.y+box.height).toBeLessThanOrEqual(height+1);
        }
        expect(await page.locator('#sticky-notes-panel').evaluate(element=>element.scrollWidth<=element.clientWidth+1)).toBe(true);
        await page.locator('#sticky-notes-panel').screenshot({path:info.outputPath('notes-'+width+'-'+theme+'.png'),animations:'disabled'});
        await page.locator('#sticky-done').click();
    }
    expect(errors).toEqual([]);
});

test('filter design retains a committed character limit on resume and rejects an invalid draft without clearing results',async({page})=>{
    const errors=await start(page),requests=[];
    page.on('request',request=>{
        const url=new URL(request.url());
        if(url.pathname.endsWith('/dialogue-matches')&&url.searchParams.get('limit')==='500')requests.push(url);
    });
    await openFilters(page);
    await page.locator('#af-charlimit').check();
    await page.evaluate(()=>{
        const field=document.getElementById('char-limit-input');field.value='2';
        field.dispatchEvent(new Event('change',{bubbles:true}));
    });
    await page.locator('#af-apply').click();
    await expect(fileRows(page)).toHaveCount(2);
    await expect(page.locator('#af-match-info')).toContainText('1 / 2');
    await page.evaluate(()=>{
        const field=document.getElementById('char-limit-input');field.value='20';
        field.dispatchEvent(new Event('change',{bubbles:true}));
        window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));
        window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
    });
    await expect.poll(()=>requests.length).toBeGreaterThanOrEqual(2);
    await expect(fileRows(page)).toHaveCount(2);
    expect(requests.at(-1).searchParams.get('char_limit')).toBe('2');
    await page.evaluate(()=>document.getElementById('char-limit-input').value='0');
    await page.locator('#af-apply').click();
    await expect(page.locator('#af-match-info')).toContainText('positive whole-number');
    await expect(fileRows(page)).toHaveCount(2);
    await page.locator('#editor-file-mine').check();
    await expect(page.locator('#af-match-info')).toContainText('1 / 2');
    await expect(fileRows(page)).toHaveCount(2);
    expect(errors).toEqual([]);
});

test('notes redesign keeps Clear and Done usable when maximized with a short mobile keyboard viewport',async({page},info)=>{
    const errors=await start(page,{width:1280,height:720});
    await page.locator('#sticky-tab').click();
    const panel=page.locator('#sticky-notes-panel'),field=page.locator('#sticky-ta');
    await expect(panel).toHaveClass(/open/);
    await field.fill('First note line with a dialogue reference #54.660\nSecond line retained while the keyboard is open.');
    await savedNote(page,'First note line with a dialogue reference #54.660\nSecond line retained while the keyboard is open.');
    await page.locator('#sticky-maximize-btn').click();
    await expect(panel).toHaveClass(/maximized/);
    await page.setViewportSize({width:390,height:360});
    await panel.evaluate(async panel=>{
        await Promise.all(panel.getAnimations({subtree:true}).map(animation=>animation.finished.catch(()=>{})));
    });
    expect(await page.locator('#sticky-backdrop').evaluate(element=>getComputedStyle(element).backdropFilter)).not.toMatch(/blur\(/);
    await expect(page.locator('#sticky-links').getByText('#54.660',{exact:true})).toBeVisible();
    expect((await field.boundingBox()).height).toBeGreaterThanOrEqual(64);
    for(const selector of ['#sticky-clear','#sticky-done','#sticky-count']) {
        await expect(page.locator(selector)).toBeVisible();
        const box=await page.locator(selector).boundingBox();
        expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x+box.width).toBeLessThanOrEqual(391);
        expect(box.y+box.height).toBeLessThanOrEqual(361);
    }
    await panel.screenshot({path:info.outputPath('notes-mobile-keyboard-with-reference.png'),animations:'disabled'});
    await handleDialogs(page,dialog=>dialog.accept(),{once:true});
    await page.locator('#sticky-clear').click();
    await expect(field).toHaveValue('');
    await expect(page.locator('#sticky-clear')).toBeDisabled();
    await panel.screenshot({path:info.outputPath('notes-mobile-keyboard-maximized.png'),animations:'disabled'});
    await page.locator('#sticky-done').click();
    await expect(panel).not.toHaveClass(/open/);
    expect(errors).toEqual([]);
});

for(const theme of ['light','dark'])test('compact notes show only the editor and keep all controls visible at desktop and mobile widths in '+theme,async({page},info)=>{
    const errors=await start(page);
    await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    for(const [width,height] of [[1440,900],[1280,720],[390,844],[320,720]]) {
        await page.setViewportSize({width,height});
        const launcher=page.locator(width<1025?'#mobile-notes-toggle':'#sticky-tab');
        await launcher.click();
        const panel=page.locator('#sticky-notes-panel'),field=page.locator('#sticky-ta');
        await expect(panel).toHaveClass(/open/);
        await expect(field).toBeFocused();
        await panel.evaluate(async panel=>{
            await Promise.all(panel.getAnimations({subtree:true}).map(animation=>animation.finished.catch(()=>{})));
        });
        await expect(panel.locator('#sticky-title,#sticky-save-state,.sticky-hd,.sticky-privacy,.sn-notes-privacy')).toHaveCount(0);
        await expect(page.locator('#sticky-ft')).toBeHidden();
        const clearBox=await page.locator('#sticky-clear').boundingBox();
        for(const selector of ['#sticky-ta','#sticky-clear','#sticky-maximize-btn','#sticky-close','#sticky-count','#sticky-done']) {
            const control=page.locator(selector);
            await expect(control).toBeVisible();
            const box=await control.boundingBox();
            expect(box.x).toBeGreaterThanOrEqual(0);
            expect(box.x+box.width).toBeLessThanOrEqual(width+1);
            expect(box.y).toBeGreaterThanOrEqual(0);
            expect(box.y+box.height).toBeLessThanOrEqual(height+1);
            if(selector==='#sticky-maximize-btn'||selector==='#sticky-close') {
                expect(box.x).toBeGreaterThanOrEqual(clearBox.x+clearBox.width-1);
                expect(Math.abs((box.y+box.height/2)-(clearBox.y+clearBox.height/2))).toBeLessThanOrEqual(2);
            }
        }
        const textBox=await field.boundingBox(),panelBox=await panel.boundingBox();
        expect(panelBox.y).toBeGreaterThanOrEqual(12);
        expect(panelBox.y+panelBox.height).toBeLessThanOrEqual(height-12+1);
        expect(textBox.height/panelBox.height).toBeGreaterThan(0.65);
        expect(await panel.evaluate(element=>element.scrollWidth<=element.clientWidth+1)).toBe(true);
        expect(await page.locator('.editor-main').evaluate(element=>getComputedStyle(element).filter)).not.toMatch(/blur\(/);
        await panel.screenshot({path:info.outputPath('compact-notes-'+width+'-'+theme+'.png'),animations:'disabled'});
        await page.locator('#sticky-close').click();
        await expect(panel).not.toHaveClass(/open/);
        await expect(launcher).toBeFocused();
    }
    expect(errors).toEqual([]);
});

test('filter design coalesces mutation bursts and cancels count reads on suspend and dispose',async({page})=>{
    const errors=await start(page);
    await openFilters(page);
    for(const theme of ['light','dark']) {
        const palette=await page.evaluate(async theme=>{
            document.documentElement.dataset.theme=theme;
            const probe=document.createElement('span');probe.hidden=true;document.body.append(probe);
            const token=name=>{probe.style.color='var('+name+')';return getComputedStyle(probe).color;};
            const primary=token('--primary'),surface=token('--surface-3');probe.remove();
            const toggle=document.getElementById('af-comments');
            toggle.checked=false;
            await Promise.all(toggle.getAnimations().map(animation=>animation.finished.catch(()=>{})));
            const unchecked=getComputedStyle(toggle).backgroundColor;
            toggle.checked=true;
            await Promise.all(toggle.getAnimations().map(animation=>animation.finished.catch(()=>{})));
            return {primary,surface,unchecked,checked:getComputedStyle(toggle).backgroundColor,
                apply:getComputedStyle(document.getElementById('af-apply')).backgroundColor};
        },theme);
        expect(palette.apply).toBe(palette.primary);
        expect(palette.checked).toBe(palette.primary);
        expect(palette.unchecked).toBe(palette.surface);
    }
    const proof=await page.evaluate(async()=>{
        // Construct the published module on a detached surface. The running
        // editor and its private controller are never replaced or inspected.
        const surface=document.implementation.createHTMLDocument('Count lifecycle');
        for(const id of ['adv-filter-panel','editor-file-filter-toggle','char-limit-input','search-panel','search-input'])
            surface.body.append(document.getElementById(id).cloneNode(true));
        surface.getElementById('adv-filter-panel').classList.remove('open');
        surface.getElementById('char-limit-input').value='0';
        let time=0,identity=0;
        const tasks=new Map(),requests=[];
        const clock={setTimeout(callback,delay){const id=++identity;tasks.set(id,{callback,at:time+delay});return id;},
            clearTimeout(id){tasks.delete(id);}};
        async function advance(amount) {
            time+=amount;
            for(const [id,task] of [...tasks])if(task.at<=time){tasks.delete(id);task.callback();}
            await Promise.resolve();await Promise.resolve();await Promise.resolve();
        }
        const controller=ScriptNekoEditorSearch.create({document:surface,userId:1,
            createLifetime:()=>ScriptNekoEditorLifetime.create(clock),
            request:async path=>{requests.push(path);return {success:true,total:7,matches:[]};},
            collectMatches:async()=>({success:true,matches:[]}),collectQueue:async()=>({success:true,results:[]}),
            participants:()=>[],participantId:()=>null,userNames:()=>[],entries:()=>[],filterFiles:()=>{},
            mineOnly:()=>false,toggleMine:()=>{},closeHistory:()=>{},restoreView:()=>{},
            navigateResult:async()=>{},activateQueue:()=>{},t:key=>key,toast:()=>{}});
        controller.start();controller.toggleFilters();await advance(0);
        const initial=requests.length;
        for(let i=0;i<10;i++)controller.invalidateFilterCounts();
        const immediate=requests.length;
        await advance(224);const beforeDelay=requests.length;
        await advance(1);const afterDelay=requests.length;
        controller.invalidateFilterCounts();controller.suspend();
        const suspendedPending=tasks.size;
        await advance(300);const afterSuspend=requests.length;
        controller.resume();await advance(0);
        const resumed=requests.length;
        controller.invalidateFilterCounts();controller.dispose();
        const disposedPending=tasks.size;
        await advance(300);
        return {initial,immediate,beforeDelay,afterDelay,suspendedPending,afterSuspend,
            resumed,disposedPending,afterDispose:requests.length,
            bounded:requests.every(path=>new URL(path,location.origin).searchParams.get('limit')==='1')};
    });
    expect(proof.initial).toBe(3);
    expect(proof.immediate).toBe(3);
    expect(proof.beforeDelay).toBe(3);
    expect(proof.afterDelay).toBe(6);
    expect(proof.suspendedPending).toBe(0);
    expect(proof.afterSuspend).toBe(6);
    expect(proof.resumed).toBe(9);
    expect(proof.disposedPending).toBe(0);
    expect(proof.afterDispose).toBe(9);
    expect(proof.bounded).toBe(true);
    expect(errors).toEqual([]);
});
