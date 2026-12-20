"use strict";
const {projectTab}=require('./editor_ui_public.cjs');

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function setup(browser) {
  const admin = await browser.newPage(),
    member = await browser.newPage();
  for (const page of [admin, member]) {
    await page.setViewportSize({
      width: 320,
      height: 844
    });
    await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.fallback() : r.abort());
  }
  await admin.request.get(origin + '/__fixture_login');
  await admin.goto(origin + '/');
  await admin.evaluate(() => scriptNekoApi.request('/__fixture_relay', {
    json: {}
  }));
  const {
    projects
  } = await admin.evaluate(() => scriptNekoApi.request('/__fixture_task_notifications', {
    json: {}
  }));
  await member.request.get(origin + '/__fixture_relay_login');
  await member.goto(origin + `/editor/${encodeURIComponent(projects[0].folder)}/`);
  await member.evaluate(() => scriptNekoTestDOM.ready());
  // The dashboard only issues fixture API calls. Release its polling session
  // while the context can still deliver the disconnect, just like the member's.
  await admin.evaluate(() => { scriptNekoTransportProbe.socket()?.disconnect(); });
  await member.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  return {
    admin,
    member,
    projects,
    close: async () => {
      await admin.context().close();
      await member.context().close();
    }
  };
}
async function create(admin, project, title, extra = {}) {
  const r = await admin.evaluate(({
    project,
    title,
    extra
  }) => scriptNekoApi.request(`/api/v1/projects/${project.id}/tasks`, {
    json: {
      command_version: 2,
      title,
      body: 'Task body <literal>',
      assigned_to: 2,
      operation_id: scriptNekoApi.operationId(),
      ...extra
    }
  }), {
    project,
    title,
    extra
  });
  expect(r.success).toBe(true);
  return r.task_id;
}
async function notifications(page) {
  return page.evaluate(() => scriptNekoApi.request('/api/v1/notifications'));
}
async function notification(page, id) {
  return (await notifications(page)).notifications.find(n => n.task_id === id);
}
async function open(page) {
  if ((await page.locator('#mobile-tools-toggle').getAttribute('aria-expanded')) !== 'true') await page.locator('#mobile-tools-toggle').click();
  await page.locator('#notif-bell').click();
  await expect(page.locator('#notif-dropdown')).toBeVisible();
}
const row = (page, id) => page.locator(`#notif-list [data-notification-id="${id}"]`);
async function remove(admin, project, id) {
  await admin.evaluate(async ({
    project,
    id
  }) => {
    const base = `/api/v1/projects/${project.id}/tasks/${id}`,
      r = await scriptNekoApi.request(base);
    await scriptNekoApi.request(base, {
      method: 'DELETE',
      json: {
        expected_revision: r.task.revision,
        operation_id: scriptNekoApi.operationId()
      }
    });
  }, {
    project,
    id
  });
}
test('task assignment opens exact context and latest replies by keyboard in both themes', async ({
  browser
}, info) => {
  const p = await setup(browser);
  const {
    admin,
    member,
    projects: [project]
  } = p;
  try {
    const entry = project.entries[0];
    for (const theme of ['light', 'dark']) {
      await member.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
      const title = `Assigned ${theme} <literal>`,
        id = await create(admin, project, title, {
          document_id: entry.document_id,
          entry_id: entry.id
        });
      await admin.evaluate(({
        project,
        id
      }) => scriptNekoApi.request(`/api/v1/projects/${project.id}/tasks/${id}/comments`, {
        json: {
          text: 'New reply <literal>',
          operation_id: scriptNekoApi.operationId()
        }
      }), {
        project,
        id
      });
      const n = await notification(member, id);
      expect(n.file_key).toBe("Bob's.json");
      expect(n.is_read).toBe(0);
      expect((await notifications(member)).notifications.filter(n => n.task_id === id)).toHaveLength(1);
      await open(member);
      await row(member, n.id).focus();
      await row(member, n.id).press(theme === 'light' ? 'Enter' : 'Space');
      await expect(member.locator('#tasks-detail-title')).toHaveText(title);
      await expect(member.locator('#tasks-comments-list')).toContainText('New reply <literal>');
      await expect(member.locator('#tasks-detail-context')).toContainText("Bob's.json");
      await expect(member.locator('#tasks-detail-delete-btn')).toBeHidden();
      await expect(member.locator('#notif-dropdown')).toBeHidden();
      await expect(member.locator('body')).not.toHaveClass(/\bmobile-tools-open\b/);
      await expect(member.locator('body')).not.toHaveClass(/\bmobile-scroll-locked\b/);
      expect(await member.locator('.v3-nav').evaluate(el => !!el.closest('[inert]'))).toBe(false);
      await expect(member.locator('#tasks-detail-body literal')).toHaveCount(0);
      expect((await notification(member, id)).is_read).toBe(1);
      const unread = await member.evaluate(project => scriptNekoApi.request(`/api/v1/projects/${project.id}/tasks?status=unread`), project);
      expect(unread.tasks.some(t => t.id === id)).toBe(false);
      expect(await member.locator('#tasks-detail-view').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      await member.screenshot({
        path: info.outputPath('task-notification-' + theme + '.png'),
        animations: 'disabled'
      });
      await projectTab(member,'editor',{keyboard:true});
      await expect(member.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
      await expect(member.locator('#tasks-modal')).toBeHidden();
    }
  } finally {
    await p.close();
  }
});
test('cross-project assignment opens task in empty project and survives direct reload', async ({
  browser
}) => {
  const p = await setup(browser);
  const {
    admin,
    member,
    projects: [, other]
  } = p;
  try {
    const id = await create(admin, other, 'Other project <literal>'),
      n = await notification(member, id);
    expect(n.entry_id).toBeNull();
    await open(member);
    await row(member, n.id).click();
    await expect(member).toHaveURL(origin + n.editor_url);
    await member.waitForFunction(() => typeof scriptNekoTestDOM.ready() !== 'undefined');
    await member.evaluate(() => scriptNekoTestDOM.ready());
    await expect(member.locator('#tasks-detail-title')).toHaveText('Other project <literal>');
    await expect(member.locator('#tasks-detail-delete-btn')).toBeHidden();
    expect((await notification(member, id)).is_read).toBe(1);
    await member.reload();
    await member.evaluate(() => scriptNekoTestDOM.ready());
    await expect(member.locator('#tasks-detail-title')).toHaveText('Other project <literal>');
  } finally {
    await p.close();
  }
});
test('deleted tasks show no stale content and revoked notification cannot navigate', async ({
  browser
}) => {
  const p = await setup(browser);
  const {
    admin,
    member,
    projects: [project, other]
  } = p;
  try {
    const id = await create(admin, project, 'Deleted secret'),
      n = await notification(member, id);
    await open(member);
    await expect(row(member, n.id)).toBeVisible();
    await remove(admin, project, id);
    await row(member, n.id).click();
    await expect(member.locator('#tasks-detail-title')).toContainText('Task not found');
    await expect(member.locator('#tasks-detail-body')).toBeEmpty();
    await expect(member.locator('#tasks-comment-input')).toBeHidden();
    await expect(member.locator('body')).not.toHaveClass(/\bmobile-tools-open\b/);
    await expect(member.locator('body')).not.toHaveClass(/\bmobile-scroll-locked\b/);
    expect(await member.locator('.v3-nav').evaluate(el => !!el.closest('[inert]'))).toBe(false);
    const retained = (await notifications(member)).notifications.find(r => r.id === n.id);
    expect(retained.is_read).toBe(1);
    expect(retained.target_kind).toBe('task');
    expect(retained.target_available).toBe(false);
    for (const key of ['task_id', 'document_id', 'entry_id', 'file_key', 'unit_id', 'editor_url']) expect(retained[key]).toBeNull();
    await projectTab(member,'editor',{keyboard:true});
    await expect(member.locator('body')).toHaveAttribute('data-v3-tab', 'editor');
    await expect(member.locator('#tasks-modal')).toBeHidden();
    const denied = await create(admin, other, 'Revoked task'),
      dn = await notification(member, denied);
    await open(member);
    await expect(row(member, dn.id)).toBeVisible();
    const before = member.url();
    await admin.evaluate(project => scriptNekoApi.request(`/api/v1/projects/${project.id}/members/2`, {
      method: 'DELETE',
      responseType: 'empty'
    }), other);
    await row(member, dn.id).click();
    await expect(member.locator('#ed-toast')).toContainText('Notification not found');
    expect(member.url()).toBe(before);
    await expect(member.locator('#tasks-modal')).toBeHidden();
    await member.evaluate(() => ScriptNekoEditor.actions.refreshNotifications());
    await expect(row(member, dn.id)).toHaveCount(0);
    expect((await notifications(member)).notifications.some(n => n.task_id === denied)).toBe(false);
  } finally {
    await p.close();
  }
});
test('late task notification ACK cannot open over another task or erase its reply draft', async ({
  browser
}) => {
  const p = await setup(browser);
  const {
    admin,
    member,
    projects: [project]
  } = p;
  let release;
  try {
    const a = await create(admin, project, 'Held assignment'),
      b = await create(admin, project, 'Current task', {
        assigned_to: null
      });
    const n = await notification(member, a);
    await open(member);
    let held = false,
      requests = 0;
    await expect(row(member, n.id)).toBeVisible();
    await member.route(`**/notifications/${n.id}/read-state`, async route => {
      requests++;
      const response = await route.fetch();
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await member.evaluate(n => {
      window.oldTaskNotification = ScriptNekoEditor.actions.openNotification(n);
    }, n);
    await expect.poll(() => held).toBe(true);
    await row(member, n.id).dispatchEvent('click');
    expect(requests).toBe(1);
    await member.evaluate(id => {
      ScriptNekoEditor.actions.closeNotifDropdown();
      return ScriptNekoEditor.actions.openTask(id);
    }, b);
    await member.locator('#tasks-comment-input').fill('Keep this reply');
    await expect(member.locator('#tasks-comment-input')).toHaveValue('Keep this reply');
    release();
    await member.evaluate(() => window.oldTaskNotification);
    await expect(member.locator('#tasks-detail-title')).toHaveText('Current task');
    await expect(member.locator('#tasks-comment-input')).toHaveValue('Keep this reply');
    expect((await notification(member, a)).is_read).toBe(1);
  } finally {
    release?.();
    await p.close();
  }
});
for (const phase of ['detail', 'read-state']) test(`late task destination ${phase} is cancelled without reporting a failure in the newer task`, async ({
  browser
}) => {
  const p = await setup(browser);
  const {
    admin,
    member,
    projects: [project]
  } = p;
  let release;
  try {
    const a = await create(admin, project, 'Delayed detail'),
      b = await create(admin, project, 'Chosen instead', {
        assigned_to: null
      });
    const n = await notification(member, a);
    await open(member);
    let held = false;
    await member.route(`**/tasks/${phase === 'detail' ? a : 'read-state'}`, async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await member.evaluate(n => {
      window.oldTaskDestination = ScriptNekoEditor.actions.openNotification(n);
    }, n);
    await expect.poll(() => held).toBe(true);
    await member.evaluate(id => ScriptNekoEditor.actions.openTask(id), b);
    await member.locator('#tasks-comment-input').fill('New draft');
    await expect(member.locator('#tasks-comment-input')).toHaveValue('New draft');
    release();
    await member.evaluate(() => window.oldTaskDestination);
    await expect(member.locator('#tasks-detail-title')).toHaveText('Chosen instead');
    await expect(member.locator('#tasks-comment-input')).toHaveValue('New draft');
    expect(await member.locator('#ed-toast').evaluate(el => el.classList.contains('show'))).toBe(false);
  } finally {
    release?.();
    await p.close();
  }
});
