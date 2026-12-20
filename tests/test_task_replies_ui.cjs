"use strict";

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const nav = page => page.locator('.tasks-comments-pagination');
const button = (page, key) => nav(page).locator(`[data-reply-page="${key}"]`);
const cards = page => page.locator('#tasks-comments-list .comment-card');
async function start(page, {
  live = false
} = {}) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.fallback() : r.abort());
  // Prepare the discussion over HTTP without opening a second editor
  // and leaving its subscription alive during navigation.
  const login = await page.request.get(origin + '/__fixture_login');
  expect(login.status()).toBe(200);
  const token = (await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const prepared = await page.request.post(origin + '/__fixture_task_replies', {
    headers: {'X-CSRF-Token': token}, data: {}
  });
  expect(prepared.status()).toBe(200);
  const fixture = await prepared.json();
  await page.goto(origin + `/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  if (live) await expect.poll(() => page.evaluate(() => scriptNekoTransportProbe.join()?.subscription_id)).toMatch(/^[a-f0-9]{32}$/);else await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), fixture.task_id);
  await expect(cards(page)).toHaveCount(3);
  return fixture;
}
test('large discussion has bounded latest and older pages, readable long text and mobile navigation', async ({
  page
}, info) => {
  const responses = [];
  const expectReplyIds = async ids => {
    // Both full pages have 20 cards. The previous rows remain visible while
    // the next response is in flight, so their count alone cannot signal a turn.
    await expect(page.locator('#tasks-comments-list')).toHaveAttribute('aria-busy', 'false');
    await expect.poll(() => cards(page).evaluateAll(rows => rows.map(row => Number(row.dataset.replyId)))).toEqual(ids);
  };
  let lookups = 0;
  page.on('request', request => {
    if (request.url().endsWith('/entries/999999/location')) lookups++;
  });
  page.on('response', response => {
    if (response.request().method() === 'GET' && /\/tasks\/\d+\/comments\?/.test(response.url())) responses.push(response);
  });
  const fixture = await start(page, {
    live: true
  });
  await page.locator('#tasks-detail-body [data-task-entry]').press('Enter');
  await expect(page.locator('#ed-toast')).toContainText('Entry #999999 was not found');
  expect(lookups).toBe(1);
  await expect(page.locator('#tasks-detail-title')).toHaveText('Long discussion <literal>');
  await expect(nav(page)).toBeVisible();
  await expect(nav(page).locator('[data-reply-page="refreshReplies"]')).toHaveCount(0);
  await expectReplyIds(fixture.ids.slice(200));
  for (const mode of ['light', 'dark']) for (const width of [320, 844]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    expect(await page.locator('#tasks-detail-view').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    for (const content of [page.locator('#tasks-detail-body'),page.locator('#tasks-comments-list .comment-body').last()]) {
      expect((await content.boundingBox()).height).toBeGreaterThan(844);
      expect(await content.evaluate(el => el.scrollHeight<=el.clientHeight+1)).toBe(true);
      const innerOwners=await content.evaluate(node=>{
        const owners=[];for(let current=node;current&&current.id!=='tasks-detail-view';current=current.parentElement){
          if(['auto','scroll'].includes(getComputedStyle(current).overflowY)&&current.scrollHeight>current.clientHeight+1)owners.push(current.id||current.className);
        }return owners;
      });
      expect(innerOwners,'long text uses the page scroll rather than a clipped nested body').toEqual([]);
    }
    expect(await page.evaluate(()=>document.scrollingElement.scrollHeight>innerHeight)).toBe(true);
    await button(page, 'first').scrollIntoViewIfNeeded();
    expect(await page.evaluate(()=>scrollY)).toBeGreaterThan(0);
    if (width === 320) await page.screenshot({
      path: info.outputPath('replies-' + mode + '.png'),
      animations: 'disabled'
    });
  }
  await expect(page.locator('#tasks-detail-body literal,#tasks-comments-list literal')).toHaveCount(0);
  await button(page, 'first').click();
  await expect(cards(page)).toHaveCount(20);
  await expectReplyIds(fixture.ids.slice(0,20));
  await button(page, 'next').focus();
  await button(page, 'next').press('Enter');
  await expect(cards(page)).toHaveCount(20);
  await expectReplyIds(fixture.ids.slice(20,40));
  await expect(button(page, 'next')).toBeFocused();
  await page.locator('#tasks-comment-input').fill('Unsent draft');
  await page.evaluate(async id => {
    await scriptNekoTestHTTP.request(`/tasks/${id}/comments`, 'POST', {
      text: 'External reply',
      operation_id: scriptNekoApi.operationId()
    });
  }, fixture.task_id);
  await expect.poll(async () => (await responses.at(-1)?.json())?.total).toBe(204);
  await expectReplyIds(fixture.ids.slice(20,40));
  await expect(page.locator('#tasks-comment-input')).toHaveValue('Unsent draft');
  await button(page, 'last').click();
  await expect(cards(page)).toHaveCount(4);
  await expect(cards(page).last()).toContainText('External reply');
  for (const response of responses) {
    expect(response.status()).toBe(200);
    const data = await response.json();
    expect(data.limit).toBe(20);
    expect(data.comments.length).toBeLessThanOrEqual(20);
  }
  expect(responses.length).toBeGreaterThan(3);
});
test('reply errors preserve draft and retry while late pages cannot replace another task', async ({
  page
}) => {
  const fixture = await start(page);
  let release,
    held = false;
  await page.locator('#tasks-comment-input').fill('Keep my draft');
  await page.route('**/tasks/' + fixture.task_id + '/comments?*', r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Replies unavailable'
    }
  }), {
    times: 1
  });
  await button(page, 'previous').click();
  await expect(page.locator('#tasks-comments-list')).toHaveText('Replies unavailable');
  await expect(page.locator('#tasks-comment-input')).toHaveValue('Keep my draft');
  await button(page, 'retryReplies').click();
  await expect(cards(page)).toHaveCount(20);
  try {
    await page.route('**/tasks/' + fixture.task_id + '/comments?*', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await button(page, 'first').click();
    await expect.poll(() => held).toBe(true);
    await expect(button(page, 'first')).toBeDisabled();
    const other = await page.evaluate(async () => scriptNekoTestHTTP.request('/tasks', 'POST', {
      command_version: 2,
      title: 'Another task',
      operation_id: scriptNekoApi.operationId()
    }));
    await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), other.task_id);
    await page.locator('#tasks-comment-input').fill('New task draft');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#tasks-detail-title')).toHaveText('Another task');
    await expect(nav(page)).toBeHidden();
    await expect(cards(page)).toHaveCount(0);
    await expect(page.locator('#tasks-comment-input')).toHaveValue('New task draft');
  } finally {
    release?.();
  }
});
test('lost reply acknowledgement reuses its token and locates the saved reply after the thread grows', async ({
  page
}) => {
  const fixture = await start(page),
    operations = [];
  let first = true;
  await page.route('**/tasks/' + fixture.task_id + '/comments', async route => {
    operations.push(route.request().postDataJSON().operation_id);
    const response = await route.fetch();
    if (first) {
      first = false;
      return route.fulfill({
        status: 503,
        json: {
          success: false,
          error: 'Reply acknowledgement lost'
        }
      });
    }
    await route.fulfill({
      response
    });
  });
  await page.locator('#tasks-comment-input').fill('My saved reply <literal>');
  await page.evaluate(() => ScriptNekoEditor.actions.postTaskComment());
  await expect(page.locator('#tasks-comment-input')).toHaveValue('My saved reply <literal>');
  await page.evaluate(async id => {
    for (let i = 0; i < 22; i++) await scriptNekoTestHTTP.request(`/tasks/${id}/comments`, 'POST', {
      text: 'Later ' + i,
      operation_id: scriptNekoApi.operationId()
    });
  }, fixture.task_id);
  await page.evaluate(() => ScriptNekoEditor.actions.postTaskComment());
  expect(operations.at(-1)).toBe(operations[0]);
  await expect(cards(page)).toHaveCount(20);
  await expect(page.locator('#tasks-comment-input')).toHaveValue('');
  const own = cards(page).filter({
    hasText: 'My saved reply <literal>'
  });
  await expect(own).toHaveCount(1);
  await expect(own).toBeFocused();
  await expect(page.locator('#tasks-comments-list literal')).toHaveCount(0);
  await button(page, 'last').click();
  await expect(cards(page)).toHaveCount(6);
});

test('reply navigation appears only beyond twenty posts and clears for a new short discussion',async({page})=>{
  await start(page);
  const id=await page.evaluate(async()=>{
    const task=await scriptNekoTestHTTP.request('/tasks','POST',{command_version:2,title:'Twenty reply boundary',operation_id:scriptNekoApi.operationId()});
    if(!task.success)throw new Error(task.error);return task.task_id;
  });
  await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);await expect(nav(page)).toBeHidden();
  const ids=await page.evaluate(async id=>{
    const ids=[];for(let index=0;index<20;index++){
      const result=await scriptNekoTestHTTP.request('/tasks/'+id+'/comments','POST',{text:'Post '+index,operation_id:scriptNekoApi.operationId()});
      if(!result.success)throw new Error(result.error);ids.push(result.comment_id);
    }return ids;
  },id);
  await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),id);await expect(cards(page)).toHaveCount(20);
  await expect(nav(page)).toBeHidden();expect(await cards(page).evaluateAll(rows=>rows.map(row=>Number(row.dataset.replyId)))).toEqual(ids);
  await page.locator('#tasks-comment-input').fill('The twenty-first reply');await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
  await expect(nav(page)).toBeVisible();await expect(cards(page)).toHaveCount(1);await expect(cards(page).first()).toContainText('The twenty-first reply');
  await expect(button(page,'refreshReplies')).toHaveCount(0);
  await button(page,'first').click();await expect(cards(page)).toHaveCount(20);
  expect(await cards(page).evaluateAll(rows=>rows.map(row=>Number(row.dataset.replyId)))).toEqual(ids);
  await button(page,'last').click();await expect(cards(page)).toHaveCount(1);
  const empty=await page.evaluate(()=>scriptNekoTestHTTP.request('/tasks','POST',{command_version:2,title:'Short discussion after paginated thread',operation_id:scriptNekoApi.operationId()}));
  expect(empty.success).toBe(true);await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),empty.task_id);
  await expect(nav(page)).toBeHidden();await expect(cards(page)).toHaveCount(0);await expect(nav(page).locator('button')).toHaveCount(0);
});
