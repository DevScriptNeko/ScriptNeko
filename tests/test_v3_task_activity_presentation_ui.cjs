'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const {taskPanel,selectTaskTab}=require('./task_detail_tabs_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20244';
test.use({timezoneId:'Europe/Warsaw'});
async function start(page,user=1){
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login?user='+user);await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());return errors;
}
async function request(page,path,method='GET',json=null){return page.evaluate(({path,method,json})=>scriptNekoTestHTTP.request(path,method,json),{path,method,json});}
async function create(page,title){const result=await page.evaluate(title=>scriptNekoTestHTTP.request('/tasks','POST',{command_version:2,title,body:'Original description',operation_id:scriptNekoApi.operationId()}),title);expect(result.success).toBe(true);return result.task_id;}
async function update(page,id,values){const before=await request(page,'/tasks/'+id);const result=await page.evaluate(({id,values,revision})=>scriptNekoTestHTTP.request('/tasks/'+id,'PATCH',{...values,expected_revision:revision,operation_id:scriptNekoApi.operationId()}),{id,values,revision:before.task.revision});expect(result.success).toBe(true);return result;}
async function reply(page,id,text){const result=await page.evaluate(({id,text})=>scriptNekoTestHTTP.request('/tasks/'+id+'/comments','POST',{text,operation_id:scriptNekoApi.operationId()}),{id,text});expect(result.success).toBe(true);return result;}
async function cleanup(page,ids){for(const id of ids){const latest=await request(page,'/tasks/'+id);if(latest.task){const removed=await page.evaluate(({id,revision})=>scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:revision,operation_id:scriptNekoApi.operationId()}),{id,revision:latest.task.revision});expect(removed.success).toBe(true);}}}
async function open(page,id,title){
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    await selectTaskTab(page,'history');
}
async function rows(page,count){await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(count);await expect(page.locator('#tasks-activity-list')).toHaveAttribute('aria-busy','false');}
async function seed(page,id,count){const results=await page.evaluate(async({id,count})=>{const results=[];let revision=(await scriptNekoTestHTTP.request('/tasks/'+id)).task.revision;for(let index=0;index<count;index++){const result=await scriptNekoTestHTTP.request('/tasks/'+id,'PATCH',{progress:index+1,expected_revision:revision,operation_id:scriptNekoApi.operationId()});results.push(result);revision=result.revision;}return results;},{id,count});expect(results.every(result=>result.success)).toBe(true);}
const latestResponse=(page,id)=>page.waitForResponse(response=>response.url().includes('/tasks/'+id+'/activity?')&&response.request().method()==='GET');

test('Task history uses real last pages, range and 10/25/50 controls with explicit newest refresh',async({page})=>{
    const errors=await start(page),title='History pagination '+Date.now(),id=await create(page,title);
    try{
        await seed(page,id,33);await open(page,id,title);await rows(page,4);
        await expect(page.locator('#tasks-activity-range')).toHaveText('31–34 of 34 entries');await expect(page.locator('#tasks-activity-page')).toHaveText('4');
        await expect(page.locator('#tasks-activity-next')).toBeDisabled();await expect(page.locator('#tasks-activity-prev')).toBeEnabled();
        await page.locator('#tasks-activity-first').click();await rows(page,10);await expect(page.locator('#tasks-activity-range')).toHaveText('1–10 of 34 entries');
        await page.locator('#tasks-activity-next').click();await rows(page,10);await expect(page.locator('#tasks-activity-range')).toHaveText('11–20 of 34 entries');
        await page.locator('#tasks-activity-limit').selectOption('25');await rows(page,9);await expect(page.locator('#tasks-activity-range')).toHaveText('26–34 of 34 entries');
        await page.locator('#tasks-activity-prev').click();await rows(page,25);await expect(page.locator('#tasks-activity-range')).toHaveText('1–25 of 34 entries');
        await page.locator('#tasks-activity-limit').selectOption('50');await rows(page,34);
        const added=await reply(page,id,'Newest reply');await page.locator('#tasks-activity-refresh').click();await rows(page,35);
        await expect(page.locator('#tasks-activity-range')).toHaveText('1–35 of 35 entries');await expect(page.locator('#tasks-activity-list>tr').last()).toContainText('#'+added.comment_id);
        await page.locator('#tasks-activity-limit').selectOption('10');await rows(page,5);await expect(page.locator('#tasks-activity-range')).toHaveText('31–35 of 35 entries');
        expect(errors).toEqual([]);
    }finally{await cleanup(page,[id]);}
});

test('Task history filters the entire task, keeps real author facets and distinguishes failed reads from zero results',async({page,browser})=>{
    const errors=await start(page),baseline=await request(page,'/members/2/roles'),member=await browser.newPage();
    const title='History filters '+Date.now(),id=await create(page,title),literal='Value_37% a"b\\c <literal> 한글';
    try{
        const granted=await request(page,'/members/2/roles','PUT',{roles:[...new Set([...baseline.roles,'translator'])]});expect(granted.roles).toContain('translator');await start(member,2);
        await update(page,id,{labels:[literal]});await seed(page,id,30);await reply(member,id,'Member reply one');await reply(member,id,'Member reply two');
        await open(page,id,title);await rows(page,4);const all=await request(page,'/tasks/'+id+'/activity?limit=50');expect(all.total).toBe(34);
        await expect(page.locator('#tasks-activity-user option')).toHaveCount(3);
        await page.locator('#tasks-activity-search').fill('a"b\\c');await rows(page,1);await expect(page.locator('#tasks-activity-range')).toHaveText('1–1 of 1 entries');
        await expect(page.locator('#tasks-activity-user option')).toHaveCount(3);await page.locator('#tasks-activity-search').fill('');
        await page.locator('#tasks-activity-user').selectOption('2');await rows(page,2);await expect(page.locator('#tasks-activity-range')).toHaveText('1–2 of 2 entries');
        const memberName=all.authors.find(row=>row.user_id===2).username;expect(await page.locator('.v3-task-history-user').allTextContents()).toEqual([expect.stringContaining(memberName),expect.stringContaining(memberName)]);
        await page.locator('#tasks-activity-search').fill('Absent_37%');await rows(page,0);await expect(page.locator('#tasks-activity-range')).toHaveText('0–0 of 0 entries');await expect(page.locator('#tasks-activity-status')).toHaveText('No matching changes.');
        await page.route('**/tasks/'+id+'/activity?*',route=>route.abort());await page.locator('#tasks-activity-refresh').click();await expect(page.locator('#tasks-activity-list')).toHaveAttribute('aria-busy','false');
        await expect(page.locator('#tasks-activity-status')).not.toHaveText('No matching changes.');await expect(page.locator('#tasks-activity-range')).toBeEmpty();await expect(page.locator('#tasks-activity-next')).toBeDisabled();
        await page.unroute('**/tasks/'+id+'/activity?*');await page.locator('#tasks-activity-search').fill('');await page.locator('#tasks-activity-refresh').click();await rows(page,2);
        expect(errors).toEqual([]);
    }finally{await cleanup(page,[id]);await member.close();const restored=await request(page,'/members/2/roles','PUT',{roles:baseline.roles});expect(restored.roles).toEqual([...baseline.roles].sort());}
});

test('Task history local date bounds become UTC, reject reversed drafts and restore all dates',async({page})=>{
    await start(page);const title='History dates '+Date.now(),id=await create(page,title);
    try{
        await open(page,id,title);await rows(page,1);const summary=page.locator('#tasks-activity-dates>summary');await summary.click();
        await page.locator('#tasks-activity-from').fill('2020-03-29');await page.locator('#tasks-activity-to').fill('2020-03-29');
        const receipt=latestResponse(page,id);await page.locator('#tasks-activity-date-apply').click();const response=await receipt,query=new URL(response.url()).searchParams;
        expect(query.get('since')).toBe('2020-03-28T23:00:00Z');expect(query.get('until')).toBe('2020-03-29T22:00:00Z');expect((await response.json()).total).toBe(0);await rows(page,0);
        await expect(summary).toBeFocused();await summary.press('Enter');await page.locator('#tasks-activity-from').fill('2020-04-02');await page.locator('#tasks-activity-to').fill('2020-04-01');
        let reads=0;const count=request=>{if(request.url().includes('/tasks/'+id+'/activity?'))reads++;};page.on('request',count);
        await page.locator('#tasks-activity-date-apply').click();await expect(page.locator('#tasks-activity-date-error')).toContainText('end must not precede');expect(reads).toBe(0);page.off('request',count);
        await page.locator('#tasks-activity-to').press('Escape');await expect(summary).toBeFocused();await expect(page.locator('#tasks-activity-from')).toBeHidden();
        await summary.click();await page.locator('#tasks-activity-date-clear').click();await rows(page,1);await expect(page.locator('#tasks-activity-date-caption')).toHaveText('All dates');
        await expect(page.locator('#tasks-activity-range')).toHaveText('1–1 of 1 entries');
    }finally{await cleanup(page,[id]);}
});

test('Task history details display only literal saved changes, description previews and reply IDs',async({page})=>{
    const errors=await start(page),title='Literal <original> '+Date.now(),id=await create(page,title),next='Literal <updated> "quoted"';
    try{
        await update(page,id,{title:next,body:'Description <literal> '+('x'.repeat(300)),priority:'high',progress:49});const added=await reply(page,id,'Real reply text');
        await open(page,id,next);await rows(page,3);const updated=page.locator('#tasks-activity-list>tr:has(.updated)'),summary=updated.locator('summary');await summary.focus();await summary.press('Enter');
        const panel=updated.locator('.v3-task-history-change-panel');await expect(panel).toContainText(title);await expect(panel).toContainText(next);await expect(panel).toContainText('Original description');
        const api=await request(page,'/tasks/'+id+'/activity');const body=api.activity.find(row=>row.action==='updated').changes.body.after;
        await expect(panel).toContainText(body.sha256);await expect(panel).toContainText(body.preview);await expect(panel).toContainText(String(body.length));
        await expect(panel).toContainText('not the full revision text');await expect(page.locator('#tasks-activity-list original,#tasks-activity-list updated,#tasks-activity-list literal')).toHaveCount(0);
        await summary.press('Escape');await expect(summary).toBeFocused();await expect(panel).toBeHidden();
        const replied=page.locator('#tasks-activity-list>tr:has(.replied)');await replied.locator('summary').click();await expect(replied.locator('.v3-task-history-change-panel')).toContainText(String(added.comment_id));
        await expect(replied.locator('.v3-task-history-change-panel')).not.toContainText('Real reply text');await expect(page.locator('#tasks-comments-list')).toContainText('Real reply text');
        await page.locator('#tasks-detail-title').click();await expect(replied.locator('.v3-task-history-change-panel')).toBeHidden();
        expect(errors).toEqual([]);
    }finally{await cleanup(page,[id]);}
});

test('Task history late filter and previous-task reads cannot replace the current filtered task',async({page})=>{
    const errors=await start(page),title='Race A '+Date.now(),id=await create(page,title),otherTitle='Race B '+Date.now(),other=await create(page,otherTitle);
    let releaseFilter,releaseTask,filterHeld=false,taskHeld=false;
    try{
        await open(page,id,title);
        await page.route('**/tasks/'+id+'/activity?*',async route=>{
            const response=await route.fetch(),query=new URL(route.request().url()).searchParams;
            if(query.get('q')==='Race A'){filterHeld=true;await new Promise(resolve=>releaseFilter=resolve);}
            else if(!query.has('q')){taskHeld=true;await new Promise(resolve=>releaseTask=resolve);}
            await route.fulfill({response});
        });
        await page.locator('#tasks-activity-search').fill('Race A');await expect.poll(()=>filterHeld).toBe(true);await page.locator('#tasks-activity-search').fill('absent');await rows(page,0);
        const filterResponse=page.waitForResponse(response=>response.url().includes('/tasks/'+id+'/activity?')&&new URL(response.url()).searchParams.get('q')==='Race A');releaseFilter();await filterResponse;
        await expect(page.locator('#tasks-activity-range')).toHaveText('0–0 of 0 entries');await rows(page,0);
        await page.locator('#tasks-activity-search').fill('');await expect.poll(()=>taskHeld).toBe(true);
        await open(page,other,otherTitle);await rows(page,1);const taskResponse=page.waitForResponse(response=>response.url().includes('/tasks/'+id+'/activity?')&&!new URL(response.url()).searchParams.has('q'));releaseTask();await taskResponse;
        await expect(page.locator('#tasks-activity-list')).toContainText(otherTitle);await expect(page.locator('#tasks-activity-list')).not.toContainText(title);await expect(page.locator('#tasks-activity-search')).toHaveValue('');
        expect(errors).toEqual([]);
    }finally{releaseFilter?.();releaseTask?.();await page.unroute('**/tasks/'+id+'/activity?*');await cleanup(page,[id,other]);}
});

test('Task history table, filters and real change popovers fit desktop and mobile in both themes and languages',async({page},info)=>{
    const errors=await start(page),title='Translation review <literal> '+Date.now(),id=await create(page,title),touchMeasurements=[];
    try{
        await update(page,id,{priority:'high',body:'Real description with <literal> content'});await reply(page,id,'Real review reply');await open(page,id,title);await rows(page,3);
        for(const width of [1660,390,320])for(const theme of ['light','dark']){
            await page.setViewportSize({width,height:1000});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            const history=taskPanel(page,'history');
            await expect(taskPanel(page,'discussion')).toBeHidden();await expect(history).toBeVisible();
            await expect(page.locator('.v3-task-history')).toHaveCount(1);
            await expect(page.locator('.v3-task-sidebar .v3-task-history')).toHaveCount(0);
            expect(await page.locator('#tasks-detail-view').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            for(const selector of ['#tasks-activity-search','#tasks-activity-user','#tasks-activity-dates>summary','#tasks-activity-limit']){
                const box=await page.locator(selector).evaluate(node=>{const rect=node.getBoundingClientRect();return {width:rect.width,rawHeight:rect.height,minHeight:parseFloat(getComputedStyle(node).minHeight)};});
                touchMeasurements.push({selector,width,theme,...box});expect(box.width).toBeGreaterThan(0);
                if(width<640){
                    // Match the 0.001 CSS-pixel measurement precision used for
                    // mobile task controls; 43.99px still fails the same >=44.
                    expect(Math.round(box.rawHeight*1000)/1000).toBeGreaterThanOrEqual(44);
                    expect(box.minHeight).toBe(44);
                }
            }
            // Scrolling outside an open popover dismisses it. Bring each
            // trigger into view before clicking and measuring the visible panel.
            async function checkPopover(trigger,panel){
                await trigger.scrollIntoViewIfNeeded();
                await trigger.click();
                await expect(panel).toBeVisible();
                const box=await panel.boundingBox();
                expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width+1);
            }
            const changes=page.locator('#tasks-activity-list>tr:has(.updated)');
            await checkPopover(changes.locator('summary'),changes.locator('.v3-task-history-change-panel'));
            await changes.locator('summary').press('Escape');
            await checkPopover(page.locator('#tasks-activity-dates>summary'),page.locator('.v3-task-history-date-panel'));
            await page.locator('#tasks-activity-from').press('Escape');await page.screenshot({path:info.outputPath('task-history-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
        }
        for(const language of ['pl','ko','en']){
            await page.evaluate(language=>I18N.setLang(language),language);await expect(page.locator('#tasks-activity-list')).toHaveAttribute('aria-busy','false');await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(3);
            await expect(page.locator('.v3-task-history')).not.toContainText('v3.tasks.history');
            expect(await page.locator('#tasks-detail-view').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
        }
        expect(errors).toEqual([]);
    }finally{
        await info.attach('history-touch-targets',{body:Buffer.from(JSON.stringify(touchMeasurements,null,2)),contentType:'application/json'});
        await cleanup(page,[id]);
    }
});

test('Task history suspended read cannot clear a newer filter after resume and sidebar navigation',async({page})=>{
    await start(page);const title='Suspended history '+Date.now(),id=await create(page,title);let release,held=false,heldRequest,routeDone=false,settled=false;
    const settlement=request=>{if(request===heldRequest)settled=true;};page.on('requestfinished',settlement);page.on('requestfailed',settlement);
    try{
        await open(page,id,title);let first=true;await page.route('**/tasks/'+id+'/activity?*',async route=>{
            const response=await route.fetch();if(first){first=false;heldRequest=route.request();held=true;await new Promise(resolve=>release=resolve);await route.fulfill({response});routeDone=true;}else await route.fulfill({response});
        });
        await page.locator('#tasks-activity-refresh').click();await expect.poll(()=>held).toBe(true);
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
        await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
        await page.locator('#tasks-activity-search').fill('absent');await rows(page,0);
        release();await expect.poll(()=>routeDone&&settled).toBe(true);await expect(page.locator('#tasks-activity-range')).toHaveText('0–0 of 0 entries');
        // Back returns to the same task. The Tasks sidebar link opens the list.
        const detailURL=page.url();
        await projectTab(page,'editor');await expect(taskPanel(page,'history')).toBeHidden();
        const [refresh]=await Promise.all([
            page.waitForRequest(request=>request.method()==='GET'&&new URL(request.url()).pathname.endsWith('/tasks/'+id+'/activity')),
            page.goBack()
        ]);
        expect(new URL(refresh.url()).searchParams.get('q')).toBe('absent');
        expect((await refresh.response())?.status()).toBe(200);
        await expect(page).toHaveURL(detailURL);await expect(page.locator('#tasks-detail-title')).toHaveText(title);
        await expect(taskPanel(page,'history')).toBeVisible();
        await expect(page.locator('#tasks-activity-search')).toHaveValue('absent');await rows(page,0);
        await expect(page.locator('#tasks-activity-range')).toHaveText('0–0 of 0 entries');
        await projectTab(page,'editor');await projectTab(page,'tasks');
        await expect(page.locator('#tasks-list-view')).toBeVisible();await expect(page.locator('#tasks-detail-view')).toBeHidden();
    }finally{release?.();page.off('requestfinished',settlement);page.off('requestfailed',settlement);await page.unroute('**/tasks/'+id+'/activity?*');await cleanup(page,[id]);}
});
