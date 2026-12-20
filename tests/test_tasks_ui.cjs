"use strict";
const {handleDialogs,clearDialogHandlers}=require('./confirmation_ui_helpers.cjs');

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function localBrowser(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
}
async function start(page) {
  await localBrowser(page);
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
}
async function create(page, title, extra = {}) {
  const result = await page.evaluate(({
    title,
    extra
  }) => scriptNekoTestHTTP.request('/tasks', 'POST', {
    command_version: 2,
    title,
    operation_id: scriptNekoApi.operationId(),
    ...extra
  }), {
    title,
    extra
  });
  expect(result.success).toBe(true);
  return result.task_id;
}
async function remove(page, id) {
  await page.evaluate(async id => {
    const result = await scriptNekoTestHTTP.request('/tasks/' + id);
    if (result.success) await scriptNekoTestHTTP.request('/tasks/' + id, 'DELETE', {
      expected_revision: result.task.revision,
      operation_id: scriptNekoApi.operationId()
    });
  }, id);
}
test('task categories, filters, reply, conflict and deletion work on mobile in both themes', async ({
  page
}, info) => {
  await start(page);
  for (const theme of ['light', 'dark']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    const title = 'M04b ' + theme + ' <literal>';
    const id = await create(page, title);
    try {
      await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), id);
      await expect(page.locator('#tasks-detail-title')).toHaveText(title);
      // Keep socket hints out of the deliberate stale-view conflict.
      await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
      const category = page.locator('#tasks-detail-category');
      const [saved] = await Promise.all([
        page.waitForResponse(response =>
          response.url().endsWith('/tasks/' + id) && response.request().method() === 'PATCH'),
        category.selectOption('code')
      ]);
      const receipt = await saved.json();
      expect(receipt).toMatchObject({success: true, task_id: id, revision: expect.any(Number)});
      // The control changes immediately. Wait for the saved detail to be loaded
      // before advancing the server one revision ahead of the UI.
      await expect(category).toBeEnabled();
      await expect(category).toHaveValue('code');
      const stale = await page.evaluate(({id, revision}) => {
        return scriptNekoTestHTTP.request('/tasks/' + id, 'PATCH', {
          status: 'resolved',
          expected_revision: revision,
          operation_id: scriptNekoApi.operationId()
        });
      }, {id, revision: receipt.revision});
      expect(stale.success).toBe(true);
      expect(stale.revision).toBe(receipt.revision + 1);
      await page.locator('#tasks-detail-status').selectOption('in_progress');
      await expect(page.locator('#ed-toast')).toContainText('Task changed');
      await expect(page.locator('#tasks-detail-status')).toHaveValue('resolved');
      await page.locator('#tasks-comment-input').fill('Reply <literal>');
      await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
      await expect(page.locator('#tasks-comments-list')).toContainText('Reply <literal>');
      await page.evaluate(() => ScriptNekoEditor.actions.closeTaskDetail());
      await page.locator('#tasks-search').fill(title);
      await page.locator('#tasks-category-filter').selectOption('typo');
      await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(0);
      await page.locator('#tasks-category-filter').selectOption('code');
      await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(1);
      await page.locator('#tasks-list-body .task-card').click();
      await expect(page.locator('#tasks-comments-list')).toContainText('Reply <literal>');
      expect(await page.locator('#tasks-detail-view').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      await page.screenshot({
        animations: 'disabled',
        path: info.outputPath('task-mobile-' + theme + '.png')
      });
      await handleDialogs(page, d => d.accept(), {once:true});
      await page.locator('#tasks-detail-delete-btn').click();
      await expect(page.locator('#tasks-detail-view')).toBeHidden();
      await expect(page.locator('#tasks-list-body .task-card')).toHaveCount(0);
    } finally {
      await remove(page, id);
    }
  }
});
test('lost create and reply acknowledgements reuse tokens without duplicate writes', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  const title = 'Uncertain acknowledgement';
  await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
  await page.locator('#tasks-new-btn').click();
  await page.locator('#tasks-new-title').fill(title);
  const operations = [];
  let lose = true;
  await page.route(/\/api\/v1\/projects\/[^/]+\/tasks(?:\?.*)?$/, async route => {
    if (route.request().method() !== 'POST') return route.continue();
    operations.push(route.request().postDataJSON().operation_id);
    const response = await route.fetch();
    if (lose) {
      lose = false;
      return route.abort('failed');
    }
    return route.fulfill({
      response
    });
  });
  await page.locator('[onclick="ScriptNekoEditor.actions.submitNewTask()"]').click();
  await expect(page.locator('#ed-toast.show.err:visible')).toHaveText('Disconnected from the server.');
  await expect(page.locator('[onclick="ScriptNekoEditor.actions.submitNewTask()"]').first()).toBeEnabled();
  await expect(page.locator('#tasks-new-view')).toBeVisible();
  await page.locator('[onclick="ScriptNekoEditor.actions.submitNewTask()"]').click();
  await expect(page.locator('#tasks-new-view')).toBeHidden();
  expect(operations.length).toBe(2);
  expect(operations[0]).toBe(operations[1]);
  const matches = await page.evaluate(async title => (await scriptNekoTestHTTP.request('/tasks?q=' + encodeURIComponent(title))).tasks.filter(x => x.title === title), title);
  expect(matches).toHaveLength(1);
  const id = matches[0].id;
  try {
    await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), id);
    const replies = [];
    lose = true;
    await page.route('**/tasks/' + id + '/comments*', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      replies.push(route.request().postDataJSON().operation_id);
      const response = await route.fetch();
      if (lose) {
        lose = false;
        return route.abort('failed');
      }
      return route.fulfill({
        response
      });
    });
    await page.locator('#tasks-comment-input').fill('Retry me');
    // The creation error can still be visible. Wait for this reply to fail before checking its message.
    const failedReply = page.waitForEvent('requestfailed', request =>
      request.method() === 'POST' && new URL(request.url()).pathname.endsWith('/tasks/' + id + '/comments'));
    await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await failedReply;
    await expect(page.locator('#ed-toast.show.err:visible')).toHaveText('Disconnected from the server.');
    await expect(page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').first()).toBeEnabled();
    await expect(page.locator('#tasks-comment-input')).toHaveValue('Retry me');
    await page.locator('[onclick="ScriptNekoEditor.actions.postTaskComment()"]').click();
    await expect(page.locator('#tasks-comments-list .comment-card')).toHaveCount(1);
    expect(replies.length).toBe(2);
    expect(replies[0]).toBe(replies[1]);
    await expect(page.locator('#tasks-comment-input')).toHaveValue('');
  } finally {
    await remove(page, id);
  }
});
test('late detail and reply responses cannot replace a reopened task or clear its draft', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  const id = await create(page, 'Lifetime task');
  let release;
  try {
    let held = false;
    await page.route('**/tasks/' + id, async route => {
      const response = await route.fetch();
      const data = await response.json();
      data.task.title = 'Obsolete title';
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response,
        json: data
      });
    }, {
      times: 1
    });
    await page.evaluate(id => {
      window.oldDetail = ScriptNekoEditor.actions.openTask(id);
    }, id);
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => {
      // Returning to another tab preserves detail in V3. Back to the list
      // explicitly ends this detail intention before reopening the same task.
      ScriptNekoEditor.actions.closeTaskDetail();
      ScriptNekoEditor.actions.closeTasks();
    });
    await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), id);
    release();
    await page.evaluate(() => window.oldDetail);
    await expect(page.locator('#tasks-detail-title')).toHaveText('Lifetime task');
    held = false;
    await page.route('**/tasks/' + id + '/comments*', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      const response = await route.fetch();
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response
      });
    });
    await page.locator('#tasks-comment-input').fill('Same draft');
    await page.evaluate(() => {
      window.oldReply = ScriptNekoEditor.actions.postTaskComment();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => {
      ScriptNekoEditor.actions.closeTaskDetail();
      ScriptNekoEditor.actions.closeTasks();
    });
    await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), id);
    // This is a new form lifetime, even if its draft has the same text.
    await page.locator('#tasks-comment-input').fill('Same draft');
    release();
    await page.evaluate(() => window.oldReply);
    await expect(page.locator('#tasks-comment-input')).toHaveValue('Same draft');
    await expect(page.locator('#tasks-comments-list .comment-card')).toHaveCount(1);
  } finally {
    release?.();
    await remove(page, id);
  }
});
test('assignment notification opens a task without entry context and member cannot delete another author task', async ({
  browser
}) => {
  const admin = await browser.newPage(),
    member = await browser.newPage();
  let id;
  try {
    for(const client of [admin,member])await localBrowser(client);
    // Avoid loading the unrelated, progressively enlarged Fixture editor twice.
    await admin.request.get(origin+'/__fixture_login');
    await admin.goto(origin+'/');
    await admin.evaluate(() => scriptNekoApi.result('/__fixture_relay', {
      method: 'POST',
      json: {}
    }));
    await admin.goto(origin + '/editor/RelayFixture/');
    await admin.evaluate(() => scriptNekoTestDOM.ready());
    await member.goto(origin + '/__fixture_relay_login');
    await member.evaluate(() => scriptNekoTestDOM.ready());
    id = await create(admin, 'Assigned without entry', {
      assigned_to: 2
    });
    await member.evaluate(() => ScriptNekoEditor.actions.refreshNotifications());
    await member.locator('#mobile-tools-toggle').click();
    await member.locator('#notif-bell').click();
    await member.locator('#notif-list .notif-item').filter({
      hasText: 'Assigned without entry'
    }).click();
    await expect(member.locator('#tasks-detail-title')).toHaveText('Assigned without entry');
    await expect(member.locator('#tasks-detail-delete-btn')).toBeHidden();
    // A project-level URL also opens directly without an entry/file parameter.
    await member.goto(origin + '/editor/RelayFixture/?task=' + id);
    await member.evaluate(() => scriptNekoTestDOM.ready());
    await expect(member.locator('#tasks-detail-title')).toHaveText('Assigned without entry');
  } finally {
    if (id) await remove(admin, id);
    await admin.context().close();
    await member.context().close();
  }
});
test('read failures stay visible through filters and late create acknowledgement preserves a new form', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await page.route(/\/api\/v1\/projects\/[^/]+\/tasks(?:\?.*)?$/, route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'List unavailable'
    }
  }), {
    times: 1
  });
  await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
  await expect(page.locator('#tasks-list-body')).toHaveText('List unavailable');
  await page.locator('#tasks-search').fill('nothing');
  await expect(page.locator('#tasks-list-body')).toHaveText('List unavailable');
  await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
  await expect(page.locator('#tasks-list-body')).not.toHaveText('List unavailable');
  await page.locator('#tasks-new-btn').click();
  await page.locator('#tasks-new-title').fill('Late create');
  let release,
    held = false,
    id;
  await page.route(/\/api\/v1\/projects\/[^/]+\/tasks(?:\?.*)?$/, async route => {
    if (route.request().method() !== 'POST') return route.continue();
    const response = await route.fetch();
    id = (await response.json()).task_id;
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  });
  try {
    await page.evaluate(() => {
      window.oldCreate = ScriptNekoEditor.actions.submitNewTask();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => {
      ScriptNekoEditor.actions.closeTasks();
      ScriptNekoEditor.actions.openTaskFromEntry();
    });
    await page.locator('#tasks-new-title').fill('Fresh form');
    release();
    await page.evaluate(() => window.oldCreate);
    await expect(page.locator('#tasks-new-view')).toBeVisible();
    await expect(page.locator('#tasks-new-title')).toHaveValue('Fresh form');
    await page.route('**/tasks/' + id + '/comments*', route => route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Replies unavailable'
      }
    }), {
      times: 1
    });
    await page.evaluate(id => ScriptNekoEditor.actions.openTask(id), id);
    await expect(page.locator('#tasks-comments-list')).toHaveText('Replies unavailable');
  } finally {
    release?.();
    if (id) await remove(page, id);
  }
});
test('task modules own their pagination, detail and literal navigation callbacks', async ({
  page
}) => {
  await start(page);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const result = await page.evaluate(async () => {
    const contexts = [],
      paths = [],
      flush = () => new Promise(resolve => setTimeout(resolve, 0));
    async function instance(label) {
      const doc = document.implementation.createHTMLDocument(label);
      doc.body.innerHTML = document.body.innerHTML;
      // This isolated controller document has no workspace presenter. Exercise
      // its standalone mode; the actual V3 tab owner is covered by routing tests.
      doc.getElementById('tasks-modal').removeAttribute('data-v3-panel');
      const file = `${label}/Bob's "<literal>" &.json`;
      const rows = Array.from({
        length: 11
      }, (_, index) => ({
        id: index + 1,
        title: label + ' ' + (index + 1),
        body: '<literal> #42',
        status: 'todo',
        category: 'other',
        revision: 0,
        kind: 'task',
        poll: null,
        comment_count: 0,
        file_key: file,
        entry_id: 42,
        unit_id: '54.660'
      }));
      const module = ScriptNekoTasks({
        document: doc,
        window,
        projectId:'0'.repeat(32),projectName: 'Test project', currentUserName: () => 'Tester',
        readPreference: () => null, writePreference: () => {},
        createLifetime: () => ScriptNekoEditorLifetime.create(window),
        operationId: () => scriptNekoApi.operationId(),
        selectedContext: () => null,
        captureNavigation: () => () => true,
        attachmentArchiveUrl: taskId => '/api/v1/projects/' + '0'.repeat(32) + '/tasks/' + taskId + '/attachments/archive',
        confirm: () => true,
        isLoggedIn: () => true,
        canAccess: () => true,
        getUsers: () => [],
        t: key => key,
        esc: text => {const node=document.createElement('span');node.textContent=text;return node.innerHTML;},
        fmtDate: () => '',
        toast: () => {},
        api: async path => {
          paths.push([label, path]);
          if (path === '/tasks/read-state') return {
            success: true
          };
          if (path.startsWith('/tasks?')) {
            const query = new URLSearchParams(path.split('?')[1]),
              offset = Number(query.get('offset')),
              limit = Number(query.get('limit'));
            return {
              success: true,
              tasks: rows.slice(offset, offset + limit),
              offset,
              limit,
              total: rows.length,
              counts: {
                total: rows.length,
                open_count: rows.length,
                relevant_unread: rows.length,
                todo_count: rows.length,
                in_progress_count: 0,
                resolved_count: 0,
                average_progress: 0
              }
            };
          }
          return path.includes('/comments?') ? {
            success: true,
            comments: [],
            total: 0,
            offset: 0,
            limit: 20
          } : {
            success: true,
            task: rows.find(row => path === '/tasks/' + row.id)
          };
        },
        lookupEntry: async id => ({
          success: true,
          file_key: file,
          entry_id: id
        }),
        navigate: async (file, id, current) => {
          if (current()) contexts.push([label, file, id]);
          return current();
        }
      });
      await module.openTasks();
      // Choose each controller's real page-size control. Production defaults to
      // 20 rows; this eleven-record fixture deliberately exercises two pages.
      const pageSize = doc.querySelector('[data-task-page-size]');
      pageSize.value = '10';
      pageSize.dispatchEvent(new Event('change', {bubbles: true}));
      await flush();
      return {
        doc,
        module,
        file
      };
    }
    const a = await instance('A'),
      b = await instance('B');
    a.doc.querySelector('[data-task-page="next"]').click();
    await flush();
    const pages = [a.doc.querySelector('.tasks-page-info').textContent, b.doc.querySelector('.tasks-page-info').textContent];
    a.doc.querySelector('.task-card').click();
    await flush();
    const detail = a.doc.getElementById('tasks-detail-title').textContent;
    a.doc.querySelector('#tasks-detail-body .dlg-ref-link').click();
    await flush();
    await a.module.openTasks();
    const chip = a.doc.querySelector('.tasks-context-chip'),
      before = paths.length;
    chip.click();
    await flush();
    a.module.dispose();
    b.module.dispose();
    return {
      pages,
      detail,
      contexts,
      file: a.file,
      chipText: chip.textContent,
      contextOpenedNoTask: paths.length === before,
      literal: !a.doc.querySelector('#tasks-list-body literal,#tasks-detail-body literal'),
      inline: a.doc.querySelectorAll('#tasks-list-body [onclick],#tasks-pagination [onclick],#tasks-detail-body [onclick],#tasks-detail-status-pills [onclick]').length,
      oldApiAbsent: typeof api === 'undefined' && typeof api_admin === 'undefined'
    };
  });
  expect(result.pages).toEqual(['2 / 2', '1 / 2']);
  expect(result.detail).toBe('A 11');
  expect(result.contexts).toEqual([['A', result.file, 42], ['A', result.file, 42]]);
  expect(result.chipText).toContain(result.file);
  expect(result.contextOpenedNoTask).toBe(true);
  expect(result.literal).toBe(true);
  expect(result.inline).toBe(0);
  expect(result.oldApiAbsent).toBe(true);
  expect(errors).toEqual([]);
});
