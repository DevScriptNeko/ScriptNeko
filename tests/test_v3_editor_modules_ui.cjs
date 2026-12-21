'use strict';
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {projectTab}=require('./editor_ui_public.cjs');
const {test,expect}=require('./editor_ui_transport.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const {simulatePiP,installPiPDocument,openPiP}=require('./editor_ui_overlay.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20237';
const chatThread=(page,key)=>page.locator('.sn-chat-window[data-chat-key="'+key+'"]');

async function start(page,{mobile=false,user=1}={}) {
    page.setDefaultTimeout(10000);
    await page.setViewportSize(mobile?{width:390,height:844}:{width:1440,height:1000});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>{
        const url=new URL(route.request().url());
        return url.origin===origin || (url.protocol==='blob:'&&url.origin===origin)?route.fallback():route.abort();
    });
    // Browser acceptance must never start an OS integration or public tunnel.
    await page.context().route(/\/(local-devices|local-overlay-windows|tunnel)(\/|$)/,route=>route.abort('blockedbyclient'));
    await page.goto(origin+'/__fixture_login?user='+user);
    await expect.poll(async()=>errors.length?errors.join('\n'):page.evaluate(()=>!!document.querySelector('#file-list [data-file-key]')),{timeout:15000}).toBe(true);
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('en'));
    await chooseFile(page,'dialogue.json');
    return errors;
}
const tab=projectTab;
const current=page=>page.evaluate(()=>scriptNekoTestHTTP.current());
async function waitForProjectSubscription(page) {
    // The 5 s join ACK window only starts after the transport connects.
    // Require both an accepted join for this project and a live editor.
    const project=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
    await expect.poll(()=>page.evaluate(()=>{
        const probe=window.scriptNekoTransportProbe,joined=probe.join(),live=window.ScriptNekoTranslationLive;
        let ready=false;
        if(live){const remove=live.subscribe(status=>{ready=status.ready;});remove();}
        return {connected:probe.socket()?.connected,ready,project:joined?.project_id,
            subscription:joined?.subscription_id,accepted:joined?.success,error:joined?.code};
    }),{timeout:15000}).toMatchObject({connected:true,ready:true,project,accepted:true,
        subscription:expect.stringMatching(/^[a-f0-9]{32}$/)});
}
async function restoreEntry(page,baseline) {
    const result=await page.evaluate(async baseline=>{
        const entries=await scriptNekoTestHTTP.entries(),entry=entries.find(row=>row.id===baseline.id);
        if(!entry)throw new Error('Missing original fixture entry');
        if(entry.target_text===baseline.target_text&&entry.entry_status===baseline.entry_status)return {success:true};
        return scriptNekoTestHTTP.patch(entry,{changes:{target_text:baseline.target_text,entry_status:baseline.entry_status},expected_revision:entry.revision,operation_id:scriptNekoApi.operationId()});
    },baseline);
    expect(result.success).toBe(true);
}
async function tools(page) {
    const button=page.locator('#mobile-tools-toggle');
    if(await button.isVisible()&&await button.getAttribute('aria-expanded')!=='true')await button.click();
}
async function fitsPage(page) {expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);}
async function notes(page) {if(!await page.locator('#sticky-notes-panel').evaluate(panel=>panel.classList.contains('open')))await page.locator('#mobile-notes-toggle').click();}

test('mobile file tree, exact dialogue search and expanded row controls save through the canonical editor',async({page},info)=>{
    const errors=await start(page,{mobile:true});
    await page.locator('#mobile-files-toggle').click();
    await expect(page.locator('#editor-files')).toBeVisible();
    await page.locator('#editor-file-filter-toggle').click();await expect(page.locator('#adv-filter-panel')).toHaveClass(/open/);
    await page.locator('#editor-file-filter-toggle').click();await page.keyboard.press('Escape');
    await expect(page.locator('#mobile-files-toggle')).toHaveAttribute('aria-expanded','false');
    await page.locator('#search-input').fill('54.661');await page.locator('#search-input').press('Enter');
    await expect(page.locator('#search-results-list .search-result-item')).toHaveCount(1);
    await page.locator('#search-results-list .search-result-item').click();
    await expect(page.locator('#meta-key')).toHaveText('54.661');
    await expect(page.locator('#search-panel')).toBeHidden();
    const baseline=await current(page),text='V3 mobile row '+Date.now()+' <literal>';
    await waitForProjectSubscription(page);
    // Hold only the published entry transport event; this keeps the same real
    // connection and lets us replay the actual own receipt after the user types.
    await page.evaluate(()=>{
        const socket=scriptNekoTransportProbe.socket();
        window.v3ModuleHeldEntryHandlers={socket,listeners:socket.listeners('entry_updated').slice()};
        socket.off('entry_updated');
    });
    let metadata=null,release;
    const held=new Promise(resolve=>release=resolve),routePath='**/api/v1/projects/*/documents/*/entries/*';
    const holdStatus=async route=>{
        if(route.request().method()!=='PATCH'||route.request().postDataJSON().changes?.entry_status!=='edited')return route.fallback();
        const response=await route.fetch();expect(response.status()).toBe(200);metadata=await response.json();
        await held;await route.fulfill({response});
    };
    await page.route(routePath,holdStatus,{times:1});
    try {
        await page.locator('#mobile-options-toggle').click();
        await expect(page.locator('#mobile-options-toggle')).toHaveAttribute('aria-expanded','true');
        await expect(page.locator('#editor-options-dialog')).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(page.locator('#editor-options-dialog')).toBeHidden();
        await expect(page.locator('#mobile-options-toggle')).toHaveAttribute('aria-expanded','false');
        await expect(page.locator('#pipeline-select')).toBeVisible();
        await page.locator('#char-limit-input').fill('120');
        await page.locator('#pipeline-select').selectOption('edited');
        await expect.poll(()=>metadata?.entries?.[0]?.entry_status).toBe('edited');
        await page.locator('#tgt-ta').fill(text);
        await page.evaluate(receipt=>{
            for(const listener of window.v3ModuleHeldEntryHandlers.listeners)listener(receipt.entries[0]);
        },metadata);
        const observed=await page.evaluate(id=>{
            const storage=scriptNekoTestStorage.editor(),held=window.v3ModuleHeldEntryHandlers;
            return {draft:storage.records[id] || null,draftKey:storage.key,draftScope:storage.scope,
                transport:{connected:held.socket.connected,heldListeners:held.listeners.length},
                key:document.querySelector('#meta-key')?.textContent,target:document.querySelector('#tgt-ta')?.value};
        },baseline.id);
        if(observed.draft?.remote?.entry_status!=='edited')await info.attach('metadata-replay-observation',{
            body:JSON.stringify({observed,baseline,receipt:metadata},null,2),contentType:'application/json'});
        expect(observed.draft?.remote?.entry_status).toBe('edited');
        // Exceed the real 900 ms debounce, then flush through the published
        // page boundary while the metadata ACK is still unavailable.
        await page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,1300)));
        expect((await current(page)).target_text).toBe(baseline.target_text);
        await expect(page.locator('#edit-conflict-dialog')).toHaveCount(0);
        await page.locator('#tgt-ta').fill(text+' newest');
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
        release();
        await expect.poll(async()=> (await current(page)).target_text).toBe(text+' newest');
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
        await expect(page.locator('#edit-conflict-dialog')).toHaveCount(0);
        await tab(page,'statistics');await tab(page,'editor');
        await expect(page.locator('#tgt-ta')).toHaveValue(text+' newest');await expect(page.locator('#char-limit-input')).toHaveValue('120');
        await fitsPage(page);await page.screenshot({path:info.outputPath('v3-mobile-editor-options.png'),fullPage:true});
        expect(errors).toEqual([]);
    } finally {
        release();await page.unroute(routePath,holdStatus);
        await page.evaluate(()=>{
            const held=window.v3ModuleHeldEntryHandlers;
            for(const listener of held.listeners)held.socket.on('entry_updated',listener);
            delete window.v3ModuleHeldEntryHandlers;
        });
        await restoreEntry(page,baseline);
    }
});

test('desktop comments, revision history and annotated image gallery remain functional in the V3 editor',async({page},info)=>{
    const errors=await start(page),baseline=await current(page),marker='V3 module history '+Date.now();
    const path='/entries/'+baseline.id+'/attachments';
    const before=await page.evaluate(path=>scriptNekoTestHTTP.request(path),path);expect(before.success).toBe(true);
    let uploaded=null;
    try {
        await page.locator('#tgt-ta').fill(marker);await expect.poll(async()=> (await current(page)).target_text).toBe(marker);
        await page.locator('#v2-tab-comments').click();
        const comment='V3 literal comment <caption> & "quotes" '+Date.now();
        await page.locator('#comment-input').fill(comment);await page.locator('[onclick="ScriptNekoEditor.actions.postComment()"]').click();
        await expect(page.locator('#comments-list')).toContainText(comment);await expect(page.locator('#comments-list caption')).toHaveCount(0);
        await expect(page.locator('#comment-input')).toHaveValue('');
        await tab(page,'tasks');await tab(page,'editor');
        await expect(page.locator('#comments-list')).toContainText(comment);
        const history=await page.evaluate(id=>scriptNekoTestHTTP.request('/entries/'+id+'/history'),baseline.id);
        expect(history.success).toBe(true);expect(history.history.some(row=>row.new_text===marker)).toBe(true);
        await page.locator('#v2-tab-history').click();await expect(page.locator('#history-list')).toContainText(marker);
        await page.locator('#v2-tab-attach').click();
        const png=await page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=240;canvas.height=120;const ctx=canvas.getContext('2d');ctx.fillStyle='#857de9';ctx.fillRect(0,0,240,120);return canvas.toDataURL('image/png').split(',')[1];});
        await page.locator('#attach-file-input').setInputFiles({name:'v3-module.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
        await expect(page.locator('#draw-modal')).toBeVisible();await page.locator('#draw-tool-text').click();
        await page.locator('#draw-canvas').click({position:{x:25,y:25}});await page.locator('.draw-text-input').fill('V3 literal caption');
        await page.locator('[onclick="ScriptNekoEditor.actions.saveDrawing()"]').click();await expect(page.locator('#draw-modal')).toBeHidden();
        await expect(page.locator('#attach-list .attach-thumb-item')).toHaveCount(before.attachments.length+1);
        const after=await page.evaluate(path=>scriptNekoTestHTTP.request(path),path);uploaded=after.attachments.find(row=>!before.attachments.some(old=>old.id===row.id));expect(uploaded?.id).toBeGreaterThan(0);
        await page.locator('#attachment-open-'+uploaded.id).click();await expect(page.locator('#attach-gallery-modal')).toBeVisible();
        await expect.poll(()=>page.locator('#attach-gallery-img').evaluate(img=>img.complete&&img.naturalWidth>0)).toBe(true);
        await page.screenshot({path:info.outputPath('v3-editor-gallery.png')});await page.keyboard.press('Escape');await expect(page.locator('#attach-gallery-modal')).toBeHidden();
        await page.locator('#attachment-open-'+uploaded.id).click();await handleDialogs(page, dialog=>dialog.accept(), {once:true});
        await page.locator('[onclick="ScriptNekoEditor.actions.deleteCurrentGalleryAttachment()"]').click();
        await expect.poll(async()=> (await page.evaluate(path=>scriptNekoTestHTTP.request(path),path)).attachments.some(row=>row.id===uploaded.id)).toBe(false);
        uploaded=null;expect(errors).toEqual([]);
    } finally {
        if(uploaded)expect((await page.evaluate(({path,id})=>scriptNekoTestHTTP.request(path+'/'+id,'DELETE',{operation_id:scriptNekoApi.operationId()}),{path,id:uploaded.id})).success).toBe(true);
        await restoreEntry(page,baseline);
    }
});

test('mobile two-session presence, waves, direct chat, entry notifications and private notes use real services',async({page,browser},info)=>{
    const errors=await start(page,{mobile:true});
    const features=await page.evaluate(()=>scriptNekoTestHTTP.request('/features'));expect(features.success).toBe(true);
    const roles=await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2/roles'));expect(Array.isArray(roles.roles)).toBe(true);
    const granted=await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2/roles','PUT',{roles:['translator','editor']}));expect(granted.roles).toEqual(['editor','translator']);
    const member=await browser.newPage();
    try {
        if(!features.allow_chat) {
            const enabled=await page.evaluate(features=>scriptNekoTestHTTP.request('/features','PATCH',{
                revision:features.revision,allow_chat:true,allow_user_uploads:features.allow_user_uploads,stats_public:features.stats_public,allow_graphics:features.allow_graphics
            }),features);
            expect(enabled.success).toBe(true);expect(enabled.allow_chat).toBe(true);
            expect(enabled.allow_user_uploads).toBe(features.allow_user_uploads);expect(enabled.stats_public).toBe(features.stats_public);
            expect(enabled.allow_graphics).toBe(features.allow_graphics);
        }
        const memberErrors=await start(member,{mobile:true,user:2});
        // A sender may see the new member before that member's join ACK arrives.
        await Promise.all([waitForProjectSubscription(page),waitForProjectSubscription(member)]);
        await expect(member.locator('.presence-avatar[title="fixture-admin"]')).toHaveCount(1);
        await tools(page);const avatar=page.locator('.presence-avatar[title="fixture-member"]');await expect(avatar).toBeVisible();
        await avatar.click();await page.locator('[onclick="ScriptNekoEditor.actions.presenceMenuWave()"]').click();
        await expect.poll(()=>member.evaluate(()=>scriptNekoTransportProbe.delivered('presence.v1.wave').payload?.from_participant_id)).toBe('user:1');
        await expect(member.locator('#ed-toast')).toContainText('fixture-admin');
        await avatar.click();await page.locator('#presence-menu-chat').click();const adminThread=chatThread(page,'user:2');
        await expect(adminThread.locator('.sn-chat-window-name')).toHaveText('fixture-member');
        await expect(adminThread.locator('[data-chat-action="send"]')).toBeEnabled();const message='V3 direct <literal> '+Date.now();
        await adminThread.locator('textarea').fill(message);await adminThread.locator('[data-chat-action="send"]').click();await expect(adminThread.locator('textarea')).toHaveValue('');
        await expect(adminThread.locator('.chat-messages')).toContainText(message);await expect(adminThread.locator('.chat-messages literal')).toHaveCount(0);
        await tools(member);await member.locator('#chat-bell').click();await member.locator('#chat-contact-user-1').click();
        const memberThread=chatThread(member,'user:1');await expect(memberThread.locator('.chat-messages')).toContainText(message);
        await memberThread.locator('[data-chat-action="close"]').click();await adminThread.locator('[data-chat-action="close"]').click();
        await page.keyboard.press('Escape');await member.keyboard.press('Escape');
        const entry=(await page.evaluate(()=>scriptNekoTestHTTP.entries())).find(row=>row.unit_id==='54.661'),notification='@all V3 notification <literal> '+Date.now();
        const added=await page.evaluate(({id,text})=>scriptNekoTestHTTP.request('/entries/'+id+'/comments','POST',{text,operation_id:scriptNekoApi.operationId()}),{id:entry.id,text:notification});expect(added.success).toBe(true);
        await tools(member);await member.locator('#notif-bell').click();
        const notice=member.locator('#notif-list .notif-item').filter({hasText:notification});await expect(notice).toBeVisible();await expect(notice.locator('literal')).toHaveCount(0);
        await notice.click();await expect.poll(async()=> (await current(member)).id).toBe(entry.id);await expect(member.locator('#notif-dropdown')).toBeHidden();await member.keyboard.press('Escape');
        await notes(page);const note='V3 private <literal> #54.661';await page.locator('#sticky-ta').fill(note);
        await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await notes(page);await expect(page.locator('#sticky-ta')).toHaveValue(note);
        await page.locator('#sticky-links').getByText('#54.661',{exact:true}).click();await expect(page.locator('#meta-key')).toHaveText('54.661');
        await notes(member);await expect(member.locator('#sticky-ta')).toHaveValue('');
        await fitsPage(page);await fitsPage(member);await page.screenshot({path:info.outputPath('v3-private-notes-mobile.png')});
        expect(errors).toEqual([]);expect(memberErrors).toEqual([]);
    } finally {
        try {await member.context().close();}
        finally {
            try {expect((await page.evaluate(roles=>scriptNekoTestHTTP.request('/members/2/roles','PUT',{roles}),roles.roles)).roles).toEqual([...roles.roles].sort());}
            finally {
                const latest=await page.evaluate(()=>scriptNekoTestHTTP.request('/features'));expect(latest.success).toBe(true);
                if(latest.allow_chat!==features.allow_chat) {
                    const restored=await page.evaluate(({latest,allow_chat})=>scriptNekoTestHTTP.request('/features','PATCH',{
                        revision:latest.revision,allow_chat,allow_user_uploads:latest.allow_user_uploads,stats_public:latest.stats_public,allow_graphics:latest.allow_graphics
                    }),{latest,allow_chat:features.allow_chat});
                    expect(restored.success).toBe(true);expect(restored.allow_chat).toBe(features.allow_chat);
                    expect(restored.allow_user_uploads).toBe(latest.allow_user_uploads);expect(restored.stats_public).toBe(latest.stats_public);
                    expect(restored.allow_graphics).toBe(latest.allow_graphics);
                }
            }
        }
    }
});

test('web overlay loads Neko CSS, persists options, saves bound text and closes without starting native integrations',async({page},info)=>{
    await page.addInitScript(simulatePiP);await installPiPDocument(page);
    const errors=await start(page);
    const appearance=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/appearance'));
    let popup=null,baseline=null,changedTheme=false;
    try {
        // Earlier theme tests legitimately leave another selected template.
        // Establish the named Neko precondition through the canonical command.
        if(appearance.selected!=='neko') {
            await selectTheme(page,'neko');changedTheme=true;
            await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
            await page.evaluate(()=>I18N.setLang('en'));await chooseFile(page,'dialogue.json');
        }
        baseline=await current(page);
        await page.locator('#hook-toolbar-badge').click();await expect(page.locator('#hook-settings-modal')).toBeVisible();
        await page.locator('#hook-launcher > summary').click();
        await page.locator('#launch-open-native-overlay').check();await expect(page.locator('#launch-open-overlay')).not.toBeChecked();expect(await page.locator('#launch-open-standalone-overlay').count()).toBe(0);
        await page.locator('[onclick="ScriptNekoEditor.actions.closeHookSettings()"]').click();
        await page.locator('#hook-toolbar-badge').click();
        if(!await page.locator('#hook-launcher').evaluate(node=>node.open))await page.locator('#hook-launcher > summary').click();
        await expect(page.locator('#launch-open-native-overlay')).toBeChecked();
        // Select PiP explicitly before opening: the native launcher is never called.
        await page.locator('#launch-open-overlay').check();await expect(page.locator('#launch-open-native-overlay')).not.toBeChecked();
        await page.locator('[onclick="ScriptNekoEditor.actions.closeHookSettings()"]').click();
        popup=await openPiP(page);
        await expect(popup.locator('link[rel="stylesheet"]')).toHaveAttribute('href',/\/appearance\/assets\/neko\/overlay-editor\.css/);
        await expect.poll(()=>popup.evaluate(()=>getComputedStyle(document.body).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)');
        await popup.locator('#ov-gear').click();await popup.locator('#ov-set-src').check();
        await popup.locator('#ov-set-fs').evaluate(input=>{input.value='18';input.dispatchEvent(new Event('input',{bubbles:true}));});
        await expect(popup.locator('#ov-set-fs-val')).toHaveText('18px');
        // The compact overlay gives settings the full body until dismissed.
        await popup.keyboard.press('Escape');
        await expect(popup.locator('#ov-settings')).toBeHidden();
        await expect(popup.locator('#ov-src')).toBeVisible();
        const text='V3 bound overlay '+Date.now();await popup.locator('#ov-tgt').fill(text);await popup.locator('#ov-tgt').press('Control+Enter');
        await expect.poll(async()=> (await current(page)).target_text).toBe(text);await expect(page.locator('#tgt-ta')).toHaveValue(text);
        await popup.screenshot({path:info.outputPath('v3-web-overlay.png')});
        // PiP uses the browser frame's close control; its custom close button is
        // reserved for standalone frameless mode by the Neko stylesheet.
        await Promise.all([popup.waitForEvent('close',{timeout:5000}),popup.close()]);popup=null;
        popup=await openPiP(page);await expect(popup.locator('#ov-tgt')).toHaveValue(text);await popup.locator('#ov-gear').click();await expect(popup.locator('#ov-set-src')).toBeChecked();await expect(popup.locator('#ov-set-fs')).toHaveValue('18');
        expect(errors).toEqual([]);
    } finally {
        try {if(popup&&!popup.isClosed())await popup.close();if(baseline)await restoreEntry(page,baseline);}
        finally {if(changedTheme)await selectTheme(page,appearance.selected);}
    }
});
