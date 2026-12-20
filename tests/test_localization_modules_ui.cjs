'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const {chooseEditorExport}=require('./editor_ui_exports.cjs');
const {installProjectFixtures}=require('./project_identity_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136';
test.beforeEach(async({page})=>{
    await installProjectFixtures(page);
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
});
async function communityCatalog(page,messages={}){
    await page.route('**/api/v1/localization*',async route=>{
        const response=await route.fetch(),value=await response.json();
        value.revision='f'.repeat(64);
        // Czech may already ship with the host. Replace its metadata without
        // introducing a duplicate language or hiding duplicates from the API.
        const locale={language:'cs',name:'Czech',native_name:'Test locale',direction:'ltr'};
        const index=value.languages.findIndex(item=>item.language===locale.language);
        if(index<0)value.languages.push(locale);
        else value.languages[index]=locale;
        value.language=new URL(route.request().url()).searchParams.get('language')==='cs'?'cs':'en';
        value.catalogs=value.language==='cs'?{en:value.catalogs.en,cs:messages}:{en:value.catalogs.en};
        await route.fulfill({response,json:value});
    });
    await page.evaluate(async()=>{await I18N.setLang('en');await I18N.refresh();await I18N.setLang('cs');});
}
async function login(page){
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
}

test('community locale updates mobile labels, memory and counters without replacing the active translation draft',async({page})=>{
    await page.setViewportSize({width:390,height:844});await login(page);
    await page.route('**/translation-memory/suggestions',route=>route.fulfill({json:{success:true,suggestions:[{
        source_text:'Source text',target_text:'Memory target',match_type:'exact',similarity:1,usage_count:4
    }]}}));
    await chooseFile(page,'dialogue.json');
    await expect(page.locator('.tm-card')).toHaveCount(1);
    const draft='Locale switch keeps <literal> text';
    await page.locator('#tgt-ta').fill(draft);
    await page.locator('#tgt-ta').evaluate(node=>{node.focus();node.setSelectionRange(2,7);});
    await communityCatalog(page,{'mobile.options':'Volby <img src=x onerror=alert(1)>','tm.exactMetadata':'Paměť · {count}×'});
    await expect(page.locator('#mobile-options-toggle')).toContainText('Volby <img src=x onerror=alert(1)>');
    expect(await page.locator('#mobile-options-toggle img').count()).toBe(0);
    await expect(page.locator('.tm-cnt')).toHaveText('Paměť · 4×');
    await expect(page.locator('#tgt-ta')).toHaveValue(draft);
    await expect(page.locator('#tgt-char-count')).toHaveText(await page.evaluate(count=>I18N.t('editor.characterCount',{count}),[...draft].length));
    await expect(page.locator('#notif-bell')).toHaveAttribute('aria-label',await page.evaluate(()=>I18N.t('mobile.notifications')));
    expect(await page.locator('#tgt-ta').evaluate(node=>({active:document.activeElement===node,start:node.selectionStart,end:node.selectionEnd}))).toEqual({active:true,start:2,end:7});
    await page.evaluate(()=>I18N.setLang('en'));
    await expect(page.locator('.tm-cnt')).toHaveText(await page.evaluate(()=>I18N.t('tm.exactMetadata',{count:4})));
    await expect(page.locator('#tgt-ta')).toHaveValue(draft);
});

test('edited ZIP keeps the current locale after an in-flight download settles',async({page})=>{
    await page.setViewportSize({width:1280,height:900});await login(page);
    await page.evaluate(()=>scriptNekoApi.request('/__fixture_export',{json:{}}));
    await page.goto(origin+'/editor/ExportFixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await chooseFile(page,'dialogue.json');
    let held=false,release;
    await page.route('**/exports/edited',async route=>{
        const response=await route.fetch();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});
    });
    try{
        await chooseEditorExport(page);await expect.poll(()=>held).toBe(true);
        await communityCatalog(page,{'editor.preparingFile':'Příprava…','editor.downloadFiles':'Stáhnout soubory'});
        await expect(page.locator('#download-files-btn')).toContainText('Příprava…');
        const download=page.waitForEvent('download');release();await download;
        await expect(page.locator('#download-files-btn')).toHaveAccessibleName('Stáhnout soubory');
        await expect(page.locator('#download-files-btn')).toHaveText('');
        await expect(page.locator('#download-files-btn > svg')).toHaveCount(1);
        await expect(page.locator('#download-files-btn')).toHaveAttribute('title','Stáhnout soubory');
        await page.evaluate(()=>I18N.setLang('en'));
        await expect(page.locator('#download-files-btn')).toHaveAccessibleName(await page.evaluate(()=>I18N.t('editor.downloadFiles')));
        await expect(page.locator('#download-files-btn > svg')).toHaveCount(1);
        await expect(page.locator('#download-files-btn')).toBeEnabled();
    }finally{release?.();await page.unrouteAll({behavior:'wait'});}
});

test('review labels change locale while textbox identity and selection survive',async({page})=>{
    await page.setViewportSize({width:1280,height:900});await login(page);
    const {folder}=await page.evaluate(()=>scriptNekoApi.request('/__fixture_review',{json:{}}));
    await page.goto(origin+'/');
    await page.evaluate(async folder=>openReviewEditor(folder+'/a.json',await fixtureReviewDestination(folder+'/a.json')),folder);
    const target=page.locator('#target-0');await expect(target).toBeVisible();await target.fill('Retained review draft');
    await target.evaluate(node=>{window.reviewTextareaIdentity=node;node.focus();node.setSelectionRange(3,8);});
    await communityCatalog(page,{'review.translationForEntry':'Překlad — {key}','review.revertTitle':'Vrátit původní text','review.original':'Originál'});
    await expect(target).toHaveValue('Retained review draft');
    await expect(target).toHaveAttribute('aria-label',/Překlad — /);
    await expect(page.locator('.btn-revert').first()).toHaveAttribute('title','Vrátit původní text');
    await expect(page.locator('.rev-source').first()).toHaveAttribute('data-label','Originál');
    expect(await target.evaluate(node=>({same:window.reviewTextareaIdentity===node,active:document.activeElement===node,start:node.selectionStart,end:node.selectionEnd}))).toEqual({same:true,active:true,start:3,end:8});
});
