'use strict';
const {test,expect,projectTab,projectSettingsSection}=require('./editor_ui_public.cjs');
const {openGlobalSettings,globalSection,translationSection,configurePlugin,closePlugin}=require('./settings_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20136';
const globalSections=['general','translation','spellcheck','mcp','plugins','appearance','users','templates','project-packages','diagnostics'];
const translationSections=['defaults','providers','presets','ai-assistant'];
const projectSections=['general','translation','tools','team','access','info'];
test('all approved settings screens render in both themes and at desktop/mobile widths without writes',async({page},info)=>{
  test.setTimeout(120000);
  const errors=[],writes=[];page.on('pageerror',error=>errors.push(error.message));
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  await selectTheme(page,'neko');
  const projectId=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
  const projectPath='/api/v1/projects/'+projectId;
  const backgroundPosts=new Set([projectPath+'/translation-memory/suggestions',projectPath+'/document-sync',
    '/api/v1/plugins/cloudflare_quick_tunnel/actions/status']);
  const preparations=[];
  await page.route('**/*',route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(url.pathname.startsWith('/api/')&&!['GET','HEAD'].includes(request.method())){
      // Block every command, including the local overlay warm-up on editor startup.
      if(request.method()==='POST'&&url.pathname===projectPath+'/local-devices/native-prepare'
          &&new URL(request.frame().url()).pathname==='/editor/Fixture/'){
        preparations.push(request.postData());
      }else if(request.method()!=='POST'||!backgroundPosts.has(url.pathname)){
        writes.push(request.method()+' '+url.pathname);
      }
      return route.abort();
    }
    return route.continue();
  });
  async function contained(){
    // Measure the whole panel in one layout snapshot at each size and theme.
    const layout=await page.evaluate(()=>{
      const panels=document.querySelectorAll('#settings-modal');
      if(panels.length!==1)throw new Error('Expected exactly one settings panel');
      const panel=panels[0],titles=panel.querySelectorAll('.sn-settings-title'),title=titles[0];
      const ids=[...panel.querySelectorAll('[id]')].map(el=>el.id),seen=new Set(),duplicates=[];
      for(const id of ids){if(seen.has(id))duplicates.push(id);seen.add(id);}
      const own=title?.getBoundingClientRect(),parent=title?.parentElement.getBoundingClientRect();
      const back=title?.closest('.sn-settings-heading').querySelector('[data-v3-tab="projects"],.modal-close')?.getBoundingClientRect();
      const sameRow=back&&own.bottom>back.top&&own.top<back.bottom;
      return {pageFits:document.documentElement.scrollWidth<=innerWidth+1,panelFits:panel.scrollWidth<=panel.clientWidth+1,
        titleFits:titles.length<=1&&(!title||title.scrollWidth<=title.clientWidth+1),
        withinParent:!title||own.right<=parent.right+1,clearOfBack:!sameRow||own.right<=back.left+1,duplicates};
    });
    expect(layout).toEqual({pageFits:true,panelFits:true,titleFits:true,withinParent:true,clearOfBack:true,duplicates:[]});
  }
  for(const scope of ['global','project']){
    await page.goto(scope==='global'?origin+'/':origin+'/editor/Fixture/');
    if(scope==='global')await openGlobalSettings(page);
    else{await page.evaluate(()=>scriptNekoTestDOM.ready());await projectTab(page,'settings');await expect(page.locator('#v3-config-source')).not.toHaveValue('');}
    for(const theme of ['light','dark']){
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
      for(const width of [1440,390,320]){
        await page.setViewportSize({width,height:1000});
        for(const name of scope==='global'?globalSections:projectSections){
          if(scope==='global')await globalSection(page,name);else await projectSettingsSection(page,name);
          await contained();
          if(scope==='global'&&name==='translation'){
            if(width<=390){
              const bounds=await page.locator('#settings-translation .sn-translation-tabs').evaluate(node=>{
                const parent=node.getBoundingClientRect();
                return {left:parent.left,right:parent.right,buttons:[...node.querySelectorAll('[data-global-translation-tab]')].map(button=>{
                  const rect=button.getBoundingClientRect();return {id:button.dataset.globalTranslationTab,left:rect.left,right:rect.right};
                })};
              });
              expect(bounds.buttons.map(button=>button.id)).toEqual(translationSections);
              for(const button of bounds.buttons){
                expect(button.left).toBeGreaterThanOrEqual(bounds.left-1);
                expect(button.right).toBeLessThanOrEqual(bounds.right+1);
              }
            }
            for(const inner of translationSections){
              // The outer Translation section is already selected.
              const tab=page.locator('#settings-translation [data-global-translation-tab="'+inner+'"]');
              await tab.click();await expect(tab).toHaveAttribute('aria-selected','true');
              await expect(page.locator('#settings-translation [data-global-translation-panel="'+inner+'"]')).toBeVisible();
              await contained();
              await expect(page.locator('#settings-translation [data-global-translation-panel]:visible')).toHaveCount(1);
              await page.screenshot({path:info.outputPath('global-translation-'+inner+'-'+theme+'-'+width+'.png'),animations:'disabled',fullPage:true});
            }
          }
          if(width!==320)await page.screenshot({path:info.outputPath(scope+'-'+name+'-'+theme+'-'+width+'.png'),animations:'disabled',fullPage:true});
        }
      }
    }
    if(scope==='project')expect(await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID)).toBe(projectId);
    // Login redirects to the editor before the global settings visit. Opening
    // project settings then starts a new editor document with its own warm-up.
    expect(preparations.length).toBeLessThanOrEqual(1);
    if(preparations.length)expect(JSON.parse(preparations.shift())).toEqual({language:'pl'});
  }
  expect(writes).toEqual([]);
  expect(errors).toEqual([]);
});

test('global sections place admin translation controls and formats in their public destinations',async({page,browser})=>{
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
  await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');await openGlobalSettings(page);
  expect(await page.locator('#settings-modal [data-global-settings-tab]').evaluateAll(nodes=>nodes.map(node=>node.dataset.globalSettingsTab))).toEqual(globalSections);
  await expect(page.locator('#settings-tab-editor,#settings-tab-presets')).toHaveCount(0);
  await globalSection(page,'general');
  await expect(page.locator('#settings-general #server-port')).toBeEnabled();
  await expect(page.locator('#settings-general #max-parallel,#settings-general #system-message')).toHaveCount(0);
  await translationSection(page,'defaults');
  await expect(page.locator('#settings-translation #max-retries')).toBeEnabled();
  await expect(page.locator('#settings-translation #server-port')).toHaveCount(0);
  await translationSection(page,'providers');
  await expect(page.locator('#plugin-translation-list [data-plugin-configure="deepseek"]')).toBeEnabled();
  await expect(page.locator('#plugin-settings-list [data-plugin-configure="deepseek"]')).toHaveCount(0);
  await configurePlugin(page,'deepseek');
  expect(await page.locator('#plugin-config-dialog').evaluate(node=>node.closest('[role="tabpanel"]')===null)).toBe(true);
  await closePlugin(page);await globalSection(page,'plugins');
  await expect(page.locator('#plugin-settings-list [data-plugin-configure="cloudflare_quick_tunnel"]')).toBeEnabled();
  await expect(page.locator('#settings-plugins #plugin-default')).toHaveCount(0);
  await globalSection(page,'templates');
  await expect(page.locator('#settings-templates [onclick="openTemplateEditor()"]')).toBeVisible();
  const context=await browser.newContext();
  try{
    const member=await context.newPage();await member.goto(origin+'/__fixture_login?user=2');await member.goto(origin+'/');
    await expect(member.locator('[data-global-settings-tab="translation"],#settings-translation')).toHaveCount(0);
    await expect(member.locator('#global-settings-section option[value="translation"]')).toHaveCount(0);
    await expect(member.locator('.v3-nav [data-v3-tab="settings"]')).toHaveCount(1);
    await openGlobalSettings(member);await globalSection(member,'spellcheck');
    await expect(member.locator('#spelling-enabled')).toBeEnabled();
    expect((await member.request.get(origin+'/api/v1/settings/global')).status()).toBe(403);
  }finally{await context.close();}
});
test('format wizard keeps mapping drafts through the steps and renders a safe save preview',async({page},info)=>{
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
  await page.goto(origin+'/__fixture_login');await selectTheme(page,'neko');await page.goto(origin+'/');
  await openGlobalSettings(page);await globalSection(page,'templates');
  await page.locator('#settings-templates [onclick="openTemplateEditor()"] ').click();
  await expect(page.locator('#step-indicator-2')).toBeDisabled();await expect(page.locator('#step-indicator-3')).toBeDisabled();
  await page.locator('#sample-file-input').setInputFiles({name:'settings-sample.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify([{id:'42',text:'<literal> sample & source',translated:'Safe target',speaker:'<Neko>'}]))});
  await expect(page.locator('#editor-step-2')).toBeVisible();
  await page.locator('#recipe-json-id-mode').selectOption('field');await page.locator('#recipe-id_field').fill("/id");await page.locator('#recipe-text_field').fill("/text");await page.locator('#recipe-speaker_field').fill("/speaker");
  await page.locator('#step-indicator-1').click();await expect(page.locator('#editor-step-1')).toBeVisible();
  await page.locator('#step-indicator-2').click();await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await expect(page.locator('#preview-dialog')).toHaveText('<literal> sample & source');
  await page.locator('#step-indicator-3').click();await expect(page.locator('#editor-step-3')).toBeVisible();
  await expect(page.locator('#recipe-summary-source')).toHaveText('<literal> sample & source');await expect(page.locator('#recipe-summary-source literal')).toHaveCount(0);
  await expect(page.locator('#recipe-extension')).toHaveValue('.json');await expect(page.locator('#recipe-extension')).toHaveAttribute('readonly','');
  for(const width of [1440,390,320])for(const theme of ['light','dark']){
    await page.setViewportSize({width,height:1000});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    expect(await page.locator('#template-editor-modal .sn-settings-dialog').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('format-save-'+theme+'-'+width+'.png'),fullPage:true,animations:'disabled'});
  }
});
test('plugin configuration preserves unsaved fields through Escape, other plugin, and section changes',async({page})=>{
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
  await page.goto(origin+'/__fixture_login');await selectTheme(page,'neko');await page.goto(origin+'/');
  await openGlobalSettings(page);await translationSection(page,'providers');
  await configurePlugin(page,'deepseek');await page.locator('#plugin-deepseek-model').fill('Unsent <literal> settings');
  await page.keyboard.press('Escape');await expect(page.locator('#plugin-config-dialog')).toBeHidden();
  await expect(page.locator('#settings-modal')).toBeVisible();
  await configurePlugin(page,'gemini');await closePlugin(page);await globalSection(page,'general');await translationSection(page,'providers');
  await configurePlugin(page,'deepseek');await expect(page.locator('#plugin-deepseek-model')).toHaveValue('Unsent <literal> settings');
});
