'use strict';
// Projection fixtures correlate actual disposable source-import projects with
// browser drafts. No native archive, executable, production data or AI is used.
const {test,expect}=require('./editor_ui_public.cjs');
const {handleDialogs}=require('./confirmation_ui_helpers.cjs');
const {randomUUID}=require('node:crypto');
const Assets=require('../static/game-assets.js');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const identity=()=>randomUUID().replaceAll('-','');
const zip=Buffer.from('UEsDBBQAAAAAAJhyNl2fF+wwKQAAACkAAAANAAAAZGlhbG9ndWUuanNvbnsiZW50cmllcyI6W3siaWQiOiJvbmUiLCJ0ZXh0IjoiSGVsbG8ifV19UEsBAhQAFAAAAAAAmHI2XZ8X7DApAAAAKQAAAA0AAAAAAAAAAAAAAIABAAAAAGRpYWxvZ3VlLmpzb25QSwUGAAAAAAEAAQA7AAAAVAAAAAAA','base64');
const profile={profile_id:'fixture:draft-identity',version:'1.0.0',name:'Synthetic draft identity',
    engine:'Inert fixture',edition:'UI projection only',sources:[{name:'scene.int',sha256:'a'.repeat(64)}],
    availability:{read:true,write:true}};

async function setup(page,kind,{different=false,bound=false}={}){
    const errors=[],dialogs=[],resumeCommands=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
    await page.route('**/api/v1/game-assets/profiles',route=>route.fulfill({json:{items:[profile]}}));
    await handleDialogs(page,async dialog=>{dialogs.push(dialog.message());await dialog.accept();});
    await page.goto(origin+'/__fixture_login');await page.goto(origin+'/');
    const operation=identity();
    const project=await page.evaluate(async({bytes,operation})=>{
        const form=new FormData();form.set('name','test');form.set('folder','DraftIdentity-'+crypto.randomUUID().replaceAll('-',''));
        form.set('upload_id',operation);form.set('source_locale','en');form.set('target_locale','pl');
        form.set('file',new Blob([new Uint8Array(bytes)],{type:'application/zip'}),'synthetic.zip');
        return (await scriptNekoApi.request('/api/v1/projects/imports',{method:'POST',body:form})).project;
    },{bytes:[...zip],operation});
    expect(project.status).toBe('draft');
    const localOperation=different?identity():operation;
    const native={...Assets.emptyDraft(),enabled:true,profile_id:profile.profile_id,profile_version:profile.version,
        operation_id:localOperation,import_id:localOperation,name:'test',folder:project.folder,
        source_locale:'en',target_locale:'pl',files:[{name:'scene.int',size:5,last_modified:0}],state:'preparing'};
    expect(Assets.validDraft(native)).toBe(true);
    await page.evaluate(async({kind,project,operation,native,bound})=>{
        const store=createWizardDraftStore();store.read();
        const draft={...ScriptNekoWizardDrafts.empty(),name:'test',folder:project.folder,stage:'files'};
        if(bound){
            const configuration=await scriptNekoApi.request('/api/v1/projects/'+project.id+'/configuration');
            // resolveWizardProject saves the configuration baseline together with its revision.
            Object.assign(draft,{projectId:project.id,wizFolder:project.folder,stage:'formats',files:['dialogue.json'],
                configurationRevision:configuration.revision,
                enrichmentBaseline:{characters:configuration.characters,glossary:configuration.glossary,storyContext:configuration.story_context}});
        }else if(kind==='native')draft.pluginDrafts={game_assets:{data:native,suggestions:{}}};
        else Object.assign(draft,{uploadId:operation,uploadIntent:{name:'test',folder:project.folder,sha256:'b'.repeat(64),source_locale:'en',target_locale:'pl',import_kinds:['dialogue','image']}});
        await store.write(draft);
    },{kind,project,operation:localOperation,native,bound});
    await page.route('**/api/v1/dashboard',async route=>{
        const response=await route.fetch(),body=await response.json(),actual=body.projects[project.id];
        expect(actual.status).toBe('draft');
        // Only this synthetic project is displayed. For native correlation the
        // server projection is mocked; its actual stored sources stay ordinary.
        body.projects={[project.id]:{...actual,draft_import:{kind,operation_id:operation}}};
        await route.fulfill({response,json:body});
    });
    await page.reload();
    const scans=[];
    page.on('request',request=>{
        // An Engine.IO polling client may still be connecting after reload.
        // Exclude only the Socket.IO CONNECT packet, never event payloads
        // or a command to an import endpoint.
        const url=new URL(request.url());
        if(request.method()==='POST' && url.origin===origin && url.pathname==='/socket.io/'
            && url.searchParams.get('transport')==='polling' && url.searchParams.get('EIO')==='4'
            && request.postData()==='40')return;
        // The unbound Files screen may inspect the disposable local library.
        // Verify this read separately from commands that would restart an import.
        if(kind==='sources' && !bound && request.method()==='POST'
            && request.url()===origin+'/api/v1/local-game-library/scan'
            && request.headers()['content-type']==='application/json' && request.postData()==='{}'){
            scans.push(request);
            return;
        }
        if(!['GET','HEAD','OPTIONS'].includes(request.method()))resumeCommands.push(new URL(request.url()).pathname);
    });
    return {errors,dialogs,resumeCommands,project,localOperation,scans};
}

for(const kind of ['native','sources'])test('one pending '+kind+' import shows one draft card and resumes its local Files step',async({page})=>{
    const {errors,dialogs,resumeCommands,localOperation,scans}=await setup(page,kind);
    const cards=page.locator('#projects-container .draft-section');
    await expect(cards).toHaveCount(1);await expect(cards.first()).toContainText('test');
    await cards.locator('[data-project-action="resume-draft"]').click();
    await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
    await expect(page.locator('#np-step-10')).toBeVisible();await expect(page.locator('#np-name')).toHaveValue('test');
    const resumed=await page.evaluate(()=>createWizardDraftStore().read());
    expect(resumed.projectId).toBe('');expect(resumed.stage).toBe('files');
    if(kind==='native')expect(resumed.pluginDrafts.game_assets.data.operation_id).toBe(localOperation);
    else {expect(resumed.uploadId).toBe(localOperation);expect(resumed.uploadIntent.sha256).toBe('b'.repeat(64));}
    expect(scans.length).toBeLessThanOrEqual(1);
    for(const request of scans){
        const response=await request.response();
        expect(response?.status()).toBe(200);
        expect((await response.json()).success).toBe(true);
    }
    expect(dialogs).toEqual([]);expect(resumeCommands).toEqual([]);expect(errors).toEqual([]);
});

test('different import identities retain both same-name same-folder drafts',async({page})=>{
    const {errors,project}=await setup(page,'native',{different:true});
    const cards=page.locator('#projects-container .draft-section');
    await expect(cards).toHaveCount(2);
    expect(await cards.locator('.project-name').allTextContents()).toEqual(['📝 test','📝 test']);
    expect(await cards.evaluateAll(nodes=>nodes.map(node=>node.dataset.folder))).toEqual([project.folder,'']);
    expect(errors).toEqual([]);
});

test('an acknowledged canonical project ID keeps the existing one-card draft behavior',async({page})=>{
    const {errors,dialogs,resumeCommands,project}=await setup(page,'sources',{bound:true});
    const cards=page.locator('#projects-container .draft-section');await expect(cards).toHaveCount(1);
    await cards.locator('[data-project-action="resume-draft"]').click();
    await expect(page.locator('#new-project-wizard')).toHaveClass(/active/);
    await expect(page.locator('#new-project-wizard')).toHaveAttribute('aria-busy','false');
    await expect(page.locator('#np-step-2')).toBeVisible();
    expect(await page.evaluate(()=>createWizardDraftStore().read())).toMatchObject({projectId:project.id,stage:'formats'});
    expect(dialogs).toEqual([]);expect(resumeCommands).toEqual([]);expect(errors).toEqual([]);
});
