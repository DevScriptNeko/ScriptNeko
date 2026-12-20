"use strict";
const {test}=require('node:test');
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const path=require('node:path'),crypto=require('node:crypto');
function snapshot(extra={}){
 const entries=['en','pl','ko'].map(language=>JSON.parse(fs.readFileSync(path.join(__dirname,'../locales',language+'.json'),'utf8')));
 const value={schema_version:1,default_language:'en',languages:entries.map(({language,name,native_name,direction})=>({language,name,native_name,direction})),catalogs:Object.fromEntries(entries.map(({language,messages})=>[language,messages])),diagnostics:[],...extra};
 value.revision=crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');return value;
}
function wire(full,language='en'){
 if(!full.languages.some(item=>item.language===language))language='en';
 return {...full,language,catalogs:Object.fromEntries([...new Set(['en',language])].map(key=>[key,full.catalogs[key]]))};
}
function runtime({initial=snapshot(),stored=null,fetch=null,blockedStorage=false}={}) {
 const values=new Map(stored?[['gtr_lang',stored]]:[]),events=[],elements=[];
 function element(attributes={}) {
  const attrs=new Map(Object.entries(attributes));
  const node={textContent:'',innerHTML:'',isConnected:true,dataset:{},children:[],handlers:new Map(),getAttribute:key=>attrs.get(key)??null,
   setAttribute:(key,value)=>attrs.set(key,String(value)),hasAttribute:key=>attrs.has(key),removeAttribute:key=>attrs.delete(key),
   append(child){this.children.push(child);},replaceChildren(){this.children=[];},after(){},addEventListener(name,handler){this.handlers.set(name,handler);}};
  elements.push(node);return node;
 }
 const select=element();select.value='';Object.defineProperty(select,'options',{get(){return this.children;}});
 const bootstrap={textContent:JSON.stringify(wire(initial,initial.language||stored||'en'))};
 const document={documentElement:element(),querySelectorAll:selector=>selector.startsWith('select#')?[select]:elements.filter(node=>node.hasAttribute(selector.slice(1,-1))),
  getElementById:id=>id==='scriptneko-localization-bootstrap'?bootstrap:id==='language-select'?select:elements.find(node=>node.id===id)||null,
  createElement:()=>element(),addEventListener(){},dispatchEvent:event=>{events.push(event);return true;}};
 const handlers=new Map();
 const context=vm.createContext({document,addEventListener:(name,handler)=>handlers.set(name,handler),fetch:async url=>{const requested=new URL(url,'http://localhost').searchParams.get('language')||'en';const response=fetch?await fetch(url):{ok:true,json:async()=>initial};return {...response,json:async()=>wire(await response.json(),requested)};},localStorage:{getItem:key=>{if(blockedStorage)throw Error('blocked');return values.get(key)??null;},setItem:(key,value)=>{if(blockedStorage)throw Error('blocked');values.set(key,String(value));}},
  CustomEvent:class {constructor(type,options){this.type=type;this.detail=options.detail;}}});
 vm.runInContext('window=globalThis',context);
 for(const file of ['i18n.js','workspace-i18n.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'../static',file),'utf8'),context,{filename:file});
 return {context,values,events,element,select,document,handlers};
}

test('declarative catalogs translate semantic UI while preserving user content',async()=>{
 const {context,element,events,select}=runtime();
 const title=element({'data-i18n':'v3.config.title'}),field=element({'data-i18n-placeholder':'v3.glossary.search'}),aria=element({'data-i18n-aria-label':'v3.shell.openNavigation'});
 const user=element();user.textContent='Projekty';
 await context.I18N.setLang('pl');assert.equal(title.textContent,'Konfiguracja tłumaczenia');assert.equal(aria.getAttribute('aria-label'),'Otwórz nawigację');
 await context.I18N.setLang('en');assert.equal(title.textContent,'Translation configuration');assert.equal(field.getAttribute('placeholder'),'Search terms or translations…');
 assert.equal(user.textContent,'Projekty');assert.equal(select.value,'en');assert.equal(events.at(-1).type,'i18n:changed');
 assert.equal(context.I18N.t('editor.glossary'),'Glossary');assert.equal(context.ScriptNekoWorkspaceI18n.text('tasks.priority.urgent'),'Urgent');
 assert.equal(context.I18N.register,undefined);
});

test('every missing entry falls back to English, including newly discovered languages',async()=>{
 const next=snapshot();delete next.catalogs.ko['v3.shell.openNavigation'];next.languages.push({language:'de',name:'German',native_name:'Deutsch',direction:'ltr'});next.catalogs.de={'v3.projects.heading':'Projekte'};
 const {context,select}=runtime({fetch:async()=>({ok:true,json:async()=>next})});
 await context.I18N.refresh();assert.equal(select.options.find(option=>option.value==='de').textContent,'Deutsch');
 await context.I18N.setLang('de');assert.equal(context.I18N.t('v3.projects.heading'),'Projekte');assert.equal(context.I18N.t('v3.shell.openNavigation'),'Open navigation');
 await context.I18N.setLang('ko');assert.equal(context.I18N.t('v3.shell.openNavigation'),'Open navigation');
});

test('invalid registry refresh is atomic and does not discard current translations',async()=>{
 const invalid=snapshot();invalid.catalogs.pl['not.english']='bad';
 const {context}=runtime({stored:'pl',fetch:async()=>({ok:true,json:async()=>invalid})});
 await assert.rejects(context.I18N.refresh(),/Invalid language message/);assert.equal(context.I18N.getLang(),'pl');assert.equal(context.I18N.t('v3.projects.heading'),'Projekty');
});

test('locale removal selects English; unsupported and prototype locales never enter catalogs',async()=>{
 const next=snapshot();next.languages=next.languages.filter(item=>item.language!=='pl');delete next.catalogs.pl;
 const {context,values,document}=runtime({stored:'pl',fetch:async()=>({ok:true,json:async()=>next})});
 await context.I18N.refresh();assert.equal(context.I18N.getLang(),'en');assert.equal(values.get('gtr_lang'),'en');assert.match(document.cookie,/scriptneko_ui_language=en;/);
 await context.I18N.setLang('constructor');assert.equal(values.get('gtr_lang'),'en');assert.equal(context.I18N.t('constructor'),'constructor');
 assert.equal(runtime({stored:'unknown'}).context.I18N.getLang(),'en');
});

test('parameter labels preserve literal values across languages and unsafe HTML is inert',async()=>{
 const initial=snapshot();initial.catalogs.en['test.safeHtml']='AI-powered <b>game translation</b><img src=x onerror=alert(1)>';
 const {context,element}=runtime({initial}),label=element();
 context.ScriptNekoWorkspaceI18n.label(label,'glossary.deleteSelected','text',{count:3});
 assert.equal(label.textContent,'Delete selected (3)');await context.I18N.setLang('pl');assert.equal(label.textContent,'Usuń zaznaczone (3)');
 const html=element({'data-i18n':'test.safeHtml','data-i18n-html':''});
 await context.I18N.setLang('en');assert.equal(html.innerHTML,'AI-powered <b>game translation</b>&lt;img src=x onerror=alert(1)&gt;');
});

test('discovery coalesces reads without losing a language choice made while fetching',async()=>{
 let resolve,calls=0;const promise=new Promise(done=>resolve=done);
 const initial=snapshot();initial.language='pl';
 const {context}=runtime({initial,stored:'pl',fetch:async()=>{calls++;return promise;}});
 const first=context.I18N.refresh(),second=context.I18N.refresh();assert.equal(first,second);await context.I18N.setLang('en');
 resolve({ok:true,json:async()=>snapshot()});await first;assert.equal(calls,1);assert.equal(context.I18N.getLang(),'en');
});

test('out-of-order lazy loads cannot replace the latest selected language',async()=>{
 const full=snapshot();full.languages.push({language:'de',name:'German',native_name:'Deutsch',direction:'ltr'});full.catalogs.de={'v3.projects.heading':'Projekte'};
 const deliveries=new Map();
 const {context}=runtime({initial:full,fetch:url=>new Promise(resolve=>deliveries.set(new URL(url,'http://localhost').searchParams.get('language'),resolve))});
 const german=context.I18N.setLang('de'),polish=context.I18N.setLang('pl');assert.equal(context.I18N.getLang(),'en');
 deliveries.get('pl')({ok:true,json:async()=>full});await polish;assert.equal(context.I18N.getLang(),'pl');
 deliveries.get('de')({ok:true,json:async()=>full});await german;assert.equal(context.I18N.getLang(),'pl');assert.equal(context.I18N.t('v3.projects.heading'),'Projekty');
});

test('first stored-language migration awaits a single catalog and writes the server cookie',async()=>{
 const initial=snapshot();initial.language='en';let calls=0;
 const {context,document}=runtime({initial,stored:'pl',fetch:async()=>{calls++;return{ok:true,json:async()=>initial};}});
 assert.equal(context.I18N.getLang(),'en');await context.I18N.ready;assert.equal(context.I18N.getLang(),'pl');assert.equal(calls,1);
 assert.match(document.cookie,/^scriptneko_ui_language=pl; Path=\/;.*SameSite=Lax/);
});


test('right-to-left metadata and blocked optional storage work without another code path',async()=>{
 const next=snapshot();next.languages.push({language:'ar',name:'Arabic',native_name:'العربية',direction:'rtl'});next.catalogs.ar={};
 const {context,document}=runtime({blockedStorage:true,fetch:async()=>({ok:true,json:async()=>next})});await context.I18N.refresh();await context.I18N.setLang('ar');
 assert.equal(document.documentElement.getAttribute('dir'),'rtl');assert.equal(context.I18N.t('v3.projects.heading'),'Projects');
});

test('language storage events use the same atomic asynchronous owner',async()=>{
 let deliver;
 const initial=snapshot();
 const {context,handlers}=runtime({fetch:()=>new Promise(resolve=>deliver=resolve)});
 handlers.get('storage')({key:'gtr_lang',newValue:'pl'});
 assert.equal(context.I18N.getLang(),'en');
 deliver({ok:true,json:async()=>initial});
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(context.I18N.getLang(),'pl');
});

test('attribute translation preserves option-group children and responsive cell content',async()=>{
 const initial=snapshot();initial.catalogs.en['test.responsiveName']='Name';initial.catalogs.pl['test.responsiveName']='Imię';
 const {context,element}=runtime({initial});
 const group=element({'data-i18n-label':'editor.wholeFile'}),cell=element({'data-i18n-data-label':'test.responsiveName'});
 const option=element();group.append(option);cell.textContent='Literal name';
 await context.I18N.setLang('pl');
 assert.equal(group.getAttribute('label'),'── Cały plik ──');assert.equal(group.children[0],option);
 assert.equal(cell.getAttribute('data-label'),'Imię');assert.equal(cell.textContent,'Literal name');
});

test('malformed parameter and control-character catalogs cannot replace accepted text',async()=>{
 for(const invalidText of ['Title {unexpected}', 'Title\u0000']) {
  const full=snapshot();full.catalogs.pl['v3.projects.heading']=invalidText;
  const {context}=runtime({fetch:async()=>({ok:true,json:async()=>full})});
  await assert.rejects(context.I18N.setLang('pl'),/Invalid language message/);
  assert.equal(context.I18N.getLang(),'en');assert.equal(context.I18N.t('v3.projects.heading'),'Projects');
 }
});

test('a stale failed catalog discovery does not report failure after a successful language choice',async()=>{
 const initial=snapshot();initial.language='pl';let reject;
 const {context,document}=runtime({initial,stored:'pl',fetch:()=>new Promise((resolve,fail)=>reject=fail)});
 const refresh=context.I18N.refresh();await context.I18N.setLang('en');
 const status=document.getElementById('language-catalog-status');assert.equal(status.hidden,true);
 reject(Error('Offline'));await assert.rejects(refresh,/Offline/);
 assert.equal(status.hidden,true);assert.equal(context.I18N.getLang(),'en');
});

test('all bundled languages load real text and direction through the browser registry',async()=>{
 const full=snapshot();
 for(const file of fs.readdirSync(path.join(__dirname,'../locales')).filter(file=>file.endsWith('.json'))){
  const entry=JSON.parse(fs.readFileSync(path.join(__dirname,'../locales',file),'utf8'));
  if(full.languages.some(item=>item.language===entry.language))continue;
  const {language,name,native_name,direction,messages}=entry;
  full.languages.push({language,name,native_name,direction});full.catalogs[language]=messages;
 }
 const {context,document,select,element}=runtime({initial:full,fetch:async()=>({ok:true,json:async()=>full})});
 const heading=element({'data-i18n':'v3.projects.heading'});
 for(const locale of full.languages){
  await context.I18N.setLang(locale.language);
  assert.equal(context.I18N.getLang(),locale.language);
  assert.equal(document.documentElement.getAttribute('lang'),locale.language);
  assert.equal(document.documentElement.getAttribute('dir'),locale.direction);
  assert.equal(heading.textContent,full.catalogs[locale.language]['v3.projects.heading']);
  assert.equal(select.value,locale.language);
  assert.ok(!context.I18N.t('v3.projects.dialoguesCount',{done:3,total:10}).includes('{done}'));
 }
 assert.equal(select.options.length,full.languages.length);
});
