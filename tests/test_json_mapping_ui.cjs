'use strict';
const {test,expect}=require('./editor_ui_public.cjs');
const {selectTheme}=require('./appearance_helpers.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
async function start(page,data,width=1366) {
    await page.setViewportSize({width,height:768});
    await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
    await page.goto(origin+'/__fixture_login');await selectTheme(page,'neko');await page.goto(origin+'/');
    await page.evaluate(()=>openTemplateEditor());
    await page.locator('#sample-file-input').setInputFiles({name:'unusual.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))});
    await expect(page.locator('#editor-step-2')).toBeVisible();
}
async function pane(page,name) {
    if(await page.locator('#recipe-pane-tabs').isVisible())await page.locator('#recipe-pane-tab-'+name).click();
}
async function advanced(page) {
    await pane(page,'fields');const box=page.locator('#recipe-group-advanced');
    if(await box.getAttribute('open')===null)await box.locator('summary').click();
}
async function records(page,tokens) {
    await advanced(page);await page.locator('#recipe-records').fill(JSON.stringify(tokens));await page.locator('#recipe-records').blur();
}
async function save(page,name) {
    await page.locator('#recipe-review').click();await expect(page.locator('#editor-step-3')).toBeVisible();
    await page.locator('#recipe-name').fill(name);page.on('dialog',dialog=>dialog.accept());
    await page.locator('#recipe-save').click();await expect(page.locator('#template-editor-modal')).not.toHaveClass(/active/);
    const result=await (await page.request.get(origin+'/api/v1/recipes/item?name='+encodeURIComponent(name))).json();
    expect(result.success).toBe(true);return result.template;
}
async function fits(page) {
    for(const selector of ['#template-editor-modal .sn-settings-dialog','#recipe-source-pane','#recipe-fields-pane','#template-recipe-form','#recipe-preview-table','#editor-footer']){
        const element=page.locator(selector);if(await element.isVisible())expect(await element.evaluate(node=>node.scrollWidth<=node.clientWidth+1),selector).toBe(true);
    }
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
}

test('nested literal keys are pickable and scoped character lookup retains gender through save',async({page},info)=>{
    await start(page,{cast:{a:{name:'Alice',gender:'girl'}},scenes:[{speaker:'Narrator',lines:[{id:'one','text.with/dot~':{value:'Hello <literal>'},speaker_id:'a',kind:'dialogue'}]}]});
    expect(await page.evaluate(()=>readJsonConfig().mapping.records)).toEqual(['scenes',{each:true},'lines',{each:true}]);
    await records(page,['scenes',{each:true},'lines',{each:true}]);await pane(page,'fields');
    await page.locator('#recipe-json-id-mode').selectOption('field');await page.locator('#recipe-id_field').fill('/id');
    await page.locator('[data-target-input="recipe-text_field"] .btn-pick').click();await pane(page,'source');
    await page.locator('#file-structure-tree .tree-node').filter({has:page.locator('.node-key',{hasText:/^value$/})}).click();
    await pane(page,'fields');await expect(page.locator('#recipe-text_field')).toHaveValue('/text.with~1dot~0/value');
    await advanced(page);
    await page.locator('#recipe-json-characters').fill(JSON.stringify({records:['cast',{each:true}],id:{mode:'key'},link:{pointer:'/speaker_id'},name:{pointer:'/name'},gender:{pointer:'/gender'}}));
    await page.locator('#recipe-json-gender-map').fill('{"girl":"F"}');
    await page.locator('#recipe-json-filters').fill('[{"value":{"pointer":"/kind"},"equals":"dialogue"}]');
    await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Hello <literal>');
    await expect(page.locator('#preview-speaker')).toHaveText('Alice');await expect(page.locator('#preview-gender')).toHaveText('Female');
    await expect(page.locator('#file-structure-tree literal')).toHaveCount(0);
    for(const width of [1366,390,320])for(const theme of ['light','dark']) {
        await page.setViewportSize({width,height:width<500?844:768});await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        await pane(page,'source');await fits(page);
        await pane(page,'fields');await fits(page);await pane(page,'preview');
        await fits(page);await page.screenshot({path:info.outputPath('json-mapping-'+width+'-'+theme+'.png'),animations:'disabled'});
    }
    const recipe=await save(page,'Nested mapping UI');
    expect(recipe.config.mapping).toMatchObject({records:['scenes',{each:true},'lines',{each:true}],id:{mode:'field',value:{pointer:'/id'}},sources:[{pointer:'/text.with~1dot~0/value'}],characters:{id:{mode:'key'}},filters:[{equals:'dialogue'}]});
    await page.evaluate(name=>editTemplate(name),recipe.name);await pane(page,'preview');
    await expect(page.locator('#preview-gender')).toHaveText('Female');await expect(page.locator('#preview-dialog')).toHaveText('Hello <literal>');
});

for(const scenario of [
    {name:'primitive',data:'Hello root',records:[],pointer:'',source:'Hello root',location:''},
    {name:'string dictionary',data:{'a/b~c':'Hello map',second:'Goodbye'},records:[{each:true}],pointer:'',source:'Hello map',location:'/a~1b~0c'},
    {name:'string array',data:['Hello array','Goodbye'],records:[{each:true}],pointer:'',source:'Hello array',location:'/0'},
    {name:'tuples',data:[[1,'Alice','Hello tuple','F'],[2,'Bob','Goodbye','M']],records:[{each:true}],pointer:'/2',source:'Hello tuple',location:'/0/2'},
])test('canonical JSON '+scenario.name+' can be mapped and saved',async({page})=>{
    await start(page,scenario.data,390);await records(page,scenario.records);await pane(page,'fields');
    await page.locator('#recipe-text_field').fill(scenario.pointer);
    if(scenario.name==='tuples') {
        await page.locator('#recipe-speaker_field').fill('/1');await page.locator('#recipe-gender_field').fill('/3');
    }
    await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText(scenario.source);
    await expect(page.locator('#preview-target-field')).toHaveText(scenario.location||'Record value');
    if(scenario.name==='tuples')await expect(page.locator('#preview-gender')).toHaveText('Female');
    const recipe=await save(page,'UI '+scenario.name);
    expect(recipe.config.mapping).toEqual(expect.objectContaining({records:scenario.records,id:{mode:'path'},sources:[{pointer:scenario.pointer}]}));
    expect(recipe.config.mapping).not.toHaveProperty('targets');
});

test('ancestor source and explicit primitive target survive review without hidden duplicate configuration',async({page})=>{
    await start(page,{scenes:[{caption:'Parent text',speaker:'Alice',lines:['Translation slot']}]},390);
    await records(page,['scenes',{each:true},'lines',{each:true}]);await pane(page,'fields');
    await page.locator('#recipe-text_field').fill('{"scope":"ancestor","levels":2,"pointer":"/caption"}');
    await page.locator('#recipe-speaker_field').fill('{"scope":"ancestor","levels":2,"pointer":"/speaker"}');
    const writing=page.locator('#recipe-group-writing');await writing.locator('summary').click();
    await writing.locator('.fallback-add-btn').click();
    await expect(page.locator('#recipe-target_text_fields input')).toHaveValue('');
    await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Parent text');
    await expect(page.locator('#preview-speaker')).toHaveText('Alice');await expect(page.locator('#preview-target')).toHaveText('Translation slot');
    await expect(page.locator('#preview-target-field')).toHaveText('/scenes/0/lines/0');
    const recipe=await save(page,'UI ancestor reference');expect(recipe.config.mapping.targets).toEqual(['']);
    expect(recipe.config.mapping.sources).toEqual([{scope:'ancestor',levels:2,pointer:'/caption'}]);
    expect(Object.keys(recipe.config).sort()).toEqual(['encoding','mapping']);
});

test('explicit overwrite mode retains its write field without treating the original as an existing translation',async({page})=>{
    await start(page,[{id:'one',text:'Original dialogue'}],390);
    const recipe={schema_version:2,name:'Migrated overwrite mapping',template_type:'json',file_extension:'.json',
        config:{mapping:{records:[{each:true}],id:{mode:'field',value:{pointer:'/id'}},sources:[{pointer:'/text'}],targets:['/text'],target_mode:'overwrite'}},
        sample_content:'[{"id":"one","text":"Original dialogue"}]'};
    const seeded=await page.evaluate(recipe=>scriptNekoApi.request('/api/v1/recipes',{json:{operation_id:scriptNekoApi.operationId(),revision:null,recipe}}),recipe);
    expect(seeded.success).toBe(true);await page.evaluate(name=>editTemplate(name),recipe.name);
    await pane(page,'fields');const writing=page.locator('#recipe-group-writing');
    if(await writing.getAttribute('open')===null)await writing.locator('summary').click();
    await expect(page.locator('#recipe-json-target-mode')).toHaveValue('overwrite');
    await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Original dialogue');
    await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state','missing');
    await expect(page.locator('#preview-target-field')).toHaveText('/0/text');
    const saved=await save(page,recipe.name);expect(saved.config.mapping.target_mode).toBe('overwrite');
    await page.evaluate(name=>editTemplate(name),recipe.name);await pane(page,'preview');
    await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state','missing');
});

test('newline property names survive tree picking and loading explicit destination pointers',async({page})=>{
    await start(page,[{id:'one','text\nkey':'Original newline key','target\nkey':''}],390);
    await records(page,[{each:true}]);
    await pane(page,'fields');await page.locator('#recipe-json-id-mode').selectOption('field');await page.locator('#recipe-id_field').fill('/id');
    await page.locator('[data-target-input="recipe-text_field"] .btn-pick').click();await pane(page,'source');
    await page.locator('#file-structure-tree .tree-node').filter({has:page.locator('.node-key',{hasText:/^text\s+key$/})}).click();
    await pane(page,'fields');expect(JSON.parse(await page.locator('#recipe-text_field').inputValue())).toEqual({pointer:'/text\nkey'});
    const writing=page.locator('#recipe-group-writing');await writing.locator('summary').click();await writing.locator('.fallback-add-btn').click();
    await page.locator('#recipe-target_text_fields .btn-pick').click();await pane(page,'source');
    await page.locator('#file-structure-tree .tree-node').filter({has:page.locator('.node-key',{hasText:/^target\s+key$/})}).click();
    await pane(page,'fields');expect(JSON.parse(await page.locator('#recipe-target_text_fields input').inputValue())).toBe('/target\nkey');
    await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Original newline key');await expect(page.locator('#preview-target')).toHaveAttribute('data-target-state','empty');
    const recipe=await save(page,'UI newline property');expect(recipe.config.mapping.sources).toEqual([{pointer:'/text\nkey'}]);expect(recipe.config.mapping.targets).toEqual(['/target\nkey']);
    await page.evaluate(name=>editTemplate(name),recipe.name);await pane(page,'preview');await expect(page.locator('#preview-dialog')).toHaveText('Original newline key');
});

test('first translation guide: save a format in Settings and export the three edited lines',async({page})=>{
    const fs=require('node:fs'),path=require('node:path'),{execFileSync}=require('node:child_process');
    const root=path.resolve(__dirname,'..');
    const sample=path.join(root,'docs/en/examples/moon-archive.json');
    const original=JSON.parse(fs.readFileSync(sample,'utf8'));
    const translations=['Did you see that light?', 'Meet me at the old lighthouse when the last star falls.', 'What if the clouds never clear?'];
    const field=selector=>page.locator(selector);
    const chooseFile=async selector=>{
        const picked=page.waitForEvent('filechooser');
        await field(selector).click();
        await (await picked).setFiles(sample);
    };
    await page.setViewportSize({width:1440,height:940});
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>{
        const url=new URL(route.request().url());
        if(url.origin!==origin)return route.abort();
        // This manual import must not scan the developer's game libraries.
        if(url.pathname==='/api/v1/local-game-library/scan')return route.fulfill({json:{success:true,items:[],diagnostics:[]}});
        return route.continue();
    });
    await page.goto(origin+'/__fixture_login');
    await selectTheme(page,'neko');
    await page.goto(origin+'/');
    await field('.v3-nav [data-v3-tab=settings]').click();
    await field('#settings-tab-templates').click();
    await field('#settings-templates').getByRole('button',{name:'Create New'}).click();
    await chooseFile('#editor-step-1 .upload-zone');
    await expect(field('#recipe-json-collection')).toHaveValue('["entries",{"each":true}]');
    await expect(field('#recipe-text_field')).toHaveValue('/text');
    await expect(field('#recipe-preview-rows tr')).toHaveCount(3);
    const previewErrors=[];
    page.on('response',response=>{
        if(response.url().endsWith('/recipes/preview') && !response.ok())previewErrors.push(response.status());
    });
    await field('#recipe-json-id-mode').selectOption('field');
    await expect(field('#recipe-preview-rows tr')).toHaveCount(0);
    await field('#recipe-id_field').fill('/id');
    await field('#recipe-speaker_field').fill('/speaker');
    await field('#recipe-validate').click();
    await expect(field('#recipe-preview-rows tr td:nth-child(2)')).toHaveText(['01','02','03']);
    await expect(field('#recipe-preview-rows tr td:nth-child(3)')).toHaveText(['Sol','Mira','Sol']);
    expect(previewErrors).toEqual([]);

    const recipe='Moon Archive JSON';
    await field('#recipe-review').click();
    await field('#recipe-name').fill(recipe);
    page.once('dialog',dialog=>dialog.accept());
    await field('#recipe-save').click();
    // The Settings page must update without closing it or opening it again.
    await expect(field('#templates-management-list .template-assoc-item').getByText(recipe,{exact:true})).toBeVisible();
    await field('#settings-modal [data-v3-tab=projects]').click();
    await page.getByRole('button',{name:'New project',exact:true}).first().click();
    await field('#np-name').fill('Moon Archive');
    for(const [which,language,tag] of [['source','French','fr'],['target','English','en']]){
        const picker=field('[data-language-for="np-'+which+'-locale"]');
        await picker.getByRole('combobox').fill(language);
        await picker.locator('[data-language-tag="'+tag+'"]').click();
    }
    await expect(field('#np-mode-manual')).toBeChecked();
    const next=()=>field('#np-btn-next').click();
    await next();
    await field('#np-source-manual').click();
    await chooseFile('#np-input-pick-files');
    await expect(field('#np-count-dialogue')).toHaveText('1');
    await next();
    await field('#np-template input[value="'+recipe+'"]').check();
    await next();
    await expect(field('#np-glossary-add')).toBeVisible();
    await next();
    await expect(field('#np-access-private')).toBeChecked();
    await field('#np-btn-finish').click();
    await field('#np-result-open').click();

    const target=field('#tgt-ta');
    for(const [i,text] of translations.entries()){
        if(i)await field('#btn-next').click();
        await expect(target).toHaveValue('');
        await target.fill(text);
        await expect(field('#save-indicator')).toContainText('Saved!');
    }
    await page.reload();
    for(let i=2;i>=0;i--){
        if(i<2)await field('#btn-prev').click();
        await expect(target).toHaveValue(translations[i]);
    }
    await field('#download-files-btn').click();
    const download=page.waitForEvent('download');
    await field('[data-editor-export-kind=edited]').click();
    const python=process.env.SCRIPTNEKO_TEST_PYTHON || path.join(root,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
    const check='import sys,zipfile\nwith zipfile.ZipFile(sys.argv[1]) as z:\n assert z.namelist()==["moon-archive.json"]\n sys.stdout.buffer.write(z.read("moon-archive.json"))';
    const result=JSON.parse(execFileSync(python,['-c',check,await (await download).path()],{encoding:'utf8'}));
    expect(result).toEqual({...original,entries:original.entries.map((row,i)=>({...row,text:translations[i]}))});
});
