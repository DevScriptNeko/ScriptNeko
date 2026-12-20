const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createCommands}=require('../static/plugin-settings.js');
const revision='a'.repeat(64);
const receipt=command=>({success:true,operation_id:command.operation_id,revision:'b'.repeat(64),replayed:false,warnings:[]});

test('uncertain settings save retries immutable command and rejects missing receipt',async()=>{
 const calls=[];let fail=true;
 const commands=createCommands({request:async(url,{json})=>{calls.push(structuredClone(json));if(fail)throw new Error('lost ACK');return receipt(json);}},()=> 'fixture-operation-one');
 const values={settings:{api_key:['fixture-secret']}};
 await assert.rejects(commands.send('plugin','/fixture',revision,values));
 values.settings.api_key[0]='changed';fail=false;
 await commands.send('plugin','/fixture','c'.repeat(64),values);
 assert.deepEqual(calls[0],calls[1]);assert.equal(commands.state('plugin').pending,null);
 const malformed=createCommands({request:async()=>({success:true})},()=> 'fixture-operation-two');
 await assert.rejects(malformed.send('plugin','/fixture',revision,{enabled:false}));
 assert.ok(malformed.state('plugin').pending);
});

test('conflict blocks rebasing until explicit reset; definite invalid input can be corrected',async()=>{
 let status=409,calls=0;
 const commands=createCommands({request:async()=>{calls++;throw Object.assign(new Error('Rejected'),{status});}},()=> 'fixture-operation-one');
 await assert.rejects(commands.send('plugin','/fixture',revision,{enabled:false}));
 assert.equal(commands.state('plugin').blocked,true);assert.equal(commands.state('plugin').pending,null);
 await assert.rejects(commands.send('plugin','/fixture','b'.repeat(64),{enabled:true}));assert.equal(calls,1);
 assert.equal(commands.reset(),true);status=400;
 await assert.rejects(commands.send('plugin','/fixture',revision,{settings:{model:''}}));
 assert.equal(commands.state('plugin').blocked,false);
});

test('duplicate submits share in-flight attempt and prevent resetting its identity',async()=>{
 let release,calls=0;
 const commands=createCommands({request:async(url,{json})=>{calls++;await new Promise(r=>release=r);return receipt(json);}},()=> 'fixture-operation-one');
 const first=commands.send('plugin','/fixture',revision,{enabled:false});
 const second=commands.send('plugin','/fixture',revision,{enabled:true});
 assert.equal(commands.reset(),false);assert.equal(calls,1);release();
 assert.deepEqual(await first,await second);assert.equal(commands.reset(),true);
});
