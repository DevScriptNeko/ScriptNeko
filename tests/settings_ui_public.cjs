'use strict';
const {expect}=require('@playwright/test');
const {openWorkspaceNavigation}=require('./editor_ui_public.cjs');
/** Open global settings through the page's visible launcher. */
async function openGlobalSettings(page){
    const launcher=page.locator('button[onclick="openSettings()"]:visible');
    if(await launcher.count())await launcher.first().click();
    else{await openWorkspaceNavigation(page);await page.locator('.v3-nav [data-v3-tab="settings"]').click();}
    await expect(page.locator('#settings-modal')).toBeVisible();
}
async function closeGlobalSettings(page){
    const back=page.locator('#settings-modal [data-v3-tab="projects"]');
    if(await back.isVisible())await back.click();
    else await page.locator('#settings-modal > .modal > .modal-header [onclick="closeSettings()"] ').click();
    await expect(page.locator('#settings-modal')).toBeHidden();
}
/** Choose a global section through its visible desktop/mobile control. */
async function globalSection(page,name){
    const tab=page.locator('#settings-modal [data-global-settings-tab="'+name+'"]');
    const chooser=page.locator('#global-settings-section');
    if(await chooser.isVisible())await chooser.selectOption(name);
    else await tab.click();
    await expect(tab).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#settings-'+name)).toBeVisible();
}
/** Choose a Translation section through its public inner tab. */
async function translationSection(page,name){
    await globalSection(page,'translation');
    const tab=page.locator('#settings-translation [data-global-translation-tab="'+name+'"]');
    await tab.click();
    await expect(tab).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#settings-translation [data-global-translation-panel="'+name+'"]')).toBeVisible();
}
async function closePlugin(page){
    if(await page.locator('#plugin-config-dialog').isVisible())await page.locator('#plugin-config-close').click();
    await expect(page.locator('#plugin-config-dialog')).toBeHidden();
}
async function configurePlugin(page,id){
    await closePlugin(page);
    await page.locator('[data-plugin-configure="'+id+'"]').click();
    await expect(page.locator('#plugin-config-dialog')).toBeVisible();
    await expect(page.locator('#plugin-config-forms form[data-plugin-id="'+id+'"]')).toBeVisible();
}
module.exports={openGlobalSettings,closeGlobalSettings,globalSection,translationSection,configurePlugin,closePlugin};
