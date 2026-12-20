/* Read-only UI scenarios. Dialogue content belongs to the selected project;
 * execution states, model exchanges and usage counters are simulated. */
/** @param {typeof globalThis & import('../docs/ai-team-workspace').TeamDemoRuntime} root */
(function(root){
    'use strict';
    /**
     * Copy only a bounded set of actual dialogue records. No generated dialogue
     * replaces missing project data, and no source record is mutated.
     * @param {readonly import('../docs/ai-team-workspace').TeamDemoSample[]} samples
     * @returns {import('../docs/ai-team-workspace').TeamDemoSample[]}
     */
    function boundedSamples(samples){
        if(!Array.isArray(samples))return [];
        const documents=new Set();
        /** @type {import('../docs/ai-team-workspace').TeamDemoSample[]} */
        const result=[];
        for(const sample of samples){
            if(!sample||typeof sample.document_id!=='string'||!sample.document_id||typeof sample.file_key!=='string'||!sample.file_key||!Array.isArray(sample.entries)||documents.has(sample.document_id))continue;
            const identities=new Set();
            /** @type {import('../docs/ai-team-workspace').TeamEntry[]} */
            const entries=[];
            for(const entry of sample.entries){
                if(!entry||!Number.isSafeInteger(entry.id)||entry.id<=0||!Number.isSafeInteger(entry.revision)||entry.revision<0||typeof entry.source_text!=='string'||!entry.source_text.trim()||typeof entry.target_text!=='string'||typeof entry.unit_id!=='string'||!entry.unit_id||!(entry.speaker===null||typeof entry.speaker==='string')||identities.has(entry.id))continue;
                identities.add(entry.id);
                entries.push({id:entry.id,revision:entry.revision,source_text:entry.source_text,target_text:entry.target_text,speaker:entry.speaker,unit_id:entry.unit_id});
                if(entries.length===3)break;
            }
            if(!entries.length)continue;
            documents.add(sample.document_id);
            result.push({document_id:sample.document_id,file_key:sample.file_key,entries});
            if(result.length===3)break;
        }
        return result;
    }

    /**
     * Build isolated presenter records; their synthetic identities are never
     * submitted to command endpoints. Existing target text is displayed as-is:
     * these examples do not claim a model has reviewed or changed the project.
     * @param {(key:string,values?:Record<string,string|number>)=>string} t
     * @param {readonly import('../docs/ai-team-workspace').TeamDemoSample[]} samples
     * @returns {import('../docs/ai-team-workspace').TeamDemoDetail[]}
     */
    function create(t,samples){
        const sources=boundedSamples(samples);
        if(!sources.length)return [];
        const states=['completed','completed','running','paused','failed','uncertain','cancelled','imported'];
        const epoch=Math.floor(Date.now()/1000);
        const rationales=[t('aiTeam.demoPreview.rationale.item0'),t('aiTeam.demoPreview.rationale.item1'),t('aiTeam.demoPreview.rationale.item2')];
        return states.map((state,index)=>{
            const sample=sources[index%sources.length],identity='demo-team-run-'+index;
            const values={count:sample.entries.length};
            /** @type {Record<string,string>} */
            const summaries={
                completed:t('aiTeam.demoPreview.summary.completed',values),
                running:t('aiTeam.demoPreview.summary.running',values),
                paused:t('aiTeam.demoPreview.summary.paused',values),
                failed:t('aiTeam.demoPreview.summary.failed',values),
                uncertain:t('aiTeam.demoPreview.summary.uncertain',values),
                cancelled:t('aiTeam.demoPreview.summary.cancelled',values),
                imported:t('aiTeam.demoPreview.summary.imported',values)
            };
            const preset=index===2?'fast_translation':index===4?'review_existing':'full_localization';
            /** @type {import('../docs/ai-team-workspace').TeamSettings} */
            const settings={enabled:true,preset,roles:{translator:{enabled:preset!=='review_existing',provider:'demo',model:'demo-model',prompts:{dialogues:'',graphics:''}},proofreader:{enabled:preset!=='fast_translation',provider:'demo',model:'demo-model',prompts:{dialogues:'',graphics:''}},lore:{enabled:preset==='full_localization',provider:'demo',model:'demo-model',prompts:{dialogues:'',graphics:''}},coordinator:{enabled:preset==='full_localization',provider:'demo',model:'demo-model',prompts:{dialogues:'',graphics:''}}},max_rounds:2,max_calls:8,token_budget:60000};
            const enabled=Object.entries(settings.roles).filter(([,value])=>value.enabled).map(([role])=>role);
            const used=state==='running'||state==='failed'?1:state==='cancelled'?0:enabled.length;
            /** @type {import('../docs/ai-team-workspace').TeamDemoRun} */
            const run={id:identity,kind:'dialogues',state,revision:1,document_id:sample.document_id,entry_keys:sample.entries.map(entry=>entry.unit_id),calls_used:used,settings,tokens_used:used*1536,tokens_reserved:state==='running'||state==='uncertain'?8192:0,usage_known:state!=='uncertain',created_at:epoch-index*3600,updated_at:epoch-index*3600+120,roles:Object.fromEntries(enabled.map(role=>[role,{provider:t('aiTeam.demoPreview.provider'),model:'demo-model'}])),demo:true,item_count:sample.entries.length,display_name:t('aiTeam.demoPreview.sampleName',{file:sample.file_key,first:sample.entries[0].unit_id,last:sample.entries[sample.entries.length-1].unit_id}),summary:summaries[state],error_code:state==='failed'?'response_invalid':state==='uncertain'?'uncertain':null};
            /** @type {Record<string,import('../docs/ai-team-workspace').TeamDemoSourceLabel>} */
            const sourceLabels={};
            /** @type {import('../docs/ai-team-workspace').DialogueProposal[]} */
            const proposals=sample.entries.map((entry,item)=>{
                const id=identity+'-proposal-'+item;
                sourceLabels[id]=Object.freeze({file_key:sample.file_key,speaker:entry.speaker,unit_id:entry.unit_id});
                return {id,run_id:identity,kind:'dialogues',entry_id:entry.id,document_id:sample.document_id,unit_id:entry.unit_id,speaker:entry.speaker,source_text:entry.source_text,target_before:entry.target_text,proposed_text:entry.target_text,current_entry_revision:entry.revision,current_text:entry.target_text,rationale:rationales[item],diagnostics:[],state:state==='completed'?'accepted':state==='imported'?'superseded':state==='cancelled'?'rejected':'pending',revision:1,base_revision:entry.revision,role:'coordinator',stale:false,execution:state==='completed'?{decision:'accept',outcome:index===0?'applied':'unchanged',reason:null,role:'coordinator',operation_id:'demo-outcome-'+id,result_revision:entry.revision,results:[]}:null};
            });
            const attempts=enabled.slice(0,used).map((role,number)=>({id:identity+'-attempt-'+number,role,number:number+1,round:1,state:state==='failed'?'failed':state==='uncertain'&&number===enabled.length-1?'uncertain':'received',request:{system:t('aiTeam.demoPreview.request'),user:JSON.stringify(sample.entries.map(entry=>({entry_id:entry.id,unit_id:entry.unit_id,speaker:entry.speaker,source_text:entry.source_text,target_text:entry.target_text})),null,2)},response:t('aiTeam.demoPreview.response'),has_request:true,has_response:true,has_results:false,usage_tokens:1536,error_code:state==='failed'?'response_invalid':null}));
            return {success:true,run,entries:sample.entries.map(entry=>({...entry})),proposals:['running','paused','failed','uncertain'].includes(state)?[]:proposals,source_labels:Object.freeze(sourceLabels),attempts};
        });
    }
    const api=Object.freeze({create});
    if(typeof module!=='undefined'&&module.exports)module.exports=api;else Object.assign(root,{ScriptNekoAiTeamDemo:api});
})(/** @type {typeof globalThis & import('../docs/ai-team-workspace').TeamDemoRuntime} */(globalThis));
