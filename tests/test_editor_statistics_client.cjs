'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const Statistics = require('../static/editor-statistics.js');
const Lifetime = require('../static/editor-lifetime.js');
const english = require('../locales/en.json').messages;
const polish = require('../locales/pl.json').messages;
const id = '1'.repeat(32);
const stage = (untranslated,translated,edited,approved) => ({untranslated,translated,edited,approved});
function page() {return {success:true,project_id:id,project:{total_files:12,completed_files:3,total_dialogues:1200,total_edits:76,total_chars:4320,total_words:910,pipeline_dialogues:stage(300,300,300,300),pipeline_files:stage(0,9,0,3)},leaderboard:[{username:'<Alice>',edits:45}],user:{edits:9,comments:2},username:'<Alice>',activity:[{day:'2024-03-01',cnt:2},{day:'2024-03-02',cnt:7}],activity_today:'2024-03-02'};}
function summary() {return {success:true,project_id:id,overview:{total:1200,translated:600,file_count:12,speaker_count:1,source_chars:4320,target_chars:2210,last_modified:null},files:[{file_key:'<a>.json',total:1200,translated:600,last_modified:null}],speakers:[{speaker:'<Bob>',total:1200,translated:600}]};}
const tick = () => new Promise(resolve => setImmediate(resolve));
function deferred() {let resolve,reject; const promise=new Promise((yes,no)=>{resolve=yes;reject=no;}); return {promise,resolve,reject};}

test('statistics require matching canonical identity and complete, finite nonnegative counters',()=>{
    assert.equal(Statistics.validPage(page(),id),true);assert.equal(Statistics.validSummary(summary(),id),true);
    for(const change of [r=>r.project_id='wrong',r=>r.project.total_edits=NaN,r=>r.project.completed_files=13,r=>r.project.pipeline_files.approved=99,r=>r.user.edits=-1,r=>r.activity_today='2024-02-30',r=>r.activity.push(r.activity[0]),r=>r.username=null]) {
        const r=page();change(r);assert.equal(Statistics.validPage(r,id),false);
    }
    for(const change of [r=>r.project_id='wrong',r=>r.overview.translated=1201,r=>r.overview.source_chars=Infinity,r=>r.files[0].translated=-2,r=>delete r.overview.target_chars,r=>r.speakers[0].total=null]) {
        const r=summary();change(r);assert.equal(Statistics.validSummary(r,id),false);
    }
});
test('activity uses the server UTC calendar, fills gaps and crosses leap days',()=>{
    const series=Statistics.activitySeries(page().activity,'2024-03-02',7);
    assert.equal(series.length,7);assert.equal(series[0].day,'2024-02-25');assert.deepEqual(series.at(-1),{day:'2024-03-02',cnt:7});
    assert.deepEqual(series[4],{day:'2024-02-29',cnt:0});
    assert.throws(()=>Statistics.activitySeries([],'2023-02-29',30),/calendar/);
});
test('activity levels retain thresholds without implying authorization roles',()=>{
    assert.deepEqual([0,1,100,500,2000,10000].map(value=>Statistics.rank(value).key),['new','beginner','translator','veteran','expert','legend']);
});

// Only the DOM operations used by the view owner are modeled here. Browser
// rendering/layout stays in the V3 Playwright acceptance suite.
class Node extends EventTarget {
    constructor(document,id=''){super();this.document=document;this.id=id;this.dataset={};this.style={};this.attrs={};this.children=[];this.html='';this.handlers=new Set();}
    set innerHTML(value){this.html=value;this.children=[];for(const match of value.matchAll(/id="([^"]+)"/g))this.document.nodes.set(match[1],new Node(this.document,match[1]));}
    get innerHTML(){return this.html;}
    setAttribute(key,value){this.attrs[key]=value;}
    getAttribute(key){return this.attrs[key]||null;}
    replaceChildren(...children){this.html='';this.children=children;}
    addEventListener(type,handler,options){super.addEventListener(type,handler,options);if(type==='click')this.handlers.add(handler);}
    removeEventListener(type,handler,options){super.removeEventListener(type,handler,options);if(type==='click')this.handlers.delete(handler);}
    contains(){return true;}
    closest(){return this;}
    hasAttribute(name){return Object.hasOwn(this.attrs,name);}
    querySelector(){return null;}
    clickFrom(button){for(const handler of [...this.handlers])handler({target:button});}
}
class Button extends Node {constructor(document){super(document);this.disabled=false;}}
function fixture(transport={},initialLanguage='en',customCatalog={}) {
    const document=new EventTarget();document.nodes=new Map();document.getElementById=id=>document.nodes.get(id)||null;
    document.createElement=tag=>tag==='button'?new Button(document):new Node(document);
    document.defaultView={AbortController,CustomEvent,Element:Node,HTMLButtonElement:Button};document.body=new Node(document);document.body.dataset.v3Tab='statistics';
    for(const name of ['stats-modal','stats-modal-body'])document.nodes.set(name,new Node(document,name));
    const requests=[],summaryRequest=transport.summary||(()=>Promise.resolve(summary())),pageRequest=transport.page||(()=>Promise.resolve(page()));
    let language=initialLanguage;
    const dictionaries={en:english,pl:polish,de:customCatalog};
    const owner=Statistics.create({document,projectId:id,esc:value=>String(value||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'),
        readLanguage:()=>language,t:(key,values={})=>(dictionaries[language]?.[key]||english[key]||key).replace(/\{(\w+)\}/g,(match,name)=>Object.hasOwn(values,name)?String(values[name]):match),
        createLifetime:()=>Lifetime.create(globalThis),request:signal=>{requests.push({section:'summary',signal});return summaryRequest(signal);},requestPage:signal=>{requests.push({section:'page',signal});return pageRequest(signal);}});
    return {owner,document,requests,body:document.getElementById('stats-modal-body'),get:name=>document.getElementById(name),
        setLanguage:value=>{language=value;document.dispatchEvent(new CustomEvent('i18n:changed',{detail:{language}}));}};
}
test('independent summary errors render immediately while analytics are held',async()=>{
    const held=deferred(),f=fixture({page:()=>held.promise,summary:()=>Promise.resolve({success:false,error:'summary unavailable'})});
    f.owner.open();await tick();
    assert.equal(f.get('v3-statistics-breakdown').children[0].textContent,'summary unavailable');
    assert.equal(f.get('v3-statistics-breakdown').children[1].dataset.statsRetry,'summary');
    assert.equal(f.get('v3-statistics-analytics').attrs['aria-busy'],'true');
    held.resolve(page());await tick();assert.match(f.get('v3-statistics-analytics').innerHTML,/25\.0%/);f.owner.dispose();
});
test('view displays distinct file completion and translated-content metrics and escapes untrusted labels',async()=>{
    const f=fixture();f.owner.open();await tick();
    assert.doesNotMatch(f.body.innerHTML,/v3-statistics-toolbar|data-stats-refresh/);
    assert.doesNotMatch(f.body.innerHTML,/<h2|class="v3-statistics-page"|<details class="sp-card/);
    assert.match(f.get('v3-statistics-analytics').innerHTML,/25\.0%/);assert.match(f.get('v3-statistics-breakdown').innerHTML,/50\.0%/);
    assert.match(f.get('v3-statistics-analytics').innerHTML,/&lt;Alice&gt;/);assert.match(f.get('v3-statistics-breakdown').innerHTML,/&lt;a&gt;\.json/);
    assert.doesNotMatch(f.get('v3-statistics-analytics').innerHTML,/onclick=/);f.owner.dispose();
});
test('close aborts both reads and late responses cannot paint a new open',async()=>{
    const pageOld=deferred(),summaryOld=deferred();let firstPage=true,firstSummary=true;
    const f=fixture({page:()=>{if(firstPage){firstPage=false;return pageOld.promise;}return Promise.resolve(page());},summary:()=>{if(firstSummary){firstSummary=false;return summaryOld.promise;}return Promise.resolve(summary());}});
    f.owner.open();assert.equal(f.requests.length,2);f.owner.close();assert.ok(f.requests.every(r=>r.signal.aborted));
    f.owner.open();await tick();const analytics=f.get('v3-statistics-analytics').innerHTML,details=f.get('v3-statistics-breakdown').innerHTML;
    pageOld.resolve({success:false,error:'old page'});summaryOld.resolve({success:false,error:'old summary'});await tick();
    assert.equal(f.get('v3-statistics-analytics').innerHTML,analytics);assert.equal(f.get('v3-statistics-breakdown').innerHTML,details);f.owner.dispose();
});
test('refresh aborts prior reads and an invalid correlation never replaces current results',async()=>{
    const held=deferred();let first=true;const f=fixture({page:()=>{if(first){first=false;return held.promise;}const r=page();r.project_id='2'.repeat(32);return Promise.resolve(r);}});
    f.owner.open();const old=f.requests[0];await f.owner.refresh();assert.equal(old.signal.aborted,true);
    assert.equal(f.get('v3-statistics-analytics').children[1].dataset.statsRetry,'page');
    held.resolve(page());await tick();assert.equal(f.get('v3-statistics-analytics').children[1].dataset.statsRetry,'page');f.owner.dispose();
});
test('failed transport renders a retry and retry fetches only its failed section',async()=>{
    let calls=0;const f=fixture({summary:()=>++calls===1?Promise.reject(new Error('connection lost')):Promise.resolve(summary())});
    f.owner.open();await tick();const button=f.get('v3-statistics-breakdown').children[1];assert.equal(button.dataset.statsRetry,'summary');
    f.body.clickFrom(button);await tick();assert.match(f.get('v3-statistics-breakdown').innerHTML,/50\.0%/);
    assert.equal(f.requests.filter(r=>r.section==='page').length,1);assert.equal(calls,2);f.owner.dispose();
});
test('suspend invalidates reads and removes listeners; resume binds exactly one owner',async()=>{
    const f=fixture();f.owner.open();await tick();for(let i=0;i<20;i++){f.owner.suspend();assert.equal(f.body.handlers.size,0);f.owner.resume();await tick();assert.equal(f.body.handlers.size,1);}
    f.owner.dispose();assert.equal(f.body.handlers.size,0);const count=f.requests.length;f.owner.open();await f.owner.refresh();assert.equal(f.requests.length,count);
});
test('docked routing opens the statistics tab before reads and returns through the editor tab',async()=>{
    const f=fixture(),tabs=[];f.get('stats-modal').dataset.v3Panel='statistics';f.document.body.dataset.v3Tab='editor';
    f.document.addEventListener('v3:show-tab',event=>tabs.push(event.detail.tab));
    f.owner.open();assert.deepEqual(tabs,['statistics']);assert.equal(f.requests.length,0);
    f.document.body.dataset.v3Tab='statistics';f.owner.open();await tick();f.owner.close();assert.deepEqual(tabs,['statistics','editor']);
    f.document.body.dataset.v3Tab='editor';f.owner.close();f.owner.dispose();
});

test('a partial custom language uses the shared English fallback and preserves chart selections without fetching',async()=>{
    const catalog={'editor.statistics.activity':'Team-Aktivität'};
    const f=fixture({},'en',catalog);
    f.owner.open();await tick();
    const mode=new Button(f.document);mode.dataset.mode='files';f.body.clickFrom(mode);
    const days=new Button(f.document);days.dataset.days='7';f.body.clickFrom(days);
    const requests=f.requests.length;
    f.setLanguage('de');
    const html=f.get('v3-statistics-analytics').innerHTML;
    assert.match(html,/Team-Aktivität/);assert.match(html,/Completed files/);
    assert.match(html,/data-mode="files" aria-pressed="true"/);
    assert.match(html,/data-days="7" aria-pressed="true"/);
    assert.equal((html.match(/<rect x=/g)||[]).length,7);
    assert.match(html,/1\.200/);assert.equal(f.requests.length,requests);
    assert.match(f.get('v3-statistics-breakdown').innerHTML,/Translation details|Progress by file/);
    catalog['editor.statistics.activity']='Neue Team-Aktivität';f.setLanguage('de');
    assert.match(f.get('v3-statistics-analytics').innerHTML,/Neue Team-Aktivität/);
    assert.equal(f.requests.length,requests);
    f.owner.dispose();
});

test('language pack captions remain inert in both text and HTML attribute sinks',async()=>{
    const attack='\"><img src=x onerror=alert(1)> & unsafe';
    const f=fixture({},'de',Object.fromEntries(['activity','chart','days7','days30','translated'].map(key=>['editor.statistics.'+key,attack])));
    f.owner.open();await tick();
    const html=f.get('v3-statistics-analytics').innerHTML;
    assert.match(html,/&quot;&gt;&lt;img src=x onerror=alert\(1\)&gt; &amp; unsafe/);
    assert.doesNotMatch(html,/<img src=x/);assert.doesNotMatch(html,/aria-label=""><img/);
    f.owner.dispose();
});
