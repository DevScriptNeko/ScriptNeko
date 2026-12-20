// SPDX-License-Identifier: GPL-3.0-only
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const archive = require('./wizard_video_archive.cjs');
const scope = require('../static/browser-scope.js');
global.window = {ScriptNekoBrowserScope:scope};
require('../static/wizard-videos.js');
const media = window.ScriptNekoWizardVideos;

const webm = Buffer.from('1a45dfa39f4282847765626d','hex');
const file = (name,bytes=webm) => new File([bytes],name,{lastModified:1});
test('direct and folder inputs check signatures, keep relative paths and use media types',async()=>{
    const clips = await media.scan([
        file('title.WEBM'),file('opening.mp4','\x00\x00\x00\x20ftypisom'),
        file('end.ogv',Buffer.from('OggS...\x80theora','latin1')),
        file('third.mkv',Buffer.from('\x1aE\xdf\xa3...matroska','latin1')),
        file('mislabeled.mp4'),file('../clip.webm'),file('empty.webm',''),file('clip.txt')
    ]);
    assert.deepEqual(clips.map(c=>c.type),['video/webm','video/mp4','video/ogg','video/x-matroska']);
    const nested=file('星.webm');
    Object.defineProperty(nested,'webkitRelativePath',{value:'Game/Movies/星.webm'});
    assert.deepEqual((await media.scan([nested],{directory:true})).map(f=>f.name),['Movies/星.webm']);
    await assert.rejects(media.scan([file('Open.webm'),file('open.WEBM')]),{code:'wizard.intake.duplicatePath'});
});

test('ZIP index and extraction support stored, compressed, nested and UTF-8 members',async()=>{
    const zip = file('story.zip',archive([['scene/intro.txt','Hello!'],['menu.png','img',0],
        ['Movies/夜.webm',webm],['Out/ending.webm',webm,0],['prompt.txt','metadata'],['ignored.bin','x']]));
    assert.deepEqual(await media.inspectZip(zip),{dialogue:1,image:1,video:2});
    const files = await media.unpack(zip);
    assert.deepEqual(files.map(f=>f.name),['scene/intro.txt','menu.png','Movies/夜.webm','Out/ending.webm']);
    assert.equal(await files[0].text(),'Hello!');
    const movies = await media.scan(files);
    assert.equal(movies.length,2);
    for(const movie of movies) assert.deepEqual(Buffer.from(await movie.arrayBuffer()),webm);
});

test('unsafe, damaged, ambiguous or oversized archives never fall through to upload',async()=>{
    const bad = bytes => media.unpack(file('story.zip',bytes));
    await assert.rejects(bad(Buffer.alloc(10)),{code:'wizard.intake.dropReadFailed'});
    await assert.rejects(bad(archive([['../clip.webm',webm]])),{code:'wizard.intake.invalidPath'});
    await assert.rejects(bad(archive([['a.webm',webm],['A.WEBM',webm]])),{code:'wizard.intake.duplicatePath'});
    await assert.rejects(bad(archive([['a.webm',webm,9]])),{code:'wizard.intake.dropReadFailed'});
    const bytes=archive([['movie.webm',webm,0]]);
    bytes[40] ^= 0x7f;
    await assert.rejects(bad(bytes),{code:'wizard.intake.dropReadFailed'});
    const huge=archive([['movie.webm',webm]]);
    huge.writeUInt32LE(0x70000000,huge.indexOf(Buffer.from('504b0102','hex'))+24);
    await assert.rejects(bad(huge),{code:'wizard.intake.tooLarge'});
});

test('cancelled reads do not return a stale movie selection',async()=>{
    const signal=AbortSignal.abort();
    await assert.rejects(media.scan([file('intro.webm')],{signal}),{name:'AbortError'});
    await assert.rejects(media.inspectZip(file('story.zip'),{signal}),{name:'AbortError'});
    await assert.rejects(media.unpack(file('story.zip'),{signal}),{name:'AbortError'});
});

test('missing browser storage is reported, guest access is rejected before hashing',async()=>{
    const id='a'.repeat(32);
    global.document={querySelector:q=>({content:q.includes('installation')?'install':'4'})};
    await assert.rejects(media.save(id,[],false),{code:'wizard.draft.storage'});
    global.document={querySelector:()=>null};
    await assert.rejects(media.save(id,[file('intro.webm')],true),/account identity/);
});

