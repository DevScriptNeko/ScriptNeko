"use strict";

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const {projectTab}=require('./editor_ui_public.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page, {
  legacy = 0,
  open = true
} = {}) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.fallback() : r.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.request('/__fixture_tasks_list', {
    json: {}
  }));
  if (legacy) await page.evaluate(({
    folder,
    tasks,
    count
  }) => {
    for (const task of tasks.slice(0, count)) localStorage.setItem(`editor_task_seen_${folder}_${task.id}`, '1');
  }, {
    ...fixture,
    count: legacy
  });
  await page.goto(origin + `/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => I18N.setLang('en'));
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  const rows = fixture.tasks;
  if (open) {
    await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(20);
  }
  return rows;
}
const status = (page, value) => page.locator('#tasks-status-filter').selectOption(value);
const row=(page,title)=>page.locator('#tasks-list-body .task-card').filter({has:page.locator('.task-card-title strong',{hasText:title})});
async function snapshot(page,id){const result=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),id);expect(result.success).toBe(true);return result.task;}
async function emptyProject(page){
  await page.setViewportSize({width:1366,height:900});
  await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.fallback():r.abort());
  // Create the task fixture without starting and interrupting another editor's catalogue reads.
  const login=await page.request.get(origin+'/__fixture_login');
  expect(login.status()).toBe(200);
  const token=(await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const prepared=await page.request.post(origin+'/__fixture_batch',{headers:{'X-CSRF-Token':token},data:{}});
  expect(prepared.status()).toBe(200);
  const fixture=await prepared.json();
  await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.evaluate(()=>I18N.setLang('en'));await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
  await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());return fixture;
}
async function metrics(page,values){
  for(const [name,value] of Object.entries(values))await expect(page.locator('#tasks-list-view [data-metric="'+name+'"] strong')).toHaveText(String(value)+(name==='average_progress'?'%':''));
}
const collectionMetrics=rows=>({total:rows.length,todo:rows.filter(row=>row.status==='todo').length,in_progress:rows.filter(row=>row.status==='in_progress').length,resolved:rows.filter(row=>row.status==='resolved').length,average_progress:Math.round(rows.reduce((sum,row)=>sum+row.progress,0)/rows.length)});
async function noListOverflow(page){
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  for(const selector of ['#tasks-list-view','.tasks-toolbar','#tasks-list-body','#tasks-pagination'])expect(await page.locator(selector).evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
}
test('1205 tasks have global metrics, bounded selectable pages, keyboard details and a mobile layout', async ({
  page
}, info) => {
  const rows = await start(page);
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1205 of 1205 tasks');
  await expect(page.locator('.tasks-page-info')).toHaveText('1 / 61');
  await metrics(page,collectionMetrics(rows));
  await expect(page.locator('#tasks-list-body literal')).toHaveCount(0);
  await expect(page.locator('#tasks-list-body .task-card').first()).toHaveAttribute('aria-label', rows[0].title);
  for (const width of [1440,1366,1280,390,320]) for (const mode of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    await noListOverflow(page);
    // The same six meaningful columns remain readable when the table becomes cards.
    {
      const first = page.locator('#tasks-list-body .task-card').first();
      await expect(first).toHaveAttribute('role','group');await expect(first.locator('.sn-task-title-button')).toHaveCount(1);
      expect((await first.boundingBox()).height).toBeGreaterThanOrEqual(44);
      await expect(first.locator('.v3-task-cell')).toHaveCount(6);
      await expect(first.locator('.task-card-title .task-priority-badge')).toHaveCount(1);
      expect(await first.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    }
    if(width<400)for(const selector of ['#tasks-search','#tasks-new-btn','#tasks-status-filter','#tasks-category-filter','#tasks-assignee-filter','[data-task-page-size]','.sn-task-row-status','.sn-task-row-category']){
      // Firefox's Playwright boundingBox can report 43.999969px for a 44px DOMRect.
      const height = await page.locator(selector).first().evaluate(el => el.getBoundingClientRect().height);
      expect(height, selector).toBeGreaterThanOrEqual(44);
    }
    await page.screenshot({
      path: info.outputPath('tasks-' + mode + '-'+width+'.png'),
      animations: 'disabled'
    });
  }
  await page.setViewportSize({width:1366,height:900});
  await page.locator('[data-task-select-all]').check();
  await expect(page.locator('[data-task-select]:checked')).toHaveCount(20);
  await expect(page.locator('#tasks-detail-view')).toBeHidden();
  await page.locator('[data-task-mark-read]').click();
  await expect(page.locator('#tasks-list-body .task-new-badge')).toHaveCount(0);
  const readPage=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks?limit=20'));
  expect(readPage.tasks).toHaveLength(20);expect(readPage.tasks.every(task=>task.is_seen)).toBe(true);
  await page.locator('[data-task-select]').first().check();
  await page.locator('[data-task-page-size]').selectOption('50');
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(50);
  await expect(page.locator('.tasks-page-info')).toHaveText('1 / 25');
  await expect(page.locator('[data-task-select]:checked')).toHaveCount(0);
  await page.locator('[data-task-page-size]').selectOption('20');
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(20);
  await page.getByRole('button', {
    name: 'Last page',
    exact: true
  }).click();
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(5);
  await expect(page.locator('.tasks-page-info')).toHaveText('61 / 61');
  const last = page.locator('#tasks-list-body .task-card').last();
  await last.focus();
  await last.press('Enter');
  await expect(page.locator('#tasks-detail-title')).toHaveText(rows.at(-1).title);
  await page.evaluate(() => ScriptNekoEditor.actions.closeTaskDetail());
  await status(page, 'unread');
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1184 of 1205 tasks');
  await expect(page.locator('.tasks-page-info')).toHaveText('1 / 60');
  await metrics(page,collectionMetrics(rows));
  await page.evaluate(() => {
    ScriptNekoEditor.actions.closeTasks();
    return ScriptNekoEditor.actions.openTasks();
  });
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1184 of 1205 tasks');
  await status(page, 'all');
  await page.evaluate(() => ScriptNekoEditor.actions.goToTasksPage(-5));
  await expect(page.locator('.tasks-page-info')).toHaveText('1 / 61');
  await page.evaluate(() => ScriptNekoEditor.actions.goToTasksPage(10000));
  await expect(page.locator('.tasks-page-info')).toHaveText('61 / 61');
  await page.getByRole('button', {
    name: 'First page',
    exact: true
  }).click();
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(20);
  const first = page.locator('#tasks-list-body .task-card').first();
  await first.focus();
  await first.press(' ');
  await expect(page.locator('#tasks-detail-title')).toHaveText(rows[0].title);
});
test('unowned browser markers never mutate server read state or block the task list', async ({
  page
}) => {
  const writes = [];
  await page.route('**/tasks/read-state', route => {
    writes.push(route.request().postDataJSON());
    return route.continue();
  });
  const rows = await start(page, {
    legacy: 501
  });
  await status(page, 'unread');
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1205 of 1205 tasks');
  expect(writes).toEqual([]);
  const old = await page.evaluate(() => Object.entries(localStorage).filter(([key]) => key.startsWith('editor_task_seen_')));
  expect(old).toHaveLength(501);
  await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), rows[0].id);
  await expect(page.locator('#tasks-detail-title')).toHaveText(rows[0].title);
  await page.evaluate(() => ScriptNekoEditor.actions.closeTaskDetail());
  await status(page, 'unread');
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1204 of 1205 tasks');
  expect(writes).toEqual([{
    task_ids: [rows[0].id]
  }]);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
  await status(page, 'unread');
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1204 of 1205 tasks');
  expect(await page.evaluate(() => Object.entries(localStorage).filter(([key]) => key.startsWith('editor_task_seen_')))).toEqual(old);
  expect(writes).toHaveLength(1);
});
test('lost read acknowledgement can be retried without changing task revision and every list response is bounded', async ({
  page
}) => {
  const pages = [];
  await page.route(/\/api\/v1\/projects\/[^/]+\/tasks(?:\?.*)?$/, async route => {
    // The dialogue's compact linked-task list has its own five-item bound.
    // This scenario observes the global task list's twenty-item pages only.
    if(new URL(route.request().url()).searchParams.has('entry_id'))return route.fallback();
    const response = await route.fetch();
    pages.push(await response.json());
    await route.fulfill({
      response
    });
  });
  const rows = await start(page),
    identity = rows[0].id;
  const before = await page.evaluate(async id => (await scriptNekoTestHTTP.request('/tasks/' + id)).task, identity);
  await page.route('**/tasks/read-state', async route => {
    const response = await route.fetch();
    expect(response.ok()).toBe(true);
    await route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Read acknowledgement lost'
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), identity);
  await expect(page.locator('#tasks-detail-title')).toHaveText(rows[0].title);
  await page.evaluate(() => ScriptNekoEditor.actions.closeTaskDetail());
  await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), identity);
  const after = await page.evaluate(async id => (await scriptNekoTestHTTP.request('/tasks/' + id)).task, identity);
  expect(after).toEqual(before);
  await page.evaluate(() => ScriptNekoEditor.actions.closeTaskDetail());
  await status(page, 'unread');
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1204 of 1205 tasks');
  expect(pages.length).toBeGreaterThan(2);
  for (const result of pages) {
    expect(result.tasks.length).toBeLessThanOrEqual(20);
    expect(result.limit).toBe(20);
    for (const task of result.tasks) {
      expect(task).not.toHaveProperty('body');
      expect(task).not.toHaveProperty('project_folder');
    }
  }
});

test('inline status and category save real revisions without opening details or stealing newer focus',async({page})=>{
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await emptyProject(page);
  const saved=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title:'Inline task controls',category:'typo',priority:'high',labels:['QA, UI'],progress:30,
    operation_id:scriptNekoApi.operationId()
  }));expect(saved.success).toBe(true);const id=saved.task_id;
  await page.locator('#tasks-refresh-btn').click();
  const taskRow=row(page,'Inline task controls'),state=taskRow.locator('.sn-task-row-status'),category=taskRow.locator('.sn-task-row-category');
  await expect(taskRow.locator('.v3-task-cell')).toHaveCount(6);
  await expect(taskRow.locator('.task-card-title')).toContainText('High');await expect(taskRow.locator('.task-card-title')).toContainText('QA, UI');
  await state.focus();await state.selectOption('in_progress');
  await expect(state).toHaveValue('in_progress');
  await expect.poll(async()=>{const task=await snapshot(page,id);return {status:task.status,revision:task.revision};}).toEqual({status:'in_progress',revision:1});
  await expect(state).toBeEnabled();await expect(state).toBeFocused();
  await expect(page.locator('#tasks-list-view')).toBeVisible();await expect(page.locator('#tasks-detail-view')).toBeHidden();
  await category.focus();await category.selectOption('code');
  await expect(category).toHaveValue('code');
  await expect.poll(async()=>{const task=await snapshot(page,id);return {category:task.category,revision:task.revision};}).toEqual({category:'code',revision:2});
  await expect(category).toBeEnabled();await expect(category).toBeFocused();
  await expect(page.locator('#tasks-detail-view')).toBeHidden();
  await metrics(page,{total:1,todo:0,in_progress:1,resolved:0,average_progress:30});
  await category.press('Enter');await category.press('Escape');await expect(page.locator('#tasks-detail-view')).toBeHidden();
  let release,received;
  const held=new Promise(resolve=>release=resolve),accepted=new Promise(resolve=>received=resolve);
  await page.route(new RegExp('/tasks/'+id+'$'),async route=>{
    if(route.request().method()!=='PATCH')return route.fallback();
    const response=await route.fetch();received();await held;return route.fulfill({response});
  },{times:1});
  try{
    await state.selectOption('resolved');await accepted;
    const search=page.locator('#tasks-search');await search.fill('No matching title');
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(0);await expect(search).toBeFocused();
    release();
    await expect.poll(async()=>{const task=await snapshot(page,id);return {status:task.status,revision:task.revision};}).toEqual({status:'resolved',revision:3});
    await expect(search).toHaveValue('No matching title');await expect(search).toBeFocused();
    await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(0);await expect(page.locator('#tasks-detail-view')).toBeHidden();
    await metrics(page,{total:1,todo:0,in_progress:0,resolved:1,average_progress:100});
    await search.fill('Inline task controls');await expect(taskRow).toBeVisible();
    await page.unroute(new RegExp('/tasks/'+id+'$'));
    const commands=[];let lose=true;
    await page.route(new RegExp('/tasks/'+id+'$'),async route=>{
      if(route.request().method()!=='PATCH')return route.fallback();commands.push(route.request().postDataJSON());
      if(lose){lose=false;await route.fetch();return route.abort('failed');}return route.continue();
    });
    await category.selectOption('story');
    const retry=taskRow.locator('[data-task-retry]');await expect(retry).toBeVisible();
    await expect(category).toBeDisabled();await expect(state).toBeDisabled();
    await retry.click();await expect(retry).toHaveCount(0);await expect(category).toHaveValue('story');
    expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);expect(commands[0].expected_revision).toBe(3);
    expect(await snapshot(page,id)).toMatchObject({category:'story',revision:4});
    await page.unroute(new RegExp('/tasks/'+id+'$'));
    const external=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id,'PATCH',{status:'in_progress',expected_revision:4,operation_id:scriptNekoApi.operationId()}),id);
    expect(external.success).toBe(true);
    const conflict=page.waitForResponse(response=>response.url().endsWith('/tasks/'+id)&&response.request().method()==='PATCH'&&response.status()===409);
    await category.selectOption('ingame');expect((await (await conflict).json()).code).toBe('conflict');
    await expect(category).toHaveValue('story');await expect(state).toHaveValue('in_progress');await expect(retry).toHaveCount(0);
    await category.focus();await category.press('Tab');await expect(page.locator('#tasks-detail-view')).toBeHidden();
    await taskRow.focus();await taskRow.press('Enter');
    await expect(page.locator('#tasks-detail-title')).toHaveText('Inline task controls');
    const task=await snapshot(page,id);expect(task).toMatchObject({status:'in_progress',category:'story',priority:'high',progress:100,labels:['QA, UI'],revision:5});
    expect(errors).toEqual([]);
  }finally{release();await page.unroute(new RegExp('/tasks/'+id+'$'));}
});

test('new task form returns full metadata to the six-column list and row menu opens or edits it',async({page},info)=>{
  const errors=[];page.on('pageerror',error=>errors.push(error.message));await emptyProject(page);
  await metrics(page,{total:0,todo:0,in_progress:0,resolved:0,average_progress:0});
  await page.locator('#tasks-new-btn').click();
  await page.locator('#tasks-new-title').fill('Review the first chapter');await page.locator('#tasks-new-body').fill('Keep <literal> markup in the post');
  await page.locator('#tasks-new-category').selectOption('translation');await page.locator('#tasks-new-priority').selectOption('urgent');
  await page.locator('#tasks-new-due').fill('2030-12-01');await page.locator('#tasks-new-assignee').selectOption('everyone');
  await page.locator('#tasks-new-labels').fill('Chapter, one');await page.locator('#tasks-new-add-label').click();
  await page.locator('#tasks-new-progress').fill('40');await page.locator('#tasks-new-view .tasks-form-actions .btn-editor-primary').click();
  await expect(page.locator('#tasks-detail-title')).toHaveText('Review the first chapter');
  const id=Number(new URL(page.url()).hash.match(/task=(\d+)/)?.[1]);expect(id).toBeGreaterThan(0);
  await page.locator('#tasks-detail-view .tasks-back-btn').click();
  const taskRow=row(page,'Review the first chapter');await expect(taskRow).toBeVisible();
  await expect(taskRow).toHaveAttribute('role','group');await expect(taskRow.locator('.sn-task-title-button')).toHaveCount(1);
  await expect(taskRow.locator('.v3-task-cell')).toHaveCount(6);
  await expect(taskRow.locator('.task-card-title')).toContainText('Urgent');await expect(taskRow.locator('.task-card-title')).toContainText('Chapter, one');
  await expect(taskRow.locator('.sn-task-row-category')).toHaveValue('translation');
  await expect(taskRow.locator('.sn-task-list-assignee')).toContainText('For everyone');
  await expect(taskRow.locator('.sn-task-list-due time')).toHaveAttribute('datetime','2030-12-01');
  await expect(taskRow.locator('.task-progress progress')).toHaveAttribute('value','40');
  await metrics(page,{total:1,todo:1,in_progress:0,resolved:0,average_progress:40});
  expect(await snapshot(page,id)).toMatchObject({title:'Review the first chapter',body:'Keep <literal> markup in the post',category:'translation',priority:'urgent',due_date:'2030-12-01',progress:40,labels:['Chapter, one']});
  for(const width of [1366,320])for(const theme of ['light','dark']){
    await page.setViewportSize({width,height:844});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    await noListOverflow(page);await expect(taskRow).toBeVisible();await page.screenshot({path:info.outputPath('new-task-list-'+width+'-'+theme+'.png'),animations:'disabled'});
    const trigger=taskRow.locator('[data-task-actions]');await trigger.scrollIntoViewIfNeeded();await trigger.click();
    const actions=taskRow.locator('.sn-task-row-menu');await expect(actions).toBeVisible();
    const bounds=await actions.boundingBox();expect(bounds.x).toBeGreaterThanOrEqual(0);expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1);
    await actions.getByRole('button',{name:'Open task',exact:true}).press('Escape');
    await expect(actions).toBeHidden();await expect(trigger).toBeFocused();
  }
  await page.setViewportSize({width:1366,height:900});
  const actions=taskRow.locator('[data-task-actions]');await actions.click();
  const menu=page.locator('[popover]:popover-open');await expect(menu).toBeVisible();
  await menu.getByRole('button',{name:'Open task',exact:true}).click();await expect(page.locator('#tasks-detail-title')).toHaveText('Review the first chapter');
  await page.locator('#tasks-detail-view .tasks-back-btn').click();await actions.click();
  await page.locator('[popover]:popover-open').getByRole('button',{name:'Edit task',exact:true}).click();
  await expect(page.locator('#tasks-edit-title')).toHaveValue('Review the first chapter');
  await page.locator('#tasks-edit-title').fill('Reviewed chapter');await page.locator('#tasks-edit-save').click();
  await expect(page.locator('#tasks-detail-title')).toHaveText('Reviewed chapter');expect((await snapshot(page,id)).revision).toBe(1);
  const detailReads=[];
  page.on('request',request=>{if(request.method()==='GET'&&request.url().endsWith('/tasks/'+id)&&!request.headers()['x-scriptneko-test-observation'])detailReads.push(request.url());});
  for(const key of ['Enter',' ']){
    await page.locator('#tasks-detail-view .tasks-back-btn').click();const count=detailReads.length;
    const edited=row(page,'Reviewed chapter');await edited.focus();await edited.press(key);
    await expect(page.locator('#tasks-detail-title')).toHaveText('Reviewed chapter');
    expect(detailReads.length-count,'one keyboard activation performs one detail read').toBe(1);
  }
  let release,received;
  const held=new Promise(resolve=>release=resolve),accepted=new Promise(resolve=>received=resolve);
  await page.locator('#tasks-detail-view .tasks-back-btn').click();
  await page.route(new RegExp('/tasks/'+id+'$'),async route=>{
    if(route.request().method()!=='GET')return route.fallback();const response=await route.fetch();received();await held;return route.fulfill({response});
  },{times:1});
  try{
    const edited=row(page,'Reviewed chapter');await edited.locator('[data-task-actions]').click();
    await edited.locator('.sn-task-row-menu').getByRole('button',{name:'Edit task',exact:true}).click();await accepted;
    await projectTab(page,'tasks');await expect(page.locator('#tasks-list-view')).toBeVisible();
    await edited.locator('.sn-task-title-button').click();await expect(page.locator('#tasks-detail-title')).toHaveText('Reviewed chapter');
    await expect(page.locator('#tasks-edit-view')).toBeHidden();
    const settled=page.waitForResponse(response=>response.request().method()==='GET'&&response.url().endsWith('/tasks/'+id));
    release();await (await settled).finished();await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await expect(page.locator('#tasks-detail-title')).toHaveText('Reviewed chapter');await expect(page.locator('#tasks-edit-view')).toBeHidden();
  }finally{release();await page.unroute(new RegExp('/tasks/'+id+'$'));}
  expect(errors).toEqual([]);
});
test('combined filters search the whole collection and refresh preserves them while clamping the page', async ({
  page
}) => {
  const rows = await start(page);
  await page.locator('[data-task-page-size]').selectOption('10');
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(10);
  await status(page, 'resolved');
  await page.locator('#tasks-category-filter').selectOption('code');
  await page.locator('#tasks-search').fill('BODYGROUP 2');
  const filtered = rows.filter(row => row.status === 'resolved' && row.category === 'code' && row.body === 'BodyGroup 2');
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText(`${filtered.length} of 1205 tasks`);
  await metrics(page,collectionMetrics(rows));
  expect(await page.locator('#tasks-list-body .task-card').evaluateAll(elements => elements.map(el => el.getAttribute('aria-label')))).toEqual(filtered.slice(0, 10).map(row => row.title));
  await page.getByRole('button', {
    name: 'Last page',
    exact: true
  }).click();
  // A real project mutation makes the last page disappear from this filter.
  expect(filtered.length).toBeGreaterThan(10);
  for (const row of filtered.slice(10)) {
    const changed = await page.evaluate(async id => {
      const {
        task
      } = await scriptNekoTestHTTP.request('/tasks/' + id);
      return scriptNekoTestHTTP.request('/tasks/' + id, 'PATCH', {
        category: 'story',
        expected_revision: task.revision,
        operation_id: scriptNekoApi.operationId()
      });
    }, row.id);
    expect(changed.success).toBe(true);
  }
  await page.locator('#tasks-refresh-btn').click();
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('10 of 1205 tasks');
  await expect(page.locator('#tasks-pagination button')).toHaveCount(0);
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(10);
  await expect(page.locator('#tasks-search')).toHaveValue('BODYGROUP 2');
  await expect(page.locator('#tasks-category-filter')).toHaveValue('code');
  await page.locator('#tasks-search').fill('not-a-task');
  await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('0 of 1205 tasks');
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(0);
  await status(page, 'all');
  await page.locator('#tasks-category-filter').selectOption('all');
  await page.locator('#tasks-search').fill('needle only body');
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(1);
  await expect(page.locator('#tasks-list-body .task-card')).toHaveAttribute('aria-label', 'Task 0000');
});
test('list errors offer retry and a late read cannot overwrite a newer filtered snapshot', async ({
  page
}) => {
  await start(page);
  let release, held;
  await page.route(/\/api\/v1\/projects\/[^/]+\/tasks(?:\?.*)?$/, r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic list unavailable'
    }
  }), {
    times: 1
  });
  await page.locator('#tasks-refresh-btn').click();
  await expect(page.locator('#tasks-list-body')).toHaveText('Synthetic list unavailable');
  await page.locator('#tasks-search').fill('Task 0000');
  await expect(page.locator('#tasks-list-body')).toHaveText('Synthetic list unavailable');
  await page.locator('#tasks-pagination button').click();
  await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(1);
  try {
    await page.route(/\/api\/v1\/projects\/[^/]+\/tasks(?:\?.*)?$/, async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.evaluate(() => {
      window.heldTasks = ScriptNekoEditor.actions.refreshTasks();
    });
    await expect.poll(() => held).toBe(true);
    await expect(page.locator('#tasks-refresh-btn')).toBeDisabled();
    await page.locator('#tasks-search').fill('Brand new task');
    await page.evaluate(async () => {
      await scriptNekoTestHTTP.request('/tasks', 'POST', {
        command_version: 2,
        title: 'Brand new task',
        operation_id: scriptNekoApi.operationId()
      });
      await ScriptNekoEditor.actions.refreshTasks();
    });
    await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1 of 1206 tasks');
    release();
    await page.evaluate(() => window.heldTasks);
    await expect(page.locator('#tasks-list-view .tasks-result-count')).toHaveText('1 of 1206 tasks');
    await expect(page.locator('#tasks-list-body .task-card')).toHaveAttribute('aria-label', 'Brand new task');
  } finally {
    release?.();
  }
});
