/* Run with node --test tests/test_plugin_sdk.cjs. No npm/runtime dependencies.
 * The real SDK runs in a VM with a minimal DOM; HTTP is always mocked. */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

class Element extends EventTarget {
    constructor() { super(); this.children = []; this.dataset = {}; }
    append(...nodes) { for (const node of nodes) { this.children.push(node); node.parent = this; } }
    remove() { if (this.parent) this.parent.children = this.parent.children.filter(node => node !== this); }
}
function memoryStorage(){const values=new Map();return {values,getItem:key=>values.get(key) ?? null,setItem:(key,value)=>values.set(key,value)};}
function fixture(fetch = async () => new Response(JSON.stringify({success:true,result:{ok:true}}), {headers:{'Content-Type':'application/json'}}), {storage=memoryStorage(),installation='fixture-installation',user='1',surface='editor',projectId='a'.repeat(32),slots=['characters.import'],wizardBridge}={}) {
    const document = new Element(); document.head = new Element(); document.body = new Element();
    document.createElement = () => new Element();
    document.querySelector = selector => selector==='meta[name="scriptneko-installation-id"]'?{content:installation}:selector==='meta[name="scriptneko-user-id"]'?{content:user}:document.body;
    document.getElementById = id => id === 'scriptneko-plugin-bootstrap' ? {textContent: JSON.stringify({
        surface,projectId,providers:[{id:'one',name:'One'}],
        plugins:[{id:'one',assets:{slots},actions:[{id:'run',scope:'project'},{id:'global',scope:'global'}]},{id:'two',assets:{},actions:[]}]
    })} : null;
    const window = new Element(), errors = [];
    window.sessionStorage=storage;window.ScriptNekoBrowserScope=require('../static/browser-scope.js');window.ScriptNekoDraftStore=require('../static/scoped-draft-store.js');
    if (wizardBridge) window.ScriptNekoWizardBridge=wizardBridge;
    window.I18N = {t:(key,values)=>key+JSON.stringify(values||{})};
    window.scriptNekoApi = require('../static/api-client.js').createClient({fetch, baseUrl:'http://fixture.test', id:()=> 'fixture-request'});
    const context = vm.createContext({window,document,structuredClone,CustomEvent,AbortController,fetch,TextEncoder,
        console:{error: message => errors.push(message)},Option: class {}});
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/plugin-host.js'),'utf8'),context);
    return {sdk:window.ScriptNeko,document,window,errors,storage};
}

test('plugin localization uses a local key and its own namespace, respects disposal',()=>{
    const f=fixture();let host;
    f.sdk.register('one',value=>{host=value;});
    assert.equal(host.t('panel.title',{count:3}),'plugins.one.panel.title{"count":3}');
    assert.throws(()=>host.t('../other'),/local message key/);
    f.sdk.dispose('one');assert.throws(()=>host.t('panel.title'),/disposed/);
});

test('setup rollback removes panels and listeners and permits retry', () => {
    const f = fixture(); let calls = 0;
    f.sdk.register('one',host=>{host.mount('first');host.on('event',()=>calls++);throw Error('private');});
    assert.equal(f.document.body.children.length,0);
    f.document.dispatchEvent(new CustomEvent('event',{detail:{}}));
    assert.equal(calls,0);
    assert.equal(f.errors.length,1);
    assert.ok(!f.errors[0].includes('private'));
    f.sdk.register('one',host=>host.mount('retry'));
    assert.equal(f.document.body.children.length,1);
});

test('listeners receive separate data and failure does not affect peers', () => {
    const f=fixture();let observed;
    f.sdk.register('one',host=>host.on('event',e=>{e.text='mutated';throw Error('private');}));
    f.sdk.register('two',host=>host.on('event',e=>{observed=e.text;}));
    const detail={text:'original'};
    f.document.dispatchEvent(new CustomEvent('event',{detail}));
    assert.equal(detail.text,'original');assert.equal(observed,'original');
});

test('disposal is idempotent, cleans one plugin and isolates cleanup errors', () => {
    const f=fixture();let cleaned=0,events=0;
    f.sdk.register('one',host=>{
        host.mount('one');host.on('event',()=>events++);
        host.onDispose(()=>cleaned++);host.onDispose(()=>{throw Error('private');});
    });
    f.sdk.register('two',host=>host.mount('two'));
    f.sdk.dispose('one');f.sdk.dispose('one');
    f.document.dispatchEvent(new CustomEvent('event',{detail:{}}));
    assert.equal(cleaned,1);assert.equal(events,0);assert.equal(f.document.body.children.length,1);
});

test('async setup is rejected and its tracked resources rolled back', async () => {
    const f=fixture();
    f.sdk.register('one',async host=>{host.mount('one');throw Error('private');});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(f.document.body.children.length,0);assert.equal(f.errors.length,1);
});

test('action validates payload and aborts pending fetch on disposal', async () => {
    let calls=0,host;
    const f=fixture((url,options)=>new Promise((resolve,reject)=>{
        calls++;options.signal.addEventListener('abort',()=>reject(Error('aborted')));
    }));
    f.sdk.register('one',value=>{host=value;});
    await assert.rejects(host.action('run',[]),/object payload/);assert.equal(calls,0);
    const pending=host.action('run',{});
    f.sdk.dispose('one');await assert.rejects(pending,error=>error.code==='aborted');
    await assert.rejects(host.action('run'),/disposed/);
});

test('action rejects an HTML auth response and accepts JSON results', async () => {
    let host;
    const f=fixture(async()=>new Response('<html>Sign in</html>',{headers:{'Content-Type':'text/html'}}));
    f.sdk.register('one',value=>{host=value;});
    await assert.rejects(host.action('run'),/invalid response/);
    const good=fixture();good.sdk.register('one',value=>{host=value;});
    assert.deepEqual(await host.action('run'),{ok:true});
});

test('provider metadata is immutable and bfcache pagehide preserves plugins', () => {
    const f=fixture();
    assert.ok(Object.isFrozen(f.sdk.providers));assert.ok(Object.isFrozen(f.sdk.providers[0]));
    f.sdk.register('one',host=>host.mount('one'));
    const cached=new Event('pagehide');cached.persisted=true;f.window.dispatchEvent(cached);
    assert.equal(f.document.body.children.length,1);
    f.window.dispatchEvent(new Event('pagehide'));assert.equal(f.document.body.children.length,0);
});

test('action URLs use project IDs and declared scopes without a folder alias',async()=>{
 const calls=[];let host;
 const f=fixture(async(url,options)=>{calls.push([url,JSON.parse(options.body)]);return new Response(JSON.stringify({success:true,result:{ok:true}}),{headers:{'Content-Type':'application/json'}});});
 f.sdk.register('one',value=>{host=value;});
 assert.ok(!('project' in host));assert.ok(!('project' in f.sdk));assert.equal(f.sdk.apiVersion,2);assert.equal(host.projectId,'a'.repeat(32));assert.equal(f.sdk.sdkVersion,'2.27.0');
 await host.action('run',{project:'untrusted'});await host.action('global');
 assert.equal(calls[0][0],'http://fixture.test/api/v1/projects/'+'a'.repeat(32)+'/plugins/one/actions/run');
 assert.deepEqual(calls[0][1],{payload:{project:'untrusted'}});
 assert.equal(calls[1][0],'http://fixture.test/api/v1/plugins/one/actions/global');
 assert.deepEqual(calls[1][1],{payload:{}});
 await assert.rejects(host.action('undeclared'),/Unknown/);assert.equal(calls.length,2);
});


test('declared project import mounts fail cleanly when a surface has no matching slot',()=>{
 const f=fixture();f.document.querySelector=()=>null;
 f.sdk.register('one',host=>host.mount('Import',{slot:'characters.import'}));
 assert.equal(f.errors.length,1);assert.equal(f.document.body.children.length,0);
});

test('character import is a declared project slot without a context-slot alias',()=>{
 for(const surface of ['editor','translator']){
  const f=fixture(undefined,{surface});let host;
  f.sdk.register('one',value=>{host=value;host.mount('Import',{slot:'characters.import'});});
  assert.equal(f.document.body.children.length,1);assert.deepEqual(f.errors,[]);
  assert.throws(()=>host.mount('Old',{slot:'settings.context'}),/Unknown plugin mount slot/);
 }
 const dashboard=fixture(undefined,{surface:'dashboard'});let host;
 dashboard.sdk.register('one',value=>{host=value;});
 assert.throws(()=>host.mount('Import',{slot:'characters.import'}),/unavailable on this surface/);
 const undeclared=fixture(undefined,{slots:[]});undeclared.sdk.register('one',value=>{host=value;});
 assert.throws(()=>host.mount('Import',{slot:'characters.import'}),/not declared/);
});
test('wizard project actions use an explicit canonical scope and never scope a global command',async()=>{
 const calls=[];let host;
 const f=fixture(async(url,options)=>{calls.push(url);return new Response(JSON.stringify({success:true,result:{ok:true}}),{headers:{'Content-Type':'application/json'}});});
 f.sdk.register('one',value=>{host=value;});await host.action('run',{}, {projectId:'b'.repeat(32)});
 assert.ok(calls[0].includes('/projects/'+'b'.repeat(32)+'/'));
 await assert.rejects(host.action('global',{}, {projectId:'b'.repeat(32)}),/Global actions/);
});
test('host project state and cancellable import guard protect dirty drafts',()=>{
 let host;const f=fixture();f.sdk.register('one',value=>{host=value;});
 assert.equal(host.projectState().ready,false);
 f.document.dispatchEvent(new CustomEvent('project:configuration-state',{detail:{projectId:'a'.repeat(32),ready:true,dirty:true,busy:false}}));
 assert.equal(host.projectState().dirty,true);
 f.document.addEventListener('project:enrichment-before-apply',event=>event.preventDefault());
 assert.equal(host.beforeEnrichmentApply(),false);
 let observed;f.document.addEventListener('project:enriched',event=>{observed=event.detail;});
 const snapshot={project_id:'a'.repeat(32),revision:'b'.repeat(64),configuration_revision:'c'.repeat(64),characters:[]};
 assert.throws(()=>host.enrichmentApplied({...snapshot,configuration_revision:undefined}),/configuration revision/);
 assert.throws(()=>host.enrichmentApplied({...snapshot,configuration_revision:'invalid'}),/configuration revision/);
 host.enrichmentApplied(snapshot);
 snapshot.characters.push('later');assert.equal(observed.characters.length,0);
});

const journalOptions={validate:value=>!!value && typeof value==='object' && Object.keys(value).length===2 && typeof value.operation_id==='string' && typeof value.preview_id==='string'};
const savedIntent={preview_id:'b'.repeat(32),operation_id:'c'.repeat(32)};
test('command journal survives reload, clones records and shares one owner',()=>{
 const storage=memoryStorage();let host;const f=fixture(undefined,{storage});f.sdk.register('one',value=>{host=value;});
 const journal=host.commandJournal('apply',journalOptions);assert.equal(journal.read(),null);assert.equal(journal.problem(),null);
 const input={...savedIntent};assert.equal(journal.write(input),true);input.preview_id='mutated';assert.deepEqual(journal.read(),savedIntent);
 const read=journal.read();read.operation_id='mutated';assert.deepEqual(journal.read(),savedIntent);
 assert.equal(host.commandJournal('apply',journalOptions),journal);
 const reloaded=fixture(undefined,{storage});let next;reloaded.sdk.register('one',value=>{next=value.commandJournal('apply',journalOptions);});
 assert.deepEqual(next.read(),savedIntent);assert.equal(next.write(next.read()),true);assert.equal(next.clear(),true);assert.equal(next.read(),null);
 f.sdk.dispose('one');assert.throws(()=>journal.read(),/disposed/);
});
test('command journal namespaces installation, actor, project and plugin',()=>{
 const storage=memoryStorage();const create=(options,plugin='one',projectId='a'.repeat(32))=>{const f=fixture(undefined,{storage,...options});let journal;f.sdk.register(plugin,host=>{journal=host.commandJournal('apply',{...journalOptions,projectId});});return journal;};
 assert.equal(create({}).write(savedIntent),true);
 assert.equal(create({user:'2'}).read(),null);assert.equal(create({installation:'other'}).read(),null);assert.equal(create({},'two').read(),null);assert.equal(create({},'one','d'.repeat(32)).read(),null);
 assert.deepEqual(create({}).read(),savedIntent);
});
test('command journal fails closed for stale CAS, corrupt and blocked storage',()=>{
 const storage=memoryStorage();let journal;const f=fixture(undefined,{storage});f.sdk.register('one',host=>{journal=host.commandJournal('apply',journalOptions);});
 assert.equal(journal.write(savedIntent),true);const key=[...storage.values.keys()][0];storage.setItem(key,storage.getItem(key)+' ');
 assert.equal(journal.write(savedIntent),false);assert.equal(journal.clear(),false);assert.equal(journal.problem(),'command_journal_changed');
 storage.setItem(key,'corrupt');const broken=fixture(undefined,{storage});let corrupt;broken.sdk.register('one',host=>{corrupt=host.commandJournal('apply',journalOptions);});
 assert.equal(corrupt.read(),null);assert.equal(corrupt.write(savedIntent),false);assert.equal(corrupt.problem(),'command_journal_storage');
 const denied=fixture(undefined,{storage:{getItem(){throw Error('disabled');},setItem(){throw Error('disabled');}}});let blocked;denied.sdk.register('one',host=>{blocked=host.commandJournal('apply',journalOptions);});assert.equal(blocked.write(savedIntent),false);assert.equal(blocked.clear(),false);
});
test('a pending command cannot be replaced or mutated into an invalid payload',()=>{
 let host;const f=fixture();f.sdk.register('one',value=>{host=value;});const journal=host.commandJournal('apply',journalOptions);
 assert.equal(journal.write(savedIntent),true);assert.equal(journal.write({...savedIntent,operation_id:'different'}),false);assert.equal(journal.problem(),'command_journal_invalid');assert.deepEqual(journal.read(),savedIntent);
 assert.throws(()=>host.commandJournal('../escape',journalOptions),/command name/);
});

test('command journal UTF-8 limit accepts a Unicode boundary and rejects larger multibyte text',()=>{
 const options={validate:value=>typeof value?.text==='string'};
 const overhead=Buffer.byteLength(JSON.stringify({text:''}),'utf8');
 const capacity=256*1024-overhead;
 const boundary={text:'猫'.repeat(Math.floor(capacity/3))+'a'.repeat(capacity%3)};
 assert.equal(Buffer.byteLength(JSON.stringify(boundary),'utf8'),256*1024);
 let accepted;fixture().sdk.register('one',host=>{accepted=host.commandJournal('unicode',options);});
 assert.equal(accepted.write(boundary),true);assert.deepEqual(accepted.read(),boundary);
 const storage=memoryStorage();let rejected;fixture(undefined,{storage}).sdk.register('one',host=>{rejected=host.commandJournal('unicode',options);});
 const tooLarge={text:boundary.text+'猫'};assert.ok(JSON.stringify(tooLarge).length<256*1024);
 assert.equal(rejected.write(tooLarge),false);assert.equal(rejected.problem(),'command_journal_invalid');assert.equal(storage.values.size,0);
});

function wizardFixture(options={}) {
 const calls=[],callbacks=new Map();let saved=null,host,cleaned=0;
 const bridge={
  read(id){calls.push(['read',id]);return saved;},
  async write(id,value){calls.push(['write',id,value]);saved=value;return true;},
  async suggest(id,value){calls.push(['suggest',id,value]);return true;},
  busy(id,value){calls.push(['busy',id,value]);},
  onReady(id,callback,options){calls.push(['onReady',id,options]);callbacks.set(id,callback);return ()=>{cleaned++;callbacks.delete(id);};}
 };
 const f=fixture(undefined,{surface:'dashboard',projectId:null,slots:['wizard.start'],wizardBridge:bridge,...options});
 f.sdk.register('one',value=>{host=value;});
 return {...f,host,calls,callbacks,bridge,cleaned:()=>cleaned};
}

test('wizard bridge requires a dashboard declaration and supports the new start slot',()=>{
 const allowed=wizardFixture();assert.ok(allowed.host.wizard);assert.ok(Object.isFrozen(allowed.host.wizard));
 assert.equal(allowed.host.wizard.read(),null);allowed.host.mount('Import',{slot:'wizard.start'});
 assert.equal(allowed.document.body.children.length,1);
 for(const options of [{surface:'editor'},{surface:'translator'},{slots:[]}]){
  const denied=wizardFixture(options);assert.ok(!('wizard' in denied.host));
 }
 assert.ok(wizardFixture({slots:['wizard.context']}).host.wizard);
 let other;allowed.sdk.register('two',value=>{other=value;});assert.ok(!('wizard' in other));
 assert.throws(()=>other.mount('Import',{slot:'wizard.start'}),/not declared/);
});

test('wizard draft and suggestions forward only cloned JSON through the core owner',async()=>{
 const f=wizardFixture(),input={source:{id:'v211'},choices:['cover', 'characters']};
 assert.equal(await f.host.wizard.write(input),true);input.source.id='changed';
 const read=f.host.wizard.read();assert.equal(read.source.id,'v211');read.choices.push('later');
 assert.equal(f.host.wizard.read().choices.length,2);
 const suggestion={name:'Island',prompt:'Translate carefully.'};
 assert.equal(await f.host.wizard.suggest(suggestion),true);suggestion.prompt='changed';
 assert.equal(f.calls.at(-1)[0],'suggest');assert.equal(f.calls.at(-1)[1],'one');assert.equal(f.calls.at(-1)[2].prompt,'Translate carefully.');
 assert.equal(await f.host.wizard.write(null),true);assert.equal(f.host.wizard.read(),null);
});

test('wizard enrichment declaration selects the late lifecycle without exposing a stage override',async()=>{
 const early=wizardFixture();early.host.wizard.onReady(()=>true);
 assert.equal(JSON.stringify(early.calls.at(-1)),JSON.stringify(['onReady','one',{stage:'project'}]));
 const late=wizardFixture({slots:['wizard.enrichment']});assert.ok(late.host.wizard);
 late.host.mount('Enrichment',{slot:'wizard.enrichment'});assert.equal(late.document.body.children.length,1);
 late.host.wizard.onReady(()=>true,{stage:'project'});
 assert.equal(JSON.stringify(late.calls.at(-1)),JSON.stringify(['onReady','one',{stage:'enrichment'}]));
 assert.equal(await late.callbacks.get('one')({projectId:'a'.repeat(32)}),true);
 for(const surface of ['editor','translator']){
  const denied=wizardFixture({surface,slots:['wizard.enrichment']});assert.ok(!('wizard' in denied.host));
  assert.throws(()=>denied.host.mount('Enrichment',{slot:'wizard.enrichment'}),/unavailable on this surface/);
 }
});

test('the wizard plugin owner cannot become the reserved native host owner or enlarge its budget',async()=>{
 const f=wizardFixture();
 assert.throws(()=>f.sdk.register('game_assets',()=>{}),/disabled, unknown/);
 await f.host.wizard.write({id:'game_assets',data:{source:'scene.int'}});
 assert.equal(f.calls.at(-1)[1],'one');
 await assert.rejects(f.host.wizard.write({id:'game_assets',payload:'x'.repeat(256*1024)}),/256 KiB/);
 assert.equal(f.calls.filter(call=>call[0]==='write').length,1);
});

test('wizard data validation rejects executables, cycles and non-JSON values before core writes',async()=>{
 const f=wizardFixture();let getterCalls=0;const getter={};Object.defineProperty(getter,'text',{enumerable:true,get(){getterCalls++;return 'private';}});
 const cycle={};cycle.self=cycle;
 const candidates=[()=>{},[],undefined,{run(){}},{value:NaN},{value:Infinity},{value:undefined},{value:1n},{value:new Date()}, {value:new Map()}, {value:new Set()},getter,cycle,{array:Array(2)},new (class Private {})()];
 for(const input of candidates) await assert.rejects(f.host.wizard.write(input),/wizard data|too complex/);
 assert.equal(getterCalls,0);assert.equal(f.calls.length,0);
 for(const input of [{folder:'Island'},{name:200},{name:'a'.repeat(201)},{prompt:'a'.repeat(100001)},null]) await assert.rejects(f.host.wizard.suggest(input),/suggestion/);
 assert.equal(f.calls.length,0);
 assert.equal(await f.host.wizard.suggest({name:'a'.repeat(200)}),true);
 assert.equal(await f.host.wizard.suggest({prompt:'a'.repeat(100000)}),true);
});

test('wizard draft enforces encoded UTF-8 size and never invokes inherited serializers',async()=>{
 const f=wizardFixture(),overhead=Buffer.byteLength(JSON.stringify({text:''}),'utf8'),capacity=256*1024-overhead;
 const boundary={text:'猫'.repeat(Math.floor(capacity/3))+'a'.repeat(capacity%3)};
 assert.equal(await f.host.wizard.write(boundary),true);
 await assert.rejects(f.host.wizard.write({text:boundary.text+'猫'}),/256 KiB/);
 let serialized=0;class CustomArray extends Array {toJSON(){serialized++;return 'executable';}}
 assert.equal(await f.host.wizard.write({values:new CustomArray('safe')}),true);
 assert.equal(serialized,0);assert.equal(f.host.wizard.read().values[0],'safe');
});

test('wizard ready callbacks use canonical project IDs, boolean results and idempotent cleanup',async()=>{
 const f=wizardFixture();let observed;
 const unsubscribe=f.host.wizard.onReady(async value=>{observed=value;return true;});
 const callback=f.callbacks.get('one'),input={projectId:'a'.repeat(32),private:'ignored'};
 assert.equal(await callback(input),true);assert.equal(JSON.stringify(observed),JSON.stringify({projectId:input.projectId}));
 assert.notEqual(observed,input);await assert.rejects(callback({projectId:'Island'}),/Project ID|project ID/);
 unsubscribe();unsubscribe();assert.equal(f.cleaned(),1);assert.equal(f.callbacks.size,0);
 await assert.rejects(callback(input),/disposed/);
 const bad=f.host.wizard.onReady(async()=>undefined);await assert.rejects(f.callbacks.get('one')(input),/ready result/);bad();
 assert.throws(()=>f.host.wizard.onReady(null),/callback/);
});

test('wizard disposal removes subscriptions and rejects asynchronous completions',async()=>{
 const f=wizardFixture();let finish;
 f.host.wizard.onReady(()=>new Promise(resolve=>{finish=resolve;}));
 const pending=f.callbacks.get('one')({projectId:'a'.repeat(32)});
 f.sdk.dispose('one');assert.equal(f.cleaned(),1);finish(true);await assert.rejects(pending,/disposed/);
 assert.throws(()=>f.host.wizard.read(),/disposed/);await assert.rejects(f.host.wizard.write({}),/disposed/);
 const other=wizardFixture();let settle;
 other.bridge.write=()=>new Promise(resolve=>{settle=resolve;});
 const writing=other.host.wizard.write({});other.sdk.dispose('one');settle(true);await assert.rejects(writing,/disposed/);
});

test('missing or malformed core wizard bridge fails closed without plugin DOM mutation',async()=>{
 const f=wizardFixture({wizardBridge:null});assert.equal(f.document.body.children.length,0);
 assert.throws(()=>f.host.wizard.read(),/unavailable/);await assert.rejects(f.host.wizard.write({}),/unavailable/);
 await assert.rejects(f.host.wizard.suggest({name:'Island'}),/unavailable/);assert.throws(()=>f.host.wizard.onReady(async()=>true),/unavailable/);
 const bad=wizardFixture();bad.bridge.write=async()=>null;await assert.rejects(bad.host.wizard.write({}),/write result/);
 bad.bridge.suggest=async()=>({ok:true});await assert.rejects(bad.host.wizard.suggest({}),/suggestion result/);
 bad.bridge.onReady=()=>null;assert.throws(()=>bad.host.wizard.onReady(async()=>true),/disposer/);
});

test('wizard preparation lock is boolean, scoped and released on disposal or setup rollback',()=>{
 const f=wizardFixture();assert.throws(()=>f.host.wizard.busy('yes'),/busy state/);
 f.host.wizard.busy(true);assert.equal(JSON.stringify(f.calls.at(-1)),JSON.stringify(['busy','one',true]));
 f.sdk.dispose('one');assert.equal(JSON.stringify(f.calls.at(-1)),JSON.stringify(['busy','one',false]));
 const other=wizardFixture();other.host.wizard.busy(true);other.host.wizard.busy(false);const count=other.calls.length;
 other.sdk.dispose('one');assert.equal(other.calls.length,count);
 const rollback=wizardFixture();rollback.sdk.dispose('one');
 rollback.sdk.register('one',host=>{host.wizard.busy(true);throw Error('failed');});
 assert.equal(JSON.stringify(rollback.calls.slice(-2)),JSON.stringify([['busy','one',true],['busy','one',false]]));
});
