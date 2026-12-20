"use strict";

const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const {installProjectFixtures}=require('./project_identity_ui_helpers.cjs');
async function start(page) {
  await installProjectFixtures(page);
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto(origin+'/__fixture_login');
  await page.evaluate(() => scriptNekoTestDOM.ready());
  const fixture = await page.evaluate(() => scriptNekoApi.result('/__fixture_hook', {
    method: 'POST',
    json: {}
  }));
  expect(fixture).toHaveProperty('folder');
  const projectId = await page.evaluate(folder => fixtureProjectId(folder), fixture.folder);
  await page.goto(origin+`/editor/${fixture.folder}/?project_id=${projectId}`);
  await page.evaluate(() => scriptNekoTestDOM.ready());
  await page.evaluate(async () => {
    const files = await scriptNekoTestHTTP.request('/files');
    await ScriptNekoEditor.actions.openFile(files.files.find(row => row.file_key === 'a.json').file_key);
    ScriptNekoEditor.actions.openGlossary();
  });
  await expect(page.locator('#glossary-list')).toHaveAttribute('aria-busy','false');
  await page.locator('#gls-sort').selectOption('stored');
  return fixture;
}
async function create(page, translation = 'First translation') {
  await page.locator('#gls-term').fill('Alpha');
  await page.locator('#gls-trans').fill(translation);
  await page.locator('#gls-notes').fill('Note <literal>');
  await page.locator('#gls-submit-btn').click();
  await expect(page.locator('#glossary-list .gls-trans')).toHaveText(translation);
}
test('glossary saves feed configuration, preserve notes and refresh highlights without replacing translation drafts', async ({
  page
}) => {
  await start(page);
  await create(page);
  const state = await page.evaluate(async () => {
    document.getElementById('tgt-ta').value = 'Unsaved draft';
    const config = await scriptNekoTestHTTP.request('/configuration');
    await scriptNekoTestHTTP.request('/configuration', 'PATCH', {
      revision: config.revision,
      glossary: [{
        term: 'Alpha',
        trans: 'Configuration translation'
      }]
    });
    await ScriptNekoEditor.actions.refreshGlossary();
    return {
      draft: document.getElementById('tgt-ta').value,
      highlight: !!document.querySelector('#src-ta .gls-hl')
    };
  });
  expect(state).toEqual({
    draft: 'Unsaved draft',
    highlight: true
  });
  await expect(page.locator('#glossary-list')).toContainText('Configuration translation');
  await expect(page.locator('#glossary-list')).toContainText('Note <literal>');
  expect(await page.locator('#glossary-list literal').count()).toBe(0);
});
test('lost acknowledgement retries the identical replacement and creates one term', async ({
  page
}) => {
  await start(page);
  const bodies = [];
  let dropped = false;
  await page.route('**/api/v1/projects/*/glossary', async route => {
    if (route.request().method() !== 'PUT') return route.continue();
    bodies.push(route.request().postDataJSON());
    if (!dropped) {
      dropped = true;
      await route.fetch();
      return route.abort();
    }
    return route.continue();
  });
  await page.locator('#gls-term').fill('Alpha');
  await page.locator('#gls-trans').fill('Acknowledged retry');
  await page.locator('#gls-submit-btn').click();
  await expect(page.locator('#gls-submit-btn')).toBeEnabled();
  await expect(page.locator('#gls-term')).toHaveValue('Alpha');
  await page.locator('#gls-submit-btn').click();
  await expect(page.locator('#glossary-list .gls-item')).toHaveCount(1);
  expect(bodies).toHaveLength(2);
  expect(bodies[1]).toEqual(bodies[0]);
});
test('stale glossary form preserves the draft and rebases only after explicit reload', async ({
  page
}) => {
  await start(page);
  await create(page);
  await page.locator('#glossary-list .gls-action-btn').first().click();
  await page.locator('#gls-trans').fill('My draft');
  await page.evaluate(async () => {
    const state = await scriptNekoTestHTTP.request('/glossary');
    state.terms[0].translation = 'Other author';
    return scriptNekoTestHTTP.request('/glossary', 'PUT', {
      revision: state.revision,
      terms: state.terms
    });
  });
  await page.locator('#gls-submit-btn').click();
  const reload = page.getByRole('button', {
    name: /Reload glossary|Odśwież glosariusz/
  });
  await expect(reload).toBeVisible();
  await expect(page.locator('#gls-trans')).toHaveValue('My draft');
  expect((await page.evaluate(() => scriptNekoTestHTTP.request('/glossary'))).terms[0].translation).toBe('Other author');
  await reload.click();
  await expect(page.locator('#glossary-list')).toContainText('Other author');
  await expect(page.locator('#gls-trans')).toHaveValue('My draft');
  await page.locator('#gls-submit-btn').click();
  await expect(page.locator('#glossary-list .gls-trans')).toHaveText('My draft');
});
test('optional review panel uses canonical project ID and can update the shared glossary', async ({
  page
}) => {
  const fixture = await start(page);
  await create(page);
  const identity = await page.evaluate(() => scriptNekoTestHTTP.config().PROJECT_ID);
  await page.goto(origin+`/translator/${fixture.folder}/`);
  await page.evaluate(async id => {
    const box = document.createElement('div');
    box.id = 'review-glossary';
    document.body.append(box);
    await loadGlossary(id);
  }, identity);
  await expect(page.locator('#review-glossary')).toContainText('First translation');
  await page.locator('#review-glossary button').click();
  await expect(page.locator('#review-glossary')).toBeEmpty();
  const config = await page.evaluate(id => scriptNekoApi.request(`/api/v1/projects/${id}/configuration`), identity);
  expect(config.glossary).toEqual([]);
});
test('glossary pagination stays inside the owning module', async ({
  page
}) => {
  await start(page);
  const result = await page.evaluate(async () => {
    async function instance(label) {
      const doc = document.implementation.createHTMLDocument(label);
      doc.body.innerHTML = document.body.innerHTML;
      const terms = Array.from({
        length: 11
      }, (_, i) => ({
        id: String(i),
        term: label + ' ' + i,
        translation: '<literal> ' + i,
        notes: ''
      }));
      const module = ScriptNekoGlossary({
        canWrite: () => true,
        document: doc,
        window,
        selectedSource: () => null,
        t: key => key,
        esc: text => {const node=document.createElement('span');node.textContent=text;return node.innerHTML;},
        toast: () => {},
        onChanged: () => {},
        switchTab: () => {},
        createLifetime: () => ScriptNekoEditorLifetime.create(window),
        operationId: () => scriptNekoApi.operationId(),
        confirm: () => true,
        client: ScriptNekoGlossaryClient(async () => ({
          success: true,
          terms,
          revision: 'a'.repeat(64),
          conflicts: []
        }), '/glossary')
      });
      await module.loadGlossary();
      const sort=doc.getElementById('gls-sort');sort.value='stored';sort.dispatchEvent(new Event('change'));
      return {
        doc,
        module
      };
    }
    const first = await instance('A'),
      otherInstance = await instance('B'),
      a = first.doc,
      b = otherInstance.doc;
    a.querySelectorAll('.gls-page-btn')[1].click();
    const second = a.querySelector('#glossary-list .gls-term').textContent;
    const other = b.querySelector('#glossary-list .gls-term').textContent;
    a.querySelectorAll('.gls-page-btn')[0].click();
    const result = {
      second,
      other,
      first: a.querySelector('#glossary-list .gls-term').textContent,
      inline: a.querySelectorAll('#glossary-pagination [onclick]').length,
      literal: !a.querySelector('#glossary-list literal')
    };
    first.module.dispose();
    otherInstance.module.dispose();
    return result;
  });
  expect(result).toEqual({
    second: 'A 10',
    other: 'B 0',
    first: 'A 0',
    inline: 0,
    literal: true
  });
});
