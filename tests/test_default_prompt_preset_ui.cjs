'use strict';
// Disposable installation only. Tiny synthetic JSON; no game paths or models.
const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
async function start(page){
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:[]}}));
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
}
async function defaults(page,prompt){
    await page.evaluate(async prompt=>{
        const url='/api/v1/settings/global',current=await scriptNekoApi.request(url);
        await scriptNekoApi.request(url,{method:'PATCH',json:{revision:current.revision,
            operation_id:scriptNekoApi.operationId(),values:{default_project_prompt:prompt,PROMPT_PRESETS:[]}}});
    },prompt);
}
async function next(page,id){await page.locator('#np-btn-next').click();await expect(page.locator('#np-step-'+id)).toBeVisible();}

test('wizard instructions expose and apply the configured default with no saved presets',async({page})=>{
    await start(page);const prompt='Current shared instructions: preserve meaning and project terminology.';
    await defaults(page,prompt);await page.locator('.btn-new-project').first().click();
    await page.locator('#np-name').fill('Default instruction fixture');await page.locator('#np-mode-ai').check();await next(page,10);
    await page.locator('#np-import-files').setInputFiles({name:'dialogue.json',mimeType:'application/json',buffer:Buffer.from('{"entries":[{"id":"one","text":"Hello"}]}')});
    await expect(page.locator('#np-zip-filename')).toHaveClass(/selected/);await next(page,2);
    await page.locator('#np-template input[value="fixture"]').check();await next(page,6);
    const select=page.locator('#np-preset-select');await expect(select.locator('option[value="global:instructions"]')).toHaveCount(1);
    await expect(select.locator('option')).toHaveCount(2);await select.selectOption('global:instructions');
    await page.locator('[onclick="applyWizardPreset()"]').click();await expect(page.locator('#np-prompt')).toHaveValue(prompt);
    await next(page,3);await expect(page.locator('#np-ai-deferred')).toContainText('global default');await next(page,7);await next(page,8);await next(page,4);
    for(let i=0;i<4;i++)await page.locator('#np-btn-back').click();await expect(page.locator('#np-step-6')).toBeVisible();await expect(page.locator('#np-prompt')).toHaveValue(prompt);
});

test('project default preset uses the current global settings rather than an older project snapshot',async({page})=>{
    await start(page);const prompt='New global instructions after an earlier project read.';await defaults(page,prompt);
    await page.waitForFunction(()=>Object.values(window.__projectsCache||{}).some(project=>project.folder==='Fixture'));
    await page.route('**/api/v1/projects/*/configuration',async route=>{
        if(route.request().method()!=='GET')return route.continue();
        const response=await route.fetch(),config=await response.json();
        await route.fulfill({response,json:{...config,default_project_prompt:'Older project read'}});
    });
    await page.locator('.project-section[data-folder="Fixture"] .v3-project-open').click();
    await page.waitForFunction(()=>document.documentElement.dataset.editorReady==='true');
    await projectTab(page,'settings');await projectSettingsSection(page,'translation');
    const select=page.locator('#v3-config-preset-source');await expect(select).toBeEnabled();
    await expect(select.locator('option')).toHaveCount(2);await select.selectOption('global:instructions');
    await handleDialogs(page,dialog=>dialog.accept(),{once:true});await page.locator('#v3-config-preset-apply').click();
    await expect(page.locator('#v3-config-prompt')).toHaveValue(prompt);
});
