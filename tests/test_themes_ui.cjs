"use strict";
const {projectTab}=require('./editor_ui_public.cjs');
const {editorPageErrors}=require('./editor_page_errors.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

const {randomUUID} = require('node:crypto');
const {
  test,
  expect
} = require("./editor_ui_public.cjs");
for (const theme of [{
  id: 'neko',
  primary: {
    light: '#6940d9',
    dark: '#bf9bff'
  },
  overlay: 'rgb(17, 23, 42)'
}, {
  id: 'plum',
  primary: '#a34ca8',
  overlay: 'rgb(36, 23, 43)'
}, {
  id: 'author_mint',
  primary: '#247b64',
  overlay: 'rgb(21, 44, 37)'
}]) test(`${theme.id} retains editor save, mobile files, task workspace and browser overlay`, async ({
  page
}, info) => {
  test.setTimeout(120000);
  const errors = editorPageErrors(page,origin);
  await page.context().route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  // Configure the fixture before starting an editor. Reloading a temporary
  // editor interrupts its initial document and presence reads on WebKit.
  const login = await page.request.get(origin+'/__fixture_login');
  expect(login.status()).toBe(200);
  const token = (await login.text()).match(/name="csrf-token" content="([^"]+)"/)[1];
  const selectTheme = async template => {
    const url = origin+'/api/v1/settings/appearance';
    const state = await page.request.get(url);
    expect(state.status()).toBe(200);
    const result = await page.request.post(url, {
      headers:{'X-CSRF-Token':token},
      data:{revision:(await state.json()).revision,operation_id:randomUUID(),values:{template}}
    });
    expect(result.status()).toBe(200);
    expect((await result.json()).success).toBe(true);
  };
  await selectTheme(theme.id);
  try {
    await page.goto(login.url());
    await page.waitForFunction(async () => typeof document.body !== 'undefined' && (await scriptNekoTestHTTP.current()));
    await page.evaluate(() => scriptNekoTestDOM.ready());
    await expect(page.locator(`link[rel="stylesheet"][href*="/${theme.id}/theme.css"]`)).toHaveCount(1);
    for(const name of ['InterVariable.woff2','project-share.css','editor-actions.css']) {
      const asset=page.locator(`link[href*="/neko/${name}"]`);await expect(asset).toHaveCount(1);
      expect((await page.request.get(new URL(await asset.getAttribute('href'),page.url()).href)).status()).toBe(200);
    }
    expect((await page.request.get(new URL('/appearance/assets/'+theme.id+'/undeclared-audit.css',page.url()).href)).status()).toBe(404);
    for (const width of [320, 390, 1280]) for (const mode of ['light', 'dark']) {
      await page.setViewportSize({
        width,
        height: 844
      });
      await page.evaluate(mode => document.documentElement.dataset.theme = mode, mode);
      expect(await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--primary').trim())).toBe(typeof theme.primary === 'string' ? theme.primary : theme.primary[mode]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      if (width < 1024) {
        await page.locator('#mobile-files-toggle').click();
        await expect(page.locator('#editor-files')).toHaveAttribute('aria-modal', 'true');
        await page.keyboard.press('Escape');
        await expect(page.locator('#mobile-files-toggle')).toBeFocused();
      }
      await page.evaluate(() => ScriptNekoEditor.actions.openTasks());
      await expect(page.locator('body')).toHaveAttribute('data-v3-tab', 'tasks');
      await expect(page.locator('#tasks-modal')).toBeVisible();
      await expect(page.locator('#tasks-modal')).not.toHaveAttribute('aria-modal', 'true');
      expect(await page.locator('#tasks-modal').evaluate(el => !!el.closest('[inert]'))).toBe(false);
      await page.locator('#tasks-new-btn').click();
      const draft = `Unsaved ${theme.id} ${width}px ${mode}`;
      await page.locator('#tasks-new-title').fill(draft);
      expect(await page.locator('#tasks-modal').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      await page.screenshot({
        path: info.outputPath(`${theme.id}-tasks-${width}-${mode}.png`),
        animations: 'disabled'
      });
      await page.keyboard.press('Escape');
      // Tasks is a project page, while its current create form is a genuine
      // dialog. Keep the draft, then close that dialog before navigating.
      await expect(page.locator('#tasks-new-title')).toHaveValue(draft);
      await expect(page.locator('#tasks-modal')).toBeVisible();
        await expect(page.locator('#tasks-new-view [role="dialog"][aria-modal="true"]')).toBeVisible();
      await page.locator('#tasks-new-view .tasks-back-btn').click();
      await expect(page.locator('#tasks-new-view')).toBeHidden();
      await projectTab(page,'editor');
      await expect(page.locator('#tasks-modal')).toBeHidden();
      await projectTab(page,'tasks');
      await expect(page.locator('#tasks-new-title')).toHaveValue(draft);
      await projectTab(page,'editor');
    }
    const value = 'Theme contract save ' + Date.now();
    const saved = page.waitForResponse(r => /\/entries\/\d+$/.test(r.url()) && r.request().method() === 'PATCH');
    const refreshed = page.waitForResponse(r => r.url().endsWith('/files') && r.request().method() === 'GET');
    await page.locator('#tgt-ta').fill(value);
    expect((await (await saved).json()).success).toBe(true);
    // The save response starts a background catalogue refresh. Let it finish
    // before deliberately navigating away, including on WebKit.
    expect((await (await refreshed).json()).success).toBe(true);
    await expect(page.locator('#save-indicator')).toHaveClass('save-indicator saved');
    await page.reload();
    await page.evaluate(() => scriptNekoTestDOM.ready());
    await expect(page.locator('#tgt-ta')).toHaveValue(value);
    // The earlier palette matrix changed only that document. Persist the
    // intended dark mode through its public control before a new window reads it.
    if(await page.locator('html').getAttribute('data-theme')!=='dark')await page.locator('.v3-topbar .btn-theme-toggle:visible').click();
    await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
    // Exercise the actual standalone-window entry point. The Win32 styling
    // endpoint is stubbed so this test cannot change any real desktop window.
    await page.context().route('**/local-overlay-windows{,/**}', route => {
      const body = route.request().postDataJSON();
      const window_id = 'a'.repeat(32);
      return route.fulfill({
        json: body.action ? {
          success: true,
          window_id,
          ...body
        } : {
          success: true,
          window_id,
          title: `ScriptNeko Overlay [${window_id}]`
        }
      });
    });
    const popupPromise = page.waitForEvent('popup');
    await page.evaluate(() => ScriptNekoEditor.actions.openStandaloneOverlayWindow());
    const popup = await popupPromise;
    popup.on('pageerror', error => errors.push(error.message));
    await popup.waitForLoadState();
    await expect(popup.locator('html')).toHaveAttribute('data-theme','dark');
    await expect(popup.locator('#ov-tgt')).toHaveValue(value);
    await expect(popup.locator(`link[rel="stylesheet"][href*="/${theme.id}/overlay-editor.css"]`)).toHaveCount(1);
    await expect.poll(() => popup.locator('body').evaluate(el => getComputedStyle(el).backgroundColor)).toBe(theme.overlay);
    await popup.screenshot({
      path: info.outputPath(`${theme.id}-browser-overlay.png`),
      animations: 'disabled'
    });
    await expect(popup.locator('html')).toHaveAttribute('data-editor-ready','true');
    await expect(popup.locator('#sync-btn')).toHaveAttribute('aria-busy','false');
    // The source window keeps reading notifications. Check the actual results
    // for the active overlay entry instead of waiting for both windows to idle.
    await expect(popup.locator('#history-list .hist-body').filter({hasText:value}).first()).toHaveText(value);
    await expect(popup.locator('#comments-list')).toHaveAttribute('aria-busy','false');
    await expect(popup.locator('.comments-pagination .tasks-result-count')).toBeAttached();
    await expect(popup.locator('#tm-inline')).toHaveAttribute('aria-busy','false');
    await expect(popup.locator('#tm-inline .tm-card, #tm-inline [data-i18n="editor.memoryEmpty"]').first()).toBeAttached();
    await popup.close();
    expect(errors).toEqual([]);
  } finally {
    await selectTheme('neko');
  }
});
