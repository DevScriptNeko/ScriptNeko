/* Draft previews make one provider call. Request IDs correlate; they do not deduplicate. */
(function(root) {
    'use strict';
    const locale=value=>value.split('-').map((part,index)=>index===0?part.toLowerCase():part.length===2?part.toUpperCase():part.length===4?part[0].toUpperCase()+part.slice(1).toLowerCase():part.toLowerCase()).join('-');
    async function preview(api,project,command) {
        const result=await api.request('/api/v1/projects/'+encodeURIComponent(project)+'/translation-previews',{
            method:'POST',json:command,timeoutMs:125000
        });
        if(result?.success!==true||result.project_id!==project||result.request_id!==command.request_id||
            result.configuration_revision!==command.revision||result.source_id!==command.line.id||
            typeof result.provider!=='string'||!result.provider|| (command.provider&&result.provider!==command.provider)||
            result.source_locale!==locale(command.source_locale)||result.target_locale!==locale(command.target_locale)||
            typeof result.translation!=='string'||!result.translation.trim()||result.translation.length>200000) {
            throw Object.assign(new Error('Invalid preview response'),{code:'invalid_response',uncertain:true});
        }
        return result.translation;
    }
    if(typeof module!=='undefined')module.exports={preview};
    else root.ScriptNekoTranslationPreview=Object.freeze({preview});
})(globalThis);
