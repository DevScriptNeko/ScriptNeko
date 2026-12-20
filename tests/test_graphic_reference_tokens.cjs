'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const runtime=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/text-references.js'),'utf8'),runtime);
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/graphic_reference_tokens.json'),'utf8'));
for(const sample of fixture.cases)test('canonical graphic token: '+sample.name,()=>{
 const tokens=JSON.parse(JSON.stringify(runtime.ScriptNekoTextReferences.graphicTokens(sample.text)));
 const mapped=tokens.filter(token=>token.id===fixture.source_id);assert.equal(mapped.length,sample.count);
 assert.deepEqual(mapped.map(token=>token.id),Array(sample.count).fill(fixture.source_id));
 let result='',offset=0;
 for(const token of tokens){assert.equal(sample.text.slice(token.start,token.end),'$'+token.id);result+=sample.text.slice(offset,token.start)+'$'+(token.id===fixture.source_id?fixture.destination_id:token.id);offset=token.end;}
 result+=sample.text.slice(offset);assert.equal(result,sample.expected);
});
