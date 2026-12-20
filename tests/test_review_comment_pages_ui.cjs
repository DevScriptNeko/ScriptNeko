"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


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
const nav = page => page.locator('#review-comments-pages');
const btn = (page, key) => nav(page).locator(`[data-review-page="${key}"]`);
const cards = page => page.locator('#review-comments .review-discussion-item');
async function start(page, path = '/') {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.fallback() : r.abort());
  // Authenticate without starting and immediately unloading a project editor.
  expect((await page.request.get(origin + '/__fixture_login', {maxRedirects: 0})).status()).toBe(302);
  await page.goto(origin + path);
  const fixture = await page.evaluate(() => scriptNekoApi.request('/__fixture_review_comment_pages', {
    json: {}
  }));
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), fixture.folder);
  await page.locator('#target-0').focus();
  await expect(cards(page)).toHaveCount(3);
  const urls = await page.evaluate(() => reviewDataCache.map(row => `/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${row.entry_id}/review`));
  return {
    ...fixture,
    urls
  };
}
async function loadLastPage(page, url, action) {
  const [response] = await Promise.all([
    page.waitForResponse(response => {
      const target = new URL(response.url());
      return response.request().method() === 'GET' && target.origin === origin &&
        target.pathname === url + '/comments' && target.searchParams.get('offset') === 'last';
    }),
    action()
  ]);
  expect(response.status()).toBe(200);
  await response.finished();
  await expect(page.locator('#review-comments')).toHaveAttribute('aria-busy', 'false');
}
async function post(page, url, text) {
  return page.evaluate(({
    url,
    text
  }) => scriptNekoApi.request(url + '/comments', {
    json: {
      text,
      operation_id: scriptNekoApi.operationId()
    }
  }), {
    url,
    text
  });
}
for (const path of ['/', '/translator/Fixture/']) test('review pages, global total, mobile and delete clamp ' + path, async ({
  page
}, info) => {
  const reads = [];
  await handleDialogs(page, d => d.accept());
  await page.route(/\/review\/comments\?/, async route => {
    const response = await route.fetch();
    reads.push(await response.json());
    await route.fulfill({
      response
    });
  });
  const {
    urls
  } = await start(page, path);
  await expect(nav(page)).toContainText('201–203 of 203 comments');
  for (const mode of ['light', 'dark']) for (const width of [320, 844]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    expect(await page.locator('.review-discussion').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    const body = page.locator('#review-comments .review-comment-body').last();
    expect((await body.boundingBox()).height).toBeLessThan(350);
    await body.focus();
    await body.press('End');
    await expect.poll(() => body.evaluate(el => el.scrollTop)).toBeGreaterThan(0);
    await nav(page).scrollIntoViewIfNeeded();
    if (width === 320) await page.screenshot({
      path: info.outputPath('review-pages-' + mode + '.png'),
      animations: 'disabled'
    });
  }
  await expect(page.locator('#review-comments literal')).toHaveCount(0);
  await btn(page, 'first').click();
  await expect(cards(page)).toHaveCount(20);
  await btn(page, 'next').focus();
  await btn(page, 'next').press('Enter');
  await expect(nav(page)).toContainText('21–40 of 203 comments');
  await expect(btn(page, 'next')).toBeFocused();
  await page.locator('#review-comment-input').fill('Draft on older page');
  await post(page, urls[0], 'Concurrent review');
  await page.locator('#review-discussion-refresh').click();
  await expect(nav(page)).toContainText('21–40 of 204 comments');
  await expect(page.locator('#review-comment-input')).toHaveValue('Draft on older page');
  await btn(page, 'last').click();
  await expect(cards(page)).toHaveCount(4);
  for (let remaining = 3; remaining >= 0; remaining--) {
    await cards(page).first().getByRole('button').focus();
    await cards(page).first().getByRole('button').press('Enter');
    await expect(nav(page)).toContainText(remaining ? `201–${200 + remaining} of ${200 + remaining} comments` : '181–200 of 200 comments');
  }
  await expect(cards(page)).toHaveCount(20);
  await expect(page.locator('#review-comment-input')).toHaveValue('Draft on older page');
  await expect(cards(page).first().getByRole('button')).toBeFocused();
  for (const result of reads) {
    expect(result.limit).toBe(20);
    expect(result.comments.length).toBeLessThanOrEqual(20);
  }
});
test('review page failures and delayed reads preserve drafts across entries', async ({
  page
}) => {
  const {
    urls
  } = await start(page);
  let release,
    held = false;
  await page.locator('#review-comment-input').fill('Draft A');
  await page.route(origin + urls[0] + '/comments?*', route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Review unavailable'
    }
  }), {
    times: 1
  });
  await page.locator('#review-discussion-refresh').click();
  await expect(page.locator('#review-comments')).toContainText('Review unavailable');
  await expect(nav(page)).toBeEmpty();
  await expect(page.locator('#review-comment-input')).toHaveValue('Draft A');
  await loadLastPage(page, urls[0], () => page.locator('#review-comments').getByRole('button').click());
  await expect(cards(page)).toHaveCount(3);
  try {
    await page.route(origin + urls[0] + '/comments?*', async route => {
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
      resetReviewDiscussion();
      window.oldReview = loadReviewExtras(reviewDataCache[0]);
    });
    await expect.poll(() => held).toBe(true);
    await page.locator('#target-1').focus();
    await expect(nav(page)).toContainText('0–0 of 0 comments');
    await page.locator('#review-comment-input').fill('Draft B');
    release();
    await page.evaluate(() => window.oldReview);
    await expect(cards(page)).toHaveCount(0);
    await expect(page.locator('#review-comment-input')).toHaveValue('Draft B');
    await page.locator('#target-0').focus();
    await expect(page.locator('#review-comment-input')).toHaveValue('Draft A');
  } finally {
    release?.();
  }
});
test('review receipt locates older saved page and deleted receipt stays deleted', async ({
  page
}) => {
  const {
    urls
  } = await start(page);
  const bodies = [];
  let saved;
  await page.route(origin + urls[0] + '/comments', async route => {
    if (route.request().method() !== 'POST') return route.fallback();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    saved = await response.json();
    if (bodies.length === 1) await route.abort('failed');else await route.fulfill({
      response
    });
  });
  await page.locator('#review-comment-input').fill('Uncertain <saved>');
  await page.locator('#review-comment-submit').click();
  await expect(page.locator('#review-comment-status')).toContainText('Could not reach');
  const identity = saved.comment_id;
  // Other writers use the API without changing the UI's uncertain operation.
  await page.unroute(origin + urls[0] + '/comments');
  await page.evaluate(async url => {
    for (let i = 0; i < 22; i++) await scriptNekoApi.request(url + '/comments', {
      json: {
        text: 'Later ' + i,
        operation_id: scriptNekoApi.operationId()
      }
    });
  }, urls[0]);
  await page.route(origin + urls[0] + '/comments', async route => {
    bodies.push(route.request().postDataJSON());
    await route.fallback();
  }, {
    times: 1
  });
  await page.locator('#review-comment-submit').click();
  await expect(nav(page)).toContainText('201–220 of 226 comments');
  await expect(page.locator(`[data-comment-id="${identity}"]`)).toBeFocused();
  await expect(page.locator('#review-comment-input')).toHaveValue('');
  expect(bodies[0]).toEqual(bodies[1]);
  await expect(page.locator('#review-comments saved')).toHaveCount(0);
  const deletedBodies = [];
  let deleted;
  await page.route(origin + urls[0] + '/comments', async route => {
    deletedBodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    deleted = await response.json();
    if (deletedBodies.length === 1) await route.abort('failed');else await route.fulfill({
      response
    });
  });
  await page.locator('#review-comment-input').fill('Saved then deleted');
  await page.locator('#review-comment-submit').click();
  await expect(page.locator('#review-comment-status')).toContainText('Could not reach');
  await page.evaluate(({
    url,
    id
  }) => scriptNekoApi.request(url + '/comments/' + id, {
    method: 'DELETE'
  }), {
    url: urls[0],
    id: deleted.comment_id
  });
  await page.locator('#review-comment-submit').click();
  await expect(page.locator('#review-comment-status')).toContainText('no longer available');
  await expect(nav(page)).toContainText('221–226 of 226 comments');
  expect(deletedBodies[0]).toEqual(deletedBodies[1]);
  expect((await page.request.get(origin + urls[0] + `/comments?around=${deleted.comment_id}`)).status()).toBe(404);
  await expect(page.locator('#review-comments')).not.toContainText('Saved then deleted');
});
test('late review POST does not replace the page chosen after A to B to A', async ({
  page
}) => {
  const {
    urls
  } = await start(page);
  let release,
    held = false;
  try {
    await page.route(origin + urls[0] + '/comments', async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(r => release = r);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.locator('#review-comment-input').fill('Delayed ACK');
    await page.locator('#review-comment-submit').click();
    await expect.poll(() => held).toBe(true);
    await page.locator('#target-1').focus();
    await page.locator('#review-comment-input').fill('Keep B');
    // Keep the POST held while the new visit to A loads its own last page.
    await loadLastPage(page, urls[0], () => page.locator('#target-0').focus());
    await expect(nav(page)).toContainText('201–204 of 204 comments');
    await btn(page, 'first').click();
    await expect(nav(page)).toContainText('1–20 of 204 comments');
    release();
    await expect(page.locator('#review-comment-status')).toContainText('Comment saved.');
    await expect(nav(page)).toContainText('1–20 of 204 comments');
    await expect(cards(page)).toHaveCount(20);
    await page.locator('#target-1').focus();
    await expect(page.locator('#review-comment-input')).toHaveValue('Keep B');
  } finally {
    release?.();
  }
});
