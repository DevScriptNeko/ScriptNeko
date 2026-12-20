const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createPendingStore,createController}=require('../static/global-settings.js');
const Scope=require('../static/browser-scope.js');
const scope=['installation-A','1'];
const general={SERVER_PORT:20136};
const translation={max_parallel:2,BATCH_SIZE:5,MAX_RETRIES:0,TIMEOUT_SECONDS:60,BATCH_DELAY:0,technical_prompt:'Wire protocol',default_project_prompt:'Original intent'};
const draft=Object.fromEntries(Object.entries(general).map(([key,value])=>[key,String(value)]));
const pending={kind:'global-settings',section:'general',command:{revision:'a'.repeat(64),operation_id:'x'.repeat(32),values:general},editId:null};
function setup(section='general'){
    const saved=new Map();
    const storage={getItem:key=>saved.get(key)||null,setItem:(key,value)=>saved.set(key,value)};
    const make=(owner=scope)=>createPendingStore({storage,scope:owner,section});
    return {saved,storage,make,key:Scope.key(scope,'global-settings-'+section,section==='general'||section==='translation'?2:1),store:make()};
}
test('settings envelope preserves complete immutable intent and a newer separate draft on reload',()=>{
    const {store,saved,key,make}=setup();const newer={SERVER_PORT:'20137'};
    assert.equal(store.write(pending,newer),true);
    assert.deepEqual(JSON.parse(saved.get(key)),{version:1,scope,records:{pending,draft:newer}});
    const restored=make();assert.deepEqual(restored.pending(),pending);assert.deepEqual(restored.draft(),newer);
    assert.ok(Object.isFrozen(restored.pending().command.values));
    assert.equal(restored.write(null,newer),true);assert.equal(make().pending(),null);assert.deepEqual(make().draft(),newer);
});
test('account installation section isolation and legacy raw keys remain untouched',()=>{
    const {store,saved,make,storage}=setup();saved.set('scriptneko-global-settings:1:general',JSON.stringify(pending));
    assert.equal(store.pending(),null);assert.ok(store.write(pending,draft));
    assert.equal(make(['installation-B','1']).pending(),null);assert.equal(make(['installation-A','2']).pending(),null);
    assert.equal(createPendingStore({storage,scope,section:'presets'}).pending(),null);
    assert.ok(saved.has('scriptneko-global-settings:1:general'));
});
test('unreadable corrupt foreign versioned or incomplete intent is retained and cannot be cleared',()=>{
    const {saved,key,make}=setup(),envelope={version:1,scope,records:{pending,draft}};
    const variants=['{','false',{...envelope,version:2},{...envelope,scope:['installation-B','1']},
        {...envelope,scope:['installation-A','2']},{...envelope,extra:true},
        {...envelope,records:{pending:{...pending,kind:'other'},draft}},
        {...envelope,records:{pending:{...pending,section:'presets'},draft}},
        {...envelope,records:{pending:{...pending,command:{...pending.command,revision:'not-a-revision'}},draft}},
        {...envelope,records:{pending:{...pending,command:{...pending.command,operation_id:1234567890123456}},draft}},
        {...envelope,records:{pending:{...pending,command:{...pending.command,values:{...general,extra:true}}},draft}},
        {...envelope,records:{pending:{...pending,editId:'foreign-preset'},draft}},
        {...envelope,records:{pending,draft:{SERVER_PORT:20136}}},
        {...envelope,records:{pending:{...pending,command:{revision:pending.command.revision,operation_id:pending.command.operation_id}},draft}}];
    for(const invalid of variants){
        const original=typeof invalid==='string'?invalid:JSON.stringify(invalid);saved.set(key,original);
        const store=make();assert.equal(store.durable(),false);assert.equal(store.write(null,null),false);assert.equal(saved.get(key),original);
    }
});
test('nested numeric unicode field and preset constraints block writes without replacing evidence',()=>{
    for(const values of [{SERVER_PORT:true},{SERVER_PORT:0},{SERVER_PORT:65536},{SERVER_PORT:20136.5},{SERVER_PORT:NaN},{...general,unknown:1}]){
        const {store,saved,key}=setup();assert.equal(store.write({...pending,command:{...pending.command,values}},draft),false);assert.equal(saved.has(key),false);
    }
    for(const values of [{...translation,MAX_RETRIES:true},{...translation,BATCH_DELAY:-1},{...translation,TIMEOUT_SECONDS:0},
        {...translation,BATCH_SIZE:1.5},{...translation,max_parallel:33},{...translation,SERVER_PORT:20136},
        {...translation,default_project_prompt:'\ud800'},{...translation,default_project_prompt:'x'.repeat(100001)},
        {...translation,unknown:1},{...translation,MAX_RETRIES:NaN}]){
        const {store,saved,key}=setup('translation');assert.equal(store.write({...pending,section:'translation',command:{...pending.command,values}},null),false);assert.equal(saved.has(key),false);
    }
    for(const presets of [[{id:'x',name:'name',prompt:'prompt',extra:1}],[{id:'x',name:'',prompt:''}],
        [{id:'x',name:'a',prompt:''},{id:'x',name:'b',prompt:''}],Array.from({length:101},(_,i)=>({id:String(i),name:'a',prompt:''})),
        [{id:'x',name:'a',prompt:9}],[{id:'x',name:'a',prompt:'\udfff'}]]){
        const {store}=setup('presets');assert.equal(store.write({...pending,section:'presets',command:{...pending.command,values:{PROMPT_PRESETS:presets}}},null),false);
    }
});
test('valid presets match edit identity and obey aggregate UTF-8 size',()=>{
    const {store,make}=setup('presets');const preset={id:'p',name:'Nazwa',prompt:'😀'};
    const intent={...pending,section:'presets',editId:'p',command:{...pending.command,values:{PROMPT_PRESETS:[preset]}}};
    assert.equal(store.write(intent,{...preset,open:true}),true);assert.deepEqual(make().pending(),intent);
    const {store:other}=setup('presets');assert.equal(other.write({...intent,editId:'missing'},null),false);
    const {store:large}=setup('presets');assert.equal(large.write({...intent,editId:null,command:{...intent.command,values:{PROMPT_PRESETS:Array.from({length:4},(_,i)=>({id:String(i),name:'a',prompt:'😀'.repeat(100000)}))}}},null),false);
});
test('read quota and changed-store failures retain evidence and prevent pending replacement',()=>{
    const {store,storage,saved,key,make}=setup();assert.ok(store.write(pending,draft));const original=saved.get(key);
    const set=storage.setItem;storage.setItem=()=>{throw Error('quota');};assert.equal(store.write(null,null),false);assert.deepEqual(store.pending(),pending);assert.equal(saved.get(key),original);
    storage.setItem=set;assert.ok(store.write(pending,draft));saved.set(key,'external');assert.equal(store.write(null,null),false);assert.equal(saved.get(key),'external');
    storage.getItem=()=>{throw Error('unavailable');};assert.equal(make().durable(),false);
});

const copy=value=>JSON.parse(JSON.stringify(value));
class Element {
    constructor(id='',classes=[]){
        this.id=id;this.children=[];this.listeners={};this.style={display:''};this.dataset={};this.hidden=false;this.disabled=false;
        const tokens=new Set(classes);this.classList={contains:value=>tokens.has(value),add:value=>tokens.add(value),remove:value=>tokens.delete(value),toggle(value,on){if(on??!tokens.has(value))tokens.add(value);else tokens.delete(value);}};
    }
    set value(value){this._value=String(value);}get value(){return this._value??'';}
    append(...elements){for(const element of elements){this.children.push(element);if(typeof element==='object')element.parent=this;}}
    replaceChildren(...elements){this.children=[];this.append(...elements);}
    addEventListener(name,listener){(this.listeners[name]??=[]).push(listener);}
    async emit(name,event={}){return Promise.all((this.listeners[name]??[]).map(listener=>listener(event)));}
    setAttribute(name,value){this[name]=value;}
    closest(selector){for(let node=this;node;node=node.parent)if(selector==='.settings-section'&&node.classList.contains('settings-section'))return node;return null;}
    reportValidity(){return true;}scrollIntoView(){}focus(){this.focused=true;}
}
function controllerFixture({saved=new Map(),initialRevision='a'.repeat(64),initialValues={},hasServer=true,patch}={}){
    const ids=['settings-modal','global-settings-section','language-select','global-settings-status','translation-settings-status','preset-settings-status',
        'plugin-config-dialog','presets-list-view','presets-form-view','presets-management-list','preset-edit-id','preset-name','preset-prompt','np-preset-select','np-prompt',
        'max-parallel','batch-size','max-retries','timeout-seconds','batch-delay','technical-prompt','default-project-prompt'];
    if(hasServer)ids.push('server-port');
    const elements=new Map(ids.map(id=>[id,new Element(id)]));
    const outerTabs=['general','translation','plugins','appearance','users','templates'].map(name=>{
        const panel=new Element('settings-'+name,['settings-section',...(name==='general'?['active']:[])]);panel.hidden=name!=='general';elements.set(panel.id,panel);
        const button=new Element('settings-tab-'+name);button.dataset.globalSettingsTab=name;return button;
    });
    const innerTabs=['defaults','providers','presets'].map(name=>{
        const panel=new Element(name==='presets'?'settings-presets':'settings-translation-'+name,name==='defaults'?['active']:[]);panel.hidden=name!=='defaults';panel.dataset.globalTranslationPanel=name;
        elements.set(panel.id,panel);elements.get('settings-translation').append(panel);
        const button=new Element('translation-tab-'+name,name==='defaults'?['active']:[]);button.dataset.globalTranslationTab=name;return button;
    });
    elements.get('settings-general').append(elements.get('global-settings-status'));
    elements.get('settings-translation-defaults').append(elements.get('translation-settings-status'));
    elements.get('settings-presets').append(elements.get('preset-settings-status'));
    elements.get('presets-form-view').style.display='none';
    const saveGeneral=new Element('save-general'),saveTranslation=new Element('save-translation'),saveAiChat=new Element('ai-chat-settings-save'),newPreset=new Element('new-preset'),savePreset=new Element('save-preset');
    saveAiChat.disabled=true;
    const document={body:{dataset:{v3Tab:'settings'}},getElementById:id=>elements.get(id)||null,createElement:()=>new Element(),addEventListener(){},dispatchEvent(){},
        querySelector(selector){
            if(selector==='meta[name="scriptneko-installation-id"]')return{content:scope[0]};
            if(selector==='meta[name="scriptneko-user-id"]')return{content:scope[1]};
            const name=selector.match(/data-global-settings-tab="([a-z]+)"/)?.[1];return outerTabs.find(button=>button.dataset.globalSettingsTab===name)||null;
        },
        querySelectorAll(selector){
            if(selector.includes('data-global-translation-tab'))return innerTabs;
            if(selector.includes('data-global-translation-panel'))return ['settings-translation-defaults','settings-translation-providers','settings-presets'].map(id=>elements.get(id));
            if(selector.includes('data-global-settings-tab'))return outerTabs;
            if(selector==='#settings-modal .settings-section')return outerTabs.map(button=>elements.get('settings-'+button.dataset.globalSettingsTab));
            if(selector.includes('#settings-presets input'))return ['preset-edit-id','preset-name','preset-prompt'].map(id=>elements.get(id));
            if(selector.includes('#settings-presets [onclick'))return [newPreset,savePreset,...elements.get('presets-management-list').children.flatMap(row=>row.children.filter(element=>element instanceof Element).flatMap(element=>element.children))];
            if(selector.includes('#settings-general form.settings-form button')||selector.includes('#settings-general form button'))return [saveGeneral];
            if(selector.includes('#settings-translation form.settings-form button'))return [saveTranslation];
            if(selector.includes('#settings-translation form button'))return [saveTranslation,saveAiChat];
            return [];
        }};
    const storage={getItem:key=>saved.get(key)??null,setItem:(key,value)=>saved.set(key,value)};
    let snapshot={revision:initialRevision,values:{...general,...translation,PROMPT_PRESETS:[],...initialValues},runtime:{server_port:20136,max_parallel:2,max_retries:0,batch_delay:0,batch_timeout:60,dialogue_timeout:60}},writes=[],reads=[],readFailure=false;
    const api={operationId:()=>('owner-operation-'+String(writes.length+1).padStart(16,'0')),async request(url,options){
        assert.equal(url,'/api/v1/settings/global');if(!options){reads.push(url);if(readFailure)throw Error('Settings unavailable');return copy(snapshot);}
        const command=copy(options.json);writes.push(command);if(patch)return patch(command,{snapshot:copy(snapshot),publish});
        if(command.revision!==snapshot.revision)throw Object.assign(Error('Conflict'),{status:409});
        return publish(command);
    }};
    function publish(command){
        snapshot={...snapshot,revision:('bcdef'[writes.length-1]||'f').repeat(64),values:{...snapshot.values,...copy(command.values)}};
        return {...copy(snapshot),success:true,operation_id:command.operation_id,replayed:false};
    }
    globalThis.ScriptNekoDialogs={confirm:async()=>true};
    const alerts=[];globalThis.alert=message=>alerts.push(message);
    const controller=createController({api,document,t:key=>key,storage});
    const field=(id,value)=>{const node=elements.get(id);node.value=value;return node.emit('input');};
    const record=(name,version=name==='general'||name==='translation'?2:1)=>JSON.parse(saved.get(Scope.key(scope,'global-settings-'+name,version))||'null');
    const statusButton=(name,key)=>elements.get(name).children.find(element=>element.textContent===key);
    const load=async()=>{await controller.openSettings();await controller.switchSettingsTab(null,'translation');};
    return {controller,elements,saved,storage,writes,reads,field,record,statusButton,load,saveGeneral,saveTranslation,saveAiChat,innerTabs,outerTabs,alerts,failReads:()=>{readFailure=true;},snapshot:()=>copy(snapshot)};
}
const event={preventDefault(){}};

test('translation settings leave the independent AI chat save state to its owner',async()=>{
    let release;
    const blocked=new Promise(resolve=>{release=resolve;});
    const f=controllerFixture({patch:async(command,{publish})=>{await blocked;return publish(command);}});
    await f.load();
    assert.equal(f.saveAiChat.disabled,true,'loading global defaults cannot enable an unavailable chat form');
    f.saveAiChat.disabled=false;
    await f.field('default-project-prompt','Pending global defaults');
    const pendingSave=f.controller.saveTranslationSettings(event);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(f.saveTranslation.disabled,true);
    assert.equal(f.saveAiChat.disabled,false,'saving defaults cannot disable the independently ready chat form');
    release();await pendingSave;
    assert.equal(f.saveAiChat.disabled,false);
});

test('wizard always offers the live global default when no custom presets exist',async()=>{
    const f=controllerFixture();await f.controller.loadPromptPresets();
    const select=f.elements.get('np-preset-select');
    assert.deepEqual(select.children.map(option=>option.value),['','global:instructions']);
    assert.equal(select.children[1].textContent,'v3.config.globalInstructions');
    select.value='global:instructions';f.controller.applyWizardPreset();
    assert.equal(f.elements.get('np-prompt').value,translation.default_project_prompt);
    assert.equal(f.writes.length,0);
});

test('wizard default and saved preset identities cannot collide, including reserved-looking IDs',async()=>{
    const preset={id:'global:instructions',name:'Custom instructions',prompt:'Separate custom intent'};
    const f=controllerFixture({initialValues:{PROMPT_PRESETS:[preset]}});await f.controller.loadPromptPresets();
    const select=f.elements.get('np-preset-select');
    assert.deepEqual(select.children.map(option=>option.value),['','global:instructions','preset:global:instructions']);
    select.value='preset:global:instructions';f.controller.applyWizardPreset();
    assert.equal(f.elements.get('np-prompt').value,preset.prompt);
    f.controller.refreshPresetDropdowns();assert.equal(select.value,'preset:global:instructions');
    select.value='global:instructions';f.controller.applyWizardPreset();
    assert.equal(f.elements.get('np-prompt').value,translation.default_project_prompt);
    select.value='';f.controller.applyWizardPreset();assert.equal(f.elements.get('np-prompt').value,translation.default_project_prompt);
});

test('wizard default follows verified global edits without copying an unsaved settings draft',async()=>{
    const f=controllerFixture();await f.load();
    const select=f.elements.get('np-preset-select');select.value='global:instructions';
    await f.field('default-project-prompt','New global project prompt');
    f.controller.applyWizardPreset();assert.equal(f.elements.get('np-prompt').value,translation.default_project_prompt);
    await f.controller.saveTranslationSettings(event);
    f.controller.applyWizardPreset();assert.equal(f.elements.get('np-prompt').value,'New global project prompt');
    await f.field('default-project-prompt','');await f.controller.saveTranslationSettings(event);
    f.controller.applyWizardPreset();assert.equal(f.elements.get('np-prompt').value,'');
});

test('unavailable preset reads retain the default option and never erase existing instructions',async()=>{
    const f=controllerFixture();f.failReads();await f.controller.loadPromptPresets();
    const select=f.elements.get('np-preset-select');
    assert.deepEqual(select.children.map(option=>option.value),['','global:instructions']);
    select.value='global:instructions';f.elements.get('np-prompt').value='Keep my instructions';f.controller.applyWizardPreset();
    assert.equal(f.elements.get('np-prompt').value,'Keep my instructions');
    assert.deepEqual(f.alerts,['globalSettings.presetsUnavailable']);
    assert.equal(f.writes.length,0);
});

test('a failed catalogue refresh preserves the last verified global default',async()=>{
    const f=controllerFixture();await f.controller.loadPromptPresets();
    f.elements.get('np-preset-select').value='global:instructions';f.failReads();await f.controller.loadPromptPresets();
    f.controller.applyWizardPreset();assert.equal(f.elements.get('np-prompt').value,translation.default_project_prompt);
    assert.deepEqual(f.alerts,[]);
});

test('General and Translation save only their own values; verified sequential saves advance clean siblings',async()=>{
    const f=controllerFixture();await f.load();
    await f.field('server-port','20137');await f.controller.saveSettings(event);
    assert.deepEqual(f.writes[0].values,{SERVER_PORT:20137});
    await f.field('default-project-prompt','Translation instruction');await f.controller.saveTranslationSettings(event);
    assert.deepEqual(f.writes[1].values,{...translation,default_project_prompt:'Translation instruction'});
    assert.equal(f.writes[1].revision,'b'.repeat(64));
    f.controller.openPresetForm();await f.field('preset-name','Fantasy');await f.field('preset-prompt','Translate precisely');
    await f.controller.savePreset();assert.deepEqual(Object.keys(f.writes[2].values),['PROMPT_PRESETS']);
    assert.equal(f.writes[2].revision,'c'.repeat(64));
});

test('a sibling save never publishes or silently rebases a dirty translation draft',async()=>{
    const f=controllerFixture();await f.load();
    await f.field('default-project-prompt','Unsent translation draft');await f.field('server-port','20137');
    await f.controller.saveSettings(event);
    assert.equal(f.snapshot().values.default_project_prompt,translation.default_project_prompt);
    assert.equal(f.elements.get('default-project-prompt').value,'Unsent translation draft');
    await f.controller.saveTranslationSettings(event);
    assert.equal(f.writes[1].revision,'a'.repeat(64));
    assert.equal(f.record('translation').records.pending.command.values.default_project_prompt,'Unsent translation draft');
    assert.equal(f.record('translation').records.draft.default_project_prompt,'Unsent translation draft');
});

test('an uncertain translation command blocks other writes and retries identical intent while drafts stay editable',async()=>{
    let finish;const f=controllerFixture({patch:(command,{publish})=>f.writes.length===1?new Promise(resolve=>{finish=()=>resolve(publish(command));}):publish(command)});await f.load();
    await f.field('default-project-prompt','Original send');const saving=f.controller.saveTranslationSettings(event);
    await f.field('server-port','20139');await f.field('default-project-prompt','Newer unsent text');
    await f.controller.saveSettings(event);assert.equal(f.writes.length,1);assert.equal(f.saveGeneral.disabled,true);
    finish();await saving;
    assert.equal(f.elements.get('default-project-prompt').value,'Newer unsent text');
    assert.equal(f.record('translation').records.draft.default_project_prompt,'Newer unsent text');
    assert.equal(f.record('general').records.draft.SERVER_PORT,'20139');
});

test('loss of acknowledgement permits only the original exact retry, not a sibling command',async()=>{
    const f=controllerFixture({patch:(command,{publish})=>{
        if(f.writes.length===1){publish(command);throw Object.assign(Error('Lost acknowledgement'),{uncertain:true});}
        return {...f.snapshot(),success:true,operation_id:command.operation_id,replayed:true};
    }});await f.load();
    await f.field('default-project-prompt','Original command');await f.controller.saveTranslationSettings(event);
    await f.field('default-project-prompt','Later draft');await f.controller.saveSettings(event);assert.equal(f.writes.length,1);
    await f.statusButton('translation-settings-status','globalSettings.retrySave').emit('click');
    assert.deepEqual(f.writes[1],f.writes[0]);assert.equal(f.record('translation').records.pending,null);
    assert.equal(f.record('translation').records.draft.default_project_prompt,'Later draft');
});

test('Translation inner tabs retain the current pane and support keyboard navigation without hiding sibling owners',async()=>{
    const f=controllerFixture();await f.load();
    f.controller.switchTranslationSettingsTab(null,'presets');
    assert.equal(f.elements.get('settings-presets').hidden,false);assert.equal(f.elements.get('settings-translation').hidden,false);
    await f.controller.switchSettingsTab(null,'general');await f.controller.switchSettingsTab(null,'translation');
    assert.equal(f.elements.get('settings-presets').hidden,false);
    await f.innerTabs[2].emit('keydown',{key:'Home',preventDefault(){}});
    assert.equal(f.elements.get('settings-translation-defaults').hidden,false);assert.equal(f.innerTabs[0].focused,true);
    await f.controller.switchSettingsTab(null,'presets');assert.equal(f.elements.get('settings-translation').hidden,false);
});

test('ordinary user language settings do not read the admin settings endpoint',async()=>{
    const f=controllerFixture({hasServer:false});await f.controller.openSettings();
    assert.equal(f.elements.get('global-settings-status').children.length,0);assert.equal(f.writes.length,0);assert.equal(f.reads.length,0);
    assert.equal(f.record('general'),null);
});

function oldJournal({pendingOperation=true,newerDraft=true}={}){
    const values={...general,...translation,SERVER_PORT:20138,BATCH_SIZE:25,default_project_prompt:'Combined old operation'};
    const command={revision:'a'.repeat(64),operation_id:'previous-operation-123456789',values};
    const draft=Object.fromEntries(Object.entries(values).map(([key,value])=>[key,String(value)]));if(newerDraft)draft.default_project_prompt='Recovered newer draft';
    const records={pending:pendingOperation?{kind:'global-settings',section:'general',command,editId:null}:null,draft};
    return {records,command,raw:JSON.stringify({version:1,scope,records})};
}
test('the earlier combined draft is split once without any server write or loss of Unicode text',async()=>{
    const old=oldJournal({pendingOperation:false});old.records.draft.default_project_prompt='Nowy szkic 日本語 😀';old.raw=JSON.stringify({version:1,scope,records:old.records});
    const saved=new Map([[Scope.key(scope,'global-settings-general',1),old.raw]]),f=controllerFixture({saved});await f.load();
    assert.equal(f.writes.length,0);assert.deepEqual(f.record('general').records.draft,{SERVER_PORT:'20138'});
    assert.equal(f.record('translation').records.draft.default_project_prompt,'Nowy szkic 日本語 😀');
    assert.deepEqual(f.record('general',1).records,{pending:null,draft:null});
    assert.equal(f.elements.get('default-project-prompt').value,'Nowy szkic 日本語 😀');
});
test('the earlier unconfirmed combined command is retried unchanged and its newer drafts remain separate',async()=>{
    const old=oldJournal(),saved=new Map([[Scope.key(scope,'global-settings-general',1),old.raw]]),f=controllerFixture({saved});await f.load();
    await f.controller.saveSettings(event);await f.controller.saveTranslationSettings(event);assert.equal(f.writes.length,0);
    await f.statusButton('global-settings-status','globalSettings.retrySave').emit('click');
    assert.deepEqual(f.writes[0],old.command);assert.deepEqual(f.record('general',1).records,{pending:null,draft:null});
    assert.equal(f.record('translation').records.draft.default_project_prompt,'Recovered newer draft');
    assert.equal(f.elements.get('default-project-prompt').value,'Recovered newer draft');
});
test('explicit recovery after an old command conflict retains raw drafts and loads the current base',async()=>{
    const old=oldJournal(),saved=new Map([[Scope.key(scope,'global-settings-general',1),old.raw]]),f=controllerFixture({saved,initialRevision:'b'.repeat(64)});await f.load();
    await f.statusButton('global-settings-status','globalSettings.retrySave').emit('click');
    assert.equal(f.writes.length,1);assert.deepEqual(f.writes[0],old.command);assert.equal(f.saveTranslation.disabled,true);
    await f.statusButton('global-settings-status','globalSettings.reload').emit('click');
    assert.equal(f.elements.get('default-project-prompt').value,'Recovered newer draft');assert.equal(f.saveTranslation.disabled,false);
    await f.controller.saveTranslationSettings(event);assert.equal(f.writes[1].revision,'b'.repeat(64));
    assert.equal(f.writes[1].values.default_project_prompt,'Recovered newer draft');
});
test('malformed previous recovery evidence is never deleted and prevents new core writes',async()=>{
    const key=Scope.key(scope,'global-settings-general',1),saved=new Map([[key,'{']]),f=controllerFixture({saved});await f.load();
    await f.field('server-port','20138');await f.controller.saveSettings(event);await f.controller.saveTranslationSettings(event);
    assert.equal(f.writes.length,0);assert.equal(saved.get(key),'{');assert.equal(f.saveGeneral.disabled,true);
});
test('quota failure during previous draft migration retains the original journal and blocks publishing',async()=>{
    const old=oldJournal({pendingOperation:false}),key=Scope.key(scope,'global-settings-general',1),saved=new Map([[key,old.raw]]),f=controllerFixture({saved});
    const set=f.storage.setItem;f.storage.setItem=(name,value)=>{if(name===Scope.key(scope,'global-settings-translation',2))throw Error('Quota');set(name,value);};
    await f.load();await f.controller.saveSettings(event);assert.equal(f.writes.length,0);assert.equal(saved.get(key),old.raw);
    f.storage.setItem=set;await f.statusButton('global-settings-status','globalSettings.reload').emit('click');
    assert.equal(f.elements.get('default-project-prompt').value,'Recovered newer draft');assert.equal(f.saveTranslation.disabled,false);
    assert.equal(f.writes.length,0);assert.deepEqual(f.record('general',1).records,{pending:null,draft:null});
});


test('retired single prompt journals recover text as a new draft without replay or removal',async()=>{
    for(const journal of ['translation','general']) {
        const legacyValues={max_parallel:2,BATCH_SIZE:5,MAX_RETRIES:0,TIMEOUT_SECONDS:60,BATCH_DELAY:0,system_message:'Recovered game 日本語'};
        if(journal==='general')legacyValues.SERVER_PORT=20139;
        const key=Scope.key(scope,'global-settings-'+journal,1);
        const raw=JSON.stringify({version:1,scope,records:{draft:null,pending:{kind:'global-settings',section:journal,
            command:{revision:'a'.repeat(64),operation_id:'original-unchanged-operation',values:legacyValues},editId:null}}});
        const saved=new Map([[key,raw]]),f=controllerFixture({saved});await f.load();
        assert.equal(f.writes.length,0);assert.equal(saved.get(key),raw);
        assert.equal(f.elements.get('default-project-prompt').value,legacyValues.system_message);
        assert.equal(f.elements.get('technical-prompt').value,translation.technical_prompt);
        assert.equal(f.record('translation').records.pending,null);
        assert.equal(f.record('translation').records.draft.default_project_prompt,legacyValues.system_message);
        await f.controller.saveTranslationSettings(event);
        assert.equal(f.writes.length,1);assert.ok(!Object.hasOwn(f.writes[0].values,'system_message'));
        assert.equal(f.writes[0].values.default_project_prompt,legacyValues.system_message);
        assert.equal(saved.get(key),raw);
    }
});
