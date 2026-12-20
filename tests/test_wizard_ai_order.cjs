const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),acorn=require('acorn');
const source=fs.readFileSync(path.join(__dirname,'../static/script2.js'),'utf8');
const tree=acorn.parse(source,{ecmaVersion:'latest'});
const names=['wizardStepIds','wizardAfterFilesStage','wizardNext','wizardPrev','openWizardGenderChecks'];
const functions=tree.body.filter(node=>node.type==='FunctionDeclaration'&&names.includes(node.id.name)).map(node=>source.slice(node.start,node.end)).join('\n');
const stages=tree.body.flatMap(node=>node.type==='VariableDeclaration'?node.declarations:[]).find(node=>node.id.name==='wizardStages');
function environment({mode='ai',formats=false,enrichment=true,characters=true,madman=false,graphicsOnly=false}={}){
 const elements=new Map(),saved=[];
 const context={wizardMode:mode,wizardStage:'prompt',wizardFinalization:null,wizardProjectId:'a'.repeat(32),wizardFoldersVersion:1,wizardConfigurationRevision:'b'.repeat(64),
  wizardContext:{characters:characters?[{id:'c'.repeat(32),name:'Owned Alice',gender:'N'}]:[]},
  window:{ScriptNekoAutomation:{isWizardMadman:()=>madman}},structuredClone,
  document:{querySelector:()=>enrichment?{}:null,getElementById(id){if(!elements.has(id))elements.set(id,{open:false,value:id==='np-engine'?'chosen-nondefault':'',classList:{contains:()=>true}});return elements.get(id);}},
  wizardGraphicsOnly:()=>graphicsOnly,wizardUsesNativeFormats:()=>!formats,wizardOperationBusy:()=>false,
  updateWizardUI(){},saveWizardDraft:async()=>{saved.push(context.wizardStage);return true;},runWizardSetup:async()=>true,
  getSelectedTemplateNames:()=>['fixture'],validateWizardContextEntries:()=>true,wizardContextDirty:()=>false,
  readWizardSpeakers:async()=>{context.inventoryReads++;return true;},reviewWizardMapping:async()=>{context.mappingReviews++;return true;},
  inventoryReads:0,mappingReviews:0,t:key=>key,alert(){throw new Error('Unexpected alert');},wizardFeedback(message){if(message)throw new Error(message);},saved};
 vm.createContext(context);vm.runInContext('const wizardStages='+source.slice(stages.init.start,stages.init.end)+';\n'+functions,context);
 return context;
}
const array=value=>Array.from(value);
test('recognized assisted project puts instructions before AI5 and characters6',()=>{
 const env=environment();assert.deepEqual(array(env.wizardStepIds()),[1,10,9,6,3,7,5,8,4]);
 assert.equal(env.wizardStepIds().indexOf(3)+1,5);assert.equal(env.wizardStepIds().indexOf(7)+1,6);
 assert.equal(env.wizardAfterFilesStage(),'enrichment');
});
test('visible file formats adds its normal offset and absent enrichment removes no phantom step',()=>{
 assert.deepEqual(array(environment({formats:true}).wizardStepIds()),[1,10,2,9,6,3,7,5,8,4]);
 assert.deepEqual(array(environment({enrichment:false}).wizardStepIds()),[1,10,6,3,7,5,8,4]);
 assert.equal(environment({formats:true}).wizardAfterFilesStage(),'formats');
 assert.equal(environment({enrichment:false}).wizardAfterFilesStage(),'prompt');
});
test('ordinary manual and experimental Madman paths retain their existing stages',()=>{
 assert.deepEqual(array(environment({mode:'manual',formats:true}).wizardStepIds()),[1,10,2,8,9,5,4]);
 assert.deepEqual(array(environment({mode:'manual',enrichment:false}).wizardStepIds()),[1,10,8,5,4]);
 assert.deepEqual(array(environment({madman:true}).wizardStepIds()),[1,10,3,4]);
 assert.deepEqual(array(environment({madman:true,formats:true}).wizardStepIds()),[1,10,2,3,4]);
 assert.deepEqual(array(environment({graphicsOnly:true}).wizardStepIds()),[1,10,9,6,3,8,4]);
});
test('next and back follow semantic stages and preserve mapping review before glossary',async()=>{
 const env=environment();const expected=['ai','characters','mapping','glossary','review'];
 for(const stage of expected){await env.wizardNext();assert.equal(env.wizardStage,stage);}
 assert.ok(env.inventoryReads>0);assert.equal(env.mappingReviews,1);
 for(const stage of ['glossary','mapping','characters','ai','prompt']){await env.wizardPrev();assert.equal(env.wizardStage,stage);}
 assert.deepEqual(env.saved,[...expected,'glossary','mapping','characters','ai','prompt']);
});
test('restored character stage returns to AI setup without renumbering persisted IDs',async()=>{
 const env=environment({formats:true});env.wizardStage='characters';await env.wizardPrev();assert.equal(env.wizardStage,'ai');
 await env.wizardNext();assert.equal(env.wizardStage,'characters');
});
test('wizard checker receives the current nondefault provider before finalization',async()=>{
 const env=environment();let options;
 env.scriptNekoApi={request(){throw new Error('No unrelated metadata writes');}};
 env.saveWizardContext=async()=>true;
 env.window.ScriptNekoCharacterGender={async open(value){options=value;}};
 await env.openWizardGenderChecks();assert.equal(options.initialProvider,'chosen-nondefault');assert.equal(options.revision,env.wizardConfigurationRevision);
});
test('progress indicators use semantic display order and stable existing target IDs',()=>{
 assert.ok(source.includes("if(indicator)progress.append(indicator)"));
 const html=fs.readFileSync(path.join(__dirname,'../appearance/neko/project-wizard.html'),'utf8');
 const ids=[...html.matchAll(/id="np-step-indicator-(\d+)"/g)].map(match=>Number(match[1]));
 assert.deepEqual(ids,[1,10,2,9,6,3,7,5,8,4]);
 for(const id of ids)assert.ok(html.includes('id="np-step-'+id+'"'));
});
