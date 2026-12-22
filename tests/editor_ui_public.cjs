/* Test reads use published DOM/events, HTTP and durable storage; no runtime references. */
const base=require('@playwright/test');
const {installStorageProbe}=require('./editor_ui_storage.cjs');
function installPublicObservation(){
    const wait=window.setTimeout.bind(window);
    let ready=false,selectedName=null;
    document.addEventListener('editor:ready',()=>{ready=true;});
    document.addEventListener('editor:file-selected',event=>{selectedName=event.detail.name;});
    const config=()=>JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    const request=(path,method='GET',json=null,options={})=>scriptNekoApi.result(
        `/api/v1/projects/${encodeURIComponent(config().PROJECT_ID)}${path}`,
        {method,...(json===null?{}:{json}),...options,
            headers:{...(method==='GET'?{'X-ScriptNeko-Test-Observation':'1'}:{}),...options.headers}});
    const fileKey=()=>document.getElementById('meta-file')?.textContent.replace(/^File: /,'')
        || document.querySelector('#file-list .file-item[aria-pressed="true"]')?.getAttribute('aria-label')
        || selectedName;
    const index=()=>parseInt(document.getElementById('dlg-counter')?.textContent,10)-1;
    async function file(){const result=await request('/files');if(!result.success)throw Error(result.error);return result.files.find(row=>row.file_key===fileKey()||row.filename===fileKey())||null;}
    async function readDocument(selected){
        let id=selected.document_id;
        if(!id){const files=await request('/files');if(!files.success)return files;id=files.files.find(row=>row.file_key===selected.file_key)?.document_id;}
        if(!id)return {success:false,error:'Document is unavailable'};
        return ScriptNekoDialogueQueries.collect(request,`/documents/${encodeURIComponent(id)}/entries`,'dialogues',{},()=>true);
    }
    async function entries(){
        const selected=await file();if(!selected)return [];
        const result=await readDocument(selected);
        if(!result.success)throw Error(result.error);return result.dialogues;
    }
    async function current(){
        const unit=document.getElementById('meta-key')?.textContent;
        return (await entries()).find(row=>String(row.unit_id)===unit)||null;
    }
    async function readyDOM(){
        while(!ready){
            if(document.getElementById('file-list-status')?.textContent.trim()
                ||document.getElementById('file-list')?.textContent.includes('No project files found.'))return;
            // Completion is a published event/status, independent of rendering
            // frames in a background or temporarily throttled browser page.
            await new Promise(resolve=>wait(resolve,10));
        }
    }
    async function selectIndex(destination){
        // Themes can navigate by canonical identity without issuing thousands of
        // transient view reads. Small steps still exercise the native controls.
        if(Math.abs(index()-destination)>100){
            const row=(await entries())[destination];
            if(!row||!await ScriptNekoEditor.actions.navigateToEntry(row.file_key,row.id))throw Error('Destination is unavailable');
            if(index()!==destination)throw Error('Canonical navigation selected a different index');
            return;
        }
        for(let attempts=0;index()!==destination&&attempts<1000;attempts++){
            const before=index(),button=document.getElementById(before<destination?'btn-next':'btn-prev');
            if(!button||button.disabled)throw Error('Destination is unavailable through editor navigation');
            button.click();if(index()===before)throw Error('Editor navigation did not advance');
        }
        if(index()!==destination)throw Error('Editor navigation exceeded its bound');
    }
    async function saveCurrent(text){
        const field=document.getElementById('tgt-ta');
        if(field.readOnly)throw Error('Selected translation is read-only');
        field.value=text;field.dispatchEvent(new Event('input',{bubbles:true}));
        window.dispatchEvent(new Event('beforeunload'));
        for(let attempt=0;attempt<6000;attempt++){
            await new Promise(resolve=>wait(resolve,10));
            const indicator=document.getElementById('save-indicator');
            if(indicator.classList.contains('saved')&&!field.classList.contains('dirty'))return true;
            if(indicator.textContent==='Save failed'||document.getElementById('edit-conflict-dialog'))return false;
        }
        throw Error('Translation did not settle after explicit navigation flush');
    }
    const patch=(entry,body)=>request(`/documents/${encodeURIComponent(entry.document_id)}/entries/${entry.id}`,'PATCH',body);
    window.scriptNekoTestHTTP=Object.freeze({config,request,file,fileKey,entries,current,index,readDocument,patch});
    window.scriptNekoTestDOM=Object.freeze({ready:readyDOM,selectIndex,saveCurrent,
        input:()=>document.getElementById('tgt-ta').dispatchEvent(new Event('input',{bubbles:true})),
        flush:()=>window.dispatchEvent(new Event('beforeunload'))});
}
const installed=new WeakSet();
async function installPublic(surface){
    const context=typeof surface.context==='function'?surface.context():surface;
    if(installed.has(context))return;installed.add(context);
    await context.addInitScript(installPublicObservation);await context.addInitScript(installStorageProbe);
}
const test=base.test.extend({
    context:async({context},use)=>{await installPublic(context);await use(context);},
    browser:async({browser},use)=>{
        const proxy=new Proxy(browser,{get(target,key){
            if(key==='newPage'||key==='newContext')return async(...args)=>{const surface=await target[key](...args);await installPublic(surface);return surface;};
            const value=Reflect.get(target,key);return typeof value==='function'?value.bind(target):value;
        }});await use(proxy);
    }
});
/** Open the actual responsive sidebar before addressing one of its links. */
async function openWorkspaceNavigation(page,{keyboard=false}={}) {
    // The editor can signal readiness before the mobile toolbar finishes
    // loading. Keep keyboard navigation on the keyboard through the drawer.
    await page.waitForLoadState('load');
    const navigation=page.locator('.v3-nav');
    const toggle=page.locator('.v3-menu-toggle:visible');
    if(await toggle.count() && await toggle.getAttribute('aria-expanded')!=='true'){
        if(keyboard)await toggle.press('Enter');
        else await toggle.click();
        await base.expect(toggle).toHaveAttribute('aria-expanded','true');
    }
    await base.expect(navigation).toBeVisible();
}
/** Select a project view through the same sidebar used by people on desktop/mobile. */
async function projectTab(page,name,{keyboard=false}={}) {
    await openWorkspaceNavigation(page,{keyboard});
    const target=page.locator('.v3-nav [data-v3-tab="'+name+'"]');
    if(keyboard){await target.focus();await page.keyboard.press('Enter');}else await target.click();
    await base.expect(page.locator('body')).toHaveAttribute('data-v3-tab',name);
}
/** Select the visible section of the current Project Settings page. */
async function projectSettingsSection(page,name,{keyboard=false}={}) {
    const target=page.locator('#project-settings-tab-'+name);
    const chooser=page.locator('#project-settings-section-select');
    if(await chooser.isVisible()) {
        await chooser.selectOption(name);
        await base.expect(chooser).toHaveValue(name);
    } else {
        await base.expect(target).toBeVisible();
        if(keyboard){await target.focus();await page.keyboard.press('Enter');}else await target.click();
    }
    await base.expect(target).toHaveAttribute('aria-selected','true');
}
/** Select a character workspace section through the responsive public controls. */
async function projectCharactersSection(page,name='list') {
    if(await page.locator('body').getAttribute('data-v3-tab')!=='characters')await projectTab(page,'characters');
    const target=page.locator('#v3-characters-tab-'+name),chooser=page.locator('#v3-characters-section-select');
    if(await chooser.isVisible())await chooser.selectOption(name);
    else await target.click();
    await base.expect(target).toHaveAttribute('aria-selected','true');
}
/** Source scanning and import review belong to project settings, not the file drawer. */
async function projectTools(page) {
    const drawer=page.locator('#mobile-files-toggle');
    if(await drawer.isVisible() && await drawer.getAttribute('aria-expanded')==='true') {
        await page.locator('#editor-files [data-mobile-close]').click();
        await base.expect(drawer).toHaveAttribute('aria-expanded','false');
    }
    await projectTab(page,'settings');
    await projectSettingsSection(page,'tools');
    await base.expect(page.locator('#v3-settings-tools')).toBeVisible();
}
// Firefox can discard the fixture cookies before the final Socket.IO CLOSE
// when Playwright destroys a context. Navigate while still authenticated so
// pagehide can release the connection before the next test reuses the account.
async function leaveWorkspace({page,browserName}) {
    if(browserName!=='firefox'||page.isClosed()||!page.url().startsWith('http://127.0.0.1:'))return;
    const response=await page.goto(new URL('/__fixture_health',page.url()).href);
    base.expect(response.status()).toBe(200);
}
module.exports={test,expect:base.expect,installPublic,leaveWorkspace,openWorkspaceNavigation,projectTab,projectSettingsSection,projectCharactersSection,projectTools};
