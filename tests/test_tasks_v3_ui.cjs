"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');

const {test, expect} = require('./editor_ui_transport.cjs');
const {projectTab} = require('./editor_ui_public.cjs');
const {selectTaskTab}=require('./task_detail_tabs_ui_helpers.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20236';

async function start(page,user=1) {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login?user='+user);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => I18N.setLang('pl'));
  await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
}

test('V3 real task form, full metadata, checklist, replies, activity and attachment lifecycle', async ({page}, info) => {
  await page.setViewportSize({width:390,height:844});
  await start(page);
  const title = 'V3 full task ' + Date.now();
  let identity;
  try {
    await page.locator('#tasks-new-btn').click();
    await page.locator('#tasks-new-title').fill(title);
    await page.locator('#tasks-new-body').fill('Opis <literal>');
    await page.locator('#tasks-new-media [data-post-files]').setInputFiles({name:'V3-notes.txt',mimeType:'text/plain',buffer:Buffer.from('Task owned attachment')});
    await page.locator('#tasks-new-category').selectOption('translation');
    await page.locator('#tasks-new-priority').selectOption('urgent');
    await page.locator('#tasks-new-due').fill('2030-12-01');
    await page.locator('#tasks-new-labels').fill('QA');await page.locator('#tasks-new-add-label').click();
    await page.locator('#tasks-new-labels').fill('Rozdział 1');await page.locator('#tasks-new-add-label').click();
    await page.locator('#tasks-new-progress').fill('25');
    await page.locator('#tasks-new-checklist').fill('Przeczytaj źródło');await page.locator('#tasks-new-add-checklist').click();
    await page.locator('#tasks-new-checklist').fill('Sprawdź tłumaczenie');await page.locator('#tasks-new-add-checklist').click();
    await page.locator('#tasks-new-view .btn-editor-primary').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    identity = Number(new URL(page.url()).hash.match(/task=(\d+)/)?.[1]);
    expect(identity).toBeGreaterThan(0);
    await expect(page.locator('#tasks-detail-properties')).toContainText('Pilny');
    await expect(page.locator('#tasks-detail-progress')).toContainText('25%');
    await page.locator('#tasks-detail-checklist input').first().check();
    await expect(page.locator('#tasks-detail-checklist input').first()).toBeChecked();
    await page.locator('#tasks-detail-edit-btn').click();
    await page.locator('#tasks-edit-title').fill(title + ' edited');
    await page.locator('#tasks-edit-progress').fill('60');
    await page.locator('#tasks-edit-priority').selectOption('high');
    await page.locator('#tasks-edit-save').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText(title + ' edited');
    await expect(page.locator('#tasks-detail-progress')).toContainText('60%');
    await page.locator('#tasks-comment-input').fill('Odpowiedź <literal>');
    await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await expect(page.locator('#tasks-comments-list')).toContainText('Odpowiedź <literal>');
    await selectTaskTab(page,'attachments');
    await expect(page.locator('#tasks-root-attachments')).toContainText('V3-notes.txt');
    const downloadPromise = page.waitForEvent('download');
    await page.locator('#tasks-root-attachments .sn-post-filename').click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toBe('V3-notes.txt');
    await selectTaskTab(page,'history');
    await expect(page.locator('#tasks-activity-list tr').first()).toBeVisible();
    await selectTaskTab(page,'attachments');
    await handleDialogs(page, dialog => dialog.accept(), {once:true});
    await page.locator('#tasks-root-attachments [data-delete-attachment]').click();
    await expect(page.locator('#tasks-root-attachments')).toBeHidden();
    for(const theme of ['light','dark']) {
      await page.evaluate(theme => document.documentElement.setAttribute('data-theme',theme),theme);
      expect(await page.locator('#tasks-detail-view').evaluate(node => node.scrollWidth <= node.clientWidth + 1)).toBe(true);
      await page.screenshot({path:info.outputPath('v3-task-detail-'+theme+'.png'),animations:'disabled',fullPage:true});
    }
  } finally {
    if(identity) await page.evaluate(async identity => {
      const result = await scriptNekoTestHTTP.request('/tasks/'+identity);
      if(result.task) await scriptNekoTestHTTP.request('/tasks/'+identity,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});
    },identity);
  }
});

test('V3 a superseding detail read keeps the metadata CAS barrier until its own snapshot settles',async({page})=>{
  await start(page);
  await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
  const saved=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title:'V3 metadata read barrier '+Date.now(),
    checklist:[{id:scriptNekoApi.operationId(),text:'Review the translation',done:false}],
    operation_id:scriptNekoApi.operationId()
  }));
  expect(saved.success).toBe(true);const id=saved.task_id;
  let releaseOlder,releaseNewer,olderHeld=false,newerHeld=false,reads=0;
  try{
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
    await page.route(new RegExp('/tasks/'+id+'$'),async route=>{
      if(route.request().method()!=='GET')return route.continue();
      const sequence=++reads,response=await route.fetch();
      if(sequence===1){olderHeld=true;await new Promise(resolve=>releaseOlder=resolve);}
      if(sequence===2){newerHeld=true;await new Promise(resolve=>releaseNewer=resolve);}
      await route.fulfill({response});
    });
    await page.locator('#tasks-detail-checklist input').check();
    await expect.poll(()=>olderHeld).toBe(true);
    await page.evaluate(id=>{window.newerTaskRead=ScriptNekoEditor.actions.openTask(id);},id);
    await expect.poll(()=>newerHeld).toBe(true);
    releaseOlder();
    // Confirm the real committed checklist while the newer UI read is held.
    const committed=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),id);
    expect(committed.task.revision).toBe(1);expect(committed.task.checklist[0].done).toBe(true);
    await expect(page.locator('#tasks-detail-edit-btn')).toBeDisabled();
    await expect(page.locator('#tasks-detail-checklist input')).toBeDisabled();
    releaseNewer();await page.evaluate(()=>window.newerTaskRead);
    await page.locator('#tasks-detail-edit-btn').click();
    await page.locator('#tasks-edit-title').fill('V3 metadata edited after the current read');
    await page.locator('#tasks-edit-save').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('V3 metadata edited after the current read');
    const final=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),id);
    expect(final.task.revision).toBe(2);expect(final.task.checklist[0].done).toBe(true);
  }finally{
    releaseOlder?.();releaseNewer?.();await page.unroute(new RegExp('/tasks/'+id+'$'));
    await page.evaluate(async id=>{const latest=await scriptNekoTestHTTP.request('/tasks/'+id);if(latest.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:latest.task.revision,operation_id:scriptNekoApi.operationId()});},id);
  }
});

test('V3 board independently paginates and project tab switching keeps task form intent', async ({page}) => {
  await start(page);
  const prefix = 'V3 board ' + Date.now(), ids = [];
  try {
    for(let index=0;index<13;index++) {
      const result = await page.evaluate(({title}) => scriptNekoTestHTTP.request('/tasks','POST',{
        command_version:2,title,priority:'high',labels:['Board'],operation_id:scriptNekoApi.operationId()
      }),{title:prefix+' '+index});
      expect(result.success).toBe(true);ids.push(result.task_id);
    }
    await page.locator('#tasks-search').fill(prefix);
    await page.locator('#tasks-more-filters summary').click();
    await page.locator('#tasks-priority-filter').selectOption('high');
    await page.locator('#tasks-priority-filter').press('Escape');
    await expect(page.locator('#tasks-priority-filter')).toBeHidden();
    await page.locator('#tasks-view-board').click();
    await expect(page.locator('.tasks-board-column')).toHaveCount(3);
    const column = page.locator('.tasks-board-column').first();
    await expect(column.locator('.task-card')).toHaveCount(10);
    await column.getByRole('button',{name:/Następna strona/}).click();
    await expect(column.locator('.task-card')).toHaveCount(3);
    await page.locator('#tasks-new-btn').click();
    await page.locator('#tasks-new-title').fill('Unsaved V3 form');
    await page.locator('#tasks-new-labels').fill('Keep this');
    await page.evaluate(() => document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'editor'}})));
    await page.evaluate(() => document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'tasks'}})));
    await expect(page.locator('#tasks-new-title')).toHaveValue('Unsaved V3 form');
    await expect(page.locator('#tasks-new-labels')).toHaveValue('Keep this');
  } finally {
    await page.evaluate(async ids => {for(const id of ids){const result=await scriptNekoTestHTTP.request('/tasks/'+id);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});}},ids);
  }
});

test('V3 attachment lost acknowledgement replays and metadata conflict preserves the draft', async ({page}) => {
  await start(page);
  // Hold the edit base deliberately stale; realtime read barriers have their own scenario.
  await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
  const saved = await page.evaluate(() => scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title:'V3 uncertain task '+Date.now(),operation_id:scriptNekoApi.operationId()
  }));
  expect(saved.success).toBe(true);
  const identity=saved.task_id;
  try {
    await page.evaluate(identity => ScriptNekoEditor.actions.openTask(identity),identity);
    await expect(page.locator('#tasks-detail-title')).toContainText('V3 uncertain task');
    await page.locator('#tasks-comment-input').fill('Immutable reply draft');
    await page.locator('#tasks-reply-media [data-post-files]').setInputFiles({name:'Uncertain.txt',mimeType:'text/plain',buffer:Buffer.from('Exact immutable upload')});
    const operations=[];let lose=true;
    await page.route(new RegExp('/tasks/'+identity+'/comments$'),async route=>{
      if(route.request().method()!=='POST')return route.continue();
      operations.push(JSON.parse(route.request().postDataBuffer().toString('utf8').match(/name="command"\r\n\r\n([^\r]+)/)[1]).operation_id);
      if(lose){lose=false;await route.fetch();return route.abort();}return route.continue();
    });
    const send=page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]');
    await send.click();await expect(send).toBeEnabled();
    await expect(page.locator('#tasks-comment-input')).toHaveValue('Immutable reply draft');
    await expect(page.locator('#tasks-reply-media .sn-post-pending')).toHaveCount(1);
    await send.click();await expect(page.locator('#tasks-comments-list')).toContainText('Uncertain.txt');
    await expect(page.locator('#tasks-reply-media .sn-post-pending')).toHaveCount(0);
    expect(operations).toHaveLength(2);expect(operations[0]).toBeTruthy();expect(operations[1]).toBe(operations[0]);
    const files=await page.evaluate(identity=>scriptNekoTestHTTP.request('/tasks/'+identity+'/attachments'),identity);
    expect(files.attachments).toHaveLength(1);
    await page.locator('#tasks-detail-edit-btn').click();
    await page.locator('#tasks-edit-title').fill('Retained draft after conflict');
    const metadataCommands=[];
    await page.route(new RegExp('/tasks/'+identity+'$'),route=>{if(route.request().method()==='PATCH')metadataCommands.push(route.request().postDataJSON());return route.continue();});
    await page.evaluate(async identity=>{const latest=await scriptNekoTestHTTP.request('/tasks/'+identity);await scriptNekoTestHTTP.request('/tasks/'+identity,'PATCH',{
      status:'in_progress',expected_revision:latest.task.revision,operation_id:scriptNekoApi.operationId()
    });},identity);
    const conflictReceipt=page.waitForResponse(response=>response.url().endsWith('/tasks/'+identity)&&response.request().method()==='PATCH'&&response.status()===409);
    await page.locator('#tasks-edit-save').click();
    await expect(page.locator('#tasks-edit-message')).toContainText('Task changed');
    expect((await (await conflictReceipt).json()).code).toBe('conflict');
    expect(metadataCommands.map(command=>command.expected_revision)).toEqual([0,0]);
    await expect(page.locator('#tasks-edit-title')).toHaveValue('Retained draft after conflict');
    await expect(page.locator('#tasks-edit-reload')).toBeVisible();
  } finally {
    await page.evaluate(async identity=>{const result=await scriptNekoTestHTTP.request('/tasks/'+identity);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+identity,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});},identity);
  }
});

test('V3 own edit acknowledgement rebases CAS while preserving text typed during the save',async({page})=>{
  await start(page);
  const created=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title:'V3 overlapping draft '+Date.now(),operation_id:scriptNekoApi.operationId()
  }));
  expect(created.success).toBe(true);const identity=created.task_id,commands=[];
  let release,received;
  const held=new Promise(resolve=>{release=resolve;}),accepted=new Promise(resolve=>{received=resolve;});
  try {
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),identity);
    await expect(page.locator('#tasks-detail-title')).toContainText('V3 overlapping draft');
    await page.locator('#tasks-detail-edit-btn').click();
    await page.locator('#tasks-edit-title').fill('V3 first submitted edit');
    await page.route(new RegExp('/tasks/'+identity+'$'),async route=>{
      if(route.request().method()!=='PATCH')return route.continue();
      commands.push(route.request().postDataJSON());
      if(commands.length===1){const response=await route.fetch();received();await held;return route.fulfill({response});}
      return route.continue();
    });
    await page.locator('#tasks-edit-save').click();await accepted;
    await page.locator('#tasks-edit-title').fill('V3 newer draft saved next');
    await page.locator('#tasks-edit-body').fill('Text entered while an earlier save was pending');
    await page.locator('#tasks-edit-labels').fill('newer, literal');
    release();
    await expect(page.locator('#tasks-edit-message')).toContainText('Poprzednia wersja zapisana');
    await expect(page.locator('#tasks-edit-title')).toHaveValue('V3 newer draft saved next');
    await expect(page.locator('#tasks-edit-reload')).toBeHidden();
    await page.locator('#tasks-edit-save').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText('V3 newer draft saved next');
    expect(commands).toHaveLength(2);expect(commands[0].expected_revision).toBe(0);expect(commands[1].expected_revision).toBe(1);
    expect(commands[1].operation_id).not.toBe(commands[0].operation_id);
    const result=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),identity);
    expect(result.task.revision).toBe(2);expect(result.task.body).toBe('Text entered while an earlier save was pending');
    expect(result.task.labels).toEqual(['newer, literal']);
  } finally {
    release();await page.unroute(new RegExp('/tasks/'+identity+'$'));
    await page.evaluate(async id=>{const result=await scriptNekoTestHTTP.request('/tasks/'+id);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});},identity);
  }
});

test('V3 mismatched metadata receipt revision preserves an exact retry after commit',async({page})=>{
  await start(page);
  const created=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title:'V3 receipt revision '+Date.now(),operation_id:scriptNekoApi.operationId()
  }));
  expect(created.success).toBe(true);const identity=created.task_id,commands=[];
  try {
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),identity);
    await expect(page.locator('#tasks-detail-title')).toContainText('V3 receipt revision');
    await page.locator('#tasks-detail-edit-btn').click();await page.locator('#tasks-edit-title').fill('V3 revision receipt accepted on retry');
    await page.route(new RegExp('/tasks/'+identity+'$'),async route=>{
      if(route.request().method()!=='PATCH')return route.continue();commands.push(route.request().postDataJSON());
      if(commands.length===1){const response=await route.fetch(),json=await response.json();json.revision+=100;return route.fulfill({response,json});}
      return route.continue();
    });
    await page.locator('#tasks-edit-save').click();await expect(page.locator('#tasks-edit-message')).toContainText('Nieprawidłowe potwierdzenie');
    await expect(page.locator('#tasks-edit-title')).toHaveValue('V3 revision receipt accepted on retry');
    await page.locator('#tasks-edit-save').click();await expect(page.locator('#tasks-detail-title')).toHaveText('V3 revision receipt accepted on retry');
    expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);
    const result=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),identity);expect(result.task.revision).toBe(1);
  } finally {
    await page.unroute(new RegExp('/tasks/'+identity+'$'));
    await page.evaluate(async id=>{const result=await scriptNekoTestHTTP.request('/tasks/'+id);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});},identity);
  }
});

test('V3 structured task fields preserve literal commas, multiline text, IDs and completion',async({page})=>{
  await start(page);const first='1'.repeat(32),second='2'.repeat(32),multiline='Pierwszy wiersz\r\nDrugi wiersz';
  const created=await page.evaluate(({first,second,multiline})=>scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title:'V3 literal structured '+Date.now(),operation_id:scriptNekoApi.operationId(),labels:['QA, UI','Other'],
    checklist:[{id:first,text:multiline,done:true},{id:second,text:'Edit this item',done:false}]
  }),{first,second,multiline});expect(created.success).toBe(true);const identity=created.task_id;
  try {
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),identity);
    await expect(page.locator('#tasks-detail-title')).toContainText('V3 literal structured');await page.locator('#tasks-detail-edit-btn').click();
    await expect(page.locator('#tasks-edit-label-list input').first()).toHaveValue('QA, UI');
    await expect(page.locator('#tasks-edit-checklist-list textarea').first()).toHaveValue(multiline.replace(/\r\n/g,'\n'));
    await page.locator('#tasks-edit-priority').selectOption('high');await page.locator('#tasks-edit-save').click();
    await expect(page.locator('#tasks-detail-properties')).toContainText('Wysoki');
    let result=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),identity);
    expect(result.task.labels).toEqual(['QA, UI','Other']);expect(result.task.checklist).toEqual([{id:first,text:multiline,done:true},{id:second,text:'Edit this item',done:false}]);
    await page.locator('#tasks-detail-edit-btn').click();
    await page.locator('#tasks-edit-label-list input').nth(1).fill('Next, literal');
    await page.locator('#tasks-edit-checklist-list textarea').nth(1).fill('New second text\nSecond line');
    await page.locator('#tasks-edit-checklist-list [data-task-checklist-done]').nth(1).check();
    await page.locator('#tasks-edit-save').click();await expect(page.locator('#tasks-detail-checklist')).toContainText('New second text');
    result=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),identity);
    expect(result.task.labels).toEqual(['QA, UI','Next, literal']);
    expect(result.task.checklist).toEqual([{id:first,text:multiline,done:true},{id:second,text:'New second text\nSecond line',done:true}]);
  } finally {await page.evaluate(async id=>{const result=await scriptNekoTestHTTP.request('/tasks/'+id);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});},identity);}
});

for(const user of [1,2])test('V3 task identity survives refresh, query link, hash changes and browser history for account '+user,async({page})=>{
  await start(page);const saved=[];let originalRoles;
  try {
    if(user===2){
      const current=await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2/roles'));originalRoles=current.roles||[];
      const granted=await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2/roles','PUT',{roles:['translator']}));expect(granted.roles).toEqual(['translator']);
      await page.goto(origin+'/__fixture_login?user=2');await page.evaluate(()=>scriptNekoTestDOM.ready());await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());
    }
    for(let index=0;index<2;index++){const result=await page.evaluate(index=>scriptNekoTestHTTP.request('/tasks','POST',{
      command_version:2,title:'V3 identity '+index+' '+Date.now(),operation_id:scriptNekoApi.operationId()
    }),index);expect(result.success).toBe(true);saved.push(result.task_id);}
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),saved[0]);await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 0');
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 0');
    await expect(page).toHaveURL(new RegExp('#tab=tasks&task='+saved[0]+'$'));
    await page.locator('#tasks-comment-input').fill('Retained reply draft');
    await projectTab(page,'editor');
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'tasks'}})));
    await expect(page.locator('#tasks-comment-input')).toHaveValue('Retained reply draft');
    // The left menu explicitly returns to the list, including an active tab.
    await expect(page.locator('.v3-nav [data-v3-tab="tasks"]')).toHaveAttribute('href',/#tab=tasks$/);
    await projectTab(page,'tasks');
    await expect(page.locator('#tasks-list-view')).toBeVisible();await expect(page).toHaveURL(/#tab=tasks$/);
    await page.goBack();await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 0');
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),saved[1]);await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 1');
    await page.goBack();await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 0');
    await page.goForward();await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 1');
    await page.evaluate(()=>location.hash='tab=glossary');await expect(page.locator('#glossary-modal')).toBeVisible();
    await expect(page).toHaveURL(/#tab=glossary$/);
    await page.evaluate(id=>location.hash='tab=tasks&task='+id,saved[0]);await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 0');
    await page.evaluate(()=>location.hash='tab=tasks');await expect(page.locator('#tasks-list-view')).toBeVisible();
    await page.goBack();await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 0');
    await page.goto(origin+'/editor/Fixture/?task='+saved[1]);await page.evaluate(()=>scriptNekoTestDOM.ready());
    await expect(page.locator('#tasks-detail-title')).toContainText('V3 identity 1');await expect(page).toHaveURL(new RegExp('/editor/Fixture/#tab=tasks&task='+saved[1]+'$'));
  } finally {
    if(user===2){await page.goto(origin+'/__fixture_login?user=1');await page.evaluate(()=>scriptNekoTestDOM.ready());}
    for(const id of saved)await page.evaluate(async id=>{const result=await scriptNekoTestHTTP.request('/tasks/'+id);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});},id);
    if(originalRoles)await page.evaluate(roles=>scriptNekoTestHTTP.request('/members/2/roles','PUT',{roles}),originalRoles);
  }
});

test('V3 completed create settles after leaving Tasks without redirecting the active project tab',async({page})=>{
  await start(page);let identity,release,received;
  const held=new Promise(resolve=>{release=resolve;}),accepted=new Promise(resolve=>{received=resolve;});
  try {
    await page.locator('#tasks-new-btn').click();await page.locator('#tasks-new-title').fill('V3 hidden create '+Date.now());
    await page.route(/\/tasks$/,async route=>{
      if(route.request().method()!=='POST')return route.continue();const response=await route.fetch(),result=await response.json();identity=result.task_id;received();await held;return route.fulfill({response});
    });
    await page.locator('#tasks-new-view .btn-editor-primary').click();await accepted;
    // The creation dialog correctly prevents clicking the obscured sidebar.
    // Exercise the workspace owner's explicit route change while the command is pending.
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'glossary'}})));release();
    await expect(page.locator('#tasks-new-view .btn-editor-primary')).toBeEnabled();
    await expect(page.locator('#glossary-modal')).toBeVisible();await expect(page).toHaveURL(/#tab=glossary$/);
    expect(await page.evaluate(()=>document.body.dataset.v3Tab)).toBe('glossary');
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'tasks'}})));
    await expect(page.locator('#tasks-detail-title')).toContainText('V3 hidden create');
    await expect(page).toHaveURL(new RegExp('task='+identity+'$'));
    const result=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),identity);expect(result.task.revision).toBe(0);
  } finally {release();await page.unroute(/\/tasks$/);if(identity)await page.evaluate(async id=>{const result=await scriptNekoTestHTTP.request('/tasks/'+id);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});},identity);}
});

test('V3 explicit Tasks navigation invalidates an in-flight detail read and keeps the list URL',async({page})=>{
  await start(page);let identity,release,received;
  const held=new Promise(resolve=>{release=resolve;}),accepted=new Promise(resolve=>{received=resolve;});
  const created=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{
    command_version:2,title:'V3 delayed detail '+Date.now(),body:'Author post in a card',operation_id:scriptNekoApi.operationId()
  }));expect(created.success).toBe(true);identity=created.task_id;
  try {
    await page.route(new RegExp('/tasks/'+identity+'$'),async route=>{
      if(route.request().method()!=='GET')return route.continue();
      const response=await route.fetch();received();await held;return route.fulfill({response});
    });
    await page.evaluate(id=>{void ScriptNekoEditor.actions.openTask(id);},identity);await accepted;
    await projectTab(page,'tasks');await expect(page.locator('#tasks-list-view')).toBeVisible();
    await expect(page).toHaveURL(/#tab=tasks$/);release();
    await page.unroute(new RegExp('/tasks/'+identity+'$'));
    await expect(page.locator('#tasks-detail-view')).not.toBeVisible();
    await page.goBack();await expect(page.locator('#tasks-detail-title')).toContainText('V3 delayed detail');
    await expect(page.locator('.v3-task-hero-icon')).toHaveAttribute('aria-hidden','true');
    await expect(page.locator('#tasks-detail-body')).toHaveText('Author post in a card');
  } finally {
    release();await page.unroute(new RegExp('/tasks/'+identity+'$'));
    await page.evaluate(async id=>{const result=await scriptNekoTestHTTP.request('/tasks/'+id);if(result.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:result.task.revision,operation_id:scriptNekoApi.operationId()});},identity);
  }
});
