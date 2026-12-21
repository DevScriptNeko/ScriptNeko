// Managed by Playwright; the fixture never uses production data.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const { test, expect } = require('./editor_ui_public.cjs');
const {chooseFile} = require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

for (const [width, mode] of [[360, 'light'], [360, 'dark'], [390, 'light'], [390, 'dark'], [1280, 'light'], [1280, 'dark']]) {
  test(`TM factory rejects stale results and preserves literal text ${width} ${mode}`, async ({browser}, testInfo) => {
    const page = await browser.newPage({viewport: {width, height: 900}});
    await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
    await page.goto(origin+'/__fixture_login');
    await page.evaluate(() => scriptNekoTestDOM.ready());
    await chooseFile(page, 'dialogue.json');
    await expect(page.locator('#tgt-ta')).toBeVisible();
    await page.evaluate(mode => document.documentElement.setAttribute('data-theme', mode), mode);
    const result = await page.evaluate(async () => {
      const pending = [];
      // Isolated public factory contract; real saved-memory workflow is tested below.
      const selected=new ScriptNekoDialogue({drafts:null,send:()=>{throw Error('No writes in this factory fixture');}});
      const memoryApi=
 (path, method, body, options) => path === '/translation-memory/suggestions'
        ? new Promise(resolve => pending.push({resolve, method, body, signal: options.signal})) : Promise.reject(Error('Unexpected fixture read'));
      let inputs = 0;
      const suggestions=ScriptNekoSuggestions({document,t:(key,values)=>I18N.t(key,values),selected:()=>selected.current,
        beginRead:name=>selected.task(name),cancelRead:name=>selected.cancelTask(name),
        createLifetime:()=>ScriptNekoEditorLifetime.create(window),memoryApi,
        aiApi:()=>{throw Error('AI is outside this fixture');},onInput:()=>{++inputs;},onError:message=>{throw Error(message);}});
      const {fetchTM,applyTM}=suggestions;
      selected.entries = [{id: 1}, {id: 2}]; selected.file = {file_key: 'test.json'}; selected.index = 0;
      const target = document.getElementById('tgt-ta'); target.value = ''; target.readOnly = false;
      const long = 'A long original sentence. '.repeat(15) + 'distinct ending';
      const a = fetchTM('Old source', '');
      selected.index = 1;
      const b = fetchTM(long, '');
      const literal = `Don't run <img src=x onerror="window.tmInjected=true"> & 'quotes'`;
      const suggestion = {source_text: long, target_text: literal, usage_count: 4, similarity: .92, match_type: 'fuzzy'};
      pending[1].resolve({success:true, suggestions:[suggestion]}); await b;
      pending[0].resolve({success:true, suggestions:[{...suggestion,target_text:'STALE'}]}); await a;
      const box = document.getElementById('tm-inline');
      const staleRejected = box.textContent.includes(literal) && !box.textContent.includes('STALE');
      const button = box.querySelector('button'); button.click();
      const literalApplied = target.value === literal && inputs === 1 && !box.querySelector('img') && !window.tmInjected;
      selected.index = 0; target.value = 'untouched'; button.click();
      const staleClickRejected = target.value === 'untouched';
      const c = fetchTM('Pending', '');
      const clearedImmediately = !box.querySelector('.tm-card') && box.getAttribute('aria-busy') === 'true';
      await fetchTM('', '');
      pending[2].resolve({success:true,suggestions:[suggestion]}); await c;
      const emptyRejected = box.childElementCount === 0;
      target.readOnly = true; applyTM('locked');
      const lockRespected = target.value === 'untouched'; target.readOnly = false;
      const d = fetchTM(long, ''); pending[3].resolve({success:true,suggestions:[suggestion]}); await d;
      document.getElementById('placeholder-area').style.display = 'none';
      document.getElementById('dialogue-view').style.display = 'flex';
      ScriptNekoEditor.actions.switchV2Tab('tm');
      return {staleRejected, literalApplied, staleClickRejected, clearedImmediately, emptyRejected, lockRespected,
        cancelled:pending[0].signal.aborted && pending[2].signal.aborted,
        fullSource:pending[1].body.source === long && pending[1].method === 'POST',
        sourceVisible:box.querySelector('.tm-src').textContent === long,
        scoreVisible:box.querySelector('.tm-cnt').textContent.includes('92%')};
    });
    for (const [name, ok] of Object.entries(result)) assert.equal(ok, true, `${width}: ${name}`);
    await page.screenshot({path:testInfo.outputPath(`tm-${width}-${mode}.png`), fullPage:true});
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    assert.equal(overflow, false, `${width}: page overflow`);
    console.log(`${width}px ${mode}: ${Object.keys(result).length} TM behavior checks + layout passed`);
    await page.close();
  });
}
test('TM review rejects stale results and preserves literal text', async ({browser}) => {
  const review = await browser.newPage();
  await review.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await review.goto(origin+'/__fixture_login');
  await review.evaluate(() => scriptNekoTestDOM.ready());
  const folder = await review.evaluate(() => scriptNekoTestHTTP.config().FOLDER);
  await review.goto(`${origin}/translator/${folder}/`);
  const reviewResults = await review.evaluate(async () => {
    // Current Neko review has no extras slot; exercise the optional
    // helper with its documented container without changing the theme.
    const box = document.createElement('div'); box.id = 'tm-suggestions'; document.body.appendChild(box);
    const pending = [];
    const original = window.scriptNekoApi.result;
    window.scriptNekoApi = {...window.scriptNekoApi, result: (url, opts) => String(url).endsWith('/review/translation-memory/suggestions') ? new Promise(resolve => pending.push({resolve, opts, url})) : original(url,opts)};
    const aTarget = document.createElement('textarea'), bTarget = document.createElement('textarea');
    window._activeReviewTextarea = aTarget;
    const a = fetchTMSuggestions('A', 'Old source');
    window._activeReviewTextarea = bTarget;
    const b = fetchTMSuggestions('A', 'New source');
    const suggestion = {source_text:'New source',target_text:"Don't <script>execute()</script>",usage_count:1,match_type:'exact',similarity:1};
    pending[1].resolve({success:true,suggestions:[suggestion]}); await b;
    pending[0].resolve({success:true,suggestions:[{...suggestion,target_text:'STALE'}]}); await a;
    const staleRejected = !box.textContent.includes('STALE');
    box.querySelector('button').click();
    const applied = bTarget.value === suggestion.target_text && aTarget.value === '' && !box.querySelector('script');
    const c = fetchTMSuggestions('A', 'Pending'); resetReviewTM();
    pending[2].resolve({success:true,suggestions:[suggestion]}); await c;
    return {staleRejected,applied,cancelled:pending[0].opts.signal.aborted && pending[2].opts.signal.aborted,canonical:pending[1].url === '/api/v1/projects/A/review/translation-memory/suggestions' && pending[1].opts.json.source === 'New source',resetRejected:box.childElementCount === 0};
  });
  for (const [name, ok] of Object.entries(reviewResults)) assert.equal(ok,true,`review: ${name}`);
  console.log('Translator review: TM behavior checks passed');
  await review.close();
});

test('review/tree treat project content literally and the API client sends the CSRF header', async ({page}) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
  const response=await page.goto(origin+'/translator/Fixture/');
  expect(response.status()).toBe(200);
  const results = await page.evaluate(() => {
    const literal = `"'></textarea><img src=x onerror="window.injected=true">`;
    let body = document.getElementById('review-content-body');
    if (!body) { body = document.createElement('tbody'); body.id = 'review-content-body'; document.body.appendChild(body); }
    renderReviewTable([{id: literal, source: literal, speaker: literal, target: literal}]);
    const reviewSafe = body.querySelector('textarea').value === literal && !body.querySelector('img') && body.querySelector('.rev-id').textContent === literal;
    const tree = document.createElement('ul'); document.body.appendChild(tree);
    let selected = '';
    openFileOptions = key => { selected = key; };
    renderProjectAsTree('unassigned', {[literal]:{status:'completed'}}, tree, true);
    tree.querySelector('.tree-file-row').click();
    const treeSafe = selected === literal && !tree.querySelector('img') && !tree.querySelector('[onclick]');
    return {reviewSafe, treeSafe, noExecution: !window.injected};
  });
  for (const [name, ok] of Object.entries(results)) assert.equal(ok, true, name);
  await page.route('**/__csrf_probe', route => route.fulfill({json: {token: route.request().headers()['x-csrf-token'] || ''}}));
  const csrf = await page.evaluate(async () => {
    const response = await scriptNekoApi.request('/__csrf_probe', {json: {}});
    return response.token === document.querySelector('meta[name="csrf-token"]').content;
  });
  assert.equal(csrf, true);
});

test('local client generators carry credentials outside request URLs and Python compiles',async({page})=>{
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  const generated=await page.evaluate(()=>scriptNekoTestHTTP.request('/local-devices/credentials','POST',{scope:'hook'}));
  const python=process.env.SCRIPTNEKO_TEST_PYTHON||path.resolve('.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
  execFileSync(python,['-c',"import sys; compile(sys.stdin.read(), 'selfbuild.py', 'exec')"],{input:generated.hook_client});
  assert.match(generated.hook_client,/Authorization.*Bearer/);
  assert.doesNotMatch(generated.hook_client,/DIALOGUE_EDITOR_URL = .*synthetic-device-credential/);
  await page.locator('#hook-toolbar-badge').click();
  await page.locator('#hook-launcher > summary').click();
  await page.locator('#launch-luna-path').fill('C:\\synthetic\\LunaTranslator.exe');await page.locator('#launch-luna-exec').fill('123');
  await page.locator('#launch-open-native-overlay').check();
  const pending=page.waitForEvent('download');await page.locator('[onclick="ScriptNekoEditor.actions.downloadGameLauncher()"] ').click();
  const download=await pending,bat=require('node:fs').readFileSync(await download.path(),'utf8');
  assert.match(bat,/set "SCRIPTNEKO_DEVICE_TOKEN=[A-Za-z0-9_.-]{16,8192}"/);
  const token=bat.match(/set "SCRIPTNEKO_DEVICE_TOKEN=([^"]+)"/)[1];
  assert.ok(!bat.match(/--base[^\n]*$/m)[0].includes(token));
});

test('canonical saves feed both real TM clients without legacy routes or source in URLs', async ({page}) => {
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_hook', {method:'POST', json:{}}));
  await page.goto(`${origin}/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const calls = [];
  page.on('request', request => {
    if (request.url().includes('translation-memory/') || /\/tm\//.test(request.url()) || request.url().includes('/api/tm')) {
      calls.push({url:request.url(), method:request.method(), body:request.postDataJSON()});
    }
  });
  const saved = await page.evaluate(async () => {
    const row = await scriptNekoTestHTTP.current();
    await scriptNekoTestDOM.saveCurrent('Saved memory <literal>');
    await ScriptNekoEditor.actions.refreshTM(row.source_text.toUpperCase(), '');
    return {projectId:scriptNekoTestHTTP.config().PROJECT_ID, source:row.source_text, id:row.unit_id, entryId:row.id, documentId:row.document_id};
  });
  // Matching the current target is intentionally hidden; ask from a different draft.
  await page.evaluate(async source => {document.getElementById('tgt-ta').value = ''; await ScriptNekoEditor.actions.refreshTM(source.toUpperCase(), '');}, saved.source);
  assert.equal(await page.locator('#tm-inline .tm-tgt').textContent(), 'Saved memory <literal>');
  await page.goto(`${origin}/translator/${fixture.folder}/`);
  await page.evaluate(async saved => {
    const box = document.createElement('div'); box.id = 'tm-suggestions'; document.body.appendChild(box);
    renderReviewTable([{id:saved.id, project_id:saved.projectId, document_id:saved.documentId, entry_id:saved.entryId, source:saved.source, target:''}]);
    document.querySelector('#review-content-body textarea').dispatchEvent(new Event('focus'));
  }, saved);
  assert.deepEqual(errors, []);
  await expect(page.locator('#tm-suggestions button').first()).toContainText('Saved memory <literal>');
  assert.match(await page.locator('#tm-suggestions').textContent(), /Saved memory <literal>/);
  const applied = await page.evaluate(() => {
    document.querySelector('#tm-suggestions button').click();
    return window._activeReviewTextarea.value;
  });
  assert.equal(applied, 'Saved memory <literal>');
  const locked = await page.evaluate(saved => {
    const previous = window._activeReviewTextarea;
    const stale = document.querySelector('#tm-suggestions button');
    renderReviewTable([{id:saved.id, project_id:saved.projectId, document_id:saved.documentId, entry_id:saved.entryId,
      source:saved.source, target:'Locked text', is_locked:true}]);
    const field = document.querySelector('#review-content-body textarea');
    field.dispatchEvent(new Event('focus'));
    previous.dispatchEvent(new Event('focus'));
    stale.click();
    return {readOnly:field.readOnly, active:window._activeReviewTextarea === field, text:field.value,
      cleared:!document.querySelector('#tm-suggestions button')};
  }, saved);
  assert.deepEqual(locked, {readOnly:true,active:true,text:'Locked text',cleared:true});
  assert.deepEqual(errors, []);
  assert.ok(calls.length >= 3);
  for (const call of calls) {
    assert.ok(call.url.includes(`/api/v1/projects/${saved.projectId}/`));
    assert.equal(call.method, 'POST');
    assert.equal(new URL(call.url).search, '');
    assert.equal(call.body.source.toLowerCase(), saved.source.toLowerCase());
  }
  assert.ok(calls.some(c => c.url.endsWith('/review/translation-memory/suggestions')));
});

for (const width of [390,1280]) test(`TM keyboard applies only on request and keeps the draft safe at ${width}px`, async ({page}) => {
  await page.setViewportSize({width,height:844});
  await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.fallback():r.abort());
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));
  await page.goto(`${origin}/editor/${fixture.folder}/`);await page.evaluate(()=>scriptNekoTestDOM.ready());
  const text='Pamięć <literal> & znaki';
  await page.evaluate(async text=>{await scriptNekoTestDOM.saveCurrent(text);ScriptNekoEditor.actions.switchV2Tab('tm');},text);
  const entry=await page.evaluate(()=>scriptNekoTestHTTP.current());
  // This case exercises an unsaved draft. A real autosave replaces the exact
  // TM record, so keep outgoing writes pending until the keyboard/read checks
  // finish. Release them to the real backend afterwards, without a mocked ACK.
  let releaseWrites;
  const writesPending=new Promise(resolve=>releaseWrites=resolve);
  await page.route(`**/documents/${entry.document_id}/entries/${entry.id}`,async route=>{
    if(route.request().method()==='PATCH')await writesPending;
    await route.fallback();
  });
  const target=page.locator('#tgt-ta'),card=page.locator('#tm-inline .tm-card');
  let release,held=false;
  try {
    await target.fill('Mój szkic');await page.evaluate(()=>void 0);
    await page.evaluate(async()=>ScriptNekoEditor.actions.refreshTM((await scriptNekoTestHTTP.current()).source_text,''));
    await expect(card).toHaveCount(1);await expect(card).toContainText(text);
    await expect(target).toHaveValue('Mój szkic');await expect(target).toBeFocused();
    await card.focus();await page.keyboard.press('Enter');
    await expect(target).toHaveValue(text);await expect(target).toBeFocused();
    await page.evaluate(()=>void 0);
    await target.fill('Kolejny szkic');await page.evaluate(()=>void 0);
    await card.focus();await page.keyboard.press('Space');
    await expect(target).toHaveValue(text);await expect(target).toBeFocused();
    await page.evaluate(()=>{void 0;document.getElementById('tgt-ta').readOnly=true;document.getElementById('tgt-ta').value='Zablokowane';});
    await card.focus();await page.keyboard.press('Enter');
    await expect(target).toHaveValue('Zablokowane');await expect(card).toBeFocused();
    await page.evaluate(()=>document.getElementById('tgt-ta').readOnly=false);
    await page.route('**/translation-memory/suggestions',async r=>{const response=await r.fetch();held=true;await new Promise(resolve=>release=resolve);await r.fulfill({response});},{times:1});
    await page.evaluate(async()=>{window.pendingTM=ScriptNekoEditor.actions.refreshTM((await scriptNekoTestHTTP.current()).source_text,'');});
    await expect.poll(()=>held).toBe(true);await expect(card).toHaveCount(0);
    await target.fill(text);await page.evaluate(()=>void 0);
    release();await page.evaluate(()=>pendingTM);
    await expect(card).toHaveCount(0);await expect(target).toHaveValue(text);await expect(target).toBeFocused();
    await target.fill('Szkic po błędzie');await page.evaluate(()=>void 0);
    await page.route('**/translation-memory/suggestions',r=>r.fulfill({status:503,json:{success:false,error:'TM unavailable'}}),{times:1});
    await page.evaluate(async()=>ScriptNekoEditor.actions.refreshTM((await scriptNekoTestHTTP.current()).source_text,''));
    await expect(card).toHaveCount(0);await expect(target).toHaveValue('Szkic po błędzie');await expect(target).toBeFocused();
    await expect(page.locator('#tm-inline [role="status"]')).toHaveText('TM unavailable');
    await expect(page.locator('#tm-inline button[data-i18n="avatars.retry"]')).toHaveCount(1);
    await page.evaluate(async()=>ScriptNekoEditor.actions.refreshTM((await scriptNekoTestHTTP.current()).source_text,''));
    await expect(card).toHaveCount(1);await expect(target).toHaveValue('Szkic po błędzie');
  } finally {
    release?.();releaseWrites();
    const saved=await page.evaluate(()=>{
      const field=document.getElementById('tgt-ta');
      return field.readOnly||scriptNekoTestDOM.saveCurrent(field.value);
    });
    assert.equal(saved,true,'Released draft must settle through the real save path');
  }
});
