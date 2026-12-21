"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const fs = require('node:fs');
const path = require('node:path');
const {
  execFileSync
} = require('node:child_process');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const credentials = '**/api/v1/projects/*/local-devices/credentials';
async function start(page) {
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin + '/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(() => ScriptNekoEditor.actions.openHookSettings());
  await page.locator('#luna-manual-setup > summary').click();
}
test('real pairing downloads a usable hook client and revoke invalidates its token', async ({
  page
}) => {
  await start(page);
  const requests = [];
  const projectId = await page.evaluate(() => scriptNekoTestHTTP.config().PROJECT_ID);
  const endpoint = origin + '/api/v1/projects/' + projectId + '/local-devices/credentials';
  page.on('request', r => {
    // The editor can prepare the native overlay in parallel with pairing.
    if (r.url() === endpoint) requests.push(r);
  });
  const downloaded = page.waitForEvent('download');
  await page.locator('button[onclick="ScriptNekoEditor.actions.downloadSelfbuildSnippet()"]').click();
  const download = await downloaded;
  expect(download.suggestedFilename()).toBe('selfbuild.py');
  const source = fs.readFileSync(await download.path(), 'utf8');
  const python = process.env.SCRIPTNEKO_TEST_PYTHON || path.resolve('.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  execFileSync(python, ['-c', "import sys; compile(sys.stdin.read(), 'selfbuild.py', 'exec')"], {
    input: source
  });
  expect(requests[0].postDataJSON()).toEqual({
    scope: 'hook'
  });
  expect(requests[0].headers()['x-csrf-token']).toBeTruthy();
  expect(source).toContain('Authorization');
  // Exercise the real credential without executing the downloaded game client.
  const token = source.match(/_CLIENT = LocalDeviceClient\([^\n]+, '([^']+)'\)/)[1];
  const statuses = await page.evaluate(async token => {
    const identity = await (await fetch('/api/v1/local-device/projects/' + scriptNekoTestHTTP.config().PROJECT_ID + '/hook/handshake', {
      headers: {
        Authorization: 'Bearer ' + token,
        'X-ScriptNeko-Device-API': '2'
      }
    })).json();
    const read = () => fetch('/api/v1/local-device/projects/' + identity.project_id + '/hook/translate', {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + token,
        'X-ScriptNeko-Device-API': '2',
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        text: ''
      })
    });
    const before = (await read()).status;
    await ScriptNekoEditor.actions.revokeLocalCredentials();
    return [before, (await read()).status];
  }, token);
  expect(statuses).toEqual([200, 401]);
  expect(requests.map(request => request.method())).toEqual(['POST','DELETE']);
  expect(requests[1].headers()['x-csrf-token']).toBeTruthy();
});
test('native launcher download uses v1 token in environment and launch blocks duplicate actions', async ({
  page
}) => {
  await start(page);
  await page.locator('#hook-launcher > summary').click();
  await page.locator('#launch-luna-path').fill('C:\\synthetic\\LunaTranslator.exe');
  await page.locator('#launch-luna-exec').fill('123');
  await page.locator('#launch-open-native-overlay').check();
  const downloaded = page.waitForEvent('download');
  await page.locator('button[onclick="ScriptNekoEditor.actions.downloadGameLauncher()"]').click();
  const download = await downloaded,
    bat = fs.readFileSync(await download.path(), 'utf8');
  const token = bat.match(/set "SCRIPTNEKO_DEVICE_TOKEN=([^"]+)"/)[1];
  expect(bat).not.toContain('--token');
  expect(bat).toContain('--project-id');
  expect(bat).not.toContain('--folder');
  expect(bat.split('--base')[1]).not.toContain(token);
  const valid = await page.evaluate(async token => {
    const response = await fetch('/api/v1/local-device/projects/' + scriptNekoTestHTTP.config().PROJECT_ID + '/native/handshake', {
      headers: {
        Authorization: 'Bearer ' + token,
        'X-ScriptNeko-Device-API': '2'
      }
    });
    return response.status;
  }, token);
  expect(valid).toBe(200);
  let release,
    entered,
    count = 0,
    sideActions = 0;
  page.on('request', r => {
    if (r.url().endsWith('/local-devices/credentials')) sideActions++;
  });
  const blocked = new Promise(r => release = r),
    reached = new Promise(r => entered = r);
  await page.route('**/api/v1/projects/*/local-devices/native-launch', async r => {
    count++;
    expect(r.request().postDataJSON()).toEqual({language:await page.locator('html').getAttribute('lang')});
    expect(r.request().headers()['x-csrf-token']).toBeTruthy();
    entered();
    await blocked;
    await r.fulfill({
      status: 503,
      json: {
        success: false,
        error: 'Synthetic launch failure'
      }
    });
  }, {
    times: 1
  });
  await page.evaluate(() => { ScriptNekoEditor.actions.closeHookSettings(); ScriptNekoEditor.actions.openOverlaySettings(); });
  await page.locator('#overlay-native-btn').click();
  await reached;
  await expect(page.locator('#overlay-native-btn')).toBeDisabled();
  await page.evaluate(() => Promise.all([ScriptNekoEditor.actions.launchNativeOverlay(), ScriptNekoEditor.actions.revokeLocalCredentials(), ScriptNekoEditor.actions.downloadSelfbuildSnippet()]));
  expect(count).toBe(1);
  expect(sideActions).toBe(0);
  release();
  await expect(page.locator('#overlay-native-btn')).toBeEnabled();
  await page.route('**/api/v1/projects/*/local-devices/native-launch', r => {
    count++;
    return r.fulfill({
      json: {
        success: true
      }
    });
  });
  await page.evaluate(() => ScriptNekoEditor.actions.openOverlaySettings());
  await page.locator('#overlay-native-btn').click();
  await expect(page.locator('#overlay-native-btn')).toBeEnabled();
  expect(count).toBe(2);
});
test('failed or malformed pairing produces no download and leaves retry available', async ({
  page
}) => {
  await start(page);
  let downloads = 0;
  page.on('download', () => downloads++);
  const button = page.locator('button[onclick="ScriptNekoEditor.actions.downloadSelfbuildSnippet()"]');
  for (const response of [{
    status: 503,
    json: {
      success: false,
      error: 'Synthetic failure'
    }
  }, {
    json: {
      success: true,
      token: 'unsafe\ncredential',
      hook_client: 'invalid'
    }
  }, {
    json: {
      success: true,
      token: 'synthetic-device-credential'
    }
  }]) {
    await page.route(credentials, r => r.fulfill(response), {
      times: 1
    });
    await page.evaluate(() => ScriptNekoEditor.actions.downloadSelfbuildSnippet());
    await expect(button).toBeEnabled();
  }
  expect(downloads).toBe(0);
  const downloaded = page.waitForEvent('download');
  await button.click();
  await downloaded;
  expect(downloads).toBe(1);
});
