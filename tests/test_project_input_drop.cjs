'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const Drop=require('../static/project-input-drop.js');
const Intake=require('../static/project-intake.js');

function file(name,content='source',relative=''){
    const value=new File([content],name,{type:'application/octet-stream',lastModified:12345});
    if(relative)Object.defineProperty(value,'webkitRelativePath',{value:relative});
    return value;
}
function source(value,{error=null}={}){
    return {name:value.name,isFile:true,isDirectory:false,value,
        fullPath:'/this-untrusted-fullPath-is-never-used',
        file(success,failure){queueMicrotask(()=>error?failure(error):success(value));}};
}
function directory(name,batches,{errorAt=-1,onRead=()=>{}}={}){
    let calls=0;
    const value={name,isFile:false,isDirectory:true,createReader(){
        let index=0;
        return {readEntries(success,failure){
            calls++;onRead(calls);
            queueMicrotask(()=>index===errorAt?failure(new Error('Permission denied')):success(batches[index++] || []));
        }};
    }};
    return Object.assign(value,{calls:()=>calls});
}
function transfer(entries){
    return {items:entries.map(entry=>({kind:'file',webkitGetAsEntry:()=>entry,getAsFile:()=>entry.value || null})),files:[]};
}
const rejected=(promise,key)=>assert.rejects(promise,{code:'wizard.intake.'+key});

test('single loose ZIP and multiple loose sources preserve original immutable File handles',async()=>{
    const zip=file('Game.ZIP','inert archive bytes'),json=file('story.json','{}'),csv=file('ui.csv','id,text\n1,Hi\n');
    assert.deepEqual(await Drop.read(transfer([source(zip)])),{files:[zip],directory:false});
    assert.deepEqual(await Drop.read(transfer([source(json),source(csv)])),{files:[json,csv],directory:false});
    assert.equal((await Drop.read({items:[],files:[json,csv]})).files[0],json);
});

test('recursive directory traversal reads every batch and keeps nested NFC paths',async()=>{
    const child=directory('scenes',[[source(file('first.json','{}'))],[source(file('cafe\u0301.txt','Zażółć\r\n'))],[]]);
    const root=directory('Game',[[child],[source(file('ui.csv','id,text'))],[]]);
    const result=await Drop.read(transfer([root]));
    assert.equal(result.directory,true);
    assert.deepEqual(result.files.map(value=>value.webkitRelativePath),['Game/scenes/first.json','Game/scenes/café.txt','Game/ui.csv']);
    assert.equal(root.calls(),3);assert.equal(child.calls(),3);
    assert.equal(await result.files[1].text(),'Zażółć\r\n');
    assert.equal(result.files[1].lastModified,12345);
    assert.throws(()=>Object.defineProperty(result.files[1],'webkitRelativePath',{value:'Changed'}),TypeError);
    assert.deepEqual(Intake.select(result.files,{directory:true}).files.map(item=>item.path),['scenes/café.txt','scenes/first.json','ui.csv']);
});

test('DataTransfer entries and getAsFile are all captured before the first await',async()=>{
    let protectedMode=false,complete;
    const calls=[],first=file('one.json','{}'),second=file('two.csv','a,b');
    const entry=source(first);entry.file=success=>{complete=success;};
    const items=[entry,source(second)].map((entry,index)=>({kind:'file',
        webkitGetAsEntry(){assert.equal(protectedMode,false);calls.push('entry'+index);return entry;},
        getAsFile(){assert.equal(protectedMode,false);calls.push('file'+index);return index?second:null;}}));
    const pending=Drop.read({items,files:[]});
    assert.deepEqual(calls,['entry0','file0','entry1','file1']);
    protectedMode=true;complete(first);
    assert.deepEqual((await pending).files,[first,second]);
});

test('drop never reads source contents, including EXE, while folder metadata reaches native detection',async()=>{
    let reads=0;
    const originals=[file('Game.exe','INERT executable bytes'),file('scene.int','archive'),file('ui.png','PNG'),file('backup.zip','ZIP')];
    for(const value of originals)for(const method of ['arrayBuffer','text','stream','slice'])
        Object.defineProperty(value,method,{value:()=>{reads++;throw new Error('Content access is forbidden');}});
    const result=await Drop.read(transfer([directory('Game',[originals.map(value=>source(value)),[]])]));
    assert.equal(reads,0);assert.equal(result.files.length,4);
    assert.deepEqual(result.files.map(value=>value.webkitRelativePath),['Game/Game.exe','Game/scene.int','Game/ui.png','Game/backup.zip']);
    for(let index=0;index<originals.length;index++)assert.equal(result.files[index].size,originals[index].size);
});

test('a native archive larger than the generic upload ceiling is not rejected or buffered',async()=>{
    assert.equal(Drop.MAX_FILES,250000);
    assert.ok(Drop.MAX_FILES>Intake.MAX_FILES);
    const value=file('image.int',new Uint8Array(Intake.MAX_BYTES+1));
    Object.defineProperty(value,'arrayBuffer',{value:()=>{throw new Error('Must not read');}});
    const result=await Drop.read(transfer([source(value)]));
    assert.equal(result.files[0],value);
    assert.ok(result.files[0].size>Intake.MAX_BYTES);
});

test('mixed loose ZIPs, multiple roots and folder plus loose files are explicit errors',async()=>{
    const json=source(file('a.json'));
    await rejected(Drop.read(transfer([source(file('one.zip')),json])),'mixedSources');
    await rejected(Drop.read(transfer([source(file('one.zip')),source(file('two.ZIP'))])),'mixedSources');
    await rejected(Drop.read(transfer([directory('One',[]),directory('Two',[])])),'mixedSources');
    await rejected(Drop.read(transfer([directory('One',[]),json])),'mixedSources');
    await rejected(Drop.read({items:[],files:[file('a.txt','a','One/a.txt'),file('b.txt','b','Two/b.txt')]}),'mixedSources');
    await rejected(Drop.read({items:[],files:[file('a.txt','a','One/a.txt'),file('b.txt')]}),'mixedSources');
});

test('relative FileList fallback preserves a single root without merging plain files',async()=>{
    const inputs=[file('a.json','{}','Root/scenes/a.json'),file('b.csv','a,b','Root/ui/b.csv')];
    const result=await Drop.read({items:[],files:inputs});
    assert.equal(result.directory,true);
    assert.deepEqual(result.files.map(value=>value.webkitRelativePath),['Root/scenes/a.json','Root/ui/b.csv']);
    await rejected(Drop.read({items:[],files:[file('a.txt'),inputs[0]]}),'mixedSources');
});

test('read failures, inaccessible files and incomplete transfers never return partial input',async()=>{
    await rejected(Drop.read(transfer([directory('Game',[[source(file('good.json'))]],{errorAt:1})])),'dropReadFailed');
    await rejected(Drop.read(transfer([directory('Game',[[source(file('bad.json'),{error:new Error('Denied')})]])])),'dropReadFailed');
    const broken=directory('Game',[]);broken.createReader=()=>{throw new DOMException('Denied','SecurityError');};
    await rejected(Drop.read(transfer([broken])),'dropReadFailed');
    await rejected(Drop.read({items:[{kind:'file',webkitGetAsEntry:()=>null,getAsFile:()=>null}],files:[]}),'dropReadFailed');
    await rejected(Drop.read({get files(){throw new DOMException('Denied','SecurityError');},items:[]}),'dropReadFailed');
    await rejected(Drop.read({items:[],files:[{name:'forged.txt',size:1,lastModified:1}]}),'dropReadFailed');
});

test('unsafe paths and duplicate portable locations cannot escape the selected root',async()=>{
    for(const name of ['..','a/b','a\\b','CON.txt','bad?.txt','trailing.','\ud800.txt']){
        const entry=source(file(name));entry.name=name;
        await rejected(Drop.read(transfer([directory('Root',[[entry]])])),'invalidPath');
    }
    await rejected(Drop.read(transfer([directory('Root',[[source(file('a.txt')),source(file('A.txt'))]])])),'duplicatePath');
    await rejected(Drop.read(transfer([directory('Root',[[source(file('café.txt')),source(file('cafe\u0301.txt'))]])])),'duplicatePath');
    const repeated=directory('Loop',[]);repeated.createReader=()=>({readEntries(success){success([repeated]);}});
    await rejected(Drop.read(transfer([repeated])),'invalidPath');
});

test('file count and traversal budgets include every callback batch, while depth excludes root',async()=>{
    const leaves=[source(file('a.json')),source(file('b.json'))];
    await rejected(Drop.read(transfer([directory('Root',[[leaves[0]],[leaves[1]],[]])]),{maxFiles:1}),'dropTooMany');
    assert.equal((await Drop.read(transfer([directory('Root',[leaves,[]])]),{maxFiles:2})).files.length,2);
    await rejected(Drop.read(transfer([directory('Root',[Array.from({length:40},(_,index)=>directory('empty'+index,[]))])]),{maxFiles:1}),'dropTooMany');
    for(const maxFiles of [0,-1,NaN,Drop.MAX_FILES+1])await rejected(Drop.read(transfer([leaves[0]]),{maxFiles}),'dropTooMany');
    await rejected(Drop.read({files:{length:Drop.MAX_FILES+1},items:[]}),'dropTooMany');
    await rejected(Drop.read({files:[],items:{length:Number.MAX_SAFE_INTEGER}}),'dropTooMany');
    let entry=source(file('a.txt'));
    for(let index=0;index<31;index++)entry=directory('d'+index,[[entry],[]]);
    assert.equal((await Drop.read(transfer([directory('Root',[[entry],[]])]))).files.length,1);
    await rejected(Drop.read(transfer([directory('Root',[[directory('extra',[[entry],[]])],[]])])),'invalidPath');
});

test('abort rejects a pending directory read and ignores its late callback',async()=>{
    const controller=new AbortController();let late;
    const root=directory('Root',[]);root.createReader=()=>({readEntries(success){late=success;}});
    const pending=Drop.read(transfer([root]),{signal:controller.signal});
    controller.abort();
    await assert.rejects(pending,{name:'AbortError',code:'wizard.intake.cancelled'});
    late([source(file('late.json'))]);
    const already=new AbortController();already.abort();let touched=false;
    await assert.rejects(Drop.read({get files(){touched=true;return [];},items:[]},{signal:already.signal}),{name:'AbortError',code:'wizard.intake.cancelled'});
    assert.equal(touched,false);
});

test('empty folders and non-file payloads are not treated as a successful selection',async()=>{
    await rejected(Drop.read({items:[{kind:'string'}],files:[]}),'empty');
    await rejected(Drop.read(transfer([directory('Empty',[[]])])),'empty');
    await rejected(Drop.read({items:[],files:[]}),'empty');
});
