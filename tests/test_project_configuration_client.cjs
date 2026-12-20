const {test} = require('node:test');
const assert = require('node:assert/strict');
const {createCommandOwner,validRecords,recoverLegacyDraft} = require('../static/project-configuration.js');

const project = '1'.repeat(32), original = 'a'.repeat(64), changed = 'b'.repeat(64);
const character=(name,gender,desc)=>({id:name==='Alice'?'a'.repeat(32):'b'.repeat(32),name,gender,desc,aliases:[],speakers:[name],external_refs:[]});
const values = {templates:['json'],engine:'workbench',source_locale:'en',target_locale:'pl',prompt_mode:'custom',prompt:'Original prompt',story_context:'',characters:[character('Alice','F','Calm')]};
const configuration = patch => ({id:project,folder:'Fixture',revision:original,glossary:[],glossary_revision:'c'.repeat(64),default_project_prompt:'Global',...structuredClone(values),...patch});
function setup(request,records = {}) {
    const writes = [];
    const owner = createCommandOwner({projectId:project,records,api:{request},persist:next=>{writes.push(structuredClone(next));return true;}});
    return {owner,writes};
}

test('canonical CAS save never rewrites glossary or invents operation receipts',async()=>{
    const calls=[];
    const {owner}=setup(async(path,options)=>{calls.push({path,options});return options?.method === 'PATCH'?configuration({...options.json,revision:changed}):configuration();});
    await owner.read();await owner.save({...values,prompt:'New prompt'});
    assert.equal(calls[1].path,'/api/v1/projects/'+project+'/configuration');
    assert.deepEqual(Object.keys(calls[1].options.json).sort(),['revision',...Object.keys(values)].sort());
    assert.equal(calls[1].options.json.revision,original);assert.equal(owner.state().pending,null);assert.equal(owner.state().draft,null);
    assert.equal(owner.state().snapshot.prompt,'New prompt');
});

test('real JSON key order does not reject a character ACK or create a phantom dirty draft',async()=>{
    const wire=configuration({characters:[{desc:'Calm',gender:'F',name:'Alice',speakers:['Alice'],external_refs:[],aliases:[],id:'a'.repeat(32)}]});
    const {owner}=setup(async(_path,options)=>options?.method?{...wire,prompt:options.json.prompt,revision:changed}:wire);
    await owner.read();owner.capture({...values});assert.equal(owner.state().draft,null);
    await owner.save({...values,prompt:'Committed character context'});
    assert.equal(owner.state().pending,null);assert.equal(owner.state().draft,null);assert.equal(owner.state().snapshot.characters[0].name,'Alice');
    owner.capture({...values,prompt:'Committed character context'});assert.equal(owner.state().draft,null);
});

test('canonical equality still rejects changed character content and ordered parser/character lists',async()=>{
    for(const change of [r=>r.characters[0].desc='different',r=>r.characters[0].gender='M',r=>r.characters.reverse(),r=>r.templates.reverse()]){
        const sent={...values,templates:['json','second'],characters:[values.characters[0],character('Bob','M','Loud')]};
        const {owner}=setup(async(_path,options)=>{
            if(!options?.method)return configuration(structuredClone(sent));
            const response=configuration({...structuredClone(sent),revision:changed});change(response);return response;
        });
        await owner.read();await assert.rejects(owner.save(sent),{code:'invalid_response'});assert.ok(owner.state().pending);
    }
});

test('uncertain save survives reload and exact retry ignores newer form text',async()=>{
    let attempts=0,stored, firstCommand;
    const transport=async(_path,options)=>{
        if(options?.method !== 'PATCH')return configuration();
        attempts++;
        if(attempts === 1){firstCommand=structuredClone(options.json);throw Object.assign(new Error('Lost response'),{uncertain:true});}
        assert.deepEqual(options.json,firstCommand);return configuration({...options.json,revision:changed});
    };
    const first=createCommandOwner({projectId:project,api:{request:transport},persist:records=>{stored=structuredClone(records);return true;}});
    await first.read();await assert.rejects(first.save({...values,prompt:'Submitted'}));first.capture({...values,prompt:'Newer local draft'});
    const resumed=createCommandOwner({projectId:project,records:stored,api:{request:transport},persist:records=>{stored=structuredClone(records);return true;}});
    await resumed.read();await resumed.retry();
    assert.equal(attempts,2);assert.equal(resumed.state().draft.values.prompt,'Newer local draft');assert.equal(resumed.state().draft.revision,changed);
    assert.equal(resumed.state().pending,null);
});

test('refresh after another administrator save preserves the original draft CAS',async()=>{
    let reads=0,submitted;
    const {owner}=setup(async(_path,options)=>{
        if(options?.method === 'PATCH'){submitted=options.json;throw Object.assign(new Error('Concurrent update'),{code:'conflict'});}
        return configuration({revision:++reads>1?changed:original,prompt:reads>1?'Other administrator':'Original prompt'});
    });
    await owner.read();owner.capture({...values,prompt:'My draft'});await owner.read();await assert.rejects(owner.save({...values,prompt:'My draft'}),{code:'conflict'});
    assert.equal(submitted.revision,original);assert.equal(owner.state().draft.values.prompt,'My draft');assert.equal(owner.state().pending.revision,original);
});

test('one in-flight PATCH is observed twice without repeating its mutation',async()=>{
    let accept, count=0;
    const {owner}=setup(async(_path,options)=>{
        if(!options?.method)return configuration();count++;await new Promise(resolve=>{accept=resolve;});return configuration({...options.json,revision:changed});
    });
    await owner.read();const first=owner.save({...values,prompt:'First'}), second=owner.save({...values,prompt:'Second'});
    assert.equal(count,1);assert.equal(owner.state().busy,true);accept();await Promise.all([first,second]);assert.equal(count,1);assert.equal(owner.state().snapshot.prompt,'First');
});

test('native language policy rejection preserves the draft and permits a corrected pair without reload',async()=>{
    let mutations=0;
    const {owner}=setup(async(_path,options)=>{
        if(!options?.method)return configuration();
        mutations++;
        if(options.json.target_locale === 'de')throw Object.assign(new Error('Native language pair is bound'),{code:'native_language_bound'});
        return configuration({...options.json,revision:changed});
    });
    await owner.read();
    await assert.rejects(owner.save({...values,target_locale:'de',prompt:'Keep my instruction'}),{code:'native_language_bound'});
    assert.equal(owner.state().pending,null);
    assert.equal(owner.state().draft.values.target_locale,'de');
    assert.equal(owner.state().draft.values.prompt,'Keep my instruction');
    assert.equal(owner.state().snapshot.revision,original);
    await owner.save({...owner.state().draft.values,target_locale:values.target_locale});
    assert.equal(mutations,2);assert.equal(owner.state().draft,null);
    assert.equal(owner.state().snapshot.prompt,'Keep my instruction');
});

test('uncertain native language errors retain the exact command for reconciliation',async()=>{
    const {owner}=setup(async(_path,options)=>{
        if(!options?.method)return configuration();
        throw Object.assign(new Error('Uncertain transport outcome'),{code:'native_language_bound',uncertain:true});
    });
    await owner.read();
    await assert.rejects(owner.save({...values,prompt:'Keep this exact command'}),{uncertain:true});
    assert.equal(owner.state().pending.prompt,'Keep this exact command');
});

test('immutable submitted command cannot follow mutable caller objects',async()=>{
    let accept, captured;
    const {owner}=setup(async(_path,options)=>{
        if(!options?.method)return configuration();captured=options.json;await new Promise(resolve=>{accept=resolve;});return configuration({...options.json,revision:changed});
    });
    await owner.read();const form=structuredClone(values),saving=owner.save(form);form.characters[0].desc='Mutated';form.templates.push('other');
    assert.equal(captured.characters[0].desc,'Calm');assert.deepEqual(captured.templates,['json']);assert.ok(Object.isFrozen(captured));assert.ok(Object.isFrozen(captured.characters[0]));accept();await saving;
});

test('bad acknowledgments keep the original command available for exact retry',async()=>{
    for(const patch of [{id:'2'.repeat(32)},{revision:'bad'},{prompt:'Different'},{characters:[]},{templates:['other']}]) {
        const {owner}=setup(async(_path,options)=>options?.method?configuration({...options.json,...patch}):configuration());
        await owner.read();await assert.rejects(owner.save({...values,prompt:'Requested'}),{code:'invalid_response',uncertain:true});
        assert.equal(owner.state().pending.prompt,'Requested');assert.equal(owner.state().pending.revision,original);
    }
});

test('storage failure prevents a network mutation before pending intent is durable',async()=>{
    let calls=0;
    const owner=createCommandOwner({projectId:project,api:{request:async(_path,options)=>{if(options?.method)calls++;return configuration();}},persist:()=>false});
    await owner.read();await assert.rejects(owner.save({...values,prompt:'New'}),{code:'draft_storage'});assert.equal(calls,0);
});

test('failure clearing an accepted command is reported as confirmed, not an unsent save',async()=>{
    let stored, count=0;
    const owner=createCommandOwner({projectId:project,api:{request:async(_path,options)=>options?.method?configuration({...options.json,revision:changed}):configuration()},
        persist:records=>{if(++count>=3)return false;stored=structuredClone(records);return true;}});
    await owner.read();await assert.rejects(owner.save({...values,prompt:'New'}),{code:'draft_storage',confirmed:true});assert.equal(owner.state().snapshot.prompt,'New');assert.equal(stored.pending.prompt,'New');
});

test('explicit reload discards intentions only after a successful authorized read',async()=>{
    let fail=true;
    const records={draft:{revision:original,values},pending:{revision:original,...values}};
    const {owner}=setup(async()=>{if(fail)throw new Error('Forbidden');return configuration({revision:changed,prompt:'Server'});},records);
    await assert.rejects(owner.reload());assert.equal(owner.state().pending.revision,original);
    fail=false;await owner.reload();assert.equal(owner.state().pending,null);assert.equal(owner.state().draft,null);assert.equal(owner.state().snapshot.prompt,'Server');
});

test('invalid but well-formed form text is preserved without sending it',async()=>{
    let calls=0;const {owner}=setup(async()=>{calls++;return configuration();});await owner.read();
    owner.capture({...values,source_locale:'',prompt:''});assert.equal(owner.state().draft.values.prompt,'');
    await assert.rejects(owner.save({...values,source_locale:'',prompt:''}),{code:'invalid'});assert.equal(calls,1);
});

test('draft projects with an empty parser selection can be read and configured',async()=>{
    const {owner}=setup(async()=>configuration({templates:[]}));await owner.read();assert.deepEqual(owner.state().snapshot.templates,[]);
    owner.capture({...values,prompt:'Ready'});assert.deepEqual(owner.state().draft.values.templates,['json']);
});

test('unchanged capture stays pristine and normalized language ACK is accepted',async()=>{
    const {owner}=setup(async(_path,options)=>options?.method?configuration({...options.json,source_locale:'en-US',revision:changed}):configuration());
    await owner.read();owner.capture(values);assert.equal(owner.state().draft,null);await owner.save({...values,source_locale:'EN-us'});assert.equal(owner.state().snapshot.source_locale,'en-US');
});

test('journal rejects unknown fields, malformed identities and noncanonical commands',()=>{
    assert.equal(validRecords({}),true);assert.equal(validRecords({draft:{revision:original,values}}),true);
    for(const record of [{pending:null},{draft:false},{alias:values},{pending:{revision:original,...values,glossary:[]}},{draft:{revision:'bad',values}},{draft:{revision:original,values:{...values,characters:[{name:'Alice',gender:'X',desc:''}]}}}])assert.equal(validRecords(record),false);
    assert.throws(()=>createCommandOwner({projectId:'Fixture',api:{}}));assert.throws(()=>createCommandOwner({projectId:project,records:{pending:false},api:{}}));
});

test('invalid language syntax stays an editable draft and never publishes a pending command',async()=>{
    for(const change of [
        {source_locale:'e'}, {source_locale:'abcdefghi'}, {source_locale:' en'},
        {source_locale:'en\n'}, {target_locale:'??'}, {target_locale:'pl_PL'},
        {target_locale:'pl--PL'}, {target_locale:'pl-abcdefghi'}
    ]) {
        let mutations=0;
        const {owner,writes}=setup(async(_path,options)=>{
            if(!options?.method)return configuration();
            mutations++;return configuration({...options.json,revision:changed});
        });
        await owner.read();const draft={...values,prompt:'Retain my instruction',...change};owner.capture(draft);
        const journalCount=writes.length;
        await assert.rejects(owner.save(draft),{code:'invalid'});
        assert.equal(mutations,0);assert.equal(writes.length,journalCount);
        assert.equal(owner.state().pending,null);assert.deepEqual(owner.state().draft.values,draft);
        await owner.save({...values,prompt:draft.prompt});
        assert.equal(mutations,1);assert.equal(owner.state().pending,null);assert.equal(owner.state().draft,null);
    }
});

test('accepted language tags and the normalized language pair agree with the canonical backend syntax',async()=>{
    for(const [source,normalized] of [['zh-Hant-TW','zh-Hant-TW'],['EN-us','en-US'],
        ['eng-Latn-419','eng-Latn-419'],['abcdefgh-a1234567','abcdefgh-a1234567']]) {
        const {owner}=setup(async(_path,options)=>options?.method
            ? configuration({...options.json,source_locale:normalized,revision:changed}) : configuration());
        await owner.read();await owner.save({...values,source_locale:source});
        assert.equal(owner.state().snapshot.source_locale,normalized);
    }
    const {owner}=setup(async(_path,options)=>options?.method
        ? configuration({...options.json,source_locale:'en',target_locale:'pl',revision:changed}) : configuration());
    await owner.read();await owner.save({...values,source_locale:'EN',target_locale:'PL',prompt_mode:'default'});
    assert.equal(owner.state().snapshot.prompt_mode,'default');
});


test('legacy pending configuration text is recovered as a draft with canonical identities, never a command',()=>{
 const legacy={templates:['json'],engine:'workbench',source_locale:'en',target_locale:'pl',prompt_mode:'custom',prompt:'Unconfirmed old prompt',characters:[{name:'Alice',gender:'F',desc:'Old local character draft'}]};
 const server=configuration({story_context:'New shared context',characters:[{...values.characters[0],aliases:['Arisu'],external_refs:[{namespace:'vndb',id:'c1'}]}]});
 const recovered=recoverLegacyDraft({pending:{revision:original,...legacy}},server);
 assert.equal(recovered.prompt,legacy.prompt);assert.equal(recovered.story_context,server.story_context);assert.equal(recovered.characters[0].id,server.characters[0].id);assert.deepEqual(recovered.characters[0].external_refs,server.characters[0].external_refs);assert.ok(!('revision' in recovered));
 assert.equal(recoverLegacyDraft({pending:{...legacy,folder:'stale alias'}},server),null);
 assert.equal(recoverLegacyDraft({draft:{values:{...legacy,characters:[{name:'A',gender:'X',desc:''}]}}},server),null);
});


test('invalid character mappings remain a recoverable draft without publishing an invalid command',async()=>{
 for(const change of [characters=>characters[0].aliases=['x'.repeat(513)],characters=>characters.push({...characters[0],id:'b'.repeat(32)}),characters=>characters[0].speakers=Array.from({length:1001},(_,index)=>'Speaker '+index)]){
  let writes=0;const {owner}=setup(async(_path,options)=>{if(options?.method)writes++;return configuration();});await owner.read();const draft=structuredClone(values);change(draft.characters);owner.capture(draft);
  assert.deepEqual(owner.state().draft.values.characters,draft.characters);await assert.rejects(owner.save(draft),{code:'invalid'});assert.equal(writes,0);assert.equal(owner.state().pending,null);
 }
});
