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
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function setup(page, translator = false, width = 390) {
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await handleDialogs(page, dialog => dialog.accept());
  // Prepare the review without starting a temporary editor and interrupting its reads.
  const login = await page.request.get(origin + '/__fixture_login');
  expect(login.status()).toBe(200);
  const token = (await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const prepared = await page.request.post(origin + '/__fixture_review', {
    headers: {'X-CSRF-Token': token}, data: {}
  });
  expect(prepared.status()).toBe(200);
  const {folder} = await prepared.json();
  await page.goto(origin + (translator ? `/translator/${folder}/` : '/'));
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#target-0')).toBeVisible();
  return folder;
}
test('K06d review lost ACK and access denial retain the original command and newer draft across reload', async ({
  page
}) => {
  const folder = await setup(page),
    sent = [];
  let denied = true;
  await page.route('**/review-edits', async route => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      return route.abort();
    }
    if (denied) return route.fulfill({
      status: 403,
      json: {
        success: false,
        code: 'forbidden',
        error: 'Fixture review access denied'
      }
    });
    return route.continue();
  });
  await page.locator('#target-0').fill('Review original intent');
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#review-save-status')).toContainText('confirmation');
  await page.locator('#target-0').fill('Review newer draft');
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#review-save-status')).toContainText('Fixture review access denied');
  expect(sent[1]).toEqual(sent[0]);
  await page.reload();
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#target-0')).toHaveValue('Review newer draft');
  denied = false;
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#review-save-status')).toContainText('Newer edits');
  expect(sent[2]).toEqual(sent[0]);
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#target-0')).not.toHaveClass(/modified/);
  expect(sent[3].operation_id).not.toBe(sent[0].operation_id);
  expect(sent[3].edits[0].target_text).toBe('Review newer draft');
});
test('K06d review incomplete receipt keeps every draft until the original full receipt is recovered', async ({
  page
}) => {
  await setup(page);
  const sent = [];
  await page.route('**/review-edits', async route => {
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (sent.length === 1) {
      const body = await response.json();
      body.entries.pop();
      return route.fulfill({
        json: body
      });
    }
    return route.fulfill({
      response
    });
  });
  await page.locator('#target-0').fill('First receipt target');
  await page.locator('#target-1').fill('Second receipt target');
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#review-save-status')).toContainText('confirmation');
  for (const index of [0, 1]) await expect(page.locator('#target-' + index)).toHaveClass(/modified/);
  await page.locator('#btn-save-review').click();
  for (const index of [0, 1]) await expect(page.locator('#target-' + index)).not.toHaveClass(/modified/);
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
});
for (const width of [320,390,1280]) for (const translator of [false, true]) test(`review save uses v1 with literal text and clear target (${translator}) at ${width}px`, async ({
  page
}, info) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await setup(page, translator,width);
  await page.locator('#target-0').fill('Review <literal> 日本語');
  await page.locator('#target-1').fill('');
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#target-0')).not.toHaveClass(/modified/);
  expect(await page.evaluate(() => reviewDataCache[0].revision)).toBe(1);
  await expect(page.locator('#review-save-status')).toContainText('saved');
  const modal = page.locator('#review-modal .modal');
  expect(await modal.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  const bounds = await modal.boundingBox(),
    close = await page.locator('#review-modal .modal-close').boundingBox();
  expect(close.x + close.width).toBeLessThanOrEqual(bounds.x + bounds.width);
  expect(await page.locator('#review-save-status').evaluate(el => el.closest('.modal-header'))).toBeNull();
  await page.screenshot({
    path: info.outputPath('review-mobile-save.png')
  });
  const values = await page.evaluate(async () => {
    const result = await readReviewPages(currentReviewDocument);
    return result.data.map(row => row.target);
  });
  expect(values).toEqual(['Review <literal> 日本語', '']);
  expect(errors).toEqual([]);
});
test('lost ACK, reload and newer typing preserve exact retry then save the newer draft', async ({
  page
}) => {
  const folder = await setup(page);
  const sent = [];
  let lost = true;
  await page.route('**/review-edits', async route => {
    sent.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (lost) {
      lost = false;
      return route.abort();
    }
    return route.fulfill({
      response
    });
  });
  await page.locator('#target-0').fill('First intent');
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#review-save-status')).toContainText('confirmation');
  await page.locator('#target-0').fill('Newer intent');
  await page.reload();
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#target-0')).toHaveValue('Newer intent');
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#review-save-status')).toContainText('Newer edits');
  expect(sent[0]).toEqual(sent[1]);
  await expect(page.locator('#target-0')).toHaveClass(/modified/);
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#target-0')).not.toHaveClass(/modified/);
  expect(sent[2].operation_id).not.toBe(sent[0].operation_id);
  expect(sent[2].edits[0].expected_revision).toBe(1);
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#target-0')).toHaveValue('Newer intent');
});
test('late acknowledgement does not replace another document or newer server content', async ({
  page
}) => {
  const folder = await setup(page);
  let held = false,
    release;
  await page.route('**/review-edits', async route => {
    const response = await route.fetch();
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response
    });
  });
  await page.locator('#target-0').fill('Sent');
  await page.evaluate(() => {
    window.savingReview = saveReviewChanges();
  });
  await expect.poll(() => held).toBe(true);
  await page.evaluate(async () => {
    const row = reviewDataCache[0];
    await scriptNekoApi.request(`/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${row.entry_id}`, {
      method: 'PATCH',
      json: {
        changes: {
          target_text: 'External newer'
        },
        expected_revision: row.revision + 1,
        operation_id: scriptNekoApi.operationId()
      }
    });
  });
  await page.evaluate(async folder => openReviewEditor(folder + '/b.json', await fixtureReviewDestination(folder + '/b.json')), folder);
  await page.locator('#target-0').fill('Other draft');
  release();
  await page.evaluate(() => window.savingReview);
  await expect(page.locator('#target-0')).toHaveValue('Other draft');
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#target-0')).toHaveValue('External newer');
  await page.evaluate(async folder => openReviewEditor(folder + '/b.json', await fixtureReviewDestination(folder + '/b.json')), folder);
  await expect(page.locator('#target-0')).toHaveValue('Other draft');
});
test('storage quota blocks transmission until the exact command can be persisted', async ({
  page
}) => {
  await page.addInitScript(() => {
    const original = Storage.prototype.setItem;
    window.blockReviewStorage = true;
    Storage.prototype.setItem = function (key, value) {
      if (window.blockReviewStorage && key.startsWith('scriptneko:review-drafts:')) throw new DOMException('Quota', 'QuotaExceededError');
      return original.call(this, key, value);
    };
  });
  await setup(page);
  const sent = [];
  await page.route('**/review-edits', async route => {
    sent.push(route.request().postDataJSON());
    return route.continue();
  });
  await page.locator('#target-0').fill('Quota draft');
  await expect(page.locator('#review-save-status')).toContainText('Keep this tab open');
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#btn-save-review')).toBeEnabled();
  expect(sent).toHaveLength(0);
  await expect(page.locator('#target-0')).toHaveClass(/modified/);
  await page.evaluate(() => {
    window.blockReviewStorage = false;
  });
  await saveReviewAndWait(page, 200);
  await expect(page.locator('#target-0')).not.toHaveClass(/modified/);
  expect(sent).toHaveLength(1);
});
test('conflict resolution keeps newer typing and preserves other row drafts', async ({
  page
}) => {
  await setup(page);
  const writes=[];
  await page.route('**/review-edits',route=>{writes.push(route.request().postDataJSON());return route.continue();});
  await page.locator('#target-0').fill('Local');
  await page.locator('#target-1').fill('Second draft');
  const remote=await page.evaluate(async () => {
    const row = reviewDataCache[0];
    return scriptNekoApi.request(`/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${row.entry_id}`, {
      method: 'PATCH',
      json: {
        changes: {
          target_text: 'External'
        },
        expected_revision: row.revision,
        operation_id: scriptNekoApi.operationId()
      }
    });
  });
  await saveReviewAndWait(page, 409);
  const dialog = page.locator('#review-conflict-dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('[data-version=local] pre')).toHaveText('Local');
  await expect(dialog.locator('[data-version=server] pre')).toHaveText('External');
  await dialog.getByText('Keep my text and prepare a save', {
    exact: true
  }).click();
  await page.waitForTimeout(1200);
  expect(writes).toHaveLength(1);
  await expect(page.locator('#target-0')).toHaveValue('Local');
  await expect(page.locator('#target-0')).toHaveClass(/modified/);
  expect(await page.evaluate(()=>reviewDataCache[0].revision)).toBe(remote.entries[0].revision);
  await expect(page.locator('#target-1')).toHaveValue('Second draft');
  await saveReviewAndWait(page, 200);
  await expect(page.locator('#target-0')).not.toHaveClass(/modified/);
  await expect(page.locator('#target-1')).not.toHaveClass(/modified/);
});
test('a changed source and speaker must be compared before preparing a new save', async ({page}) => {
  await setup(page);
  const row = await page.evaluate(() => {
    // The TM panel is optional in the current theme.
    const box = document.createElement('div'); box.id = 'tm-suggestions'; document.body.appendChild(box);
    return reviewDataCache[0];
  });
  const sources = [];
  page.on('request', request => {
    if (request.url().endsWith('/review/translation-memory/suggestions')) sources.push(request.postDataJSON().source);
  });
  await page.locator('#target-0').fill('Local');
  await expect.poll(() => sources.at(-1)).toBe(row.source);
  await page.route('**/review-edits', route => route.fulfill({status:409,json:{
    success:false,code:'conflict',error:'Concurrent import',
    current:{id:row.entry_id,project_id:row.project_id,document_id:row.document_id,
      source_text:'Go right',speaker:'Bob',target_text:null,is_locked:false,lock_note:null,
      entry_status:'untranslated',revision:row.revision+1}
  }}));
  await saveReviewAndWait(page,409);
  const dialog=page.locator('#review-conflict-dialog');
  await expect(dialog.locator('[data-version=local] [data-review-source]')).toContainText(row.source);
  await expect(dialog.locator('[data-version=server] [data-review-source]')).toContainText('Go right');
  await expect(dialog.locator('[data-version=server] [data-review-source]')).toContainText('Bob');
  await dialog.locator('[data-i18n="review.keepLocal"]').click();
  await expect(page.locator('.rev-source').first()).toContainText('Go right');
  await expect(page.locator('.rev-source').first()).toContainText('Bob');
  await expect(page.locator('#target-0')).toHaveValue('Local');
  expect(await page.evaluate(()=>reviewDataCache[0].revision)).toBe(row.revision+1);
  await expect.poll(() => sources.at(-1)).toBe('Go right');
  await page.locator('#target-1').focus();
  await expect.poll(() => sources.at(-1)).not.toBe('Go right');
  await page.locator('#target-0').focus();
  await expect.poll(() => sources.at(-1)).toBe('Go right');
  await expect(page.locator('#target-0')).toHaveValue('Local');
});
test('setting aside a newly locked draft requires an explicit save for the other row',async({page})=>{
  await setup(page);
  await page.locator('#target-0').fill('Save now');
  await page.locator('#target-1').fill('Save later');
  await page.evaluate(async () => {
    const row=reviewDataCache[1];
    await scriptNekoApi.request(`/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${row.entry_id}`,{
      method:'PATCH',json:{changes:{is_locked:true},expected_revision:row.revision,operation_id:scriptNekoApi.operationId()}
    });
  });
  await saveReviewAndWait(page,409);
  await page.locator('#review-conflict-dialog [data-i18n="imports.keep"]').click();
  await expect(page.locator('#target-1')).toHaveJSProperty('readOnly',true);
  await expect(page.locator('#target-0')).toHaveClass(/modified/);
  await saveReviewAndWait(page,200);
  await expect(page.locator('#target-0')).not.toHaveClass(/modified/);
  await expect(page.locator('#target-1')).toHaveClass(/modified/);
  await expect(page.locator('#target-1')).toHaveValue('Save later');
});
test('historical review text is never attached automatically and recovery keeps the original evidence', async ({
  page
}) => {
  const folder = await setup(page);
  let writes = 0;
  const legacy = await page.evaluate(() => {
    const row = reviewDataCache[0],
      key = 'scriptneko-review-drafts:' + document.querySelector('meta[name="scriptneko-user-id"]').content;
    const value = JSON.stringify({
      [JSON.stringify([currentReviewKey, row.id])]: {
        target: 'Historical <literal>',
        revision: 999
      }
    });
    sessionStorage.setItem(key, value);
    return {
      key,
      value
    };
  });
  await page.reload();
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await page.route('**/review-edits', r => {
    writes++;
    return r.continue();
  });
  await expect(page.locator('#target-0')).toHaveValue('');
  await page.locator('#target-0').focus();
  await page.locator('#review-recover-drafts').click();
  const dialog = page.locator('#draft-recovery-dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('textarea')).toHaveValue('Historical <literal>');
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await dialog.getByRole('button', {
    name: 'Copy text to current entry',
    exact: true
  }).click();
  await expect(page.locator('#target-0')).toHaveValue('Historical <literal>');
  await page.waitForTimeout(1200);
  expect(writes).toBe(0);
  expect(await page.evaluate(() => reviewDataCache[0].revision)).toBe(0);
  expect(await page.evaluate(key => sessionStorage.getItem(key), legacy.key)).toBe(legacy.value);
  await page.locator('#btn-save-review').click();
  await expect(page.locator('#target-0')).not.toHaveClass(/modified/);
  expect(writes).toBe(1);
});
test('review rejects malformed preparation, then retries without legacy reads', async ({
  page
}) => {
  const folder = await setup(page);
  let reads = 0;
  const urls = [];
  page.on('request', request => {
    urls.push(request.url());
    if (/\/review\?/.test(request.url())) reads++;
  });
  await page.route('**/review-documents', route => route.fulfill({
    json: {
      success: true,
      project_id: 'wrong',
      document_id: 'bad',
      conflicts: []
    }
  }), {
    times: 1
  });
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#review-content-body')).toContainText('Invalid review preparation');
  expect(reads).toBe(0);
  await page.locator('#review-load-retry').click();
  await expect(page.locator('#target-0')).toHaveValue('');
  expect(urls.some(url => url.includes('/review/get_data'))).toBe(false);
});
test('late review read cannot replace another document', async ({
  page
}) => {
  const folder = await setup(page),
    doc = await page.evaluate(() => currentReviewDocument.document_id);
  let release, entered;
  const blocked = new Promise(resolve => release = resolve),
    requested = new Promise(resolve => entered = resolve);
  await page.route('**/documents/' + doc + '/review?*', async route => {
    const response = await route.fetch();
    entered();
    await blocked;
    await route.fulfill({
      response
    });
  }, {
    times: 1
  });
  await page.evaluate(async folder => {
    window.oldReview = openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json'));
  }, folder);
  await requested;
  await page.evaluate(async folder => openReviewEditor(folder + '/b.json', await fixtureReviewDestination(folder + '/b.json')), folder);
  await page.locator('#target-0').fill('Other draft');
  release();
  await page.evaluate(() => window.oldReview);
  await expect(page.locator('#target-0')).toHaveValue('Other draft');
  expect(await page.evaluate(() => currentReviewDocument.filename)).toBe('b.json');
});
test('review offers explicit recipe selection and passes the chosen name', async ({
  page
}, info) => {
  const folder = await setup(page);
  let chosen;
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.route('**/review-documents', async route => {
    chosen = route.request().postDataJSON();
    await route.continue();
  });
  await page.route('**/review-documents', route => route.fulfill({
    status: 400,
    json: {
      success: false,
      code: 'ambiguous_recipe',
      error: 'Choose recipe',
      current: {
        recipes: ['fixture', 'Long recipe '.repeat(20)]
      }
    }
  }), {
    times: 1
  });
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#review-recipe-choice')).toBeVisible();
  expect(await page.locator('#review-modal .modal').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.screenshot({
    path: info.outputPath('review-recipe-mobile-dark.png')
  });
  await page.locator('#review-load-retry').click();
  await expect(page.locator('#target-0')).toBeVisible();
  expect(chosen.recipe_name).toBe('fixture');
});
test('review assembles consistent pages and rejects a changed second page without losing drafts', async ({
  page
}) => {
  await setup(page);
  const {
    folder
  } = await page.evaluate(() => scriptNekoApi.request('/__fixture_review', {
    json: {
      count: 501
    }
  }));
  let pages = 0;
  page.on('request', r => {
    if (/\/review\?/.test(r.url())) pages++;
  });
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  expect(pages).toBe(2);
  await expect(page.locator('.rev-textarea')).toHaveCount(501);
  await page.locator('#target-0').fill('Persisted local draft');
  const identity = await page.evaluate(() => ({
    ...currentReviewDocument,
    entry: reviewDataCache[0].entry_id
  }));
  await page.route('**/review?*', async route => {
    if (new URL(route.request().url()).searchParams.get('offset') !== '500') return route.fallback();
    await page.evaluate(async identity => {
      await scriptNekoApi.request(`/api/v1/projects/${identity.project_id}/documents/${identity.document_id}/review-edits`, {
        json: {
          operation_id: scriptNekoApi.operationId(),
          edits: [{
            id: identity.entry,
            expected_revision: 0,
            target_text: 'Concurrent server'
          }]
        }
      });
    }, identity);
    await route.continue();
  }, {
    times: 2
  });
  await page.evaluate(async folder => openReviewEditor(folder + '/a.json', await fixtureReviewDestination(folder + '/a.json')), folder);
  await expect(page.locator('#review-content-body')).toContainText('Review changed');
  await expect(page.locator('.rev-textarea')).toHaveCount(0);
  await page.unroute('**/review?*');
  const complete = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === `/api/v1/projects/${identity.project_id}/documents/${identity.document_id}/review` && url.searchParams.get('offset') === '500' && response.status() === 200;
  });
  await page.locator('#review-load-retry').click();
  expect(await (await complete).finished()).toBeNull();
  await expect(page.locator('#target-0')).toHaveValue('Persisted local draft');
});

async function saveReviewAndWait(page, status) {
  const {project_id, document_id} = await page.evaluate(() => currentReviewDocument);
  const url = origin + `/api/v1/projects/${project_id}/documents/${document_id}/review-edits`;
  const save = page.locator('#btn-save-review');
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url() === url && r.request().method() === 'POST'),
    save.click()
  ]);
  expect(response.status()).toBe(status);
  expect(await response.finished()).toBeNull();
  await expect(save).toBeEnabled();
}
