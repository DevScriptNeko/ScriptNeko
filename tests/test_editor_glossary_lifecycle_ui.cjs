"use strict";
const {projectTab}=require('./editor_ui_public.cjs');

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const {
  chooseFile
} = require('./editor_ui_files.cjs');
async function api(page, method = 'GET', body) {
  const result = await page.evaluate(({
    method,
    body
  }) => {
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    return scriptNekoApi.result(`/api/v1/projects/${config.PROJECT_ID}/glossary`, {
      method,
      ...(body ? {
        json: body
      } : {})
    });
  }, {
    method,
    body
  });
  expect(result.success).toBe(true);
  return result;
}
async function start(page) {
  await page.setViewportSize({
    width: 1280,
    height: 900
  });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_hook', {
    method: 'POST',
    json: {}
  }));
  expect(typeof fixture.folder).toBe('string');
  expect(fixture.folder).not.toBe('');
  await page.goto(origin+`/editor/${fixture.folder}/`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await chooseFile(page, 'a.json');
  await expect(page.locator('#tgt-ta')).toBeVisible();
  await projectTab(page,'glossary');
  await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');
  await page.locator('#gls-sort').selectOption('stored');
}
async function transition(page, name) {
  await page.evaluate(name => window.dispatchEvent(new PageTransitionEvent(name, {
    persisted: true
  })), name);
}
for (const uncertain of [false, true]) test(`glossary ${uncertain ? 'lost' : 'valid'} receipt across suspension ${uncertain ? 'keeps the exact retry' : 'settles once without replay'}`, async ({
  page
}) => {
  await start(page);
  const bodies = [];
  let held = false,
    release;
  await page.route('**/api/v1/projects/*/glossary', async route => {
    if (route.request().method() !== 'PUT') return route.continue();
    bodies.push(route.request().postDataJSON());
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    if (bodies.length !== 1) return route.fulfill({
      response
    });
    held = true;
    await new Promise(resolve => release = resolve);
    return uncertain ? route.abort() : route.fulfill({
      response
    });
  });
  try {
    await page.locator('#gls-term').fill('Alpha');
    await page.locator('#gls-trans').fill('Suspended glossary write');
    await page.locator('#gls-submit-btn').click();
    await expect.poll(() => held).toBe(true);
    const committed = await api(page);
    expect(committed.terms).toHaveLength(1);
    await transition(page, 'pagehide');
    if (uncertain) await transition(page, 'pageshow');
    release();
    if (!uncertain) {
      await page.unrouteAll({
        behavior: 'wait'
      });
      await transition(page, 'pageshow');
    }
    await expect(page.locator('#gls-submit-btn')).toBeEnabled();
    await expect(page.locator('#glossary-list .gls-trans')).toHaveText('Suspended glossary write');
    expect(bodies).toHaveLength(1);
    if (uncertain) {
      await expect(page.locator('#gls-term')).toHaveValue('Alpha');
      await page.locator('#gls-submit-btn').click();
      await expect(page.locator('#gls-term')).toHaveValue('');
      expect(bodies).toHaveLength(2);
      expect(bodies[1]).toEqual(bodies[0]);
    } else await expect(page.locator('#gls-term')).toHaveValue('');
    const final = await api(page);
    expect(final.terms).toHaveLength(1);
    expect(final.revision).toBe(committed.revision);
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('resumed glossary draft retains its original CAS base until explicit reload and review', async ({
  page
}) => {
  await start(page);
  await page.locator('#gls-term').fill('Alpha');
  await page.locator('#gls-trans').fill('Original');
  await page.locator('#gls-submit-btn').click();
  await expect(page.locator('#glossary-list .gls-trans')).toHaveText('Original');
  await page.locator('#glossary-list [data-edit-id]').click();
  await page.locator('#gls-trans').fill('My preserved draft');
  await transition(page, 'pagehide');
  const previous = await api(page);
  await api(page, 'PUT', {
    revision: previous.revision,
    terms: previous.terms.map(row => ({
      ...row,
      translation: 'Other author'
    }))
  });
  await transition(page, 'pageshow');
  await expect(page.locator('#glossary-list .gls-trans')).toHaveText('Other author');
  await expect(page.locator('#gls-trans')).toHaveValue('My preserved draft');
  const rejected = page.waitForResponse(response => response.request().method() === 'PUT' && response.url().endsWith('/glossary'));
  await page.locator('#gls-submit-btn').click();
  expect((await rejected).status()).toBe(409);
  expect((await api(page)).terms[0].translation).toBe('Other author');
  await page.getByRole('button', {
    name: /Reload glossary|Odśwież glosariusz/
  }).click();
  await expect(page.getByRole('button', {
    name: /Reload glossary|Odśwież glosariusz/
  })).toHaveCount(0);
  await expect(page.locator('#gls-trans')).toHaveValue('My preserved draft');
  await page.locator('#gls-submit-btn').click();
  await expect(page.locator('#glossary-list .gls-trans')).toHaveText('My preserved draft');
  expect((await api(page)).terms[0].translation).toBe('My preserved draft');
});
test('late glossary read cannot paint over a fresh resumed snapshot', async ({
  page
}) => {
  await start(page);
  const initial = await api(page);
  await api(page, 'PUT', {
    revision: initial.revision,
    terms: [{
      id: 'term-stale',
      term: 'Alpha',
      translation: 'Fresh snapshot',
      notes: ''
    }]
  });
  let release,
    held = false;
  await page.route('**/api/v1/projects/*/glossary', async route => {
    if (route.request().method() !== 'GET' || held) return route.continue();
    const response = await route.fetch();
    const stale = await response.json();
    stale.terms[0].translation = 'Stale read';
    held = true;
    await new Promise(resolve => release = resolve);
    await route.fulfill({
      response,
      json: stale
    });
  });
  try {
    await projectTab(page,'editor');
    await expect(page.locator('#glossary-modal')).toBeHidden();
    await projectTab(page,'glossary');
    await expect.poll(() => held).toBe(true);
    await transition(page, 'pagehide');
    await transition(page, 'pageshow');
    await expect(page.locator('#glossary-list .gls-trans')).toHaveText('Fresh snapshot');
    release();
    await page.unrouteAll({
      behavior: 'wait'
    });
    await expect(page.locator('#glossary-list .gls-trans')).toHaveText('Fresh snapshot');
    await expect(page.locator('#glossary-list')).not.toContainText('Stale read');
  } finally {
    release?.();
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
