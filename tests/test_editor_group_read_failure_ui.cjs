"use strict";
const {test,expect}=require('./editor_ui_transport.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
for(const failed of ['file-groups','files']) test(`file group ${failed} failure is visible while its paired read remains pending`,async({page},testInfo)=>{
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
  await page.goto('http://127.0.0.1:20136/__fixture_login');
  await page.evaluate(()=>scriptNekoTestDOM.ready());
  await chooseFile(page,'dialogue.json');
  const pending=failed==='files'?'file-groups':'files';
  let release,held,failedResponse=false;
  const evidence={failed,pending,heldStatus:null,errorBeforeRelease:false,released:false,retrySucceeded:false};
  await page.route(`**/${pending}`,async route=>{
    const response=await route.fetch();evidence.heldStatus=response.status();held=true;
    await new Promise(resolve=>release=resolve);
    await route.fulfill({response});
  },{times:1});
  await page.route(`**/${failed}`,async route=>{
    await route.fulfill({status:503,json:{success:false,error:`Synthetic ${failed} failure`}});failedResponse=true;
  },{times:1});
  try{
    await page.evaluate(()=>{
      ScriptNekoEditor.actions.openSettingsModal();
      if(document.getElementById('settings-pane-groups').hidden)document.querySelector('[data-project-settings-tab="tools"]').click();
    });
    await expect.poll(()=>held&&failedResponse).toBe(true);
    await expect(page.locator('#groups-settings-list')).toContainText(`Synthetic ${failed} failure`);
    evidence.errorBeforeRelease=true;
    await expect(page.locator('#new-group-name')).toBeDisabled();
    await expect(page.locator('[onclick="ScriptNekoEditor.actions.createGroup()"]')).toBeDisabled();
    const response=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/'+pending)&&r.request().method()==='GET');
    release();evidence.released=true;
    await(await response).finished();
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await expect(page.locator('#groups-settings-list')).toContainText(`Synthetic ${failed} failure`);
    await expect(page.locator('#new-group-name')).toBeDisabled();
    await page.locator('#groups-settings-list button').click();
    await expect(page.locator('#new-group-name')).toBeEnabled();
    await expect(page.locator('#group-file-selector input[value="dialogue.json"]')).toHaveCount(1);
    await page.locator('#new-group-name').fill('Fresh group draft');
    await expect(page.locator('#new-group-name')).toHaveValue('Fresh group draft');
    evidence.retrySucceeded=true;
  }finally{
    if(release&&!evidence.released){release();evidence.released=true;}
    await testInfo.attach('group-read-failure-evidence',{body:JSON.stringify(evidence),contentType:'application/json'});
  }
});
