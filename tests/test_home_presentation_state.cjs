'use strict';
const {test,before,after}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const acorn=require('acorn');
const {chromium}=require('@playwright/test');
const root=path.resolve(__dirname,'..');
const source=fs.readFileSync(path.join(root,'static/script.js'),'utf8');
const parsed=acorn.parse(source,{ecmaVersion:'latest'});
const names=['projectListLoading','projectListMessage','fetchStatusSnapshot','readStatusSnapshot','renderDashboardProjection','renderProjects'];
const production=names.map(name=>{
    const node=parsed.body.find(value=>value.type==='FunctionDeclaration'&&value.id?.name===name);
    assert.ok(node,name);return source.slice(node.start,node.end);
}).join('\n');
const template=fs.readFileSync(path.join(root,'appearance/neko/index.html'),'utf8');
const loading=template.match(/<div id="projects-loading"[^]*?<\/div>/)?.[0];
assert.ok(loading);assert.match(loading,/role="status"/);assert.match(loading,/data-i18n="projects.loading"/);
const css=fs.readFileSync(path.join(root,'appearance/neko/theme.css'),'utf8');
let browser;
before(async()=>{browser=await chromium.launch({headless:true});});
after(async()=>{await browser?.close();});

test('the supplied GIF is selected and included in the offline source allowlist',()=>{
    const manifest=JSON.parse(fs.readFileSync(path.join(root,'source-manifest.json'),'utf8'));
    const theme=JSON.parse(fs.readFileSync(path.join(root,'appearance/neko/template.json'),'utf8'));
    assert.doesNotMatch(loading,/\.svg/);
    assert.match(loading,/<img [^>]*src="{{[^}]*nekogif1\.gif/);
    assert.match(loading,/<source media="\(prefers-reduced-motion: reduce\)" srcset="{{[^}]*nekogif4\.gif/);
    for(const name of ['nekogif1.gif','nekogif2.gif','nekogif3.gif','nekogif4.gif']){
        assert.ok(loading.includes("name='"+name+"'"));
        assert.ok(manifest.files.includes('appearance/neko/'+name));
        assert.ok(theme.assets.includes(name));
        assert.equal(fs.readFileSync(path.join(root,'appearance/neko',name)).subarray(0,3).toString(),'GIF');
    }
});

test('the first frame and every project loading cycle use moving artwork, also with reduced motion',async()=>{
    const markup=loading.replace(/{{[^}]*name='([^']+)'[^}]*}}/g,(_,name)=>'https://neko.test/'+name);
    for(const reducedMotion of ['no-preference','reduce']){
        const page=await browser.newPage({reducedMotion});
        try {
            const files=[];
            await page.route('https://neko.test/**',route=>{
                const name=new URL(route.request().url()).pathname.slice(1);
                files.push(name);
                return route.fulfill({path:path.join(root,'appearance/neko',name)});
            });
            await page.setContent(markup);
            const art=page.locator('.projects-loading-art');
            const expected=i=>reducedMotion==='reduce'?'nekogif4.gif':'nekogif'+i+'.gif';
            const selected=()=>art.evaluate(img=>img.currentSrc.split('/').pop());
            assert.equal(await selected(),expected(1));
            await page.addScriptTag({content:production});
            for(const i of [1,2,3]){
                await page.evaluate(()=>projectListLoading(true));
                await art.evaluate(img=>img.decode());
                assert.equal(await selected(),expected(i));
                const first=await art.screenshot();
                let changed=false;
                for(let retry=0;retry<10&&!changed;retry++){
                    await page.waitForTimeout(140);
                    changed=!first.equals(await art.screenshot());
                }
                assert.ok(changed,'Frozen mascot '+expected(i));
                await page.evaluate(()=>projectListLoading(false));
            }
            assert.deepEqual([...new Set(files)],[...new Set([1,2,3].map(expected))]);
        } finally {await page.close();}
    }
});

async function fixture() {
    const page=await browser.newPage();
    await page.setContent(`<html class="neko-base neko-workspace"><body class="v3-app">${loading}<div id="projects-container" aria-busy="true"></div></body></html>`);
    await page.addStyleTag({content:css});
    await page.addScriptTag({content:`
        var statusSnapshotRevision=0,latestDashboardProjection=null,statusSnapshotRequest=null;
        var projectActions=new Set(),projectFileFilters=new Map(),renderedJobDestinations=new Map(),openProjectViews=new Set();
        var renderedSnapshotSignature=null,renderedViewsSignature=null,projectView=null;
        var isProcessingRunning=false,etaStartTime=null,etaStartProgressSum=0,activeMenuId=null;
        var jobControls={holdFocus:()=>()=>{}};
        var pending=[];
        var scriptNekoApi={result:()=>new Promise((resolve,reject)=>pending.push({resolve,reject}))};
        var I18N={getLang:()=>'fr'};
        var messages={'projects.loading':'Chargement des projets…','projects.loadFailed':'Échec du chargement des projets.','editor.groupRetry':'Réessayer','projects.emptyTitle':'Aucun projet','projects.emptySub':'Créez un projet.','projects.emptyCta':'Créer'};
        function t(key){return messages[key]||key;}
        function escapeHtml(value){return String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
        function _getWizardDraft(){return null;}
        function createProjectSection(folder,project){const node=document.createElement('article');node.className='project-section';node.dataset.folder=folder;node.dataset.projectId=project.id;node.textContent=project.name;return node;}
        function closeFileMenu(){}function updateGlobalButtonUI(){}function updateStatsUI(){}function updateActiveTasks(){}
        function calculateTotalProgressSum(){return 0;}function filterProjectFiles(){}function showFileMenu(){}
        ${production}
        document.querySelector('[data-i18n="projects.loading"]').textContent=t('projects.loading');
    `});
    return page;
}

test('projects show localized accessible loading until success, then background reads retain the list',async()=>{
    const page=await fixture();
    try {
        await page.evaluate(()=>{void fetchStatusSnapshot();});
        assert.equal(await page.locator('#projects-loading').isVisible(),true);
        assert.equal(await page.locator('#projects-loading').textContent(),'Chargement des projets…');
        assert.equal(await page.locator('#projects-container').getAttribute('aria-busy'),'true');
        assert.equal(await page.locator('.projects-empty').count(),0);
        await page.evaluate(()=>pending[0].resolve({success:true,is_processing:false,projects:{one:{id:'a'.repeat(32),name:'Owned project',folder:'Owned',files:{}}}}));
        await page.waitForFunction(()=>document.querySelector('#projects-loading').hidden);
        assert.equal(await page.locator('#projects-container').getAttribute('aria-busy'),'false');
        assert.equal(await page.locator('.project-section').textContent(),'Owned project');
        await page.evaluate(()=>{void fetchStatusSnapshot();});
        assert.equal(await page.locator('#projects-loading').isVisible(),false);
        assert.equal(await page.locator('.project-section').textContent(),'Owned project');
        await page.evaluate(()=>pending[1].resolve({success:false,error:'Owned read failure'}));
        await page.waitForFunction(()=>document.querySelector('#projects-status').textContent.includes('Owned read failure'));
        assert.equal(await page.locator('.project-section').count(),1);
    } finally {await page.close();}
});

test('empty, API error and rejected reads all settle loading and expose empty state or retry',async()=>{
    for(const kind of ['empty','error','reject']) {
        const page=await fixture();
        try {
            await page.evaluate(()=>{void fetchStatusSnapshot();});
            await page.evaluate(kind=>{
                if(kind==='reject')pending[0].reject(new Error('Owned transport failure'));
                else pending[0].resolve(kind==='empty'?{success:true,is_processing:false,projects:{}}:{success:false,error:'Owned API failure'});
            },kind);
            await page.waitForFunction(()=>document.querySelector('#projects-loading').hidden);
            assert.equal(await page.locator('#projects-container').getAttribute('aria-busy'),'false');
            assert.equal(await page.locator('.projects-empty').count(),kind==='empty'?1:0);
            if(kind!=='empty') {
                assert.equal(await page.locator('#projects-status button').textContent(),'Réessayer');
                assert.match(await page.locator('#projects-status').textContent(),kind==='reject'?/Échec du chargement/:/Owned API failure/);
                await page.locator('#projects-status button').click();
                assert.equal(await page.locator('#projects-loading').isVisible(),true);
                await page.evaluate(()=>pending[1].resolve({success:true,is_processing:false,projects:{}}));
                await page.waitForFunction(()=>document.querySelector('#projects-loading').hidden);
                assert.equal(await page.locator('.projects-empty').count(),1);
            }
        } finally {await page.close();}
    }
});

test('a stale request cannot hide a newer initial loader or replace its accepted result',async()=>{
    const page=await fixture();
    try {
        await page.evaluate(()=>{void fetchStatusSnapshot();++statusSnapshotRevision;void fetchStatusSnapshot();});
        await page.evaluate(()=>pending[0].resolve({success:true,is_processing:false,projects:{}}));
        assert.equal(await page.locator('#projects-loading').isVisible(),true);
        assert.equal(await page.locator('.projects-empty').count(),0);
        await page.evaluate(()=>pending[1].resolve({success:true,is_processing:false,projects:{}}));
        await page.waitForFunction(()=>document.querySelector('#projects-loading').hidden);
        assert.equal(await page.locator('.projects-empty').count(),1);
    } finally {await page.close();}
});

test('custom and reset topbars share full-width alpha artwork sizing on desktop and mobile',async()=>{
    const defaults=JSON.parse(fs.readFileSync(path.join(root,'appearance/neko/template.json'),'utf8'));
    const image='data:image/png;base64,'+fs.readFileSync(path.join(root,'appearance/neko',defaults.default_images.light.topbar)).toString('base64');
    for(const width of [1280,390]) for(const theme of ['dark','light']) {
        const page=await browser.newPage({viewport:{width,height:844}});
        try {
            await page.setContent('<html class="neko-base neko-workspace" data-appearance-topbar="true"><body class="v3-app" data-v3-scope="global"><main class="v3-main"><section id="v3-projects-panel"><div class="v3-topbar"><button id="control">Owned control</button></div></section></main><div class="sn-appearance-image-stage"><img data-appearance-image-preview="topbar"></div></body></html>');
            await page.addStyleTag({content:css});
            await page.evaluate(({theme,image})=>{document.documentElement.dataset.theme=theme;document.documentElement.style.setProperty('--sn-topbar-image','url("'+image+'")');window.clicked=0;document.querySelector('#control').onclick=()=>window.clicked++;},{theme,image});
            const values=[];
            for(const source of ['default','custom']) {
                await page.evaluate(source=>{document.documentElement.dataset.appearanceTopbarSource=source;document.querySelector('img').dataset.appearanceImageSource=source;},source);
                values.push(await page.locator('.v3-main').evaluate(node=>{const value=getComputedStyle(node,'::before');return {width:value.width,size:value.backgroundSize,position:value.backgroundPosition,opacity:value.opacity,mask:value.maskImage,filter:value.filter,height:value.height,events:value.pointerEvents,image:value.backgroundImage};}));
                assert.equal(await page.locator('img').evaluate(node=>getComputedStyle(node).objectFit),'contain');
                await page.locator('#control').click();
            }
            assert.deepEqual(values[0],values[1]);assert.equal(values[1].events,'none');
            assert.equal(values[1].size,width>900?'100% auto':'auto 200px');
            if(theme==='light'){assert.equal(values[1].opacity,'1');assert.equal(values[1].mask,'none');assert.equal(values[1].filter,'none');}
            assert.equal(await page.evaluate(()=>window.clicked),2);
            assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
        } finally {await page.close();}
    }
});


test('the project loader rotates only when a new loading cycle begins',async()=>{
    const page=await browser.newPage();
    try {
        await page.setContent(loading);
        await page.addScriptTag({content:production});
        const ids=await page.evaluate(()=>{
            const img=document.querySelector('[data-animations]');
            img.dataset.animations='1.gif 2.gif 3.gif';
            return [true,true,false,true,false,true,false,true].map(on=>{
                projectListLoading(on);
                return img.getAttribute('src');
            });
        });
        assert.deepEqual(ids,['1.gif','1.gif','1.gif','2.gif','2.gif','3.gif','3.gif','1.gif']);
    } finally {await page.close();}
});
