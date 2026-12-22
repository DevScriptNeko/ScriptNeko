'use strict';
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');

const {projectTab}=require('./editor_ui_public.cjs');
const {globalSection,translationSection}=require('./settings_ui_public.cjs');
const {test,expect,leaveWorkspace}=require('./editor_ui_public.cjs');
test.afterEach(leaveWorkspace);
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20237';

async function start(page,{mobile=false}={}) {
    await page.setViewportSize(mobile?{width:390,height:844}:{width:1440,height:1000});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('pl'));
}
const tab=projectTab;
const hasNoOverflow=async page=>expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);

test('project filters count each project own work and empty projection resets the counters',async({page})=>{
    await start(page);
    try {
        await checkProjectFilters(page);
    } finally {
        await page.unrouteAll({behavior:'wait'});
    }
});
async function checkProjectFilters(page){
    // Seed both projections once. A background dashboard poll can outlive the last assertion.
    const response=await page.request.get(origin+'/api/v1/dashboard');
    expect(response.ok()).toBe(true);
    const data=await response.json();
    const existing=Object.values(data.projects).find(project=>project.folder==='Fixture');
    expect(existing).toBeTruthy();
    const pending={...existing,progress:{...existing.progress,tasks:{done:0,total:0,percent:0}},id:'b'.repeat(32),folder:'PendingProject',name:'Pending project',files:{'later.json':{...Object.values(existing.files)[0],status:'pending',progress:0}}};
    const running={...existing,status:'active',progress:{...existing.progress,tasks:{done:0,total:1,percent:0}},files:{'working.json':{...Object.values(existing.files)[0],status:'processing',progress:25}}};
    let empty=false;
    await page.route('**/api/v1/dashboard',route=>route.fulfill({json:{...data,is_processing:!empty,projects:empty?{}:{[running.id]:running,[pending.id]:pending},unassigned:{}}}));
    await page.goto(origin+'/');
    await expect(page.locator('[data-project-count="all"]')).toHaveText('2');
    await expect(page.locator('[data-project-filter-count="tasks"]')).toHaveText('1');
    await expect(page.locator('[data-project-filter-count="recent"]')).toHaveText('1');
    await page.locator('[data-project-filter="tasks"]').click();
    await expect(page.locator('.project-section:visible')).toHaveCount(1);
    await expect(page.locator('.project-section:visible .v3-project-link')).toHaveText('Fixture');
    await page.locator('[data-project-filter="recent"]').click();
    await expect(page.locator('.project-section:visible .v3-project-link')).toHaveText('Fixture');
    empty=true;await page.evaluate(()=>fetchStatusSnapshot());
    await expect(page.locator('.projects-empty')).toBeVisible();
    await expect(page.locator('[data-project-count="all"]')).toHaveText('0');
    await expect(page.locator('[data-project-filter-count="tasks"]')).toHaveText('0');
    await expect(page.locator('[data-project-filter-count="recent"]')).toHaveText('0');
}

test('projects open the editor; full global settings keep plugin and theme administration',async({page},info)=>{
    await start(page);await page.goto(origin+'/');
    const fixture=page.locator('.project-section[data-folder="Fixture"]');
    await expect(fixture.locator('.v3-project-link')).toHaveCount(1);
    await page.locator('.v3-nav [data-v3-tab="settings"]').click();
    await expect(page).toHaveURL(/#tab=settings$/);
    await expect(page.locator('#settings-modal')).toBeVisible();
    await expect(page.locator('#settings-modal')).not.toHaveAttribute('role','dialog');
    await expect(page.locator('#settings-modal')).not.toHaveAttribute('aria-modal','true');
    const initial=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/global'));
    await translationSection(page,'defaults');
    await expect(page.locator('#max-retries')).toHaveValue(String(initial.values.MAX_RETRIES));
    await expect(page.locator('#default-project-prompt')).toHaveValue(initial.values.default_project_prompt);
    await page.keyboard.press('Escape');
    await expect(page).toHaveURL(/#tab=settings$/);
    await expect(page.locator('#settings-modal')).toBeVisible();
    await page.locator('#max-retries').fill(initial.values.MAX_RETRIES===0?'1':'0');
    await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
    await expect(page.locator('#translation-settings-status')).toContainText('Zapisano.');
    expect((await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/global'))).values.MAX_RETRIES).toBe(initial.values.MAX_RETRIES===0?1:0);
    await page.locator('#max-retries').fill(String(initial.values.MAX_RETRIES));
    await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
    await expect(page.locator('#translation-settings-status')).toContainText('Zapisano.');
    expect((await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/global'))).values).toEqual(initial.values);
    await page.reload();
    await expect(page).toHaveURL(/#tab=settings$/);
    await translationSection(page,'defaults');
    await expect(page.locator('#max-retries')).toHaveValue(String(initial.values.MAX_RETRIES));
    await expect(page.locator('#default-project-prompt')).toHaveValue(initial.values.default_project_prompt);
    await globalSection(page,'plugins');
    await expect(page.locator('#settings-plugins')).toBeVisible();
    await page.locator('.v3-nav [data-v3-tab="projects"]').click();
    const projectId=await fixture.getAttribute('data-project-id');
    await fixture.locator('.v3-project-link').click();
    await expect(page).toHaveURL(origin+'/editor/Fixture/?project_id='+encodeURIComponent(projectId));
    await expect(page.locator('#v3-editor-panel')).toBeVisible();
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>ScriptNekoEditor.actions.openFile('dialogue.json'));
    await expect(page.locator('#tgt-ta')).toBeVisible();
    expect(await page.evaluate(()=>ScriptNekoWorkspace.init()===ScriptNekoWorkspace.init())).toBe(true);
    await hasNoOverflow(page);
    await page.screenshot({path:info.outputPath('v3-editor-desktop.png'),fullPage:true});
});

test('project tabs, deep links and browser back preserve translation edits and nested dialog semantics',async({page})=>{
    await start(page);await page.evaluate(()=>ScriptNekoEditor.actions.openFile('dialogue.json'));
    const text='V3 navigation '+Date.now();await page.locator('#tgt-ta').fill(text);
    await tab(page,'glossary');await expect(page.locator('#glossary-modal')).toBeVisible();
    await tab(page,'statistics');await expect(page.locator('#stats-modal')).toBeVisible();
    await page.goBack();await expect(page.locator('#glossary-modal')).toBeVisible();
    await tab(page,'editor');await expect(page.locator('#tgt-ta')).toHaveValue(text);
    await expect.poll(async()=>{const row=await page.evaluate(()=>scriptNekoTestHTTP.current());return row?.target_text;}).toBe(text);
    await tab(page,'settings');await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect(page.locator('#settings-modal')).toBeVisible();
    await expect(page.locator('#v3-project-configuration')).toBeVisible();
    await expect(page.locator('#settings-modal')).not.toHaveAttribute('aria-modal','true');
    await tab(page,'editor');await page.locator('#user-avatar-btn').click();await page.locator('#user-dropdown [data-account-open]').click();
    await expect(page.locator('.self-account-dialog')).toBeVisible();
});

test('glossary search, JSON transfer and bulk selection use the real revision API',async({page})=>{
    await start(page);await tab(page,'glossary');
    const title='V3-term-'+Date.now();
    await page.locator('#gls-term').fill(title);await page.locator('#gls-trans').fill('tłumaczenie');await page.locator('#gls-notes').fill('notatka');
    await page.locator('#gls-submit-btn').click();await expect(page.locator('#glossary-list')).toContainText(title);
    await page.locator('#gls-search').fill(title);await expect(page.locator('.gls-item')).toHaveCount(1);
    await page.locator('#gls-open-export-btn').click();await expect(page.locator('#gls-export-dialog')).toBeVisible();
    await page.locator('#gls-export-format').selectOption('json');
    const download=page.waitForEvent('download');await page.locator('#gls-export-btn').click();expect((await download).suggestedFilename()).toBe('glossary.json');
    await expect(page.locator('#gls-export-dialog')).toBeHidden();
    await page.locator('.gls-select').check();await handleDialogs(page, dialog=>dialog.accept(), {once:true});await page.locator('#gls-bulk-delete-btn').click();
    await expect(page.locator('#glossary-list')).not.toContainText(title);
    await page.locator('#gls-search').fill('');
    await handleDialogs(page, dialog=>dialog.accept(), {once:true});
    await page.locator('#gls-open-import-btn').click();await expect(page.locator('#gls-import-dialog')).toBeVisible();
    await expect(page.locator('#gls-import-btn')).toBeEnabled();
    await page.locator('#gls-import-file').setInputFiles({name:'glossary.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({format:'scriptneko-glossary',version:1,terms:[{term:title,translation:'zaimportowane',notes:'zachowane'}]}))});
    await expect(page.locator('#glossary-list')).toContainText('zaimportowane');
    await expect(page.locator('#glossary-list')).toContainText('zachowane');
});

test('settings forms and editor support light/dark mobile without overlaying page panels',async({page},info)=>{
    await start(page,{mobile:true});
    for(const theme of ['light','dark']) {
        await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;localStorage.setItem('gtr_theme',theme);},theme);
        await page.evaluate(()=>ScriptNekoEditor.actions.openFile('dialogue.json'));
        await expect(page.locator('#tgt-ta')).toBeVisible();await hasNoOverflow(page);
        const geometry=await page.evaluate(()=>{const a=getComputedStyle(document.getElementById('tgt-ta')),b=getComputedStyle(document.getElementById('tgt-backdrop'));return ['fontFamily','fontSize','lineHeight','letterSpacing','paddingTop','paddingLeft'].map(key=>[a[key],b[key]]);});
        for(const [a,b] of geometry)expect(a).toBe(b);
        await page.screenshot({path:info.outputPath('v3-editor-'+theme+'-mobile.png'),fullPage:true});
        await tab(page,'settings');await hasNoOverflow(page);
        await expect(page.locator('#v3-project-configuration')).toBeVisible();
        await page.screenshot({path:info.outputPath('v3-settings-'+theme+'-mobile.png'),fullPage:true});
        await tab(page,'editor');
    }
    await page.locator('.v3-menu-toggle').click();await expect(page.locator('#v3-sidebar')).toBeVisible();
    await expect(page.locator('.v3-main')).toHaveAttribute('inert','');
    await expect(page.locator('#v3-sidebar [data-account-open]')).toHaveCount(0);
    await page.keyboard.press('Escape');await expect(page.locator('.v3-menu-toggle')).toBeFocused();
    await expect(page.locator('.v3-main')).not.toHaveAttribute('inert','');
    await page.locator('#mobile-tools-toggle').click();await page.locator('#user-avatar-btn').click();
    await page.locator('#user-dropdown [data-account-open]').click();
    await expect(page.locator('.self-account-dialog')).toBeVisible();
    await expect(page.locator('#self-current')).toBeEnabled();
    await page.locator('#self-current').focus();
    await page.keyboard.press('Tab');await expect(page.locator('#self-new')).toBeFocused();
    await page.keyboard.press('Tab');await expect(page.locator('#self-confirm')).toBeFocused();
    await page.keyboard.press('Escape');await expect(page.locator('.self-account-dialog')).not.toBeVisible();
    // The real account launcher releases its tools sheet before opening the
    // native dialog. Closing the dialog restores the persistent Menu button.
    await expect(page.locator('body')).not.toHaveClass(/mobile-tools-open|mobile-scroll-locked/);
    await expect(page.locator('#mobile-tools-toggle')).toBeFocused();
    await page.locator('.v3-menu-toggle').click();
    await page.locator('.v3-nav-close').click();await expect(page.locator('.v3-menu-toggle')).toHaveAttribute('aria-expanded','false');
    await expect(page.locator('.v3-main')).not.toHaveAttribute('inert','');
    await page.setViewportSize({width:360,height:800});await hasNoOverflow(page);
    await page.locator('.v3-menu-toggle').click();
    await page.setViewportSize({width:1440,height:1000});
    await expect(page.locator('.v3-main')).not.toHaveAttribute('inert','');
});
