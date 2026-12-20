'use strict';

const {test, expect}=require('./editor_ui_transport.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;

async function populatedList(page){
    await page.setViewportSize({width:1774,height:887});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_batch',{method:'POST',json:{}}));
    expect(fixture.success).not.toBe(false);
    await page.goto(origin+'/editor/'+fixture.folder+'/');
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await chooseFile(page,'a.json');
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    await page.evaluate(()=>I18N.setLang('pl'));
    const results=await page.evaluate(async()=>{
        const [entry]=(await scriptNekoTestHTTP.entries());
        const titles=['Lokalizacja grafiki','Korekta pierwszego dialogu','Sprawdzenie nazw przedmiotów','Test','Dialog intro','Eksport plików','Sprawdzenie UI'];
        const results=[];
        for(let index=0;index<titles.length;index++){
            const created=await scriptNekoTestHTTP.request('/tasks','POST',{
                command_version:2,title:titles[index],body:'Opis zadania do testu kompaktowej listy.',
                category:index===6?'code':'other',priority:index===4?'high':'normal',
                labels:index===2?['Alpha']:[],progress:[0,0,25,0,50,100,100][index],
                assign_everyone:true,
                document_id:entry.document_id,entry_id:entry.id,
                operation_id:scriptNekoApi.operationId()
            });
            results.push(created);
            const status=index>=5?'resolved':([2,4].includes(index)?'in_progress':'todo');
            if(created.success&&status!=='todo')results.push(await scriptNekoTestHTTP.request('/tasks/'+created.task_id,'PATCH',{
                status,expected_revision:0,operation_id:scriptNekoApi.operationId()
            }));
        }
        return results;
    });
    expect(results.every(result=>result.success)).toBe(true);
    await projectTab(page,'tasks');
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(7);
}

test('seven contextual tasks fit the reference viewport with the summary expanded',async({page},info)=>{
    await populatedList(page);
    const summary=page.locator('#tasks-summary-disclosure');
    await expect(summary).toBeVisible();
    if(!await summary.evaluate(element=>element.open))await summary.locator('summary').click();
    await expect(summary).toHaveAttribute('open','');
    for(const theme of ['dark','light']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        const geometry=await page.locator('#tasks-list-body .task-card').evaluateAll(rows=>({
            viewport:{width:innerWidth,height:innerHeight},
            rows:rows.map(row=>{const r=row.getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height,left:r.left,right:r.right};}),
            overflow:document.documentElement.scrollWidth>innerWidth+1
        }));
        await info.attach('reference-geometry-'+theme,{body:JSON.stringify(geometry,null,2),contentType:'application/json'});
        expect(geometry.rows).toHaveLength(7);
        expect(geometry.rows[0].top).toBeGreaterThan(0);
        expect(geometry.rows[6].bottom,'all seven tasks must be visible without scrolling').toBeLessThanOrEqual(geometry.viewport.height);
        expect(geometry.overflow).toBe(false);
        for(const row of geometry.rows){
            expect(row.height).toBeGreaterThanOrEqual(44);
            expect(row.height).toBeLessThanOrEqual(64);
            expect(row.left).toBeGreaterThanOrEqual(0);
            expect(row.right).toBeLessThanOrEqual(geometry.viewport.width+1);
        }
        await page.screenshot({path:info.outputPath('seven-tasks-'+theme+'-1774x887.png'),animations:'disabled'});
    }
    await summary.locator('summary').click();
    await expect(summary).not.toHaveAttribute('open','');
    await expect(page.locator('#tasks-summary')).toBeHidden();
    await page.locator('#tasks-refresh-btn').click();
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(7);
    await expect(summary).not.toHaveAttribute('open','');
    await page.reload();
    await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(7);
    await expect(summary).not.toHaveAttribute('open','');
    await summary.locator('summary').click();
    await expect(page.locator('#tasks-summary')).toBeVisible();
});

test('compact task filters and rows remain usable on small desktop and mobile',async({page},info)=>{
    await populatedList(page);
    for(const width of [1440,1280,390,320]){
        await page.setViewportSize({width,height:844});
        for(const theme of ['dark','light']){
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            for(const selector of ['#tasks-list-view','.tasks-toolbar','#tasks-list-body','#tasks-pagination']){
                expect(await page.locator(selector).evaluate(node=>node.scrollWidth<=node.clientWidth+1),selector+' must fit at '+width).toBe(true);
            }
            const first=page.locator('#tasks-list-body .task-card').first();
            await expect(first.locator('.sn-task-title-button')).toBeVisible();
            await expect(first.locator('.sn-task-row-status')).toBeVisible();
            await expect(first.locator('.sn-task-row-category')).toBeVisible();
            if(width<400){
                for(const selector of ['#tasks-search','#tasks-new-btn','#tasks-status-filter','#tasks-category-filter','#tasks-assignee-filter','.sn-task-row-status','.sn-task-row-category']){
                    expect((await page.locator(selector).first().boundingBox()).height,selector+' touch target').toBeGreaterThanOrEqual(44);
                }
            }
            await page.screenshot({path:info.outputPath('compact-list-'+theme+'-'+width+'.png'),animations:'disabled'});
        }
    }
});
