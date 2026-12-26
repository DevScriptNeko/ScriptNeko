'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Assets=require('../static/game-assets.js');
const id='a'.repeat(32),selection='b'.repeat(32);
const plan=()=>({selection_id:selection,operation_id:id,name:'Synthetic game',folder:'synthetic-game',
    source_locale:'en',target_locale:'pl',import_kinds:['dialogue','image']});
const upload=()=>({part_size:8388608,total_bytes:5,received_bytes:0,sealed:false,
    sources:[{name:'scene.int',size:5,received_bytes:0,parts:[]}]});
const receipt=(state='ready')=>({success:true,import_id:id,kind:'import',state,can_cancel:['receiving','preparing'].includes(state),revision:1,
    source_transport:'library',source_locale:'en',target_locale:'pl',import_kinds:['dialogue','image'],requires_upload:false,
    upload:upload(),project:state==='ready'?{id:'c'.repeat(32),folder:'synthetic-game',name:'Synthetic game'}:null,
    files:state==='ready'?['dialogue.json']:[],templates:state==='ready'?['fixture:dialogue']:[]});

test('installed game import sends only an opaque selection and canonical project intent',async()=>{
    const calls=[];
    const client=Assets.createClient({api:{request:async(path,options)=>{calls.push({path,options});return receipt();}}});
    const result=await client.importLibrary({...plan(),root:'C:\\private',files:['not-transported'],providerSecret:'never'});
    assert.equal(result.state,'ready');assert.equal(calls.length,1);
    assert.equal(calls[0].path,'/api/v1/local-game-library/imports');
    assert.deepEqual(calls[0].options.json,plan());
    assert.equal(calls[0].options.method,'POST');assert.equal(calls[0].options.timeoutMs,0);
    assert.equal(Object.hasOwn(calls[0].options,'body'),false);
});

test('library copy uses canonical native SSE without uploading browser parts',async()=>{
    const calls=[],progress=[];let stream;
    class Stream {
        constructor(path){this.path=path;this.listeners=new Map();this.closed=false;stream=this;}
        addEventListener(event,callback){this.listeners.set(event,callback);}
        close(){this.closed=true;}
        emit(value){this.listeners.get('progress')({data:JSON.stringify(value)});}
    }
    const client=Assets.createClient({EventSource:Stream,api:{request:async(path,options)=>{
        calls.push({path,options});return receipt('receiving');
    }}});
    const pending=client.importLibrary(plan(),{onProgress:value=>progress.push(value.state)});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(stream.path,'/api/v1/game-assets/imports/'+id+'/events');
    stream.emit({...receipt('preparing'),revision:2});stream.emit({...receipt(),revision:3});
    assert.equal((await pending).state,'ready');assert.equal(stream.closed,true);
    assert.deepEqual(progress,['receiving','receiving','preparing','ready']);
    assert.deepEqual(calls.map(call=>call.path),['/api/v1/local-game-library/imports','/api/v1/game-assets/imports/'+id]);
});

test('wrong transport and changed frozen languages or content are rejected before progress',async()=>{
    for(const changed of [{source_transport:'browser'},{source_transport:'library',requires_upload:true},
        {source_locale:'ja'},{target_locale:'de'},{import_kinds:['image']}]) {
        const seen=[];
        const client=Assets.createClient({api:{request:async()=>({...receipt(),...changed})}});
        await assert.rejects(client.importLibrary(plan(),{onProgress:value=>seen.push(value)}),{code:'gameAssets.invalidReceipt'});
        assert.deepEqual(seen,[]);
    }
});

test('pending library intent freezes caller objects and cancellation closes the native stream',async()=>{
    let release,stream;
    const gate=new Promise(resolve=>release=resolve),input=plan(),controller=new AbortController();
    const calls=[];
    class Stream {
        constructor(){this.listeners=new Map();this.closed=false;stream=this;}
        addEventListener(type,callback){this.listeners.set(type,callback);}
        close(){this.closed=true;}
    }
    const client=Assets.createClient({EventSource:Stream,api:{request:async(path,options)=>{
        calls.push({path,options});if(path.endsWith('/imports'))await gate;return receipt('receiving');
    }}});
    const pending=client.importLibrary(input,{signal:controller.signal});
    input.import_kinds.splice(0,2,'image');input.source_locale='ja';input.selection_id='d'.repeat(32);
    release();await new Promise(resolve=>setImmediate(resolve));
    assert.deepEqual(calls[0].options.json.import_kinds,['dialogue','image']);
    assert.equal(calls[0].options.json.source_locale,'en');assert.equal(calls[0].options.json.selection_id,selection);
    controller.abort();await assert.rejects(pending);assert.equal(stream.closed,true);
});

test('a transport change within native events cannot repaint a library operation as browser upload',async()=>{
    let stream;
    class Stream {
        constructor(){this.listeners=new Map();stream=this;}
        addEventListener(type,callback){this.listeners.set(type,callback);}
        close(){this.closed=true;}
    }
    const progress=[];
    const client=Assets.createClient({EventSource:Stream,api:{request:async()=>receipt('receiving')}});
    const pending=client.importLibrary(plan(),{onProgress:value=>progress.push(value.state)});
    await new Promise(resolve=>setImmediate(resolve));
    stream.listeners.get('progress')({data:JSON.stringify({...receipt('preparing'),source_transport:'browser'})});
    await assert.rejects(pending,{code:'gameAssets.invalidReceipt'});
    assert.deepEqual(progress,['receiving','receiving']);assert.equal(stream.closed,true);
});

test('invalid local selection or language metadata sends no commands',async()=>{
    const client=Assets.createClient({api:{request:async()=>assert.fail('Invalid intent reached transport')}});
    for(const changed of [{selection_id:'../../outside'},{source_locale:'EN'},{import_kinds:[]},{import_kinds:['image','dialogue']}])
        await assert.rejects(client.importLibrary({...plan(),...changed}),{code:'gameAssets.sameSelection'});
});

class Element {
    constructor(){this.children=[];this.listeners=new Map();this.dataset={};this.value='';this.hidden=false;this.disabled=false;this.checked=false;this.webkitdirectory=true;this.files=[];}
    append(...children){this.children.push(...children);}replaceChildren(...children){this.children=[...children];}
    before(){}closest(){return null;}setAttribute(){}removeAttribute(){}addEventListener(type,handler){this.listeners.set(type,handler);}
}
async function selectedWizard(rejection,probe){
    const ids=['np-game-assets','np-game-enabled','np-game-search','np-game-profile','np-game-files','np-game-choose','np-game-directory',
        'np-game-choose-directory','np-game-fields','np-standard-import','np-game-profile-help','np-game-file-list','np-game-status','np-game-status-text',
        'np-game-progress','np-game-retry','np-game-new-attempt','np-game-detection-status'];
    const nodes=new Map(ids.map(name=>[name,new Element()])),saved=[],calls=[];
    const profile={profile_id:'fixture:library',version:'1.0.0',name:'Library',engine:'Fixture',edition:'Test',
        sources:[{name:'scene.int',sha256:'f'.repeat(64)}],availability:{read:true,write:true}};
    const document={getElementById:name=>nodes.get(name)||null,createElement:()=>new Element(),createComment:()=>new Element(),addEventListener(){},
        documentElement:{lang:'en'},dispatchEvent(){}};
    let checkReady;
    const wizard=Assets.mount({document,translate:key=>key,bridge:{write:async(_owner,value)=>{saved.push(structuredClone(value));return true;},
        read:()=>structuredClone(saved.at(-1)),onReady(_owner,callback){checkReady=callback;}},
        api:{operationId:()=>id,request:async(path,options)=>{
            calls.push({path,options});if(path.endsWith('/profiles'))return {items:[profile]};
            if(path==='/api/v1/local-game-library/imports')throw rejection;
            if(path==='/api/v1/game-assets/imports/'+id){if(probe instanceof Error)throw probe;return probe;}
            assert.fail('Unexpected route '+path);
        }}});
    await wizard.load();await wizard.selectLibrarySelection({selection_id:selection,installation_id:'d'.repeat(32),name:'Library',
        profile_id:profile.profile_id,profile_version:profile.version,status:'confirmed',files:[{name:'scene.int',size:5,last_modified:0}]});
    return {wizard,saved,calls,checkReady};
}
const apiError=(status,code,uncertain=false)=>Object.assign(new Error(code),{status,code,uncertain});
test('completed VN drafts require the same server inspection and a local transport receipt',async()=>{
    const proof=receipt();
    const {saved,checkReady}=await selectedWizard(null,proof);
    const draft=saved.at(-1);
    Object.assign(draft,{...plan(),state:'ready',import_id:id,profile_id:'vn_auto:local-test'});
    delete draft.selection_id;
    await assert.rejects(checkReady(plan()),{code:'gameAssets.invalidReceipt'});
    proof.inspection={dialogue:1,image:1,import_kinds:plan().import_kinds,
        profile_id:draft.profile_id,profile_version:draft.profile_version};
    assert.equal(await checkReady(plan()),true);
    proof.source_transport='browser';
    await assert.rejects(checkReady(plan()),{code:'gameAssets.invalidReceipt'});
    proof.source_transport='library';proof.inspection.profile_id='vn_auto:another';
    await assert.rejects(checkReady(plan()),{code:'gameAssets.invalidReceipt'});
});
test('a detected profile stays in its library selection and does not become a verified option or a persisted grant',async()=>{
    const {wizard,saved,calls}=await selectedWizard(apiError(404,'not_found'),apiError(404,'not_found'));
    const profile={profile_id:'vn_auto:local-test',version:'1.0.0',name:'Local example',engine:'KiriKiri',edition:'Experimental',
        sources:[{name:'data.xp3',rules:[{kind:'dialogue'}]}],availability:{read:true,write:true}};
    const grant={selection_id:selection,installation_id:'d'.repeat(32),name:profile.name,profile_id:profile.profile_id,
        profile_version:profile.version,status:'unverified',files:[{name:'data.xp3',size:5,last_modified:0}],vn_profile:profile,vn_target_locale:'pl'};
    const before=calls.length;
    for(const changed of [{status:'confirmed'},{status:'ambiguous'},{vn_profile:undefined},{profile_id:'fixture:library'},
        {vn_target_locale:undefined},{vn_target_locale:'../../en'},{vn_target_locale:'zh-hant'},
        {vn_profile:{...profile,version:'2.0.0'}},{vn_profile:{...profile,auto_enable:true}},{files:[{name:'other.xp3',size:5,last_modified:0}]}])
        await assert.rejects(wizard.selectLibrarySelection({...grant,...changed}),{code:'gameAssets.invalidReceipt'});
    await wizard.selectLibrarySelection(grant);
    profile.name='Changed later';
    assert.equal(wizard.selectedProfileName(),'Local example');
    assert.equal(wizard.getDetection().matched,false);
    assert.equal(wizard.getDetection().candidates[0].confirmed,false);
    assert.deepEqual(wizard.sourceCounts(),{dialogue:1,image:0});
    assert.equal(JSON.stringify(saved).includes('vn_profile'),false);
    assert.equal(JSON.stringify(saved).includes('vn_target_locale'),false);
    assert.equal(wizard.needsVNRescan('pl'),false);
    assert.equal(wizard.needsVNRescan('fr'),true);
    await assert.rejects(wizard.importFiles({...plan(),target_locale:'fr'}),{code:'gameAssets.vnRescan'});
    assert.equal(wizard.hasPending(),false);
    assert.equal(wizard.selectedProfileName(),'Local example');
    assert.equal(JSON.stringify(saved).includes(selection),false);
    assert.equal(calls.length,before);
    await assert.rejects(wizard.importFiles(plan()),{code:'gameLibrary.selectionExpired'});
    assert.deepEqual(calls[before].options.json,plan());
    assert.equal(wizard.selectedProfile(),null);
});
test('a rejected local selection unlocks choosing again only after canonical proof that no operation exists',async()=>{
    for(const [status,code] of [[404,'not_found'],[409,'source_changed'],[429,'limit'],[507,'disk_space']]){
        const {wizard,saved,calls}=await selectedWizard(apiError(status,code),apiError(404,'not_found'));
        await assert.rejects(wizard.importFiles(plan()),{code:status===404?'gameLibrary.selectionExpired':code==='source_changed'?'gameLibrary.sourceChanged':'gameLibrary.importFailed'});
        assert.equal(wizard.hasPending(),false);assert.equal(wizard.isEnabled(),false);assert.equal(wizard.getDetection(),null);
        assert.equal(saved.at(-1).operation_id,null);assert.deepEqual(saved.at(-1).files,[]);
        assert.equal(calls.filter(call=>call.path==='/api/v1/game-assets/imports/'+id).length,1);
        assert.equal(wizard.isBusy(),false);
    }
});
test('an accepted local operation or unavailable reconciliation never discards its frozen intent',async()=>{
    for(const probe of [receipt('receiving'),apiError(503,'unavailable'),apiError(403,'forbidden')]){
        const {wizard,saved}=await selectedWizard(apiError(400,'invalid'),probe);
        await assert.rejects(wizard.importFiles(plan()),{code:'gameLibrary.importFailed'});
        assert.equal(wizard.hasPending(),true);assert.equal(saved.at(-1).operation_id,id);
        await assert.rejects(wizard.selectLibrarySelection({}),{code:'gameAssets.selectionLocked'});
    }
    const {wizard,calls}=await selectedWizard(apiError(503,'unavailable',true),apiError(404,'not_found'));
    await assert.rejects(wizard.importFiles(plan()),{code:'gameLibrary.importFailed'});
    assert.equal(wizard.hasPending(),true);
    assert.equal(calls.filter(call=>call.path==='/api/v1/game-assets/imports/'+id).length,0,'An uncertain command must retain its identity');
});
