'use strict';

const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {globalSection}=require('./settings_ui_public.cjs');
const fs=require('node:fs'),path=require('node:path');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const artifacts=path.resolve('.artifacts/workspace-style-20261021');
fs.mkdirSync(artifacts,{recursive:true});

async function start(page){
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('pl'));
    await page.evaluate(()=>document.fonts.ready);
}

test('appearance file inputs inherit the dark surface including their filename area',async({page})=>{
    await start(page);await page.goto(origin+'/');
    await page.evaluate(()=>openSettings());await globalSection(page,'appearance');
    await page.evaluate(()=>document.documentElement.dataset.theme='dark');
    const fields=page.locator('[data-appearance-image]');
    await expect(fields).toHaveCount(2);
    for(const field of await fields.all()){
        const style=await field.evaluate(node=>{
            const s=getComputedStyle(node),button=getComputedStyle(node,'::file-selector-button');
            return {background:s.backgroundColor,color:s.color,button:button.backgroundColor,width:node.getBoundingClientRect().width,parent:node.parentElement.getBoundingClientRect().width};
        });
        expect(style.background).not.toBe('rgb(255, 255, 255)');
        expect(style.background).not.toBe('rgba(0, 0, 0, 0)');
        expect(style.button).not.toBe('rgb(255, 255, 255)');
        expect(style.width).toBeLessThanOrEqual(style.parent+1);
    }
    await fields.first().scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(artifacts,'dark-file-inputs.png')});
});

test('editor secondary actions share the plum text and light forward has a violet tint',async({page})=>{
    await page.setViewportSize({width:1440,height:900});await start(page);
    for(const theme of ['dark','light']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        const palette=await page.evaluate(()=>{
            const css=selector=>getComputedStyle(document.querySelector(selector));
            return {reference:css('.sn-dialogue-footer #overlay-quick-btn').color,
                controls:['#game-apply-toggle','#game-launch-toggle','.sn-dialogue-search-submit'].map(selector=>({selector,color:css(selector).color})),
                forward:css('.btn-forward').backgroundColor};
        });
        for(const control of palette.controls)await expect(page.locator(control.selector),theme+' '+control.selector).toHaveCSS('color',palette.reference);
        if(theme==='light')expect(palette.forward).not.toBe('rgb(255, 255, 255)');
        await page.screenshot({path:path.join(artifacts,'editor-controls-'+theme+'.png')});
    }
});

test('statistics align with the workspace instead of adding a centered max width gutter',async({page})=>{
    await page.setViewportSize({width:1774,height:887});await start(page);await projectTab(page,'statistics');
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-busy','false');
    const layout=await page.locator('#stats-modal-body').evaluate(node=>{
        const b=node.getBoundingClientRect(),p=node.parentElement.getBoundingClientRect(),s=getComputedStyle(node);
        return {left:b.left,right:b.right,parentLeft:p.left,parentRight:p.right,padding:s.padding,maxWidth:s.maxWidth};
    });
    expect(layout.left).toBeCloseTo(layout.parentLeft,1);
    expect(layout.right).toBeCloseTo(layout.parentRight,1);
    expect(layout.padding).toBe('0px');expect(layout.maxWidth).toBe('none');
    await page.screenshot({path:path.join(artifacts,'statistics-workspace.png')});
});

test('task filters keep selected labels and action buttons inside their toolbar',async({page})=>{
    await start(page);await projectTab(page,'tasks');
    const profiles=[];
    for(const width of [1920,1774,1600,1440,1366,1280,1152,1024,900,768,390,320]){
        await page.setViewportSize({width,height:887});
        const metrics=await page.locator('.v3-tasks-toolbar').evaluate(root=>{
            const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
            const b=root.getBoundingClientRect();
            return {width:innerWidth,toolbar:{left:b.left,right:b.right},overflow:root.scrollWidth>root.clientWidth+1,
                controls:[...root.children].map(node=>{const r=node.getBoundingClientRect();return {id:node.id,class:node.className,left:r.left,right:r.right,top:r.top,bottom:r.bottom};}),
                selects:[...root.querySelectorAll(':scope > label > select,:scope > div > label > select')].map(node=>{
                    const s=getComputedStyle(node);ctx.font=s.font;
                    return {id:node.id,width:node.getBoundingClientRect().width,text:ctx.measureText(node.selectedOptions[0].textContent).width,padding:parseFloat(s.paddingLeft)+parseFloat(s.paddingRight)};
                })};
        });
        profiles.push(metrics);expect(metrics.overflow,width+' toolbar overflow').toBe(false);
        for(const c of metrics.controls){expect(c.left,width+' '+c.id).toBeGreaterThanOrEqual(metrics.toolbar.left-1);expect(c.right,width+' '+c.id).toBeLessThanOrEqual(metrics.toolbar.right+1);}
        for(let i=0;i<metrics.controls.length;i++)for(const other of metrics.controls.slice(i+1)){
            const a=metrics.controls[i],overlap=Math.min(a.right,other.right)-Math.max(a.left,other.left)>1&&Math.min(a.bottom,other.bottom)-Math.max(a.top,other.top)>1;
            expect(overlap,width+' overlapping '+a.id+' and '+other.id).toBe(false);
        }
        if(width>=1152)for(const select of metrics.selects)expect(select.text+select.padding+18,width+' full select label '+select.id).toBeLessThanOrEqual(select.width+2);
        if(width===1440)await page.screenshot({path:path.join(artifacts,'task-filters-1440.png')});
    }
    fs.writeFileSync(path.join(artifacts,'task-filter-geometry.json'),JSON.stringify(profiles,null,2));
});

test('the task count uses optical vertical centering inside the circular badge',async({page})=>{
    await page.setViewportSize({width:1440,height:900});await start(page);
    await page.locator('#tasks-badge').evaluate(node=>{node.textContent='4';node.style.display='';});
    const style=await page.locator('#tasks-badge').evaluate(node=>{const s=getComputedStyle(node);return {top:s.paddingTop,bottom:s.paddingBottom,lineHeight:s.lineHeight,font:s.fontSize,display:s.display};});
    expect(style.display).toBe('grid');expect(style.top).toBe('2px');expect(style.bottom).toBe('0px');
    await page.locator('[data-v3-tab=tasks]').screenshot({path:path.join(artifacts,'task-badge.png')});
});
