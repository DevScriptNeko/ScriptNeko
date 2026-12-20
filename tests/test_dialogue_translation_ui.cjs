"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_ai', {
    method: 'POST',
    json: {}
  }));
  await page.goto(`${origin}/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => ScriptNekoEditor.actions.switchV2Tab('ai'));
  await expect(page.locator('#btn-ai-translate')).toBeEnabled();
}
test('real offline plugin suggestion uses project ID and applies only on explicit input', async ({
  page
}) => {
  await start(page);
  const requests = [];
  page.on('request', request => {
    if (request.url().endsWith('/translation-suggestions')) requests.push(request);
  });
  await page.locator('#tgt-ta').fill('My manual draft');
  await page.evaluate(() => void 0);
  await page.locator('#editor-ai-provider').selectOption('phrasebook');
  await page.locator('#btn-ai-translate').click();
  await expect(page.locator('#ai-ta')).toHaveValue('Cześć');
  await expect(page.locator('#tgt-ta')).toHaveValue('My manual draft');
  expect(requests).toHaveLength(1);
  expect(requests[0].postDataJSON()).toEqual({
    source: 'Hello',
    speaker: '',
    provider: 'phrasebook'
  });
  expect(new URL(requests[0].url()).pathname).toBe(`/api/v1/projects/${await page.evaluate(() => scriptNekoTestHTTP.config().PROJECT_ID)}/translation-suggestions`);
  await page.locator('#btn-ai-copy').click();
  await expect(page.locator('#tgt-ta')).toHaveValue('Cześć');
});
test('pending and lost AI responses never trigger another provider attempt or replace drafts', async ({
  page
}) => {
  await start(page);
  let release,
    calls = 0;
  await page.route('**/api/v1/projects/*/translation-suggestions', route => new Promise(resolve => {
    calls++;
    release = async () => {
      await route.abort();
      resolve();
    };
  }));
  await page.locator('#tgt-ta').fill('Keep draft');
  await page.evaluate(() => {
    void 0;
    ScriptNekoEditor.actions.aiTranslate();
    ScriptNekoEditor.actions.aiTranslate();
  });
  await expect.poll(() => calls).toBe(1);
  await expect(page.locator('#btn-ai-translate')).toBeDisabled();
  await release();
  await expect(page.locator('#btn-ai-translate')).toBeEnabled();
  expect(calls).toBe(1);
  await expect(page.locator('#tgt-ta')).toHaveValue('Keep draft');
  await expect(page.locator('#btn-ai-copy')).toBeDisabled();
});
test('timeout is explicit and literal suggestions remain inert across themes and widths', async ({
  page
}) => {
  await start(page);
  const result = await page.evaluate(async () => {
    const selected=await scriptNekoTestHTTP.current();
    let calls = 0,
      timeout;
    const suggestions=ScriptNekoSuggestions({document,selected:()=>selected,
      beginRead:()=>({signal:new AbortController().signal,isCurrent:()=>true}),cancelRead:()=>{},
      createLifetime:()=>ScriptNekoEditorLifetime.create(window),t:key=>I18N.t(key),onInput:()=>{},onError:()=>{},
      memoryApi:()=>{throw Error('TM is outside this timeout fixture');},
      aiApi:(path, method, body, options) => {
      if (path !== '/translation-suggestions') throw Error('Unexpected suggestion path');
      calls++;
      timeout = options.timeoutMs;
      return Promise.resolve({
        success: false,
        code: 'timeout',
        uncertain: true,
        error: 'Request timed out'
      });
    }});
    await suggestions.aiTranslate();
    suggestions.dispose();
    return {
      calls,
      timeout
    };
  });
  expect(result).toEqual({
    calls: 1,
    timeout: 120000
  });
  await expect(page.locator('#btn-ai-translate')).toBeEnabled();
  const literal = "Don't run <img src=x onerror=alert(1)> & quotes";
  await page.route('**/api/v1/projects/*/translation-suggestions', r => r.fulfill({
    json: {
      success: true,
      translated: literal
    }
  }));
  for (const width of [360, 1280]) for (const mode of ['light', 'dark']) {
    await page.setViewportSize({
      width,
      height: 844
    });
    await page.evaluate(mode => document.documentElement.setAttribute('data-theme', mode), mode);
    await page.evaluate(() => ScriptNekoEditor.actions.aiTranslate());
    await expect(page.locator('#ai-ta')).toHaveValue(literal);
    expect(await page.locator('#ai-ta img').count()).toBe(0);
    await page.evaluate(() => {
      document.getElementById('tgt-ta').readOnly = true;
      ScriptNekoEditor.actions.useAiTranslation();
    });
    await expect(page.locator('#tgt-ta')).not.toHaveValue(literal);
    await page.evaluate(() => {
      document.getElementById('tgt-ta').readOnly = false;
    });
  }
});
for (const width of [390, 1280]) test(`AI keyboard keeps draft, focus and Polish labels at ${width}px`, async ({
  page
}) => {
  await start(page);
  await page.setViewportSize({
    width,
    height: 844
  });
  await page.evaluate(() => I18N.setLang('pl'));
  const generate = page.locator('#btn-ai-translate'),
    apply = page.locator('#btn-ai-copy');
  const suggestion = page.locator('#ai-ta'),
    draft = page.locator('#tgt-ta');
  await expect(suggestion).toHaveAccessibleName('Tłumaczenie AI…');
  await draft.fill('Mój własny szkic');
  await page.evaluate(() => void 0);
  const provider = page.getByLabel('Dostawca tłumaczenia', {
    exact: true
  });
  await provider.selectOption('phrasebook');
  await generate.focus();
  await page.keyboard.press('Enter');
  await expect(suggestion).toHaveValue('Cześć');
  await expect(generate).toHaveText('Tłumacz z AI');
  await expect(generate).toBeFocused();
  await expect(draft).toHaveValue('Mój własny szkic');
  await apply.focus();
  await page.keyboard.press('Space');
  await expect(draft).toHaveValue('Cześć');
  await expect(draft).toBeFocused();
  await page.evaluate(() => void 0);
  await page.route('**/translation-suggestions', r => r.fulfill({
    status: 503,
    json: {
      success: false,
      error: 'Offline provider failed'
    }
  }), {
    times: 1
  });
  await generate.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#ed-toast')).toContainText('Offline provider failed');
  await expect(generate).toHaveText('Tłumacz z AI');
  await expect(generate).toBeFocused();
  await expect(draft).toHaveValue('Cześć');
  let release,
    held = false;
  try {
    await page.route('**/translation-suggestions', async r => {
      held = true;
      await new Promise(resolve => release = resolve);
      await r.fulfill({
        json: {
          success: true,
          translated: 'Późna sugestia'
        }
      });
    }, {
      times: 1
    });
    await generate.press('Enter');
    await expect.poll(() => held).toBe(true);
    await expect(generate).toHaveText('Tłumaczenie...');
    await page.evaluate(() => I18N.setLang('en'));
    await expect(generate).toHaveText('Translating...');
    await page.evaluate(() => I18N.setLang('pl'));
    await expect(generate).toHaveText('Tłumaczenie...');
    await draft.focus();
    release();
    await expect(suggestion).toHaveValue('Późna sugestia');
    await expect(draft).toBeFocused();
    await expect(draft).toHaveValue('Cześć');
    await page.evaluate(() => scriptNekoTestDOM.selectIndex(1));
    await expect(generate).toHaveText('Tłumacz z AI');
  } finally {
    release?.();
  }
});
