'use strict';
const {test,expect,projectTab,projectCharactersSection}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {chooseFile}=require('./editor_ui_files.cjs');
const origin=process.env.SCRIPTNEKO_CHARACTERS_ORIGIN || 'http://127.0.0.1:20274';
const configFields=['templates','engine','source_locale','target_locale','prompt_mode','prompt','story_context','characters'];
const values=config=>Object.fromEntries(configFields.map(key=>[key,config[key]]));
const image=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNAAAAEElEQVR4nGP8zwAFTDAGAwATKQED8NgHhAAAAABJRU5ErkJggg==','base64');

async function start(page,{width=1440,user=1,project=null}={}) {
    const errors=[],external=[];page.on('pageerror',error=>errors.push(error.message));
    await page.setViewportSize({width,height:950});
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','pl'));
    await page.route('**/*',route=>{
        const url=new URL(route.request().url());
        if(url.origin!==origin){external.push(url.href);return route.abort();}
        return route.continue();
    });
    await page.goto(origin+'/__fixture_login?user='+user);
    if(!project)project=await page.evaluate(()=>scriptNekoApi.request('/__fixture_characters_case',{method:'POST',json:{}}));
    const url=origin+'/editor/'+encodeURIComponent(project.folder)+'/?project_id='+project.project_id;
    await page.goto(url);await page.evaluate(()=>scriptNekoTestDOM.ready());
    return {project,errors,external,url};
}
async function request(page,id,path,method='GET',json=null) {
    return page.evaluate(({id,path,method,json})=>scriptNekoApi.result('/api/v1/projects/'+id+path,{method,...(json===null?{}:{json})}),{id,path,method,json});
}
async function read(page,id) {
    const config=await request(page,id,'/configuration');expect(config.revision).toMatch(/^[a-f0-9]{64}$/);return config;
}
async function open(page,section='list') {
    await projectCharactersSection(page,section);await expect(page.locator('#v3-characters-workspace')).toBeVisible();
    await expect(page.locator('#v3-characters-workspace')).toHaveAccessibleName('Postacie');
    await expect(page.locator('#v3-characters-title')).toHaveClass('sr-only');
    await expect(page.locator('#v3-characters-workspace > .modal-box > .sn-settings-heading')).toHaveCount(0);
    await expect(page.locator('#v3-characters-reload')).toBeEnabled();
}
async function add(page,name='Alice') {
    await open(page);await expect(page.locator('#v3-config-character-add')).toBeEnabled();
    await page.locator('#v3-config-character-add').click();const row=page.locator('#v3-config-characters .v3-character-row').last();
    await row.locator('[data-character="name"]').fill(name);await row.locator('[data-character="gender"]').selectOption('F');
    await row.locator('[data-character="desc"]').fill('Literal <voice> & calm');
    await row.locator('[data-character="aliases"]').fill('ALICE_CODE\nアリス');
    return row;
}
async function save(page,id) {
    const response=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/projects/'+id+'/configuration'&&response.request().method()==='PATCH');
    await page.locator('#v3-characters-save').click();return response;
}
async function scan(page) {
    await open(page,'mapping');await expect(page.locator('#v3-character-mapping-scan')).toBeEnabled();
    if(!await page.locator('#v3-character-mapping .sn-cm-speaker').count())await page.locator('#v3-character-mapping-scan').click();
    await expect(page.locator('#v3-character-mapping .sn-cm-speaker')).toHaveCount(5);
    return page.locator('#v3-character-mapping');
}
async function connect(board,id,name) {
    const character=board.locator('[data-mapping-action="character"][data-character-id="'+id+'"]');
    if(await character.getAttribute('aria-pressed')!=='true')await character.click();
    const speaker=board.locator('.sn-cm-speaker').filter({has:board.page().locator('.sn-cm-speaker-connect strong').filter({hasText:new RegExp('^'+name+'$')})});
    await speaker.locator('[data-mapping-action="speaker"]').click();
}
async function contained(page) {
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    expect(await page.locator('#v3-characters-workspace').evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true);
}
async function visibleThreads(board,count) {
    await expect(board.locator('.sn-cm-threads path')).toHaveCount(count);
    const canvas=await board.locator('.sn-cm-threads').boundingBox(),bounds=await board.locator('.sn-cm-board').boundingBox();
    expect(Math.abs(canvas.width-bounds.width)).toBeLessThanOrEqual(1);expect(Math.abs(canvas.height-bounds.height)).toBeLessThanOrEqual(1);
    await expect(board.locator('.sn-cm-threads path').first()).toHaveAttribute('d',/^M/);
}
async function noNetwork(page,external,errors) {
    expect(external).toEqual([]);expect(errors).toEqual([]);
    expect(await page.evaluate(()=>scriptNekoApi.request('/__fixture_characters_network'))).toEqual({forbidden:[]});
}
async function sourceOption(page,name) {
    const buttons=page.locator('#v3-dialogue-character-list button');
    await expect.poll(()=>buttons.evaluateAll((nodes,value)=>nodes.findIndex(node=>node.querySelector('strong')?.textContent===value),name)).toBeGreaterThanOrEqual(0);
    return buttons.nth(await buttons.evaluateAll((nodes,value)=>nodes.findIndex(node=>node.querySelector('strong')?.textContent===value),name));
}

for(const width of [1440,390])test('manual characters, story and explicit threads save through one canonical owner without VNDB at '+width+'px',async({page},info)=>{
    const {project,errors,external}=await start(page,{width}),id=project.project_id,baseline=await read(page,id);
    const nav=await page.locator('.v3-nav [data-v3-tab]').evaluateAll(nodes=>nodes.map(node=>node.dataset.v3Tab));
    for(const tab of ['tasks','translator','characters'])expect(nav.filter(value=>value===tab)).toHaveLength(1);
    expect(nav.slice(nav.indexOf('tasks'),nav.indexOf('characters')+1)).toEqual(['tasks','translator','characters']);
    await projectTab(page,'settings');await expect(page.locator('[data-project-settings-tab="context"],#project-settings-section-select option[value="context"]')).toHaveCount(0);
    await expect(page.locator('#settings-modal #v3-config-characters')).toHaveCount(0);
    await expect(page.locator('[data-plugin-id="vndb"]')).toHaveCount(0);
    const row=await add(page),characterId=await row.getAttribute('data-character-id');expect(characterId).toMatch(/^[a-f0-9]{32}$/);
    await expect(page.locator('#v3-config-character-list button')).toHaveCount(1);
    await expect(page.locator('#v3-dialogue-character-list button')).toHaveCount(5);
    const board=await scan(page);await expect(board).toContainText('Hello, Alice.');await expect(board).toContainText('2');
    await connect(board,characterId,'Alice');await connect(board,characterId,'ALICE_CODE');
    await visibleThreads(board,2);
    await open(page,'story');await page.locator('#v3-config-story-context').fill('Our manual project <setting> & tone');
    await open(page,'list');await expect(row.locator('[data-character="speakers"]')).toHaveValue('Alice\nALICE_CODE');
    for(const theme of ['light','dark']) {
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
        for(const section of ['list','mapping','story']){await open(page,section);await contained(page);if(section==='mapping')await visibleThreads(board,2);await page.screenshot({path:info.outputPath('characters-'+section+'-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});}
    }
    const response=await save(page,id);expect(response.status()).toBe(200);const command=response.request().postDataJSON(),saved=await response.json();
    expect(command.revision).toBe(baseline.revision);expect(Object.keys(command).sort()).toEqual([...configFields,'revision'].sort());
    expect(saved.characters).toEqual([{id:characterId,name:'Alice',gender:'F',desc:'Literal <voice> & calm',aliases:['ALICE_CODE','アリス'],speakers:['Alice','ALICE_CODE'],external_refs:[]}]);
    expect(saved.story_context).toBe('Our manual project <setting> & tone');expect(saved.glossary).toEqual(baseline.glossary);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await open(page,'list');
    await expect(page.locator('#v3-config-characters [data-character="speakers"]')).toHaveValue('Alice\nALICE_CODE');
    await open(page,'mapping');
    // Reload resets the speaker list's scroll position. Threads are drawn
    // only when both endpoints are inside their respective list viewports.
    const linked=board.locator('.sn-cm-speaker.sn-cm-linked');
    await expect(linked.locator('strong')).toHaveText(['Alice','ALICE_CODE']);
    await expect(linked.locator('.sn-cm-assignment')).toHaveText(['Alice','Alice']);
    await linked.last().scrollIntoViewIfNeeded();
    await visibleThreads(board,2);
    expect((await read(page,id)).characters).toEqual(saved.characters);await noNetwork(page,external,errors);
});

test('characters and settings preserve one draft, one original revision and an exact uncertain command across navigation and reload',async({page})=>{
    const {project,errors,external}=await start(page,{width:390}),id=project.project_id,baseline=await read(page,id),commands=[];
    await add(page,'Manual Alice');await projectTab(page,'settings');
    await page.locator('#project-settings-section-select').selectOption('translation');
    await page.locator('#v3-config-preset').selectOption('custom');await page.locator('#v3-config-prompt').fill('Shared unsaved instruction');
    await open(page);await expect(page.locator('#v3-config-characters [data-character="name"]')).toHaveValue('Manual Alice');
    await page.route('**/api/v1/projects/*/configuration',async route=>{
        if(route.request().method()!=='PATCH')return route.fallback();commands.push(route.request().postDataJSON());
        if(commands.length===1){const response=await route.fetch();expect(response.status()).toBe(200);return route.abort('failed');}
        return route.continue();
    });
    await page.locator('#v3-characters-save').click();await expect(page.locator('#v3-characters-retry')).toBeVisible();
    await page.locator('#v3-config-characters [data-character="desc"]').fill('A newer unsent character draft');
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await open(page);
    await expect(page.locator('#v3-config-characters [data-character="desc"]')).toHaveValue('A newer unsent character draft');
    await expect(page.locator('#v3-characters-save')).toBeDisabled();await page.locator('#v3-characters-retry').click();
    await expect(page.locator('#v3-characters-retry')).toBeHidden();expect(commands).toHaveLength(2);expect(commands[1]).toEqual(commands[0]);expect(commands[0].revision).toBe(baseline.revision);
    const committed=await read(page,id);expect(committed.prompt).toBe('Shared unsaved instruction');
    const response=await save(page,id);expect(response.status()).toBe(200);expect(commands[2].revision).toBe(committed.revision);
    expect((await read(page,id)).characters[0].desc).toBe('A newer unsent character draft');await noNetwork(page,external,errors);
});

test('a remote configuration change preserves a character draft until explicit reload',async({page})=>{
    const {project,errors,external}=await start(page),id=project.project_id,baseline=await read(page,id);
    await add(page,'Local Alice');const remote=await request(page,id,'/configuration','PATCH',{...values(baseline),story_context:'A remote canonical setting',revision:baseline.revision});expect(remote.id).toBe(id);
    const rejected=await save(page,id);expect(rejected.status()).toBe(409);await expect(page.locator('#v3-characters-retry')).toBeVisible();
    await expect(page.locator('#v3-config-characters [data-character="name"]')).toHaveValue('Local Alice');
    await projectTab(page,'settings');await open(page);await expect(page.locator('#v3-config-characters [data-character="name"]')).toHaveValue('Local Alice');
    await handleDialogs(page,dialog=>dialog.accept(),{once:true});await page.locator('#v3-characters-reload').click();
    await expect(page.locator('#v3-config-characters .v3-character-row')).toHaveCount(0);await open(page,'story');
    await expect(page.locator('#v3-config-story-context')).toHaveValue('A remote canonical setting');expect((await read(page,id)).revision).toBe(remote.revision);
    await noNetwork(page,external,errors);
});

test('new and restored raw speaker bindings require source review and preserve exact surrounding whitespace',async({page})=>{
    const {project,errors,external}=await start(page,{width:390}),id=project.project_id,baseline=await read(page,id);let writes=0,scans=0;
    page.on('request',request=>{const path=new URL(request.url()).pathname;if(request.method()==='PATCH'&&path.endsWith('/configuration'))writes++;if(path.endsWith('/speaker-discovery'))scans++;});
    const row=await add(page,'A manual Japanese voice');await row.locator('[data-character="speakers"]').fill(' 日本語 ');
    await page.locator('#v3-characters-save').click();await expect(page.locator('#v3-characters-tab-mapping')).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#v3-character-mapping-status')).toHaveText('Sprawdź aktualne powiązania przed zapisaniem nowych przypisań mówców.');
    expect(writes).toBe(0);expect(scans).toBe(1);expect((await read(page,id)).revision).toBe(baseline.revision);
    await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await open(page,'list');
    await expect(page.locator('#v3-config-characters [data-character="speakers"]')).toHaveValue(' 日本語 ');
    await page.locator('#v3-characters-save').click();await expect(page.locator('#v3-character-mapping-status')).toHaveText('Sprawdź aktualne powiązania przed zapisaniem nowych przypisań mówców.');
    expect(writes).toBe(0);expect(scans).toBe(2);
    const response=await save(page,id);expect(response.status()).toBe(200);expect((await response.json()).characters[0].speakers).toEqual([' 日本語 ']);expect(writes).toBe(1);
    await noNetwork(page,external,errors);
});

test('members browse manual characters and indexed speakers but cannot discover sources or change the project',async({page,browser})=>{
    const {project,errors,external}=await start(page),id=project.project_id,baseline=await read(page,id),character={id:'a'.repeat(32),name:'Manual Alice',gender:'F',desc:'A manually defined voice',aliases:['ALICE_CODE'],speakers:['Alice'],external_refs:[]};
    const saved=await request(page,id,'/configuration','PATCH',{...values(baseline),characters:[character],revision:baseline.revision});expect(saved.id).toBe(id);
    const member=await browser.newPage();
    try {
        const observer=await start(member,{width:390,user:2,project});await open(member);
        await expect(member.locator('#v3-config-context-fields')).toHaveJSProperty('disabled',true);await expect(member.locator('#v3-config-character-search')).toBeEnabled();
        await expect(member.locator('#v3-config-character-add')).toBeDisabled();await expect(member.locator('#v3-config-characters-import')).toBeDisabled();await expect(member.locator('#v3-characters-save')).toBeDisabled();
        await member.locator('#v3-config-character-search').fill('Manual Alice');await expect(member.locator('#v3-config-character-list button')).toHaveCount(1);
        await expect(member.locator('#v3-dialogue-character-list button')).toHaveCount(5);
        await member.locator('#v3-config-character-list button').click();await expect(member.locator('#v3-config-characters [data-character="name"]')).toHaveValue('Manual Alice');
        await open(member,'mapping');await expect(member.locator('#v3-character-mapping-scan')).toBeDisabled();
        await expect(member.locator('#v3-character-mapping [data-mapping-action="character"]')).toBeDisabled();
        await expect(member.locator('#v3-character-mapping [data-mapping-action="speaker"]').first()).toBeDisabled();
        expect((await request(member,id,'/speaker-discovery','POST',{recipe_names:['fixture'],expected_revision:saved.revision})).code).toBe('forbidden');
        expect((await request(member,id,'/configuration','PATCH',{...values(saved),revision:saved.revision})).code).toBe('forbidden');
        await contained(member);expect(observer.errors).toEqual([]);expect(observer.external).toEqual([]);expect((await read(page,id)).revision).toBe(saved.revision);
    } finally {await member.close();}
    await noNetwork(page,external,errors);
});

test('a source speaker stays undefined until explicit creation, then receives a canonical portrait after save',async({page})=>{
    const {project,errors,external}=await start(page,{width:390}),id=project.project_id,baseline=await read(page,id);
    await open(page);const option=await sourceOption(page,'Alice');
    await expect(option).toBeVisible();await option.click();await expect(page.locator('#v3-config-character-undefined')).toBeVisible();
    await expect(page.locator('#v3-config-character-list button')).toHaveCount(0);
    expect(await read(page,id)).toEqual(baseline);
    await page.locator('.sn-characters-portrait-tools > summary').click();await expect(page.locator('#avatar-list .avatar-row')).toHaveCount(0);
    await expect(page.locator('#avatar-list')).toContainText('Zapisz');
    await page.locator('#v3-config-character-define').click();await expect(page.locator('#v3-config-characters .v3-character-row')).toHaveCount(1);
    await expect(page.locator('#v3-config-character-list button')).toHaveCount(1);
    await expect(page.locator('#v3-dialogue-character-list button')).toHaveCount(5);
    expect(await read(page,id)).toEqual(baseline);await scan(page);await open(page,'list');const saved=await (await save(page,id)).json();
    expect(saved.characters[0]).toMatchObject({name:'Alice',speakers:['Alice'],external_refs:[]});
    const row=page.locator('#avatar-list .avatar-row:visible');await expect(row).toHaveCount(1);
    const uploaded=page.waitForResponse(response=>response.request().method()==='PUT'&&/\/characters\/[a-f0-9]{32}\/portrait$/.test(response.url()));
    await row.locator('input[type="file"]').setInputFiles({name:'avatar.png',mimeType:'image/png',buffer:image});expect((await uploaded).status()).toBe(200);
    expect((await request(page,id,'/characters')).characters.find(character=>character.id===saved.characters[0].id).portrait).toMatchObject({mime:'image/png',size:image.length});
    expect(await read(page,id)).toEqual(saved);await noNetwork(page,external,errors);
});

for(const width of [1440,390])test('dialogue speakers and the character database have independent lists, searches and explicit identities at '+width+'px',async({page},info)=>{
    const {project,errors,external}=await start(page,{width}),id=project.project_id,baseline=await read(page,id);
    const characters=[
        {id:'1'.repeat(32),name:'Alice <literal> & voice',gender:'F',desc:'The same canonical context for two source labels.',aliases:['アリス'],speakers:['Alice','ALICE_CODE'],external_refs:[]},
        {id:'2'.repeat(32),name:'Manual only',gender:'M',desc:'A manually created character that does not occur in the files.',aliases:[],speakers:[],external_refs:[]},
        {id:'3'.repeat(32),name:'',gender:'N',desc:'An unnamed character, without narrator dialogue.',aliases:[],speakers:[],external_refs:[]},
        {id:'4'.repeat(32),name:'',gender:'N',desc:'The actual narrator context.',aliases:[],speakers:[''],external_refs:[]}
    ];
    const saved=await request(page,id,'/configuration','PATCH',{...values(baseline),characters,revision:baseline.revision});expect(saved.id).toBe(id);
    let writes=0,scans=0;page.on('request',request=>{const path=new URL(request.url()).pathname;if(request.method()==='PATCH'&&path.endsWith('/configuration'))writes++;if(path.endsWith('/speaker-discovery'))scans++;});
    await open(page);const source=page.locator('#v3-dialogue-character-list'),database=page.locator('#v3-config-character-list');
    await expect(source.locator('button')).toHaveCount(5);await expect(database.locator('button')).toHaveCount(4);
    await expect(page.locator('#v3-dialogue-character-title')).toHaveText('Postacie w dialogach');await expect(page.locator('#v3-database-character-title')).toHaveText('Baza postaci');
    await expect(page.locator('#v3-dialogue-character-count')).toHaveText('5 mówców w dialogach');await expect(page.locator('#v3-config-character-count')).toHaveText('Postacie w bazie · 4');
    expect(await source.locator('strong').evaluateAll(nodes=>nodes.map(node=>node.textContent))).toEqual(expect.arrayContaining(['Alice','ALICE_CODE',' 日本語 ','Narrator']));
    expect(await database.locator('strong').allTextContents()).toEqual(expect.arrayContaining(['Alice <literal> & voice','Manual only','Postać bez nazwy','Narrator']));

    await (await sourceOption(page,'Alice')).click();const alice=page.locator('#v3-config-characters [data-character-id="'+characters[0].id+'"]');
    await expect(alice).toBeVisible();await expect(alice.locator('[data-character="desc"]')).toHaveValue(characters[0].desc);
    await (await sourceOption(page,'ALICE_CODE')).click();await expect(alice).toBeVisible();
    await expect(alice.locator('[data-character="speakers"]')).toHaveValue('Alice\nALICE_CODE');
    await expect(source.locator('button')).toHaveCount(5);
    await database.locator('[data-character-choice="'+characters[1].id+'"]').click();
    await expect(page.locator('#v3-config-characters [data-character-id="'+characters[1].id+'"] [data-character="desc"]')).toHaveValue(characters[1].desc);

    await page.locator('#v3-dialogue-character-search').fill('ALICE_CODE');await expect(source.locator('button')).toHaveCount(1);await expect(database.locator('button')).toHaveCount(4);
    await page.locator('#v3-config-character-search').fill('Manual only');await expect(database.locator('button')).toHaveCount(1);await expect(source.locator('button')).toHaveCount(1);
    await page.locator('#v3-dialogue-character-search').fill('');await expect(source.locator('button')).toHaveCount(5);await expect(database.locator('button')).toHaveCount(1);
    await page.locator('#v3-config-character-search').fill('');

    await (await sourceOption(page,' 日本語 ')).click();await expect(page.locator('#v3-config-character-title')).toHaveText('日本語');
    expect(await page.locator('#v3-config-character-title').textContent()).toBe(' 日本語 ');await expect(page.locator('#v3-config-character-undefined')).toBeVisible();
    await (await sourceOption(page,'Narrator')).click();await expect(page.locator('#v3-config-characters [data-character-id="'+characters[3].id+'"]')).toBeVisible();
    await expect(page.locator('#v3-config-characters [data-character-id="'+characters[3].id+'"] [data-character-narrator]')).toBeChecked();
    await database.locator('[data-character-choice="'+characters[2].id+'"]').click();await expect(page.locator('#v3-config-character-title')).toHaveText('Postać bez nazwy');
    await expect(page.locator('#v3-config-characters [data-character-id="'+characters[2].id+'"] [data-character-narrator]')).not.toBeChecked();

    for(const theme of ['light','dark']){
        await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await contained(page);
        await page.screenshot({path:info.outputPath('characters-lists-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});
    }
    expect(writes).toBe(0);expect(scans).toBe(0);expect(await read(page,id)).toEqual(saved);await noNetwork(page,external,errors);
});

for(const width of [1440,390])test('cached avatar descriptions and character origins are accessible to members at '+width+'px',async({page,browser},info)=>{
    const {project,errors,external}=await start(page,{width}),id=project.project_id,baseline=await read(page,id);
    const character={id:'5'.repeat(32),name:'Alice <literal>',gender:'F',desc:'Description: literal <img src=x onerror=alert(1)> & context.\nSpeech style: calm and precise.',aliases:['ALICE_CODE'],speakers:['Alice','ALICE_CODE'],external_refs:[{namespace:'vndb',id:'c42'}]};
    const withoutPortrait={id:'6'.repeat(32),name:'Bob',gender:'M',desc:'A manually defined character without a portrait.',aliases:[],speakers:['Bob'],external_refs:[]};
    const saved=await request(page,id,'/configuration','PATCH',{...values(baseline),characters:[character,withoutPortrait],revision:baseline.revision});expect(saved.id).toBe(id);
    const metadata=await request(page,id,'/characters/'+character.id+'/portrait');
    const portrait=await page.evaluate(async({id,characterId,revision,png})=>{
        const bytes=Uint8Array.from(atob(png),value=>value.charCodeAt(0)),form=new FormData();
        form.append('revision',revision);form.append('operation_id',scriptNekoApi.operationId());
        form.append('file',new File([bytes],'avatar.png',{type:'image/png'}));
        return scriptNekoApi.result('/api/v1/projects/'+id+'/characters/'+characterId+'/portrait',{method:'PUT',body:form});
    },{id,characterId:character.id,revision:metadata.revision,png:image.toString('base64')});
    expect(portrait.success).toBe(true);expect(portrait.portrait.revision).toMatch(/^[a-f0-9]{64}$/);
    const portraitUrl='/api/v1/projects/'+id+'/characters/'+character.id+'/portrait/thumbnail?revision='+portrait.portrait.revision;
    const member=await browser.newPage();
    try {
        const observer=await start(member,{width,user:2,project});let metadataReads=0;
        member.on('request',request=>{if(new URL(request.url()).pathname.endsWith('/characters'))metadataReads++;});
        await chooseFile(member,'dialogue.json');await expect(member.locator('#dlg-counter')).toHaveText('1 / 7');
        const avatar=member.locator('#dlg-avatar'),tooltip=member.locator('#dlg-character-tooltip');
        await expect(avatar).toHaveAttribute('role','button');await expect(avatar).toHaveAttribute('aria-label',/Alice <literal>/);
        const before=metadataReads;
        if(width===390)await avatar.click();else await avatar.hover();
        await expect(tooltip).toBeVisible();await expect(tooltip.locator('.sn-character-tooltip-description')).toHaveText(character.desc);
        const largePortrait=tooltip.locator('img.sn-character-tooltip-portrait'),copy=tooltip.locator('.sn-character-tooltip-copy');
        await expect(tooltip.locator('script')).toHaveCount(0);await expect(tooltip.locator('img')).toHaveCount(1);
        await expect(largePortrait).toHaveAttribute('src',portraitUrl);await expect(largePortrait).toHaveAttribute('alt','');
        await expect(largePortrait).toHaveJSProperty('naturalWidth',3);await expect(copy).toContainText(character.desc);
        await expect(avatar).toHaveAttribute('aria-describedby','dlg-character-tooltip');
        const avatarBounds=await avatar.boundingBox(),portraitBounds=await largePortrait.boundingBox(),copyBounds=await copy.boundingBox();
        expect(portraitBounds.width).toBeGreaterThan(avatarBounds.width);expect(portraitBounds.height).toBeGreaterThan(avatarBounds.height);
        expect(portraitBounds.x+portraitBounds.width).toBeLessThanOrEqual(copyBounds.x);
        expect(Math.abs(portraitBounds.y-copyBounds.y)).toBeLessThanOrEqual(1);
        const bounds=await tooltip.boundingBox();expect(bounds.x).toBeGreaterThanOrEqual(0);expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);
        expect(bounds.y).toBeGreaterThanOrEqual(0);expect(bounds.y+bounds.height).toBeLessThanOrEqual(950);
        for(const theme of ['light','dark']){await member.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await member.screenshot({path:info.outputPath('character-profile-'+width+'-'+theme+'.png'),fullPage:true,animations:'disabled'});}
        if(!await tooltip.isVisible()) {
            if(width===390)await avatar.click();
            else {await member.mouse.move(0,0);await avatar.hover();}
        }
        await expect(tooltip).toBeVisible();
        await largePortrait.dispatchEvent('error');
        const placeholder=await member.evaluate(()=>window.PLACEHOLDER_AVATAR);
        await expect(largePortrait).toHaveAttribute('src',placeholder);
        await expect(tooltip.locator('.sn-character-tooltip-description')).toHaveText(character.desc);
        const fallbackBounds=await largePortrait.boundingBox();expect(fallbackBounds.width).toBe(portraitBounds.width);expect(fallbackBounds.height).toBe(portraitBounds.height);
        await expect(largePortrait).toHaveJSProperty('onerror',null);
        await member.keyboard.press('Escape');await expect(tooltip).toBeHidden();
        if(width===1440){await avatar.focus();await expect(tooltip).toBeVisible();await member.keyboard.press('Escape');await expect(tooltip).toBeHidden();}
        else {await avatar.click();await expect(tooltip).toBeVisible();await avatar.click();await expect(tooltip).toBeHidden();}
        await member.locator('#btn-next').click();await expect(tooltip).toBeHidden();await expect(member.locator('#dlg-counter')).toHaveText('2 / 7');
        await member.locator('#btn-next').click();await expect(member.locator('#dlg-speaker')).toHaveText('ALICE_CODE');
        if(width===390)await avatar.click();else await avatar.hover();await expect(tooltip).toContainText(character.desc);
        await member.locator('#btn-next').click();await expect(tooltip).toBeHidden();await expect(avatar).not.toHaveAttribute('role','button');
        await member.locator('#btn-next').click();await member.locator('#btn-next').click();await member.locator('#btn-next').click();
        await expect(member.locator('#dlg-speaker')).toHaveText('Bob');
        if(width===390)await avatar.click();else await avatar.hover();
        await expect(tooltip.locator('.sn-character-tooltip-description')).toHaveText(withoutPortrait.desc);
        await expect(largePortrait).toHaveAttribute('src',placeholder);await expect(avatar).toHaveAttribute('src',placeholder);
        await expect(largePortrait).not.toHaveAttribute('src',/\/portrait\/content/);
        await member.keyboard.press('Escape');await expect(tooltip).toBeHidden();
        expect(metadataReads).toBe(before);
        await open(member);const row=member.locator('#v3-config-characters [data-character-id="'+character.id+'"]');
        await expect(row.locator('.sn-character-source')).toHaveText('Źródło: VNDB · c42');
        await expect(member.locator('#v3-config-character-list [data-character-choice="'+character.id+'"] .sn-character-source')).toHaveText('Źródło: VNDB');
        await expect(member.locator('#v3-config-context-fields')).toHaveJSProperty('disabled',true);
        await contained(member);expect(observer.errors).toEqual([]);expect(observer.external).toEqual([]);
        expect(await read(page,id)).toEqual(saved);
    } finally {await member.close();}
    await noNetwork(page,external,errors);
});
