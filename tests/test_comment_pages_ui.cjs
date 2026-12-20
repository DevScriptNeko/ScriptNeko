"use strict";

const {
  test,
  expect
} = require('./editor_ui_transport.cjs');
const origin = 'http://127.0.0.1:20136';
const nav = page => page.locator('.comments-pagination');
const button = (page, key) => nav(page).locator(`[data-comment-page="${key}"]`);
const cards = page => page.locator('#comments-list .comment-card');
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.fallback() : r.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.request('/__fixture_comment_pages', {
    json: {}
  }));
  expect(fixture.folder).toBeTruthy();
  await page.evaluate(fixture => {
    localStorage.setItem(`editor_comments_seen_${fixture.folder}_${fixture.entries[0].id}`, fixture.legacy_seen);
  }, fixture);
  await page.goto(origin + `/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.current())?.unit_id)).toBe('1');
  await expect(cards(page)).toHaveCount(3);
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  return fixture;
}
test('comment pages keep global unread metadata, ignore unowned timestamps and work on mobile', async ({
  page
}, info) => {
  const reads = [];
  await page.route(/\/entries\/\d+\/comments\?/, async route => {
    const response = await route.fetch();
    reads.push(await response.json());
    await route.fulfill({
      response
    });
  });
  const fixture = await start(page),
    id = fixture.entries[0].id;
  await expect(page.locator('#comments-count')).toHaveText('203');
  await expect(page.locator('#comments-count')).toHaveClass(/badge-unread/);
  expect(await page.evaluate(({
    folder,
    id
  }) => localStorage.getItem(`editor_comments_seen_id_${folder}_${id}`), {
    folder: fixture.folder,
    id
  })).toBe(null);
  await page.evaluate(() => ScriptNekoEditor.actions.switchV2Tab('comments'));
  await expect(nav(page)).toContainText('201–203 of 203 comments');
  for (const mode of ['light', 'dark']) for (const width of [320, 844]) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
    expect(await page.locator('#v2-pane-comments').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    // A global three-digit count must stay on one line even in the narrow tab.
    expect(await page.locator('#comments-count').evaluate(el => {
      const range = document.createRange();
      range.selectNodeContents(el);
      return range.getClientRects().length;
    })).toBe(1);
    const long = page.locator('#comments-list .comment-body').last();
    expect((await long.boundingBox()).height).toBeLessThan(350);
    await long.focus();
    await long.press('End');
    await expect.poll(() => long.evaluate(el => el.scrollTop)).toBeGreaterThan(0);
    await button(page, 'first').scrollIntoViewIfNeeded();
    if (width === 320) await page.screenshot({
      path: info.outputPath('comments-' + mode + '.png'),
      animations: 'disabled'
    });
  }
  await expect(page.locator('#comments-list literal')).toHaveCount(0);
  await button(page, 'first').click();
  await expect(cards(page)).toHaveCount(20);
  await button(page, 'next').focus();
  await button(page, 'next').press('Enter');
  await expect(nav(page)).toContainText('21–40 of 203 comments');
  await expect(button(page, 'next')).toBeFocused();
  await page.locator('#comment-input').fill('Draft A');
  await page.evaluate(async id => {
    await scriptNekoTestHTTP.request(`/entries/${id}/comments`, 'POST', {
      text: 'New same-day comment',
      operation_id: scriptNekoApi.operationId()
    });
    await ScriptNekoEditor.actions.refreshComments(id);
  }, id);
  await expect(nav(page)).toContainText('21–40 of 204 comments');
  await expect(page.locator('#comments-count')).toHaveText('204');
  await expect(page.locator('#comments-count')).toHaveClass(/badge-unread/);
  await expect(page.locator('#comment-input')).toHaveValue('Draft A');
  const unreadColor = await page.locator('#comments-count').evaluate(el => getComputedStyle(el).backgroundColor);
  await page.evaluate(() => ScriptNekoEditor.actions.markCommentsSeen());
  await expect(page.locator('#comments-count')).not.toHaveClass(/badge-unread/);
  expect(await page.locator('#comments-count').evaluate(el => getComputedStyle(el).backgroundColor)).not.toBe(unreadColor);
  await page.locator('#comments-list .dlg-ref-link').first().press('Enter');
  await expect.poll(() => page.evaluate(async () => (await scriptNekoTestHTTP.current())?.unit_id)).toBe('2');
  await expect(page.locator('#comment-input')).toHaveValue('');
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(0));
  await expect(page.locator('#comment-input')).toHaveValue('Draft A');
  await expect(nav(page)).toContainText('201–204 of 204 comments');
  expect(await page.evaluate(({
    folder,
    id
  }) => localStorage.getItem(`editor_comments_seen_${folder}_${id}`), {
    folder: fixture.folder,
    id
  })).toBe(fixture.legacy_seen);
  for (const result of reads) {
    expect(result.limit).toBe(20);
    expect(result.comments.length).toBeLessThanOrEqual(20);
  }
});
test('failed and delayed comment reads preserve draft and cannot acknowledge another dialogue', async ({
  page
}) => {
  const fixture = await start(page),
    id = fixture.entries[0].id;
  let release,
    held = false;
  await page.evaluate(() => ScriptNekoEditor.actions.switchV2Tab('comments'));
  await page.locator('#comment-input').fill('Retained A');
  await page.route(`**/entries/${id}/comments?*`, route => route.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Comment read failed'
    }
  }), {
    times: 1
  });
  await button(page, 'refresh').click();
  await expect(page.locator('#comments-list')).toHaveText('Comment read failed');
  await expect(page.locator('#comment-input')).toHaveValue('Retained A');
  await expect(page.locator('#comments-count')).toBeHidden();
  await button(page, 'retry').click();
  await expect(cards(page)).toHaveCount(3);
  try {
    await page.route(`**/entries/${id}/comments?*`, async route => {
      const response = await route.fetch();
      held = true;
      await new Promise(resolve => release = resolve);
      await route.fulfill({
        response
      });
    }, {
      times: 1
    });
    await page.evaluate(id => {
      window.oldComments = ScriptNekoEditor.actions.refreshComments(id, {
        offset: 0
      });
    }, id);
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => {
      scriptNekoTestDOM.selectIndex(1);
      ScriptNekoEditor.actions.markCommentsSeen();
    });
    await expect(nav(page)).toContainText('0–0 of 0 comments');
    await page.locator('#comment-input').fill('Draft B');
    release();
    await page.evaluate(() => window.oldComments);
    await expect(cards(page)).toHaveCount(0);
    await expect(page.locator('#comment-input')).toHaveValue('Draft B');
    await expect(page.locator('#comments-count')).toBeHidden();
    await page.evaluate(() => scriptNekoTestDOM.selectIndex(0));
    await expect(page.locator('#comment-input')).toHaveValue('Retained A');
    await expect(nav(page)).toContainText('201–203 of 203 comments');
  } finally {
    release?.();
  }
});
test('A to B to A protects a new form and lost comment acknowledgements locate the original saved row', async ({
  page
}) => {
  const fixture = await start(page),
    id = fixture.entries[0].id;
  let release,
    held = false;
  await page.evaluate(() => ScriptNekoEditor.actions.switchV2Tab('comments'));
  await page.locator('#comment-input').fill('Old A draft');
  try {
    await page.route(`**/entries/${id}/comments`, async route => {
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
      window.oldCommentWrite = ScriptNekoEditor.actions.postComment();
    });
    await expect.poll(() => held).toBe(true);
    await page.evaluate(() => scriptNekoTestDOM.selectIndex(1));
    await page.locator('#comment-input').fill('Draft B');
    await page.evaluate(() => scriptNekoTestDOM.selectIndex(0));
    await page.locator('#comment-input').fill('New A <literal> @all');
    release();
    await page.evaluate(() => window.oldCommentWrite);
    await expect(page.locator('#comment-input')).toHaveValue('New A <literal> @all');
  } finally {
    release?.();
  }
  const operations = [];
  await page.route(`**/entries/${id}/comments`, async route => {
    operations.push(route.request().postDataJSON().operation_id);
    const response = await route.fetch();
    if (operations.length === 1) return route.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Lost comment acknowledgement'
      }
    });
    await route.fulfill({
      response
    });
  });
  await page.evaluate(() => ScriptNekoEditor.actions.postComment());
  await expect(page.locator('#comment-input')).toHaveValue('New A <literal> @all');
  await page.evaluate(async id => {
    for (let i = 0; i < 22; i++) await scriptNekoTestHTTP.request(`/entries/${id}/comments`, 'POST', {
      text: 'Later ' + i,
      operation_id: scriptNekoApi.operationId()
    });
    scriptNekoTestDOM.selectIndex(1);
  }, id);
  await expect(page.locator('#comment-input')).toHaveValue('Draft B');
  await page.evaluate(() => scriptNekoTestDOM.selectIndex(0));
  await expect(page.locator('#comment-input')).toHaveValue('New A <literal> @all');
  await page.evaluate(() => ScriptNekoEditor.actions.postComment());
  expect(operations.at(-1)).toBe(operations[0]);
  await expect(nav(page)).toContainText('201–220 of 227 comments');
  await expect(page.locator('#comment-input')).toHaveValue('');
  const own = cards(page).filter({
    hasText: 'New A <literal> @all'
  });
  await expect(own).toHaveCount(1);
  await expect(own).toBeFocused();
  await expect(page.locator('#comments-list literal')).toHaveCount(0);
  await expect(page.locator('#comments-count')).toHaveText('227');
});
test('failed local acknowledgement keeps the unread badge and retry preserves original folder markers', async ({
  page
}) => {
  const fixture = await start(page),
    id = fixture.entries[0].id;
  await page.evaluate(() => {
    window.readMarkerSet = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('scriptneko:comment-reads:')) throw Error('Synthetic quota');
      return window.readMarkerSet.call(this, key, value);
    };
  });
  await page.evaluate(() => ScriptNekoEditor.actions.markCommentsSeen());
  await expect(page.locator('#comments-count')).toHaveClass(/badge-unread/);
  await page.evaluate(() => Storage.prototype.setItem = window.readMarkerSet);
  await page.evaluate(() => ScriptNekoEditor.actions.markCommentsSeen());
  await expect(page.locator('#comments-count')).not.toHaveClass(/badge-unread/);
  await page.reload();
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => scriptNekoTransportProbe.socket().disconnect());
  await expect(page.locator('#comments-count')).not.toHaveClass(/badge-unread/);
  expect(await page.evaluate(({
    folder,
    id
  }) => localStorage.getItem(`editor_comments_seen_${folder}_${id}`), {
    folder: fixture.folder,
    id
  })).toBe(fixture.legacy_seen);
});
