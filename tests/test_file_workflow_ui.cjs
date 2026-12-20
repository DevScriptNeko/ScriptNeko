"use strict";

const {
  chooseFile,
  readCatalog,
  readWorkflow
} = require('./editor_ui_files.cjs');
const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const diagnostics = new WeakMap();
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
test.beforeEach(async ({page}) => {
  const observed = {pageErrors: [], requestFailures: []};
  diagnostics.set(page, observed);
  page.on('pageerror', error => observed.pageErrors.push(error.message));
  page.on('requestfailed', request => {
    const url = new URL(request.url());
    if (url.hostname === '127.0.0.1') observed.requestFailures.push({
      path: url.pathname, method: request.method(), error: request.failure()?.errorText
    });
  });
});
test.afterEach(async ({page}, info) => {
  if (info.status === info.expectedStatus) return;
  const documentState = await page.evaluate(() => ({
    readyState: document.readyState,
    scripts: Array.from(document.scripts, script => script.src ? new URL(script.src).pathname : null).filter(Boolean),
    catalogueStatus: document.getElementById('file-list-status')?.textContent,
    fileCount: document.querySelectorAll('#file-list .file-item').length,
    placeholder: document.getElementById('placeholder-area')?.textContent
  })).catch(() => null);
  await info.attach('workflow-browser-diagnostics', {
    body: Buffer.from(JSON.stringify({...diagnostics.get(page), documentState}, null, 2)),
    contentType: 'application/json'
  });
});
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  expect((await page.evaluate(() => scriptNekoApi.result('/__fixture_workflow', {
    method: 'POST',
    json: {}
  }))).fixture).toBe(true);
  await page.goto(origin + '/editor/WorkflowFixture/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
}
async function menu(page, key = 'a.json') {
  if ((await page.locator('#mobile-files-toggle').getAttribute('aria-expanded')) !== 'true') await page.locator('#mobile-files-toggle').click();
  await page.locator('#file-list .file-item').filter({
    hasText: key
  }).locator('.fl-menu-btn').click();
  await expect(page.locator('#assign-dropdown')).toHaveClass(/show/);
}
const options = page => page.locator('#assign-dropdown .assign-opt');
async function setStatus(page, fileKey, status) {
  const file = (await readCatalog(page)).find(row => row.file_key === fileKey);
  return page.evaluate(async ({
    file,
    status
  }) => {
    const before = await scriptNekoTestHTTP.request(`/documents/${encodeURIComponent(file.document_id)}/workflow`);
    return scriptNekoTestHTTP.request(`/documents/${before.workflow.document_id}/workflow`, 'PATCH', {
      status,
      revision: before.workflow.revision,
      operation_id: scriptNekoApi.operationId()
    });
  }, {
    file,
    status
  });
}
test('assignment follows translator proofreader editor with global ranks and inactive accounts excluded', async ({
  page
}, info) => {
  await start(page);
  for (const [stage, role] of [['untranslated', 'translator'], ['translated', 'proofreader'], ['edited', 'editor']]) {
    expect((await setStatus(page, 'a.json', stage)).success).toBe(true);
    await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
    await menu(page);
    await expect(options(page)).toHaveCount(stage === 'untranslated' ? 1 : 2); // previous owner may be removed
    await expect(options(page).filter({
      hasText: `Workflow ${role}`
    })).toHaveCount(1);
    await expect(page.locator('#assign-dropdown')).not.toContainText('Workflow inactive');
    await options(page).filter({
      hasText: `Workflow ${role}`
    }).click();
    await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
    await expect(page.locator('#file-list .file-item').filter({
      hasText: 'a.json'
    }).locator('.fl-assignee')).toHaveAttribute('title', `Workflow ${role}`);
  }
  await menu(page);
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'light'));
  expect(await page.locator('#assign-dropdown').evaluate(el => el.getBoundingClientRect().right <= innerWidth)).toBe(true);
  await expect(page.locator('#ed-toast')).not.toHaveClass(/show/);
  await page.screenshot({
    animations: 'disabled',
    path: info.outputPath('assignment-mobile-light.png')
  });
  await options(page).filter({
    hasText: 'Unassign'
  }).click();
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
  await menu(page);
  await expect(options(page)).toHaveCount(1);
});
test('assignment load and write errors allow retry and block duplicate writes', async ({
  page
}) => {
  await start(page);
  await page.route('**/documents/*/workflow', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic load failure'
    }
  }), {
    times: 1
  });
  await menu(page);
  await expect(page.locator('#assign-dropdown')).toContainText('Synthetic load failure');
  await page.locator('#assign-dropdown button').click();
  await expect(options(page)).toHaveCount(1);
  let release,
    held,
    requests = 0;
  await page.route('**/documents/*/workflow', async route => {
    requests++;
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      status: 403,
      json: {
        success: false,
        error: 'Membership changed'
      }
    });
  }, {
    times: 1
  });
  await options(page).first().click();
  await expect.poll(() => held).toBe(true);
  await options(page).first().dispatchEvent('click');
  expect(requests).toBe(1);
  await expect(page.locator('#assign-dropdown')).toHaveAttribute('aria-busy', 'true');
  release();
  await expect(page.locator('#assign-dropdown')).not.toHaveAttribute('aria-busy');
  await expect(page.locator('#assign-dropdown')).toHaveClass(/show/);
  await options(page).first().click();
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
});
test('late assignment read and write cannot replace or close a newer menu', async ({
  page
}) => {
  await start(page);
  let held, release;
  await page.route('**/documents/*/workflow', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.locator('#mobile-files-toggle').click();
  await page.evaluate(() => {
    window.oldMenu = ScriptNekoEditor.actions.openFileAssignment(new Event('click'), 'a.json');
  });
  await expect.poll(() => held).toBe(true);
  await page.keyboard.press('Escape');
  await setStatus(page, "Bob's.json", 'edited');
  await page.evaluate(() => ScriptNekoEditor.actions.refreshFiles());
  await menu(page, "Bob's.json");
  await expect(options(page)).toContainText(['Workflow editor']);
  release();
  await page.evaluate(() => window.oldMenu);
  await expect(options(page)).toContainText(['Workflow editor']);
  held = false;
  await page.route('**/documents/*/workflow', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  const oldAssignment = page.waitForResponse(response => response.url().endsWith('/workflow') && response.request().method() === 'PATCH');
  await options(page).filter({
    hasText: 'Workflow editor'
  }).click();
  await expect.poll(() => held).toBe(true);
  await page.evaluate(() => ScriptNekoEditor.actions.closeFileAssignment());
  await menu(page);
  await expect(options(page)).toContainText(['Workflow translator']);
  release();
  await oldAssignment;
  await expect(page.locator('#assign-dropdown')).toHaveClass(/show/);
  await expect(options(page)).toContainText(['Workflow translator']);
});
test('failed or conflicting advance keeps current dialogue and successful retry moves once', async ({
  page
}) => {
  await start(page);
  await expect(page.locator('#btn-forward')).toBeVisible();
  for (const status of [503, 409]) {
    await page.route('**/api/v1/projects/*/documents/*/entries/*', route => route.fulfill({
      status,
      json: {
        success: false,
        error: 'Synthetic write failure'
      }
    }), {
      times: 1
    });
    expect(await page.evaluate(async () => {
      await ScriptNekoEditor.actions.advancePipeline();
      return scriptNekoTestHTTP.index();
    })).toBe(0);
    await expect(page.locator('#pipeline-select')).toHaveValue('untranslated');
    await expect(page.locator('#btn-forward')).toBeEnabled();
  }
  await page.locator('#btn-forward').click();
  await expect.poll(() => page.evaluate(() => scriptNekoTestHTTP.index())).toBe(1);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.entries())[0].entry_status)).toBe('translated');
});
test('late file status writes do not change newly selected file or leave controls disabled after returning', async ({
  page
}) => {
  await start(page);
  let held, release;
  await page.route('**/documents/*/workflow', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldStatus = ScriptNekoEditor.actions.setPipelineStatus('file:approved');
  });
  await expect.poll(() => held).toBe(true);
  await expect(page.locator('#pipeline-select')).toBeDisabled();
  await chooseFile(page, "Bob's.json");
  release();
  await page.evaluate(() => window.oldStatus);
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.file()).pipeline_status)).toBe('untranslated');
  await expect(page.locator('#pipeline-select')).toBeEnabled();
  held = false;
  await page.route('**/documents/*/workflow', async route => {
    held = true;
    await new Promise(r => release = r);
    await route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic failure'
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(() => {
    window.oldStatus = ScriptNekoEditor.actions.setPipelineStatus('file:approved');
  });
  await expect.poll(() => held).toBe(true);
  await chooseFile(page, 'a.json');
  await chooseFile(page, "Bob's.json");
  await expect(page.locator('#pipeline-select')).toBeDisabled();
  release();
  await page.evaluate(() => window.oldStatus);
  await expect(page.locator('#pipeline-select')).toBeEnabled();
});
test('late entry advance cannot move a different dialogue', async ({
  page
}) => {
  await start(page);
  await expect(page.locator('#src-ta')).toHaveText('a.json line 0');
  const [first, second] = await page.evaluate(() => scriptNekoTestHTTP.entries());
  // Return to the first of two entries while waiting. A spurious nextDialogue()
  // would actually move the selection here, unlike on the last entry.
  await page.locator('#btn-next').click();
  await expect(page.locator('#src-ta')).toHaveText('a.json line 1');
  await expect(page.locator('#btn-forward')).toBeVisible();
  await expect(page.locator('#btn-forward')).toBeEnabled();
  const release = Promise.withResolvers();
  const writes = [];
  await page.route(`**/api/v1/projects/*/documents/${second.document_id}/entries/${second.id}`, async route => {
    if (route.request().method() !== 'PATCH') return route.fallback();
    const response = await route.fetch();
    writes.push({status: response.status(), changes: route.request().postDataJSON().changes});
    await release.promise;
    await route.fulfill({response});
  });
  try {
    await page.evaluate(() => {
      window.oldAdvance = ScriptNekoEditor.actions.advancePipeline();
    });
    await expect.poll(() => writes.length).toBe(1);
    expect(writes[0]).toEqual({status: 200, changes: {entry_status: 'translated'}});
    await page.locator('#btn-prev').click();
    await expect(page.locator('#src-ta')).toHaveText('a.json line 0');
  } finally {
    release.resolve();
  }
  await page.evaluate(() => window.oldAdvance);
  expect(writes).toHaveLength(1);
  expect(await page.evaluate(() => scriptNekoTestHTTP.index())).toBe(0);
  await expect(page.locator('#pipeline-select')).toHaveValue('untranslated');
  const statuses = await page.evaluate(async () => (await scriptNekoTestHTTP.entries())
    .map(entry => [entry.id, entry.entry_status]));
  expect(statuses).toEqual([[first.id, 'untranslated'], [second.id, 'translated']]);
});
test('lost file status acknowledgement retries the original operation once', async ({
  page
}) => {
  await start(page);
  const before = await readWorkflow(page);
  let sent;
  await page.route('**/documents/*/workflow', async route => {
    sent = route.request().postDataJSON();
    expect((await route.fetch()).status()).toBe(200);
    await route.abort('failed');
  }, {
    times: 1
  });
  expect(await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('file:translated'))).toBe(false);
  await expect(page.locator('#workflow-status-error')).toHaveCount(1);
  const retry = page.waitForRequest(r => r.url().endsWith('/workflow') && r.method() === 'PATCH');
  expect(await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('file:translated'))).toBe(true);
  expect((await retry).postDataJSON()).toEqual(sent);
  const after = await readWorkflow(page);
  expect(after.workflow.revision).toBe(before.workflow.revision + 1);
  expect(after.workflow.pipeline_status).toBe('translated');
  await expect(page.locator('#workflow-status-error')).toHaveCount(0);
});
test('lost assignment acknowledgement retries once and updates current file revision', async ({
  page
}) => {
  await start(page);
  await menu(page);
  await expect(options(page)).toHaveCount(1);
  const before = (await readWorkflow(page)).workflow.revision;
  let sent;
  await page.route('**/documents/*/workflow', async route => {
    sent = route.request().postDataJSON();
    expect((await route.fetch()).status()).toBe(200);
    await route.abort('failed');
  }, {
    times: 1
  });
  await options(page).first().click();
  await expect(page.locator('#assign-dropdown .workflow-error')).toHaveCount(1);
  const retry = page.waitForRequest(r => r.url().endsWith('/workflow') && r.method() === 'PATCH');
  await options(page).first().click();
  expect((await retry).postDataJSON()).toEqual(sent);
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.file()).workflow_revision)).toBe(before + 1);
  expect(await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('file:approved'))).toBe(true);
  const after = await readWorkflow(page);
  expect(after.workflow.revision).toBe(before + 2);
  expect(after.workflow.assigned_to.user_id).toBe(sent.user_id);
});
test('stale status and assignment cannot overwrite a newer workflow without explicit reload', async ({
  page
}) => {
  await start(page);
  expect((await setStatus(page, 'a.json', 'approved')).success).toBe(true);
  expect(await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('file:translated'))).toBe(false);
  const before = await readWorkflow(page);
  expect(before.workflow.pipeline_status).toBe('approved');
  await expect(page.locator('#workflow-status-error')).toBeVisible();
  await page.locator('#workflow-status-error button').click();
  await expect(page.locator('#workflow-status-error')).toHaveCount(0);
  await expect(page.locator('#pipeline-select')).toBeEnabled();
  expect(await page.evaluate(() => ScriptNekoEditor.actions.setPipelineStatus('file:untranslated'))).toBe(true);
  await menu(page);
  await expect(options(page)).toHaveCount(1);
  expect((await setStatus(page, 'a.json', 'edited')).success).toBe(true);
  await options(page).filter({
    hasText: 'Workflow translator'
  }).click();
  await expect(page.locator('#assign-dropdown .workflow-error')).toHaveCount(1);
  expect((await readWorkflow(page)).workflow.assigned_to).toBeNull();
  await page.locator('#assign-dropdown .workflow-error button').click();
  await expect(options(page)).toHaveCount(1);
  await expect(options(page)).toContainText(['Workflow editor']);
  await options(page).first().click();
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
});
for (const width of [390, 1280]) test(`assignment keyboard opens selects and restores file trigger at ${width}px`, async ({
  page
}, info) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  if (width === 390) await page.locator('#mobile-files-toggle').click();
  const trigger = page.locator('#file-list .file-item').filter({
    hasText: "Bob's.json"
  }).locator('.fl-menu-btn');
  await expect(trigger).toBeVisible();
  await expect(trigger).toHaveAccessibleName("Assign file: Bob's.json");
  await trigger.locator('../..').focus();
  await page.keyboard.press('Tab');
  await expect(trigger).toBeFocused();
  await trigger.press('Enter');
  await expect(options(page)).toHaveCount(1);
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
  await expect(options(page).first()).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
  await expect(trigger).toBeFocused();
  await trigger.press('Space');
  await expect(options(page)).toHaveCount(1);
  await expect(options(page).first()).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
  await expect(trigger).toBeFocused();
  expect(await page.evaluate(async () => (await scriptNekoTestHTTP.file()).file_key)).toBe('a.json');
  await expect(trigger.locator('..').locator('.fl-assignee')).toHaveAttribute('title', 'Workflow translator');
  await trigger.press('Enter');
  await expect(options(page)).toHaveCount(2);
  await expect(options(page).first()).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(options(page).filter({
    hasText: 'Unassign'
  })).toBeFocused();
  await page.screenshot({
    path: info.outputPath('assignment-keyboard.png'),
    animations: 'disabled'
  });
  await page.keyboard.press('Space');
  await expect(page.locator('#assign-dropdown')).not.toHaveClass(/show/);
  await expect(trigger.locator('..').locator('.fl-assignee')).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await expect(trigger).toHaveAttribute('aria-expanded', 'false');
});

test('choosing the active file waits for its own foreground selection event', async ({page}) => {
  await page.setContent(`<body data-v3-tab="editor"><div id="file-list">
    <button class="file-item" aria-pressed="true">a.json</button>
  </div></body>`);
  await page.evaluate(() => {
    const row = document.querySelector('#file-list button');
    row.onclick = () => {
      const publish = (name, background) =>
        document.dispatchEvent(new CustomEvent('editor:file-selected', {detail: {name, background}}));
      publish('a.json', true);
      publish("Bob's.json", false);
      row.dataset.completedEarly = String(window.scriptNekoFileSelectionProbe.finished);
      publish('a.json', false);
    };
  });
  await chooseFile(page, 'a.json');
  await expect(page.locator('#file-list button')).toHaveAttribute('data-completed-early', 'false');
});
