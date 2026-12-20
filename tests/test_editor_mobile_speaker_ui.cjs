'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;

async function speakerLayout(page) {
    return page.evaluate(()=>{
        const avatar=document.querySelector('.dlg-avatar-col');
        const heading=document.querySelector('.sn-dialogue-heading');
        const target=document.getElementById('tgt-ta');
        const source=document.getElementById('src-ta');
        const a=avatar.getBoundingClientRect(),h=heading.getBoundingClientRect();
        const t=target.getBoundingClientRect(),s=source.getBoundingClientRect();
        return {
            originalSpeaker:avatar===window.mobileSpeakerNode,
            inHeading:avatar.parentElement===heading,
            outsideMetadata:!avatar.closest('.ta-row-controls'),
            headingAboveFields:h.bottom<=t.top,
            avatarAboveFields:a.bottom<=t.top,
            sourceBelowTarget:s.top>t.bottom,
            sameCard:source.closest('.sn-dialogue-card')===target.closest('.sn-dialogue-card'),
            noHorizontalOverflow:document.documentElement.scrollWidth<=innerWidth+1,
        };
    });
}

for(const width of [320,390,960])test(`mobile speaker remains above the dialogue through resize and lifecycle at ${width}px`,async({page})=>{
    await page.setViewportSize({width,height:844});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect(page.locator('#tgt-ta')).toBeVisible();
    await page.evaluate(()=>{window.mobileSpeakerNode=document.querySelector('.dlg-avatar-col');});

    for(const theme of ['light','dark']) {
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await expect.poll(()=>speakerLayout(page)).toEqual({originalSpeaker:true,inHeading:true,outsideMetadata:true,headingAboveFields:true,avatarAboveFields:true,sourceBelowTarget:true,sameCard:true,noHorizontalOverflow:true});
    }

    // The tools sheet still owns presence and releases the editor after closing.
    await expect(page.locator('#editor-project-tools .mobile-sheet-heading #presence-avatars')).toHaveCount(1);
    await page.locator('#mobile-tools-toggle').click();
    await expect(page.locator('#editor-project-tools')).toHaveAttribute('aria-modal','true');
    await expect.poll(()=>page.locator('#tgt-ta').evaluate(node=>!!node.closest('[inert]'))).toBe(true);
    await page.keyboard.press('Escape');
    await expect(page.locator('#mobile-tools-toggle')).toHaveAttribute('aria-expanded','false');
    await expect.poll(()=>page.locator('#tgt-ta').evaluate(node=>!!node.closest('[inert]'))).toBe(false);
    await expect(page.locator('#mobile-tools-toggle')).toBeFocused();

    await page.setViewportSize({width:1672,height:941});
    await expect.poll(()=>page.locator('.dlg-avatar-col').evaluate(node=>node.parentElement.classList.contains('sn-dialogue-heading'))).toBe(true);
    await expect(page.locator('#editor-project-tools > #presence-avatars')).toHaveCount(1);
    await page.setViewportSize({width,height:844});
    await expect.poll(()=>speakerLayout(page)).toMatchObject({originalSpeaker:true,inHeading:true,sourceBelowTarget:true});

    for(let cycle=0;cycle<2;cycle++) {
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
        await expect(page.locator('.sn-dialogue-heading > .dlg-avatar-col')).toHaveCount(1);
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
        await expect.poll(()=>speakerLayout(page)).toMatchObject({originalSpeaker:true,inHeading:true,outsideMetadata:true,headingAboveFields:true,sourceBelowTarget:true});
        await expect(page.locator('#editor-project-tools .mobile-sheet-heading #presence-avatars')).toHaveCount(1);
    }
    expect(errors).toEqual([]);
});
