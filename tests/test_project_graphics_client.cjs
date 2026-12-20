'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {webcrypto}=require('node:crypto');
const {createCommandClient,validators}=require('../static/project-graphics.js');

const projectId='a'.repeat(32),graphicId='b'.repeat(32),versionId='c'.repeat(32),operation='d'.repeat(32);
const base='/api/v1/projects/'+projectId+'/graphics';
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAEAAAAAgCAYAAACinX6EAAAAUElEQVR4nOXOQQEAIBCAMCS0PcxmII1xD5Zg6+z7CJM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iZM4iXM6MO0DnN8DGTws41kAAAAASUVORK5CYII=','base64');
function storage(){const values=new Map();return {getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key),values};}
function fixture(request,saved=storage()){const api={request};return {saved,client:createCommandClient({api,storage:saved,key:'scoped-command',base,crypto:webcrypto,FormData})};}
async function fileCommand(client,file=new File([png],'menu.png',{type:'image/png'})){
 const description=await client.describeFile(file);
 return {file,command:{path:base,method:'POST',data:{operation_id:operation,name:'Menu',locale:'en'},file:description}};
}
function version(digest,size=png.length){return {id:versionId,graphic_id:graphicId,project_id:projectId,kind:'source',locale:'en',number:1,filename:'menu.png',mime:'image/png',size,sha256:digest,width:1,height:1,source_version_id:null,review_state:'draft',review_revision:0,review_reason:'',stale:false};}
async function uploadAck(options){const file=options.body.get('file'),sha256=Buffer.from(await webcrypto.subtle.digest('SHA-256',await file.arrayBuffer())).toString('hex');return {success:true,operation_id:options.body.get('operation_id'),version:version(sha256,file.size)};}

test('confirmed multipart command preserves exact original bytes and clears only its journal',async()=>{
 let observed;const {client,saved}=fixture(async(path,options)=>{observed={path,options};return uploadAck(options);});
 const {file,command}=await fileCommand(client);saved.setItem('other-feature','must-survive');
 const result=await client.run(command,file);
 assert.equal(observed.path,base);assert.equal(observed.options.body.get('locale'),'en');
 assert.deepEqual(Buffer.from(await observed.options.body.get('file').arrayBuffer()),png);
 assert.equal(result.operation_id,operation);assert.equal(client.pending(),null);assert.equal(saved.getItem('other-feature'),'must-survive');
});

test('unconfirmed response retains the exact upload operation across controller recreation',async()=>{
 let calls=0;const bodies=[];const saved=storage();
 const api=async(_path,options)=>{bodies.push(options.body);if(++calls===1)throw Object.assign(new Error('private network diagnostic'),{uncertain:true});return uploadAck(options);};
 const first=fixture(api,saved),{file,command}=await fileCommand(first.client);
 await assert.rejects(first.client.run(command,file));assert.equal(first.client.pending().data.operation_id,operation);
 const second=fixture(api,saved);await second.client.run(undefined,file);
 assert.equal(bodies[0].get('operation_id'),bodies[1].get('operation_id'));
 assert.deepEqual(Buffer.from(await bodies[0].get('file').arrayBuffer()),Buffer.from(await bodies[1].get('file').arrayBuffer()));
 assert.equal(second.client.pending(),null);
});

test('reload requires identical reselected bytes and does not contact the server on mismatch',async()=>{
 const saved=storage();let calls=0;const first=fixture(async()=>{calls++;throw Object.assign(new Error('lost response'),{uncertain:true});},saved);
 const {file,command}=await fileCommand(first.client);await assert.rejects(first.client.run(command,file));
 const second=fixture(async()=>{calls++;return {};},saved);
 await assert.rejects(second.client.run(),error=>error.code==='file_required');
 await assert.rejects(second.client.run(undefined,new File([Buffer.concat([png,Buffer.from('different')])],'menu.png',{type:'image/png'})),error=>error.code==='file_mismatch');
 assert.equal(calls,1);assert.equal(second.client.pending().file.sha256,command.file.sha256);
});

test('wrong operation or image confirmation never loses the upload receipt',async()=>{
 for(const fault of ['operation','hash','size']){
  const {client}=fixture(async(_path,options)=>{const result=await uploadAck(options);if(fault==='operation')result.operation_id='e'.repeat(32);if(fault==='hash')result.version.sha256='e'.repeat(64);if(fault==='size')result.version.size++;return result;});
  const {file,command}=await fileCommand(client);await assert.rejects(client.run(command,file),error=>error.uncertain===true);
  assert.equal(client.pending().data.operation_id,operation);
 }
});

test('known CAS conflict clears the command and leaves the immutable caller input intact',async()=>{
 const {client}=fixture(async()=>{throw Object.assign(new Error('revision conflict'),{uncertain:false,code:'conflict'});});
 const command={path:base+'/'+graphicId,method:'PATCH',data:{operation_id:operation,expected_revision:2,name:'My local draft'}};
 await assert.rejects(client.run(command),error=>error.code==='conflict');assert.equal(client.pending(),null);
 assert.equal(command.data.name,'My local draft');assert.equal(command.data.expected_revision,2);
});

test('one pending command blocks replacement and an exact JSON retry preserves CAS and values',async()=>{
 const bodies=[];let calls=0;const {client}=fixture(async(_path,options)=>{bodies.push(options.json);if(++calls===1)throw Object.assign(new Error('timeout'),{uncertain:true});return {success:true,operation_id:operation};});
 const command={path:base+'/'+graphicId+'/localizations/pl',method:'PATCH',data:{operation_id:operation,expected_revision:4,target_text:'Tekst 日本語'}};
 await assert.rejects(client.run(command));
 await assert.rejects(client.run({...command,data:{...command.data,target_text:'replacement'}}),/Resolve the saved/);
 await client.run();assert.deepEqual(bodies[0],bodies[1]);assert.equal(bodies[1].target_text,'Tekst 日本語');
});

test('an uncertain graphics status command retains all current-image CAS evidence across reload and retries exactly once',async()=>{
 const saved=storage(),bodies=[];
 const command={path:base+'/'+graphicId+'/localizations/pl',method:'PATCH',data:{operation_id:operation,status:'approved',
  expected_revision:4,expected_graphic_revision:8,expected_source_version_id:'e'.repeat(32),expected_version_id:versionId,expected_review_revision:3}};
 const first=fixture(async(path,options)=>{bodies.push({path,json:structuredClone(options.json)});throw Object.assign(new Error('Unknown acknowledgement'),{uncertain:true});},saved);
 await assert.rejects(first.client.run(command));command.data.status='todo';command.data.expected_revision=99;
 const second=fixture(async(path,options)=>{bodies.push({path,json:structuredClone(options.json)});return {success:true,operation_id:operation};},saved);
 assert.equal(second.client.pending().data.status,'approved');assert.equal(second.client.pending().data.expected_revision,4);
 await assert.rejects(second.client.run({...command,data:{...command.data,operation_id:'f'.repeat(32)}}),/Resolve the saved/);
 await second.client.run();assert.equal(bodies.length,2);assert.deepEqual(bodies[0],bodies[1]);assert.equal(second.client.pending(),null);
 assert.deepEqual(Object.keys(bodies[1].json).sort(),['expected_graphic_revision','expected_review_revision','expected_revision','expected_source_version_id','expected_version_id','operation_id','status']);
});

test('graphics localization admits five work states and requires nullable current review evidence independently of diagnostics',()=>{
 const current={locale:'pl',target_text:'',notes:'',status:'not_started',revision:1,current_version_id:versionId,
  approved_version_id:null,stale:false,current_review_state:'draft',current_review_revision:0};
 for(const status of ['not_started','todo','in_progress','in_review','approved'])assert.equal(validators.localization({...current,status}),true,status);
 for(const status of ['stale','changes_requested','draft','unknown'])assert.equal(validators.localization({...current,status}),false,status);
 assert.equal(validators.localization({...current,status:'todo',stale:true,current_review_state:'changes_requested',current_review_revision:3}),true);
 const absent={...current,current_version_id:null,current_review_state:null,current_review_revision:null};assert.equal(validators.localization(absent),true);
 for(const invalid of [
  {...current,current_review_state:undefined},{...current,current_review_revision:undefined},
  {...current,current_review_state:null},{...current,current_review_revision:null},
  {...current,current_review_state:'unknown'},{...current,current_review_revision:-1},
  {...absent,current_review_state:'draft'},{...absent,current_review_revision:0}
 ])assert.equal(validators.localization(invalid),false,JSON.stringify(invalid));
});

test('localized version withdrawal journals exact revisions and retries without a second command',async()=>{
 const saved=storage(),calls=[];
 const command={path:base+'/'+graphicId+'/versions/'+versionId+'/delete',method:'POST',data:{operation_id:operation,
  expected_revision:7,expected_review_revision:2,expected_localization_revision:9}};
 const first=fixture(async(path,options)=>{calls.push({path,json:structuredClone(options.json)});throw Object.assign(new Error('timeout'),{uncertain:true});},saved);
 await assert.rejects(first.client.run(command));
 const second=fixture(async(path,options)=>{calls.push({path,json:structuredClone(options.json)});return {success:true,operation_id:operation};},saved);
 await second.client.run();assert.deepEqual(calls[0],calls[1]);assert.equal(second.client.pending(),null);
});

test('command data is detached before asynchronous work, preventing accidental mutation',async()=>{
 let observed;const {client}=fixture(async(_path,options)=>{observed=options;return uploadAck(options);});
 const {file,command}=await fileCommand(client);const work=client.run(command,file);command.data.name='Changed after submit';
 await work;assert.equal(observed.body.get('name'),'Menu');
});

test('saved commands cannot escape canonical graphics scope or target a binary endpoint',()=>{
 for(const path of ['https://attacker.invalid',base+'/../tasks',base+'/export',base+'/'+graphicId+'/versions/'+versionId+'/download','/api/v1/projects/'+'e'.repeat(32)+'/graphics']){
  const saved=storage();saved.setItem('scoped-command',JSON.stringify({path,method:'POST',data:{operation_id:operation}}));
  const {client}=fixture(async()=>assert.fail('No request allowed'),saved);assert.throws(()=>client.pending(),/Invalid saved/);
 }
});

test('only PNG/JPEG files are admitted to an upload, and restored journals remain bounded',async()=>{
 const {client,saved}=fixture(async()=>assert.fail('No request allowed'));
 await assert.rejects(client.describeFile(new File(['<svg/>'],'image.svg',{type:'image/svg+xml'})),error=>error.code==='invalid');
 await assert.rejects(client.describeFile(new File([],'empty.png',{type:'image/png'})),error=>error.code==='invalid');
 saved.setItem('scoped-command','x'.repeat(131073));assert.throws(()=>client.pending(),/Invalid saved/);
});

test('graphics DTO admits canonical color names and stale source evidence without rendered HTML',()=>{
 assert.equal(validators.tag({id:graphicId,name:'<img src=x>',color:'purple',revision:0}),true);
 assert.equal(validators.tag({id:graphicId,name:'Label',color:'url(https://attacker.invalid)',revision:0}),false);
 assert.equal(validators.version(version('f'.repeat(64))),true);
 assert.equal(validators.version({...version('f'.repeat(64)),mime:'image/svg+xml'}),false);
});
