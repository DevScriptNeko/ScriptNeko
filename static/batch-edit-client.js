/* Batch plans and scoped durable commands; retries never create a new intent. */
(function(root) {
    'use strict';
    const Store = typeof module !== 'undefined' ? require('./scoped-draft-store.js') : root.ScriptNekoDraftStore;
    const Receipts = typeof module !== 'undefined' ? require('./edit-receipts.js') : root.ScriptNekoEditReceipts;
    const kinds = ['replace','copy-source'];
    const exact = (value,keys) => Store.object(value) && Object.keys(value).length===keys.length && keys.every(key=>Object.hasOwn(value,key));
    const operation = value => typeof value==='string' && /^[A-Za-z0-9_-]{16,128}$/.test(value);
    function characters(value) {
        if(typeof value!=='string')return Infinity;
        let count=0;
        for(const character of value) {
            const code=character.charCodeAt(0);
            if(character.length===1 && code>=0xd800 && code<=0xdfff)return Infinity;
            count++;
        }
        return count;
    }
    const documentId = value => typeof value==='string' && value.length>0 && characters(value)<=128;
    function previewText(value) {
        let result='',count=0;
        for(const character of value){if(count++===160)break;result+=character;}
        return result;
    }
    const clone = value => JSON.parse(JSON.stringify(value));
    function freeze(value) {if(value && typeof value==='object'){Object.values(value).forEach(freeze);Object.freeze(value);}return value;}
    function validOptions(kind,value) {
        if(kind==='copy-source') return exact(value,['only_empty']) && typeof value.only_empty==='boolean';
        const required=['find_text','replace_with_text','case_sensitive','whole_word','use_regex'];
        return Store.object(value) && required.every(key=>Object.hasOwn(value,key))
            && Object.keys(value).every(key=>[...required,'document_id','entry_status'].includes(key))
            && typeof value.find_text==='string' && value.find_text.length>0 && characters(value.find_text)<=2000
            && characters(value.replace_with_text)<=10000
            && ['case_sensitive','whole_word','use_regex'].every(key=>typeof value[key]==='boolean')
            && (!Object.hasOwn(value,'document_id') || documentId(value.document_id))
            && (!Object.hasOwn(value,'entry_status') || ['untranslated','translated','edited','approved'].includes(value.entry_status));
    }
    function validEdits(edits,options={}) {
        const ids=new Set();let size=0;
        return Array.isArray(edits) && edits.length<=10000 && edits.every(edit=>{
            if(!exact(edit,['id','document_id','expected_revision','new_text']) || !Number.isSafeInteger(edit.id) || edit.id<=0
                || ids.has(edit.id) || !documentId(edit.document_id) || (options.document_id && edit.document_id!==options.document_id)
                || !Store.revision(edit.expected_revision)) return false;
            const length=characters(edit.new_text);
            if(length>1000000)return false;
            ids.add(edit.id);size+=length;return size<=8000000;
        });
    }
    function validPreview(preview) {
        return Array.isArray(preview) && preview.length<=10000 && preview.every(row=>Store.object(row)
            && typeof row.file_key==='string' && typeof row.unit_id==='string'
            && Number.isFinite(characters(row.old_text)) && Number.isFinite(characters(row.new_text)) && typeof row.is_locked==='boolean');
    }
    function createClient({request, projectId, storage, key, scope, id}) {
        const owned=Array.isArray(scope) && scope.length===4 && scope[3]===projectId && /^[a-f0-9]{32}$/.test(projectId || '')
            && ((scope[1]==='account' && /^[1-9][0-9]*$/.test(scope[2])) || (scope[1]==='guest' && /^[a-f0-9]{64}$/.test(scope[2])));
        const store=owned ? Store.create({storage,key,scope,validate:records=>Store.object(records)
            && Object.entries(records).every(([kind,record])=>kinds.includes(kind)
                && exact(record,['options','command','preview']) && validOptions(kind,record.options)
                && exact(record.command,['edits','operation_id']) && operation(record.command.operation_id)
                && validEdits(record.command.edits,record.options) && record.command.edits.length>0 && validPreview(record.preview))}) : null;
        const records={};
        for(const [kind,record] of Object.entries(store?.records || {})) records[kind]=freeze({options:record.options,command:record.command,
            plan:{count:record.command.edits.length,edits:record.command.edits,preview:record.preview}});
        const pending=new Map(), versions=new Map();
        const failure=()=>store?.failure() || {success:false,code:'invalid_identity',error:'Missing command owner'};
        const persist=()=>{
            const saved={};
            for(const [kind,record] of Object.entries(records)) if(record.command) saved[kind]={options:record.options,command:record.command,
                preview:record.plan.preview.map(row=>({...row,old_text:previewText(row.old_text),new_text:previewText(row.new_text)}))};
            return store?.write(saved) || false;
        };
        const call=async(kind,action,json)=>{
            try {return await request(`/api/v1/projects/${projectId}/batch-edits/${kind}/${action}`,{method:'POST',json:clone(json)});}
            catch(error){return {success:false,uncertain:true,error:String(error)};}
        };
        function invalidate(kind) {
            versions.set(kind,(versions.get(kind)||0)+1);
            if (!records[kind]?.command) delete records[kind];
        }
        async function preview(kind,options) {
            if(!store || !store.durable()) return failure();
            if(!kinds.includes(kind) || !validOptions(kind,options)) return {success:false,code:'invalid',error:'Invalid batch options'};
            if (records[kind]?.command || pending.has(kind)) return {success:false,code:'pending_command'};
            invalidate(kind);
            const version=versions.get(kind), input=clone(options);
            const result=await call(kind,'preview',input);
            if (versions.get(kind)!==version) return {success:false,code:'stale'};
            if (result?.success && (result.project_id!==projectId || result.kind!==kind || !validEdits(result.edits,input)
                || result.count!==result.edits.length || !validPreview(result.preview)))
                return {success:false,code:'invalid_plan',error:'Invalid batch preview'};
            if (result?.success) records[kind]=freeze({options:input,plan:clone(result)});
            return result;
        }
        function validReceipt(command,result) {
            return result.count===command.edits.length && Receipts.confirmed(result,command.operation_id,
                command.edits.map(edit=>({...edit,project_id:projectId,changes:{target_text:edit.new_text}})));
        }
        function apply(kind) {
            if (pending.has(kind)) return pending.get(kind);
            const record=records[kind];
            if(!store) return Promise.resolve(failure());
            if (!record?.plan?.count) return Promise.resolve(store.durable()?{success:false,code:'no_plan'}:failure());
            if(!record.command) records[kind]=freeze({...record,command:{edits:clone(record.plan.edits),operation_id:id()}});
            if(!persist()) return Promise.resolve(failure());
            const command=records[kind].command;
            const promise=(async()=>{
                let result=await call(kind,'apply',command);
                if(!result || typeof result.success!=='boolean' || (result.success && !validReceipt(command,result)))
                    result={success:false,uncertain:true,error:'Missing valid acknowledgement. Retry the same command.'};
                if (result.success) {
                    // Keep the command in memory as well if clearing its durable copy fails.
                    const retained=records[kind];delete records[kind];
                    if(!persist()){records[kind]=retained;result={...failure(),uncertain:true};}
                }
                pending.delete(kind);return result;
            })();
            pending.set(kind,promise);return promise;
        }
        function discard(kind) {
            if(pending.has(kind))return {success:false,code:'pending_command'};
            const retained=records[kind];
            if(!retained?.command)return {success:false,code:'no_command'};
            delete records[kind];
            if(!persist()){records[kind]=retained;return failure();}
            return {success:true};
        }
        return {preview,apply,invalidate,discard,durable:()=>!!store?.durable(),failure,get:kind=>records[kind],busy:kind=>pending.has(kind)};
    }
    if(typeof module!=='undefined')module.exports={createClient};
    else root.ScriptNekoBatchEdits=Object.freeze({createClient});
})(globalThis);
