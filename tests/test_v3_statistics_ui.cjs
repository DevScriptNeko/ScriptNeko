'use strict';
const {captureStatistics,refreshStatistics}=require('./statistics_ui_controller.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const {test,expect,leaveWorkspace}=require('./editor_ui_public.cjs');
test.afterEach(leaveWorkspace);
const fs=require('node:fs');
const path=require('node:path');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20237';
async function start(page) {
  await captureStatistics(page);
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>I18N.setLang('pl'));
    const result=await page.evaluate(async()=>{
        const {PROJECT_ID}=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        return {projectId:PROJECT_ID,page:await scriptNekoApi.result(`/api/v1/projects/${PROJECT_ID}/statistics/page`),summary:await scriptNekoApi.result(`/api/v1/projects/${PROJECT_ID}/statistics/summary`)};
    });
    expect(result.page.success).toBe(true);expect(result.summary.success).toBe(true);return result;
}
const tab=page=>projectTab(page,'statistics');
const pct=(done,total)=>total?(done/total*100).toFixed(1):'0.0';
const stages=['untranslated','translated','edited','approved'];

test('compact statistics keep the six metrics and split panels contained across desktop, mobile, languages and themes',async({page})=>{
    test.setTimeout(120000);
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.setViewportSize({width:1440,height:900});
    const data=await start(page);
    // Read-only HTTP presentation fixture: production-sized counters and a
    // populated ranking expose wrapping/height problems without changing data.
    const realistic={...data.page,project:{...data.page.project,
        total_dialogues:43718,total_files:271,completed_files:0,total_edits:87052,total_chars:2238955,total_words:408626,
        pipeline_dialogues:{untranslated:194,translated:43523,edited:1,approved:0},
        pipeline_files:{untranslated:10,translated:260,edited:1,approved:0}},
        username:'fixture-admin',user:{edits:87000,comments:14},
        leaderboard:[87000,20,15,10,5,2].map((edits,index)=>({username:index?'Translator '+index:'fixture-admin',edits})),
        activity:data.page.activity.map(row=>({...row,cnt:0}))};
    realistic.activity=[{day:data.page.activity_today,cnt:43525}];
    await page.route('**/api/v1/projects/*/statistics/page',route=>route.fulfill({json:realistic}));
    await tab(page);
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-busy','false');
    await expect(page.locator('#v3-statistics-breakdown')).toHaveAttribute('aria-busy','false');
    await expect(page.locator('.sn-statistics-league-list .lb-row')).toHaveCount(6);
    const artifacts=path.resolve('.artifacts/statistics-compact');fs.mkdirSync(artifacts,{recursive:true});
    const profiles=[];
    for(const [width,height] of [[1440,900],[1280,720],[390,844],[320,844]])for(const language of ['pl','en'])for(const theme of ['light','dark']) {
        await page.setViewportSize({width,height});
        await page.evaluate(async({language,theme})=>{
            await I18N.setLang(language);document.documentElement.dataset.theme=theme;
            await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        },{language,theme});
        const layout=await page.locator('#v3-statistics-analytics').evaluate(root=>{
            const rect=node=>{const b=node.getBoundingClientRect();return {x:b.x,y:b.y,width:b.width,height:b.height,right:b.right,bottom:b.bottom};};
            const one=selector=>rect(root.querySelector(selector));
            const localOverflow=[...root.querySelectorAll('.stat-tile,.sp-card,.pipeline-tiles,.sp-card-title')]
                .filter(node=>node.scrollWidth>node.clientWidth+1).map(node=>node.className);
            return {
                root:rect(root),viewport:{width:innerWidth,height:innerHeight},pageWidth:document.documentElement.scrollWidth,
                metrics:[...root.querySelectorAll('.sn-statistics-kpis > .stat-tile')].map(rect),
                stageRow:one('.sn-statistics-stage-row'),pipeline:one('.sn-statistics-pipeline'),completion:one('.sn-statistics-completion-card'),
                activityRow:one('.sn-statistics-activity-row'),chart:one('.sn-statistics-chart'),people:one('.sn-statistics-people-stack'),
                league:one('.sn-statistics-league'),personal:one('.sn-statistics-personal'),svg:one('#activity-chart svg'),
                breakdownOpen:root.parentElement.querySelector('.v3-statistics-details').open,localOverflow
            };
        });
        const profile=`${width}x${height}-${language}-${theme}`;
        profiles.push({profile,...layout});
        fs.writeFileSync(path.join(artifacts,'geometry.json'),JSON.stringify(profiles,null,2));
        expect(layout.pageWidth,profile+' page width').toBeLessThanOrEqual(width+1);
        expect(layout.breakdownOpen,profile+' details remain collapsed').toBe(false);
        expect(layout.metrics,profile+' six KPIs').toHaveLength(6);
        expect(layout.localOverflow,profile+' card content overflow').toEqual([]);
        const columns=width>=1280?3:2;
        for(let i=0;i<layout.metrics.length;i++) {
            const metric=layout.metrics[i],first=layout.metrics[Math.floor(i/columns)*columns];
            expect(Math.abs(metric.y-first.y),profile+' metric row '+i).toBeLessThanOrEqual(1);
            expect(metric.height,profile+' compact metric '+i).toBeLessThanOrEqual(100);
            expect(metric.x,profile+' metric inside left').toBeGreaterThanOrEqual(layout.root.x-1);
            expect(metric.right,profile+' metric inside right').toBeLessThanOrEqual(layout.root.right+1);
            if(i>=columns)expect(metric.y,profile+' next KPI row').toBeGreaterThanOrEqual(layout.metrics[i-columns].bottom);
        }
        if(width>=1280) {
            expect(Math.abs(layout.pipeline.y-layout.completion.y),profile+' stage row').toBeLessThanOrEqual(1);
            expect(layout.pipeline.right,profile+' separate completion column').toBeLessThan(layout.completion.x);
            expect(Math.abs(layout.chart.y-layout.people.y),profile+' activity row').toBeLessThanOrEqual(1);
            expect(layout.chart.right,profile+' separate people column').toBeLessThan(layout.people.x);
            expect(layout.personal.y,profile+' personal below league').toBeGreaterThanOrEqual(layout.league.bottom);
            expect(layout.root.bottom,profile+' desktop main fits viewport').toBeLessThanOrEqual(height+32);
        } else {
            expect(layout.completion.y,profile+' mobile completion stacks').toBeGreaterThanOrEqual(layout.pipeline.bottom);
            expect(layout.people.y,profile+' mobile people stack').toBeGreaterThanOrEqual(layout.chart.bottom);
        }
        expect(layout.svg.width,profile+' responsive chart').toBeLessThanOrEqual(layout.chart.width);
        expect(layout.svg.width,profile+' usable chart').toBeGreaterThan(200);
        if(width===1440&&language==='pl'||width===390&&language==='pl'&&theme==='dark')
            await page.screenshot({path:path.join(artifacts,'statistics-'+profile+'.png'),fullPage:true});
    }
    fs.writeFileSync(path.join(artifacts,'geometry.json'),JSON.stringify(profiles,null,2));
    expect(errors).toEqual([]);
});

test('statistics workspace and standalone page share real metrics, chart controls and mobile rendering',async({page},info)=>{
    const data=await start(page);await tab(page);
    await expect(page.locator('#stats-modal')).not.toHaveAttribute('aria-modal','true');
    await expect(page.locator('#stats-modal')).not.toHaveAttribute('role','dialog');
    await expect(page.locator('#stats-modal')).toHaveAttribute('role','region');
    await expect(page.locator('#stats-modal-title,#stats-modal .modal-box,#stats-modal .modal-body,#stats-modal .v3-section-heading')).toHaveCount(0);
    await expect(page.locator('#stats-modal .v3-statistics-page')).toHaveCount(1);
    await expect(page.locator('[data-stats-refresh],.v3-statistics-toolbar')).toHaveCount(0);
    await expect(page.locator('#stats-modal-body > details')).not.toHaveClass(/sp-card/);
    await expect(page.locator('#stats-modal-body > details')).not.toHaveAttribute('open');
    await expect(page.locator('.prog-pct')).toHaveText(pct(data.page.project.completed_files,data.page.project.total_files)+'%');
    const layout=await page.locator('#stats-modal-body').evaluate(body=>{
        const content=body.getBoundingClientRect();
        return [...body.querySelectorAll('#v3-statistics-analytics > .sp-section')].map(node=>{
            const section=node.getBoundingClientRect(),styles=getComputedStyle(node);
            return {left:section.left-content.left,right:content.right-section.right,marginTop:styles.marginTop,padding:styles.padding};
        });
    });
    expect(layout.length).toBeGreaterThan(0);
    for(const section of layout){expect(Math.abs(section.left)).toBeLessThanOrEqual(1);expect(Math.abs(section.right)).toBeLessThanOrEqual(1);expect(section.marginTop).toBe('0px');expect(section.padding).toBe('0px');}
    await expect(page.locator('.stats-progress-label')).toContainText(pct(data.summary.overview.translated,data.summary.overview.total)+'%');
    await expect(page.locator('#pipeline-tiles .ps-count-main')).toHaveText(stages.map(key=>data.page.project.pipeline_dialogues[key].toLocaleString('pl-PL')));
    await page.locator('[data-mode="files"]').click();
    await expect(page.locator('#pipeline-tiles .ps-count-main')).toHaveText(stages.map(key=>data.page.project.pipeline_files[key].toLocaleString('pl-PL')));
    await expect(page.locator('#activity-chart svg rect')).toHaveCount(30);
    await page.locator('[data-days="7"]').click();await expect(page.locator('#activity-chart svg rect')).toHaveCount(7);
    await expect(page.locator('#activity-chart title').last()).toContainText(data.page.activity_today+':');
    for(const [width,height,theme] of [[1440,1000,'light'],[390,844,'dark'],[360,800,'light'],[844,390,'dark']]) {
        await page.setViewportSize({width,height});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
        if(width===390)await page.screenshot({path:info.outputPath('v3-statistics-dark-mobile.png'),fullPage:true});
    }
    await page.goto(origin+'/editor/Fixture/stats');
    await expect(page.locator('main#sp-body-wrap')).toHaveAttribute('aria-label','Statystyki projektu');
    await expect(page.locator('#sp-body-wrap > .v3-statistics-page,#sp-body-wrap .v3-section-heading')).toHaveCount(0);
    await expect(page.locator('.prog-pct')).toHaveText(pct(data.page.project.completed_files,data.page.project.total_files)+'%');
    await expect(page.locator('#v3-statistics-breakdown .stats-progress-label')).toContainText(pct(data.summary.overview.translated,data.summary.overview.total)+'%');
    await page.locator('.v3-statistics-details > summary').click();
    await expect(page.locator('#v3-statistics-breakdown .stats-table')).toHaveCount(2);
    await expect(page.locator('#v3-statistics-breakdown .stats-progress-label')).toBeVisible();
    expect(await page.evaluate(()=>typeof window.load)).toBe('undefined');
    expect(await page.evaluate(()=>typeof window._pipeMode)).toBe('undefined');
    await refreshStatistics(page);await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-busy','false');
});

test('an independently failed summary is visible and retryable while the analytics read is held',async({page})=>{
    await start(page);let release,held=false;
    await page.route('**/api/v1/projects/*/statistics/summary',route=>route.fulfill({status:503,json:{success:false,error:'Synthetic summary failure'}}),{times:1});
    await page.route('**/api/v1/projects/*/statistics/page',async route=>{
        held=true;await new Promise(resolve=>release=resolve);
        try {await route.fulfill({status:503,json:{success:false,error:'Old analytics failure'}});}catch{}
    },{times:1});
    try {
        await tab(page);await expect.poll(()=>held).toBe(true);
        await expect(page.locator('#v3-statistics-breakdown')).toContainText('Synthetic summary failure');
        await expect(page.locator('.v3-statistics-details')).toHaveAttribute('open','');
        await expect(page.locator('[data-stats-retry="summary"]')).toBeVisible();
        await page.locator('[data-stats-retry="summary"]').click();
        await expect(page.locator('#v3-statistics-breakdown .stats-table')).toHaveCount(2);
        await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-busy','true');
        await refreshStatistics(page);await expect(page.locator('.prog-pct')).toBeVisible();
        release();await expect(page.locator('#v3-statistics-analytics')).not.toContainText('Old analytics failure');
    } finally {release?.();}
});

test('leaving statistics aborts its reads and late errors cannot overwrite a fresh tab visit',async({page})=>{
    await start(page);let release,held=false;const failures=[];
    page.on('requestfailed',request=>{if(request.url().endsWith('/statistics/page'))failures.push(request.failure());});
    await page.route('**/api/v1/projects/*/statistics/page',async route=>{
        held=true;await new Promise(resolve=>release=resolve);
        try {await route.fulfill({status:503,json:{success:false,error:'Stale tab error'}});}catch{}
    },{times:1});
    try {
        await tab(page);await expect.poll(()=>held).toBe(true);
        await projectTab(page,'editor');await expect.poll(()=>failures.length).toBeGreaterThan(0);
        await tab(page);await expect(page.locator('.prog-pct')).toBeVisible();release();
        await expect(page.locator('#v3-statistics-analytics')).not.toContainText('Stale tab error');
    } finally {release?.();}
});

test('statistics follow the interface language without resetting the selected chart controls',async({page})=>{
    await start(page);await tab(page);
    await page.locator('[data-mode="files"]').click();await page.locator('[data-days="7"]').click();
    await page.evaluate(()=>I18N.setLang('en'));
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-label','Project statistics');
    await expect(page.locator('[data-mode="files"]')).toHaveText('By files');
    await expect(page.locator('[data-days="7"]')).toHaveAttribute('aria-pressed','true');
    await expect(page.locator('#activity-chart rect')).toHaveCount(7);
    await page.evaluate(()=>I18N.setLang('pl'));
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-label','Statystyki projektu');
    await expect(page.locator('[data-mode="files"]')).toHaveText('Pliki');
    await expect(page.locator('[data-mode="files"]')).toHaveAttribute('aria-pressed','true');
    await expect(page.locator('#activity-chart rect')).toHaveCount(7);
    await projectTab(page,'editor');await page.evaluate(()=>I18N.setLang('en'));await tab(page);
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-label','Project statistics');await expect(page.locator('[data-mode="files"]')).toHaveText('By files');
});

test('a discovered partial language renders workspace and standalone statistics with English fallback',async({page})=>{
    const errors=editorPageErrors(page,origin);
    await start(page);
    await page.route('**/api/v1/localization?*',async route=>{
        const response=await route.fetch(),bundle=await response.json();
        bundle.languages=bundle.languages.filter(locale=>locale.language!=='de');
        bundle.languages.push({language:'de',name:'German',native_name:'Deutsch',direction:'ltr'});
        bundle.revision='f'.repeat(64);
        if(new URL(route.request().url()).searchParams.get('language')==='de') {
            bundle.language='de';bundle.catalogs={en:bundle.catalogs.en,de:{'editor.statistics.activity':'Team-Aktivität'}};
        }
        await route.fulfill({response,json:bundle});
    });
    await page.evaluate(async()=>{await I18N.refresh();await I18N.setLang('de');});
    await tab(page);
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-label','Project statistics');
    await expect(page.locator('#v3-statistics-analytics')).toContainText('Team-Aktivität');
    await expect(page.locator('[data-mode="files"]')).toHaveText('By files');
    await page.locator('[data-mode="files"]').click();await page.locator('[data-days="7"]').click();
    await page.evaluate(()=>I18N.setLang('pl'));
    await expect(page.locator('[data-days="7"]')).toHaveAttribute('aria-pressed','true');
    await expect(page.locator('[data-mode="files"]')).toHaveAttribute('aria-pressed','true');
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-label','Statystyki projektu');
    await page.goto(origin+'/editor/Fixture/stats');
    await page.evaluate(async()=>{await I18N.refresh();await I18N.setLang('de');});
    await expect(page.locator('#v3-statistics-analytics')).toHaveAttribute('aria-label','Project statistics');
    await expect(page.locator('#v3-statistics-analytics')).toContainText('Team-Aktivität');
    await expect(page).toHaveTitle('Statistics — Fixture');
    expect(errors).toEqual([]);
});
