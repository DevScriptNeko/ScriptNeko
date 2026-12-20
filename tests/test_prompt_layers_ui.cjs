const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {openGlobalSettings,closeGlobalSettings,translationSection}=require('./settings_ui_public.cjs');
const {installProjectFixtures}=require('./project_identity_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';

for(const width of [1440,390])test(`translation prompt layers persist independently at ${width}px`,async({page})=>{
    await installProjectFixtures(page);
    await page.setViewportSize({width,height:900});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    // Share the login cookie without starting editor reads interrupted by the dashboard navigation.
    const login=await page.request.get(origin+'/__fixture_login',{maxRedirects:0});
    expect(login.status()).toBe(302);
    await page.goto(origin+'/');
    await page.evaluate(()=>I18N.setLang('en'));
    const global=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/global'));
    const projectId=await page.evaluate(()=>fixtureProjectId('Fixture'));
    const path='/api/v1/projects/'+projectId+'/configuration';
    const baseline=await page.evaluate(path=>scriptNekoApi.request(path),path);
    const technical='Explicit technical protocol note '+width;
    const general='Default game tone '+width;
    const custom='  Custom game tone '+width+'\n';
    try {
        await openGlobalSettings(page);await translationSection(page,'defaults');
        await expect(page.locator('#technical-prompt')).toBeEnabled();
        await page.locator('#technical-prompt').fill(technical);await page.locator('#default-project-prompt').fill(general);
        const receipt=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/settings/global' && response.request().method()==='PATCH');
        await page.locator('#settings-translation form.settings-form button[type="submit"]').click();
        const saved=await receipt;expect(saved.status()).toBe(200);
        expect(saved.request().postDataJSON().values).toMatchObject({technical_prompt:technical,default_project_prompt:general});
        expect(saved.request().postDataJSON().values).not.toHaveProperty('system_message');
        await closeGlobalSettings(page);
        await page.goto(origin+'/editor/Fixture/?project_id='+projectId+'#tab=settings');
        await page.waitForFunction(()=>document.documentElement.dataset.editorReady==='true');
        await projectTab(page,'settings');await projectSettingsSection(page,'translation');
        await expect(page.locator('#v3-config-fields')).toHaveJSProperty('disabled',false);
        await expect(page.locator('#v3-config-preset option')).toHaveCount(2);
        await page.locator('#v3-config-preset').selectOption('custom');await page.locator('#v3-config-prompt').fill(custom);
        const changed=page.waitForResponse(response=>new URL(response.url()).pathname===path && response.request().method()==='PATCH');
        await page.locator('#v3-config-save').click();expect((await changed).status()).toBe(200);
        let value=await page.evaluate(path=>scriptNekoApi.request(path),path);
        expect(value).toMatchObject({prompt_mode:'custom',prompt:custom,default_project_prompt:general});
        expect(value).not.toHaveProperty('prompt_preset');
        await page.locator('#v3-config-preset').selectOption('default');
        await expect(page.locator('#v3-config-prompt-label')).toBeHidden();
        const inherited=page.waitForResponse(response=>new URL(response.url()).pathname===path && response.request().method()==='PATCH');
        await page.locator('#v3-config-save').click();expect((await inherited).status()).toBe(200);
        value=await page.evaluate(path=>scriptNekoApi.request(path),path);
        expect(value.prompt_mode).toBe('default');expect(value.default_project_prompt).toBe(general);
        const defaults=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/global'));
        expect(defaults.values.technical_prompt).toBe(technical);expect(defaults.values.default_project_prompt).toBe(general);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
        expect(errors).toEqual([]);
    } finally {
        await page.evaluate(async({path,baseline,global})=>{
            const current=await scriptNekoApi.request(path);
            const keys=['templates','engine','source_locale','target_locale','prompt_mode','prompt','story_context','characters'];
            await scriptNekoApi.request(path,{method:'PATCH',json:{revision:current.revision,...Object.fromEntries(keys.map(key=>[key,baseline[key]]))}});
            const settings=await scriptNekoApi.request('/api/v1/settings/global');
            await scriptNekoApi.request('/api/v1/settings/global',{method:'PATCH',json:{revision:settings.revision,operation_id:scriptNekoApi.operationId(),values:{technical_prompt:global.values.technical_prompt,default_project_prompt:global.values.default_project_prompt}}});
        },{path,baseline,global});
    }
});
