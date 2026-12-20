'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136';
async function start(page,user=1){
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await page.goto(origin+'/__fixture_login?user='+user);
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  await page.evaluate(()=>I18N.setLang('pl'));
  await page.evaluate(()=>ScriptNekoEditor.actions.openTasks());
}
async function deleteTask(page,id){
  if(id)await page.evaluate(async id=>{const row=await scriptNekoTestHTTP.request('/tasks/'+id);if(row.task)await scriptNekoTestHTTP.request('/tasks/'+id,'DELETE',{expected_revision:row.task.revision,operation_id:scriptNekoApi.operationId()});},id);
}
test('Poll thread creator, two real accounts, live results, change/withdraw, close/reopen and responsive themes',async({page,browser},info)=>{
  const member=await browser.newPage();let id;
  try{
    await start(page);
    await page.evaluate(()=>scriptNekoTestHTTP.request('/members/2','PUT',{}));
    await start(member,2);
    await page.locator('#tasks-new-btn').click();
    await page.locator('#tasks-new-kind').selectOption('poll');
    await expect(page.locator('#tasks-new-poll')).toBeVisible();
    await expect(page.locator('#tasks-new-poll-options input')).toHaveCount(2);
    await expect(page.locator('[data-remove-poll-option]').first()).toBeDisabled();
    await page.locator('#tasks-new-title').fill('Jak tłumaczymy nazwę rozdziału? '+Date.now());
    await page.locator('#tasks-new-body').fill('Wybierzmy wspólną wersję. Dyskusja pod głosowaniem.');
    await page.locator('#tasks-new-poll-options input').nth(0).fill('Świt nad wyspą');
    await page.locator('#tasks-new-poll-options input').nth(1).fill('Początek podróży');
    await page.locator('#tasks-new-poll-add').click();
    await page.locator('#tasks-new-poll-options input').nth(2).fill('Opowieść o wyspie i wspomnieniach jej mieszkańców');
    await page.locator('#tasks-new-view .btn-editor-primary').click();
    await expect(page.locator('#tasks-detail-poll')).toBeVisible();
    id=Number(new URL(page.url()).hash.match(/task=(\d+)/)?.[1]);expect(id).toBeGreaterThan(0);
    await member.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
    await expect(member.locator('#tasks-poll-options input')).toHaveCount(3);
    await page.locator('#tasks-poll-options input').nth(0).check();
    await page.locator('#tasks-poll-actions').getByRole('button',{name:'Zagłosuj',exact:true}).click();
    await expect(page.locator('#tasks-poll-summary')).toHaveText('Łącznie głosów: 1');
    await member.locator('#tasks-poll-options input').nth(1).check();
    await member.locator('#tasks-poll-actions').getByRole('button',{name:'Zagłosuj',exact:true}).click();
    await expect(page.locator('#tasks-poll-summary')).toHaveText('Łącznie głosów: 2');
    await expect(page.locator('.sn-task-poll-option-heading').nth(0)).toContainText('1 · 50%');
    await member.locator('#tasks-poll-options input').nth(0).check();
    await member.locator('#tasks-poll-actions').getByRole('button',{name:'Zmień głos',exact:true}).click();
    await expect(page.locator('.sn-task-poll-option-heading').nth(0)).toContainText('2 · 100%');
    for(const [width,theme] of [[1440,'light'],[1440,'dark'],[390,'light'],[390,'dark'],[320,'light'],[320,'dark']]){
      await page.setViewportSize({width,height:900});
      await page.evaluate(theme=>document.documentElement.setAttribute('data-theme',theme),theme);
      expect(await page.locator('#tasks-detail-poll').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
      await page.screenshot({path:info.outputPath('poll-'+width+'-'+theme+'.png'),animations:'disabled',fullPage:true});
    }
    await page.locator('#tasks-poll-actions').getByRole('button',{name:'Zamknij głosowanie',exact:true}).click();
    await expect(member.locator('#tasks-poll-state')).toHaveText('Zamknięte');
    await expect(member.locator('#tasks-poll-options input').first()).toBeDisabled();
    await expect(member.locator('#tasks-poll-actions').getByRole('button',{name:'Zmień głos',exact:true})).toHaveCount(0);
    await member.locator('#tasks-comment-input').fill('Wątek pozostaje otwarty do dyskusji <literal>.');
    await member.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await expect(page.locator('#tasks-comments-list')).toContainText('Wątek pozostaje otwarty do dyskusji <literal>.');
    await page.locator('#tasks-poll-actions').getByRole('button',{name:'Otwórz głosowanie ponownie',exact:true}).click();
    await expect(member.locator('#tasks-poll-state')).toHaveText('Otwarte');
    await member.locator('#tasks-poll-actions').getByRole('button',{name:'Wycofaj głos',exact:true}).click();
    await expect(page.locator('#tasks-poll-summary')).toHaveText('Łącznie głosów: 1');
    await expect(member.locator('#tasks-poll-options input:checked')).toHaveCount(0);
  }finally{await deleteTask(page,id);await member.close();}
});

test('Poll lost acknowledgement retries one receipt and malformed results never render as authoritative',async({page})=>{
  await start(page);await page.evaluate(()=>scriptNekoTransportProbe.socket().disconnect());
  const saved=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{command_version:2,kind:'poll',title:'Receipt poll '+Date.now(),poll_options:['A','B'],operation_id:scriptNekoApi.operationId()}));
  expect(saved.success).toBe(true);const id=saved.task_id;let calls=0,commands=[];
  try{
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
    await page.route(new RegExp('/tasks/'+id+'/poll/vote$'),async route=>{
      if(route.request().method()!=='PUT')return route.continue();
      commands.push(route.request().postDataJSON());calls++;
      if(calls===1){await route.fetch();return route.abort('failed');}
      return route.continue();
    });
    await page.locator('#tasks-poll-options input').first().check();
    await page.locator('#tasks-poll-actions').getByRole('button',{name:'Zagłosuj',exact:true}).click();
    await expect(page.locator('#tasks-poll-message')).toContainText('Zapis nie został potwierdzony');
    await page.locator('#tasks-poll-actions').getByRole('button',{name:'Ponów tę samą czynność',exact:true}).click();
    await expect(page.locator('#tasks-poll-summary')).toHaveText('Łącznie głosów: 1');
    expect(calls).toBe(2);expect(commands[0]).toEqual(commands[1]);
    await page.unroute(new RegExp('/tasks/'+id+'/poll/vote$'));
    for(const corrupt of ['negative','extra','wrongChoice']){
      await page.route(new RegExp('/tasks/'+id+'$'),async route=>{
        if(route.request().method()!=='GET')return route.continue();
        const response=await route.fetch(),data=await response.json();
        if(corrupt==='negative')data.task.poll.options[0].votes=-1;
        if(corrupt==='extra')data.task.poll.user_id=900;
        if(corrupt==='wrongChoice')data.task.poll.my_option_id=900;
        await route.fulfill({response,json:data});
      });
      await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
      await expect(page.locator('#tasks-detail-poll')).toBeHidden();
      await expect(page.locator('#tasks-detail-title')).toContainText('Odpowiedź głosowania jest nieprawidłowa');
      await page.unroute(new RegExp('/tasks/'+id+'$'));
    }
    await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);
    await expect(page.locator('#tasks-poll-summary')).toHaveText('Łącznie głosów: 1');
  }finally{await page.unroute(new RegExp('/tasks/'+id+'$'));await page.unroute(new RegExp('/tasks/'+id+'/poll/vote$'));await deleteTask(page,id);}
});
