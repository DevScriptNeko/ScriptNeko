"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const {
  transition
} = require('./editor_ui_hook.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const actionNames=require('../schemas/theme-dom-v2.json').editor_actions;
async function start(page, width = 1280) {
  await page.setViewportSize({
    width,
    height: 900
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.fallback() : route.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_batch', {
    method: 'POST',
    json: {}
  }));
  await page.goto(origin + '/editor/' + fixture.folder + '/');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  await expect(page.locator('#tgt-ta')).toBeVisible();
  if (width <= 1024) {
    await page.locator('#mobile-options-toggle').click();
    await page.locator('#editor-options-dialog [onclick*="openHookSettings"]').click();
    await expect(page.locator('#editor-options-dialog')).not.toBeVisible();
  } else await page.locator('#hook-toolbar-badge').click();
}

test('theme API is immutable, matches DOM 2 and cannot act through a suspended page',async({page})=>{
  await start(page);
  const contract=await page.evaluate(()=>({version:ScriptNekoEditor.version,
    frozen:Object.isFrozen(ScriptNekoEditor)&&Object.isFrozen(ScriptNekoEditor.actions),
    names:Object.keys(ScriptNekoEditor.actions).sort(),
    privateNames:['D','dialogue','Drafts','editDrafts','editorReady','showDialogue','projectApi','loadTasks']
      .filter(name=>{try{return typeof (0,eval)(name)!=='undefined';}catch{return false;}})}));
  expect(contract).toEqual({version:4,frozen:true,names:[...actionNames].sort(),privateNames:[]});
  const before=await page.locator('#dlg-counter').textContent();
  let launches=0;
  await page.route('**/local-devices/native-launch',route=>{launches++;return route.fulfill({json:{success:true}});});
  await transition(page,'pagehide');
  await page.evaluate(()=>{ScriptNekoEditor.actions.nextDialogue();ScriptNekoEditor.actions.launchNativeOverlay();});
  expect(await page.locator('#dlg-counter').textContent()).toBe(before);
  await transition(page,'pageshow');
  expect(launches).toBe(0);
});

test('held AI response cannot survive selection ABA and suspension or replay on resume',async({page})=>{
  await start(page);
  await page.locator('[onclick="ScriptNekoEditor.actions.closeHookSettings()"] ').first().click();
  await page.evaluate(()=>ScriptNekoEditor.actions.switchV2Tab('ai'));
  await page.locator('#tgt-ta').fill('Keep this local translation');
  let release,held=false,completed=false,calls=0;
  await page.route('**/translation-suggestions',async route=>{
    calls++;held=true;await new Promise(resolve=>release=resolve);
    try{await route.fulfill({json:{success:true,translated:'STALE AI after resume'}});}finally{completed=true;}
  });
  try{
    await page.locator('#btn-ai-translate').click();await expect.poll(()=>held).toBe(true);
    await page.locator('#btn-next').click();await page.locator('#btn-prev').click();
    await transition(page,'pagehide');await transition(page,'pageshow');
    release();await expect.poll(()=>completed).toBe(true);
    await expect(page.locator('#btn-ai-translate')).toBeEnabled();
    await expect(page.locator('#ai-ta')).toHaveValue('');
    await expect(page.locator('#btn-ai-copy')).toBeDisabled();
    await expect(page.locator('#tgt-ta')).toHaveValue('Keep this local translation');
    expect(calls).toBe(1);
  }finally{release?.();}
});
test('pairing after suspension has no late download and no automatic replay', async ({
  page
}) => {
  await start(page);
  await page.locator('#luna-manual-setup > summary').click();
  let release,
    held = false,
    completed = false,
    requests = 0,
    downloads = 0;
  page.on('download', () => downloads++);
  await page.route('**/local-devices/credentials', async route => {
    if (route.request().method() !== 'POST') return route.fallback();
    requests++;
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    held = true;
    await new Promise(resolve => release = resolve);
    try {
      await route.fulfill({
        response
      });
    } finally {
      completed = true;
    }
  }, {
    times: 1
  });
  try {
    await page.locator('[onclick="ScriptNekoEditor.actions.downloadSelfbuildSnippet()"] ').click();
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide');
    release();
    await expect.poll(() => completed).toBe(true);
    await transition(page, 'pageshow');
    await expect(page.locator('[onclick="ScriptNekoEditor.actions.downloadSelfbuildSnippet()"] ')).toBeEnabled();
    expect(downloads).toBe(0);
    expect(requests).toBe(1);
    const next = page.waitForEvent('download');
    await page.locator('[onclick="ScriptNekoEditor.actions.downloadSelfbuildSnippet()"] ').click();
    await next;
    expect(downloads).toBe(1);
  } finally {
    release?.();
    await expect.poll(() => completed).toBe(true);
  }
});
test('late native launch receipt does not paint a resumed view or launch again', async ({
  page
}) => {
  await start(page);
  await page.evaluate(() => { ScriptNekoEditor.actions.closeHookSettings(); ScriptNekoEditor.actions.openOverlaySettings(); });
  let release,
    held = false,
    completed = false,
    count = 0;
  await page.route('**/local-devices/native-launch', async route => {
    count++;
    held = true;
    await new Promise(resolve => release = resolve);
    try {
      await route.fulfill({
        json: {
          success: true
        }
      });
    } finally {
      completed = true;
    }
  });
  try {
    await page.locator('#overlay-native-btn').click();
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide');
    await transition(page, 'pageshow');
    await expect(page.locator('#overlay-native-btn')).toBeDisabled();
    release();
    await expect.poll(() => completed).toBe(true);
    await expect(page.locator('#overlay-native-btn')).toBeEnabled();
    expect(count).toBe(1);
    await expect(page.locator('#ed-toast')).not.toHaveText('Native overlay started');
  } finally {
    release?.();
    await expect.poll(() => completed).toBe(true);
  }
});
function observeMobileResources() {
  const objects = [];
  for (const name of ['MutationObserver', 'ResizeObserver']) {
    const Native = window[name];
    window[name] = class extends Native {
      constructor(callback) {
        super(callback);
        const frames = new Error().stack.split('\n').filter(line => line.includes('http://'));
        this.mobile = frames[1]?.includes('/static/editor-mobile.js') || false;
        this.connected = false;
        if (this.mobile) objects.push(this);
      }
      observe(...args) {
        super.observe(...args);
        this.connected = true;
      }
      disconnect() {
        super.disconnect();
        this.connected = false;
      }
    };
  }
  window.scriptNekoMobileResourceProbe = () => objects.filter(observer => observer.connected).length;
}
// Login/import/readiness have their own bounded preparation budget. All twenty
// native drawer/lifecycle cycles still share the ordinary 60-second test budget.
const mobileLifecycleTest = test.extend({
  mobileLifecycle: [async ({page}, use) => {
    await page.route('**/static/editor-mobile.js', async route => {
      const response = await route.fetch();
      await route.fulfill({response,
        body: `(${observeMobileResources.toString()})();\n${await response.text()}`});
    });
    await start(page, 390);
    await page.locator('[onclick="ScriptNekoEditor.actions.closeHookSettings()"] ').first().click();
    // The closed notes body independently owns its inert state. Mobile drawers
    // must release every state they acquired without unlocking that body.
    await expect(page.locator('#sticky-tab')).toHaveAttribute('aria-expanded','false');
    expect(await page.locator('[inert]').evaluateAll(nodes=>nodes.map(node=>node.id))).toEqual(['sticky-body']);
    const baseline = await page.evaluate(() => scriptNekoMobileResourceProbe());
    expect(baseline).toBeGreaterThan(2);
    await use({page, baseline});
  }, {timeout: 60000}]
});

mobileLifecycleTest('mobile observers, drawers and inert state survive twenty suspension cycles', async ({
  mobileLifecycle: {page, baseline}
}) => {
  for (let i = 0; i < 20; i++) {
    await page.locator('#mobile-files-toggle').click();
    await expect(page.locator('#editor-files')).toHaveAttribute('aria-modal', 'true');
    await transition(page, 'pagehide');
    expect(await page.evaluate(() => scriptNekoMobileResourceProbe())).toBe(0);
    expect(await page.locator('[inert]').evaluateAll(nodes=>nodes.map(node=>node.id))).toEqual(['sticky-body']);
    await expect(page.locator('#editor-files')).not.toHaveAttribute('aria-modal', 'true');
    await transition(page, 'pageshow');
    expect(await page.evaluate(() => scriptNekoMobileResourceProbe())).toBe(baseline);
    await page.locator('#mobile-files-toggle').click();
    await expect(page.locator('#editor-files')).toHaveAttribute('aria-modal', 'true');
    await page.keyboard.press('Escape');
    await expect(page.locator('#mobile-files-toggle')).toBeFocused();
  }
  await transition(page, 'pagehide', false);
  expect(await page.evaluate(() => scriptNekoMobileResourceProbe())).toBe(0);
  await expect(page.locator('.mobile-load-more')).toHaveCount(0);
});
