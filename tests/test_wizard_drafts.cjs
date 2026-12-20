const {test} = require('node:test');
const assert = require('node:assert/strict');
const Scope = require('../static/browser-scope.js');
const Drafts = require('../static/wizard-drafts.js');
function fixture() {
    const data = new Map();
    const storage = {getItem:k => data.get(k) ?? null, setItem:(k,v) => data.set(k,v), removeItem:k => data.delete(k)};
    const open = (owner=['installation-a','1']) => Drafts.create({storage, owner, lock:async (_, action) => action(), key:Scope.key(owner,'wizard',1)});
    return {storage, data, open};
}
const draft = extra => {
    const value={...Drafts.empty(), name:'Example', ...extra};
    if(value.finalization && !value.finalization.accessPlan)value.finalization={...value.finalization,accessPlan:{mode:value.access,linkDays:value.linkDays,tunnelRequested:value.tunnelRequested}};
    if(value.finalization)value.finalization={...value.finalization,configuration:{source_locale:value.source_locale,target_locale:value.target_locale,...value.finalization.configuration}};
    return value;
};
const historicalDraft = value => {
    const {source_locale,target_locale,importKinds,graphicsCount,dialogueCount,automation,...old}=value;
    if(old.finalization) {
        const {source_locale,target_locale,...configuration}=old.finalization.configuration;
        old.finalization={...old.finalization,configuration};
    }
    return old;
};
const withoutAutomation=value=>{const {automation,...old}=value;return old;};
const ordinalDraft = extra => {
    const {stage,speakerReview,linkDays,tunnelRequested,...value}=historicalDraft(draft(extra));
    if(value.finalization){const {accessPlan,...intent}=value.finalization;value.finalization=intent;}
    return {...value,step:extra?.step || 1};
};
test('account and installation isolate text and uncertain upload commands', async () => {
    const {open} = fixture(), one = open();
    one.read(); await one.write(draft({uploadId:'a'.repeat(32)}));
    assert.equal(open(['installation-a','2']).read(), null);
    assert.equal(open(['installation-b','1']).read(), null);
    assert.equal(open().read().uploadId, 'a'.repeat(32));
});
test('restoring does not depend on a project folder name', async () => {
    const {open} = fixture(), store = open(); store.read();
    await store.write(draft({projectId:'b'.repeat(32),wizFolder:'Before',stage:'formats'}));
    const saved = store.read(); await store.write({...saved,wizFolder:'After'});
    assert.equal(open().read().projectId,'b'.repeat(32));
});
test('optional game enrichment after glossary survives a wizard resume',async()=>{
    const {open}=fixture(),store=open();store.read();
    await store.write(draft({projectId:'a'.repeat(32),wizFolder:'Game',stage:'enrichment',glossary:[{term:'Moon',trans:'Księżyc'}]}));
    assert.equal(open().read().stage,'enrichment');
    assert.deepEqual(open().read().glossary,[{term:'Moon',trans:'Księżyc'}]);
});

test('file selection is a stable pre-project step and does not imply an accepted import',async()=>{
    const {open}=fixture(),store=open();store.read();
    const value=draft({stage:'files',name:'Prepared project',folder:'generated-folder',mode:'ai',source_locale:'ja',target_locale:'de'});
    await store.write(value);
    assert.deepEqual(open().read(),value);
    assert.equal(open().read().projectId,'');
    assert.equal(open().read().uploadIntent,null);
    assert.deepEqual(open().read().files,[]);
    assert.equal(JSON.parse(store.raw()).version,11);
});

test('version nine resumes accepted or prepared imports in Files without changing commands',async()=>{
    const Assets=require('../static/game-assets.js');
    const variants=[
        {uploadId:'a'.repeat(32),uploadIntent:{name:'Example',folder:'same-folder',sha256:'b'.repeat(64),source_locale:'en',target_locale:'pl',import_kinds:['dialogue','image']}},
        {projectId:'c'.repeat(32),wizFolder:'already-imported',files:['story.json'],dialogueCount:1},
        {pluginDrafts:{game_assets:{data:{...Assets.emptyDraft(),enabled:true,profile_id:'fixture:game',profile_version:'1.0.0'},suggestions:{}}}},
        {pluginDrafts:{game_assets:{data:{...Assets.emptyDraft(),enabled:true,operation_id:'d'.repeat(32),import_id:'d'.repeat(32),state:'preparing',source_locale:'en',target_locale:'pl'},suggestions:{}}}}
    ];
    for(const fields of variants) {
        const {open,data}=fixture(),old=draft(fields);
        const raw=JSON.stringify({version:9,owner:['installation-a','1'],draft:withoutAutomation(old)});
        data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
        const store=open(),migrated=store.read();
        assert.deepEqual(migrated,{...old,stage:'files'});
        assert.equal(store.raw(),raw);
        await store.write(migrated);
        assert.equal(JSON.parse(store.raw()).version,11);
        assert.deepEqual(open().read(),migrated);
    }
});

test('version nine keeps an unselected Start and does not accept a future Files stage',async()=>{
    const {open,data}=fixture(),old=draft({name:'Name only'});
    const raw=JSON.stringify({version:9,owner:['installation-a','1'],draft:withoutAutomation(old)});
    data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    assert.deepEqual(open().read(),old);
    data.set(Scope.key(['installation-a','1'],'wizard',1),JSON.stringify({version:9,owner:['installation-a','1'],draft:{...old,stage:'files'}}));
    assert.throws(()=>open().read(),{draftCode:'invalid'});
});

test('current draft can return to Start while retaining its accepted import identity',async()=>{
    const {open}=fixture(),store=open();store.read();
    const value=draft({stage:'start',projectId:'a'.repeat(32),wizFolder:'Imported',uploadId:'b'.repeat(32),files:['source.json'],dialogueCount:1});
    await store.write(value);
    assert.deepEqual(open().read(),value);
});
test('folder-only identity and historical template alias are not current drafts', async () => {
    const {open} = fixture(), store = open();store.read();
    await assert.rejects(async()=>await store.write(draft({wizFolder:'Guess'})),{draftCode:'invalid'});
    await assert.rejects(async()=>await store.write(draft({template:'old'})),{draftCode:'invalid'});
});
test('malformed, foreign and unknown-version records cannot be overwritten', async () => {
    for (const raw of ['{broken',JSON.stringify({version:99,owner:['installation-a','1'],draft:draft()}),
        JSON.stringify({version:1,owner:['installation-b','1'],draft:draft()})]) {
        const {open,data}=fixture(), store=open();
        data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
        assert.throws(()=>store.read(),{draftCode:'invalid'});
        await assert.rejects(async()=>await store.write(draft()),{draftCode:'changed'});
        assert.equal(store.raw(),raw);
    }
});
test('a delayed tab cannot overwrite or delete a newer draft', async () => {
    const {open}=fixture(), one=open(), two=open(); one.read();await one.write(draft());
    two.read();const snapshot=two.snapshot();await one.write(draft({name:'New'}));
    await assert.rejects(async()=>await two.write(draft({name:'Stale'})),{draftCode:'changed'});
    assert.equal(await two.remove(snapshot),false);assert.equal(open().read().name,'New');
});
test('failed persistence retains the previous command and reports failure', async () => {
    const {open,storage}=fixture(), store=open();store.read();await store.write(draft({uploadId:'c'.repeat(32)}));
    const before=store.raw();storage.setItem=()=>{throw new Error('quota');};
    await assert.rejects(async()=>await store.write(draft({projectId:'d'.repeat(32)})),{draftCode:'storage'});
    assert.equal(store.raw(),before);
});
test('denied read does not become an empty draft', async () => {
    const {open,storage}=fixture();storage.getItem=()=>{throw new Error('denied');};
    assert.throws(()=>open().read(),{draftCode:'storage'});
});
test('explicit historical recovery copies only editable content and preserves evidence', async () => {
    const {open,storage}=fixture();
    const raw=JSON.stringify({name:'Old',folder:'OldFolder',wizFolder:'OldFolder',projectId:'a'.repeat(32),
        uploadId:'b'.repeat(32),configurationRevision:'old',step:6,files:['private.json'],template:'recipe',
        prompt:'Text',glossary:[{term:'a',trans:'b'}],characters:[{name:'c',gender:'N',desc:'d'}]});
    storage.setItem('gtr_wizard_draft',raw);
    const store=open();assert.equal(store.read(),null);
    const recovered=Drafts.recover(store.legacy());await store.write(recovered);
    assert.equal(recovered.stage,'start');assert.equal(recovered.speakerReview,null);assert.equal(recovered.projectId,'');assert.equal(recovered.uploadId,'');
    assert.equal(recovered.configurationRevision,'');assert.deepEqual(recovered.files,[]);
    assert.deepEqual(recovered.templates,['recipe']);assert.equal(recovered.prompt,'Text');
    assert.equal(storage.getItem('gtr_wizard_draft'),raw);
});
test('anonymous or absent host identity cannot share an account namespace', async () => {
    const document = {querySelector:() => ({content:''})};
    assert.throws(()=>Scope.account(document));
    assert.throws(()=>Scope.key(['installation',''],'wizard',1));
});

test('unavailable browser locking never falls back to an unsafe write', async () => {
    const {storage}=fixture(),owner=['installation-a','1'];
    const store=Drafts.create({storage,owner,key:Scope.key(owner,'wizard',1)});store.read();
    await assert.rejects(()=>store.write(draft()),{draftCode:'unavailable'});
    assert.equal(store.raw(),null);
});

test('concurrent writers recheck the snapshot inside the same exclusive lock', async () => {
    const {storage}=fixture(),owner=['installation-a','1'];let tail=Promise.resolve();
    const lock=(_,action)=>{const pending=tail.then(action);tail=pending.catch(()=>{});return pending;};
    const options={storage,owner,key:Scope.key(owner,'wizard',1),lock};
    const one=Drafts.create(options),two=Drafts.create(options);one.read();two.read();
    const results=await Promise.allSettled([one.write(draft({name:'First'})),two.write(draft({name:'Second'}))]);
    assert.equal(results[0].status,'fulfilled');assert.equal(results[1].reason.draftCode,'changed');
    assert.equal(one.read().name,'First');
});

test('content is captured before waiting for another tab to release the lock', async () => {
    const {storage}=fixture(),owner=['installation-a','1'];let release;
    const store=Drafts.create({storage,owner,key:Scope.key(owner,'wizard',1),
        lock:(_,action)=>new Promise(resolve=>{release=()=>resolve(action());})});store.read();
    const source=draft({name:'At click'}),pending=store.write(source);source.name='Later input';
    release();await pending;assert.equal(store.read().name,'At click');
});

test('a current draft defaults to manual translation and private access', async () => {
    const {open}=fixture(),store=open();store.read();await store.write(draft());
    assert.equal(store.read().mode,'manual');assert.equal(store.read().access,'private');
    assert.deepEqual(store.read().members,[]);assert.equal(store.read().stage,'start');assert.equal(store.read().speakerReview,null);
    assert.equal(JSON.parse(store.raw()).version,11);
});
test('version one progress migrates without opting into AI or granting access', async () => {
    const {open,data}=fixture();
    const old=ordinalDraft({step:6,projectId:'b'.repeat(32),uploadId:'c'.repeat(32),wizFolder:'Uploaded',engine:'workbench',prompt:'Existing text'});
    for (const key of ['mode','access','members','uploadIntent','finalization','storyContext','enrichmentBaseline','migrationReview','pluginDrafts']) delete old[key];
    const raw=JSON.stringify({version:1,owner:['installation-a','1'],draft:old});
    data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    const store=open(),saved=store.read();
    assert.equal(saved.stage,'review');assert.equal(saved.speakerReview,null);assert.equal(saved.mode,'manual');assert.equal(saved.access,'private');
    assert.equal(saved.engine,'workbench');assert.equal(saved.prompt,'Existing text');
    assert.equal(saved.projectId,old.projectId);assert.equal(saved.uploadId,old.uploadId);
    assert.equal(saved.migrationReview,true);
    assert.equal(store.raw(),raw);await store.write(saved);assert.equal(JSON.parse(store.raw()).version,11);
});
test('drafts reject invalid modes, access grants, roles and finalization evidence', async () => {
    for (const fields of [{mode:'public'},{access:'everyone'},{step:4},{members:[{id:2,roles:[]}]},
        {members:[{id:2,roles:['admin']}]},{members:[{id:2,roles:['translator']},{id:2,roles:['editor']}]},
        {uploadIntent:{name:'Name',folder:'Folder',sha256:'a'.repeat(64)}},
        {finalization:{stage:'access',revision:'bad',configuration:{},members:[]}}]) {
        const store=fixture().open();store.read();await assert.rejects(()=>store.write(draft(fields)),{draftCode:'invalid'});
    }
});
test('an unfinished access plan survives recovery as the same immutable intent', async () => {
    const {open}=fixture(),store=open();store.read();
    const value=draft({mode:'ai',stage:'review',projectId:'d'.repeat(32),configurationRevision:'e'.repeat(64),access:'team',members:[{id:2,roles:['editor']}],
        finalization:{stage:'access',revision:'e'.repeat(64),members:[{id:2,roles:['editor']}],configuration:{templates:['fixture'],engine:'workbench',prompt:'Instructions',prompt_mode:'custom',glossary:[],characters:[],story_context:''}}});
    await store.write(value);value.finalization.members[0].roles=['translator'];
    const restored=open().read();assert.equal(restored.finalization.stage,'access');
    assert.deepEqual(restored.finalization.members,[{id:2,roles:['editor']}]);
    assert.equal(restored.finalization.configuration.prompt,'Instructions');
});

test('version two migration preserves text and pending intent but requires explicit server review',async()=>{
    const {open,data}=fixture(),old=ordinalDraft({step:3,projectId:'a'.repeat(32),configurationRevision:'b'.repeat(64),
        characters:[{name:'Old name',gender:'N',desc:'Saved local context'}],
        finalization:{stage:'configuration',revision:'b'.repeat(64),members:[],configuration:{templates:['fixture'],engine:'',prompt:'',prompt_mode:'default',glossary:[],characters:[{name:'Old name',gender:'N',desc:'Saved local context'}]}}});
    for(const key of ['storyContext','enrichmentBaseline','migrationReview','pluginDrafts']) delete old[key];
    const raw=JSON.stringify({version:2,owner:['installation-a','1'],draft:old});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    const store=open(),migrated=store.read();
    assert.equal(migrated.migrationReview,true);assert.equal(migrated.finalization,null);
    assert.equal(migrated.characters[0].desc,'Saved local context');assert.match(migrated.characters[0].id,/^[a-f0-9]{32}$/);
    assert.equal(migrated.stage,'formats');assert.equal(migrated.speakerReview,null);
    assert.equal(store.raw(),raw);await store.write(migrated);assert.equal(JSON.parse(store.raw()).version,11);
});
test('canonical drafts preserve approved speaker links aliases source identities and story context',async()=>{
    const {open}=fixture(),store=open();store.read();
    const character=Drafts.newCharacter({name:'Alice',aliases:['アリス'],speakers:['Speaker 1'],external_refs:[{namespace:'vndb',id:'c1'}]});
    await store.write(draft({characters:[character],storyContext:'Approved background',enrichmentBaseline:{characters:[character],glossary:[],storyContext:'Approved background'}}));
    const restored=open().read();assert.deepEqual(restored.characters,[character]);assert.equal(restored.storyContext,'Approved background');
    assert.deepEqual(restored.enrichmentBaseline.characters,[character]);assert.equal(restored.migrationReview,false);
});

test('version three migrates its ordinal stage and preserves canonical identities and pending commands',async()=>{
    const {open,data}=fixture(),old=ordinalDraft({name:'Keep me',projectId:'a'.repeat(32),wizFolder:'Uploaded',step:2});
    delete old.pluginDrafts;
    const raw=JSON.stringify({version:3,owner:['installation-a','1'],draft:old});
    data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    const store=open(),current=store.read();
    const {step,...content}=old;
    assert.deepEqual(current,{...content,automation:Drafts.empty().automation,source_locale:'en',target_locale:'pl',importKinds:['dialogue','image'],graphicsCount:0,dialogueCount:0,stage:'formats',speakerReview:null,pluginDrafts:{},linkDays:30,tunnelRequested:false});assert.equal(store.raw(),raw);
    await store.write(current);assert.equal(JSON.parse(store.raw()).version,11);
});

test('plugin preparation lives in the same account-scoped draft and rejects oversized or invalid entries',async()=>{
    const {open}=fixture(),store=open();store.read();
    const pluginDrafts={vndb:{data:{lookup_id:'b'.repeat(32),projectId:null,completed:false},suggestions:{name:'Imported title',prompt:'Draft instructions'}}};
    await store.write(draft({pluginDrafts}));
    assert.deepEqual(open().read().pluginDrafts,pluginDrafts);
    assert.equal(open(['installation-a','2']).read(),null);
    for(const bad of [{vndb:{data:[],suggestions:{}}},{vndb:{data:{text:'ą'.repeat(140000)},suggestions:{}}},
        {vndb:{data:{},suggestions:{folder:'not editable'}}},{'bad.id':{data:{},suggestions:{}}}]) {
        await assert.rejects(()=>store.write(draft({pluginDrafts:bad})),{draftCode:'invalid'});
    }
    assert.deepEqual(open().read().pluginDrafts,pluginDrafts);
});

test('stable mapping progress preserves exact approved bindings and source review after reopening',async()=>{
    const {open}=fixture(),store=open();store.read();
    const character=Drafts.newCharacter({name:'Alice',speakers:['  source Alice  ',''],aliases:['アリス'],external_refs:[{namespace:'vndb',id:'c1'}]});
    const value=draft({projectId:'a'.repeat(32),stage:'mapping',characters:[character],templates:['dialogue'],
        speakerReview:{recipeNames:['dialogue'],sourceRevision:'b'.repeat(64)}});
    await store.write(value);value.characters[0].speakers=[];value.speakerReview.recipeNames.push('later');
    const restored=open().read();assert.equal(restored.stage,'mapping');assert.deepEqual(restored.characters[0].speakers,['  source Alice  ','']);
    assert.deepEqual(restored.speakerReview,{recipeNames:['dialogue'],sourceRevision:'b'.repeat(64)});
    assert.equal(Object.hasOwn(restored,'step'),false);
});

test('current stages and speaker review reject inconsistent identity, mode and unknown fields',async()=>{
    const character=Drafts.newCharacter({name:'Alice'}),projectId='a'.repeat(32);
    for(const fields of [{stage:'other'},{stage:'formats'},{projectId,stage:'mapping'},
        {stage:'mapping',characters:[character]},{projectId,stage:'ai',mode:'manual'},
        {speakerReview:{recipeNames:[],sourceRevision:'b'.repeat(64)}},
        {speakerReview:{recipeNames:['dialogue','dialogue'],sourceRevision:'b'.repeat(64)}},
        {speakerReview:{recipeNames:[' '],sourceRevision:'b'.repeat(64)}},
        {speakerReview:{recipeNames:[1],sourceRevision:'b'.repeat(64)}},
        {speakerReview:{recipeNames:['dialogue'],sourceRevision:'bad'}},
        {speakerReview:{recipeNames:['dialogue'],sourceRevision:'b'.repeat(64),extra:true}},
        {step:1},{unused:true}]) {
        const store=fixture().open();store.read();await assert.rejects(()=>store.write(draft(fields)),{draftCode:'invalid'});
    }
});

test('version four positions migrate once and later character drafts return to format review',async()=>{
    const character=Drafts.newCharacter({name:'Alice',speakers:['source Alice'],external_refs:[{namespace:'vndb',id:'c1'}]});
    for(const mode of ['manual','ai']) {
        const stages=mode==='ai'?['start','formats','ai','review']:['start','formats','review'];
        for(const [index,stage] of stages.entries())for(const withCharacters of [false,true]) {
            const {open,data}=fixture();
            const old=ordinalDraft({step:index+1,mode,projectId:'a'.repeat(32),characters:withCharacters?[character]:[],
                pluginDrafts:{vndb:{data:{completed:true,projectId:'a'.repeat(32)},suggestions:{prompt:'Prepared instructions'}}}});
            const raw=JSON.stringify({version:4,owner:['installation-a','1'],draft:old});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
            const store=open(),migrated=store.read();
            assert.equal(migrated.stage,withCharacters && ['ai','review'].includes(stage)?'formats':stage==='start'?'files':stage);
            assert.equal(migrated.speakerReview,null);assert.deepEqual(migrated.characters,old.characters);
            assert.deepEqual(migrated.pluginDrafts,old.pluginDrafts);assert.equal(store.raw(),raw);
            await store.write(migrated);assert.equal(JSON.parse(store.raw()).version,11);assert.deepEqual(open().read(),migrated);
        }
    }
});

test('version four retired finalization preserves its raw evidence and requires a fresh review',async()=>{
    const character=Drafts.newCharacter({name:'Alice',speakers:['source Alice'],external_refs:[{namespace:'vndb',id:'c1'}]});
    for(const stage of ['configuration','access','finalize']) {
        const {open,data}=fixture(),old=ordinalDraft({mode:'ai',step:4,projectId:'a'.repeat(32),characters:[character],
            finalization:{stage,revision:'b'.repeat(64),members:[],configuration:{templates:['fixture'],engine:'workbench',prompt:'Approved instructions',prompt_mode:'custom',glossary:[],characters:[character],story_context:'Context'}}});
        const raw=JSON.stringify({version:4,owner:['installation-a','1'],draft:old});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
        const store=open(),migrated=store.read();assert.equal(migrated.stage,'formats');assert.equal(migrated.finalization,null);assert.equal(migrated.migrationReview,true);
        assert.deepEqual(migrated.characters,old.characters);assert.equal(store.raw(),raw);
        await store.write(migrated);assert.equal(open().read().finalization,null);
    }
});

test('legacy migrations validate original shapes and positions before transforming progress',()=>{
    const foreignRecords=[];
    for(const version of [1,2,3,4]) {
        const old=ordinalDraft({projectId:'a'.repeat(32)});
        if(version<=2)for(const key of ['storyContext','enrichmentBaseline','migrationReview','pluginDrafts'])delete old[key];
        if(version===1)for(const key of ['mode','access','members','uploadIntent','finalization'])delete old[key];
        if(version===3)delete old.pluginDrafts;
        foreignRecords.push({version,draft:{...old,foreign:true}},{version,draft:{...old,stage:'start'}},
            {version,draft:{...old,speakerReview:null}},{version,draft:{...old,step:0}},
            {version,draft:{...old,step:version===1?7:5}},{version,draft:{...old,name:42}});
        const missing={...old};delete missing.name;foreignRecords.push({version,draft:missing});
    }
    for(const value of foreignRecords) {
        const {open,data}=fixture(),raw=JSON.stringify({...value,owner:['installation-a','1']});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
        const store=open();assert.throws(()=>store.read(),{draftCode:'invalid'});assert.equal(store.raw(),raw);
    }
});

test('finalization commands cannot be stored on the conditional mapping stage',async()=>{
    const store=fixture().open();store.read();
    const character=Drafts.newCharacter({name:'Alice'});
    await assert.rejects(()=>store.write(draft({stage:'mapping',projectId:'a'.repeat(32),characters:[character],
        finalization:{stage:'configuration',revision:'b'.repeat(64),members:[],configuration:{templates:['fixture'],engine:'',prompt:'',prompt_mode:'default',glossary:[],characters:[character],story_context:''}}})),{draftCode:'invalid'});
});

test('translation instructions restore as a stable AI-only step and reject credentials in durable state',async()=>{
    const store=fixture().open();store.read();
    await store.write(draft({mode:'ai',stage:'prompt',projectId:'a'.repeat(32),prompt:'Project instructions'}));
    assert.equal(store.read().stage,'prompt');assert.equal(store.read().prompt,'Project instructions');
    await assert.rejects(()=>store.write(draft({mode:'manual',stage:'prompt',projectId:'a'.repeat(32)})),{draftCode:'invalid'});
    await assert.rejects(()=>store.write(draft({password:'never persisted'})),{draftCode:'invalid'});
});

test('glossary and AI character steps restore canonical records with imported identities and bindings',async()=>{
    const character=Drafts.newCharacter({name:'Imported Alice',gender:'F',desc:'Precise speech',aliases:['アリス'],speakers:['Alice'],external_refs:[{namespace:'vndb',id:'c1'}]});
    for(const stage of ['glossary','characters']) {
        const {open}=fixture(),store=open();store.read();
        const value=draft({mode:'ai',projectId:'a'.repeat(32),stage,characters:[character],glossary:[{term:'Island',trans:'Wyspa'}],storyContext:'Approved VNDB context'});
        await store.write(value);
        assert.deepEqual(open().read(),value);
        assert.equal(Object.hasOwn(open().read(),'step'),false);
    }
    const store=fixture().open();store.read();
    await store.write(draft({mode:'manual',projectId:'a'.repeat(32),stage:'glossary',glossary:[{term:'Island',trans:'Wyspa'}]}));
    assert.equal(store.read().stage,'glossary');
    await assert.rejects(()=>store.write(draft({mode:'manual',projectId:'a'.repeat(32),stage:'characters'})),{draftCode:'invalid'});
    await assert.rejects(()=>store.write(draft({stage:'glossary'})),{draftCode:'invalid'});
});

test('link access persists only public preferences and freezes them with finalization',async()=>{
    const {open}=fixture(),store=open();store.read();
    const value=draft({stage:'review',projectId:'a'.repeat(32),access:'link',linkDays:7,tunnelRequested:true,
        finalization:{stage:'finalize',revision:'b'.repeat(64),members:[],configuration:{templates:['fixture'],engine:'',prompt:'',prompt_mode:'default',glossary:[],characters:[],story_context:''}}});
    await store.write(value);value.finalization.accessPlan.linkDays=90;
    const restored=open().read();
    assert.equal(restored.access,'link');assert.equal(restored.linkDays,7);assert.equal(restored.tunnelRequested,true);
    assert.deepEqual(restored.finalization.accessPlan,{mode:'link',linkDays:7,tunnelRequested:true});
    for(const fields of [{linkDays:1},{linkDays:'7'},{tunnelRequested:'yes'},{access:'private',tunnelRequested:true},
        {token:'s'.repeat(43)},{resultUrl:'https://fixture.trycloudflare.com/#token=secret'},
        {finalization:{...restored.finalization,accessPlan:{mode:'link',linkDays:90,tunnelRequested:true}}},
        {finalization:{...restored.finalization,accessPlan:{...restored.finalization.accessPlan,token:'secret'}}}]) {
        await assert.rejects(()=>store.write({...restored,...fields}),{draftCode:'invalid'});
    }
    assert.deepEqual(open().read(),restored);
});

test('version five named stages migrate without selecting link access or opening a tunnel',async()=>{
    for(const stage of ['formats','glossary','characters','mapping','prompt','review']) {
        const {open,data}=fixture(),character=Drafts.newCharacter({name:'Preserved character'});
        const {linkDays,tunnelRequested,...old}=historicalDraft(draft({mode:'ai',stage,projectId:'a'.repeat(32),access:'team',members:[{id:2,roles:['proofreader']}],characters:[character]}));
        const raw=JSON.stringify({version:5,owner:['installation-a','1'],draft:old});
        data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
        const store=open(),migrated=store.read();
        assert.equal(migrated.stage,stage);assert.equal(migrated.access,'team');assert.equal(migrated.linkDays,30);assert.equal(migrated.tunnelRequested,false);
        assert.deepEqual(migrated.members,old.members);assert.deepEqual(migrated.characters,old.characters);assert.equal(store.raw(),raw);
        await store.write(migrated);assert.equal(JSON.parse(store.raw()).version,11);
    }
});

test('version five finalization requires review and rejects invented sharing fields',()=>{
    const {linkDays,tunnelRequested,...old}=historicalDraft(draft({stage:'review',projectId:'a'.repeat(32),access:'team',members:[{id:2,roles:['editor']}],
        finalization:{stage:'access',revision:'b'.repeat(64),members:[{id:2,roles:['editor']}],configuration:{templates:['fixture'],engine:'',prompt:'',prompt_mode:'default',glossary:[],characters:[],story_context:''}}}));
    delete old.finalization.accessPlan;
    const read=value=>{const {open,data}=fixture();data.set(Scope.key(['installation-a','1'],'wizard',1),JSON.stringify({version:5,owner:['installation-a','1'],draft:value}));return open().read();};
    const migrated=read(old);assert.equal(migrated.finalization,null);assert.equal(migrated.migrationReview,true);assert.equal(migrated.stage,'formats');
    for(const value of [{...old,access:'link'},{...old,linkDays:7},{...old,tunnelRequested:true},
        {...old,finalization:{...old.finalization,accessPlan:{mode:'link',linkDays:7,tunnelRequested:true}}}])assert.throws(()=>read(value),{draftCode:'invalid'});
});


test('version six prompt commands retain their raw evidence and recover only editable data',async()=>{
    const {open,data}=fixture(),value=historicalDraft(draft({mode:'ai',stage:'review',projectId:'a'.repeat(32),prompt:'Newer unsent project instructions',
        finalization:{stage:'configuration',revision:'b'.repeat(64),members:[],configuration:{templates:['fixture'],engine:'workbench',prompt:'Old sent intent',prompt_mode:'custom',glossary:[],characters:[],story_context:''}}}));
    value.finalization.configuration.prompt_preset=value.finalization.configuration.prompt_mode;delete value.finalization.configuration.prompt_mode;
    const raw=JSON.stringify({version:6,owner:['installation-a','1'],draft:value});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    const store=open(),recovered=store.read();
    assert.equal(recovered.prompt,'Newer unsent project instructions');assert.equal(recovered.finalization,null);
    assert.equal(recovered.stage,'formats');assert.equal(recovered.migrationReview,true);assert.equal(store.raw(),raw);
    await store.write(recovered);assert.equal(JSON.parse(store.raw()).version,11);assert.equal(open().read().prompt,recovered.prompt);
});

test('language pairs default to English and Polish and preserve canonical regional and uncommon tags',async()=>{
    const {open}=fixture(),store=open();store.read();await store.write(draft());
    assert.equal(open().read().source_locale,'en');assert.equal(open().read().target_locale,'pl');
    for(const [source_locale,target_locale] of [['ja','de'],['sr-Latn','pt-BR'],['ace','haw'],['zh-Hant-TW','en-001'],['en-Ab1C','en-1Abc']]) {
        await store.write(draft({source_locale,target_locale}));
        assert.equal(open().read().source_locale,source_locale);assert.equal(open().read().target_locale,target_locale);
    }
    for(const value of ['',null,'EN','pt-br','zh-hant','en_US','en-','english toolong','en-abcdefghi']) {
        await assert.rejects(()=>store.write(draft({source_locale:value})),{draftCode:'invalid'});
        await assert.rejects(()=>store.write(draft({target_locale:value})),{draftCode:'invalid'});
    }
});

test('finalization freezes the selected language pair with the configuration CAS intent',async()=>{
    const {open}=fixture(),store=open();store.read();
    const value=draft({mode:'ai',stage:'review',projectId:'a'.repeat(32),source_locale:'ja',target_locale:'pt-BR',
        finalization:{stage:'configuration',revision:'b'.repeat(64),members:[],configuration:{templates:['fixture'],engine:'workbench',prompt:'',prompt_mode:'default',glossary:[],characters:[],story_context:''}}});
    await store.write(value);value.finalization.configuration.target_locale='de';
    assert.equal(open().read().finalization.configuration.source_locale,'ja');assert.equal(open().read().finalization.configuration.target_locale,'pt-BR');
    const invalid=structuredClone(open().read());delete invalid.finalization.configuration.source_locale;
    await assert.rejects(()=>store.write(invalid),{draftCode:'invalid'});
});

test('version seven editable drafts retain progress and context while adding the language defaults',async()=>{
    for(const stage of ['start','formats','glossary','characters','ai','prompt','review']) {
        const {open,data}=fixture(),value=historicalDraft(draft({mode:'ai',stage,projectId:'a'.repeat(32),prompt:'Keep these instructions',glossary:[{term:'Home',trans:'Dom'}]}));
        const raw=JSON.stringify({version:7,owner:['installation-a','1'],draft:value});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
        const store=open(),recovered=store.read();
        assert.equal(store.requiresLanguagePairRefresh(),true);
        assert.equal(recovered.stage,stage==='start'?'files':stage);assert.equal(recovered.source_locale,'en');assert.equal(recovered.target_locale,'pl');
        assert.equal(recovered.prompt,value.prompt);assert.deepEqual(recovered.glossary,value.glossary);assert.equal(store.raw(),raw);
        await store.write(recovered);assert.equal(JSON.parse(store.raw()).version,11);assert.equal(store.requiresLanguagePairRefresh(),false);
    }
});

test('version seven pending commands preserve their evidence and require review without replay',async()=>{
    for(const stage of ['configuration','access','finalize']) {
        const {open,data}=fixture(),value=historicalDraft(draft({mode:'ai',stage:'review',projectId:'a'.repeat(32),prompt:'Unsent local instructions',
            finalization:{stage,revision:'b'.repeat(64),members:[],configuration:{templates:['fixture'],engine:'workbench',prompt:'Old sent instructions',prompt_mode:'custom',glossary:[],characters:[],story_context:''}}}));
        const raw=JSON.stringify({version:7,owner:['installation-a','1'],draft:value});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
        const store=open(),recovered=store.read();
        assert.equal(recovered.finalization,null);assert.equal(recovered.stage,'formats');assert.equal(recovered.migrationReview,true);
        assert.equal(recovered.prompt,'Unsent local instructions');assert.equal(store.raw(),raw);
        await store.write(recovered);assert.equal(open().read().finalization,null);
        const foreign={...value,source_locale:'ja'};
        const other=fixture();other.data.set(Scope.key(['installation-a','1'],'wizard',1),JSON.stringify({version:7,owner:['installation-a','1'],draft:foreign}));
        assert.throws(()=>other.open().read(),{draftCode:'invalid'});
    }
});

test('new import scope defaults to both and rejects empty duplicate or foreign categories',async()=>{
    assert.deepEqual(Drafts.empty().importKinds,['dialogue','image']);
    for(const importKinds of [[],['image','dialogue'],['dialogue','dialogue'],['graphics'],null]) {
        const store=fixture().open();store.read();
        await assert.rejects(()=>store.write(draft({importKinds})),{draftCode:'invalid'});
    }
    const {open}=fixture(),store=open();store.read();
    await store.write(draft({importKinds:['image']}));
    assert.deepEqual(open().read().importKinds,['image']);
    await assert.rejects(()=>store.write(draft({graphicsCount:1})),{draftCode:'invalid'});
});

test('ordinary import retry freezes scope and both initial image language fields',async()=>{
    const {open}=fixture(),store=open();store.read();
    const value=draft({importKinds:['image'],source_locale:'ja',target_locale:'pt-BR',uploadId:'a'.repeat(32),
        uploadIntent:{name:'Game',folder:'game',sha256:'b'.repeat(64),import_kinds:['image'],source_locale:'ja',target_locale:'pt-BR'}});
    await store.write(value);
    assert.deepEqual(open().read().uploadIntent.import_kinds,['image']);
    for(const changed of [{importKinds:['dialogue','image']},{source_locale:'en'},{target_locale:'de'}])
        await assert.rejects(()=>store.write({...value,...changed}),{draftCode:'invalid'});
});

test('ordinary image-only publication allows empty dialogue recipes only with an imported image and project identity',async()=>{
    const {open}=fixture(),store=open();store.read();
    const value=draft({stage:'review',projectId:'a'.repeat(32),importKinds:['image'],graphicsCount:2,
        finalization:{stage:'configuration',revision:'b'.repeat(64),members:[],configuration:{templates:[],engine:'',prompt:'',prompt_mode:'default',glossary:[],characters:[],story_context:''}}});
    await store.write(value);assert.deepEqual(open().read().finalization.configuration.templates,[]);
    for(const changed of [{graphicsCount:0},{importKinds:['dialogue']},{dialogueCount:1},{graphicsCount:-1},{projectId:''}])
        await assert.rejects(()=>store.write({...value,...changed}),{draftCode:'invalid'});
});

test('version eight ordinary upload keeps its historical text-only en/pl request rather than opting into graphics',async()=>{
    const {open,data}=fixture();
    const {importKinds,graphicsCount,dialogueCount,...old}=draft({source_locale:'ja',target_locale:'de',uploadId:'a'.repeat(32),
        uploadIntent:{name:'Game',folder:'game',sha256:'b'.repeat(64)}});
    const raw=JSON.stringify({version:8,owner:['installation-a','1'],draft:withoutAutomation(old)});
    data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    const store=open(),migrated=store.read();
    assert.deepEqual(migrated.importKinds,['dialogue']);
    assert.deepEqual(migrated.uploadIntent,{...old.uploadIntent,import_kinds:['dialogue'],source_locale:'en',target_locale:'pl'});
    assert.equal(migrated.source_locale,'en');assert.equal(migrated.target_locale,'pl');
    assert.equal(store.raw(),raw);await store.write(migrated);assert.equal(JSON.parse(store.raw()).version,11);
});

test('version eight native preparation migrates once to the same both scope without changing its operation or source metadata',async()=>{
    const Assets=require('../static/game-assets.js'),{open,data}=fixture();
    const {import_kinds,...oldNative}={...Assets.emptyDraft(),enabled:true,operation_id:'a'.repeat(32),import_id:'a'.repeat(32),
        name:'Game',folder:'game',profile_id:'fixture:game',profile_version:'1.0.0',source_locale:'ja',target_locale:'de',
        state:'ready',files:[{name:'scene.int',size:10,last_modified:0}],inspection:{dialogue:0,image:2}};
    oldNative.schema_version=2;
    const {importKinds,graphicsCount,dialogueCount,...old}=draft({stage:'glossary',projectId:'b'.repeat(32),source_locale:'ja',target_locale:'de',
        pluginDrafts:{game_assets:{data:oldNative,suggestions:{}}}});
    const raw=JSON.stringify({version:8,owner:['installation-a','1'],draft:withoutAutomation(old)});
    data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    const store=open(),migrated=store.read(),native=migrated.pluginDrafts.game_assets.data;
    assert.equal(native.schema_version,3);assert.deepEqual(native.import_kinds,['dialogue','image']);
    assert.equal(native.operation_id,oldNative.operation_id);assert.deepEqual(native.files,oldNative.files);
    assert.equal(migrated.graphicsCount,2);assert(Assets.validDraft(native));assert.equal(store.raw(),raw);
    await store.write(migrated);assert.deepEqual(open().read(),migrated);
});


test('version ten AI drafts migrate to assisted without acquiring autonomous consent',async()=>{
    const {open,data}=fixture(),old=withoutAutomation(draft({mode:'ai',engine:'workbench'}));
    const raw=JSON.stringify({version:10,owner:['installation-a','1'],draft:old});data.set(Scope.key(['installation-a','1'],'wizard',1),raw);
    const store=open(),current=store.read();assert.deepEqual(current.automation,Drafts.empty().automation);assert.equal(current.mode,'ai');assert.equal(store.raw(),raw);
    await store.write(current);assert.equal(JSON.parse(store.raw()).version,11);
});
test('old versions cannot smuggle an autonomous start or credentials through migration',()=>{
    for(const version of [9,10]){
        const {open,data}=fixture();const raw=JSON.stringify({version,owner:['installation-a','1'],draft:draft({mode:'ai',automation:{mode:'madman',plan:null,operation_id:'a'.repeat(32),run_id:''}})});
        data.set(Scope.key(['installation-a','1'],'wizard',1),raw);assert.throws(()=>open().read(),{draftCode:'invalid'});assert.equal(data.values().next().value,raw);
    }
});
test('Madman intent survives reload but does not accept keys or a run without its start receipt',async()=>{
    const {defaults}=require('../static/project-automation.js');const {open}=fixture(),store=open();store.read();
    const desired=draft({mode:'ai',automation:{mode:'madman',plan:{...defaults},operation_id:'a'.repeat(32),run_id:'b'.repeat(32)}});await store.write(desired);assert.deepEqual(open().read().automation,desired.automation);
    for(const automation of [{...desired.automation,operation_id:''},{...desired.automation,plan:{...defaults,api_key:'secret'}},{...desired.automation,plan:{...defaults,max_turns:0}},{...desired.automation,plan:{...defaults,strict_cost:'false'}}])await assert.rejects(()=>store.write({...desired,automation}),{draftCode:'invalid'});
});
