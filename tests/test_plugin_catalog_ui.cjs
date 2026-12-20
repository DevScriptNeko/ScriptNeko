'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {openGlobalSettings,globalSection,translationSection,configurePlugin,closePlugin}=require('./settings_ui_public.cjs');
const fs=require('node:fs/promises');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN,profilesPath='/api/v1/settings/game-profiles';
const rows=page=>page.locator('#plugin-settings-list .sn-plugin-row');
async function start(page,{language='en'}={}){
    const errors=[],writes=[];page.on('pageerror',error=>errors.push(error.message));
    page.on('request',request=>{const path=new URL(request.url()).pathname;if(request.method()==='POST'&&path.startsWith('/api/v1/settings/'))writes.push(request);});
    await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await openGlobalSettings(page);await globalSection(page,'plugins');
    await expect(page.locator('#plugin-catalog-status')).toBeEmpty();
    await expect(page.locator('#plugin-settings-list [data-plugin-configure=cloudflare_quick_tunnel]')).toBeEnabled();
    return {errors,writes};
}
async function category(page,value){await page.locator('#plugin-category-'+value).click();await expect(page.locator('#plugin-category-'+value)).toHaveAttribute('aria-selected','true');}
async function query(page,value){await page.locator('#plugin-catalog-search').fill(value);}
async function profilePage(page,action,{q='Catalog game',offset=0,owner='',count=12}={}){
    // The first complete catalog scan took over 20s in the Windows UI run.
    const [response]=await Promise.all([
        page.waitForResponse(response=>{
            const {pathname,searchParams}=new URL(response.url());
            return pathname===profilesPath&&searchParams.get('q')===q&&searchParams.get('plugin_id')===owner
                &&searchParams.get('offset')===String(offset);
        },{timeout:30000}),
        action()
    ]);
    expect(response.ok()).toBe(true);
    await expect(page.locator('#plugin-settings-list [data-profile-id]')).toHaveCount(count);
}
async function openProfiles(page,q='Catalog game',count=12){
    // The search field is shared. Set it before opening the tab so a stale
    // engine query doesn't launch a second full catalog scan on the server.
    await query(page,q);
    await profilePage(page,()=>category(page,'profiles'),{q,count});
}

test('profile rows distinguish platform and distribution and keep unspecified or invalid metadata explicitly unknown',async({page},info)=>{
    const {errors,writes}=await start(page,{language:'pl'});
    const examples=[
        {name:'Example Novel · Steam edition',platform:'pc',distribution:'steam'},
        {name:'The Offline Novel · GOG edition',platform:'windows',distribution:'gog'},
        {name:'Night Garden · Epic edition',platform:'pc',distribution:'epic'},
        {name:'Steam PC title with no declared metadata'},
        {name:'Untrusted catalog metadata',platform:'<img src=x onerror=alert(1)>',distribution:'<script>alert(1)</script>'}
    ].map((item,index)=>({profile_id:'catalog_engine_001:metadata-'+index,plugin_id:'catalog_engine_001',plugin_name:'Community VN Engine',
        engine:'Example Engine',edition:'English',enabled:true,catalog_state:'indexed',...item}));
    await page.route('**'+profilesPath+'?*',route=>{
        const filter=new URL(route.request().url()).searchParams.get('q').toLowerCase();
        const items=examples.filter(item=>[item.name,item.platform,item.distribution].join(' ').toLowerCase().includes(filter));
        return route.fulfill({json:{success:true,total:items.length,limit:12,offset:0,items}});
    });
    await category(page,'profiles');await expect(rows(page)).toHaveCount(5);
    const row=index=>page.locator('[data-profile-id="catalog_engine_001:metadata-'+index+'"]');
    await expect(row(0).locator('[data-profile-metadata="platform"]')).toHaveText('PC');
    await expect(row(0).locator('[data-profile-metadata="distribution"]')).toHaveText('Steam');
    await expect(row(1).locator('[data-profile-metadata="distribution"]')).toHaveText('GOG');
    for(const index of [3,4])await expect(row(index).locator('[data-metadata-value="unknown"]')).toHaveCount(2);
    await expect(page.locator('#plugin-settings-list img,#plugin-settings-list script')).toHaveCount(0);
    for(const viewport of [{width:1366,height:900},{width:390,height:844}])for(const theme of ['light','dark']){
        await page.setViewportSize(viewport);await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await page.locator('#plugin-category-profiles').scrollIntoViewIfNeeded();
        const bounds=await page.locator('#settings-plugins').evaluate(section=>({width:section.clientWidth,scroll:section.scrollWidth}));
        expect(bounds.scroll).toBeLessThanOrEqual(bounds.width+1);
        await page.locator('#plugin-settings-list').screenshot({path:info.outputPath('profile-platforms-'+viewport.width+'-'+theme+'.png'),animations:'disabled'});
    }
    await query(page,'GOG');await expect(rows(page)).toHaveCount(1);await expect(rows(page).first()).toContainText('The Offline Novel');
    expect(errors).toEqual([]);expect(writes).toEqual([]);
});

test('300 engines and 600 profiles paginate without building hidden forms or executing engines',async({page},info)=>{
    const {errors,writes}=await start(page);
    const profileTimings=[];page.on('requestfinished',request=>{if(new URL(request.url()).pathname===profilesPath)profileTimings.push({durationMs:request.timing().responseEnd});});
    await expect(page.locator('#plugin-config-forms form')).toHaveCount(0);
    await expect(rows(page).filter({has:page.locator('[data-plugin-configure^=catalog_engine_]')})).toHaveCount(0);
    await category(page,'engines');await query(page,'Catalog engine');await expect(rows(page)).toHaveCount(12);
    await expect(page.locator('#plugin-catalog-pager')).toContainText('300');
    const first=await rows(page).first().getAttribute('data-plugin-id');await page.locator('#plugin-catalog-pager [data-plugin-page=next]').click();
    await expect.poll(()=>rows(page).first().getAttribute('data-plugin-id')).not.toBe(first);
    await page.locator('#plugin-catalog-state').selectOption('enabled');await expect(page.locator('#plugin-catalog-pager')).toContainText('200');
    await expect(rows(page)).toHaveCount(12);await page.locator('#plugin-catalog-state').selectOption('all');
    await openProfiles(page);
    await expect(page.locator('#plugin-catalog-pager')).toContainText('600');
    await expect(rows(page).first()).toHaveAttribute('data-profile-id','catalog_engine_000:edition-0');
    await profilePage(page,()=>page.locator('#plugin-catalog-pager [data-plugin-page=next]').click(),{offset:12});
    await expect(rows(page).first()).toHaveAttribute('data-profile-id','catalog_engine_006:edition-0');
    const owner='catalog_engine_007';
    await profilePage(page,()=>page.locator('#plugin-profile-owner').selectOption(owner),{owner,count:2});
    await expect(rows(page).first()).toHaveAttribute('data-profile-id',owner+':edition-0');
    await expect(rows(page).last()).toHaveAttribute('data-profile-id',owner+':edition-1');
    await expect(page.locator('#plugin-settings-list [data-plugin-toggle]')).toHaveCount(0);
    await expect(page.locator('#plugin-config-forms form')).toHaveCount(0);
    await page.locator('#plugin-settings-list [data-plugin-profile-owner]').first().click();await expect(page.locator('#plugin-config-dialog')).toBeVisible();
    await expect(page.locator('#plugin-config-forms form')).toHaveCount(1);await closePlugin(page);
    const proof=await page.evaluate(async()=>{
        const data=await scriptNekoApi.request('/api/v1/settings/plugins');
        const fake=data.plugins.filter(plugin=>plugin.id.startsWith('catalog_engine_'));
        return {engines:fake.length,errors:fake.filter(plugin=>plugin.error).map(plugin=>plugin.id),forms:document.querySelectorAll('#plugin-config-forms form').length};
    });
    expect(proof).toEqual({engines:300,errors:[],forms:1});expect(writes).toEqual([]);expect(errors).toEqual([]);
    await fs.writeFile(info.outputPath('catalog-scale-proof.json'),JSON.stringify({...proof,profileTimings},null,2));
});

test('provider drafts and uncertain command identities survive catalog navigation and pagination',async({page})=>{
    const {errors}=await start(page);await translationSection(page,'providers');await configurePlugin(page,'deepseek');
    const model=page.locator('#plugin-deepseek-model'),secret=page.locator('#plugin-deepseek-api_key');
    await model.fill('catalog-fixture-model');await secret.fill('synthetic-catalog-secret');await closePlugin(page);
    await globalSection(page,'plugins');await category(page,'engines');await query(page,'Catalog engine');await page.locator('#plugin-catalog-pager [data-plugin-page=next]').click();
    await openProfiles(page,'Catalog game 010',2);
    await translationSection(page,'providers');await configurePlugin(page,'deepseek');
    await expect(model).toHaveValue('catalog-fixture-model');await expect(secret).toHaveValue('synthetic-catalog-secret');
    const commands=[];let lose=true;
    await page.route('**/api/v1/settings/plugins/deepseek',async route=>{
        if(route.request().method()!=='POST')return route.continue();commands.push(route.request().postDataJSON());
        if(lose){lose=false;await route.fetch();await route.abort();}else await route.continue();
    });
    const form=page.locator('#plugin-config-forms form[data-plugin-id=deepseek]');await form.locator('button[type=submit]').click();
    await expect(form.locator('button[type=submit]')).toContainText('Retry');await expect(secret).toHaveValue('synthetic-catalog-secret');await closePlugin(page);
    await globalSection(page,'plugins');await category(page,'utilities');await query(page,'missing fixture');await expect(rows(page)).toHaveCount(0);
    await translationSection(page,'providers');await configurePlugin(page,'deepseek');await form.locator('button[type=submit]').click();
    await expect(form.locator('button[type=submit]')).toContainText('Save');expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);
    const stored=await page.evaluate(async()=>(await scriptNekoApi.request('/api/v1/settings/plugins')).plugins.find(plugin=>plugin.id==='deepseek'));
    expect(stored.values.model).toBe('catalog-fixture-model');expect(stored.fields.api_key.configured).toBe(true);
    expect(await page.evaluate(()=>Object.values(localStorage).some(value=>value.includes('synthetic-catalog-secret')))).toBe(false);expect(errors).toEqual([]);
});

test('profile reads ignore cancelled late responses and recover from a request error',async({page})=>{
    const {errors,writes}=await start(page);let release,entered,finished;
    const gate=new Promise(resolve=>release=resolve),started=new Promise(resolve=>entered=resolve);
    const lateRead=new Promise(resolve=>finished=resolve);
    await page.route('**'+profilesPath+'?*',async route=>{
        const q=new URL(route.request().url()).searchParams.get('q');if(q!=='Catalog game 001')return route.continue();
        entered();await gate;
        try{await route.fulfill({json:{success:true,total:0,limit:12,offset:0,items:[]}});}catch{/* Expected: the old read was explicitly aborted. */}
        finally{finished();}
    });
    await query(page,'Catalog game 001');await category(page,'profiles');await started;
    try{
        const q='Catalog game 002';
        await profilePage(page,()=>query(page,q),{q,count:2});
        await expect(rows(page).first()).toContainText(q);
    }finally{release();}
    await lateRead;
    await expect(page.locator('#plugin-profile-status')).toBeEmpty();await expect(rows(page)).toHaveCount(2);
    let fail=true;await page.route('**'+profilesPath+'?*',route=>{
        if(new URL(route.request().url()).searchParams.get('q')!=='Broken fixture')return route.fallback();
        return fail?route.fulfill({status:503,json:{success:false,error:'Synthetic catalog read failure'}}):route.continue();
    });
    await query(page,'Broken fixture');await expect(page.locator('#plugin-profile-status')).toContainText('could not be loaded');
    fail=false;
    const retry=page.locator('#plugin-settings-list').getByRole('button',{name:'Try again',exact:true});
    await profilePage(page,()=>retry.click(),{q:'Broken fixture',count:0});
    await expect(page.locator('#plugin-profile-status')).toBeEmpty();await expect(rows(page)).toHaveCount(0);expect(writes).toEqual([]);expect(errors).toEqual([]);
});

test('all plugin categories stay readable in light and dark laptop and mobile layouts',async({page},info)=>{
    const {errors,writes}=await start(page),facts=[];
    for(const viewport of [{width:1366,height:768},{width:390,height:844},{width:320,height:740}])for(const theme of ['light','dark']){
        await page.setViewportSize(viewport);await page.evaluate(async theme=>{document.documentElement.dataset.theme=theme;await document.fonts.ready;},theme);
        for(const value of ['utilities','engines','profiles']){
            if(value==='profiles')await openProfiles(page);
            else{
                await category(page,value);await query(page,value==='engines'?'Catalog engine':'');
                await expect(rows(page).first()).toBeVisible();
            }
            await page.locator('#plugin-category-'+value).scrollIntoViewIfNeeded();
            const fact=await page.locator('#settings-plugins').evaluate(section=>({
                viewport:{width:innerWidth,height:innerHeight},theme:document.documentElement.dataset.theme,
                width:section.clientWidth,scroll:section.scrollWidth,
                controls:[...section.querySelectorAll('.sn-plugin-catalog-tabs button')].map(button=>{const r=button.getBoundingClientRect();return {width:r.width,height:r.height,left:r.left,right:r.right,selected:button.getAttribute('aria-selected')};})
            }));facts.push({...fact,category:value});
            expect(fact.scroll).toBeLessThanOrEqual(fact.width+1);expect(fact.controls.filter(control=>control.selected==='true')).toHaveLength(1);
            for(const control of fact.controls){expect(control.left).toBeGreaterThanOrEqual(-1);expect(control.right).toBeLessThanOrEqual(viewport.width+1);expect(control.height).toBeGreaterThanOrEqual(38);}
            await page.screenshot({path:info.outputPath('plugins-'+value+'-'+viewport.width+'-'+theme+'.png'),animations:'disabled'});
        }
    }
    await fs.writeFile(info.outputPath('layout-proof.json'),JSON.stringify(facts,null,2));expect(writes).toEqual([]);expect(errors).toEqual([]);
});
