'use strict';

const exportChoice=(page,kind='edited')=>page.locator(`#editor-download-choice [data-editor-export-kind="${kind}"]`);
async function openExportChoices(page) {
    await page.locator('#download-files-btn').click();
}
async function chooseEditorExport(page,kind='edited') {
    if(!await page.locator('#editor-download-choice').isVisible())await openExportChoices(page);
    await exportChoice(page,kind).click();
}
module.exports={exportChoice,openExportChoices,chooseEditorExport};
