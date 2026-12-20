const {test,expect}=require('@playwright/test');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const dictionaries=Object.fromEntries(['en','pl'].map(language=>[language,JSON.parse(fs.readFileSync(path.join(root,'locales',language+'.json'),'utf8')).messages]));
const contrastRatio=locator=>locator.evaluate(node=>{
    const luminance=color=>{
        const channels=color.match(/[\d.]+/g).slice(0,3).map(value=>Number(value)/255).map(value=>value<=.04045?value/12.92:((value+.055)/1.055)**2.4);
        return channels[0]*.2126+channels[1]*.7152+channels[2]*.0722;
    };
    const style=getComputedStyle(node),foreground=luminance(style.color),background=luminance(style.backgroundColor);
    return (Math.max(foreground,background)+.05)/(Math.min(foreground,background)+.05);
});

for(const width of [1440,390])test('cached canonical gender badges follow dialogue selection, profile, locale and lifetime at '+width+'px',async({page},testInfo)=>{
    const errors=[],requests=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>{requests.push(route.request().url());return route.abort();});
    await page.setViewportSize({width,height:900});
    await page.setContent('<html class="neko-base neko-workspace neko-tools" data-neko-page="editor" data-theme="light"><body class="editor-page v3-app"><section id="v3-editor-panel" class="sn-editor-workspace"><div class="dlg-avatar-col"><img id="dlg-avatar" class="dlg-avatar-img" alt=""><span>Dialogue speaker</span></div></section><div id="draw-modal" hidden><canvas id="draw-canvas"></canvas></div><div id="attach-gallery-modal" style="display:none"><img id="attach-gallery-img" alt=""></div><div id="attach-list" hidden></div><span id="attach-count" hidden></span><img id="entry-attach-thumb" hidden></body></html>');
    await page.addStyleTag({path:path.join(root,'appearance/neko/theme.css')});
    await page.addScriptTag({path:path.join(root,'static/editor-lifetime.js')});
    await page.addScriptTag({path:path.join(root,'static/editor-media.js')});
    await page.evaluate(async dictionaries=>{
        const character=(id,name,gender,speakers)=>({id:id.repeat(32),name,gender,speakers,desc:'',aliases:[],external_refs:[],portrait:null});
        const characters=[character('1','Alice','F',['Alice','ALICE_CODE']),character('2','Bob','M',['Bob']),
            character('3','Neutral','N',['Neutral']),character('4','Narrator','F',['']),
            character('5','Ambiguous first','M',['Ambiguous']),character('6','Ambiguous second','F',['Ambiguous'])];
        const bindings={Alice:'1',ALICE_CODE:'1',Bob:'2',Neutral:'3','':'4',Ambiguous:'5',Unbound:null};
        const speakers=Object.entries(bindings).map(([speaker,id],index)=>({id:String(index).repeat(64),speaker,character_id:id?id.repeat(32):null,has_avatar:false,portrait:null}));
        window.__genderSelection={entryId:null,speaker:'Alice',token:'1'};
        window.__genderLanguage='pl';window.__genderReads=[];
        window.__genderCharacters=characters;
        const controller=ScriptNekoEditorMedia.create({document,window,projectId:'f'.repeat(32),isAdmin:false,
            placeholderAvatar:"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Crect width='100' height='100' fill='%23e2e2ea'/%3E%3Ccircle cx='50' cy='38' r='18' fill='%23b8b8c8'/%3E%3Cellipse cx='50' cy='88' rx='32' ry='24' fill='%23b8b8c8'/%3E%3C/svg%3E",
            createLifetime:()=>ScriptNekoEditorLifetime.create(window),selection:()=>window.__genderSelection,
            request:async path=>{window.__genderReads.push(path);return path==='/speakers'?{success:true,speakers}:{success:true,characters};},
            refreshFiles:async()=>{},operationId:()=>{throw new Error('Read-only avatar test must not issue a command');},
            t:key=>dictionaries[window.__genderLanguage][key] || dictionaries.en[key] || key,
            toast:()=>{},confirm:()=>true,esc:value=>value});
        window.__genderController=controller;
        await controller.loadAvatarCache();
        let token=1;
        window.__chooseGenderSpeaker=speaker=>{window.__genderSelection={entryId:null,speaker,token:String(++token)};controller.renderAvatar(speaker);};
    },dictionaries);
    const badge=page.locator('#dlg-character-gender'),avatar=page.locator('#dlg-avatar');
    await expect(badge).toBeVisible();await expect(badge).toHaveAttribute('data-gender','F');
    await expect(badge).toHaveAttribute('role','img');await expect(badge).toHaveAttribute('aria-label','Płeć: kobieta');
    await expect(badge).toHaveAttribute('title','Płeć: kobieta');await expect(avatar).not.toHaveAttribute('role','button');
    for(const theme of ['light','dark']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        const avatarBounds=await avatar.boundingBox(),badgeBounds=await badge.boundingBox();
        expect(badgeBounds.x).toBeLessThan(avatarBounds.x+avatarBounds.width);
        expect(badgeBounds.y).toBeLessThan(avatarBounds.y+avatarBounds.height);
        expect(badgeBounds.width).toBeLessThanOrEqual(16);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
        expect(await contrastRatio(badge)).toBeGreaterThanOrEqual(4.5);
    }
    await page.evaluate(()=>__chooseGenderSpeaker('Bob'));await expect(badge).toHaveAttribute('data-gender','M');
    await expect(badge).toHaveAttribute('aria-label','Płeć: mężczyzna');
    await page.evaluate(()=>{__genderLanguage='en';document.dispatchEvent(new Event('i18n:changed'));});
    await expect(badge).toHaveAttribute('aria-label','Gender: male');
    await page.evaluate(()=>__chooseGenderSpeaker('ALICE_CODE'));await expect(badge).toHaveAttribute('data-gender','F');
    await expect(badge).toHaveAttribute('aria-label','Gender: female');
    for(const speaker of ['Neutral','Unbound','Ambiguous','']){
        await page.evaluate(speaker=>__chooseGenderSpeaker(speaker),speaker);
        await expect(badge).toBeHidden();await expect(badge).not.toHaveAttribute('aria-label');
        await expect(badge).not.toHaveAttribute('data-gender');await expect(badge).toHaveText('');
    }
    expect(await page.evaluate(()=>__genderReads)).toEqual(['/speakers','/characters']);
    await page.evaluate(async()=>{
        for(const character of __genderCharacters)character.desc='Cached description for '+character.name;
        await __genderController.loadAvatarCache();__chooseGenderSpeaker('Alice');
    });
    const tooltip=page.locator('#dlg-character-tooltip'),profileBadge=tooltip.locator('.sn-character-tooltip-gender');
    const openProfile=async()=>{if(width===390)await avatar.click();else{await page.mouse.move(width-1,899);await avatar.hover();}await expect(tooltip).toBeVisible();};
    const beforeHover=await page.evaluate(()=>__genderReads.length);
    await openProfile();
    await expect(profileBadge).toBeVisible();await expect(profileBadge).toHaveText('♀');
    await expect(profileBadge).toHaveAttribute('role','img');await expect(profileBadge).toHaveAttribute('aria-label','Gender: female');
    expect(await contrastRatio(profileBadge)).toBeGreaterThanOrEqual(4.5);
    await expect(badge).toBeVisible();
    const portrait=tooltip.locator('img.sn-character-tooltip-portrait'),portraitBounds=await portrait.boundingBox(),profileBounds=await profileBadge.boundingBox();
    expect(profileBounds.x).toBeGreaterThanOrEqual(portraitBounds.x);expect(profileBounds.y).toBeGreaterThanOrEqual(portraitBounds.y);
    expect(profileBounds.x+profileBounds.width).toBeLessThanOrEqual(portraitBounds.x+portraitBounds.width);
    expect(profileBounds.y+profileBounds.height).toBeLessThanOrEqual(portraitBounds.y+portraitBounds.height);
    await portrait.dispatchEvent('error');await expect(profileBadge).toBeVisible();expect(await portrait.boundingBox()).toEqual(portraitBounds);
    await page.evaluate(()=>{__genderLanguage='pl';document.dispatchEvent(new Event('i18n:changed'));});
    await expect(profileBadge).toHaveAttribute('aria-label','Płeć: kobieta');await expect(badge).toHaveAttribute('aria-label','Płeć: kobieta');
    await page.screenshot({path:testInfo.outputPath('gender-profile-'+width+'.png')});
    for(const speaker of ['Bob','ALICE_CODE','Neutral','Ambiguous','']){
        await page.evaluate(speaker=>__chooseGenderSpeaker(speaker),speaker);await expect(tooltip).toBeHidden();await openProfile();
        if(speaker==='Bob' || speaker==='ALICE_CODE'){
            await expect(profileBadge).toBeVisible();await expect(profileBadge).toHaveAttribute('data-gender',speaker==='Bob'?'M':'F');
            await expect(profileBadge).toHaveAttribute('aria-label',speaker==='Bob'?'Płeć: mężczyzna':'Płeć: kobieta');
        }else{
            await expect(profileBadge).toBeHidden();await expect(profileBadge).not.toHaveAttribute('data-gender');await expect(profileBadge).not.toHaveAttribute('aria-label');
        }
    }
    expect(await page.evaluate(()=>__genderReads.length)).toBe(beforeHover);
    await page.evaluate(()=>__chooseGenderSpeaker('Unbound'));await expect(tooltip).toBeHidden();await expect(avatar).not.toHaveAttribute('role','button');
    await page.evaluate(()=>__chooseGenderSpeaker('Alice'));
    for(let cycle=0;cycle<3;cycle++){
        await page.evaluate(()=>__genderController.suspend());
        await expect(page.locator('.sn-dialogue-portrait,#dlg-character-gender,#dlg-character-tooltip')).toHaveCount(0);
        await expect(avatar).toHaveCount(1);
        await page.evaluate(()=>__genderController.resume());
        await expect(page.locator('.sn-dialogue-portrait')).toHaveCount(1);await expect(badge).toHaveCount(1);
        await expect(badge).toBeVisible();await expect(badge).toHaveAttribute('data-gender','F');
    }
    await page.evaluate(()=>__genderController.dispose());await expect(badge).toHaveCount(0);await expect(avatar).toHaveCount(1);
    expect(requests).toEqual([]);expect(errors).toEqual([]);
});
