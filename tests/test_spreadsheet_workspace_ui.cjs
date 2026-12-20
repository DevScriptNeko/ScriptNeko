'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
const root=path.resolve(__dirname,'..');
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
const generated=spawnSync(python,['-c',"import sys; sys.path[:0]=['src','tests']; import json,base64; from test_spreadsheet_recipes import workbook; print(json.dumps({kind:base64.b64encode(workbook(kind)).decode('ascii') for kind in ('xlsx','xls','csv','ods')} | {'paging_csv':base64.b64encode(workbook('csv',rows=[['row-'+str(index),'Paged line '+str(index),'Alice','F',''] for index in range(1,24)])).decode('ascii')}))"],{cwd:root,encoding:'utf8'});
if(generated.status!==0)throw new Error('Synthetic spreadsheet generation failed: '+generated.stderr);
const samples=JSON.parse(generated.stdout);
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN || 'http://127.0.0.1:20324';

async function start(page) {
  await page.setViewportSize({width:1366,height:768});
  await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
  await page.goto(origin+'/__fixture_login');await selectTheme(page,'neko');await page.goto(origin+'/');
  await page.evaluate(()=>openTemplateEditor());await expect(page.locator('#editor-project-list')).toBeEnabled();
}
async function pane(page,name) {
  if(await page.locator('#recipe-pane-tabs').isVisible())await page.locator('#recipe-pane-tab-'+name).click();
  await expect(page.locator('#recipe-'+name+'-pane')).toBeVisible();
}
async function upload(page,kind,content=samples[kind]) {
  await page.locator('#sample-file-input').setInputFiles({name:'dialogue.'+kind,mimeType:'application/octet-stream',buffer:Buffer.from(content,'base64')});
  await expect(page.locator('#editor-step-2')).toBeVisible();await pane(page,'source');
  if(kind!=='csv')await page.locator('#recipe-sheet-options summary').click();
  await page.locator('#recipe-has_header').check();
  if(kind!=='csv') {
    await expect(page.locator('#recipe-header_row')).toHaveValue('1');await expect(page.locator('#recipe-start_row')).toHaveValue('2');
    await page.locator('#recipe-sheet-options summary').click();
  }
  await expect(page.locator('#recipe-source-grid thead')).toContainText('Source');
}
async function map(page) {
  await pane(page,'fields');
  for(const [field,value]of [['id_column','0'],['text_column','1'],['speaker_column','2'],['gender_column','3']])await page.locator('#recipe-'+field).selectOption(value);
  const writing=page.locator('#recipe-group-writing');
  if(await writing.getAttribute('open')===null)await writing.locator('summary').click();
  await page.locator('#recipe-target_column').fill('4');await page.locator('#recipe-target_column').blur();
  await writing.locator('summary').click();
  await page.locator('#template-recipe-form').evaluate(node=>node.scrollTop=0);
  await pane(page,'preview');await expect(page.locator('#recipe-preview-rows tr')).toHaveCount(5);
  await expect(page.locator('#recipe-preview-rows tr').first()).toContainText('Hello <friend> & welcome');
}
async function fits(page) {
  const height=await page.evaluate(()=>innerHeight);
  const footer=await page.locator('#editor-footer').boundingBox();
  expect(footer.y+footer.height).toBeLessThanOrEqual(height+1);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  for(const selector of ['#template-editor-modal .sn-settings-dialog','#recipe-source-pane','#recipe-fields-pane','#recipe-preview-pane']) {
    const element=page.locator(selector);if(!await element.isVisible())continue;
    expect(await element.evaluate(node=>node.scrollWidth<=node.clientWidth+1),selector+' horizontal overflow').toBe(true);
  }
}
async function desktopDensity(page) {
  await expect(page.locator('#recipe-pane-tabs')).toBeHidden();
  await expect(page.locator('#recipe-group-writing')).not.toHaveAttribute('open','');
  const form=page.locator('#template-recipe-form'),formBounds=await form.boundingBox();
  expect(await form.evaluate(node=>node.scrollTop),'mapping scrolled').toBe(0);
  for(const field of ['id_column','text_column','speaker_column','gender_column']) {
    const input=page.locator('#recipe-'+field);await expect(input).toBeVisible();
    const bounds=await input.boundingBox();
    expect(bounds.y,field+' top').toBeGreaterThanOrEqual(formBounds.y-1);
    expect(bounds.y+bounds.height,field+' bottom').toBeLessThanOrEqual(formBounds.y+formBounds.height+1);
    expect(bounds.x,field+' left').toBeGreaterThanOrEqual(formBounds.x-1);
    expect(bounds.x+bounds.width,field+' right').toBeLessThanOrEqual(formBounds.x+formBounds.width+1);
  }
  const table=page.locator('.sn-format-preview-table-wrap'),tableBounds=await table.boundingBox();
  const headerBounds=await page.locator('#recipe-preview-table thead').boundingBox();
  expect(await table.evaluate(node=>node.scrollTop),'dialogue preview scrolled').toBe(0);
  const rows=page.locator('#recipe-preview-rows tr');await expect(rows).toHaveCount(5);
  for(let index=0;index<5;index++) {
    const bounds=await rows.nth(index).boundingBox();
    expect(bounds.y,'preview row '+(index+1)+' top').toBeGreaterThanOrEqual(Math.max(tableBounds.y,headerBounds.y+headerBounds.height)-1);
    expect(bounds.y+bounds.height,'preview row '+(index+1)+' bottom').toBeLessThanOrEqual(tableBounds.y+tableBounds.height+1);
  }
}

for(const kind of ['xlsx','xls','csv','ods'])test(kind+' workbook grid maps columns and saves a reusable format on laptop and mobile',async({page},info)=>{
  await start(page);await upload(page,kind);await map(page);
  await pane(page,'source');await expect(page.locator('#recipe-source-grid')).toContainText('Hello <friend> & welcome');
  await expect(page.locator('#recipe-source-grid friend')).toHaveCount(0);
  if(kind!=='csv') {
    await expect(page.locator('[data-recipe-sheet="Dialogues"]')).toHaveAttribute('aria-pressed','true');
    await page.locator('[data-recipe-sheet="Reference"]').click();
    await expect(page.locator('[data-recipe-sheet="Reference"]')).toHaveAttribute('aria-pressed','true');
    await page.locator('[data-recipe-sheet="Dialogues"]').click();
    await expect(page.locator('[data-recipe-sheet="Dialogues"]')).toHaveAttribute('aria-pressed','true');
  }
  await pane(page,'fields');
  await page.locator('[data-target-input="recipe-text_column"] .btn-pick').click();
  await expect(page.locator('#recipe-source-pane')).toBeVisible();
  await page.locator('#recipe-source-grid [data-recipe-column="1"]').click();
  await expect(page.locator('#recipe-text_column')).toHaveValue('1');
  await pane(page,'preview');
  await page.locator('#recipe-preview-rows [data-recipe-preview-index="1"]').click();
  const details=page.locator('#recipe-preview-pane .sn-format-preview-details');
  if(await details.getAttribute('open')===null)await details.locator('summary').click();
  await expect(page.locator('#preview-dialog')).toHaveText('Second source');
  await expect(page.locator('#preview-target')).toHaveText('Existing translation');
  await details.locator('summary').click();
  for(const viewport of [{width:1366,height:768},{width:1280,height:720},{width:390,height:844},{width:320,height:720}])for(const theme of ['light','dark']) {
    await page.setViewportSize(viewport);await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
    await pane(page,'source');await fits(page);
    if(viewport.width>760)await desktopDensity(page);
    await expect(page.locator('#recipe-source-grid')).toContainText('Hello <friend> & welcome');
    await page.screenshot({path:info.outputPath('spreadsheet-'+kind+'-'+theme+'-'+viewport.width+'x'+viewport.height+'.png')});
    await pane(page,'fields');await fits(page);await expect(page.locator('#recipe-text_column')).toHaveValue('1');
    await pane(page,'preview');await fits(page);await expect(page.locator('#recipe-preview-rows tr')).toHaveCount(5);
  }
  await page.locator('#recipe-review').click();await page.locator('#recipe-name').fill('Spreadsheet workspace '+kind);
  page.on('dialog',dialog=>dialog.accept());await page.locator('#recipe-save').click();
  await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
  const saved=await(await page.request.get(origin+'/api/v1/recipes/item?name='+encodeURIComponent('Spreadsheet workspace '+kind))).json();
  expect(saved.template).toMatchObject({template_type:kind,file_extension:'.'+kind,config:{id_column:0,text_column:1,speaker_column:2,gender_column:3,target_column:4,has_header:true}});
  expect(saved.template.sample_content).toBe(kind==='csv'?Buffer.from(samples[kind],'base64').toString('utf8'):samples[kind]);
  if(kind!=='csv')expect(saved.template.config).toMatchObject({sheet_name:'Dialogues',start_row:2,header_row:1});
  await page.evaluate(name=>editTemplate(name),'Spreadsheet workspace '+kind);
  await expect(page.locator('#editor-step-2')).toBeVisible();await pane(page,'preview');
  await expect(page.locator('#recipe-preview-rows tr')).toHaveCount(5);
});

test('source grid pages physical rows independently of the five-line dialogue preview',async({page})=>{
  await start(page);await upload(page,'csv',samples.paging_csv);
  await expect(page.locator('#recipe-source-grid tbody tr')).toHaveCount(10);
  await expect(page.locator('#recipe-source-grid tbody tr').first()).toContainText('Paged line 1');
  await expect(page.locator('#recipe-source-next')).toBeEnabled();await page.locator('#recipe-source-next').click();
  await expect(page.locator('#recipe-source-grid tbody tr').first()).toContainText('Paged line 11');
  await expect(page.locator('#recipe-source-grid tbody tr').first()).toContainText('12');
  await page.locator('#recipe-source-next').click();
  await expect(page.locator('#recipe-source-grid tbody tr')).toHaveCount(3);
  await expect(page.locator('#recipe-source-grid tbody tr').first()).toContainText('Paged line 21');
  await expect(page.locator('#recipe-source-next')).toBeDisabled();
  await page.locator('#recipe-source-prev').click();await page.locator('#recipe-source-prev').click();
  await expect(page.locator('#recipe-source-grid tbody tr').first()).toContainText('Paged line 1');
  await pane(page,'fields');await page.locator('#recipe-id_column').selectOption('0');await page.locator('#recipe-text_column').selectOption('1');
  await pane(page,'preview');await expect(page.locator('#recipe-preview-rows tr')).toHaveCount(5);
  await expect(page.locator('#recipe-preview-rows tr').first()).toContainText('Paged line 1');
});
