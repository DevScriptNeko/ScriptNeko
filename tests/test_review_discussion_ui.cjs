"use strict";


const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const {
  installProjectFixtures
} = require('./project_identity_ui_helpers.cjs');
test.beforeEach(async ({
  page
}) => installProjectFixtures(page));
const origin = 'http://127.0.0.1:20136';
const pattern = '**/api/v1/projects/*/documents/*/entries/*/review/*';
async function start(page, path = '/') {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  // Authenticate without starting and immediately unloading a project editor.
  expect((await page.request.get(origin + '/__fixture_login', {maxRedirects: 0})).status()).toBe(302);
  await page.goto(origin + path);
  await page.waitForFunction(() => typeof openReviewEditor === 'function');
  await page.evaluate(async () => openReviewEditor('Fixture/dialogue.json', await fixtureReviewDestination('Fixture/dialogue.json')));
  await expect(page.locator('#target-0')).toBeVisible();
  await page.locator('#target-0').focus();
  await expect(page.locator('#review-comment-input')).toBeEnabled();
  await expect(page.locator('#review-comments')).toHaveAttribute('aria-busy', 'false');
  return page.evaluate(() => reviewDataCache.map(row => '/api/v1/projects/' + row.project_id + '/documents/' + row.document_id + '/entries/' + row.entry_id + '/review'));
}
async function deleteComment(page, item, url, id) {
  await item.getByRole('button').click();
  const dialog = page.locator('.sn-confirm-dialog[open]');
  await expect(dialog.locator('#sn-confirm-message')).toHaveText('Delete this comment?');
  // Even a lost DELETE acknowledgement triggers a fresh read of this entry.
  const [, refreshed] = await Promise.all([
    page.waitForRequest(request => request.method() === 'DELETE' && request.url() === origin + url + '/comments/' + id),
    page.waitForResponse(response => response.request().method() === 'GET' && response.url().startsWith(origin + url + '/comments?')),
    dialog.getByRole('button', {name:'Confirm', exact:true}).click()
  ]);
  expect(refreshed.status()).toBe(200);
  await refreshed.finished();
  await expect(page.locator('#review-comments')).toHaveAttribute('aria-busy', 'false');
}
for (const path of ['/', '/translator/Fixture/']) test('review discussion is usable on mobile ' + path, async ({
  page
}, testInfo) => {
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const urls = await start(page, path);
  const text = 'Review <literal> 日本語 ' + Date.now();
  await page.locator('#review-comment-input').fill(text);
  const commentsUrl = origin + urls[0] + '/comments';
  const [created, located] = await Promise.all([
    page.waitForResponse(response => response.request().method() === 'POST' && response.url() === commentsUrl),
    page.waitForResponse(response => response.request().method() === 'GET' &&
      response.url().startsWith(commentsUrl + '?') && new URL(response.url()).searchParams.has('around')),
    page.locator('#review-comment-submit').click()
  ]);
  expect(created.status()).toBe(200);
  const {comment_id} = await created.json();
  expect(located.status()).toBe(200);
  expect(new URL(located.url()).searchParams.get('around')).toBe(String(comment_id));
  await located.finished();
  await expect(page.locator('#review-comments')).toHaveAttribute('aria-busy', 'false');
  const item = page.locator('.review-discussion-item').filter({
    hasText: text
  });
  await expect(item).toBeVisible();
  await expect(item.locator('literal')).toHaveCount(0);
  await expect(page.locator('#review-comment-input')).toHaveValue('');
  const saved = await page.evaluate(() => {
    const row = reviewDataCache[0];
    return scriptNekoApi.request(`/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${row.entry_id}`, {
      method: 'PATCH',
      json: {
        changes: {
          target_text: 'History <literal> ' + Date.now()
        },
        expected_revision: row.revision,
        operation_id: scriptNekoApi.operationId()
      }
    });
  });
  expect(saved.success).toBe(true);
  await page.locator('#review-discussion-refresh').click();
  await page.locator('.review-discussion summary').click();
  await expect(page.locator('#review-history')).toContainText('History <literal>');
  for (const theme of ['light', 'dark']) {
    await page.evaluate(theme => document.documentElement.setAttribute('data-theme', theme), theme);
    await page.locator('.review-discussion').scrollIntoViewIfNeeded();
    expect(await page.locator('.review-discussion').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await page.screenshot({
      path: testInfo.outputPath('review-' + theme + '.png')
    });
  }
  await deleteComment(page, item, urls[0], comment_id);
  await expect(item).toHaveCount(0);
  const comments = await (await page.request.get(origin + urls[0] + '/comments')).json();
  expect(comments.comments.some(c => c.comment_text === text)).toBe(false);
  expect(errors).toEqual([]);
});
test('review keeps per-entry drafts and retries uncertain creation without duplication', async ({
  page
}) => {
  const urls = await start(page);
  let entered, release;
  const reached = new Promise(r => entered = r),
    blocked = new Promise(r => release = r);
  const bodies = [];
  await page.route(pattern, async route => {
    if (route.request().method() !== 'POST') return route.continue();
    bodies.push(route.request().postDataJSON());
    if (bodies.length > 1) return route.continue();
    await route.fetch();
    entered();
    await blocked;
    await route.abort('failed');
  });
  const text = 'Uncertain review ' + Date.now();
  await page.locator('#review-comment-input').fill(text);
  await page.locator('#review-comment-submit').click();
  await reached;
  await expect(page.locator('#review-comment-submit')).toBeDisabled();
  await page.locator('#target-1').focus();
  await page.locator('#review-comment-input').fill('Second draft');
  release();
  await expect(page.locator('#review-comment-input')).toHaveValue('Second draft');
  await page.locator('#target-0').focus();
  await expect(page.locator('#review-comment-status')).toContainText('Could not reach');
  await expect(page.locator('#review-comment-input')).toHaveValue(text);
  await page.locator('#review-comment-submit').click();
  await expect(page.locator('#review-comment-input')).toHaveValue('');
  expect(bodies).toHaveLength(2);
  expect(bodies[0]).toEqual(bodies[1]);
  const comments = await (await page.request.get(origin + urls[0] + '/comments')).json();
  expect(comments.comments.filter(c => c.comment_text === text)).toHaveLength(1);
  await page.locator('#target-1').focus();
  await expect(page.locator('#review-comment-input')).toHaveValue('Second draft');
  await page.evaluate(() => closeReviewModal());
  await page.evaluate(async () => openReviewEditor('Fixture/dialogue.json', await fixtureReviewDestination('Fixture/dialogue.json')));
  await page.locator('#target-1').focus();
  await expect(page.locator('#review-comment-input')).toHaveValue('Second draft');
});
test('review discards late reads across entries and exposes read failure with retry', async ({
  page
}) => {
  const urls = await start(page);
  let release, entered;
  const blocked = new Promise(r => release = r),
    reached = new Promise(r => entered = r);
  await page.route(origin + urls[0] + '/comments?*', async route => {
    entered();
    await blocked;
    await route.fulfill({
      json: {
        success: true,
        comments: [{
          id: 999,
          comment_text: 'Late wrong entry',
          username: 'old',
          can_delete: false
        }]
      }
    });
  });
  await page.evaluate(() => {
    resetReviewDiscussion();
    window.oldReviewRead = loadReviewExtras(reviewDataCache[0]);
  });
  await reached;
  await page.route(origin + urls[1] + '/comments?*', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Synthetic read failure'
    }
  }));
  await page.locator('#target-1').focus();
  await expect(page.locator('#review-comments')).toContainText('Synthetic read failure');
  release();
  await page.evaluate(() => window.oldReviewRead);
  await expect(page.locator('#review-comments')).not.toContainText('Late wrong entry');
  await page.unroute(origin + urls[1] + '/comments?*');
  await page.locator('#review-comments').getByRole('button').click();
  await expect(page.locator('#review-comments')).not.toContainText('Synthetic read failure');
  await expect(page.locator('#review-comments')).not.toContainText('Late wrong entry');
});
test('review retries lost DELETE acknowledgment without restoring the deleted comment', async ({
  page
}) => {
  const urls = await start(page);
  const text = 'Delete retry ' + Date.now();
  const result = await page.evaluate(({
    url,
    text
  }) => scriptNekoApi.request(url + '/comments', {
    json: {
      text,
      operation_id: scriptNekoApi.operationId()
    }
  }), {
    url: urls[0],
    text
  });
  let deleted;
  await page.route(origin + urls[0] + '/comments/' + result.comment_id, async route => {
    const response = await route.fetch();
    deleted = response.status() === 200;
    await route.abort('failed');
  });
  await page.locator('#review-discussion-refresh').click();
  const item = page.locator('.review-discussion-item').filter({
    hasText: text
  });
  await expect(item).toBeVisible();
  await deleteComment(page, item, urls[0], result.comment_id);
  await expect(page.locator('#review-comment-status')).toContainText('Could not reach');
  expect(deleted).toBe(true);
  await expect(item).toHaveCount(0);
  await page.unroute(origin + urls[0] + '/comments/' + result.comment_id);
  const retry = await page.evaluate(url => scriptNekoApi.request(url, {
    method: 'DELETE'
  }), urls[0] + '/comments/' + result.comment_id);
  expect(retry).toEqual({
    success: true
  });
});
