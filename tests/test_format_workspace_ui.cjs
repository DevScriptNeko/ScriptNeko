'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20324';
async function start(page,width=1440,language='en') {
  await page.setViewportSize({width,height:1000});
  await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  // Format authoring lives on the dashboard. Avoid loading the unrelated
  // project editor and reloading the same theme on every visit.
  expect((await page.request.get(origin+'/__fixture_login',{maxRedirects:0})).status()).toBe(302);
  await page.goto(origin+'/');
  const appearance=await page.evaluate(()=>scriptNekoApi.request('/api/v1/settings/appearance'));
  if(appearance.selected!=='neko'){await selectTheme(page,'neko');await page.reload();}
  await page.evaluate(()=>openTemplateEditor());
  await expect(page.locator('#editor-project-list')).toBeEnabled();
}
async function sample(page,name,content) {
  await page.locator('#sample-file-input').setInputFiles({name,mimeType:'text/plain',buffer:Buffer.from(content)});
  await expect(page.locator('#editor-step-2')).toBeVisible();
  if(name.endsWith('.json'))await page.locator('#recipe-json-id-mode').selectOption('field');
}
// An earlier edit can still return a valid result. Match the configuration
// being tested and wait for its preview to reach the UI.
async function previewAfter(page,type,content,matches,action) {
  const [response]=await Promise.all([
    page.waitForResponse(response=>{
      const request=response.request();
      if(response.url()!==origin+'/api/v1/recipes/preview'||request.method()!=='POST')return false;
      const body=request.postDataJSON();
      return body.template_type===type&&body.sample_content===content&&matches(body.config);
    }),
    action()
  ]);
  expect(response.status()).toBe(200);
  await expect(page.locator('#recipe-preview-status')).toHaveAttribute('data-state','ready');
}
async function pane(page,name) {
  if(await page.locator('#recipe-pane-tabs').isVisible())await page.locator('#recipe-pane-tab-'+name).click();
  await expect(page.locator('#recipe-'+name+'-pane')).toBeVisible();
  if(name==='preview') {
    const details=page.locator('#recipe-preview-pane .sn-format-preview-details');
    if(await details.getAttribute('open')===null)await details.locator('summary').click();
  }
}
async function advanced(page) {
  await pane(page,'fields');
  const details=page.locator('#recipe-group-advanced');
  if(await details.getAttribute('open')===null)await details.locator('summary').click();
}
async function writing(page) {
  await pane(page,'fields');
  const group=page.locator('#recipe-group-writing');
  if(await group.evaluate(el=>el.tagName==='DETAILS')) {
    if(await group.getAttribute('open')===null)await group.locator('summary').click();
    await expect(group).toHaveJSProperty('open',true);
  }
  await expect(group.locator('.sn-format-group-fields')).toBeVisible();
}
async function fits(page) {
  // Independent geometry belongs to one layout snapshot. Repeated protocol
  // round trips can exhaust the case budget without testing another state.
  const layout=await page.evaluate(()=>{
    const selectors=['#template-editor-modal .sn-settings-dialog','#editor-footer','#recipe-pane-tabs','#recipe-fields-pane','#recipe-source-pane','#recipe-preview-pane'];
    const nodes=selectors.map(selector=>{
      const node=document.querySelector(selector),bounds=node?.getBoundingClientRect();
      const visible=!!bounds&&bounds.width>0&&bounds.height>0&&getComputedStyle(node).visibility!=='hidden';
      return {selector,visible,scrollWidth:node?.scrollWidth,clientWidth:node?.clientWidth,bounds:bounds?.toJSON()};
    });
    return {nodes,footer:document.getElementById('editor-footer').getBoundingClientRect().toJSON(),
      viewportHeight:innerHeight,viewportWidth:innerWidth,documentWidth:document.documentElement.scrollWidth};
  });
  for(const node of layout.nodes)if(node.visible)expect(node.scrollWidth<=node.clientWidth+1,node.selector+' overflows').toBe(true);
  expect(layout.footer.y+layout.footer.height).toBeLessThanOrEqual(layout.viewportHeight+1);
  expect(layout.documentWidth<=layout.viewportWidth+1).toBe(true);
  return Object.fromEntries(layout.nodes.map(node=>[node.selector,node.bounds]));
}
async function seed(page,recipe) {
  const result=await page.evaluate(recipe=>scriptNekoApi.request('/api/v1/recipes',{json:{operation_id:scriptNekoApi.operationId(),revision:null,recipe}}),recipe);
  expect(result.success).toBe(true);return result;
}
async function saved(page,name) {return (await (await page.request.get(origin+'/api/v1/recipes/item?name='+encodeURIComponent(name))).json()).template;}

for(const language of ['en','pl'])test('format workspace reveals mapping and preview on desktop and routes mobile picking ('+language+')',async({page},info)=>{
  // Seven viewports in two themes require 14 layout checks and screenshots.
  // WebKit can take up to 10 seconds per capture on a busy machine.
  test.setTimeout(180000);
  await start(page,1440,language);
  const content=JSON.stringify([{id:'42',text:'<literal> Original & source',speaker:'Alice',target:''},{id:'43',text:'A second line',speaker:'Bob',target:'Existing translation'}]);
  await sample(page,'dialogue.json',content);
  await pane(page,'preview');
  const modal=await page.locator('#template-editor-modal .sn-settings-dialog').boundingBox();
  expect(modal.width).toBeGreaterThan(1300);expect(modal.height).toBeGreaterThan(850);
  for(const name of ['source','fields','preview'])await expect(page.locator('#recipe-'+name+'-pane')).toBeVisible();
  await expect(page.locator('#recipe-pane-tabs')).toBeHidden();
  await page.locator('#recipe-id_field').fill("/id");await page.locator('#recipe-text_field').fill("/text");await page.locator('#recipe-speaker_field').fill("/speaker");
  await writing(page);await page.locator('#recipe-group-writing .fallback-add-btn').click();await page.locator('#recipe-target_text_fields input').fill("/target");
  await expect(page.locator('#preview-dialog')).toHaveText('<literal> Original & source');
  await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state','empty');
  const previewRows=page.locator('#recipe-preview-rows tr');
  await expect(previewRows).toHaveCount(2);
  await expect(previewRows.nth(0)).toContainText('<literal> Original & source');await expect(previewRows.nth(0)).toContainText('Alice');
  await expect(previewRows.nth(1)).toContainText('A second line');
  await expect(page.locator('#recipe-preview-rows literal')).toHaveCount(0);
  await page.locator('#recipe-preview-rows [data-recipe-preview-index="1"]').click();await expect(page.locator('#preview-dialog')).toHaveText('A second line');await expect(page.locator('#preview-target')).toHaveText('Existing translation');
  await page.locator('#recipe-preview-rows [data-recipe-preview-index="0"]').click();await expect(page.locator('#preview-dialog')).toHaveText('<literal> Original & source');
  // Validate rebuilds the JSON record set and requests a fresh preview.
  await previewAfter(page,'json',content,config=>config.mapping.id.mode==='field',
    ()=>page.locator('#recipe-validate').click());
  await expect(page.locator('#template-editor-alert')).toContainText(language==='pl'?'Mapowanie jest poprawne':'Mapping is valid');
  for(const viewport of [{width:1440,height:1000},{width:1440,height:900},{width:1366,height:768},{width:1280,height:720},{width:1024,height:1000},{width:390,height:844},{width:320,height:720}])for(const theme of ['light','dark']) {
    const {width,height}=viewport;
    await page.setViewportSize(viewport);await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    await pane(page,'fields');const bounds=await fits(page);
    if(width>760) {
      const [source,fields,preview]=['source','fields','preview'].map(name=>bounds['#recipe-'+name+'-pane']);
      expect(source.x).toBeLessThan(fields.x);expect(source.x+source.width).toBeLessThanOrEqual(fields.x+1);
      expect(Math.abs(source.y-fields.y)).toBeLessThanOrEqual(1);
      expect(Math.abs(preview.x-fields.x)).toBeLessThanOrEqual(1);expect(Math.abs(preview.width-fields.width)).toBeLessThanOrEqual(1);
      expect(preview.y).toBeGreaterThanOrEqual(fields.y+fields.height-1);
      expect(Math.abs(source.y+source.height-preview.y-preview.height)).toBeLessThanOrEqual(1);
      expect(preview.height).toBeGreaterThanOrEqual(160);
    }else {
      await expect(page.locator('#recipe-source-pane')).toBeHidden();await expect(page.locator('#recipe-preview-pane')).toBeHidden();
      await page.locator('[data-target-input="recipe-text_field"] .btn-pick').click();
      await expect(page.locator('#recipe-source-pane')).toBeVisible();await expect(page.locator('#recipe-pick-status')).toContainText(language==='pl'?'Tekst':'Text');
      const source=page.locator('#file-structure-tree .tree-node').filter({has:page.locator('.node-key',{hasText:/^text$/})});
      await source.focus();await source.press('Enter');
      await expect(page.locator('#recipe-text_field')).toBeFocused();await expect(page.locator('#recipe-source-pane')).toBeHidden();
      await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('<literal> Original & source');await fits(page);
    }
    const previewTable=page.locator('.sn-format-preview-table-wrap');
    if(await previewTable.isVisible())expect((await previewTable.boundingBox()).height).toBeGreaterThanOrEqual(120);
    await page.screenshot({path:info.outputPath('format-mapping-'+language+'-'+theme+'-'+width+'x'+height+'.png'),animations:'disabled'});
  }
  await page.locator('#recipe-back').click();await expect(page.locator('#editor-step-1')).toBeVisible();
  await page.locator('#recipe-continue-map').click();await pane(page,'fields');await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await page.locator('#recipe-review').click();await expect(page.locator('#recipe-summary-source')).toHaveText('<literal> Original & source');
  await expect(page.locator('#recipe-summary-source literal')).toHaveCount(0);await fits(page);
});

test('laptop format workspace shows four mapping fields and five complete preview rows',async({page},info)=>{
  await start(page,1366);await page.setViewportSize({width:1366,height:768});
  const lines=[
    {id:'001',text:'The morning light fills the garden.',speaker:'Alice',gender:'F'},
    {id:'002',text:'We should leave before sunset today.',speaker:'Bob',gender:'M'},
    {id:'003',text:'Follow the path beyond the old gate.',speaker:'Mira',gender:'F'},
    {id:'004',text:'I can hear the river from this room.',speaker:'Leon',gender:'M'},
    {id:'005',text:'Let us meet again beside the bridge.',speaker:'Alice',gender:'F'}
  ];
  await sample(page,'laptop-dialogue.json',JSON.stringify(lines));
  for(const field of ['id','text','speaker','gender'])await page.locator('#recipe-'+field+'_field').fill('/'+field);
  const rows=page.locator('#recipe-preview-rows tr');
  await expect(rows).toHaveCount(5);
  for(let index=0;index<lines.length;index++)await expect(rows.nth(index)).toContainText(lines[index].text);
  for(const viewport of [{width:1366,height:768},{width:1280,height:720},{width:1440,height:900}])for(const theme of ['light','dark']) {
    await page.setViewportSize(viewport);await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    const layout=await page.evaluate(()=>{
      const rect=selector=>document.querySelector(selector).getBoundingClientRect().toJSON();
      const visible=selector=>{const node=document.querySelector(selector),box=node.getBoundingClientRect();return box.width>0&&box.height>0&&getComputedStyle(node).visibility!=='hidden';};
      const inputFields=['id','text','speaker','gender'].map(field=>({field,bounds:rect('#recipe-'+field+'_field'),visible:visible('#recipe-'+field+'_field')}));
      const overflow=['#template-recipe-form','.sn-format-preview-table-wrap','#recipe-preview-table'].map(selector=>{
        const node=document.querySelector(selector);return {selector,scrollWidth:node.scrollWidth,clientWidth:node.clientWidth};
      });
      return {alert:document.getElementById('template-editor-alert').textContent,
        previewDetailsOpen:document.querySelector('.sn-format-preview-details').open,
        writingOpen:document.getElementById('recipe-group-writing').open,tabsVisible:visible('#recipe-pane-tabs'),
        form:rect('#template-recipe-form'),formScroll:document.getElementById('template-recipe-form').scrollTop,inputFields,
        source:rect('#recipe-source-pane'),fields:rect('#recipe-fields-pane'),preview:rect('#recipe-preview-pane'),
        table:rect('.sn-format-preview-table-wrap'),tableScroll:document.querySelector('.sn-format-preview-table-wrap').scrollTop,
        header:rect('#recipe-preview-table thead'),rows:[...document.querySelectorAll('#recipe-preview-rows tr')].map(node=>node.getBoundingClientRect().toJSON()),
        overflow,modal:rect('#template-editor-modal .sn-settings-dialog'),footer:rect('#editor-footer'),
        footerVisible:visible('#editor-footer'),dynamicHeight:window.visualViewport?.height??innerHeight};
    });
    await info.attach('format-density-'+theme+'-'+viewport.width+'x'+viewport.height+'.json',{body:JSON.stringify(layout,null,2),contentType:'application/json'});
    expect(layout.alert).toBe('');expect(layout.previewDetailsOpen).toBe(false);expect(layout.writingOpen).toBe(false);expect(layout.tabsVisible).toBe(false);
    const formBounds=layout.form;
    expect(layout.formScroll).toBe(0);
    for(const {field,bounds,visible} of layout.inputFields) {
      expect(visible,field+' visible').toBe(true);
      expect(bounds.y,field+' top').toBeGreaterThanOrEqual(formBounds.y-1);
      expect(bounds.y+bounds.height,field+' bottom').toBeLessThanOrEqual(formBounds.y+formBounds.height+1);
      expect(bounds.x,field+' left').toBeGreaterThanOrEqual(formBounds.x-1);
      expect(bounds.x+bounds.width,field+' right').toBeLessThanOrEqual(formBounds.x+formBounds.width+1);
    }
    const {source,fields,preview}=layout;
    expect(source.x+source.width).toBeLessThanOrEqual(fields.x+1);
    expect(Math.abs(source.y-fields.y)).toBeLessThanOrEqual(1);
    expect(Math.abs(preview.x-fields.x)).toBeLessThanOrEqual(1);expect(Math.abs(preview.width-fields.width)).toBeLessThanOrEqual(1);
    expect(preview.y).toBeGreaterThanOrEqual(fields.y+fields.height-1);
    expect(Math.abs(source.y+source.height-preview.y-preview.height)).toBeLessThanOrEqual(1);
    const tableBounds=layout.table,headerBounds=layout.header;
    expect(layout.tableScroll).toBe(0);expect(layout.rows).toHaveLength(lines.length);
    for(let index=0;index<lines.length;index++) {
      const bounds=layout.rows[index];
      expect(bounds.y,'preview row '+(index+1)+' top').toBeGreaterThanOrEqual(Math.max(tableBounds.y,headerBounds.y+headerBounds.height)-1);
      expect(bounds.y+bounds.height,'preview row '+(index+1)+' bottom').toBeLessThanOrEqual(tableBounds.y+tableBounds.height+1);
    }
    for(const node of layout.overflow)expect(node.scrollWidth<=node.clientWidth+1,node.selector+' overflows').toBe(true);
    await fits(page);expect(layout.footerVisible).toBe(true);
    const {modal,footer,dynamicHeight}=layout;
    expect(modal.y).toBeGreaterThanOrEqual(0);expect(modal.y+modal.height).toBeLessThanOrEqual(dynamicHeight+1);
    expect(footer.y).toBeGreaterThanOrEqual(modal.y);expect(footer.y+footer.height).toBeLessThanOrEqual(dynamicHeight+1);
    await page.screenshot({path:info.outputPath('format-density-five-rows-'+theme+'-'+viewport.width+'x'+viewport.height+'.png'),animations:'disabled'});
  }
});

test('JSON advanced filters, fallbacks and target order survive review and immutable save retry',async({page})=>{
  await start(page,390);
  await sample(page,'complex.json',JSON.stringify({rows:[{id:'skip',text:'Excluded'},{id:'one',text:'',fallback:'Fallback source',ready:false,target:'',legacy:''},{id:'two',text:'Second source',ready:0,target:'',legacy:'Translation'}]}));
  await page.locator('#recipe-id_field').fill("/id");await page.locator('#recipe-text_field').fill("/text");
  await advanced(page);await page.locator('#recipe-required_fields').fill("[{\"pointer\":\"/ready\"}]");
  await page.locator('#recipe-group-advanced .fallback-add-btn').click();await page.locator('#recipe-fallback_text_fields input').fill("/fallback");
  await writing(page);await page.locator('#recipe-group-writing .fallback-add-btn').click();await page.locator('#recipe-target_text_fields input').first().fill("/target");
  await page.locator('#recipe-group-writing .fallback-add-btn').click();await page.locator('#recipe-target_text_fields input').last().fill("/legacy");
  await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Fallback source');await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state','empty');
  await pane(page,'source');await page.locator('[onclick="changeSampleIndex(1)"]').click();await pane(page,'preview');
  await expect(page.locator('#preview-dialog')).toHaveText('Second source');await expect(page.locator('#preview-target')).toHaveText('Translation');
  await advanced(page);await page.locator('#recipe-required_fields').fill('{}');await page.locator('#recipe-validate').click();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();await expect(page.locator('#editor-step-2')).toBeVisible();
  await page.locator('#recipe-required_fields').fill("[{\"pointer\":\"/ready\"}]");await page.locator('#recipe-review').click();
  await page.locator('#recipe-name').fill('Workspace JSON retry');
  const commands=[];let held=false,release;
  await page.route('**/api/v1/recipes',async route=>{
    if(route.request().method()!=='POST')return route.continue();
    commands.push(route.request().postDataJSON());const response=await route.fetch();
    if(commands.length===1){held=true;await new Promise(resolve=>release=resolve);return route.fulfill({status:503,json:{error:'Response lost after commit'}});}
    return route.fulfill({response});
  });
  page.on('dialog',dialog=>dialog.accept());
  try {
    await page.locator('#recipe-save').click();await expect.poll(()=>held).toBe(true);
    await expect(page.locator('#recipe-name')).toBeDisabled();await expect(page.locator('#recipe-back')).toBeDisabled();
    release();await expect(page.locator('#recipe-save')).toBeEnabled();await expect(page.locator('#recipe-name')).toBeDisabled();
    await page.locator('#recipe-save').click();await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
    expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);
    expect((await saved(page,'Workspace JSON retry')).config).toMatchObject({mapping:{records:['rows',{each:true}],id:{mode:'field',value:{pointer:'/id'}},sources:[{pointer:'/text'},{pointer:'/fallback'}],required:[{pointer:'/ready'}],targets:['/target','/legacy']}});
  }finally{release?.();await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('XML namespace, record XPath and translation writing remain editable and persist',async({page},info)=>{
  await start(page);
  const name='Workspace XML '+info.repeatEachIndex;
  const content='<root xmlns="urn:workspace"><unit id="one"><source>Original XML</source><target></target><speaker>Alice</speaker></unit><unit id="two"><source>Second XML</source><target>Existing XML</target></unit></root>';
  await sample(page,'dialogue.xliff',content);
  await page.locator('#recipe-id_source').fill('@id');await page.locator('#recipe-source_path').fill('x:source');
  // Preview redraws can move the disclosure between pointer down and up.
  // Wait for this mapping, not a preview left over from an earlier edit.
  await previewAfter(page,'xml',content,config=>config.id_source==='@id'&&
    config.source_path==='x:source'&&config.speaker_path==='x:speaker',
    ()=>page.locator('#recipe-speaker_path').fill('x:speaker'));
  await writing(page);await page.locator('#recipe-target_path').fill('x:target');await page.locator('#recipe-write_target').check();
  await advanced(page);await page.locator('#recipe-base_unit_xpath').fill('.//x:unit');
  await previewAfter(page,'xml',content,config=>config.namespace_map?.x==='urn:workspace'&&
    config.base_unit_xpath==='.//x:unit'&&config.source_path==='x:source'&&config.target_path==='x:target'&&config.write_target,
    ()=>page.locator('#recipe-namespace_map').fill('{"x":"urn:workspace"}'));
  await expect(page.locator('#preview-dialog')).toHaveText('Original XML');
  await page.locator('#recipe-namespace_map').fill('{');await page.locator('#recipe-validate').click();await expect(page.locator('#template-editor-alert')).not.toBeEmpty();
  await page.locator('#recipe-namespace_map').fill('{"x":"urn:workspace"}');await page.locator('#recipe-review').click();
  await page.locator('#recipe-name').fill(name);page.on('dialog',dialog=>dialog.accept());await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect((await saved(page,name)).config).toMatchObject({base_unit_xpath:'.//x:unit',id_source:'@id',source_path:'x:source',speaker_path:'x:speaker',target_path:'x:target',write_target:true,namespace_map:{x:'urn:workspace'}});
  await page.evaluate(name=>editTemplate(name),name);await expect(page.locator('#preview-dialog')).toHaveText('Original XML');await advanced(page);
  await expect(page.locator('#recipe-base_unit_xpath')).toHaveValue('.//x:unit');await writing(page);await expect(page.locator('#recipe-write_target')).toBeChecked();
});

test('CSV header, delimiter, numeric columns and row identity survive responsive editing',async({page})=>{
  await start(page,390);
  await sample(page,'dialogue.csv','id;text;speaker;target\none;"Hello; friend";Alice;\ntwo;Bye;Bob;Existing');
  await page.locator('#recipe-id_column').selectOption('0');await page.locator('#recipe-text_column').selectOption('1');await page.locator('#recipe-speaker_column').selectOption('2');
  await writing(page);await page.locator('#recipe-target_column').fill('3');await advanced(page);await page.locator('#recipe-id_mode').selectOption('row');
  await pane(page,'source');await expect(page.locator('#recipe-has_header')).toBeChecked();await page.locator('#recipe-delimiter-preset').selectOption('');await page.locator('#recipe-delimiter').fill('');await page.locator('#recipe-validate').click();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();await page.locator('#recipe-delimiter').fill(';');await page.locator('#recipe-delimiter').blur();
  await pane(page,'fields');await expect(page.locator('#recipe-group-advanced')).toHaveAttribute('open','');
  await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Hello; friend');
  await pane(page,'source');await expect(page.locator('#file-structure-tree')).toContainText('Hello; friend');
  await page.locator('#recipe-review').click();await page.locator('#recipe-name').fill('Workspace CSV');page.on('dialog',dialog=>dialog.accept());await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect((await saved(page,'Workspace CSV')).config).toMatchObject({has_header:true,delimiter:';',id_column:0,text_column:1,speaker_column:2,target_column:3,id_mode:'row'});
});

for(const parser of [{name:'dialogue.sc',source:'.message 17 voice-id Alice Hello\n.jump 90\n.message 18 Bye',text:'Hello'},{name:'unity.txt',source:'Header\n [0]\n 1 string text = "Hello\\nfriend"\n [1]\n 1 string text = "Bye"',text:'Hello\nfriend'}])test('automatic '+parser.name+' parser keeps full text preview and sample paging',async({page})=>{
  await start(page,390);await sample(page,parser.name,parser.source);
  await expect(page.locator('#template-recipe-form')).toContainText('automatically');await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText(parser.text);
  await pane(page,'source');await page.locator('[onclick="changeSampleIndex(1)"]').click();await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Bye');
  await page.locator('#recipe-review').click();await expect(page.locator('#recipe-summary-source')).toHaveText('Bye');await expect(page.locator('#recipe-extension')).toHaveValue(parser.name.endsWith('.sc')?'.sc':'.txt');
});

test('plugin formats preview safely and preserve config, sample and metadata when renamed',async({page})=>{
  await start(page,390);
  const name='Workspace plugin original';
  const source=JSON.stringify({dialogues:[{key:'one',source:'Hello <literal>'},{key:'two',source:'Second plugin line'}]});
  const config={author_option:{keep:true,values:['ą',42,false]},custom_filter:'preserve'};
  await seed(page,{name,schema_version:2,template_type:'workbench:dialogue',file_extension:'.json',sample_content:source,config,custom_metadata:{owner:'Author'}});
  await page.evaluate(name=>editTemplate(name),name);
  await expect(page.locator('#recipe-plugin-config')).toBeVisible();
  await pane(page,'source');await expect(page.locator('#file-structure-tree')).toHaveText(source);await expect(page.locator('#file-structure-tree literal')).toHaveCount(0);
  await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Hello <literal>');
  await pane(page,'source');await page.locator('[onclick="changeSampleIndex(1)"]').click();await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Second plugin line');
  await pane(page,'fields');await page.locator('#recipe-plugin-config').fill('[]');await page.locator('#recipe-validate').click();
  await expect(page.locator('#template-editor-alert')).not.toBeEmpty();await expect(page.locator('#editor-step-2')).toBeVisible();
  await expect(page.locator('#recipe-preview-status')).toHaveAttribute('data-state','error');
  const changed={...config,new_option:42};
  await previewAfter(page,'workbench:dialogue',source,value=>value.new_option===changed.new_option,
    ()=>page.locator('#recipe-plugin-config').fill(JSON.stringify(changed)));
  await expect(page.locator('#template-editor-alert')).toBeEmpty();
  await page.locator('#recipe-review').click();
  await expect(page.locator('#editor-step-3')).toBeVisible();
  await expect(page.locator('#recipe-save-behavior')).toContainText('updates');await page.locator('#recipe-name').fill('Workspace plugin copy');await expect(page.locator('#recipe-save-behavior')).toContainText('separate');
  page.on('dialog',dialog=>dialog.accept());await page.locator('#recipe-save').click();await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect(await saved(page,'Workspace plugin copy')).toMatchObject({template_type:'workbench:dialogue',config:changed,sample_content:source,custom_metadata:{owner:'Author'}});
  expect((await saved(page,name)).config).toEqual(config);
});

test('existing format without a sample preserves mapping, metadata and custom encoding',async({page})=>{
  await start(page,390);
  const recipe={name:'Workspace no sample',custom_metadata:{author_option:{keep:true}},schema_version:2,template_type:'json',file_extension:'.custom',config:{
  "mapping": {
    "records": [
      {
        "each": true
      }
    ],
    "id": {
      "mode": "field",
      "value": {
        "pointer": "/id"
      }
    },
    "sources": [
      {
        "pointer": "/text"
      }
    ],
    "targets": [
      "/target"
    ]
  },
  "encoding": "cp1250",
  "gender_map": {
    "m": "M",
    "f": "F"
  }
}};
  await seed(page,recipe);await page.evaluate(name=>editTemplate(name),recipe.name);
  await expect(page.locator('#recipe-id_field')).toHaveValue("/id");await expect(page.locator('#recipe-text_field')).toHaveValue("/text");
  await expect(page.locator('#recipe-group-writing')).toHaveAttribute('open','');
  await expect(page.locator('#recipe-target_text_fields input')).toHaveValue("/target");
  await expect(page.locator('#recipe-preview-status')).toContainText('Preview unavailable');
  await expect(page.locator('[data-target-input="recipe-text_field"] .btn-pick')).toBeHidden();
  await page.locator('#recipe-review').click();await expect(page.locator('#recipe-extension')).toHaveValue('.custom');
  await page.locator('#recipe-description').fill('Updated without sample');page.on('dialog',dialog=>dialog.accept());await page.locator('#recipe-save').click();await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect(await saved(page,recipe.name)).toMatchObject({config:recipe.config,custom_metadata:recipe.custom_metadata});
});

test('BOM sample decoding retains its effective encoding in the saved format',async({page})=>{
  await start(page);
  const source=JSON.stringify([{id:'one',text:'Zażółć 日本語'}]);
  await page.locator('#sample-file-input').setInputFiles({name:'encoding.json',mimeType:'application/json',buffer:Buffer.concat([Buffer.from([255,254]),Buffer.from(source,'utf16le')])});
  await expect(page.locator('#editor-step-2')).toBeVisible();await page.locator('#recipe-json-id-mode').selectOption('field');await expect(page.locator('#recipe-sample-encoding')).toHaveText('utf-16-le');
  await page.locator('#recipe-id_field').fill("/id");await page.locator('#recipe-text_field').fill("/text");await expect(page.locator('#preview-dialog')).toHaveText('Zażółć 日本語');
  await page.locator('#recipe-review').click();await page.locator('#recipe-name').fill('Workspace encoding');page.on('dialog',dialog=>dialog.accept());await page.locator('#recipe-save').click();await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  expect((await saved(page,'Workspace encoding')).config.encoding).toBe('utf-16-le');
});
