'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const path=require('node:path'),{execFileSync}=require('node:child_process');
globalThis.ScriptNekoGraphicsAI=require('../static/graphics-ai-workspace.js');
const {contract}=require('../static/ai-team-workspace.js');
const actual=JSON.parse(execFileSync(path.resolve(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python'),[path.resolve('tests/graphics_ai_contract_fixture.py')],{encoding:'utf8'}));
test('the actual offline SQLite service read is accepted by the shared renderer contract',()=>{
 assert.equal(contract.run(actual.detail.run),true);assert.equal(contract.detail(actual.detail),true);
 assert.equal(Object.hasOwn(actual.detail.run.settings,'source_locale'),false);assert.equal(actual.detail.graphics_workflow.source_locale,'en');assert.equal(actual.detail.graphics_workflow.target_locale,'pl');
 assert.equal(typeof actual.detail.graphics_workflow.items[0].result.detect.scope_coverage,'number');
 assert.equal(actual.item.analyses.detect.result.fragments[0].text,'Start game');
 for(const attempt of actual.detail.attempts){assert.equal(Object.hasOwn(attempt,'response'),false);assert.equal(attempt.has_response,true);}
});
test('uncertain text absence is nullable and bounded numeric coverage has one canonical representation',()=>{
 const summary=actual.detail.graphics_workflow.items[0].result.detect;
 assert.equal(contract.analysis({...summary,has_text:null,scope_coverage:.5,truncated:true,uncertainties:['partial_image_coverage']}),true);
 for(const value of ['full',NaN,Infinity,-.1,1.1])assert.equal(contract.analysis({...summary,scope_coverage:value}),false);
 assert.equal(contract.analysis({...summary,confidence:NaN}),false);
 assert.equal(contract.analysis({...summary,uncertainties:Array(17).fill('uncertain')}),false);
 assert.equal(contract.analysis({...summary,languages:Array.from({length:21},(_,index)=>({code:'en-'+String(index).padStart(2,'0'),confidence:1}))}),false);
});
test('raw attempts and truncated workflow scope cannot masquerade as a lightweight canonical read',()=>{
 const raw=structuredClone(actual.detail);raw.attempts[0].response='This belongs to the lazy endpoint';assert.equal(contract.detail(raw),false);
 const invalid=structuredClone(actual.detail);invalid.graphics_workflow.items[0].result.detect.scope_coverage='full';assert.equal(contract.detail(invalid),false);
 const stale=structuredClone(actual.detail);stale.run.settings.source_locale='ja';assert.equal(contract.detail(stale),false);
});
