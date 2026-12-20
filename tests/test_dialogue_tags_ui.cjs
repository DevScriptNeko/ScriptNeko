'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {installTransport}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_DIALOGUE_TAG_UI_ORIGIN||'http://127.0.0.1:20391';
async function setup(page){
 await installTransport(page);await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 expect((await page.request.get(origin+'/__fixture_login?user=1',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 await expect(page.locator('#dialogue-tags')).toBeVisible();await expect(page.locator('#dialogue-tag-menu-trigger')).toBeVisible();await expect(page.locator('#dialogue-tag-edit')).toBeEnabled();
 return await page.evaluate(()=>({projectId:scriptNekoTestHTTP.config().PROJECT_ID}));
}
async function actions(page){await page.locator('#dialogue-tag-menu-trigger').click();await expect(page.locator('#dialogue-tag-action-menu')).toBeVisible();}
async function tag(page,name){await actions(page);await page.locator('#dialogue-tag-edit').click();await page.locator('#dialogue-tag-name').fill(name);await page.locator('#dialogue-tag-create button').click();await expect(page.locator('#dialogue-tag-options')).toContainText(name);await page.locator('#dialogue-tag-apply').click();await expect(page.locator('#dialogue-tag-picker')).not.toBeVisible();await expect(page.locator('#dialogue-tag-chips')).toContainText(name);await expect(page.locator('#dialogue-tag-header-chips')).toBeVisible();await expect(page.locator('#dialogue-tag-header-chips')).toContainText(name);}

for(const width of [1280,390])test('manual labels and searchable project browser preserve literal text at '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));await setup(page);
 const name='Quest '+width+' <img src=x onerror=alert(1)>';
 const before=await page.locator('#tgt-ta').inputValue();await tag(page,name);expect(await page.locator('#tgt-ta').inputValue()).toBe(before);expect(await page.locator('#dialogue-tag-chips img').count()).toBe(0);expect(await page.locator('#dialogue-tag-header-chips img').count()).toBe(0);
 await expect(page.locator('#dialogue-tag-header-chips .sn-dialogue-header-tag', {hasText:name})).toHaveAttribute('title',name);
 expect(await page.locator('#dialogue-tag-header-chips').evaluate(node=>Boolean(node.closest('.sn-speaker-copy')?.querySelector('#meta-key')))).toBe(true);
 await actions(page);await page.locator('#dialogue-tag-browse').click();await page.locator('#dialogue-tag-browser-search').fill('Quest '+width);
 await expect(page.locator('#dialogue-tag-browser-list .sn-tag-option')).toHaveCount(1);await page.locator('#dialogue-tag-browser-list .sn-tag-option').click();
 await expect(page.locator('#dialogue-tag-entries .sn-tag-entry')).toHaveCount(1);await expect(page.locator('#dialogue-tag-entries')).toContainText(before);
 const center=await page.locator('#dialogue-tag-browser').evaluate(node=>{const box=node.getBoundingClientRect();return {x:Math.abs(box.x+box.width/2-innerWidth/2),y:Math.abs(box.y+box.height/2-innerHeight/2)};});expect(center.x).toBeLessThanOrEqual(2);expect(center.y).toBeLessThanOrEqual(2);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:info.outputPath('tags-'+theme+'-'+width+'.png'),fullPage:true});}
 await page.locator('#dialogue-tag-entries .sn-tag-entry').click();await expect(page.locator('#dialogue-tag-browser')).not.toBeVisible();await expect(page.locator('#dialogue-tag-chips')).toContainText(name);await expect(page.locator('#dialogue-tag-header-chips')).toContainText(name);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:info.outputPath('tag-header-'+theme+'-'+width+'.png'),fullPage:true});}
 expect(errors).toEqual([]);
});

test('speaker header clears tags while navigating and ignores a late read for another dialogue',async({page})=>{
 await setup(page);const name='Header selection';await tag(page,name);
 const selected=await page.evaluate(async()=>{const entries=await scriptNekoTestHTTP.entries(),index=scriptNekoTestHTTP.index();return{current:entries[index],next:entries[index+1]};});
 expect(selected.next).toBeTruthy();const path='**/api/v1/projects/*/documents/'+selected.next.document_id+'/entries/'+selected.next.id+'/tags';
 let release,startedResolve;const held=new Promise(resolve=>release=resolve),started=new Promise(resolve=>startedResolve=resolve);
 await page.route(path,async route=>{
  if(route.request().method()!=='GET'){await route.continue();return;}
  startedResolve();await held;await route.fulfill({json:{success:true,revision:0,entry_revision:selected.next.revision,tags:[{id:'f'.repeat(32),name:'Late unrelated label',color:'#a78bfa',revision:0}],can_edit:true}});
 });
 await page.locator('#btn-next').click();await started;await expect(page.locator('#meta-key')).toHaveText(String(selected.next.unit_id));await expect(page.locator('#dialogue-tag-header-chips')).toBeHidden();await expect(page.locator('#dialogue-tag-header-chips .sn-dialogue-header-tag')).toHaveCount(0);
 await page.locator('#btn-prev').click();await expect(page.locator('#meta-key')).toHaveText(String(selected.current.unit_id));await expect(page.locator('#dialogue-tag-header-chips')).toContainText(name);
 const settled=page.waitForResponse(response=>response.url().endsWith('/entries/'+selected.next.id+'/tags'));release();await settled;
 await expect(page.locator('#dialogue-tag-header-chips')).toContainText(name);await expect(page.locator('#dialogue-tag-header-chips')).not.toContainText('Late unrelated label');
});
test('lost committed tag response is explicitly retried without duplicate history',async({page})=>{
 await setup(page);const name='Receipt fixture';await actions(page);await page.locator('#dialogue-tag-edit').click();await page.locator('#dialogue-tag-name').fill(name);await page.locator('#dialogue-tag-create button').click();await expect(page.locator('#dialogue-tag-options')).toContainText(name);
 const sent=[];let dropped=false;await page.route('**/api/v1/projects/*/documents/*/entries/*/tags',async route=>{
  if(route.request().method()!=='PUT'){await route.continue();return;}
  sent.push(route.request().postDataJSON());if(!dropped){dropped=true;await route.fetch();await route.abort('connectionfailed');return;}await route.continue();
 });
 await page.locator('#dialogue-tag-apply').click();await expect(page.locator('#dialogue-tag-retry')).not.toHaveAttribute('hidden');
 await page.locator('#dialogue-tag-picker form[method=dialog] button').click();await page.locator('#dialogue-tag-retry').click();
 await expect(page.locator('#dialogue-tag-retry')).not.toBeVisible();await expect(page.locator('#dialogue-tag-chips')).toContainText(name);expect(sent).toHaveLength(2);expect(sent[1]).toEqual(sent[0]);
});

for(const width of [1280,390])test('compact tag menu precedes Task and supports dismissal, keyboard and highlight preferences at '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:900});await setup(page);
 const trigger=page.locator('#dialogue-tag-menu-trigger'),menu=page.locator('#dialogue-tag-action-menu');
 expect(await page.locator('#dialogue-tags').evaluate(node=>node.parentElement.classList.contains('sn-dialogue-footer')&&node.nextElementSibling?.getAttribute('onclick')==='ScriptNekoEditor.actions.openTaskFromEntry()')).toBe(true);
 await expect(page.locator('#dialogue-tag-edit')).not.toBeVisible();await expect(page.locator('#dialogue-tag-browse')).not.toBeVisible();
 await actions(page);await trigger.click();await expect(menu).not.toBeVisible();await expect(trigger).toHaveAttribute('aria-expanded','false');
 await actions(page);await page.locator('#tgt-ta').click();await expect(menu).not.toBeVisible();
 await trigger.focus();await trigger.press('ArrowDown');await expect(page.locator('#dialogue-tag-edit')).toBeFocused();
 const source=await page.locator('#src-ta').textContent();await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowLeft');await expect(page.locator('#src-ta')).toHaveText(source);
 await page.keyboard.press('ArrowDown');await expect(page.locator('#dialogue-tag-browse')).toBeFocused();
 await page.keyboard.press('End');await expect(page.locator('#tag-highlight-chk')).toBeFocused();
 const checked=await page.locator('#tag-highlight-chk').isChecked();await page.keyboard.press('Space');
 await expect(page.locator('#tag-highlight-chk')).toHaveAttribute('aria-checked',String(!checked));
 expect(await page.evaluate(()=>localStorage.getItem('gtr_tag_highlight'))).toBe(checked?'0':'1');
 await page.keyboard.press('Escape');await expect(menu).not.toBeVisible();await expect(trigger).toBeFocused();
 await actions(page);await page.locator('#dialogue-tag-edit').click();await expect(menu).not.toBeVisible();await expect(page.locator('#dialogue-tag-picker')).toBeVisible();
 await page.locator('#dialogue-tag-picker form[method=dialog] button').click();await expect(trigger).toBeFocused();
 await actions(page);await page.locator('#dialogue-tag-browse').click();await expect(menu).not.toBeVisible();await expect(page.locator('#dialogue-tag-browser')).toBeVisible();
 await page.locator('#dialogue-tag-browser form[method=dialog] button').click();
 for(const theme of ['light','dark']){
  await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await actions(page);
  const bounds=await menu.boundingBox();expect(bounds.x).toBeGreaterThanOrEqual(0);expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath('tag-menu-'+theme+'-'+width+'.png'),fullPage:true});await trigger.click();
 }
});
