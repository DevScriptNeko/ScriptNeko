"use strict";
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');


const {
  test,
  expect
} = require("./editor_ui_public.cjs");
const {openGlobalSettings,translationSection,configurePlugin,closePlugin}=require('./settings_ui_public.cjs');
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
async function start(page,configure=true) {
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
  await page.setViewportSize({
    width: 390,
    height: 844
  });
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  expect((await page.request.get(origin + '/__fixture_login', {maxRedirects: 0})).status()).toBe(302);
  await page.goto(origin + '/');
  await page.evaluate(() => I18N.ready);
  // Let the dashboard finish its first render before opening the mobile drawer.
  await expect(page.locator('#projects-container')).toHaveAttribute('aria-busy', 'false');
  await page.waitForFunction(() => Object.values(window.__projectsCache || {}).some(p => p.folder === 'Fixture'));
  await openGlobalSettings(page);
  // Opening the modal refreshes its localized labels. Finish that render
  // before selecting the narrow mobile provider tab.
  await page.evaluate(() => I18N.refresh());
  await translationSection(page,'providers');
  await expect(page.locator('[data-plugin-configure=deepseek]')).toBeEnabled();
  if(configure)await configurePlugin(page,'deepseek');
}
const card = page => page.locator('.plugin-card').filter({
  has: page.locator('#plugin-deepseek-model')
});
test('provider forms roundtrip legal budgets and reject retired or excessive fields without dispatch', async ({
  page
}) => {
  await start(page);
  const read = () => page.evaluate(() => scriptNekoApi.request('/api/v1/settings/plugins'));
  const original = await read(),
    budgets = Object.fromEntries(original.plugins.filter(p => ['deepseek', 'gemini'].includes(p.id)).map(p => [p.id, p.values.max_output_tokens]));
  const writes = [];
  await page.route('**/api/v1/settings/plugins/*', route => {
    if (route.request().method() === 'POST') writes.push(route.request().postDataJSON());
    return route.continue();
  });
  try {
    const deep = page.locator('#plugin-deepseek-max_output_tokens'),
      gem = page.locator('#plugin-gemini-max_output_tokens');
    await expect(deep).toHaveAttribute('min', '0');
    await expect(deep).toHaveAttribute('max', '393216');
    await expect(page.locator('label[for="plugin-deepseek-max_output_tokens"]')).toContainText('0 = domyślny budżet API');
    await configurePlugin(page,'gemini');
    await expect(page.locator('#plugin-gemini-temperature')).toHaveCount(0);
    await expect(page.locator('#plugin-gemini-top_p')).toHaveCount(0);
    await expect(gem).toHaveAttribute('min', '1');
    await expect(gem).toHaveAttribute('max', '65536');
    for (const [provider, budget] of [['deepseek', 0], ['deepseek', 393216], ['gemini', 65536]]) {
      const input = page.locator(`#plugin-${provider}-max_output_tokens`),
        form = input.locator('xpath=ancestor::form');
      await configurePlugin(page,provider);
      await input.fill(String(budget));
      const complete = page.waitForResponse(r => new URL(r.url()).pathname === `/api/v1/settings/plugins/${provider}` && r.request().method() === 'POST');
      await form.getByRole('button', {
        name: 'Zapisz plugin',
        exact: true
      }).click();
      expect((await complete).status()).toBe(200);
      const stored = (await read()).plugins.find(p => p.id === provider);
      expect(stored.values.max_output_tokens).toBe(budget);
      expect(stored.values.model).toBe(original.plugins.find(p => p.id === provider).values.model);
      expect(writes.at(-1).values.settings.max_output_tokens).toBe(budget);
      if (provider === 'gemini') {
        expect(writes.at(-1).values.settings).not.toHaveProperty('temperature');
        expect(writes.at(-1).values.settings).not.toHaveProperty('top_p');
      }
      await expect(form.getByRole('button', {
        name: 'Zapisz plugin',
        exact: true
      })).toBeEnabled();
    }
    await reloadProviders(page);
    await configurePlugin(page,'deepseek');
    await expect(deep).toHaveValue('393216');
    await configurePlugin(page,'gemini');
    await expect(gem).toHaveValue('65536');
    for (const [provider, budget] of [['deepseek', 393217], ['gemini', 65537]]) {
      const input = page.locator(`#plugin-${provider}-max_output_tokens`),
        form = input.locator('xpath=ancestor::form'),
        count = writes.length;
      await configurePlugin(page,provider);
      await input.fill(String(budget));
      expect(await input.evaluate(el => el.validity.rangeOverflow)).toBe(true);
      await form.getByRole('button', {
        name: 'Zapisz plugin',
        exact: true
      }).click();
      expect(writes.length).toBe(count);
    }
  } finally {
    // Restore only these synthetic settings through the same public command contract.
    await page.evaluate(async budgets => {
      for (const [id, max_output_tokens] of Object.entries(budgets)) {
        const current = (await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(p => p.id === id);
        await scriptNekoApi.request('/api/v1/settings/plugins/' + id, {
          method: 'POST',
          json: {
            revision: current.revision,
            operation_id: crypto.randomUUID(),
            values: {
              settings: {
                max_output_tokens
              }
            }
          }
        });
      }
    }, budgets);
    await page.unrouteAll({
      behavior: 'wait'
    });
  }
});
test('DeepSeek reasoning can be saved and reloaded from the mobile plugin form', async ({
  page
}) => {
  await start(page);
  const thinking = page.locator('#plugin-deepseek-thinking_enabled');
  await expect(thinking).toBeVisible();
  const selected = !(await thinking.isChecked());
  await thinking.setChecked(selected);
  await card(page).getByRole('button', {
    name: 'Zapisz plugin',
    exact: true
  }).click();
  await expect(card(page).locator('.sn-settings-status').first()).toContainText('Zapisano.');
  const stored = await page.evaluate(async () => {
    const data = await scriptNekoApi.request('/api/v1/settings/plugins');
    return data.plugins.find(p => p.id === 'deepseek').values.thinking_enabled;
  });
  expect(stored).toBe(selected);
  await thinking.setChecked(!selected);
  await reloadProviders(page);
  await configurePlugin(page,'deepseek');
  await expect(thinking).toBeChecked({
    checked: selected
  });
  const bounds = await card(page).evaluate(node => ({
    width: node.clientWidth,
    scrollWidth: node.scrollWidth
  }));
  expect(bounds.scrollWidth).toBeLessThanOrEqual(bounds.width + 1);
});
test('plugin settings lost ACK retries same operation without losing another plugin draft', async ({
  page
}) => {
  await start(page);
  await page.locator('#plugin-deepseek-model').fill('h01-ui-model');
  await configurePlugin(page,'openai');
  await page.locator('#plugin-openai-model').fill('Keep other draft');
  await configurePlugin(page,'deepseek');
  const commands = [];
  let calls = 0;
  await page.route('**/api/v1/settings/plugins/deepseek', async route => {
    commands.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (++calls === 1) await route.abort();else await route.fulfill({
      response
    });
  });
  await card(page).getByRole('button', {
    name: 'Zapisz plugin',
    exact: true
  }).click();
  await expect(card(page).getByRole('button', {
    name: 'Ponów zapis',
    exact: true
  })).toBeEnabled();
  await expect(page.locator('#plugin-deepseek-model')).toBeDisabled();
  await expect(page.locator('[data-plugin-toggle=deepseek]')).toBeDisabled();
  await card(page).getByRole('button', {
    name: 'Ponów zapis',
    exact: true
  }).click();
  await expect(card(page).locator('.sn-settings-status').first()).toContainText('Zapisano.');
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
  await expect(page.locator('#plugin-openai-model')).toHaveValue('Keep other draft');
  await expect(page.locator('#plugin-deepseek-model')).toBeEnabled();
});

test('plugin badge toggles only activation with keyboard and keeps configuration drafts', async ({page}) => {
  await start(page);
  const original = await page.evaluate(async () => (await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(p => p.id === 'deepseek'));
  const writes = [];
  await page.route('**/api/v1/settings/plugins/deepseek', route => {
    writes.push(route.request().postDataJSON());return route.continue();
  });
  await page.locator('#plugin-deepseek-model').fill('Unsubmitted model draft');
  await page.locator('#plugin-deepseek-api_key').fill('synthetic-unsubmitted-secret');
  await card(page).getByRole('checkbox', {name:'Włączony',exact:true}).setChecked(!original.enabled);
  await configurePlugin(page,'openai');
  await page.locator('#plugin-openai-model').fill('Unsubmitted other plugin draft');
  await closePlugin(page);
  const badge=page.locator('[data-plugin-toggle=deepseek]');
  await expect(badge).toHaveAttribute('aria-pressed',String(original.enabled));
  await badge.focus();await page.keyboard.press('Enter');
  await expect(badge).toHaveAttribute('aria-pressed',String(!original.enabled));
  await expect(badge).toHaveText(original.enabled?'Wyłączony':'Włączony');
  expect(writes).toHaveLength(1);expect(writes[0].values).toEqual({enabled:!original.enabled});
  expect(JSON.stringify(writes[0])).not.toContain('synthetic-unsubmitted-secret');
  const stored=await page.evaluate(async () => (await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(p => p.id === 'deepseek'));
  expect(stored.enabled).toBe(!original.enabled);expect(stored.values.model).toBe(original.values.model);
  await expect(page.locator('#plugin-default option[value=deepseek]:enabled')).toHaveCount(original.enabled?0:1);
  await configurePlugin(page,'deepseek');
  await expect(card(page).getByRole('checkbox',{name:'Włączony',exact:true})).toBeChecked({checked:!original.enabled});
  await expect(page.locator('#plugin-deepseek-model')).toHaveValue('Unsubmitted model draft');
  await expect(page.locator('#plugin-deepseek-api_key')).toHaveValue('synthetic-unsubmitted-secret');
  await expect(page.locator('#plugin-openai-model')).toHaveValue('Unsubmitted other plugin draft');
  await closePlugin(page);await badge.focus();await page.keyboard.press('Space');
  await expect(badge).toHaveAttribute('aria-pressed',String(original.enabled));
  expect(writes).toHaveLength(2);expect(writes[1].values).toEqual({enabled:original.enabled});
  expect(writes[1].operation_id).not.toBe(writes[0].operation_id);
});

test('plugin badge lost ACK retries immutable activation and retains drafts', async ({page}) => {
  await start(page);
  const original=await page.evaluate(async () => (await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(p => p.id === 'deepseek'));
  await page.locator('#plugin-deepseek-model').fill('Keep badge retry draft');await closePlugin(page);
  const commands=[];
  await page.route('**/api/v1/settings/plugins/deepseek', async route => {
    commands.push(route.request().postDataJSON());const response=await route.fetch();
    if(commands.length===1)await route.abort();else await route.fulfill({response});
  });
  const badge=page.locator('[data-plugin-toggle=deepseek]');
  await badge.click();
  await expect(badge).toHaveText('Zapis niepotwierdzony');await expect(badge).toBeEnabled();
  await expect(badge).toHaveAttribute('aria-pressed',String(original.enabled));
  await expect(page.locator('.sn-plugin-row[data-plugin-id=deepseek] .sn-settings-status')).toContainText('Wynik jest niepewny');
  await expect(page.locator('#plugin-deepseek-model')).toBeDisabled();
  await badge.click();
  await expect(badge).toHaveAttribute('aria-pressed',String(!original.enabled));
  expect(commands).toHaveLength(2);expect(commands[0]).toEqual(commands[1]);
  expect(commands[0].values).toEqual({enabled:!original.enabled});
  await expect(page.locator('#plugin-deepseek-model')).toHaveValue('Keep badge retry draft');
  await expect(page.locator('#plugin-deepseek-model')).toBeEnabled();
  await badge.click();await expect(badge).toHaveAttribute('aria-pressed',String(original.enabled));
});

test('plugin badge conflict preserves drafts and reports rejection beside the plugin', async ({page}) => {
  await start(page);
  const original=await page.evaluate(async () => (await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(p => p.id === 'deepseek'));
  await page.locator('#plugin-deepseek-model').fill('Keep badge conflicting draft');await closePlugin(page);
  await page.evaluate(async () => {
    const row=(await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(p => p.id === 'deepseek');
    await scriptNekoApi.request('/api/v1/settings/plugins/deepseek',{method:'POST',json:{revision:row.revision,operation_id:crypto.randomUUID(),values:{settings:{model:'Concurrent administrator model'}}}});
  });
  const badge=page.locator('[data-plugin-toggle=deepseek]');await badge.click();await expect(badge).toBeDisabled();
  await expect(badge).toHaveAttribute('aria-pressed',String(original.enabled));
  await expect(page.locator('.sn-plugin-row[data-plugin-id=deepseek] .sn-settings-status')).toContainText('changed');
  await expect(page.locator('#plugin-deepseek-model')).toHaveValue('Keep badge conflicting draft');
  await configurePlugin(page,'deepseek');await expect(card(page).getByRole('checkbox',{name:'Włączony',exact:true})).toBeChecked({checked:original.enabled});
  await reloadProviders(page);
  await expect(badge).toBeEnabled();await configurePlugin(page,'deepseek');await expect(page.locator('#plugin-deepseek-model')).toHaveValue('Concurrent administrator model');
  await page.evaluate(async model => {
    const row=(await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(p => p.id === 'deepseek');
    await scriptNekoApi.request('/api/v1/settings/plugins/deepseek',{method:'POST',json:{revision:row.revision,operation_id:crypto.randomUUID(),values:{settings:{model}}}});
  },original.values.model);
});
test('plugin settings stale form preserves draft and requires explicit reload', async ({
  page
}) => {
  await start(page);
  await page.locator('#plugin-deepseek-model').fill('Keep conflicting draft');
  await page.evaluate(async () => {
    const data = await scriptNekoApi.request('/api/v1/settings/plugins');
    const row = data.plugins.find(p => p.id === 'deepseek');
    await scriptNekoApi.request('/api/v1/settings/plugins/deepseek', {
      method: 'POST',
      json: {
        revision: row.revision,
        operation_id: crypto.randomUUID(),
        values: {
          settings: {
            model: 'Other administrator'
          }
        }
      }
    });
  });
  await card(page).getByRole('button', {
    name: 'Zapisz plugin',
    exact: true
  }).click();
  await expect(card(page).locator('.sn-settings-status').first()).toContainText('changed');
  await expect(page.locator('#plugin-deepseek-model')).toHaveValue('Keep conflicting draft');
  await expect(card(page).getByRole('button', {
    name: 'Zapisz plugin',
    exact: true
  })).toBeDisabled();
  await reloadProviders(page);
  await configurePlugin(page,'deepseek');
  await expect(page.locator('#plugin-deepseek-model')).toHaveValue('Other administrator');
  await expect(card(page).getByRole('button', {
    name: 'Zapisz plugin',
    exact: true
  })).toBeEnabled();
});
test('default provider lost ACK has explicit retry and a valid receipt', async ({
  page
}) => {
  await start(page);
  await closePlugin(page);
  await page.locator('#plugin-default').selectOption('openai');
  let calls = 0;
  const commands = [];
  await page.route('**/api/v1/settings/translation-provider', async route => {
    commands.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (++calls === 1) await route.abort();else await route.fulfill({
      response
    });
  });
  await page.locator('#plugin-default-save').click();
  await expect(page.locator('#plugin-default-save')).toHaveText('Ponów wybór');
  await page.locator('#plugin-default-save').click();
  await expect(page.locator('#plugin-settings-status')).toContainText('Zapisano domyślnego');
  expect(commands[0]).toEqual(commands[1]);
  await expect(page.locator('#plugin-default')).toBeEnabled();
});
test('failed explicit reload keeps an uncertain command and blocks writes while reading', async ({
  page
}) => {
  await start(page);
  await page.locator('#plugin-deepseek-model').fill('h01-reload-draft');
  const commands = [];
  await page.route('**/api/v1/settings/plugins/deepseek', async route => {
    commands.push(route.request().postDataJSON());
    const response = await route.fetch();
    if (commands.length === 1) await route.abort();else await route.fulfill({
      response
    });
  });
  await card(page).getByRole('button', {
    name: 'Zapisz plugin',
    exact: true
  }).click();
  await expect(card(page).getByRole('button', {
    name: 'Ponów zapis',
    exact: true
  })).toBeEnabled();
  let release;
  const pending = new Promise(resolve => release = resolve);
  await page.route('**/api/v1/settings/plugins', async route => {
    await pending;
    await route.abort();
  });
  await closePlugin(page);
  await handleDialogs(page, d => d.accept(), {once:true});
  await page.locator('#translation-providers-reload').click();
  await expect(page.locator('#plugin-default-save')).toBeDisabled();
  await expect(card(page).locator('button[type=submit]')).toBeDisabled();
  release();
  await expect(page.locator('[data-plugin-configure=deepseek]')).toBeEnabled();
  await configurePlugin(page,'deepseek');
  await expect(card(page).getByRole('button', {
    name: 'Ponów zapis',
    exact: true
  })).toBeEnabled();
  await expect(page.locator('#plugin-deepseek-model')).toHaveValue('h01-reload-draft');
  await card(page).getByRole('button', {
    name: 'Ponów zapis',
    exact: true
  }).click();
  await expect(card(page).locator('.sn-settings-status').first()).toContainText('Zapisano.');
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
});

async function reloadProviders(page) {
  await closePlugin(page);
  const form = page.locator('#plugin-config-forms form[data-plugin-id="deepseek"]');
  await expect(form).toHaveCount(1);
  await handleDialogs(page, dialog => dialog.accept(), {once:true});
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'GET' && new URL(r.url()).pathname === '/api/v1/settings/plugins'),
    page.locator('#translation-providers-reload').click()
  ]);
  expect(response.status()).toBe(200);
  // The old Configure button is still enabled during confirmation. A successful
  // reload discards the old forms before Configure can create a fresh one.
  await expect(form).toHaveCount(0);
  await expect(page.locator('[data-plugin-configure=deepseek]')).toBeEnabled();
}
