'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium,expect}=require('@playwright/test');
const scripts=['i18n.js','editor-lifetime.js','editor-overlay.js'].map(file=>fs.readFileSync(path.join(__dirname,'../static',file),'utf8'));
const english={'hook.ovNext':'Next dialogue','hook.ovSettings':'Overlay settings','editor.translation':'Translation'};
const polish={'hook.ovNext':'Następny dialog','hook.ovSettings':'Ustawienia nakładki','editor.translation':'Tłumaczenie'};
const arabic={'hook.ovNext':'التالي','hook.ovSettings':'الإعدادات','editor.translation':'الترجمة'};
function bundle(language='pl') {
    return {schema_version:1,default_language:'en',language,revision:'a'.repeat(64),diagnostics:[],
        languages:[{language:'en',name:'English',native_name:'English',direction:'ltr'},
            {language:'pl',name:'Polish',native_name:'Polski',direction:'ltr'},
            {language:'ar',name:'Arabic',native_name:'العربية',direction:'rtl'}],
        catalogs:{en:english,[language]:{en:english,pl:polish,ar:arabic}[language]}};
}
let browser;
test.before(async()=>{browser=await chromium.launch({headless:true});});
test.after(async()=>{await browser?.close();});
for(const mode of ['standalone','picture-in-picture'])test(`${mode} locale changes stay scoped and preserve the editable draft across resume`,async()=>{
    const context=await browser.newContext(),page=await context.newPage(),errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    try {
        await page.route('http://overlay-localization.test/**',route=>{
            const url=new URL(route.request().url());
            if(url.pathname==='/api/v1/localization')return route.fulfill({json:bundle(url.searchParams.get('language'))});
            if(url.pathname==='/overlay.css')return route.fulfill({contentType:'text/css',body:''});
            return route.fulfill({contentType:'text/html; charset=utf-8',body:'<!doctype html><html lang="pl" dir="ltr"><head><meta charset="utf-8"><title>Editor</title></head><body><iframe id="pip"></iframe><script id="scriptneko-localization-bootstrap" type="application/json">'+JSON.stringify(bundle())+'</script></body></html>'});
        });
        await page.goto('http://overlay-localization.test/editor');
        for(const content of scripts)await page.addScriptTag({content});
        await page.evaluate(async mode=>{
            const entry={id:1,file_key:'dialogue.json',speaker:'Player',source_text:'Source remains literal',target_text:'Saved translation'};
            let draft=null;window.localeEvents=0;window.overlaySaves=0;
            document.addEventListener('i18n:changed',()=>{window.localeEvents++;});
            window.overlay=ScriptNekoEditorOverlay.create({document,window,localAllowed:false,canEdit:true,projectId:'a'.repeat(32),locale:'pl',stylesheet:'/overlay.css',
                createLifetime:()=>ScriptNekoEditorLifetime.create(window),selection:()=>({entry,index:0,total:2}),findEntry:()=>entry,draftContent:()=>draft,
                prepare:(_id,text)=>{draft=text;return true;},save:async()=>{window.overlaySaves++;return true;},previous:()=>{},next:()=>{},
                readPreference:()=>null,writePreference:()=>{},spellcheckEnabled:()=>false,spellcheckLanguage:()=> 'pl',toggleSpellcheck:()=>{},
                supported:()=>true,requestPiP:async()=>document.getElementById('pip').contentWindow,showBrowserLauncher:()=>{},
                createWindowControl:()=>{throw Error('Remote overlay must not access native controls');},
                t:I18N.t,translateDocument:scope=>I18N.apply(undefined,scope),esc:text=>text.replaceAll('&','&amp;').replaceAll('"','&quot;'),toast:()=>{}});
            if(mode==='standalone')overlay.enterStandalone();else await overlay.open();
        },mode);
        const surface=mode==='standalone'?page:page.frameLocator('#pip');
        await expect(surface.locator('#ov-next')).toHaveAttribute('title',polish['hook.ovNext']);
        await surface.locator('#ov-tgt').fill('Unsaved user text — not a localization key');
        const changed=async(language,dictionary,direction)=>{
            await page.evaluate(async language=>{window.localeEvents=0;await I18N.setLang(language);},language);
            assert.equal(await page.evaluate(()=>window.localeEvents),1);
            await expect(surface.locator('#ov-next')).toHaveAttribute('title',dictionary['hook.ovNext']);
            await expect(surface.locator('#ov-tgt')).toHaveAttribute('aria-label',dictionary['editor.translation']);
            await expect(surface.locator('#ov-tgt')).toHaveValue('Unsaved user text — not a localization key');
            await expect(surface.locator('html')).toHaveAttribute('lang',language);
            await expect(surface.locator('html')).toHaveAttribute('dir',direction);
        };
        await changed('en',english,'ltr');await changed('ar',arabic,'rtl');
        await page.evaluate(()=>{overlay.suspend();overlay.resume();overlay.suspend();overlay.resume();});
        await changed('pl',polish,'ltr');
        await expect(surface.locator('#ov-src')).toHaveText('Source remains literal');
        await page.evaluate(()=>overlay.dispose());
        assert.deepEqual(errors,[]);
    } finally {await context.close();}
});
