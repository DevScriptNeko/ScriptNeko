'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {create}=require('../static/editor-lifetime.js');

function fixture(options={}) {
    class Control extends EventTarget {
        constructor(){super();this.children=[];this.innerHTML='';}
        contains(){return false;}
        replaceChildren(...children){this.children=children;}
        append(...children){this.children.push(...children);}
        setAttribute(){}
        removeAttribute(){}
        before(control){controls.set(control.id,control);}
    }
    const search=new Control();search.value=options.query||'';
    const controls=new Map([['file-list',new Control()],['editor-file-search',search]]);
    let language='en';
    const dictionaries=options.translate?Object.fromEntries(['en','pl'].map(lang=>[lang,JSON.parse(fs.readFileSync(path.join(__dirname,'../locales',lang+'.json'),'utf8')).messages])):null;
    const document=Object.assign(new EventTarget(),{
        getElementById:id=>controls.get(id)||null,createElement:()=>new Control(),
        createTextNode:text=>({textContent:text}),querySelectorAll:()=>[],activeElement:null
    });
    const context=vm.createContext({document});
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/editor-files.js'),'utf8'),context);
    const pending=[];
    const catalogue=context.ScriptNekoEditorFiles.create({document,isAdmin:true,
        createLifetime:()=>create({setTimeout,clearTimeout,setInterval,clearInterval}),
        readCatalog:()=>new Promise(resolve=>pending.push(resolve)),selectedFileKey:()=>null,
        assignmentTriggerId:()=>null,assignmentControlId:()=>'',assign(){},select:async()=>true,
        acceptSelectedWorkflow(){},advancedFileKeys:()=>null,currentUserName:()=>'',refreshPresence(){},
        resumeStartup:async()=>{},t:key=>dictionaries?(dictionaries[language][key]||dictionaries.en[key]||key):key,esc:text=>text});
    return {catalogue,pending,document,list:controls.get('file-list'),search,setLanguage:value=>{language=value;}};
}

test('overlapping catalogue readers settle on the newest accepted read without retry amplification',async()=>{
    const {catalogue,pending}=fixture();let olderSettled=false;
    const older=catalogue.refresh().then(value=>{olderSettled=true;return value;});
    const newer=catalogue.refresh();
    pending[0]({success:true,files:[]});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(olderSettled,false,'a superseded reader waits for the current read');
    assert.equal(pending.length,2,'waiting must not create another request');
    const accepted={success:true,files:[]};pending[1](accepted);
    assert.equal(await newer,accepted);assert.equal(await older,accepted);
    assert.equal(catalogue.available(),true);assert.equal(pending.length,2);
});

test('suspended catalogue reads cancel without waiting on their own superseded promise',async()=>{
    const {catalogue,pending}=fixture();
    const before=catalogue.refresh();catalogue.suspend();
    pending[0]({success:true,files:[]});
    assert.equal((await before).code,'cancelled');
    catalogue.resume();const after=catalogue.refresh();
    const accepted={success:true,files:[]};pending[1](accepted);
    assert.equal(await after,accepted);assert.equal(catalogue.available(),true);
});

test('late cancelled failure cannot replace a resumed catalogue snapshot',async()=>{
    const {catalogue,pending}=fixture();
    const older=catalogue.refresh();catalogue.suspend();catalogue.resume();
    const current=catalogue.refresh();const accepted={success:true,files:[]};
    pending[1](accepted);assert.equal(await current,accepted);
    pending[0]({success:false,error:'Late obsolete failure'});
    assert.equal((await older).code,'cancelled');assert.equal(catalogue.available(),true);
});

const emptyText='No project files found.';
const filteredText='No files match the filter.';
const oneFile={file_key:'chapter.json',entry_count:2,translated_count:0,pipeline_status:'untranslated'};

test('catalogue refresh preserves a pointer click only for the same document',async t=>{
    const {chromium}=require('@playwright/test');
    const browser=await chromium.launch({headless:true});t.after(()=>browser.close());
    const page=await browser.newPage();
    await page.setContent('<html lang="en"><style>svg{width:1em}</style><div id="editor-files"><div id="file-list"></div></div></html>');
    for(const script of ['editor-lifetime.js','editor-files.js'])await page.addScriptTag({path:path.join(__dirname,'../static',script)});
    await page.evaluate(async file=>{
        const first={...file,document_id:'a'.repeat(32),workflow_revision:1,assigned_to:null};
        const second={...first,file_key:'second.json',document_id:'b'.repeat(32)},picks=[];
        const catalogue=ScriptNekoEditorFiles.create({
            document,isAdmin:false,createLifetime:()=>ScriptNekoEditorLifetime.create(window),
            readCatalog:async()=>({success:true,files:[first,second]}),selectedFileKey:()=>first.file_key,
            select:async item=>{picks.push([item.workflow_revision,item===catalogue.find(second.file_key)]);return true;},
            assignmentControlId:()=>'',acceptSelectedWorkflow(){},advancedFileKeys:()=>null,refreshPresence(){},
            t:key=>document.documentElement.lang+':'+key,esc:String
        });
        window.fixture={catalogue,second,picks};await catalogue.refresh();
    },oneFile);
    const row=page.locator('.file-item[data-file-key="second.json"]'),label=row.locator('.fl-file-label');
    const refresh=changes=>page.evaluate(changes=>{
        Object.assign(fixture.second,changes);return fixture.catalogue.refresh();
    },changes);
    async function clickAcrossRefresh(changes){
        const original=await row.elementHandle();
        await label.hover();await page.mouse.down();
        await refresh(changes);
        await page.mouse.up();
        return row.evaluate((current,original)=>({
            same:current===original,focused:document.activeElement===current,picks:fixture.picks
        }),original);
    }
    assert.deepEqual(await clickAcrossRefresh({workflow_revision:2}),{same:true,focused:true,picks:[[2,true]]});
    await refresh({entry_count:4,workflow_revision:3});
    assert.equal(await row.locator('.fl-entry-count').textContent(),'4');
    await label.click();
    await page.evaluate(()=>fixture.catalogue.suspend());await label.click();
    assert.deepEqual(await page.evaluate(()=>fixture.picks),[[2,true],[3,true]]);
    await page.evaluate(()=>fixture.catalogue.resume());await label.click();
    await page.evaluate(()=>{document.documentElement.lang='pl';document.dispatchEvent(new Event('i18n:changed'));});
    assert.match(await row.getAttribute('aria-description'),/^pl:/);
    const replaced=await clickAcrossRefresh({document_id:'c'.repeat(32)});
    assert.equal(replaced.same,false);
    assert.deepEqual(replaced.picks,[[2,true],[3,true],[3,true]]);
});

test('accepted empty catalogue remains project-empty after explicit filtering',async()=>{
    const f=fixture({translate:true});
    try {
        f.list.innerHTML='Loading sentinel';const read=f.catalogue.refresh();
        assert.equal(f.list.innerHTML,'Loading sentinel','pending catalogue must not replace loading UI');
        f.pending[0]({success:true,files:[]});await read;
        assert.ok(f.list.innerHTML.includes(emptyText),'accepted empty catalogue needs the project-empty message');
        assert.ok(!f.list.innerHTML.includes(filteredText));
        f.catalogue.filter();assert.ok(f.list.innerHTML.includes(emptyText));
    } finally {f.catalogue.dispose();}
});

test('accepted nonempty catalogue hidden by search remains filter-empty',async()=>{
    const f=fixture({translate:true,query:'not-a-file'});
    try {
        const read=f.catalogue.refresh();f.pending[0]({success:true,files:[oneFile]});await read;
        assert.equal(f.catalogue.snapshot().length,1);
        assert.ok(f.list.innerHTML.includes(filteredText));assert.ok(!f.list.innerHTML.includes(emptyText));
        f.catalogue.setStatus('approved');assert.ok(f.list.innerHTML.includes(filteredText));
    } finally {f.catalogue.dispose();}
});

test('accepted empty refresh survives language changes and resume while failed reads retain status',async()=>{
    const f=fixture({translate:true,query:'not-a-file'});
    try {
        let read=f.catalogue.refresh();f.pending[0]({success:true,files:[oneFile]});await read;
        assert.ok(f.list.innerHTML.includes(filteredText));
        read=f.catalogue.refresh();f.pending[1]({success:true,files:[]});await read;
        assert.ok(f.list.innerHTML.includes(emptyText));
        f.setLanguage('pl');f.document.dispatchEvent(new Event('i18n:changed'));
        assert.ok(f.list.innerHTML.includes('Nie znaleziono plików projektu.'));
        f.catalogue.suspend();f.catalogue.resume();
        assert.ok(f.list.innerHTML.includes('Nie znaleziono plików projektu.'));
        const before=f.list.innerHTML;read=f.catalogue.refresh();f.pending[2]({success:false,error:'Offline catalogue'});await read;
        assert.equal(f.catalogue.available(),false);assert.equal(f.list.innerHTML,before);
        const [message,retry,details]=f.document.getElementById('file-list-status').children;
        assert.equal(message.textContent,'Nie udało się wczytać plików projektu.');
        assert.equal(typeof retry.onclick,'function');
        assert.equal(details.children[0].textContent,'Szczegóły błędu');
        assert.equal(details.children[1].textContent,'Offline catalogue');
        f.document.dispatchEvent(new Event('i18n:changed'));assert.equal(f.list.innerHTML,before);
    } finally {f.catalogue.dispose();}
});

test('cancelled old empty read cannot replace a resumed nonempty filtered catalogue',async()=>{
    const f=fixture({translate:true,query:'not-a-file'});
    try {
        const old=f.catalogue.refresh();f.catalogue.suspend();f.catalogue.resume();
        const current=f.catalogue.refresh();f.pending[1]({success:true,files:[oneFile]});await current;
        f.pending[0]({success:true,files:[]});assert.equal((await old).code,'cancelled');
        assert.equal(f.catalogue.snapshot().length,1);assert.ok(f.list.innerHTML.includes(filteredText));
    } finally {f.catalogue.dispose();}
});

test('pre-accept and failed catalogue filtering preserve prior no-match behavior',async()=>{
    const f=fixture({translate:true});
    try {
        f.catalogue.filter();assert.ok(f.list.innerHTML.includes(filteredText));assert.ok(!f.list.innerHTML.includes(emptyText));
        f.list.innerHTML='Loading sentinel';const read=f.catalogue.refresh();f.pending[0]({success:false,error:'Initial offline'});await read;
        assert.equal(f.list.innerHTML,'Loading sentinel');assert.equal(f.catalogue.available(),false);
        f.catalogue.filter();assert.ok(f.list.innerHTML.includes(filteredText));assert.ok(!f.list.innerHTML.includes(emptyText));
    } finally {f.catalogue.dispose();}
});
