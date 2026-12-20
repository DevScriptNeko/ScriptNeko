'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {create}=require('../static/ai-team-demo-data.js');
const t=(key,values)=>values?key+' '+JSON.stringify(values):key;
const entry=(id,overrides={})=>({id,revision:7,unit_id:'54.'+id,speaker:'Fixture speaker',source_text:'Actual source '+id,target_text:'Existing translation '+id,...overrides});
const sample=(id,entries=[entry(id)])=>({document_id:'document-'+id,file_key:'scene-'+id+'.cst.json',entries});
function deepFreeze(value){if(value&&typeof value==='object'){Object.freeze(value);for(const item of Object.values(value))deepFreeze(item);}return value;}

test('actual project files and dialogue text back all eight read-only scenarios',()=>{
 const samples=[sample(10,[entry(101),entry(102),entry(103)]),sample(20,[entry(201,{speaker:null,target_text:'',revision:0})])];
 const records=create(t,samples);
 assert.equal(records.length,8);
 assert.deepEqual(records.map(detail=>detail.run.state),['completed','completed','running','paused','failed','uncertain','cancelled','imported']);
 for(const [index,detail] of records.entries()){
  const source=samples[index%samples.length];
  assert.equal(detail.run.document_id,source.document_id);
  assert.equal(detail.run.kind,'dialogues');
  assert.equal(detail.run.demo,true);
  assert.equal(detail.run.item_count,source.entries.length);
  assert.deepEqual(detail.entries,source.entries);
  assert.notEqual(detail.entries,source.entries);
  assert.notEqual(detail.entries[0],source.entries[0]);
  assert.equal(detail.run.calls_used,detail.attempts.length);
  assert.ok(detail.run.id.startsWith('demo-team-run-'));
  assert.equal(detail.run.display_name,t('aiTeam.demoPreview.sampleName',{file:source.file_key,first:source.entries[0].unit_id,last:source.entries.at(-1).unit_id}));
  for(const [number,proposal] of detail.proposals.entries()){
   const actual=source.entries[number];
   assert.equal(proposal.entry_id,actual.id);
   assert.equal(proposal.document_id,source.document_id);
   assert.equal(proposal.source_text,actual.source_text);
   assert.equal(proposal.target_before,actual.target_text);
   assert.equal(proposal.current_text,actual.target_text);
   assert.equal(proposal.proposed_text,actual.target_text);
   assert.equal(proposal.base_revision,actual.revision);
   assert.equal(proposal.current_entry_revision,actual.revision);
   assert.equal(proposal.can_accept,undefined);
   assert.equal(proposal.can_decide,undefined);
   assert.equal(proposal.unit_id,actual.unit_id);
   assert.equal(proposal.speaker,actual.speaker);
   if(detail.run.state==='completed')assert.ok(['applied','unchanged'].includes(proposal.execution.outcome));
   assert.equal(proposal.actions,undefined);
   assert.deepEqual(detail.source_labels[proposal.id],{file_key:source.file_key,speaker:actual.speaker,unit_id:actual.unit_id});
  }
  for(const attempt of detail.attempts){
   assert.equal(attempt.request.system,'aiTeam.demoPreview.request');
   assert.equal(attempt.response,'aiTeam.demoPreview.response');
   const request=JSON.parse(attempt.request.user);
   assert.equal(request[0].source_text,source.entries[0].source_text);
  }
 }
});

test('source records stay immutable and independent from returned presenter records',()=>{
 const input=deepFreeze([sample(1,[entry(11),entry(12),entry(13)])]);
 const before=JSON.stringify(input),records=create(t,input),second=create(t,input);
 assert.equal(JSON.stringify(input),before);
 records[0].proposals[0].proposed_text='Changed only in the presenter';
 records[0].entries[0].target_text='Changed only in the scope presenter';
 records[0].run.settings.roles.translator.enabled=false;
 assert.equal(input[0].entries[0].target_text,'Existing translation 11');
 assert.equal(second[0].proposals[0].proposed_text,'Existing translation 11');
 assert.equal(second[0].entries[0].target_text,'Existing translation 11');
 assert.equal(records[1].run.settings.roles.translator.enabled,true);
 assert.equal(Object.isFrozen(records[0].source_labels),true);
 assert.equal(Object.isFrozen(records[0].source_labels[records[0].proposals[0].id]),true);
});

test('samples are bounded to three unique documents and three unique valid entries',()=>{
 const samples=[sample(1,[entry(1,{source_text:' '}),entry(2),entry(2),entry(3),entry(4),entry(5)]),sample(1),sample(2,[entry(21)]),sample(3,[entry(31)]),sample(4,[entry(41)])];
 const records=create(t,samples);
 assert.deepEqual([...new Set(records.map(detail=>detail.run.document_id))],['document-1','document-2','document-3']);
 assert.deepEqual(records[0].proposals.map(proposal=>proposal.entry_id),[2,3,4]);
 assert.equal(records.every(detail=>detail.run.item_count<=3),true);
});

test('missing or invalid project data produces no fabricated dialogue fallback',()=>{
 assert.deepEqual(create(t,[]),[]);
 assert.deepEqual(create(t,undefined),[]);
 assert.deepEqual(create(t,[sample(1,[]),sample(2,[entry(0),entry(3,{revision:-1}),entry(4,{unit_id:''}),entry(5,{speaker:42})])]),[]);
});
