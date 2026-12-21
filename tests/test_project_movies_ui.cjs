// SPDX-License-Identifier: GPL-3.0-only
'use strict';
const {test, expect} = require('@playwright/test');
const {createHash} = require('node:crypto');
const fs = require('node:fs/promises');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN;

// Synthetic, seekable, five-second purple VP8 clip. Generate the bytes with:
// ffmpeg -f lavfi -i color=c=0x5b45c9:s=160x90:r=2:d=5 -an -c:v libvpx
//   -threads 1 -g 2 -fflags +bitexact -flags:v +bitexact sample.webm
// A regular output file gives Chromium a finite duration without player mocks.
const webm = Buffer.from(require('node:fs').readFileSync(require('node:path').join(__dirname,'fixtures/wizard-vp8.webm.b64'),'ascii'),'base64');
const hash = createHash('sha256').update(webm).digest('hex');
const movie = (buffer = webm) => ({name: 'sample.webm', mimeType: 'video/webm', buffer});

async function setup(page, mobile = false) {
  await page.setViewportSize(mobile ? {width: 390, height: 844} : {width: 1366, height: 768});
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    return url.origin === origin ? route.fallback() : route.abort();
  });
  await page.goto(origin + '/__fixture_login');
  await page.waitForFunction(() => typeof scriptNekoApi !== 'undefined');
  const project = await page.evaluate(() =>
    scriptNekoApi.request('/__fixture_graphics_project', {method: 'POST', json: {}}));
  await page.goto(origin + project.url.replace('#tab=graphics', '#tab=editor'));
  await expect(page.locator('html')).toHaveAttribute('data-editor-ready', 'true');
  if (mobile && await page.locator('.v3-menu-toggle').getAttribute('aria-expanded') !== 'true') {
    await page.locator('.v3-menu-toggle').click();
  }
  await page.locator('#v3-sidebar a[data-v3-tab="movies"]').click();
  await expect(page.locator('#movies-workspace')).toBeVisible();
  await expect(page.locator('#movies-browse')).toBeVisible();
  // Wait for the initial inventory. setInputFiles bypasses the disabled browse button.
  await expect(page.locator('#movies-browse')).toBeEnabled({timeout:20000});
  return project;
}

async function opened(page) {
  const video = page.locator('#movies-video');
  await expect(video).toBeVisible();
  await expect(video).toHaveJSProperty('duration', 5);
  await expect(video).toHaveJSProperty('videoWidth', 160);
  await expect(page.locator('#movies-add')).toBeEnabled();
  expect(await video.evaluate(element => element.currentSrc)).toMatch(/^blob:/);
}

async function reconnect(page, input) {
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'), page.locator('#movies-browse').click()
  ]);
  await chooser.setFiles(input);
}

async function srt(page) {
  await page.locator('#movies-format').selectOption({label: 'SRT'});
  const [download] = await Promise.all([
    page.waitForEvent('download'), page.locator('#movies-export').click()
  ]);
  expect(download.suggestedFilename()).toMatch(/\.srt$/i);
  expect(await download.failure()).toBeNull();
  return (await fs.readFile(await download.path(), 'utf8')).replace(/^\uFEFF/, '').replace(/\r\n/g, '\n').trimEnd();
}

test('wizard media is scoped, playable after navigation and reload, and never sent with subtitles', async ({page}) => {
  const project = await setup(page);
  const transfers = [];
  page.on('request', request => {
    const body = request.postDataBuffer();
    if (body && (body.includes(webm) || body.includes(Buffer.from(webm.toString('base64'))))) {
      transfers.push(request.url());
    }
  });
  await page.goto(origin + '/');
  await page.waitForFunction(() => window.ScriptNekoGameAssets && window.ScriptNekoWizardVideos);
  const facts = await page.evaluate(async ({id,data}) => {
    const api = window.ScriptNekoWizardVideos;
    const file = new File([Uint8Array.from(atob(data),c => c.charCodeAt(0))],'sample.webm');
    Object.defineProperty(file,'webkitRelativePath',{value:'Game/Movies/sample.webm'});
    await api.save(id,await api.scan([file],{directory:true}),true);
    const first = await api.load(id);
    const other = await api.load('1'.repeat(32));
    const account = document.querySelector('meta[name="scriptneko-user-id"]');
    const previous = account.content;
    account.content = '234';
    const differentAccount = await api.load(id);
    account.content = previous;
    return {first:first.items[0].info,other,differentAccount};
  },{id:project.project_id,data:webm.toString('base64')});
  expect(facts).toEqual({first:{name:'Movies/sample.webm',size:webm.length,fingerprint:hash},
    other:null,differentAccount:null});
  await page.goto(origin + project.url.replace('#tab=graphics','#tab=movies'));
  const catalog = page.locator('#movies-catalog');
  const select = async () => {
    await expect(catalog.locator('option')).toHaveCount(2);
    await expect(catalog).toContainText('Movies/sample.webm');
    await catalog.selectOption({index:1});
    await opened(page);
  };
  await select();
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('Caption');
  await page.locator('#movies-save').click();
  await expect(catalog).toContainText(' · 1');
  await page.reload();
  await select();
  await expect(page.locator('#movies-text')).toHaveValue('Caption');
  await page.evaluate(id => window.ScriptNekoWizardVideos.clear(id),project.project_id);
  expect(await page.evaluate(id => window.ScriptNekoWizardVideos.load(id),project.project_id)).toBeNull();
  expect(transfers).toEqual([]);
});

test('play local video, save subtitles, verify file identity after reload and download SRT', async ({page}) => {
  const project = await setup(page);
  const transfers = [];
  page.on('request', request => {
    const data = request.postDataBuffer();
    if (data && (data.includes(webm) || data.includes(Buffer.from(webm.toString('base64'))))) {
      transfers.push(request.url());
    }
  });
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  const video = page.locator('#movies-video');
  await video.evaluate(element => element.play());
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeGreaterThan(0.1);
  await video.evaluate(element => {
    element.pause();
    element.currentTime = 0;
  });
  await expect(page.locator('#movies-clock')).toHaveText('00:00:00.000');
  await page.locator('#movies-add').click();
  const translation = 'Pierwsza linia\nDruga linia ✨';
  await page.locator('#movies-text').fill(translation);
  await expect(page.locator('#movies-preview')).toHaveText(translation);
  const start = await page.locator('#movies-start').inputValue();
  const end = await page.locator('#movies-end').inputValue();
  const [saved] = await Promise.all([
    page.waitForResponse(response => {
      const url = new URL(response.url());
      return url.pathname === '/api/v1/projects/' + project.project_id + '/video-subtitles' &&
        response.request().method() === 'PUT';
    }),
    page.locator('#movies-save').click()
  ]);
  expect(saved.ok()).toBe(true);
  const request = saved.request().postDataJSON();
  expect(request).toMatchObject({
    name: 'sample.webm', size: webm.length, fingerprint: hash, duration_ms: 5000,
    expected_revision: 0, cues: [{start_ms: 0, text: translation}]
  });
  const result = await saved.json();
  expect(result).toMatchObject({success: true, track: {fingerprint: hash, cues: [{text: translation}]}});
  const trackId = String(result.track.id);
  const catalog = page.locator('#movies-catalog');
  await expect(catalog).toHaveValue(trackId);
  const expected = '1\n' + start.replace('.', ',') + ' --> ' + end.replace('.', ',') + '\n' + translation;
  expect(await srt(page)).toBe(expected);

  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-editor-ready', 'true');
  await expect(page.locator('#movies-workspace')).toBeVisible();
  await catalog.selectOption({value: trackId});
  await expect(page.locator('#movies-list')).toContainText('Pierwsza linia');
  await expect(video).toBeHidden();
  // Only an EBML Void padding byte changes. Both files play for five seconds.
  const wrong = Buffer.from(webm);
  wrong[125] ^= 1;
  const status = page.locator('#movies-status');
  await reconnect(page, movie(wrong));
  await expect(status).toHaveAttribute('data-error', /.*/);
  await expect(video).toBeHidden();
  await expect(catalog).toHaveValue(trackId);
  await reconnect(page, movie());
  await opened(page);
  await expect(page.locator('#movies-list')).toContainText('Pierwsza linia');
  expect(await srt(page)).toBe(expected);
  expect(transfers).toEqual([]);
});

test('mobile SRT import separates source and translation and fits a narrow viewport', async ({page}) => {
  await setup(page, true);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  const source = 'One small step\nSecond line';
  const timing = '00:00:00,250 --> 00:00:03,500';
  await page.locator('#movies-file').setInputFiles({
    name: 'example.srt', mimeType: 'application/x-subrip',
    buffer: Buffer.from('\uFEFF1\r\n' + timing + '\r\n' + source.replace('\n', '\r\n') + '\r\n')
  });
  await expect(page.locator('#movies-list')).toContainText('One small step');
  if (!await page.locator('#movies-edit').isVisible()) await page.locator('#movies-list button').first().click();
  const original = page.locator('#movies-source');
  await expect(original).toHaveValue(source);
  await expect(original).toHaveJSProperty('readOnly', true);
  const translation = page.locator('#movies-text');
  await expect(translation).toHaveValue('');
  await expect(page.locator('#movies-start')).toHaveValue('00:00:00.250');
  await expect(page.locator('#movies-end')).toHaveValue('00:00:03.500');
  const translated = 'Mały krok\nDruga linia';
  await translation.fill(translated);
  await expect(original).toHaveValue(source);
  await page.locator('#movies-workspace .mv-style summary').click();
  for (const id of ['stage', 'add', 'save', 'export', 'source', 'text', 'style', 'split']) {
    const control = page.locator('#movies-' + id);
    await expect(control).toBeVisible();
    const box = await control.boundingBox();
    expect(box.x, id).toBeGreaterThanOrEqual(-1);
    expect(box.x + box.width, id).toBeLessThanOrEqual(391);
  }
  const overflow = await page.locator('#movies-workspace').evaluate(node => node.scrollWidth - node.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  expect(await srt(page)).toBe('1\n' + timing + '\n' + translated);
});

test('edit timings, split, export styled subtitles and confirm removal', async ({page}) => {
  const project = await setup(page);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  const field = page.locator('#movies-text');
  await field.fill('First second');
  const end = page.locator('#movies-end');
  await end.fill('00:00:06.000');
  await end.press('Tab');
  await expect(end).toHaveAttribute('aria-invalid','true');
  await expect(end).toHaveValue('00:00:06.000');
  await expect(page.locator('#movies-timing-warning')).toBeVisible();
  await expect(page.locator('#movies-save')).toBeDisabled();
  await end.fill('00:00:04.000');
  await end.press('Tab');
  await expect(end).toHaveValue('00:00:04.000');
  await expect(page.locator('#movies-timing-warning')).toBeHidden();
  await expect(page.locator('#movies-save')).toBeEnabled();
  await page.locator('#movies-seek').evaluate(input => {
    input.value = '1500';
    input.dispatchEvent(new Event('input'));
  });
  await field.evaluate(input => input.setSelectionRange(5,5));
  await page.locator('#movies-split').click();
  await expect(field).toHaveValue('second');
  await expect(page.locator('#movies-list button')).toHaveCount(2);
  await expect(page.locator('#movies-start')).toHaveValue('00:00:01.500');
  await page.locator('.mv-style summary').click();
  await page.locator('#movies-style [name="bold"]').check();
  await page.locator('#movies-style [name="fontSize"]').fill('64');
  await page.locator('#movies-style [name="alignment"]').selectOption('8');
  await expect(page.locator('#movies-preview')).toHaveAttribute('data-pos','8');
  await page.locator('#movies-format').selectOption({label:'ASS'});
  const [download] = await Promise.all([page.waitForEvent('download'),page.locator('#movies-export').click()]);
  const script = await fs.readFile(await download.path(),'utf8');
  expect(script).toContain('Style: Default,Arial,64,');
  expect(script).toContain('Dialogue: 0,0:00:01.50,0:00:04.00,');
  await page.locator('#movies-save').click();
  const remove = page.locator('#movies-remove');
  await expect(remove).toBeVisible();
  await remove.click();
  await page.locator('#movies-confirm [value="cancel"]').click();
  await expect(remove).toBeVisible();
  await remove.click();
  await page.locator('#movies-confirm [value="yes"]').click();
  await expect(page.locator('#movies-list button')).toHaveCount(0);
  await expect(page.locator('#movies-video')).toBeHidden();
  const result = await page.evaluate(pid => scriptNekoApi.request('/api/v1/projects/'+pid+'/video-subtitles'),project.project_id);
  expect(result.tracks).toEqual([]);
});

test('a concurrent change cannot overwrite a draft, replace requires confirmation and revoked access clears media', async ({page}) => {
  const project = await setup(page);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  const field = page.locator('#movies-text');
  await field.fill('Draft 1');
  await page.locator('#movies-save').click();
  await expect(page.locator('#movies-remove')).toBeVisible();
  await field.fill('Keep local');
  await page.locator('#movies-file').setInputFiles({
    name:'intro.vtt', mimeType:'text/vtt', buffer:Buffer.from('WEBVTT\n\n00:00:00.500 --> 00:00:01.500\nSource\n')
  });
  await page.locator('#movies-confirm [value="cancel"]').click();
  await expect(field).toHaveValue('Keep local');
  await page.evaluate(async pid => {
    const url = '/api/v1/projects/'+pid+'/video-subtitles';
    const {tracks:[{id}]} = await scriptNekoApi.request(url);
    const {track:{name,size,fingerprint,duration_ms,style,cues,revision}} = await scriptNekoApi.request(url+'/'+id);
    cues[0].text = 'Other revision';
    await scriptNekoApi.request(url,{method:'PUT',json:{name,size,fingerprint,duration_ms,style,cues,expected_revision:revision}});
  },project.project_id);
  await page.locator('#movies-save').click();
  await expect(page.locator('#movies-status')).toHaveAttribute('data-error',/.*/);
  await expect(field).toHaveValue('Keep local');
  await page.locator('#movies-refresh').click();
  await page.locator('#movies-confirm [value="yes"]').click();
  await expect(field).toHaveValue('Other revision');
  await page.evaluate(pid => document.dispatchEvent(new CustomEvent('module-access:stale',{detail:{project_id:pid}})),project.project_id);
  await expect(page.locator('#movies-video')).toBeHidden();
  await expect(page.locator('#movies-video')).not.toHaveAttribute('src',/.+/);
  await expect(field).toHaveValue('');
  await expect(page.locator('#movies-list button')).toHaveCount(0);
  await expect(page.locator('#movies-media')).toBeHidden();
  await expect(page.locator('#movies-open')).toBeDisabled();
});

test('an unrelated access change preserves the dirty subtitle and original revision on reload', async ({page}) => {
  const project = await setup(page);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  const field = page.locator('#movies-text');
  await field.fill('INITIAL');
  await page.locator('#movies-save').click();
  await expect(page.locator('#movies-remove')).toBeVisible();
  await field.fill('UNSAVED SUBTITLE');
  await page.evaluate(async pid => {
    const url = '/api/v1/settings/module-access/projects/'+pid;
    const before = await scriptNekoApi.request(url);
    await scriptNekoApi.request(url,{method:'PATCH',json:{
      operation_id:scriptNekoApi.operationId(), revision:before.revision, modules:{...before.modules,statistics:false}
    }});
  },project.project_id);
  await page.locator('#module-access-reload-notice button').click();
  await expect(field).toBeVisible();
  await expect(field).toHaveValue('UNSAVED SUBTITLE');
  await expect(page.locator('#movies-save')).toBeEnabled();
  await field.fill('SECOND EDIT');
  page.once('dialog',dialog => dialog.accept());
  await page.reload();
  await expect(field).toHaveValue('SECOND EDIT');
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith('/video-subtitles') && r.request().method()==='PUT'),
    page.locator('#movies-save').click()
  ]);
  expect(response.ok()).toBe(true);
  expect(response.request().postDataJSON().expected_revision).toBe(1);
  await expect(page.locator('#movies-status')).toHaveAttribute('data-state','done');
  expect(await page.evaluate(() => Object.keys(sessionStorage).filter(key => key.includes('subtitle-reload')))).toEqual([]);
});

test('a full tab store offers a local subtitle backup after checking permission', async ({page}) => {
  const project = await setup(page);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('MY UNSAVED LINE');
  await page.evaluate(pid => {
    const write = Storage.prototype.setItem;
    Storage.prototype.setItem = function(key, value) {
      if (key.includes('subtitle-reload')) throw new DOMException('Full','QuotaExceededError');
      return write.call(this,key,value);
    };
    window.dispatchEvent(new CustomEvent('module-access:changed',{detail:{kind:'project',subject_id:pid}}));
  },project.project_id);
  const [backup] = await Promise.all([
    page.waitForEvent('download'), page.locator('#movies-rescue').click()
  ]);
  expect(backup.suggestedFilename()).toBe('ScriptNeko-subtitles.json');
  const data = JSON.parse(await fs.readFile(await backup.path(),'utf8'));
  expect(data.track.cues[0].text).toBe('MY UNSAVED LINE');
  expect(data.track.revision).toBe(0);
});

test('a cached video panel stays concealed until the restored page checks access', async ({page}) => {
  await setup(page);
  const panel = page.locator('#movies-workspace');
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})));
  await expect(panel).toBeHidden();
  await expect(panel).toHaveJSProperty('inert',true);
  let release;
  const blocked = new Promise(resolve => { release = resolve; });
  await page.route('**/video-subtitles',async route => {
    await blocked;
    await route.continue();
  });
  const checked = page.waitForRequest(req => req.url().endsWith('/video-subtitles'));
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
  await checked;
  await expect(panel).toBeHidden();
  release();
  await expect(panel).toBeVisible();
  await expect(panel).toHaveJSProperty('inert',false);
});

test('membership loss while a draft is open clears the track and offers no download', async ({page}) => {
  const project = await setup(page);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('LOCAL');
  await page.route('**/video-subtitles',route => route.fulfill({status:403,json:{success:false,code:'forbidden'}}));
  await page.evaluate(pid => window.dispatchEvent(new CustomEvent('module-access:changed',{
    detail:{kind:'project',subject_id:pid}
  })),project.project_id);
  await expect(page.locator('#movies-text')).toHaveValue('');
  await expect(page.locator('#movies-rescue')).toHaveCount(0);
  expect(await page.evaluate(() => Object.keys(sessionStorage).filter(key => key.includes('subtitle-reload')))).toEqual([]);
});

test('video profiles are fetched only on first opening Videos', async ({page}) => {
  const requests = [];
  page.on('request',req => {
    if (new URL(req.url()).pathname.endsWith('/movie-profile-data.js')) requests.push(req);
  });
  await page.goto(origin+'/__fixture_login');
  const project = await page.evaluate(() => scriptNekoApi.request('/__fixture_graphics_project',{method:'POST',json:{}}));
  await page.goto(origin+project.url.replace('#tab=graphics','#tab=editor'));
  await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
  expect(requests).toHaveLength(0);
  await page.locator('#v3-sidebar a[data-v3-tab="movies"]').click();
  await expect.poll(() => requests.length).toBe(1);
  await page.locator('#v3-sidebar a[data-v3-tab="editor"]').click();
  await page.locator('#v3-sidebar a[data-v3-tab="movies"]').click();
  await expect(page.locator('#movies-workspace')).toBeVisible();
  expect(requests).toHaveLength(1);
});

test('disabling videos removes the tab, refuses the deep link and denies the API', async ({page}) => {
  const project = await setup(page);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('Revoke access to this draft');
  await page.evaluate(async pid => {
    const url = '/api/v1/settings/module-access/projects/'+pid;
    const before = await scriptNekoApi.request(url);
    await scriptNekoApi.request(url,{method:'PATCH',json:{
      operation_id:scriptNekoApi.operationId(), revision:before.revision, modules:{...before.modules,movies:false}
    }});
  }, project.project_id);
  await expect(page.locator('#module-access-reload-notice')).toBeVisible();
  await expect(page.locator('main.v3-main')).toHaveAttribute('inert','');
  await expect(page.locator('#movies-open')).toBeDisabled();
  await expect(page.locator('#movies-text')).toHaveValue('');
  expect(await page.evaluate(() => Object.keys(sessionStorage).filter(key => key.includes('subtitle-reload')))).toEqual([]);
  // The current URL already points at the video tab. A hash-only navigation
  // would keep the previous page and the stale access notice.
  expect(new URL(page.url()).hash).toContain('tab=movies');
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-editor-ready','true');
  await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
  await expect(page.locator('#v3-sidebar [data-v3-tab="movies"]')).toHaveCount(0);
  await expect(page.locator('#movies-workspace')).toHaveCount(0);
  expect(await page.evaluate(async pid => {
    const result = await fetch('/api/v1/projects/'+pid+'/video-subtitles');
    return result.status;
  },project.project_id)).toBe(403);
});

test('folder matches only verified profile clips and preserves directory tracks on save', async ({page},testInfo) => {
  const folder = testInfo.outputPath('game');
  await fs.mkdir(folder,{recursive:true});
  await fs.writeFile(folder+'/sample.webm',webm);
  const mismatch = Buffer.from(webm);
  mismatch[125] ^= 1;
  await fs.writeFile(folder+'/wrong.webm',mismatch);
  await page.context().addInitScript(data => {
    Object.defineProperty(window,'ScriptNekoMovieProfiles',{value:data});
  },['sample.webm','wrong.webm'].map(name=>({app:'999',name:'game/'+name,size:webm.length,fingerprint:hash,type:'video/webm'})));
  await setup(page);
  await page.locator('#movies-directory').setInputFiles(folder);
  await opened(page);
  await expect(page.locator('#movies-catalog option')).toHaveCount(2);
  await expect(page.locator('#movies-name')).toHaveText('game/sample.webm');
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('Testing');
  await page.locator('#movies-save').click();
  await expect(page.locator('#movies-remove')).toBeVisible();
  await expect(page.locator('#movies-catalog option')).toHaveCount(2);
});

async function seekKey(page,tick) {
  await page.locator('#movies-key-time').evaluate((node,t) => {
    node.value = t;
    node.dispatchEvent(new Event('input',{bubbles:true}));
  },tick);
  await expect(page.locator('#movies-key-time')).toHaveValue(String(tick));
}
async function dragBy(page,element,dx,dy) {
  await element.scrollIntoViewIfNeeded();
  const box = await element.boundingBox();
  const x = box.x + box.width/2, y = box.y + box.height/2;
  await page.mouse.move(x,y);
  await page.mouse.down();
  await page.mouse.move(x+dx,y+dy,{steps:6});
  await page.mouse.up();
}
test('animation follows the mouse and survives undo, playback, save, reload and ASS round trip', async ({page}) => {
  const errors = [];
  page.on('pageerror',err => errors.push(err.message));
  await setup(page);
  await page.setViewportSize({width:1440,height:940});
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('Neon sign');
  const caption = page.locator('.mv-caption');
  const keys = page.locator('#movies-key-marks button');
  const field = name => page.locator('#movies-transform [name="'+name+'"]');
  const pose = async () => Promise.all(['x','y'].map(async name => Number(await field(name).inputValue())));
  await dragBy(page,caption,-70,-80);
  await expect(keys).toHaveCount(1);
  const a = await pose();
  expect(a[0]).toBeLessThan(45);
  expect(a[1]).toBeLessThan(70);
  await seekKey(page,10000);
  await dragBy(page,caption,140,-35);
  await expect(keys).toHaveCount(2);
  const b = await pose();
  expect(b[0]).toBeGreaterThan(55);
  expect(b[1]).toBeLessThan(a[1]);
  await page.locator('#movies-motion-undo').click();
  await expect(keys).toHaveCount(1);
  expect(await pose()).toEqual(a);
  await dragBy(page,caption,140,-35);
  await expect(keys).toHaveCount(2);
  for (const [name,value] of [['rotation','24'],['scale','160'],['opacity','80'],['layer','4']]) {
    await field(name).fill(value);
    await field(name).press('Tab');
  }
  await expect(caption).toHaveCSS('z-index','4');
  await page.locator('#movies-easing').selectOption('smooth');
  await seekKey(page,5000);
  const mid = await pose();
  expect(mid[0]).toBeCloseTo((a[0]+b[0])/2,1);
  await expect(field('rotation')).toHaveValue('12');
  await expect(field('scale')).toHaveValue('130');
  await expect(field('opacity')).toHaveValue('90');
  await expect(caption.locator('span')).toHaveCSS('opacity','0.9');
  await expect(page.locator('#movies-motion-plain')).toBeVisible();
  await page.locator('#movies-key-toggle').click();
  await expect(keys).toHaveCount(3);
  await dragBy(page,keys.nth(1),-70,0);
  expect(Number(await keys.nth(1).getAttribute('data-tick'))).toBeLessThan(4700);
  await page.locator('#movies-key-next').click();
  await expect(field('rotation')).toHaveValue('24');
  await page.locator('#movies-key-prev').click();
  await page.locator('#movies-key-toggle').click();
  await expect(keys).toHaveCount(2);
  await page.locator('#movies-motion-play').click();
  const video = page.locator('#movies-video');
  await expect(video).toHaveJSProperty('paused',false);
  await expect(video).toHaveJSProperty('paused',true);
  await expect(page.locator('#movies-key-time')).toHaveValue('10000');
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith('/video-subtitles') && r.request().method()==='PUT'),
    page.locator('#movies-save').click()
  ]);
  expect(response.ok()).toBe(true);
  const {track} = await response.json();
  expect(track.cues[0].motion).toMatchObject({layer:4,easing:'smooth',keys:[{t:0},{t:10000,rotation:24}]});
  await expect(page.locator('#movies-save')).toBeDisabled();
  await page.reload();
  await expect(page.locator('#movies-workspace')).toBeVisible();
  await page.locator('#movies-catalog').selectOption({value:track.id});
  await expect(keys).toHaveCount(2);
  await expect(page.locator('#movies-motion-play')).toBeDisabled();
  await seekKey(page,5000);
  expect(await pose()).toEqual(mid);
  await page.locator('#movies-format').selectOption({label:'ASS'});
  await expect(page.locator('#movies-motion-plain')).toBeHidden();
  const [download] = await Promise.all([page.waitForEvent('download'),page.locator('#movies-export').click()]);
  const buffer = await fs.readFile(await download.path());
  expect(buffer.toString()).toContain('\\move(');
  await page.locator('#movies-file').setInputFiles({name:'motion.ass',mimeType:'text/plain',buffer});
  await page.locator('#movies-confirm [value="yes"]').click();
  await expect(page.locator('#movies-source')).toHaveValue('Neon sign');
  await expect(keys).toHaveCount(2);
  await seekKey(page,5000);
  expect(await pose()).toEqual(mid);
  await expect(field('layer')).toHaveValue('4');
  expect(errors).toEqual([]);
});

test('animation presets, split, overlapping layers and reset remain independent', async ({page}) => {
  const errors = [];
  page.on('pageerror',err => errors.push(err.message));
  await setup(page);
  await page.locator('#movies-media').setInputFiles(movie());
  await opened(page);
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('First');
  const keys = page.locator('#movies-key-marks button');
  const preset = page.locator('#movies-preset');
  await preset.selectOption('fade');
  await expect(keys).toHaveCount(4);
  await preset.selectOption('zoom');
  await page.locator('#movies-confirm [value="cancel"]').click();
  await expect(keys).toHaveCount(4);
  await page.locator('#movies-split').click();
  await expect(page.locator('#movies-list button[data-motion]')).toHaveCount(2);
  await expect(keys).toHaveCount(3);
  await page.locator('#movies-motion-reset').click();
  await expect(keys).toHaveCount(0);
  await expect(page.locator('#movies-list button[data-motion]')).toHaveCount(1);
  await page.locator('#movies-motion-undo').click();
  await expect(keys).toHaveCount(3);
  await preset.selectOption('slide');
  await page.locator('#movies-confirm [value="yes"]').click();
  await expect(keys).toHaveCount(2);
  await page.locator('#movies-add').click();
  await page.locator('#movies-text').fill('Second');
  await expect(page.locator('.mv-caption')).toHaveCount(2);
  await preset.selectOption('zoom');
  await expect(keys).toHaveCount(2);
  await page.locator('#movies-list button').nth(1).click();
  await seekKey(page,7500);
  await expect(page.locator('.mv-caption')).toHaveCount(2);
  await expect(page.locator('.mv-caption[data-selected]')).toHaveText('First');
  await expect(page.locator('#movies-list button[data-motion]')).toHaveCount(3);
  expect(errors).toEqual([]);
});
