'use strict';
/* Real task commands and disposable SQL data; no mocked task rendering. */
const {test,expect}=require('./editor_ui_transport.cjs');
const {taskTab,taskPanel,selectTaskTab}=require('./task_detail_tabs_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAFAAAAA8CAIAAAB+RarbAAAAdklEQVR4nOXOMQEAMAyAMIbySp+L9iAK8oahRGIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkRmIkxuvAtg/zlwF4IS5kjgAAAABJRU5ErkJggg==','base64');
const image={name:'Review scene.png',mimeType:'image/png',buffer:png};

async function start(page){
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
    await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
    await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
    await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());return errors;
}
async function request(page,path,method='GET',json=null){
    return page.evaluate(({path,method,json})=>scriptNekoTestHTTP.request(path,method,json),{path,method,json});
}
async function create(page,values={}){
    const result=await page.evaluate(async values=>{
        const entry=await scriptNekoTestHTTP.current();
        return scriptNekoTestHTTP.request('/tasks','POST',{
            command_version:2,title:'Korekta pierwszego rozdziału',body:'Sprawdź spójność tekstu w grze.',
            category:'proofreading',assigned_to:1,labels:['Korekta'],priority:'normal',progress:0,
            document_id:entry.document_id,entry_id:entry.id,
            checklist:[{id:scriptNekoApi.operationId(),text:'Porównaj z oryginałem',done:false},
                {id:scriptNekoApi.operationId(),text:'Sprawdź terminologię',done:false}],
            ...values,operation_id:scriptNekoApi.operationId()
        });
    },values);expect(result.success).toBe(true);return result.task_id;
}
async function update(page,id,values){
    const current=await request(page,'/tasks/'+id);
    const result=await page.evaluate(({id,values,revision})=>scriptNekoTestHTTP.request('/tasks/'+id,'PATCH',{
        ...values,expected_revision:revision,operation_id:scriptNekoApi.operationId()
    }),{id,values,revision:current.task.revision});expect(result.success).toBe(true);
}
async function reply(page,id,text){
    const result=await page.evaluate(({id,text})=>scriptNekoTestHTTP.request('/tasks/'+id+'/comments','POST',{
        text,operation_id:scriptNekoApi.operationId()
    }),{id,text});expect(result.success).toBe(true);return result;
}
async function open(page,id){
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
    await expect(page.locator('#tasks-detail-title')).toBeVisible();
}
async function expandHistory(page){
    await selectTaskTab(page,'history');
}
async function cleanup(page,id){
    if(!id||page.isClosed())return;const current=await request(page,'/tasks/'+id);
    if(current.task){const result=await page.evaluate(({id,revision})=>scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{
        expected_revision:revision,operation_id:scriptNekoApi.operationId()
    }),{id,revision:current.task.revision});expect(result.success).toBe(true);}
}
const discussion=page=>taskPanel(page,'discussion');
const summary=page=>page.locator('.v3-task-summary-card');
const details=page=>page.locator('#tasks-detail-meta').locator('xpath=ancestor::section[1]');
const checklist=page=>page.locator('#tasks-detail-checklist').locator('xpath=ancestor::section[1]');
const history=page=>taskPanel(page,'history');
const detailsCard='section:has(> #tasks-detail-meta)',checklistCard='section:has(> #tasks-detail-checklist)';
const summaryCard='.v3-task-summary-card',replyButton='[onclick="ScriptNekoEditor.actions.postTaskComment()"]';
function assertBounds(box,viewport,label){
    expect(box.x,label+' left edge').toBeGreaterThanOrEqual(-1);
    expect(box.x+box.width,label+' right edge').toBeLessThanOrEqual(viewport.width+1);
    expect(box.y,label+' top edge').toBeGreaterThanOrEqual(-1);
    expect(box.y+box.height,label+' bottom edge').toBeLessThanOrEqual(viewport.height+1);
}
async function contained(locator,viewport,label){
    await expect(locator,label+' is visible').toBeVisible();
    await locator.scrollIntoViewIfNeeded();
    await expect(locator,label+' is not clipped by a scroll container').toBeInViewport({ratio:0.99});
    assertBounds(await locator.boundingBox(),viewport,label);
}
async function containedTogether(page,viewport,targets){
    // Sample all visible rows in one frame. Preserve Playwright's individual
    // scroll, retry and clipping checks for anything not already in view.
    const boxes=await page.evaluate(async targets=>{
        const nodes=targets.map(([,selector,first])=>{
            const matches=document.querySelectorAll(selector);
            return (first||matches.length===1)?matches[0]:null;
        });
        const visible=new Map();
        await new Promise(resolve=>{
            const observer=new IntersectionObserver(entries=>{
                observer.disconnect();
                for(const {target,intersectionRatio,boundingClientRect:box} of entries){
                    if(intersectionRatio>=0.99&&box.width>0&&box.height>0&&getComputedStyle(target).visibility==='visible')
                        visible.set(target,box.toJSON());
                }
                resolve();
            });
            for(const node of nodes)if(node)observer.observe(node);
            if(!nodes.some(Boolean))resolve();
        });
        return nodes.map(node=>visible.get(node));
    },targets);
    for(const [index,[label,selector,first]] of targets.entries()){
        if(boxes[index])assertBounds(boxes[index],viewport,label);
        else{
            const locator=page.locator(selector);
            await contained(first?locator.first():locator,viewport,label);
        }
    }
}
async function noHorizontalOverflow(page){
    const problems=await page.evaluate(selectors=>{
        const issues=document.documentElement.scrollWidth>innerWidth+1?['document']:[];
        for(const selector of selectors){
            const matches=[...document.querySelectorAll(selector)].filter(node=>{
                const box=node.getBoundingClientRect();
                return box.width>0&&box.height>0&&getComputedStyle(node).visibility==='visible';
            });
            if(matches.length!==1||matches[0].scrollWidth>matches[0].clientWidth+1)issues.push(selector);
        }
        return issues;
    },['#tasks-detail-view',summaryCard,detailsCard,checklistCard,'#tasks-detail-view [role="tabpanel"]']);
    expect(problems,'visible task sections fit horizontally').toEqual([]);
}
async function noInnerTaskScroll(page){
    const owners=await page.locator('#tasks-detail-view').evaluate(view=>[view,...view.querySelectorAll('*')].filter(node=>{
        if(!(node instanceof HTMLElement)||!node.clientHeight||node.tagName==='TEXTAREA'||node.closest('[popover]'))return false;
        return ['auto','scroll'].includes(getComputedStyle(node).overflowY)&&node.scrollHeight>node.clientHeight+1;
    }).map(node=>node.id||node.className));
    expect(owners,'task content has no separate vertical scrolling areas').toEqual([]);
}
async function hasInnerScroll(locator){
    return locator.evaluate(node=>{
        for(let current=node;current&&current.id!=='tasks-detail-view';current=current.parentElement){
            const overflow=getComputedStyle(current).overflowY;
            if(['auto','scroll'].includes(overflow)&&current.scrollHeight>current.clientHeight+1)return true;
        }
        return false;
    });
}
async function scrollWholePage(page){
    const before=await page.evaluate(()=>scrollY);
    await page.evaluate(before=>scrollBy(0,before>0?-40:40),before);
    await expect.poll(()=>page.evaluate(()=>scrollY)).not.toBe(before);
}
async function checkPendingScroll(page,trigger,panel){
    // Scrolling into view changes the page position immediately, but the
    // browser can deliver the scroll event after the click opens the panel.
    await trigger.evaluate(async node=>{
        const before=scrollY;
        const delivered=new Promise(resolve=>document.addEventListener('scroll',resolve,{once:true}));
        scrollBy({top:before>0?-12:12,behavior:'instant'});
        if(scrollY===before)throw new Error('Expected the task page to scroll');
        node.click();
        await delivered;
    });
    await expect(panel).toBeVisible();
    await scrollWholePage(page);
    await expect(panel).toBeHidden();
}
async function centeredIcon(button){
    await button.scrollIntoViewIfNeeded();
    const {bounds,icon,content}=await button.evaluate(node=>{
        const icons=node.querySelectorAll('svg');
        if(icons.length!==1)throw new Error('Expected exactly one button icon');
        const range=document.createRange();range.selectNodeContents(node);
        return {bounds:node.getBoundingClientRect().toJSON(),icon:icons[0].getBoundingClientRect().toJSON(),
            content:range.getBoundingClientRect().toJSON()};
    });
    expect(Math.abs(icon.y+icon.height/2-bounds.y-bounds.height/2),'button icon is vertically centered').toBeLessThanOrEqual(2);
    expect(Math.abs(content.left+content.width/2-bounds.x-bounds.width/2),'button content is horizontally centered').toBeLessThanOrEqual(2);
}
async function assertRelatedContextVisible(page){
    const link=page.locator('#tasks-detail-context');
    await link.scrollIntoViewIfNeeded();
    try{await expect(link,'related dialogue is visible beside the task title').toBeInViewport({ratio:0.99});}
    catch(error){
        console.log('Related context clipping diagnostics:',JSON.stringify(await link.evaluate(node=>{
            const rows=[];for(let current=node;current&&current.id!=='tasks-modal';current=current.parentElement){
                const style=getComputedStyle(current),rect=current.getBoundingClientRect();
                rows.push({id:current.id,className:current.className,top:rect.top,bottom:rect.bottom,height:rect.height,
                    clientHeight:current.clientHeight,scrollHeight:current.scrollHeight,padding:style.padding,margin:style.margin,
                    lineHeight:style.lineHeight,minHeight:style.minHeight,overflowY:style.overflowY,flex:style.flex});
            }return rows;
        })));throw error;
    }
}

test('reference task layout has a primary post and discussion beside separate summary, checklist and technical cards',async({page},info)=>{
    const errors=await start(page);let id;
    try{
        id=await create(page);await reply(page,id,'Sprawdziłem początek rozdziału.');
        for(const progress of [10,20,30])await update(page,id,{progress});
        await open(page,id);
        await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
        await expect(history(page)).toBeHidden();
        await taskTab(page,'discussion').focus();await page.keyboard.press('ArrowRight');
        await expect(taskTab(page,'attachments')).toBeFocused();
        await page.keyboard.press('Enter');await expect(taskTab(page,'attachments')).toHaveAttribute('aria-selected','true');
        await expect(taskPanel(page,'attachments')).toBeVisible();
        await page.keyboard.press('End');await expect(taskTab(page,'links')).toBeFocused();
        await page.keyboard.press('Enter');await expect(taskPanel(page,'links')).toBeVisible();
        await page.keyboard.press('Home');await expect(taskTab(page,'discussion')).toBeFocused();
        await page.keyboard.press('Enter');await expect(discussion(page)).toBeVisible();
        await expect(page.locator('.v3-task-sidebar .v3-task-history')).toHaveCount(0);
        await expect(page.locator('.v3-task-history')).toHaveCount(1);
        await expect(page.locator('.v3-task-post-heading #tasks-detail-context-section')).toHaveCount(1);
        await expect(details(page).locator('#tasks-detail-context-section')).toHaveCount(0);
        await expect(page.locator('.v3-task-hero .v3-task-hero-summary')).toHaveCount(0);
        await expect(page.locator('#tasks-comments-list [data-reply-id]')).toHaveCount(1);
        await expect(page.locator('#tasks-detail-checklist input')).toHaveCount(2);
        for(const viewport of [{width:1440,height:900},{width:1366,height:768},{width:1280,height:720}]){
            await page.setViewportSize(viewport);
            for(const theme of ['light','dark']){
                await page.evaluate(async theme=>{
                    document.documentElement.dataset.theme=theme;
                    scrollTo(0,0);
                    await document.fonts.ready;
                },theme);
                await containedTogether(page,viewport,[
                    ['post','.v3-task-hero'],['summary',summaryCard],['details',detailsCard],['checklist',checklistCard],
                    ['reply input','#tasks-comment-input'],['send reply',replyButton],
                    ['short reply text','#tasks-comments-list .comment-body',true],
                    ['status, priority and category','#tasks-detail-hero-badges'],
                    ['task labels','#tasks-detail-hero-labels'],['category control','#tasks-detail-category'],
                    ['status control','#tasks-detail-status'],['reply reaction','#tasks-comments-list [data-reaction-primary]',true],
                    ...['assignee','due','progress'].map(name=>['task summary '+name,'#tasks-detail-'+name]),
                    ...['discussion','attachments','history','links'].map(name=>[name+' tab','#tasks-detail-tab-'+name])
                ]);
                await assertRelatedContextVisible(page);
                await noHorizontalOverflow(page);await noInnerTaskScroll(page);
                const {composer,post,primary,sidebar,hero,resources,heading,body,taskSummary,check,metadata}=await page.evaluate(selectors=>{
                    const boxes={};
                    for(const [key,selector] of Object.entries(selectors)){
                        const nodes=document.querySelectorAll(selector);
                        if(nodes.length!==1)throw new Error('Expected exactly one '+selector);
                        if(key==='taskSummary'){
                            for(const metric of ['assignee','due','progress']){
                                if(nodes[0].querySelectorAll('#tasks-detail-'+metric).length!==1)
                                    throw new Error('Missing or duplicate task summary '+metric);
                            }
                        }
                        boxes[key]=nodes[0].getBoundingClientRect().toJSON();
                        if(!boxes[key].width||!boxes[key].height)throw new Error('Empty bounds for '+selector);
                    }
                    return boxes;
                },{
                    composer:'#tasks-detail-view .comment-form',post:'#tasks-comments-list [data-reply-id]',
                    primary:'.v3-task-primary',sidebar:'.v3-task-sidebar',hero:'.v3-task-hero',resources:'.v3-task-discussion',
                    heading:'.v3-task-post-heading',body:'#tasks-detail-body',taskSummary:summaryCard,check:checklistCard,metadata:detailsCard
                });
                expect(composer.y+composer.height,'reply composer is above the posts').toBeLessThanOrEqual(post.y+1);
                expect(primary.x+primary.width,'post and discussion form the left column').toBeLessThanOrEqual(sidebar.x+1);
                expect(hero.y+hero.height,'discussion follows the full post').toBeLessThanOrEqual(resources.y+1);
                expect(heading.y+heading.height,'title and related dialogue precede the description').toBeLessThanOrEqual(body.y+1);
                expect(Math.abs(hero.y-taskSummary.y),'summary aligns with the primary post').toBeLessThanOrEqual(1);
                expect(taskSummary.y+taskSummary.height,'summary precedes checklist').toBeLessThanOrEqual(check.y+1);
                expect(check.y+check.height,'checklist is above Details').toBeLessThanOrEqual(metadata.y+1);
                await centeredIcon(page.locator(replyButton));
                await centeredIcon(page.locator('#tasks-detail-edit-btn'));
                await page.evaluate(()=>scrollTo(0,0));
                await page.screenshot({path:info.outputPath('task-discussion-'+viewport.width+'x'+viewport.height+'-'+theme+'.png'),animations:'disabled'});
                await expandHistory(page);await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(5);
                await expect(discussion(page)).toBeHidden();
                await history(page).scrollIntoViewIfNeeded();await expect(history(page)).toBeInViewport();
                const fields=[['author','.v3-task-history-user>span:last-child'],
                    ['action','.v3-task-history-chip'],['change','.v3-task-history-summary>span'],
                    ['date','time'],['saved changes','summary']];
                await containedTogether(page,viewport,fields.map(([label,selector])=>[
                    'first history '+label,'#tasks-activity-list>tr:first-of-type '+selector
                ]));
                await noHorizontalOverflow(page);await noInnerTaskScroll(page);
                await page.screenshot({path:info.outputPath('task-history-'+viewport.width+'x'+viewport.height+'-'+theme+'.png'),animations:'disabled'});
                await selectTaskTab(page,'discussion');await expect(history(page)).toBeHidden();
            }
        }
        await expandHistory(page);
        const change=page.locator('#tasks-activity-list>tr:has(.updated)').last();
        await change.locator('summary').click();
        await contained(change.locator('.v3-task-history-change-panel'),{width:1280,height:720},'saved history changes');
        expect(await change.locator('.v3-task-history-change-panel').evaluate(node=>node.matches(':popover-open'))).toBe(true);
        const olderChange=page.locator('#tasks-activity-list>tr:has(.updated)').first();
        await olderChange.locator('summary').click();await expect(change.locator('.v3-task-history-change-panel')).toBeHidden();
        await expect(olderChange.locator('.v3-task-history-change-panel')).toBeVisible();
        await page.keyboard.press('Escape');await expect(olderChange.locator('.v3-task-history-change-panel')).toBeHidden();
        await checkPendingScroll(page,olderChange.locator('summary'),olderChange.locator('.v3-task-history-change-panel'));
        await page.locator('#tasks-activity-dates>summary').click();
        await contained(page.locator('.v3-task-history-date-panel'),{width:1280,height:720},'date filter menu');
        await page.locator('#tasks-activity-from').focus();await page.setViewportSize({width:1366,height:768});
        await expect(page.locator('.v3-task-history-date-panel')).toBeVisible();
        await contained(page.locator('.v3-task-history-date-panel'),{width:1366,height:768},'date filter after viewport resizing');
        await page.keyboard.press('Escape');await expect(page.locator('#tasks-activity-from')).toBeHidden();
        await page.locator('#tasks-activity-search').fill('Nieistniejący wpis');
        await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(0);
        await selectTaskTab(page,'discussion');await expect(history(page)).toBeHidden();
        await expandHistory(page);await expect(page.locator('#tasks-activity-search')).toHaveValue('Nieistniejący wpis');
        await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(0);
        await page.locator('#tasks-activity-search').fill('');await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(5);
        // Compact presentation keeps actual mutations accessible, rather than
        // concealing the checklist or replacing details with a static preview.
        await page.locator('#tasks-detail-checklist input').first().check();
        await expect(page.locator('#tasks-detail-checklist input').first()).toBeChecked();
        await selectTaskTab(page,'discussion');
        await page.locator('#tasks-comment-input').fill('Potwierdzam poprawki.');
        await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
        await expect(page.locator('#tasks-comments-list [data-reply-id]')).toHaveCount(2);
        expect((await request(page,'/tasks/'+id+'/comments')).comments.map(row=>row.body)).toContain('Potwierdzam poprawki.');
        await page.locator('#tasks-detail-add-checklist').click();
        await expect(page.locator('#tasks-edit-checklist')).toBeFocused();
        await page.locator('#tasks-edit-checklist').fill('Sprawdź spójność rozdziału');
        await page.locator('#tasks-edit-add-checklist').click();await page.locator('#tasks-edit-save').click();
        await expect(page.locator('#tasks-edit-view')).toBeHidden();
        await expect(page.locator('#tasks-detail-checklist input')).toHaveCount(3);
        await page.locator('#tasks-detail-set-due').click();await expect(page.locator('#tasks-edit-due')).toBeFocused();
        await page.locator('#tasks-edit-due').fill('2030-12-01');await page.locator('#tasks-edit-save').click();
        await expect(page.locator('#tasks-edit-view')).toBeHidden();
        const saved=await request(page,'/tasks/'+id);expect(saved.task.due_date).toBe('2030-12-01');expect(saved.task.progress).toBe(30);
        await selectTaskTab(page,'links');await expect(page.locator('#tasks-detail-links button')).toHaveCount(1);
        await page.locator('#tasks-detail-context').click();
        await expect(page.locator('#tgt-ta')).toBeVisible();
        expect((await page.evaluate(()=>scriptNekoTestHTTP.current())).id).toBe(saved.task.entry_id);
        expect(errors).toEqual([]);
    }finally{await cleanup(page,id);}
});

test('long posts and replies retain natural height and share one page scroll on desktop',async({page},info)=>{
    await page.setViewportSize({width:1280,height:720});const errors=await start(page);let id;
    try{
        id=await create(page,{body:Array.from({length:100},(_,index)=>'Opis '+index+': '+'bardzo długi tekst '.repeat(4)).join('\n')});
        for(let index=0;index<20;index++)await reply(page,id,'Odpowiedź '+index+'\n'+('Pełny komentarz zespołu. '.repeat(20)));
        await open(page,id);
        await page.locator('#tasks-comment-input').fill('Pliki z uwagami');
        await page.locator('#tasks-reply-media [data-post-files]').setInputFiles([image,
            {name:'Review.zip',mimeType:'application/zip',buffer:Buffer.from('Fixture downloadable archive')}]);
        for(const theme of ['light','dark']){
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await noHorizontalOverflow(page);await noInnerTaskScroll(page);
            await contained(page.locator('#tasks-comment-input'),{width:1280,height:720},'reply composer with pending files');
            await contained(page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]'),{width:1280,height:720},'send reply with pending files');
            expect(await hasInnerScroll(page.locator('#tasks-detail-body'))).toBe(false);
            expect(await hasInnerScroll(page.locator('#tasks-comments-list'))).toBe(false);
            expect((await page.locator('#tasks-detail-body').boundingBox()).height).toBeGreaterThan(720);
            expect(await page.locator('#tasks-detail-body').evaluate(node=>node.scrollHeight<=node.clientHeight+1)).toBe(true);
            expect(await page.locator('#tasks-comments-list .comment-body').last().evaluate(node=>node.scrollHeight<=node.clientHeight+1)).toBe(true);
            expect(await page.evaluate(()=>document.scrollingElement.scrollHeight>innerHeight)).toBe(true);
            const lastPost=page.locator('#tasks-comments-list [data-reply-id]').last();
            await lastPost.scrollIntoViewIfNeeded();await expect(lastPost).toBeInViewport();
            expect(await page.evaluate(()=>scrollY)).toBeGreaterThan(0);
            await contained(page.locator('#tasks-comment-input'),{width:1280,height:720},'composer reachable after scrolling all replies');
            await centeredIcon(page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]'));
            await page.screenshot({path:info.outputPath('long-task-'+theme+'.png'),animations:'disabled'});
        }
        // Fixed popovers remain readable and release their owned state when
        // the single page scroll moves the originating post.
        const firstReply=page.locator('#tasks-comments-list [data-reply-id]').first();
        const reaction=firstReply.locator('[data-reaction-primary]');await reaction.click();
        await expect(reaction).toHaveAttribute('aria-pressed','true');
        const toggle=firstReply.locator('[data-reaction-names]');
        const names=firstReply.locator('[data-reaction-users]');
        await toggle.click();await expect(names).toBeVisible();
        expect(await names.evaluate(node=>node.matches(':popover-open'))).toBe(true);
        await contained(names,{width:1280,height:720},'reaction names in top layer');
        await names.dispatchEvent('scroll');await expect(names).toBeVisible();
        await scrollWholePage(page);
        await expect(names).toBeHidden();
        await checkPendingScroll(page,toggle,names);
        await toggle.click();await expect(names).toBeVisible();await page.keyboard.press('Escape');
        await expect(names).toBeHidden();
        await toggle.click();await expect(names).toBeVisible();await page.locator('#tasks-detail-title').click();
        await expect(names).toBeHidden();
        await toggle.click();await expect(names).toBeVisible();await page.setViewportSize({width:1366,height:768});
        await expect(names).toBeHidden();
        await expandHistory(page);await page.locator('#tasks-activity-limit').selectOption('25');
        await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(21);
        const historyChange=page.locator('#tasks-activity-list>tr').first();
        await historyChange.locator('summary').click();
        const historyNames=historyChange.locator('.v3-task-history-change-panel');
        await contained(historyNames,{width:1366,height:768},'history changes in the top layer');
        expect(await historyNames.evaluate(node=>node.matches(':popover-open'))).toBe(true);
        await noInnerTaskScroll(page);await scrollWholePage(page);
        await expect(historyNames).toBeHidden();
        expect(errors).toEqual([]);
    }finally{await cleanup(page,id);}
});

test('320 and 390 px mobile use readable tabs with reachable details, checklist and reply attachments',async({page},info)=>{
    await page.setViewportSize({width:320,height:844});const errors=await start(page);let id;
    try{
        id=await create(page);await reply(page,id,'Sprawdziłem tekst.');await open(page,id);
        await expect(history(page)).toBeHidden();
        for(const width of [320,390])for(const theme of ['light','dark']){
            await page.setViewportSize({width,height:844});
            await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            await selectTaskTab(page,'discussion');
            for(const locator of [page.locator('.v3-task-hero'),discussion(page),summary(page),details(page),checklist(page)]){
                await locator.scrollIntoViewIfNeeded();await expect(locator).toBeVisible();
                await expect(locator).toBeInViewport();
                expect(await locator.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
            }
            const taskSummary=await summary(page).boundingBox(),check=await checklist(page).boundingBox(),metadata=await details(page).boundingBox();
            expect(taskSummary.y+taskSummary.height).toBeLessThanOrEqual(check.y+1);
            expect(check.y+check.height).toBeLessThanOrEqual(metadata.y+1);
            await assertRelatedContextVisible(page);await noInnerTaskScroll(page);
            await page.locator('#tasks-detail-checklist input').last().check();
            await expect(page.locator('#tasks-detail-checklist input').last()).toBeChecked();
            await expandHistory(page);await history(page).scrollIntoViewIfNeeded();
            await expect(history(page)).toBeInViewport();
            await expect(discussion(page)).toBeHidden();
            await selectTaskTab(page,'discussion');
            for(const name of ['discussion','attachments','history','links'])expect((await taskTab(page,name).boundingBox()).height).toBeGreaterThanOrEqual(44);
            const send=page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]');
            await send.scrollIntoViewIfNeeded();expect((await send.boundingBox()).height).toBeGreaterThanOrEqual(44);
            await centeredIcon(send);await centeredIcon(page.locator('#tasks-detail-edit-btn'));
            await noHorizontalOverflow(page);await noInnerTaskScroll(page);
            await page.evaluate(()=>scrollTo(0,0));
            await page.screenshot({path:info.outputPath('mobile-task-'+width+'-'+theme+'.png'),animations:'disabled',fullPage:true});
        }
        await page.locator('#tasks-comment-input').fill('Uwagi z telefonu');
        await page.locator('#tasks-reply-media [data-post-files]').setInputFiles(image);
        await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
        await expect(page.locator('#tasks-comments-list [data-reply-id]')).toHaveCount(2);
        await expect(page.locator('#tasks-comments-list [data-reply-id]').last()).toContainText('Uwagi z telefonu');
        await expect(page.locator('#tasks-comments-list [data-reply-id]').last().locator('[data-attachment-id]')).toHaveCount(1);
        expect(errors).toEqual([]);
    }finally{await cleanup(page,id);}
});

test('real poll controls remain reachable in the compact discussion on laptop and mobile',async({page},info)=>{
    await page.setViewportSize({width:1280,height:720});const errors=await start(page);let id;
    try{
        id=await create(page,{kind:'poll',title:'Wybierz wersję przekładu',poll_options:['Pierwsza wersja','Druga wersja']});
        await open(page,id);await expect(page.locator('#tasks-detail-poll')).toBeVisible();
        await expect(page.locator('#tasks-poll-options input')).toHaveCount(2);
        for(const viewport of [{width:1280,height:720},{width:320,height:844}])for(const theme of ['light','dark']){
            await page.setViewportSize(viewport);await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
            await page.locator('#tasks-poll-options input').first().check();
            await page.locator('#tasks-poll-actions').getByRole('button',{name:'Zagłosuj',exact:true}).click();
            await expect(page.locator('#tasks-poll-summary')).toHaveText('Łącznie głosów: 1');
            await page.locator('#tasks-poll-options input').last().check();
            await page.locator('#tasks-poll-actions').getByRole('button',{name:'Zmień głos',exact:true}).click();
            await expect(page.locator('#tasks-poll-options input').last()).toBeChecked();
            await expect(page.locator('.sn-task-poll-option-heading').last()).toContainText('1 · 100%');
            await page.locator('#tasks-poll-actions').getByRole('button',{name:'Wycofaj głos',exact:true}).click();
            await expect(page.locator('#tasks-poll-summary')).toHaveText('Łącznie głosów: 0');
            await expect(page.locator('#tasks-poll-options input:checked')).toHaveCount(0);
            if(viewport.width>=1000){await noHorizontalOverflow(page);await contained(page.locator('#tasks-comment-input'),viewport,'poll reply composer');}
            else expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
            expect(await page.locator('#tasks-detail-poll').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
            await noInnerTaskScroll(page);
            await page.screenshot({path:info.outputPath('poll-'+viewport.width+'-'+theme+'.png'),animations:'disabled',fullPage:viewport.width<1000});
        }
        expect(errors).toEqual([]);
    }finally{await cleanup(page,id);}
});

test('a delayed reply snapshot preserves a newer draft and does not steal page scroll or tab focus',async({page})=>{
    await page.setViewportSize({width:1280,height:720});const errors=await start(page),ids=[];
    let releaseHeld,pattern;
    try{
        for(const mode of ['draft','history']){
            const id=await create(page,{title:'Reply intent '+mode});ids.push(id);
            for(let index=0;index<8;index++)await reply(page,id,'Previous reply '+index);
            await open(page,id);await expect(page.locator('#tasks-comments-list [data-reply-id]')).toHaveCount(8);
            let held=false,delivered=false;pattern='**/tasks/'+id+'/comments?*';
            await page.route(pattern,async route=>{
                const response=await route.fetch();held=true;await new Promise(resolve=>releaseHeld=resolve);
                await route.fulfill({response});delivered=true;
            },{times:1});
            const input=page.locator('#tasks-comment-input'),sent='Accepted reply '+mode,draft='Newer unsent reply '+mode;
            await input.fill(sent);await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
            await expect.poll(()=>held).toBe(true);
            await input.fill(draft);
            if(mode==='history'){
                await selectTaskTab(page,'history');await taskTab(page,'history').focus();
            }else await input.press('End');
            await page.evaluate(()=>scrollTo(0,0));
            const before=await page.evaluate(()=>({top:scrollY,focus:document.activeElement.id}));
            expect(before.focus).toBe(mode==='history'?'tasks-detail-tab-history':'tasks-comment-input');
            releaseHeld();await expect.poll(()=>delivered).toBe(true);
            await expect(page.locator('#tasks-comments-list [data-reply-id]')).toHaveCount(9);
            await expect(page.locator('#tasks-comments-list [data-reply-id]').last()).toContainText(sent);
            await expect(input).toHaveValue(draft);
            expect(await page.evaluate(()=>({top:scrollY,focus:document.activeElement.id}))).toEqual(before);
            await expect(taskTab(page,mode==='history'?'history':'discussion')).toHaveAttribute('aria-selected','true');
            await page.unroute(pattern);pattern=null;releaseHeld=null;
            const persisted=await request(page,'/tasks/'+id+'/comments');
            expect(persisted.total).toBe(9);expect(persisted.comments.filter(row=>row.body===sent)).toHaveLength(1);
        }
        expect(errors).toEqual([]);
    }finally{
        releaseHeld?.();if(pattern)await page.unroute(pattern);
        for(const id of ids)await cleanup(page,id);
    }
});

test('history tab loads on demand, retains filters and closes owned popovers when another tab is selected',async({page})=>{
    await page.setViewportSize({width:1280,height:720});const errors=await start(page);let id,other;
    let releaseHeld;
    try{
        id=await create(page);let reads=0;
        page.on('request',request=>{if(request.url().includes('/tasks/'+id+'/activity?'))reads++;});
        await open(page,id);await expect(history(page)).toBeHidden();
        expect(reads,'unread activity is not fetched before the history tab is opened').toBe(0);
        await expandHistory(page);await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(1);expect(reads).toBeGreaterThan(0);
        await page.locator('#tasks-activity-search').fill('Brak takiego wpisu');await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(0);
        await selectTaskTab(page,'discussion');await expandHistory(page);
        await expect(page.locator('#tasks-activity-search')).toHaveValue('Brak takiego wpisu');await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(0);
        await page.locator('#tasks-activity-search').fill('');await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(1);
        await page.locator('#tasks-detail-checklist input').first().check();await expect(page.locator('#tasks-detail-checklist input').first()).toBeChecked();
        await expect(taskTab(page,'history')).toHaveAttribute('aria-selected','true');
        await selectTaskTab(page,'discussion');
        await page.locator('#tasks-comment-input').fill('Potwierdzam zmianę');await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
        await expect(page.locator('#tasks-comments-list [data-reply-id]')).toHaveCount(1);
        await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
        await page.locator('#tasks-comment-input').fill('Draft retained across tabs');
        await expandHistory(page);
        await page.locator('#tasks-activity-dates>summary').click();await expect(page.locator('.v3-task-history-date-panel')).toBeVisible();
        // A clamped popover can cover part of the heading. Keyboard activation
        // remains available and must release every panel owned by the history.
        await taskTab(page,'discussion').focus();await taskTab(page,'discussion').press('Enter');
        await expect(page.locator('.v3-task-history-date-panel')).toBeHidden();await expect(history(page)).toBeHidden();
        await expect(page.locator('#tasks-comment-input')).toHaveValue('Draft retained across tabs');
        await expandHistory(page);other=await create(page,{title:'Inne zadanie'});await open(page,other);
        await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
        await expect(history(page)).toBeHidden();
        let held=false,done=false;
        await page.route('**/tasks/'+other+'/activity?*',async route=>{
            const response=await route.fetch();held=true;await new Promise(resolve=>releaseHeld=resolve);
            await route.fulfill({response});done=true;
        });
        await taskTab(page,'history').click();await expect.poll(()=>held).toBe(true);
        await selectTaskTab(page,'discussion');releaseHeld();await expect.poll(()=>done).toBe(true);
        await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
        await expect(history(page)).toBeHidden();expect(errors).toEqual([]);
    }finally{releaseHeld?.();if(other)await page.unroute('**/tasks/'+other+'/activity?*');await cleanup(page,id);await cleanup(page,other);}
});

test('unavailable task clears a pending history snapshot and never accepts its late rows',async({page})=>{
    const errors=await start(page);let id,releaseHeld,held=false,done=false;
    try{
        id=await create(page,{title:'Task removed during history read'});await open(page,id);
        await page.route('**/tasks/'+id+'/activity?*',async route=>{
            const response=await route.fetch();held=true;await new Promise(resolve=>releaseHeld=resolve);
            await route.fulfill({response});done=true;
        });
        await taskTab(page,'history').click();await expect.poll(()=>held).toBe(true);
        await cleanup(page,id);
        const missing=await request(page,'/tasks/'+id);expect(missing.success).toBe(false);expect(missing.code).toBe('not_found');
        await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
        await expect(page.locator('#tasks-detail-title')).toHaveText(missing.error);
        await expect(page.locator('#tasks-activity-list')).toHaveAttribute('aria-busy','false');
        await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(0);
        await expect(page.locator('#tasks-activity-range')).toBeEmpty();
        releaseHeld();await expect.poll(()=>done).toBe(true);
        await expect(page.locator('#tasks-activity-list>tr')).toHaveCount(0);
        await expect(page.locator('#tasks-activity-range')).toBeEmpty();
        expect(errors).toEqual([]);
    }finally{releaseHeld?.();if(id)await page.unroute('**/tasks/'+id+'/activity?*');await cleanup(page,id);}
});
