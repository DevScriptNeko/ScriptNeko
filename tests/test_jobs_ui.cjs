"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
test('uncertain mobile job survives reload and resume requires cost confirmation', async ({
  browser
}, testInfo) => {
  const context = await browser.newContext({
    viewport: {
      width: 390,
      height: 844
    }
  });
  await context.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  const page = await context.newPage();
  try {
    await page.goto(origin + '/__fixture_login');
    await page.evaluate(() => I18N.setLang('pl'));
    const job = await page.evaluate(async () => (await scriptNekoApi.raw('/__fixture_uncertain_job', {
      method: 'POST'
    })).json());
    expect(job.state).toBe('uncertain');
    await page.goto(origin + '/translator/Fixture/');
    await page.waitForFunction(projectId => window.__projectsCache?.[projectId]?.files?.['job-case.json']?.job?.state === 'uncertain', job.project_id);
    await page.reload();
    await page.waitForFunction(projectId => window.__projectsCache?.[projectId]?.files?.['job-case.json']?.job?.state === 'uncertain', job.project_id);
    const row = page.locator('[data-file="Fixture/job-case.json"]');
    await expect(row).toContainText('Wynik niepewny');
    expect(await row.evaluate(el => {
      const r = el.getBoundingClientRect();
      return r.left >= 0 && r.right <= innerWidth;
    })).toBe(true);
    await handleDialogs(page, async dialog => {
      expect(dialog.message()).toMatch(/konto API|API account/);
      await dialog.dismiss();
    }, {once:true});
    await row.locator('.ft-btn-run').click();
    await expect(row.locator('.ft-btn-run')).toBeEnabled();
    expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('uncertain');
    await page.screenshot({
      path: testInfo.outputPath('mobile-uncertain-job.png')
    });
    await page.evaluate(() => toggleTheme());
    // Status refresh can replace the row while Playwright waits for its
    // layout to settle. Reacquire it and verify the intended viewport state.
    await expect(async () => {
      await row.scrollIntoViewIfNeeded();
      await expect(row).toBeInViewport();
    }).toPass();
    await expect(row.locator('.ft-actions')).toHaveCSS('opacity', '1');
    await page.screenshot({
      path: testInfo.outputPath('mobile-uncertain-job-dark.png')
    });
    await handleDialogs(page, dialog => dialog.accept(), {once:true});
    await row.locator('.ft-btn-run').click();
    await expect.poll(async () => (await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('queued');
    expect((await (await page.request.get(origin + '/api/v1/jobs/' + job.id)).json()).state).toBe('queued');
  } finally {
    await context.close();
  }
});
