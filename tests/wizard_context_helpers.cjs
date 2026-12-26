'use strict';
const {expect}=require('@playwright/test');
const {clearDialogHandlers,handleDialogs}=require('./confirmation_ui_helpers.cjs');

// Keep the resume prompt and the subsequent draft restore as separate UI
// actions. A background accept can still be clicking when the step is checked.
async function reloadAndResumeDraft(page,newProject) {
    clearDialogHandlers(page);
    await page.reload();
    await newProject.click();
    const prompt=page.getByRole('dialog',{name:'Resume this project?',exact:true});
    await expect(prompt).toBeVisible();
    await prompt.getByRole('button',{name:'Resume',exact:true}).click();
    await expect(prompt).toBeHidden();
    await handleDialogs(page,dialog=>dialog.accept());
}
// Seed approved enrichment through the canonical configuration API. The
// removed manual-context form is never recreated by test fixtures.
async function seedWizardContext(page,context) {
    return page.evaluate(async context=>{
        const base='/api/v1/projects/'+wizardProjectId;
        const current=await scriptNekoApi.request(base+'/configuration');
        const characters=(context.characters || []).map(character=>character.id?character:ScriptNekoWizardDrafts.newCharacter(character));
        const saved=await scriptNekoApi.request(base+'/configuration',{method:'PATCH',json:{revision:current.revision,templates:getSelectedTemplateNames('np-template'),characters,glossary:context.glossary || [],story_context:context.storyContext || ''}});
        // Adopt only the exact configuration acknowledged by our own CAS
        // write, never an unbound project event or a later configuration GET.
        document.dispatchEvent(new CustomEvent('project:enriched',{detail:{project_id:wizardProjectId,configuration_revision:saved.revision}}));
        await wizardAdoption;
        return saved;
    },context);
}
async function continueWizardCollections(page) {
    // Existing lifecycle tests leave the new optional collection steps empty.
    // Their dedicated tests exercise inputs, validation and import separately.
    await page.locator('#np-btn-next').waitFor({state:'attached'});
    for(let count=0;count<2;count++) {
        // A recovery test may intentionally hold the upload ACK in Files.
        // It must retain control of that transport before any collection exists.
        if(await page.locator('#np-step-1').isVisible() || await page.locator('#np-step-10').isVisible())return;
        await page.waitForFunction(()=>document.getElementById('np-btn-next').disabled===false);
        const glossary=await page.locator('#np-step-8').isVisible(),characters=await page.locator('#np-step-7').isVisible();
        if(!glossary && !characters)return;
        await page.locator('#np-btn-next').click();
    }
}
async function enterWizardFiles(page) {
    // Start is deliberately a local basics step. Tests choose sources only
    // after using the public Next action; no stage variable is assigned.
    if(await page.locator('#np-step-1').isVisible()) {
        await page.waitForFunction(()=>document.getElementById('np-btn-next').disabled===false);
        await page.locator('#np-btn-next').click();
        await page.locator('#np-step-10').waitFor({state:'visible'});
    }
}
// Use the manual source only after the Files stage has released its draft
// lock. setInputFiles alone can dispatch change while the input is disabled.
async function selectWizardArchive(page, origin, buffer, name = 'fixture.zip') {
  // WebKit exposes the worker's local File.slice().arrayBuffer() read as a
  // blob XHR. It has an empty hostname, so the loopback route would abort it.
  await page.route(/^blob:/, route => {
    const request = route.request(), url = new URL(request.url());
    return url.origin === origin && request.method() === 'GET' && request.resourceType() === 'xhr'
      ? route.continue() : route.abort();
  });
  await enterWizardFiles(page);
  await expect(page.locator('#np-step-10')).toBeVisible();
  if (!await page.locator('#np-manual-source').isVisible()) await page.locator('#np-source-manual').click();
  await expect(page.locator('#np-manual-source')).toBeVisible();
  const input = page.locator('#np-import-files');
  await expect(input).toBeEnabled();
  await input.setInputFiles({name, mimeType:'application/zip', buffer});
  // The filename is published only after the worker finishes scanning the ZIP.
  await page.locator('#np-input-controls[aria-busy="false"]').waitFor({state:'attached'});
  await expect(page.locator('#np-zip-filename')).toContainText(name);
  await expect(page.locator('#np-btn-next')).toBeEnabled();
}
// Only for attempts that should reach the server. Lost acknowledgements and
// refused writes have their own transport assertions in the relevant tests.
async function submitWizardArchive(page, origin, status = 201) {
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url() === origin + '/api/v1/projects/imports' && r.request().method() === 'POST'),
    page.locator('#np-btn-next').click()
  ]);
  expect(response.status()).toBe(status);
  await continueWizardCollections(page);
  await expect(page.locator('#np-step-2')).toBeVisible();
  await expect(page.locator('#np-btn-next')).toBeEnabled();
  return response;
}
async function applyWizardPeople(page) {
    if(await page.locator('#np-members-dialog').isVisible()) {
        await page.locator('#np-members-apply').click();
        await page.locator('#np-members-dialog').waitFor({state:'hidden'});
    }
}
module.exports={seedWizardContext,continueWizardCollections,applyWizardPeople,enterWizardFiles,selectWizardArchive,submitWizardArchive,reloadAndResumeDraft};
