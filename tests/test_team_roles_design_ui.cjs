'use strict';
const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20411';
const roles=['translator','editor','proofreader','graphics_editor','graphics_reviewer','graphics_ai'];
async function isolated(page,width,theme='dark',language='en'){
 await page.setViewportSize({width,height:900});
 await page.addInitScript(({theme,language})=>{localStorage.setItem('gtr_theme',theme);localStorage.setItem('gtr_lang',language);},{theme,language});
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
}
async function login(page){
 expect((await page.request.get(origin+'/__fixture_login?user=1',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 return page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
}
async function team(page){
 await projectTab(page,'settings');await projectSettingsSection(page,'team');
 await expect(page.locator('#v3-config-members')).toBeVisible();
 await expect(page.locator('#v3-members-add')).toBeEnabled();
}
async function createAccount(page){
 return page.evaluate(()=>scriptNekoApi.request('/api/v1/users',{method:'POST',json:{
  username:'QA Team Aleksandra Magdalena Nowak Kowalska '+crypto.randomUUID().slice(0,8),
  password:'Synthetic-team-UI-only-password-123!',role:'translator'}}));
}
async function createMember(page,pid){
 const account=await createAccount(page);
 await page.evaluate(async({pid,id})=>{await scriptNekoApi.request('/api/v1/projects/'+pid+'/members/'+id,{method:'PUT',responseType:'empty'});
  await scriptNekoApi.request('/api/v1/projects/'+pid+'/members/'+id+'/roles',{method:'PUT',json:{roles:['translator','graphics_editor']}});},{pid,id:account.id});
 return account;
}
function member(page,id){return page.locator('.v3-member-row[data-user-id="'+id+'"]');}
async function readMember(page,pid,id){return page.evaluate(async({pid,id})=>(await scriptNekoApi.request('/api/v1/projects/'+pid+'/members')).items.find(row=>row.id===id)||null,{pid,id});}
async function readRoles(page,pid,id){return page.evaluate(async({pid,id})=>(await scriptNekoApi.request('/api/v1/projects/'+pid+'/members/'+id+'/roles')).roles,{pid,id});}
async function noOverflow(page){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
 const overflowing=await page.locator('#v3-config-members').evaluate(panel=>{
  const outer=panel.getBoundingClientRect();
  return [...panel.querySelectorAll('input,select,button,.sn-team-member-identity,.sn-team-member-roles,.sn-team-member-actions')]
   .filter(node=>node.getClientRects().length).filter(node=>{const box=node.getBoundingClientRect();return box.left<outer.left-1||box.right>outer.right+1;})
   .map(node=>node.id||node.className||node.tagName);
 });expect(overflowing).toEqual([]);
}
for(const width of [1440,1920,1280,390])for(const theme of ['dark','light'])for(const language of ['en','pl']){
 test('team cards retain readable roles and independent AI controls '+width+' '+theme+' '+language,async({page},info)=>{
  const errors=[];page.on('pageerror',error=>errors.push(error.message));await isolated(page,width,theme,language);
  const pid=await login(page),account=await createMember(page,pid);await team(page);const row=member(page,account.id);
  await expect(row).toHaveClass(/sn-team-member/);await expect(row.locator('.sn-team-member-identity')).toContainText(account.username);
  await expect(row.locator('.sn-team-member-avatar')).toBeVisible();await expect(row.locator('.sn-team-member-avatar')).toHaveAttribute('data-palette',/.+/);
  await expect(row.locator('.sn-team-member-status')).toHaveAttribute('data-active','true');expect((await row.locator('.sn-team-member-status').innerText()).length).toBeGreaterThan(3);
  await expect(row.locator('.sn-team-member-roles .sn-team-role')).toHaveCount(6);
  for(const role of roles){const input=row.locator('[data-role="'+role+'"]');await expect(input).toBeVisible();await expect(input).toBeEnabled();
   expect((await input.locator('..').textContent()).trim().length).toBeGreaterThan(3);}
  expect(await row.locator('.sn-team-member-roles').innerText()).not.toMatch(/v3\.config\.|config\.(?:translator|graphics)/);
  const access=row.locator('.sn-member-ai');await expect(access).toBeVisible();await expect(access.locator('[data-ai-chat-access]')).not.toBeChecked();
  await expect(access.locator('[data-save-ai-chat]')).toBeVisible();await expect(row.locator('[data-save-member]')).toBeVisible();
  await expect(access.locator('details')).not.toHaveAttribute('open');await noOverflow(page);
  await page.screenshot({path:info.outputPath('team-roles-default-'+width+'-'+theme+'-'+language+'.png'),fullPage:true});await access.locator('summary').click();
  await expect(access.locator('[data-ai-member-limit]')).toHaveCount(3);for(const input of await access.locator('[data-ai-member-limit]').all())await expect(input).toBeVisible();
  const clippedLimits=await access.locator('[data-ai-member-limit]').evaluateAll(inputs=>inputs.filter(input=>{
   const css=getComputedStyle(input),canvas=document.createElement('canvas'),context=canvas.getContext('2d');context.font=css.font;
   const text=Math.max(input.value.length,input.max.length)===input.max.length?input.max:input.value;
   return input.clientWidth+1<context.measureText(text).width+parseFloat(css.paddingLeft)+parseFloat(css.paddingRight)+20;
  }).map(input=>input.dataset.aiMemberLimit));expect(clippedLimits).toEqual([]);
  await expect(page.locator('html')).toHaveAttribute('data-theme',theme);await noOverflow(page);
  await page.screenshot({path:info.outputPath('team-roles-limits-'+width+'-'+theme+'-'+language+'.png'),fullPage:true});expect(errors).toEqual([]);
  await page.evaluate(({pid,id})=>scriptNekoApi.request('/api/v1/projects/'+pid+'/members/'+id+'/roles',{method:'PUT',json:{roles:[]}}),{pid,id:account.id});
 });
}
for(const width of [1440,390])test('membership, all role permissions and AI grant retries persist independently at '+width,async({page},info)=>{
 const errors=[],paid=[],commands=[];page.on('pageerror',error=>errors.push(error.message));
 page.on('request',request=>{if(request.method()==='POST'&&/\/(?:ai-assistant\/turns|graphics\/image-edits|ai-team\/runs)$/.test(new URL(request.url()).pathname))paid.push(request.url());});
 await isolated(page,width,width===390?'light':'dark',width===390?'pl':'en');const pid=await login(page),account=await createAccount(page);await team(page);
 await page.locator('#v3-members-user').selectOption(String(account.id));await page.locator('#v3-members-add').click();const row=member(page,account.id);
 await expect(row.locator('[data-role]')).toHaveCount(6);expect(await readMember(page,pid,account.id)).not.toBeNull();
 for(const role of roles)await row.locator('[data-role="'+role+'"]').check();
 await row.locator('.sn-member-ai [data-ai-chat-access]').check();
 await row.locator('[data-save-member]').click();await expect.poll(()=>readRoles(page,pid,account.id)).toEqual([...roles].sort());
 await expect(row.locator('.sn-member-ai [data-ai-chat-access]')).not.toBeChecked();expect((await readMember(page,pid,account.id)).allow_ai_chat).toBe(false);
 const endpoint=origin+'/api/v1/projects/'+pid+'/members/'+account.id+'/ai-chat';let first=true;
 await page.route(endpoint,async route=>{if(route.request().method()!=='PATCH')return route.fallback();commands.push(route.request().postDataJSON());
  if(first){first=false;await route.abort('failed');}else await route.fallback();});
 const access=row.locator('.sn-member-ai');await access.locator('summary').click();
 await access.locator('[data-ai-member-limit=daily_tokens]').fill('21000');await access.locator('[data-ai-member-limit=daily_calls]').fill('9');
 await access.locator('[data-ai-member-limit=monthly_tokens]').fill('90000');await access.locator('[data-ai-chat-access]').check();await access.locator('[data-save-ai-chat]').click();
 await expect(access.locator('[data-ai-chat-access]')).toBeDisabled();for(const input of await access.locator('[data-ai-member-limit]').all())await expect(input).toBeDisabled();
 await expect(access.locator('[data-save-ai-chat]')).toBeEnabled();expect((await readMember(page,pid,account.id)).allow_ai_chat).toBe(false);
 await access.locator('[data-save-ai-chat]').click();await expect.poll(async()=>{const saved=await readMember(page,pid,account.id);return {allow:saved.allow_ai_chat,limits:saved.ai_chat_limits};})
  .toEqual({allow:true,limits:{daily_tokens:21000,daily_calls:9,monthly_tokens:90000}});
 expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);await expect(row.locator('.sn-member-ai [data-ai-chat-access]')).toBeEnabled();
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await team(page);
 for(const role of roles)await expect(row.locator('[data-role="'+role+'"]')).toBeChecked();await expect(row.locator('.sn-member-ai [data-ai-chat-access]')).toBeChecked();
 await row.locator('.sn-member-ai summary').click();await expect(row.locator('[data-ai-member-limit=daily_tokens]')).toHaveValue('21000');await noOverflow(page);
 await page.screenshot({path:info.outputPath('team-roles-saved-'+width+'.png'),fullPage:true});
 await row.locator('[data-remove-member]').click();await expect(page.locator('.sn-confirm-dialog[open]')).toBeVisible();
 await page.locator('.sn-confirm-dialog[open] .sn-dialog-actions button').last().click();await expect(row).toHaveCount(0);expect(await readMember(page,pid,account.id)).toBeNull();
 await expect(page.locator('#v3-members-user option[value="'+account.id+'"]')).toHaveCount(1);expect(errors).toEqual([]);expect(paid).toEqual([]);
});
