'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {taskTab,taskPanel}=require('./task_detail_tabs_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20240';
async function start(page){
  await page.setViewportSize({width:1660,height:1000});
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
  await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());
}
async function create(page,title,values={}){
  const result=await page.evaluate(({title,values})=>scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title,...values,operation_id:scriptNekoApi.operationId()
  }),{title,values});
  expect(result.success).toBe(true);return result.task_id;
}
async function cleanup(page,ids){
  await page.evaluate(async ids=>{for(const id of ids){const current=await scriptNekoTestHTTP.request('/tasks/'+id);if(current.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:current.task.revision,operation_id:scriptNekoApi.operationId()});}},ids);
}
async function mobileTouchHeight(page,id,width,theme,measurements){
  let current;
  await expect.poll(async()=>{
    current=await page.locator('#'+id).evaluate(node=>({rawHeight:node.getBoundingClientRect().height,minHeight:parseFloat(getComputedStyle(node).minHeight)}));
    measurements.set(`${width}:${theme}:${id}`,{id,width,theme,...current});
    // Firefox can report an authored 44px box as 43.999969px. Normalize
    // measurement precision only; an actual 43.99px box still fails >=44.
    return Math.round(current.rawHeight*1000)/1000;
  }).toBeGreaterThanOrEqual(44);
  expect(current.minHeight).toBe(44);
}

test('Tasks list uses the approved compact table, one-row filters and mobile cards',async({page},info)=>{
  await start(page);const prefix='Toolbar '+Date.now(),ids=[],touchMeasurements=new Map();
  await expect(page.locator('#tasks-modal')).toHaveAttribute('role','region');
  await expect(page.locator('#tasks-modal')).toHaveAttribute('aria-label','Zadania');
  await expect(page.locator('#tasks-list-view')).toHaveAttribute('role','region');
  await expect(page.locator('#tasks-list-view')).toHaveAttribute('aria-label','Zadania');
  await expect(page.locator('#tasks-list-view .sn-tasks-list-heading')).toHaveCount(0);
  await expect(page.locator('.v3-tasks-toolbar > #tasks-new-btn')).toBeVisible();
  const newButton=await page.locator('#tasks-new-btn').evaluate(node=>({width:node.clientWidth,scrollWidth:node.scrollWidth}));
  expect(newButton.width).toBeGreaterThan(90);expect(newButton.scrollWidth).toBeLessThanOrEqual(newButton.width+1);
  let unintendedCreates=0;
  const observeCreate=request=>{if(request.method()==='POST'&&/\/tasks$/.test(new URL(request.url()).pathname))unintendedCreates++;};
  page.on('request',observeCreate);
  await page.locator('#tasks-new-btn').click();
  await expect(page.locator('#tasks-new-view')).toBeVisible();
  await expect(page.locator('#tasks-new-title')).toBeEditable();
  await page.locator('#tasks-new-view .modal-close,#tasks-new-view .tasks-back-btn').click();
  await expect(page.locator('#tasks-new-view')).toBeHidden();
  expect(unintendedCreates).toBe(0);page.off('request',observeCreate);
  try{
    ids.push(await create(page,prefix+' — translation',{body:'Pierwszy rozdział <literal>',category:'translation',priority:'high',assigned_to:1,labels:['QA'],due_date:'2030-12-01',progress:61}));
    ids.push(await create(page,prefix+' — review',{body:'Sprawdzenie tłumaczenia',category:'proofreading',labels:['Review']}));
    const update=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id,'PATCH',{status:'in_progress',expected_revision:0,operation_id:scriptNekoApi.operationId()}),ids[0]);expect(update.success).toBe(true);
    await page.locator('#tasks-search').fill(prefix);
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(2);
    await expect(page.locator('#tasks-list-body literal')).toHaveCount(0);
    await expect(page.locator('#tasks-priority-filter')).toBeHidden();
    const primary=await page.locator('#tasks-search,#tasks-new-btn,#tasks-sort').evaluateAll(nodes=>nodes.map(node=>{const box=node.getBoundingClientRect();return box.y+box.height/2;}));
    expect(Math.max(...primary)-Math.min(...primary)).toBeLessThanOrEqual(2);
    const filters=await page.locator('#tasks-status-filter,#tasks-category-filter,#tasks-assignee-filter,#tasks-more-filters summary').evaluateAll(nodes=>nodes.map(node=>node.getBoundingClientRect().top));
    expect(Math.max(...filters)-Math.min(...filters)).toBeLessThanOrEqual(2);
    await expect(page.locator('.sn-task-list-tools #tasks-refresh-btn')).toBeVisible();
    await expect(page.locator('.v3-tasks-toolbar #tasks-view-list')).toBeVisible();
    const toolbarButton=await page.locator('#tasks-new-btn').boundingBox(),search=await page.locator('#tasks-search').boundingBox();
    expect(toolbarButton.height).toBeGreaterThanOrEqual(38);expect(toolbarButton.height).toBeLessThanOrEqual(44);expect(toolbarButton.height).toBeLessThanOrEqual(search.height);
    expect(Math.abs(toolbarButton.y+toolbarButton.height/2-search.y-search.height/2)).toBeLessThanOrEqual(2);
    expect(toolbarButton.x).toBeGreaterThanOrEqual(search.x+search.width);
    expect(await page.locator('.v3-tasks-toolbar').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
    await expect(page.locator('#tasks-list-body .task-table-header')).toBeVisible();
    for(const row of await page.locator('#tasks-list-body .task-card').all()){
      await expect(row.locator('.v3-task-cell')).toHaveCount(6);
      await expect(row.locator('.task-card-title .task-priority-badge')).toHaveCount(1);
      expect((await row.boundingBox()).height).toBeLessThanOrEqual(90);
    }
    await expect(page.locator('#tasks-known-labels option')).toHaveCount(2);
    for(const theme of ['light','dark']){
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
      await page.screenshot({path:info.outputPath('tasks-list-desktop-'+theme+'.png'),fullPage:true,animations:'disabled'});
    }
    await page.locator('#tasks-status-filter').selectOption('in_progress');
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(1);
    await page.locator('#tasks-category-filter').selectOption('translation');
    await page.locator('#tasks-assignee-filter').selectOption('me');
    const summary=page.locator('#tasks-more-filters summary');await summary.focus();await summary.press('Enter');
    await page.locator('#tasks-label-filter').fill('QA');await page.locator('#tasks-label-filter').press('Tab');
    await expect(page.locator('#tasks-priority-filter')).toBeVisible();
    await page.locator('#tasks-priority-filter').selectOption('high');
    await page.locator('#tasks-due-filter').selectOption('scheduled');
    await page.locator('#tasks-due-filter').press('Escape');
    await expect(summary).toBeFocused();await expect(page.locator('#tasks-priority-filter')).toBeHidden();
    await expect(page.locator('#tasks-list-body .task-card')).toHaveAttribute('aria-label',prefix+' — translation');
    await page.locator('#tasks-sort').selectOption('due');
    await page.locator('#tasks-view-board').click();await expect(page.locator('.tasks-board-column')).toHaveCount(1);
    await page.locator('#tasks-view-list').click();await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(1);
    for(const width of [390,320])for(const theme of ['light','dark']){
      await page.setViewportSize({width,height:844});
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
      expect(await page.locator('#tasks-list-view').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
      for(const id of ['tasks-search','tasks-new-btn','tasks-status-filter','tasks-category-filter','tasks-assignee-filter','tasks-sort'])await mobileTouchHeight(page,id,width,theme,touchMeasurements);
      const mobileButton=await page.locator('#tasks-new-btn').boundingBox(),mobileSearch=await page.locator('#tasks-search').boundingBox();
      expect(Math.abs(mobileButton.y-mobileSearch.y)).toBeLessThanOrEqual(2);expect(mobileButton.x).toBeGreaterThan(mobileSearch.x);
      await summary.click();await expect(page.locator('#tasks-priority-filter')).toBeVisible();
      await mobileTouchHeight(page,'tasks-label-filter',width,theme,touchMeasurements);
      expect(await page.locator('.v3-task-extra-filters').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
      await summary.press('Escape');
      await page.screenshot({path:info.outputPath('tasks-list-mobile-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
    }
    const latest=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),ids[0]);expect(latest.task.revision).toBe(1);expect(latest.task.progress).toBe(61);
  }finally{
    await info.attach('mobile-touch-targets',{body:Buffer.from(JSON.stringify([...touchMeasurements.values()],null,2)),contentType:'application/json'});
    await cleanup(page,ids);
  }
});
test('Tasks presentation groups real metadata in the hero and discussion beside details and context',async({page},info)=>{
  await start(page);const title='Rozdział 1 — tłumaczenie '+Date.now(),ids=[];
  const entry=await page.evaluate(()=>scriptNekoTestHTTP.current());expect(entry?.document_id).toBeTruthy();
  try{
    const id=await create(page,title,{body:'Przetłumaczyć dialogi z pierwszego rozdziału. <literal>',category:'translation',priority:'high',assigned_to:1,labels:['dialogi','rozdział-1'],due_date:'2030-12-01',progress:61,document_id:entry.document_id,entry_id:entry.id,checklist:[{id:await page.evaluate(()=>scriptNekoApi.operationId()),text:'Sprawdzić przekład',done:false}]});ids.push(id);
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    await expect(page.locator('#tasks-detail-hero-badges')).toContainText('Wysoki');
    await expect(page.locator('#tasks-detail-hero-labels')).toContainText('rozdział-1');
    await expect(page.locator('#tasks-detail-progress')).toContainText('61%');
    await expect(taskTab(page,'discussion')).toHaveAttribute('aria-selected','true');
    await expect(taskPanel(page,'history')).toBeHidden();
    await expect(page.locator('#tasks-detail-context-section')).toBeVisible();
    await expect(page.locator('#tasks-detail-context')).toContainText(entry.file_key);
    expect(await page.locator('.v3-task-post-heading #tasks-detail-context-section').count()).toBe(1);
    await page.locator('#tasks-comment-input').fill('Sprawdziłem dialogi. <literal>');
    await page.locator('#tasks-reply-media [data-post-files]').setInputFiles({name:'uwagi.txt',mimeType:'text/plain',buffer:Buffer.from('Real task attachment')});
    await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await expect(page.locator('#tasks-comments-list .comment-card')).toHaveCount(1);
    await expect(page.locator('#tasks-comments-list')).toContainText('Sprawdziłem dialogi. <literal>');
    await expect(page.locator('#tasks-detail-view literal')).toHaveCount(0);
    await expect(page.locator('#tasks-comments-list .sn-post-attachments')).toContainText('uwagi.txt');
    const discussion=await taskPanel(page,'discussion').boundingBox(),sidebar=await page.locator('.v3-task-checklist-card').boundingBox();
    expect(sidebar.x).toBeGreaterThan(discussion.x+discussion.width);
    const hero=await page.locator('.v3-task-hero').boundingBox(),panel=await page.locator('#tasks-modal').boundingBox();
    expect(Math.abs(hero.x-discussion.x)).toBeLessThanOrEqual(2);expect(hero.width).toBeGreaterThanOrEqual(discussion.width-2);
    expect(hero.x+hero.width).toBeLessThanOrEqual(panel.x+panel.width+2);
    for(const theme of ['light','dark']){
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
      await page.screenshot({path:info.outputPath('tasks-detail-desktop-'+theme+'.png'),fullPage:true,animations:'disabled'});
      await page.setViewportSize({width:390,height:844});
      expect(await page.locator('#tasks-detail-view').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
      await page.screenshot({path:info.outputPath('tasks-detail-mobile-'+theme+'.png'),fullPage:true,animations:'disabled'});
      await page.setViewportSize({width:1660,height:1000});
    }
    await page.locator('#tasks-detail-status').selectOption('in_progress');
    await expect(page.locator('#tasks-detail-hero-badges')).toContainText('W trakcie');
    const result=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),id);expect(result.task.status).toBe('in_progress');expect(result.task.body).toContain('<literal>');expect(result.task.progress).toBe(61);
  }finally{await cleanup(page,ids);}
});
