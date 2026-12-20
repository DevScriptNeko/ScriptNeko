'use strict';

const {test,expect,openWorkspaceNavigation}=require('./editor_ui_public.cjs');
const {globalSection}=require('./settings_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20136';
const endpoint='/api/v1/users/2/password';
const passwordRequest=request=>new URL(request.url()).pathname===endpoint&&request.method()==='PUT';
const dialog=page=>page.locator('#user-password-dialog');
const password=page=>page.locator('#user-password-value');
const submit=page=>page.locator('#user-password-form button[type=submit]');
const status=page=>page.locator('#user-password-status');
const account= (page,name)=>page.locator('#users-tab-list .user-row-card').filter({has:page.getByText(name,{exact:true})});

async function start(page,width=390){
    await page.setViewportSize({width,height:844});
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login?user=1');
    await page.goto(origin+'/');
    await openWorkspaceNavigation(page);
    await page.locator('.v3-nav [data-v3-tab=settings]').click();
    await globalSection(page,'users');
    await expect(account(page,'fixture-member')).toBeVisible();
}

async function openPassword(page,name='fixture-member'){
    await account(page,name).locator('[data-account-action=password]').click();
    await expect(dialog(page)).toBeVisible();
    await expect(page.locator('#user-password-target')).toHaveText(name);
    await expect(password(page)).toBeEnabled();
}

test('mobile account password dialog clears cancelled secrets and never writes on Escape or close',async({page})=>{
    await start(page);
    const writes=[];
    page.on('request',request=>{if(passwordRequest(request))writes.push(request.postDataJSON());});
    await openPassword(page);
    await password(page).fill('synthetic-cancelled-secret');
    await page.keyboard.press('Escape');
    await expect(dialog(page)).toBeHidden();
    await expect(password(page)).toHaveValue('');
    await openPassword(page);
    await expect(password(page)).toHaveValue('');
    await password(page).fill('synthetic-second-cancelled-secret');
    await dialog(page).locator('.modal-close').click();
    await expect(dialog(page)).toBeHidden();
    await expect(password(page)).toHaveValue('');
    expect(writes).toEqual([]);
});

test('mobile account password dialog submits the current user endpoint and clears a confirmed secret',async({page})=>{
    await start(page);
    const writes=[];
    page.on('request',request=>{if(passwordRequest(request))writes.push(request.postDataJSON());});
    await openPassword(page);
    await password(page).fill('synthetic-before-reopen');
    await dialog(page).locator('.modal-close').click();
    await openPassword(page);
    await expect(password(page)).toHaveValue('');
    const changed='synthetic-settings-password-20261007';
    await password(page).fill(changed);
    const completed=page.waitForResponse(response=>passwordRequest(response.request()));
    await submit(page).click();
    const response=await completed;
    expect(response.status()).toBe(200);
    expect((await response.json()).success).toBe(true);
    await expect(status(page)).toHaveText('Password updated.');
    await expect(password(page)).toHaveValue('');
    await expect(submit(page)).toBeEnabled();
    await expect(dialog(page)).toBeVisible();
    expect(writes).toEqual([{password:changed}]);
});

test('a rejected account password change keeps the draft and renders the failure as literal text',async({page})=>{
    await start(page,1440);
    const failure='Synthetic password failure <account>';
    const writes=[];
    await page.route('**/api/v1/users/2/password',async route=>{
        expect(route.request().method()).toBe('PUT');
        writes.push(route.request().postDataJSON());
        await route.fulfill({status:400,contentType:'application/json',body:JSON.stringify({success:false,error:failure})});
    });
    await openPassword(page);
    const draft='synthetic-error-draft';
    await password(page).fill(draft);
    await submit(page).click();
    await expect(status(page)).toHaveText(failure);
    await expect(status(page).locator('account')).toHaveCount(0);
    await expect(password(page)).toHaveValue(draft);
    await expect(password(page)).toBeEnabled();
    await expect(submit(page)).toBeEnabled();
    await expect(dialog(page)).toBeVisible();
    expect(writes).toEqual([{password:draft}]);
});

test('a late password receipt cannot clear or lock another account dialog opened meanwhile',async({page})=>{
    await start(page,1440);
    let release;
    const hold=new Promise(resolve=>release=resolve);
    let held=false;
    const writes=[];
    await page.route('**/api/v1/users/2/password',async route=>{
        expect(route.request().method()).toBe('PUT');
        writes.push(route.request().postDataJSON());
        const response=await route.fetch();
        held=true;
        await hold;
        await route.fulfill({response});
    });
    try{
        await openPassword(page);
        await password(page).fill('synthetic-delayed-password');
        const completed=page.waitForResponse(response=>passwordRequest(response.request()));
        await submit(page).click();
        await expect.poll(()=>held).toBe(true);
        await expect(password(page)).toBeDisabled();
        await expect(submit(page)).toBeDisabled();
        await dialog(page).locator('.modal-close').click();
        await openPassword(page,'fixture-admin');
        const newer='synthetic-newer-account-draft';
        await password(page).fill(newer);
        release();
        const response=await completed;
        expect(response.status()).toBe(200);
        await response.finished();
        // A browser frame follows delivery and the client's response microtasks.
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(resolve)));
        await expect(dialog(page)).toBeVisible();
        await expect(page.locator('#user-password-target')).toHaveText('fixture-admin');
        await expect(password(page)).toHaveValue(newer);
        await expect(status(page)).toHaveText('');
        await expect(password(page)).toBeEnabled();
        await expect(submit(page)).toBeEnabled();
        expect(writes).toEqual([{password:'synthetic-delayed-password'}]);
    }finally{
        release();
        await page.unrouteAll({behavior:'wait'});
    }
});
