'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Patch=require('../static/editor-game-patch.js');
const project='b'.repeat(32),draft={operation_id:'e'.repeat(32),export_id:'d'.repeat(32),include_images:true,stage:'patch'};
const status=(revision=1,state='preparing')=>({operation_id:draft.operation_id,export_id:draft.export_id,project_id:project,state,revision,
 progress:{phase:'packing',done:1,total:2},can_cancel:true,error:null,package:state==='ready'?{size:512,sha256:'a'.repeat(64),changed_files:2,payload_size:128,runtime_version:'1',filename:'patch.zip'}:null});
const flush=async()=>{for(let n=0;n<10;n++)await Promise.resolve();};
test('release creation sends canonical branding and the frozen native export identity',async()=>{
 const calls=[],branding={title:'Test <text>',version:'1.0',author:'Team',accent:'#9674ed',welcome:'Hello',instructions:'',changelog:'',credits:'',completion:'Done',banner:null};
 const client=Patch.createClient({projectId:project,api:{request:async(path,options)=>{calls.push({path,options});return status();}}});
 assert.deepEqual(await client.create(draft,branding),status());
 assert.deepEqual(calls,[{path:'/api/v1/projects/'+project+'/game-patches',options:{method:'POST',json:{operation_id:draft.operation_id,export_id:draft.export_id,branding}}}]);
});
test('healthy release SSE never polls and drops stale progress before a validated terminal receipt',async()=>{
 let stream;const calls=[];
 class Events{constructor(url){this.url=url;this.handlers={};this.readyState=1;stream=this;}addEventListener(k,f){this.handlers[k]=f;}close(){this.closed=true;}}
 const client=Patch.createClient({projectId:project,EventSource:Events,api:{request:async p=>{calls.push(p);return status(2);}},delay:()=>assert.fail('healthy SSE must not poll')});
 const values=[],controller=new AbortController(),pending=client.wait(draft,{signal:controller.signal,onProgress:r=>values.push(r.revision)});await flush();
 assert.equal(stream.url,'/api/v1/projects/'+project+'/game-patches/'+draft.operation_id+'/events');
 stream.handlers.progress({data:JSON.stringify(status(1))});stream.handlers.progress({data:JSON.stringify(status(3,'ready'))});
 assert.equal((await pending).state,'ready');assert.deepEqual(values,[2,3]);assert.equal(calls.length,1);assert.equal(stream.closed,true);
});
test('detaching an SSE observer never sends a server cancellation',async()=>{
 let stream;const calls=[];class Events{constructor(){stream=this;this.handlers={};}addEventListener(k,f){this.handlers[k]=f;}close(){this.closed=true;}}
 const client=Patch.createClient({projectId:project,EventSource:Events,api:{request:async p=>{calls.push(p);return status();}}});
 const controller=new AbortController(),pending=client.wait(draft,{signal:controller.signal,onProgress(){}});await flush();controller.abort();
 await assert.rejects(pending,{code:'detached'});assert.equal(calls.length,1);assert.equal(stream.closed,true);
});
test('revoked and malformed SSE receipts close the stream without accepting other project or export data',async()=>{
 for(const invalid of [{...status(),project_id:'c'.repeat(32)},{...status(),export_id:'c'.repeat(32)},{...status(3,'ready'),package:{...status(3,'ready').package,filename:'../escape.zip'}}]){
  let stream;class Events{constructor(){stream=this;this.handlers={};}addEventListener(k,f){this.handlers[k]=f;}close(){this.closed=true;}}
  const client=Patch.createClient({projectId:project,EventSource:Events,api:{request:async()=>status()}});
  const pending=client.wait(draft,{signal:new AbortController().signal,onProgress(){}});await flush();stream.handlers.progress({data:JSON.stringify(invalid)});
  await assert.rejects(pending,{code:'invalid_receipt'});assert.equal(stream.closed,true);
 }
 let stream;class Events{constructor(){stream=this;this.handlers={};}addEventListener(k,f){this.handlers[k]=f;}close(){this.closed=true;}}
 const client=Patch.createClient({projectId:project,EventSource:Events,api:{request:async()=>status()}});
 const pending=client.wait(draft,{signal:new AbortController().signal,onProgress(){}});await flush();stream.handlers.revoked();
 await assert.rejects(pending,{code:'forbidden'});assert.equal(stream.closed,true);
});
test('explicit cancellation has a project-scoped empty command and preserves release identities',async()=>{
 const calls=[],client=Patch.createClient({projectId:project,api:{request:async(path,options)=>{calls.push({path,options});return status(2,'cancelled');}}});
 assert.equal((await client.cancel(draft)).state,'cancelled');assert.deepEqual(calls,[{path:'/api/v1/projects/'+project+'/game-patches/'+draft.operation_id+'/cancel',options:{method:'POST',json:{}}}]);
 assert.equal(client.download(draft),'/api/v1/projects/'+project+'/game-patches/'+draft.operation_id+'/download');
});
test('fallback observation backs off unchanged revisions and retains explicit cancellation state',async()=>{
 let calls=0;const delays=[],client=Patch.createClient({projectId:project,api:{request:async()=>++calls<4?status():status(3,'cancelled')},delay:async n=>{delays.push(n);}});
 assert.equal((await client.wait(draft,{signal:new AbortController().signal,onProgress(){}})).state,'cancelled');
 assert.deepEqual(delays,[2000,4000,8000]);
});

test('extra file paths accept opaque EXE and hierarchy, rejecting traversal, collisions and oversized staging',()=>{
 assert.equal(Patch.extraFilesValid([{path:'launcher.exe',size:120},{path:'fonts/Język/Noto.ttf',size:0},{path:'fonts/Język/Other.ttf',size:2},{path:'.hidden/config.ini',size:3},{path:'emoji/🐈.txt',size:2}]),true);
 for(const files of [[],[{path:'../file.exe',size:1}],[{path:'C:/game.exe',size:1}],[{path:'a\\b',size:1}],
  [{path:'.scriptneko/file',size:1}],[{path:'COM1.txt',size:1}],[{path:'file ',size:1}],[{path:'a',size:-1}],
  [{path:'a',size:1},{path:'A',size:2}],[{path:'A',size:1},{path:'a/b',size:2}],[{path:'Folder/a',size:1},{path:'folder/b',size:1}],[{path:'a/Sub/one',size:1},{path:'a/sub/two',size:1}],[{path:'file',size:16*1024**3+1}]])assert.equal(Patch.extraFilesValid(files),false,JSON.stringify(files));
});

const uploadId='f'.repeat(32),extraFiles=[{path:'tools/launcher.exe',size:4*1024*1024+3},{path:'fonts/empty.dat',size:0}];
const uploaded=(received=0,sealed=false)=>({upload_id:uploadId,state:sealed?'sealed':'uploading',files:extraFiles.map((row,n)=>({...row,received:n===0?received:0,...(sealed?{sha256:'e'.repeat(64)}:{})})),total_size:extraFiles[0].size,received_size:received,...(sealed?{receipt_digest:'d'.repeat(64)}:{})});
test('additional upload is bounded binary chunks, preserves destination paths and seals empty files without executing content',async()=>{
 const calls=[],values=[];let received=0;
 const client=Patch.createExtraClient({projectId:project,api:{request:async(path,options={})=>{
  calls.push({path,options});if(options.method==='PUT'){assert.equal(options.headers['Content-Type'],'application/octet-stream');assert(options.body.size<=4*1024*1024);assert.equal(Number(new URL(path,'http://test').searchParams.get('offset')),received);received+=options.body.size;return uploaded(received);}
  return uploaded(received,path.endsWith('/seal'));
 }}});
 const initial=await client.create(uploadId,extraFiles),files=extraFiles.map(row=>({...row,file:new File([new Uint8Array(row.size)],row.path)}));
 const result=await client.upload(uploadId,files,initial,{signal:new AbortController().signal,onProgress:value=>values.push(value.received_size)});
 assert.equal(result.state,'sealed');assert.deepEqual(values,[0,4*1024*1024,4*1024*1024+3,4*1024*1024+3]);
 assert.deepEqual(calls[0].options.json,{files:extraFiles});assert.equal(calls.filter(row=>row.options.method==='PUT').length,2);assert(calls.at(-1).path.endsWith('/seal'));
});

test('a lost binary acknowledgement is never retried; explicit GET reconciliation resumes from stored bytes',async()=>{
 let received=0,failOnce=true;const calls=[];
 const client=Patch.createExtraClient({projectId:project,api:{request:async(path,options={})=>{
  calls.push({path,options});if(options.method==='PUT'){received+=options.body.size;if(failOnce){failOnce=false;throw new Error('lost acknowledgement');}}
  return uploaded(received,path.endsWith('/seal'));
 }}});
 const files=extraFiles.map(row=>({...row,file:new File([new Uint8Array(row.size)],row.path)})),options={signal:new AbortController().signal,onProgress(){}};
 await assert.rejects(client.upload(uploadId,files,uploaded(),options),/lost acknowledgement/);
 assert.equal(calls.length,1);assert.equal(calls[0].options.method,'PUT');
 const reconciled=await client.status(uploadId,extraFiles);assert.equal(reconciled.received_size,4*1024*1024);
 assert.equal((await client.upload(uploadId,files,reconciled,options)).state,'sealed');assert.equal(calls.filter(row=>row.options.method==='PUT').length,2);
 assert(calls.find(row=>row.path.endsWith('?offset=4194304')));
});

test('sealed upload receipt requires matching immutable paths, counts and hashes; restored partial upload cannot mix replacement bytes',async()=>{
 for(const bad of [{...uploaded(),upload_id:'a'.repeat(32)},{...uploaded(),received_size:7},{...uploaded(),files:[{path:'escape.exe',size:extraFiles[0].size,received:0},extraFiles[1]]},
  {...uploaded(extraFiles[0].size,true),receipt_digest:'bad'}]){
  const client=Patch.createExtraClient({projectId:project,api:{request:async()=>bad}});await assert.rejects(client.status(uploadId,extraFiles),{code:'invalid_receipt'});
 }
 const client=Patch.createExtraClient({projectId:project,api:{request:async()=>assert.fail('missing original File must not send bytes')}});
 await assert.rejects(client.upload(uploadId,extraFiles,uploaded(),{signal:new AbortController().signal,onProgress(){}}),{code:'extra_reselect'});
});

test('extra upload cancellation and patch reference remain project scoped and never expose source paths',async()=>{
 const calls=[],client=Patch.createExtraClient({projectId:project,api:{request:async(path,options)=>{calls.push({path,options});return {state:'cancelled'};}}});
 await client.cancel(uploadId);assert.deepEqual(calls,[{path:'/api/v1/projects/'+project+'/game-patch-files/'+uploadId,options:{method:'DELETE'}}]);
 const releaseClient=Patch.createClient({projectId:project,api:{request:async(path,options)=>{calls.push({path,options});return status();}}});
 await releaseClient.create({...draft,extra_upload_id:uploadId,extra_files:extraFiles},{title:'Patch'});
 assert.equal(calls[1].options.json.extra_upload_id,uploadId);assert.equal(calls[1].options.json.extra_files,undefined);
});

test('asynchronous sealing polls status without repeating the seal command, and observer abort never deletes staging',async()=>{
 const calls=[],sealing={...uploaded(extraFiles[0].size),state:'sealing'};
 const client=Patch.createExtraClient({projectId:project,api:{request:async(path,options={})=>{calls.push({path,options});return path.endsWith('/seal')?sealing:uploaded(extraFiles[0].size,true);}}});
 const result=await client.upload(uploadId,extraFiles,uploaded(extraFiles[0].size),{signal:new AbortController().signal,onProgress(){}});
 assert.equal(result.state,'sealed');assert.equal(calls.length,2);assert.equal(calls[0].options.method,'POST');assert.equal(calls[1].options.method,undefined);
 const controller=new AbortController(),observing=client.upload(uploadId,extraFiles,sealing,{signal:controller.signal,onProgress(){}});controller.abort();await assert.rejects(observing,{code:'detached'});
 assert.equal(calls.filter(call=>call.options.method==='DELETE').length,0);
});
