'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;

async function drafts(page){
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
    // Display-only projections exercise server drafts without changing project data.
    await page.route('**/api/v1/dashboard',async route=>{
        const response=await route.fetch(),data=await response.json(),source=Object.values(data.projects)[0];
        const projects={};
        for(const [index,folder,name] of [[1,'GeneratedFolder',''],[2,'WhitespaceFolder',' \t '],[3,'NamedFolder','A <literal> title']]){
            const id=String(index).repeat(32);projects[id]={...source,id,folder,name,status:'draft'};
        }
        await route.fulfill({response,json:{...data,projects}});
    });
    expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
    await page.goto(origin+'/');
    await expect(page.locator('.draft-section[data-folder=GeneratedFolder]')).toBeVisible();
    await page.evaluate(async()=>{
        const store=createWizardDraftStore();store.read();await store.write(ScriptNekoWizardDrafts.empty());
        await fetchStatusSnapshot();
    });
    await expect(page.locator('.draft-section[data-folder=""]')).toBeVisible();
    return errors;
}

test('unnamed server and browser drafts use a translated title and preserve literal named drafts',async({page})=>{
    const errors=await drafts(page);
    for(const [language,title,badge] of [['en','Untitled','Draft'],['pl','Bez tytułu','Szkic'],['ko','제목 없음','초안']]){
        await page.evaluate(async language=>{await I18N.setLang(language);await fetchStatusSnapshot();},language);
        for(const folder of ['GeneratedFolder','WhitespaceFolder','']){
            const card=page.locator('.draft-section[data-folder="'+folder+'"]');
            await expect(card.locator('.project-name')).toHaveText('📝 '+title);
            await expect(card.locator('.draft-badge')).toHaveText(badge);
        }
        await expect(page.locator('.draft-section[data-folder=NamedFolder] .project-name')).toHaveText('📝 A <literal> title');
        await expect(page.locator('.draft-section literal')).toHaveCount(0);
    }
    expect(errors).toEqual([]);
});

test('draft badges retain readable text in both themes on desktop and mobile',async({page},info)=>{
    const errors=await drafts(page);
    for(const theme of ['light','dark'])for(const width of [1280,390]){
        await page.setViewportSize({width,height:850});
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        const badge=page.locator('.draft-section[data-folder=GeneratedFolder] .draft-badge');
        await expect(badge).toBeVisible();
        const contrast=await badge.evaluate(node=>{
            const style=getComputedStyle(node);
            const luminance=css=>{
                const rgb=css.match(/[\d.]+/g).slice(0,3).map(value=>Number(value)/255)
                    .map(value=>value<=0.04045?value/12.92:((value+0.055)/1.055)**2.4);
                return rgb[0]*0.2126+rgb[1]*0.7152+rgb[2]*0.0722;
            };
            const text=luminance(style.color),background=luminance(style.backgroundColor);
            return (Math.max(text,background)+0.05)/(Math.min(text,background)+0.05);
        });
        expect(contrast).toBeGreaterThanOrEqual(4.5);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        await page.screenshot({path:info.outputPath('draft-badges-'+theme+'-'+width+'.png'),fullPage:true,animations:'disabled'});
    }
    expect(errors).toEqual([]);
});
