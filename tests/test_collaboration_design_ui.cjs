'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20314';

async function start(page){
  await page.context().route('**/*',r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.evaluate(()=>I18N.setLang('en'));
}
async function fit(page,locator){
  expect(await locator.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
}
async function capture(page,info,name,locator){
  for(const width of [1440,390,320])for(const theme of ['light','dark']){
    await page.setViewportSize({width,height:1000});
    await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    await locator.evaluate(node=>{node.scrollTop=0;});
    await fit(page,locator);
    await page.screenshot({path:info.outputPath(name+'-'+width+'-'+theme+'.png'),animations:'disabled',fullPage:true});
  }
  await page.setViewportSize({width:1440,height:1000});
}
async function accept(page){
  const button=page.locator('.sn-confirm-dialog .sn-dialog-actions button:last-child');
  await expect(button.first()).toBeVisible();await button.first().click();
}
async function removeTask(page,id){const r=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),id);if(r.task)await page.evaluate(({id,revision})=>scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:revision,operation_id:scriptNekoApi.operationId()}),{id,revision:r.task.revision});}

test('approved tasks preserve real form, board, detail, replies, history and attachments across widths/themes',async({page},info)=>{
  await start(page);const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await projectTab(page,'tasks');await page.locator('#tasks-new-btn').click();
  const title='Design acceptance '+Date.now();let id;
  try{
    await page.locator('#tasks-new-title').fill(title);
    await page.locator('#tasks-new-body').fill('Read source <literal> and revise dialogue.');
    await page.locator('#tasks-new-category').selectOption('proofreading');
    await page.locator('#tasks-new-priority').selectOption('high');
    await page.locator('#tasks-new-progress').fill('35');
    await page.locator('#tasks-new-media [data-post-files]').setInputFiles({name:'design-notes.txt',mimeType:'text/plain',buffer:Buffer.from('Task-owned file')});
    await page.locator('#tasks-new-labels').fill('chapter-1');await page.locator('#tasks-new-add-label').click();
    await page.locator('#tasks-new-checklist').fill('Compare source with target');await page.locator('#tasks-new-add-checklist').click();
    await capture(page,info,'task-new',page.locator('.sn-task-form-dialog').first());
    await page.locator('#tasks-new-view .tasks-form-actions .btn-editor-primary').click();
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    id=Number(new URL(page.url()).hash.match(/task=(\d+)/)?.[1]);expect(id).toBeGreaterThan(0);
    await page.locator('#tasks-comment-input').fill('Reply <img src=x onerror=alert(1)>');
    await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await expect(page.locator('#tasks-comments-list')).toContainText('Reply <img src=x onerror=alert(1)>');
    await expect(page.locator('#tasks-comments-list img')).toHaveCount(0);
    await expect(page.locator('#tasks-root-attachments')).toContainText('design-notes.txt');
    await capture(page,info,'task-detail',page.locator('#tasks-detail-view'));
    await page.locator('#tasks-root-attachments [data-delete-attachment]').click();
    await expect(page.locator('.sn-confirm-dialog')).toBeVisible();
    await page.locator('.sn-confirm-dialog .sn-dialog-actions button:first-child').click();
    await expect(page.locator('#tasks-root-attachments')).toContainText('design-notes.txt');
    await page.locator('#tasks-root-attachments [data-delete-attachment]').click();await accept(page);
    await expect(page.locator('#tasks-root-attachments')).toBeHidden();
    await page.locator('#tasks-detail-edit-btn').click();
    await page.locator('#tasks-edit-title').fill(title+' edited');
    await capture(page,info,'task-edit',page.locator('#tasks-edit-view .sn-task-form-dialog'));
    await page.locator('#tasks-edit-save').click();await expect(page.locator('#tasks-detail-title')).toHaveText(title+' edited');
    await page.locator('#tasks-detail-tab-history').click();
    await page.locator('#tasks-activity-list details').first().locator('summary').click();
    await expect(page.locator('#tasks-activity-list details[open]')).toContainText('Saved changes');
    await page.locator('#tasks-activity-list details[open] summary').click();
    await page.locator('[onclick="ScriptNekoEditor.actions.closeTaskDetail()"]').click();
    const savedRow=page.locator('#tasks-list-body .sn-task-list-row[data-task-id="'+id+'"]');
    await expect(savedRow).toHaveCount(1);
    await expect(savedRow.locator('.sn-task-title-button')).toHaveText(title+' edited');
    await capture(page,info,'tasks-list',page.locator('#tasks-list-view'));
    await page.locator('#tasks-view-board').click();await expect(page.locator('.tasks-board-column')).toHaveCount(3);
    await capture(page,info,'tasks-board',page.locator('#tasks-list-view'));
    expect(errors).toEqual([]);
  }finally{if(id)await removeTask(page,id);}
});

test('glossary transfers are compact real dialogs, preserving terms, notes, replace mode and export',async({page},info)=>{
  await start(page);const initial=await page.evaluate(()=>scriptNekoTestHTTP.request('/glossary'));
  const save=terms=>page.evaluate(async terms=>{const r=await scriptNekoTestHTTP.request('/glossary');return scriptNekoTestHTTP.request('/glossary','PUT',{revision:r.revision,terms});},terms);
  try{
    await save([]);await projectTab(page,'glossary');await expect(page.locator('#gls-empty-state')).toBeVisible();
    await capture(page,info,'glossary-empty',page.locator('#glossary-modal'));
    await page.locator('#gls-term').fill('Shrine');await page.locator('#gls-trans').fill('Świątynia');await page.locator('#gls-notes').fill('Place <literal>\nKeep context');
    await page.locator('#gls-submit-btn').click();await expect(page.locator('.gls-term')).toHaveText('Shrine');
    await capture(page,info,'glossary',page.locator('#glossary-modal'));
    await page.locator('[data-edit-id]').click();await expect(page.locator('#gls-notes')).toHaveValue('Place <literal>\nKeep context');
    await page.locator('#gls-cancel-edit-btn').click();
    await page.locator('#gls-open-import-btn').click();await expect(page.locator('#gls-import-mode')).toHaveValue('replace');
    await capture(page,info,'glossary-import',page.locator('#gls-import-dialog .modal-box'));
    await page.locator('#gls-import-mode').selectOption('append');
    await page.locator('#gls-import-file').setInputFiles({name:'acceptance-glossary.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({format:'scriptneko-glossary',version:1,terms:[{term:'Summer festival',translation:'Letni festiwal',notes:'Keep JSON context'}]}))});
    await accept(page);await expect(page.locator('.gls-term')).toHaveCount(2);
    await expect(page.locator('#glossary-list')).toContainText('Keep JSON context');
    await expect(page.locator('#glossary-list')).toContainText('Place <literal>');
    await expect(page.locator('#gls-import-dialog')).toBeHidden();
    await page.locator('#gls-open-export-btn').click();
    await capture(page,info,'glossary-export',page.locator('#gls-export-dialog .modal-box'));
    const downloading=page.waitForEvent('download');await page.locator('#gls-export-btn').click();const download=await downloading;
    expect(download.suggestedFilename()).toBe('glossary.json');await expect(page.locator('#gls-export-dialog')).toBeHidden();
  }finally{await save(initial.terms);}
});

test('chat drawer supports actual contacts, private messages and groups; notes keep local drafts',async({page},info)=>{
  await start(page);await page.evaluate(()=>scriptNekoApi.result('/__fixture_relay',{method:'POST',json:{}}));
  await page.goto(origin+'/editor/RelayFixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.evaluate(()=>ScriptNekoEditor.actions.openChat());
  await expect(page.locator('#chat-widget-backdrop')).toHaveCount(0);
  await expect(page.locator('#chat-users .chat-user')).not.toHaveCount(0);
  await capture(page,info,'chat-list',page.locator('#chat-widget'));
  await page.locator('#chat-users .chat-user[data-chat-kind="user"]').first().click();
  await expect(page.locator('.sn-chat-window[data-active="true"]')).toBeVisible();
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('A literal message <img> #54.660');await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).toContainText('A literal message <img>');
  await capture(page,info,'chat-thread',page.locator('.sn-chat-window[data-active="true"]'));
  await page.evaluate(()=>ScriptNekoEditor.actions.chatShowList());await page.locator('#chatw-newgroup-btn').click();
  const name='Acceptance group '+Date.now();await page.locator('#newgroup-name').fill(name);
  await capture(page,info,'chat-group-form',page.locator('#chat-widget'));
  await page.locator('[onclick="ScriptNekoEditor.actions.submitNewGroup()"]').click();
  await page.locator('#chat-users .chat-user').filter({hasText:name}).click();
  await page.locator('.sn-chat-window[data-active="true"] textarea').fill('Group literal <message>');await page.locator('.sn-chat-window[data-active="true"] .chatw-send').click();
  await expect(page.locator('.sn-chat-window[data-active="true"] .chat-messages')).toContainText('Group literal <message>');
  await capture(page,info,'chat-group',page.locator('.sn-chat-window[data-active="true"]'));
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();await expect(page.locator('#managegroup-name')).toHaveValue(name);
  await capture(page,info,'chat-manage-group',page.locator('#chat-widget'));
  await page.locator('#managegroup-name').fill(name+' edited');await page.locator('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]').click();
  await page.locator('#chat-users .chat-user').filter({hasText:name+' edited'}).click();
  await page.locator('.sn-chat-window[data-active="true"] [data-chat-action="manage"]').click();await page.locator('#managegroup-delete-btn').click();await accept(page);
  await expect(page.locator('#chat-users')).not.toContainText(name);
  await page.evaluate(()=>ScriptNekoEditor.actions.closeChat());
  await page.evaluate(()=>ScriptNekoEditor.actions.toggleStickyNotes());await page.locator('#sticky-ta').fill('Private browser note <literal> #54.660');
  await capture(page,info,'notes',page.locator('#sticky-inner'));
  await expect(page.locator('#sticky-links')).toContainText('#54.660');
  await page.locator('#sticky-maximize-btn').click();await expect(page.locator('#sticky-notes-panel')).toHaveClass(/maximized/);
  await fit(page,page.locator('#sticky-inner'));
});

test('account notifications and presence use real participant and mention projections on desktop/mobile',async({browser},info)=>{
  const admin=await browser.newPage(),member=await browser.newPage();
  try{
    await start(admin);
    const setup=await admin.evaluate(()=>scriptNekoApi.result('/__fixture_relay',{method:'POST',json:{}}));
    await admin.goto(origin+'/editor/RelayFixture/');await admin.evaluate(()=>scriptNekoTestDOM.ready());
    await member.context().route('**/*',r=>new URL(r.request().url()).origin===origin?r.fallback():r.abort());
    await member.goto(origin+'/__fixture_relay_login');await member.evaluate(()=>scriptNekoTestDOM.ready());
    await member.setViewportSize({width:1440,height:1000});
    const mention=await admin.evaluate(entry=>scriptNekoTestHTTP.request('/entries/'+entry.id+'/comments','POST',{text:'@all Literal notification <img>',operation_id:scriptNekoApi.operationId()}),setup.entries[0]);
    expect(mention.success).toBe(true);
    await member.locator('#notif-bell').click();await expect(member.locator('.notif-item')).not.toHaveCount(0);
    await expect(member.locator('.notif-item').first()).toContainText('Literal notification <img>');
    await expect(member.locator('.notif-item img')).toHaveCount(0);
    await capture(member,info,'notifications',member.locator('#notif-dropdown'));
    await member.evaluate(()=>ScriptNekoEditor.actions.closeNotifDropdown());
    await expect(member.locator('.presence-avatar-clickable')).not.toHaveCount(0);
    await member.locator('.presence-avatar-clickable').first().click();
    await expect(member.locator('#presence-menu-name')).toContainText('fixture-admin');
    await capture(member,info,'presence',member.locator('#presence-menu'));
  }finally{await admin.context().close();await member.context().close();}
});

test('task selects retain independent exact retries when server commits lose their acknowledgements',async({page})=>{
  await start(page);const title='Uncertain select save '+Date.now();const created=await page.evaluate(title=>scriptNekoTestHTTP.request('/tasks','POST',{command_version:2,title,operation_id:scriptNekoApi.operationId()}),title);
  expect(created.success).toBe(true);const id=created.task_id,bodies=[];
  const second=await page.evaluate(title=>scriptNekoTestHTTP.request('/tasks','POST',{command_version:2,title:title+' second',operation_id:scriptNekoApi.operationId()}),title);
  expect(second.success).toBe(true);const otherId=second.task_id,otherBodies=[];
  try{
    await projectTab(page,'tasks');await page.locator('#tasks-search').fill(title);await page.locator('#tasks-list-body .task-card').filter({has:page.locator('.task-card-title').getByText(title,{exact:true})}).locator('.sn-task-title-button').click();
    await expect(page.locator('#tasks-detail-title')).toBeVisible();await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    await page.route('**/tasks/'+id,async route=>{
      if(route.request().method()!=='PATCH')return route.fallback();
      bodies.push(route.request().postDataJSON());
      const response=await route.fetch();expect(response.status()).toBe(200);
      if(bodies.length===1)return route.abort();return route.fulfill({response});
    });
    await page.locator('#tasks-detail-status').selectOption('in_progress');
    await expect(page.locator('#tasks-detail-metadata-retry')).toBeVisible();
    await expect(page.locator('#tasks-detail-status')).toBeDisabled();
    await expect(page.locator('#tasks-detail-category')).toBeDisabled();
    await page.route('**/tasks/'+otherId,async route=>{
      if(route.request().method()!=='PATCH')return route.fallback();
      otherBodies.push(route.request().postDataJSON());const response=await route.fetch();expect(response.status()).toBe(200);
      if(otherBodies.length===1)return route.abort();return route.fulfill({response});
    });
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),otherId);
    await expect(page.locator('#tasks-detail-title')).toHaveText(title+' second');
    await page.locator('#tasks-detail-status').selectOption('resolved');
    await expect(page.locator('#tasks-detail-metadata-retry')).toBeVisible();
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
    await expect(page.locator('#tasks-detail-title')).toHaveText(title);
    await expect(page.locator('#tasks-detail-metadata-retry')).toBeVisible();
    await expect(page.locator('#tasks-detail-category')).toBeDisabled();
    await page.locator('#tasks-detail-metadata-retry').click();
    await expect(page.locator('#tasks-detail-metadata-retry')).toBeHidden();
    await expect(page.locator('#tasks-detail-status')).toHaveValue('in_progress');
    expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
    const saved=await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),id);expect(saved.task.revision).toBe(1);
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),otherId);
    await expect(page.locator('#tasks-detail-title')).toHaveText(title+' second');
    await expect(page.locator('#tasks-detail-metadata-retry')).toBeVisible();
    await page.locator('#tasks-detail-metadata-retry').click();
    await expect(page.locator('#tasks-detail-metadata-retry')).toBeHidden();
    await expect(page.locator('#tasks-detail-status')).toHaveValue('resolved');
    expect(otherBodies).toHaveLength(2);expect(otherBodies[1]).toEqual(otherBodies[0]);
    expect((await page.evaluate(id=>scriptNekoTestHTTP.request('/tasks/'+id),otherId)).task.revision).toBe(1);
  }finally{await page.unroute('**/tasks/'+id);await page.unroute('**/tasks/'+otherId);await removeTask(page,id);await removeTask(page,otherId);}
});
