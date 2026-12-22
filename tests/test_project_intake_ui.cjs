'use strict';
// Only synthetic sources on the isolated edit_preview server. No game directory
// or user installation is read, and all assertions use published HTTP and DOM.
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {enterWizardFiles}=require('./wizard_context_helpers.cjs');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {createHash}=require('node:crypto');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
const unrelatedProfile={profile_id:'fixture:drop',version:'1.0.0',name:'Unrelated synthetic recipe',engine:'Inert fixture',edition:'Browser-only test',
    sources:[{name:'native-scene.int',sha256:'f'.repeat(64)}],availability:{read:true,write:true}};

async function chooseFiles(page,files,{directory=false}={}) {
    await expect(page.locator('#np-input-picker')).toBeVisible();
    const chooser=page.waitForEvent('filechooser');
    const source=page.locator(directory?'#np-input-pick-directory':'#np-input-pick-files');
    await source.click();
    await (await chooser).setFiles(files);await expect(source).toHaveAttribute('aria-pressed','true');
}

async function dropSources(page,entries,{directory=false,root='DroppedGame',batchSize=2,pause=false}={}) {
    const files=Object.entries(entries).map(([name,bytes])=>({name,base64:Buffer.from(bytes).toString('base64')}));
    return page.locator('#np-input-controls').evaluate((target,{files,directory,root,batchSize,pause})=>{
        const transfer=new DataTransfer(),facts={batches:[],fileCallbacks:[],delivered:0};
        window.__dropFacts=facts;
        const makeFile=value=>new File([Uint8Array.from(atob(value.base64),character=>character.charCodeAt(0))],value.name.split('/').at(-1),{type:'application/octet-stream'});
        const fileEntry=file=>({isFile:true,isDirectory:false,name:file.name,file(success){facts.fileCallbacks.push(file.name);queueMicrotask(()=>success(file));}});
        const makeDirectory=(name,nodes)=>({isFile:false,isDirectory:true,name,createReader(){
            let offset=0;
            return {readEntries(success){
                const batch=nodes.slice(offset,offset+batchSize);offset+=batch.length;
                facts.batches.push({name,count:batch.length});
                const deliver=()=>queueMicrotask(()=>{facts.delivered++;success(batch);});
                if(pause && name===root && offset===batch.length && batch.length){window.__dropGatePending=true;window.__releaseDroppedDirectory=deliver;}
                else deliver();
            }};
        }});
        if(directory){
            const tree=new Map();
            for(const value of files){let nodes=tree;const parts=value.name.split('/');
                for(const name of parts.slice(0,-1)){if(!nodes.has(name))nodes.set(name,new Map());nodes=nodes.get(name);}
                nodes.set(parts.at(-1),makeFile(value));
            }
            const build=(name,nodes)=>makeDirectory(name,[...nodes].map(([child,value])=>value instanceof Map?build(child,value):fileEntry(value)));
            transfer.items.add(new File([],root));
            Object.defineProperty(transfer,'items',{value:[{kind:'file',type:'application/octet-stream',getAsFile:()=>null,webkitGetAsEntry:()=>build(root,tree)}]});
        }else{
            for(const value of files)transfer.items.add(makeFile(value));
        }
        const over=new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:transfer});target.dispatchEvent(over);
        const dropped=new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:transfer});target.dispatchEvent(dropped);
        return {dragoverPrevented:over.defaultPrevented,dropPrevented:dropped.defaultPrevented};
    },{files,directory,root,batchSize,pause});
}

async function start(page,{language='en',viewport={width:1366,height:768},profiles=null}={}) {
    await page.setViewportSize(viewport);
    await page.addInitScript(language=>localStorage.setItem('gtr_lang',language),language);
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    if(profiles)await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:profiles}}));
    await handleDialogs(page,dialog=>dialog.accept());
    // Native import is optional when the real catalogue is empty. Observe its
    // actual ACK before navigation can populate the page's catalogue cache.
    const catalogueRead=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/game-assets/profiles'
        && response.request().method()==='GET',{timeout:45000});
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
    await page.waitForFunction(()=>Object.values(window.__projectsCache || {}).some(project=>project.folder==='Fixture'));
    await page.locator('.btn-new-project').first().click();
    await expect(page.locator('#np-step-1')).toBeVisible();
    await expect(page.locator('#np-mode-manual')).toBeChecked();
    await page.locator('#np-name').fill('SyntheticIntake-'+Date.now());
    await enterWizardFiles(page);
    const response=await catalogueRead,catalogue=await response.json();
    expect(response.status(),JSON.stringify(catalogue)).toBe(200);
    expect(catalogue.items).toEqual(profiles ?? []);
    // Installed games and manual import now share one step. Select the
    // manual panel explicitly even on a machine with a local game library.
    await page.locator('#np-source-manual').click();
    await expect(page.locator('#np-input-controls')).toBeVisible();
    await expect(page.locator('#np-choose-input')).toBeVisible();
    await expect(page.locator('#np-choose-input')).toBeEnabled();
    await expect(page.locator('#np-import-files')).toBeEnabled();
    if(catalogue.items.length)await expect(page.locator('#np-game-assets')).toBeVisible({timeout:45000});
    else await expect(page.locator('#np-game-assets')).toBeHidden();
}

async function renameIntake(page,name) {
    await page.locator('#np-btn-back').click();await expect(page.locator('#np-step-1')).toBeVisible();
    await page.locator('#np-name').fill(name);await enterWizardFiles(page);
}
async function advance(page,label) {
    await renameIntake(page,'SyntheticIntake-'+label+'-'+Date.now());
    await expect(page.locator('#np-zip-filename.selected')).toBeVisible();
    await expect(page.locator('#np-btn-next')).toBeEnabled();
    const pending=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/v1/projects/imports' && response.request().method()==='POST');
    await page.locator('#np-btn-next').click();
    const response=await pending,receipt=await response.json();
    expect(response.status(),JSON.stringify(receipt)).toBe(201);
    await expect(page.locator('#np-step-2')).toBeVisible();
    return receipt;
}

async function assertSources(page,receipt,entries) {
    expect(receipt.files).toEqual(Object.keys(entries).sort());
    const base='/api/v1/projects/'+receipt.project.id;
    const listed=await page.evaluate(base=>scriptNekoApi.request(base+'/recipe-sources'),base);
    expect(listed.files).toEqual(Object.keys(entries).sort());
    for(const [source,content] of Object.entries(entries)) {
        const saved=await page.evaluate(({base,source})=>scriptNekoApi.request(base+'/recipe-sources/content?source_key='+encodeURIComponent(source)+'&encoding=utf-8'),{base,source});
        expect(saved.content).toBe(content);
        expect(saved.size).toBe(Buffer.byteLength(content));
        expect(saved.sha256).toBe(createHash('sha256').update(content).digest('hex'));
    }
}

test('loose JSON and CSV sources advance the wizard with unchanged source content',async({page})=>{
    const imports=[];
    page.on('request',request=>{
        const pathname=new URL(request.url()).pathname;
        if(request.method()==='POST' && ['/api/v1/projects/imports','/api/v1/game-assets/imports'].includes(pathname))imports.push(pathname);
    });
    await start(page);
    const entries={'dialogue.json':'{"entries":[{"id":"one","text":"Zażółć 日本語 <literal>"}]}',
        'interface.csv':'id,source,target\r\none,"Hello, world",\r\n'};
    const sources=Object.entries(entries).map(([name,content])=>({name,mimeType:'application/octet-stream',buffer:Buffer.from(content)}));
    await chooseFiles(page,[{name:'empty.json',mimeType:'application/json',buffer:Buffer.alloc(0)},...sources]);
    await page.locator('#np-btn-next').click();
    const feedback=page.locator('#np-feedback[role=alert]');
    await expect(feedback).toBeVisible();
    await expect(feedback).toHaveText('Error: "empty.json" is empty or the browser could not read it. No files were imported. Try a shorter local folder path, or import the original files in a valid ZIP.');
    await expect(page.locator('#np-step-10')).toBeVisible();
    await expect(page.locator('#np-step-2')).toBeHidden();
    await expect(page.locator('#np-upload-retry')).toBeHidden();
    await expect(page.locator('#np-import-files')).toBeEnabled();
    await expect(page.locator('#np-btn-next')).toBeEnabled();
    expect(imports).toEqual([]);
    await expect(feedback).not.toContainText('gameAssets.');
    await chooseFiles(page,sources);
    await assertSources(page,await advance(page,'loose'),entries);
    await expect(feedback).toBeHidden();
    expect(imports).toEqual(['/api/v1/projects/imports']);
});

test('folder sources preserve relative subfolders and omit executables and unsupported media',async({page},info)=>{
    await start(page);
    const entries={
        'scenes/chapter-01/dialogue.json':'{"entries":[{"id":"one","text":"Nested source"}]}',
        'localization/interface.csv':'id,source\none,Hello\n',
    };
    const fixtures={...entries,'Game.exe':'INERT SYNTHETIC BYTES, NEVER EXECUTED','images/unused.webp':'Not a supported image'};
    // Browser directory inputs can report zero-byte Files for Windows paths
    // beyond MAX_PATH. Keep input data independent of long trace output paths.
    const temporaryBase=await fs.realpath(os.tmpdir());
    const temporary=await fs.mkdtemp(path.join(temporaryBase,'sn-intake-fixture-'));
    const directory=path.join(temporary,'SyntheticGame');
    try {
        for(const [name,content] of Object.entries(fixtures)) {
            const destination=path.join(directory,...name.split('/'));
            await fs.mkdir(path.dirname(destination),{recursive:true});await fs.writeFile(destination,content);
        }
        await chooseFiles(page,directory,{directory:true});
        const selected=await page.locator('#np-import-directory').evaluate(input=>[...input.files].map(file=>({
            path:file.webkitRelativePath.replace(/^[^/]+\//,''),size:file.size,
        })).sort((a,b)=>a.path.localeCompare(b.path)));
        expect(selected).toEqual(Object.entries(fixtures).map(([name,content])=>({path:name,size:Buffer.byteLength(content)}))
            .sort((a,b)=>a.path.localeCompare(b.path)));
        await info.attach('synthetic-directory-input-metadata',{body:JSON.stringify(selected,null,2),contentType:'application/json'});
        await expect(page.locator('#np-zip-filename')).toContainText('2');
        await expect(page.locator('#np-game-enabled')).not.toBeChecked();
        await assertSources(page,await advance(page,'folder'),entries);
    } finally {
        const resolved=await fs.realpath(temporary);
        if(path.dirname(resolved)!==temporaryBase || !path.basename(resolved).startsWith('sn-intake-fixture-'))
            throw new Error('Synthetic intake cleanup escaped its owned temporary directory');
        await fs.rm(resolved,{recursive:true});
    }
});

test('ZIP selection retains the same wizard import path',async({page})=>{
    await start(page);
    await page.locator('#np-import-files').setInputFiles({name:'dialogue.zip',mimeType:'application/zip',buffer:zip});
    await assertSources(page,await advance(page,'zip'),{'dialogue.json':'{"entries":[{"id":"one","text":"Hello"}]}'});
});

test('one visible choose control follows the inline files or folder choice without a separate ZIP input',async({page})=>{
    await start(page,{profiles:[unrelatedProfile]});
    await expect(page.locator('#np-choose-input')).toBeVisible();await expect(page.locator('#np-input-picker')).toBeVisible();
    await expect(page.locator('#np-zip-file')).toHaveCount(0);
    await expect(page.locator('#np-import-files')).toHaveJSProperty('multiple',true);
    for (const kind of ['files','directory']) {
        const source=page.locator('#np-input-pick-'+kind);
        await expect(source).toBeVisible();
        for(const target of [source,page.locator('#np-choose-input')]){
            const [chooser]=await Promise.all([page.waitForEvent('filechooser'),target.click()]);
            expect(await chooser.element().getAttribute('id')).toBe('np-import-'+kind);
            await expect(source).toHaveAttribute('aria-pressed','true');
        }
    }
    await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
});

for(const kind of ['files','zip'])test('dropping '+kind+' prevents navigation and uses the canonical import command',async({page})=>{
    await start(page,{profiles:[unrelatedProfile]});const navigations=[];
    page.on('framenavigated',frame=>{if(frame===page.mainFrame())navigations.push(frame.url());});
    const entries=kind==='zip'?{'dialogue.zip':zip}:{'dialogue.json':'{"entries":[{"id":"one","text":"Dropped 日本語"}]}','interface.csv':'id,source\none,Hello\n'};
    expect(await dropSources(page,entries)).toEqual({dragoverPrevented:true,dropPrevented:true});
    await assertSources(page,await advance(page,'drop-'+kind),kind==='zip'?{'dialogue.json':'{"entries":[{"id":"one","text":"Hello"}]}'}:entries);
    expect(navigations).toEqual([]);
});

test('a dropped folder drains every directory batch and preserves nested source paths',async({page})=>{
    await start(page,{profiles:[unrelatedProfile]});const entries={
        'scenes/chapter/deep/dialogue.json':'{"entries":[{"id":"one","text":"Recursive source"}]}',
        'localization/interface.csv':'id,source\none,Hello\n','ending.json':'{"entries":[{"id":"end","text":"End"}]}',
    };
    expect(await dropSources(page,{...entries,'Game.exe':'INERT NEVER EXECUTED','save/slot.sav':'Ignored private data'},{directory:true,batchSize:2}))
        .toEqual({dragoverPrevented:true,dropPrevented:true});
    await assertSources(page,await advance(page,'drop-folder'),entries);
    const facts=await page.evaluate(()=>window.__dropFacts);
    expect(facts.batches.filter(value=>value.name==='DroppedGame').map(value=>value.count)).toEqual([2,2,1,0]);
    for(const name of ['scenes','chapter','deep','localization','save'])expect(facts.batches).toContainEqual({name,count:0});
});

test('closing during delayed directory enumeration cannot replace a later file choice',async({page})=>{
    await start(page,{profiles:[unrelatedProfile]});await renameIntake(page,'Cancelled drop');
    await dropSources(page,{'obsolete/dialogue.json':'{"entries":[{"id":"old","text":"Old source"}]}'},{directory:true,pause:true});
    await expect.poll(()=>page.evaluate(()=>window.__dropGatePending===true)).toBe(true);await expect(page.locator('#np-btn-next')).toBeDisabled();
    await page.keyboard.press('Escape');await expect(page.locator('#new-project-wizard')).not.toHaveClass(/active/);
    await page.locator('.btn-new-project').first().click();await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
    await page.locator('#np-source-manual').click();
    const entries={'fresh.json':'{"entries":[{"id":"new","text":"Fresh source"}]}'};
    await chooseFiles(page,[{name:'fresh.json',mimeType:'application/json',buffer:Buffer.from(entries['fresh.json'])}]);
    await expect(page.locator('#np-btn-next')).toBeEnabled();
    await page.evaluate(()=>window.__releaseDroppedDirectory());await expect.poll(()=>page.evaluate(()=>window.__dropFacts.delivered)).toBeGreaterThan(0);
    await assertSources(page,await advance(page,'after-cancelled-drop'),entries);
});

async function measureLayouts(page,info,prefix) {
    const measurements=[];
    for(const viewport of [{width:1366,height:768},{width:390,height:844}])for(const theme of ['light','dark']) {
        await page.setViewportSize(viewport);
        await page.evaluate(async theme=>{document.documentElement.dataset.theme=theme;await document.fonts.ready;},theme);
        await expect(page.locator('#np-input-picker')).toBeVisible();
        await page.locator('.sn-project-wizard-body').evaluate(element=>element.scrollTop=0);
        const facts=await page.locator('#new-project-wizard').evaluate(overlay=>{
            const body=overlay.querySelector('.sn-project-wizard-body'),step=overlay.querySelector('#np-step-10');
            const modal=overlay.querySelector('.sn-project-wizard'),footer=overlay.querySelector('.sn-project-wizard-footer');
            const rect=element=>{const b=element.getBoundingClientRect();return {x:b.x,y:b.y,width:b.width,height:b.height,bottom:b.bottom,right:b.right};};
            return {viewport:{width:innerWidth,height:innerHeight},theme:document.documentElement.dataset.theme,
                body:{...rect(body),scrollHeight:body.scrollHeight,clientHeight:body.clientHeight,scrollWidth:body.scrollWidth,clientWidth:body.clientWidth},
                step:rect(step),modal:rect(modal),footer:rect(footer),pageOverflow:document.documentElement.scrollWidth>innerWidth+1,
                picker:overlay.querySelector('#np-input-picker').hidden?null:rect(overlay.querySelector('#np-input-picker')),
                enrichmentInStart:!!step.querySelector('[data-plugin-slot="wizard.enrichment"]')};
        });
        measurements.push(facts);
        await page.screenshot({path:info.outputPath(prefix+'-'+viewport.width+'x'+viewport.height+'-'+theme+'.png'),animations:'disabled'});
    }
    await fs.writeFile(info.outputPath(prefix+'-layout-measurements.json'),JSON.stringify(measurements,null,2));
    return measurements;
}

function assertLayouts(measurements) {
    for(const facts of measurements) {
        expect(facts,JSON.stringify(facts)).toEqual(expect.objectContaining({pageOverflow:false,enrichmentInStart:false}));
        expect(facts.body.scrollHeight,JSON.stringify(facts)).toBeLessThanOrEqual(facts.body.clientHeight+1);
        expect(facts.body.scrollWidth,JSON.stringify(facts)).toBeLessThanOrEqual(facts.body.clientWidth+1);
        expect(facts.modal.y).toBeGreaterThanOrEqual(0);expect(facts.modal.bottom).toBeLessThanOrEqual(facts.viewport.height+1);
        expect(facts.footer.bottom).toBeLessThanOrEqual(facts.viewport.height+1);
        if(facts.picker){expect(facts.picker.x).toBeGreaterThanOrEqual(facts.modal.x);expect(facts.picker.right).toBeLessThanOrEqual(facts.modal.right+1);
            expect(facts.picker.y).toBeGreaterThanOrEqual(facts.modal.y);expect(facts.picker.bottom).toBeLessThanOrEqual(facts.footer.y+1);}
    }
}

test('the complete files step fits desktop and mobile in both color schemes',async({page},info)=>{
    await start(page,{language:'pl'});
    await renameIntake(page,'Przykładowy projekt');
    assertLayouts(await measureLayouts(page,info,'basic'));
    await Promise.all([page.waitForEvent('filechooser'),page.locator('#np-input-pick-files').click()]);
    assertLayouts(await measureLayouts(page,info,'basic-files-selected'));
});

test('confirmed native detection status also fits the complete files step',async({page},info)=>{
    const profiles=[{profile_id:'fixture:first',version:'1.0.0',name:'Synthetic first',engine:'Inert fixture',
        edition:'Browser intake only',sources:[{name:'scene.int',sha256:createHash('sha256').update('scene').digest('hex')}],
        availability:{read:true,write:true}}];
    await start(page,{language:'pl',profiles});
    await renameIntake(page,'Przykładowy projekt');
    const directory=info.outputPath('NativeSyntheticGame');
    await fs.mkdir(path.join(directory,'save'),{recursive:true});
    await fs.writeFile(path.join(directory,'scene.int'),'scene');
    await fs.writeFile(path.join(directory,'save','slot.sav'),'private save, ignored');
    await fs.writeFile(path.join(directory,'game.exe'),'MZ inert, never executed');
    await page.locator('#np-import-directory').setInputFiles(directory);
    await expect(page.locator('#np-game-enabled')).toBeChecked();
    await expect(page.locator('#np-game-detection-status')).toContainText('Synthetic first');
    await expect(page.locator('#np-btn-next')).toBeEnabled();
    assertLayouts(await measureLayouts(page,info,'native'));
});
