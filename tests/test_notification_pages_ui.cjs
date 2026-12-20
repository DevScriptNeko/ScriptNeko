'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
async function setup(browser,width=1280) {
 const admin=await browser.newPage(),member=await browser.newPage();
 for(const page of [admin,member]) {
  await page.setViewportSize({width,height:844});
  await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.fallback():r.abort());
 }
 await admin.request.get(origin+'/__fixture_login');
 await admin.goto(origin+'/');
 const fixture=await admin.evaluate(()=>scriptNekoApi.request('/__fixture_relay',{json:{}}));
 expect(fixture.fixture).toBe(true);
 await admin.goto(origin+'/editor/RelayFixture/');
 await admin.evaluate(()=>scriptNekoTestDOM.ready());
 await member.request.get(origin+'/__fixture_relay_login');
 await member.goto(origin+'/editor/RelayFixture/');
 await member.evaluate(()=>scriptNekoTestDOM.ready());
 for(const page of [admin,member])await page.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
 const entry=fixture.entries[1];
 return {admin,member,entry,close:async()=>{await admin.context().close();await member.context().close();}};
}
async function mentions(admin,entry,count,label) {
 await admin.evaluate(async({entry,count,label})=>{
  for(let i=0;i<count;i++) {
   const result=await scriptNekoTestHTTP.request('/entries/'+entry.id+'/comments','POST',{
    text:'@all '+label+' '+String(i).padStart(3,'0'),operation_id:scriptNekoApi.operationId()});
   if(!result.success)throw new Error(JSON.stringify(result));
  }
 },{entry,count,label});
}
async function open(member) {
 if(await member.locator('#mobile-tools-toggle').isVisible() &&
    await member.locator('#mobile-tools-toggle').getAttribute('aria-expanded')!=='true') await member.locator('#mobile-tools-toggle').click();
 await member.locator('#notif-bell').click();
 await expect(member.locator('#notif-dropdown')).toBeVisible();
 await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy','false');
}
const rows=page=>page.locator('#notif-list .notif-item');
for(const width of [1280,390])test(`ten initial notifications, infinite older pages and live arrivals at ${width}px`,async({browser},info)=>{
 const p=await setup(browser,width),{admin,member,entry}=p;
 try {
  const writes=[],errors=[];
  member.on('pageerror',e=>errors.push(e.message));
  member.on('request',r=>{if(r.method()==='PUT'&&r.url().includes('/notifications/'))writes.push(r.url());});
  await mentions(admin,entry,36,'Infinite');
  await expect(member.locator('#notif-badge')).toHaveText('36'); // account push, panel remains closed
  await expect(member.locator('#notif-dropdown')).toBeHidden();
  await open(member);await expect(rows(member)).toHaveCount(10);
  const ids=await rows(member).evaluateAll(items=>items.map(x=>x.dataset.notificationId));
  expect(ids.length).toBe(new Set(ids).size);
  for(const count of [20,30,36]) {
   await member.locator('#notif-list').evaluate(list=>list.scrollTop=list.scrollHeight);
   await expect(rows(member)).toHaveCount(count);
   await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy','false');
  }
  const allIds=await rows(member).evaluateAll(items=>items.map(x=>x.dataset.notificationId));
  expect(allIds.length).toBe(new Set(allIds).size);
  await expect(member.locator('.notif-more')).toHaveCount(0);
  await member.locator('#notif-list').evaluate(list=>list.scrollTop=0);
  await mentions(admin,entry,1,'Live incoming');
  await expect(member.locator('#notif-badge')).toHaveText('37');
  await expect(rows(member).first()).toContainText('Live incoming');
  expect(await member.locator('#notif-list').evaluate(x=>x.scrollTop)).toBe(0);
  await member.evaluate(()=>document.documentElement.dataset.theme='light');
  expect(await member.locator('#notif-dropdown').evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
  await member.screenshot({path:info.outputPath('notifications-'+width+'.png'),animations:'disabled'});
  expect(writes).toEqual([]);expect(errors).toEqual([]);
 }finally{await p.close();}
});
test('held older page, live event and close/reopen reconcile without duplicates or late panel ownership',async({browser})=>{
 const p=await setup(browser),{admin,member,entry}=p;let release;
 try {
  await mentions(admin,entry,23,'Race');await open(member);await expect(rows(member)).toHaveCount(10);
  let held=false;
  await member.route('**/api/v1/notifications?cursor=*',async route=>{
   const response=await route.fetch();held=true;await new Promise(r=>release=r);await route.fulfill({response});
  },{times:1});
  await member.locator('#notif-list').evaluate(list=>list.scrollTop=list.scrollHeight);
  await expect.poll(()=>held).toBe(true);
  await mentions(admin,entry,1,'Queued arrival');
  await member.evaluate(()=>ScriptNekoEditor.actions.closeNotifDropdown());
  await member.evaluate(()=>{void ScriptNekoEditor.actions.toggleNotifDropdown();});
  release();
  await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy','false');
  await expect(rows(member)).toHaveCount(10);
  await expect(rows(member).first()).toContainText('Queued arrival');
  await expect(member.locator('#notif-badge')).toHaveText('24');
  expect(await rows(member).evaluateAll(items=>new Set(items.map(x=>x.dataset.notificationId)).size)).toBe(10);
 }finally{release?.();await p.close();}
});
test('mark-all uncertain retry keeps its original boundary while new notifications arrive by push',async({browser})=>{
 const p=await setup(browser),{admin,member,entry}=p;
 try {
  await mentions(admin,entry,15,'Before command');await open(member);await expect(rows(member)).toHaveCount(10);
  const bodies=[];
  member.on('request',r=>{if(r.method()==='PUT'&&r.url().endsWith('/notifications/read-state'))bodies.push(r.postDataJSON());});
  await member.route('**/api/v1/notifications/read-state',async route=>{
   await route.fetch();await route.abort('failed');
  },{times:1});
  await member.locator('.notif-mark-all').click();
  await expect(member.locator('.notif-mark-all')).toBeEnabled();
  await expect(member.locator('#notif-dropdown')).toBeVisible();
  await mentions(admin,entry,1,'After command');
  await expect(member.locator('#notif-badge')).toHaveText('1');
  await expect(rows(member).first()).toContainText('After command');
  await member.locator('.notif-mark-all').click();
  await expect(member.locator('#notif-dropdown')).toBeHidden();
  expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
  const state=await member.evaluate(()=>scriptNekoApi.request('/api/v1/notifications'));
  expect(state.unread).toBe(1);expect(state.notifications.filter(n=>!n.is_read).map(n=>n.message)).toEqual(['@all After command 000']);
 }finally{await p.close();}
});
test('reading notifications in another session updates all open pages and badge by push',async({browser})=>{
 const p=await setup(browser),{admin,member,entry}=p;let other;
 try{
  await mentions(admin,entry,21,'Cross session');await open(member);
  await member.locator('#notif-list').evaluate(list=>list.scrollTop=list.scrollHeight);
  await expect(rows(member)).toHaveCount(20);
  other=await browser.newPage();await other.request.get(origin+'/__fixture_relay_login');
  await other.goto(origin+'/editor/RelayFixture/');await other.evaluate(()=>scriptNekoTestDOM.ready());
  await other.waitForFunction(()=>scriptNekoTransportProbe.socket()?.connected);
  await open(other);await expect(rows(other)).toHaveCount(10);
  await other.locator('.notif-mark-all').click();
  await expect(other.locator('#notif-dropdown')).toBeHidden();
  await expect(member.locator('#notif-badge')).toBeHidden();
  await expect(member.locator('#notif-list .notif-item.unread')).toHaveCount(0);
  await expect(rows(member)).toHaveCount(20);
  await expect(member.locator('#notif-dropdown')).toBeVisible();
 }finally{await other?.context().close();await p.close();}
});
test('scroll during a held refresh loads exactly one older page and is cancelled by a newer panel',async({browser})=>{
 const p=await setup(browser),{admin,member,entry}=p;let release;
 try{
  await mentions(admin,entry,36,'Busy scroll');await open(member);await expect(rows(member)).toHaveCount(10);
  let olderReads=0;
  member.on('request',r=>{if(r.method()==='GET'&&r.url().includes('/notifications?cursor='))olderReads++;});
  async function holdRefresh(){
   let held=false;
   await member.route('**/api/v1/notifications',async route=>{
    const response=await route.fetch();held=true;await new Promise(r=>release=r);await route.fulfill({response});
   },{times:1});
   await member.evaluate(()=>{void ScriptNekoEditor.actions.refreshNotifications();});
   await expect.poll(()=>held).toBe(true);
   await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy','true');
   // The user reaches the bottom while refresh owns the single read queue.
   await member.locator('#notif-list').evaluate(list=>{
    list.scrollTop=list.scrollHeight;list.dispatchEvent(new Event('scroll'));list.dispatchEvent(new Event('scroll'));
   });
  }
  await holdRefresh();expect(olderReads).toBe(0);
  release();
  await expect(rows(member)).toHaveCount(20);
  await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy','false');
  expect(olderReads).toBe(1);
  expect(await member.locator('#notif-list').evaluate(list=>list.scrollTop)).toBeGreaterThan(0);
  expect(await rows(member).evaluateAll(items=>new Set(items.map(x=>x.dataset.notificationId)).size)).toBe(20);
  await member.locator('#notif-list').evaluate(list=>list.scrollTop=0);
  await holdRefresh();
  await member.evaluate(()=>ScriptNekoEditor.actions.closeNotifDropdown());
  await member.evaluate(()=>{void ScriptNekoEditor.actions.toggleNotifDropdown();});
  release();
  await expect(rows(member)).toHaveCount(10);
  await expect(member.locator('#notif-dropdown')).toHaveAttribute('aria-busy','false');
  expect(olderReads).toBe(1); // The former panel's scroll intention never loads a new panel's history.
  expect(await member.locator('#notif-list').evaluate(list=>list.scrollTop)).toBe(0);
 }finally{release?.();await p.close();}
});
