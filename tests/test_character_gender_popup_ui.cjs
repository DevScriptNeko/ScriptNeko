const {test,expect}=require('@playwright/test');
const path=require('node:path'),fs=require('node:fs');
const root=path.resolve(__dirname,'..'),dictionary=JSON.parse(fs.readFileSync(path.join(root,'locales/en.json'),'utf8')).messages;
for(const width of [1366,390])test('character check reuses configured AI and streams results at '+width+'px',async({page})=>{
 await page.setViewportSize({width,height:844});await page.route('**/*',route=>route.abort());
 await page.route('http://127.0.0.1/fixture',route=>route.fulfill({contentType:'text/html',body:'<html class="neko-base neko-workspace" data-theme="light"><body></body></html>'}));
 await page.goto('http://127.0.0.1/fixture');
 await page.addStyleTag({path:path.join(root,'appearance/neko/theme.css')});await page.addStyleTag({path:path.join(root,'static/character-gender-check.css')});
 await page.evaluate(messages=>window.I18N={t:(key,values={})=>Object.entries(values).reduce((text,[name,value])=>text.replaceAll('{'+name+'}',String(value)),messages[key]||key)},dictionary);
 await page.addScriptTag({path:path.join(root,'static/character-gender-check.js')});
 await page.evaluate(async()=>{
  const pid='a'.repeat(32),cid='b'.repeat(32),revision='c'.repeat(64),jid='d'.repeat(32);
  const check={id:jid,project_id:pid,character_id:cid,configuration_revision:revision,character_hash:'e'.repeat(64),state:'queued',sample_count:12,calls_used:0,tokens_used:0,result:null};
  window.requests=[];
  await ScriptNekoCharacterGender.open({projectId:pid,revision,characters:[{id:cid,name:'Mira'}],initialIds:[cid],api:{async request(url,options){
   window.requests.push({url,options});
   if(url.endsWith('/config'))return {configuration_revision:revision,default_provider:'fixture',providers:[{id:'fixture',name:'Offline fixture',model_default:'configured-model'}],cost_approved:true};
   if(options?.method==='POST')return {check};
   return {check:{...check,state:'completed',calls_used:1,tokens_used:42,result:{gender:'female',suggested_hint:'F',reason:'Explicit self-reference.',evidence:[]}}};
  }}});
 });
 await expect(page.locator('.sn-gender-options select,.sn-gender-options input[type=text]')).toHaveCount(0);
 const count=page.locator('.sn-gender-options input[type=number]');await expect(count).toHaveValue('30');await count.fill('12');
 await page.getByRole('button',{name:'Start checking',exact:true}).click();
 await expect(page.locator('.sn-gender-choice-result')).toHaveText(dictionary['v3.config.female']);
 const bodies=await page.evaluate(()=>requests.filter(r=>r.options?.method==='POST').map(r=>r.options.json));
 expect(bodies).toHaveLength(1);expect(bodies[0]).toMatchObject({provider:'fixture',model:'configured-model',sample_limit:12});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
});
