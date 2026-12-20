'use strict';
const {expect}=require('@playwright/test');
function languageControl(page,role){return page.locator('[data-language-for="v3-config-'+role+'"]').getByRole('combobox');}
async function chooseProjectLanguage(page,role,query,tag,{keyboard=false}={}){
    const picker=page.locator('[data-language-for="v3-config-'+role+'"]'),input=languageControl(page,role);
    await input.fill(query);
    const choice=picker.locator('[role="option"][data-language-tag="'+tag+'"]');await expect(choice).toBeVisible();
    if(keyboard){
        // Exact tag queries can also match names; navigate to the requested row.
        const index=await picker.getByRole('option').evaluateAll((rows,tag)=>rows.findIndex(row=>row.dataset.languageTag===tag),tag);
        for(let position=0;position<=index;position++)await page.keyboard.press('ArrowDown');
        await page.keyboard.press('Enter');
    }else await choice.click();
    await expect(page.locator('#v3-config-'+role)).toHaveValue(tag);
}
module.exports={languageControl,chooseProjectLanguage};
