'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {createTransfer,MAX_ARCHIVE_BYTES}=require('../static/appearance-transfer.js');
const customization=()=>({palettes:{light:{primary:'#123456'},dark:{bg:'#112233'}},images:{sidebar:'a'.repeat(64),topbar:null}});
const snapshot=()=>({selected:'neko',templates:[{id:'neko'},{id:'plum'}],customization:customization()});
const settings=()=>({state:{snapshot:snapshot(),busy:false,pending:null,blocked:false}});
const draft=()=>({template:'neko',customization:customization()});
const zip=()=>new Response(new Uint8Array([80,75,3,4,0,0]),{headers:{'Content-Type':'application/zip'}});

test('export captures both unsaved palettes and image IDs without saving or racing another transfer',async()=>{
 const parent=settings(),before=structuredClone(parent.state),calls=[];let release;
 const api={raw:async(url,options)=>{calls.push({url,options});await new Promise(resolve=>release=resolve);return zip();},request:async()=>assert.fail('Export must not call a settings command')};
 const controller=createTransfer(api,parent),value=draft();
 value.template='plum';value.customization.palettes.dark.primary='#fedcba';
 const exporting=controller.exportDraft(value);assert.equal(controller.available(),false);
 value.customization.palettes.dark.primary='#000000';
 await assert.rejects(controller.importArchive(new File(['zip'],'x.zip')),error=>error.code==='appearance.transfer.wait');
 release();const result=await exporting;
 assert.equal(result.filename,'plum_scriptneko_theme.zip');assert.equal(result.blob.type,'application/zip');
 assert.equal(calls[0].url,'/api/v1/settings/appearance/export');
 const sent=JSON.parse(calls[0].options.body);
 assert.equal(sent.customization.palettes.dark.primary,'#fedcba');assert.equal(sent.customization.images.sidebar,'a'.repeat(64));
 assert.deepEqual(parent.state,before);assert.equal(controller.available(),true);
});

test('import stages a validated detached draft and leaves saved snapshot unchanged',async()=>{
 const parent=settings(),before=structuredClone(parent.state),value=draft();value.customization.palettes.light.bg='#abcdef';
 const calls=[];
 const controller=createTransfer({request:async(url,options)=>{calls.push({url,options});return {success:true,values:value};}},parent);
 const file=new File(['fixture-zip'],'appearance.zip');const result=await controller.importArchive(file);
 assert.equal(calls[0].url,'/api/v1/settings/appearance/import');assert.equal(calls[0].options.body.get('archive').name,'appearance.zip');
 assert.deepEqual(result,value);assert.notEqual(result,value);assert.notEqual(result.customization,value.customization);
 assert.deepEqual(parent.state,before);assert.equal(controller.available(),true);
});

test('declining replacement and invalid import response cannot replace the saved state',async()=>{
 const parent=settings(),before=structuredClone(parent.state);let calls=0;
 const controller=createTransfer({request:async()=>{calls++;return {success:true,values:{...draft(),template:'uninstalled'}};}},parent);
 assert.equal(await controller.importArchive(new File(['zip'],'x.zip'),async()=>false),null);assert.equal(calls,0);
 await assert.rejects(controller.importArchive(new File(['zip'],'x.zip')),error=>error.code==='appearance.transfer.invalidArchive');
 assert.deepEqual(parent.state,before);assert.equal(controller.state.busy,false);
});

test('unknown save receipts, conflicting snapshots and ongoing reads block transfer requests',async()=>{
 for(const override of [{pending:{operation_id:'uncertain'}},{blocked:true},{busy:true},{snapshot:null}]){
  const parent=settings();Object.assign(parent.state,override);let calls=0;
  const controller=createTransfer({raw:async()=>{calls++;return zip();},request:async()=>{calls++;}},parent);
  await assert.rejects(controller.exportDraft(draft()),error=>error.code==='appearance.transfer.wait');
  await assert.rejects(controller.importArchive(new File(['zip'],'x.zip')),error=>error.code==='appearance.transfer.wait');
  assert.equal(calls,0);assert.equal(controller.state.busy,false);
 }
});

test('oversized archives fail before upload or confirmation; export HTML cannot become a downloaded ZIP',async()=>{
 const parent=settings();let confirmations=0,calls=0,signal;
 const controller=createTransfer({request:async()=>{calls++;},raw:async(_url,options)=>{signal=options.signal;return new Response('<html>Login</html>',{headers:{'Content-Type':'text/html'}});}},parent);
 await assert.rejects(controller.importArchive({size:MAX_ARCHIVE_BYTES+1},async()=>{confirmations++;return true;}),error=>error.code==='appearance.transfer.tooLarge');
 assert.equal(calls,0);assert.equal(confirmations,0);
 await assert.rejects(controller.exportDraft(draft()),error=>error.code==='appearance.transfer.exportFailed');
 assert.equal(signal.aborted,true);
 assert.equal(controller.state.busy,false);
});

test('stream and declared byte budgets release the transfer lock after a rejected download',async()=>{
 let signal;
 const controller=createTransfer({raw:async(_url,options)=>{signal=options.signal;return new Response(new Uint8Array([80,75,3,4]),{
  headers:{'Content-Type':'application/zip','Content-Length':String(MAX_ARCHIVE_BYTES+1)}
 });}},settings());
 await assert.rejects(controller.exportDraft(draft()),error=>error.code==='appearance.transfer.tooLarge');
 assert.equal(controller.available(),true);
 assert.equal(signal.aborted,true);
 let cancelled=false;
 const stream=new ReadableStream({start(c){c.enqueue(new Uint8Array(MAX_ARCHIVE_BYTES+1));},cancel(){cancelled=true;}});
 const streamed=createTransfer({raw:async()=>new Response(stream,{headers:{'Content-Type':'application/zip'}})},settings());
 await assert.rejects(streamed.exportDraft(draft()),error=>error.code==='appearance.transfer.tooLarge');
 assert.equal(cancelled,true);assert.equal(streamed.available(),true);
});
