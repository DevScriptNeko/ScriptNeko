const {test}=require('node:test');
const assert=require('node:assert/strict');
const {preview}=require('../static/translation-preview-client.js');
const command={request_id:'preview-correlation-id',revision:'a'.repeat(64),line:{id:'54.660'},provider:'deepseek',source_locale:'EN-us',target_locale:'de'};
const valid={success:true,project_id:'fixture',request_id:command.request_id,configuration_revision:command.revision,source_id:'54.660',provider:'deepseek',source_locale:'en-US',target_locale:'de',translation:'<literal> Result'};
test('one POST with sufficient timeout and literal result',async()=>{
    let calls=0;
    const api={request:async(path,options)=>{calls++;assert.equal(path,'/api/v1/projects/fixture/translation-previews');assert.equal(options.timeoutMs,125000);assert.deepEqual(options.json,command);return valid;}};
    assert.equal(await preview(api,'fixture',command),valid.translation);assert.equal(calls,1);
});
test('wrong correlation, project, revision, source, provider or language never becomes a result',async()=>{
    for(const patch of [{request_id:'other'},{project_id:'other'},{configuration_revision:'b'.repeat(64)},{source_id:'other'},
        {provider:'other'},{source_locale:'ja'},{target_locale:'pl'},{translation:''},{translation:{}},{success:false}]) {
        let calls=0;
        await assert.rejects(preview({request:async()=>{calls++;return {...valid,...patch};}},'fixture',command),{code:'invalid_response',uncertain:true});
        assert.equal(calls,1);
    }
});
test('lost response does not automatically retry or convert errors to success',async()=>{
    let calls=0;const error=Object.assign(Error('offline'),{code:'network_error',uncertain:true});
    await assert.rejects(preview({request:async()=>{calls++;throw error;}},'fixture',command),error);assert.equal(calls,1);
});
