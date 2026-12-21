/* Edits receipts are historical snapshots. Authority errors precede receipt lookup. */
(function(root) {
    'use strict';
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    const revision=value=>Number.isSafeInteger(value)&&value>=0;
    const operation=value=>typeof value==='string'&&/^[A-Za-z0-9_-]{16,128}$/.test(value);
    const locked=value=>value===true||value===false||value===0||value===1;
    const identity=(entry,edit)=>object(entry)&&entry.id===edit.id&&entry.project_id===edit.project_id
        &&entry.document_id===edit.document_id&&revision(entry.revision);
    function matches(entry,changes) {
        return Object.entries(changes).every(([field,value])=>field==='is_locked'
            ? locked(entry[field])&&Boolean(entry[field])===value
            : field==='lock_note'&&value==='' ? entry[field]===''||entry[field]===null : entry[field]===value);
    }
    function confirmed(result,operationId,edits) {
        if(!object(result)||result.success!==true||result.operation_id!==operationId||!operation(operationId)
            ||result.uncertain||!Array.isArray(edits)||!edits.length
            ||!Array.isArray(result.entries)||result.entries.length!==edits.length)return false;
        const targets=new Map();
        for(const edit of edits) {
            if(!object(edit)||!Number.isSafeInteger(edit.id)||edit.id<=0||targets.has(edit.id)
                ||!revision(edit.expected_revision)||typeof edit.project_id!=='string'||!edit.project_id
                ||typeof edit.document_id!=='string'||!edit.document_id||!object(edit.changes)||!Object.keys(edit.changes).length)return false;
            targets.set(edit.id,edit);
        }
        const seen=new Set();
        return result.entries.every(entry=>{
            const edit=targets.get(entry?.id);
            if(!edit||!identity(entry,edit)||seen.has(edit.id)||!matches(entry,edit.changes)
                ||entry.revision!==edit.expected_revision&&entry.revision!==edit.expected_revision+1)return false;
            seen.add(edit.id);return true;
        });
    }
    function rejected(result,edits,operationId) {
        if(!object(result)||result.success!==false||result.uncertain)return false;
        if(result.code==='invalid')return operation(operationId)&&result.rejected_operation_id===operationId;
        if(!['conflict','locked'].includes(result.code))return false;
        const entry=result.current,edit=edits.find(edit=>identity(entry,edit));
        if(!edit||!(entry.target_text===null||typeof entry.target_text==='string')||!locked(entry.is_locked)
            ||!(entry.lock_note===null||typeof entry.lock_note==='string')
            ||!['untranslated','translated','edited','approved'].includes(entry.entry_status))return false;
        if(result.code==='conflict')return entry.revision!==edit.expected_revision;
        return entry.revision===edit.expected_revision&&Boolean(entry.is_locked)
            &&('target_text' in edit.changes||'source_text' in edit.changes);
    }
    function check(result,operationId,edits) {
        if(confirmed(result,operationId,edits)||rejected(result,edits,operationId))return result;
        return {success:false,uncertain:true,code:result?.success===true?'invalid_receipt':result?.code||'invalid_response',
            error:typeof result?.error==='string'?result.error:'The edit outcome is unconfirmed. Retry the original command.'};
    }
    const api=Object.freeze({confirmed,rejected,check,operation});
    if(typeof module!=='undefined')module.exports=api;else root.ScriptNekoEditReceipts=api;
})(globalThis);
