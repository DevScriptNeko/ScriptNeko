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
const fits = (a, b) => a.x >= b.x - 1 && a.y >= b.y - 1 && a.x + a.width <= b.x + b.width + 1 && a.y + a.height <= b.y + b.height + 1;
const disjoint = (a, b) => a.x + a.width <= b.x + 1 || b.x + b.width <= a.x + 1 || a.y + a.height <= b.y + 1 || b.y + b.height <= a.y + 1;
async function unobscured(locator) {
  await locator.scrollIntoViewIfNeeded();
  await expect.poll(() => locator.evaluate(el => {
    const r = el.getBoundingClientRect(),
      hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return hit === el || el.contains(hit);
  })).toBe(true);
}
for (const translator of [false, true]) test(`review layout keeps long filenames, editing and discussion usable (${translator})`, async ({
  page
}, info) => {
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.fallback() : r.abort());
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await handleDialogs(page, d => d.accept());
  // Prepare the review before navigation so the translator does not interrupt dashboard reads.
  const login = await page.request.get(origin + '/__fixture_login');
  expect(login.status()).toBe(200);
  const token = (await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const prepared = await page.request.post(origin + '/__fixture_review', {
    headers: {'X-CSRF-Token': token}, data: {mobile: true}
  });
  expect(prepared.status()).toBe(200);
  const fixture = await prepared.json();
  await page.goto(origin + (translator ? `/translator/${fixture.folder}/` : '/'));
  await page.evaluate(() => {
    window.reviewOpener = document.querySelector('.btn-theme-toggle');
    reviewOpener.focus();
  });
  const key = fixture.folder + '/' + fixture.filename;
  await page.evaluate(async key => openReviewEditor(key, await fixtureReviewDestination(key)), key);
  const modal = page.locator('#review-modal .modal'),
    header = page.locator('#review-modal .modal-header');
  const input = page.locator('#target-0'),
    save = page.locator('#btn-save-review'),
    close = page.locator('#review-modal .modal-close');
  await expect(input).toBeVisible();
  await expect(page.locator('#review-filename')).toHaveText(key);
  await expect(input).toHaveAccessibleName(/Translation.*long-key-/);
  await expect(close).toHaveAccessibleName('Close');
  // The header can already fit while the opening animation still moves the modal.
  await modal.evaluate(async el => {
    await Promise.all(el.getAnimations().map(animation => animation.finished));
  });
  for (const theme of ['light', 'dark']) for (const [width, height] of [[320, 844], [390, 360], [844, 390], [1280, 900]]) {
    await page.setViewportSize({
      width,
      height
    });
    await page.evaluate(theme => document.documentElement.dataset.theme = theme, theme);
    await modal.evaluate(el => el.scrollTop = 0);
    await expect.poll(() => header.evaluate(el => el.getBoundingClientRect().height)).toBeLessThan(height / 2);
    const m = await modal.boundingBox(),
      h = await header.boundingBox(),
      s = await save.boundingBox(),
      c = await close.boundingBox();
    expect(fits(m, {
      x: 0,
      y: 0,
      width,
      height
    })).toBe(true);
    expect(fits(s, h) && fits(c, h)).toBe(true);
    expect(disjoint(s, c)).toBe(true);
    expect(disjoint(await page.locator('.review-heading').boundingBox(), s)).toBe(true);
    expect(await modal.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    expect(s.height).toBeGreaterThanOrEqual(44);
    expect(c.width).toBeGreaterThanOrEqual(44);
    await input.focus();
    await unobscured(input);
    if (width <= 640) expect((await input.boundingBox()).width).toBeGreaterThan(width - 100);
    await input.fill('Draft <literal> ' + theme + ' ' + width);
    await expect(input).toHaveClass(/modified/);
    await page.locator('#review-comment-input').fill('Separate comment draft');
    await unobscured(page.locator('#review-comment-input'));
    if (width === 320) {
      await modal.evaluate(el => el.scrollTop = 0);
      await page.screenshot({
        path: info.outputPath('review-mobile-' + theme + '.png'),
        animations: 'disabled'
      });
    }
  }
  await page.setViewportSize({
    width: 320,
    height: 844
  });
  await page.locator('#review-filename').focus();
  await page.locator('#review-filename').press('End');
  await expect.poll(() => page.locator('#review-filename').evaluate(el => el.scrollTop)).toBeGreaterThan(0);
  await save.click();
  await expect(input).not.toHaveClass(/modified/);
  await expect(page.locator('#review-save-status')).toContainText('saved');
  await expect(page.locator('#review-comment-input')).toHaveValue('Separate comment draft');
  await page.locator('#review-comment-submit').click();
  await expect(page.locator('#review-comments')).toContainText('Separate comment draft');
  await input.focus();
  await input.press('Escape');
  await expect(page.locator('#review-modal')).toBeHidden();
  await expect.poll(() => page.evaluate(() => document.activeElement === reviewOpener)).toBe(true);
  await page.evaluate(async key => openReviewEditor(key, await fixtureReviewDestination(key)), key);
  await expect(input).toHaveValue('Draft <literal> dark 1280');
  await page.locator('.btn-revert').first().click();
  await expect(input).toHaveValue('Source <literal> ' + 'word '.repeat(45));
  await expect(page.locator('#review-content-body literal')).toHaveCount(0);
  expect(errors).toEqual([]);
});
