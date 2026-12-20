const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createHash,webcrypto}=require('node:crypto');
const Intake=require('../static/project-intake.js');

function file(name,text='content',relative='') {
    const value=new File([text],name);
    Object.defineProperty(value,'webkitRelativePath',{value:relative});
    return value;
}
const hashFile=async file=>createHash('sha256').update(Buffer.from(await file.arrayBuffer())).digest('hex');
const fails=(fn,key)=>assert.throws(fn,{code:'wizard.intake.'+key});

test('loose text and spreadsheet sources preserve their File handles and exact bytes',async()=>{
    const files=['txt','json','csv','xls','xlsx','ods','xml','xliff','sc'].map(ext=>file('dialog.'+ext,'Zażółć\r\n\0'));
    const result=Intake.select(files);
    assert.equal(result.kind,'files');
    assert.equal(result.ignored,0);
    assert.equal(result.files.length,files.length);
    for(const item of result.files) {
        assert.equal(item.file,files.find(value=>value.name===item.path));
        assert.equal(await item.file.text(),'Zażółć\r\n\0');
    }
    assert.equal(result.bytes,files.reduce((n,file)=>n+file.size,0));
});

test('directory intake strips only selected root, keeps nested paths and ignores unrelated game files',()=>{
    const result=Intake.select([
        file('a.json','{}','Game/data/chapter/a.json'),
        file('story.txt','story','Game/story.txt'),
        file('Game.exe','code','Game/Game.exe'),
        file('image.webp','image','Game/images/image.webp'),
        file('readme.zip','archive','Game/readme.zip')
    ],{directory:true});
    assert.deepEqual(result.files.map(item=>item.path),['data/chapter/a.json','story.txt']);
    assert.equal(result.ignored,3);
});

test('a single ZIP uses the same exact byte digest as the existing archive retry contract',async()=>{
    const input=file('Game.ZIP','opaque zip content');
    const selection=Intake.select([input]);
    assert.equal(selection.kind,'zip');
    assert.equal(await Intake.fingerprint(selection,hashFile,webcrypto),await hashFile(input));
    for(const files of [[input,file('a.json')],[file('image.webp')],[file('game.exe')],[file('a.tsv')]])
        fails(()=>Intake.select(files),'unsupported');
});

test('collection retry identity is content and path based, independent of picker order or timestamps',async()=>{
    const inputs=[file('z.txt','Last'),file('a.json','{"hello":1}')];
    const digest=await Intake.fingerprint(Intake.select(inputs),hashFile,webcrypto);
    assert.equal(digest,await Intake.fingerprint(Intake.select([...inputs].reverse()),hashFile,webcrypto));
    assert.notEqual(digest,await Intake.fingerprint(Intake.select([inputs[0],file('a.json','changed')]),hashFile,webcrypto));
    assert.notEqual(digest,await Intake.fingerprint(Intake.select([inputs[0],file('b.json','{"hello":1}')]),hashFile,webcrypto));
    const rows=[];
    for(const input of [...inputs].reverse())rows.push([input.name,input.size,await hashFile(input)]);
    assert.equal(digest,createHash('sha256').update('scriptneko-project-files-v1\0'+JSON.stringify(rows)).digest('hex'));
});

test('manifest path ordering follows Unicode codepoints like the server',async()=>{
    const selection=Intake.select([file('😀.txt','emoji'),file('\ue000.txt','private')]);
    assert.deepEqual(selection.files.map(item=>item.path),['\ue000.txt','😀.txt']);
    const rows=[];
    for(const item of selection.files)rows.push([item.path,item.file.size,await hashFile(item.file)]);
    assert.equal(await Intake.fingerprint(selection,hashFile,webcrypto),
        createHash('sha256').update('scriptneko-project-files-v1\0'+JSON.stringify(rows)).digest('hex'));
});

test('NFC normalizes paths; aliases, duplicate files, parent collisions and file/directory collisions fail',()=>{
    assert.equal(Intake.select([file('cafe\u0301.txt')]).files[0].path,'café.txt');
    for(const paths of [
        ['a.json','A.json'],['café.txt','cafe\u0301.txt'],['Scene/a.txt','scene/b.txt'],
        ['a.json','a.json/b.txt'],['a.txt/b.txt','a.txt']
    ])fails(()=>Intake.select(paths.map(path=>file(path.split('/').at(-1),'x','Root/'+path)),{directory:true}),'duplicatePath');
});

test('unsafe and nonportable paths never reach upload',()=>{
    for(const name of ['../a.txt','/a.txt','a\\b.txt','C:/a.txt','CON.txt','LPT1.json',
        'a /b.txt','a./b.txt','a?.txt','a\0.txt','\ud800.txt','x'.repeat(256)+'.txt','a//b.txt',
        Array(33).fill('x').join('/')+'.txt'])
        fails(()=>Intake.select([{name,size:1}]),'invalidPath');
    fails(()=>Intake.select([file('a.json')],{directory:true}),'invalidPath');
    fails(()=>Intake.select([file('a.json','x','One/a.json'),file('b.json','x','Two/b.json')],{directory:true}),'invalidPath');
});

test('directory depth is relative to the selected root, with a server-compatible 32 component boundary',()=>{
    const relative=Array(31).fill('d').concat('a.txt').join('/');
    assert.equal(Intake.select([file('a.txt','x','Root/'+relative)],{directory:true}).files[0].path,relative);
    fails(()=>Intake.select([file('a.txt','x','Root/extra/'+relative)],{directory:true}),'invalidPath');
});

test('limits reject empty input, unsupported-only folders, excessive counts and oversized payloads',()=>{
    fails(()=>Intake.select([]),'empty');
    fails(()=>Intake.select([file('a.webp','x','Root/a.webp')],{directory:true}),'empty');
    fails(()=>Intake.select(Array.from({length:Intake.MAX_FILES+1},(_,i)=>({name:i+'.txt',size:0}))),'tooMany');
    fails(()=>Intake.select([{name:'a.json',size:Intake.MAX_BYTES},{name:'b.txt',size:1}]),'tooLarge');
    fails(()=>Intake.select([{name:'a.zip',size:Intake.MAX_BYTES+1}]),'tooLarge');
    fails(()=>Intake.select([{name:'a.json',size:-1}]),'invalidPath');
});

test('folder content defaults to dialogue and PNG/JPEG images, with independent explicit exclusions',()=>{
    const inputs=[file('scene.json','{}','Game/scenes/scene.json'),file('ui.png','PNG','Game/ui/ui.png'),
        file('cover.jpg','JPEG','Game/cover.jpg'),file('other.jpeg','JPEG','Game/other.jpeg'),file('game.exe','MZ','Game/game.exe')];
    const both=Intake.select(inputs,{directory:true});
    assert.deepEqual(both.import_kinds,['dialogue','image']);
    assert.deepEqual(both.files.map(item=>item.path),['cover.jpg','other.jpeg','scenes/scene.json','ui/ui.png']);
    assert.equal(both.ignored,1);
    const dialogue=Intake.select(inputs,{directory:true,import_kinds:['dialogue']});
    assert.deepEqual(dialogue.files.map(item=>item.path),['scenes/scene.json']);assert.equal(dialogue.ignored,4);
    const graphics=Intake.select(inputs,{directory:true,import_kinds:['image']});
    assert.deepEqual(graphics.files.map(item=>item.path),['cover.jpg','other.jpeg','ui/ui.png']);assert.equal(graphics.ignored,2);
});

test('ZIP scope is explicit and invalid or empty content selections cannot produce an upload',()=>{
    const inputs=[file('source.zip')];
    assert.deepEqual(Intake.select(inputs,{import_kinds:['image']}).import_kinds,['image']);
    for(const import_kinds of [[],['unknown'],['dialogue','dialogue'],['image','image'],['image','dialogue'],null,'image'])
        fails(()=>Intake.select(inputs,{import_kinds}),'chooseContent');
    fails(()=>Intake.select([file('a.json')],{import_kinds:['image']}),'empty');
    assert.deepEqual(Intake.select([file('a.json'),file('a.png')],{import_kinds:['image']}).files.map(item=>item.path),['a.png']);
});
