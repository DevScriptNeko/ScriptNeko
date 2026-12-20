'use strict';
const {expect}=require('@playwright/test');

const taskTab=(page,name)=>page.locator('#tasks-detail-tab-'+name);
const taskPanel=(page,name)=>page.locator('#tasks-detail-panel-'+name);

async function selectTaskTab(page,name){
    const tab=taskTab(page,name);
    if(await tab.getAttribute('aria-selected')!=='true')await tab.click();
    await expect(tab).toHaveAttribute('aria-selected','true');
    await expect(taskPanel(page,name)).toBeVisible();
    if(name==='history')await expect(page.locator('#tasks-activity-list')).toHaveAttribute('aria-busy','false');
}

module.exports={taskTab,taskPanel,selectTaskTab};
