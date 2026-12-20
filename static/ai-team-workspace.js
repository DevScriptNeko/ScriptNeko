/* Autonomous AI workflows. Existing file translation and queue clients keep ownership. */
/** @param {Window & typeof globalThis & import('../docs/ai-team-workspace').TeamRuntime} root */
(function(root) {
    'use strict';
    /** @type {import('../docs/ai-team-workspace').TeamRole[]} */
    const roles=/** @type {const} */(['translator','proofreader','lore','coordinator']);
    const presets=['fast_translation','review_existing','full_localization'];
    const errorCodes=['invalid','input','conflict','locked','forbidden','source_changed','provider_changed','timeout','network','rate_limit','unavailable','provider','uncertain','cancelled','budget','context_changed','response_invalid','response_too_large'];
    /** @param {unknown} value @returns {value is string} */
    const id=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    /** @param {unknown} value @returns {value is string} */
    const documentIdentity=value=>typeof value==='string'&&/^(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$/.test(value);
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is number} */
    const count=value=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').RoleSettings} */
    const roleSettings=value=>object(value)&&typeof value.enabled==='boolean'&&typeof value.provider==='string'&&typeof value.model==='string'&&object(value.prompts)&&typeof value.prompts.dialogues==='string'&&typeof value.prompts.graphics==='string';
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').TeamExecution|null} */
    const executionRecord=value=>value===null||object(value)&&['accept','revise','escalate'].includes(String(value.decision))&&['applied','unchanged','skipped'].includes(String(value.outcome))&&(value.reason===null||typeof value.reason==='string')&&typeof value.role==='string'&&(value.operation_id===null||id(value.operation_id))&&(value.result_revision===null||count(value.result_revision))&&Array.isArray(value.results)&&value.results.length<=10&&value.results.every(result=>object(result)&&typeof result.action==='string'&&['graphic','comment','tag','task','version'].includes(String(result.resource))&&(result.id===null||id(result.id)||count(result.id)&&result.id>0)&&(result.revision===null||count(result.revision)));
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').TeamSettings} */
    const settings=value=>object(value)&&typeof value.enabled==='boolean'&&typeof value.preset==='string'&&presets.includes(value.preset)&&object(value.roles)&&roles.every(role=>object(value.roles)&&roleSettings(value.roles[role]))&&count(value.max_rounds)&&value.max_rounds>=1&&value.max_rounds<=3&&count(value.max_calls)&&value.max_calls>=1&&value.max_calls<=20&&count(value.token_budget)&&value.token_budget<=1000000;
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').GraphicsWorkflowRun} */
    const workflowRun=value=>object(value)&&value.kind==='graphics'&&value.workflow==='graphics_localization'&&['detect_only','localize'].includes(String(value.mode))&&Array.isArray(value.graphic_ids)&&value.graphic_ids.length<=100&&value.graphic_ids.every(id)&&new Set(value.graphic_ids).size===value.graphic_ids.length&&root.ScriptNekoGraphicsAI?.settings(value.settings)===true;
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').AnyTeamRun} */
    const runRecord=value=>object(value)&&id(value.id)&&(value.kind==='dialogues'&&documentIdentity(value.document_id)||value.kind==='graphics'&&value.document_id===null)&&Array.isArray(value.entry_keys)&&value.entry_keys.length<=50&&value.entry_keys.every(key=>typeof key==='string'&&key.length<=500)&&(value.kind!=='graphics'||value.entry_keys.length===0)&&typeof value.state==='string'&&count(value.revision)&&count(value.calls_used)&&(workflowRun(value)||settings(value.settings))&&count(value.tokens_used)&&count(value.tokens_reserved)&&typeof value.usage_known==='boolean'&&typeof value.created_at==='number'&&typeof value.updated_at==='number';
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').GraphicsAnalysisSummary} */
    const analysis=value=>{const score=/** @param {unknown} value */value=>typeof value==='number'&&Number.isFinite(value)&&value>=0&&value<=1;const checks=['meaning_preserved','target_language','readability','layout_preserved','artwork_preserved','source_remaining'];return object(value)&&Object.keys(value).length===7&&(value.has_text===null||typeof value.has_text==='boolean')&&Array.isArray(value.languages)&&value.languages.length<=20&&value.languages.every(item=>object(item)&&typeof item.code==='string'&&/^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}$/.test(item.code)&&score(item.confidence))&&new Set(value.languages.map(item=>item.code)).size===value.languages.length&&score(value.confidence)&&score(value.scope_coverage)&&typeof value.truncated==='boolean'&&Array.isArray(value.uncertainties)&&value.uncertainties.length<=16&&value.uncertainties.every(item=>typeof item==='string'&&item.trim().length>0&&item.length<=240)&&(value.quality===null||object(value.quality)&&Object.keys(value.quality).length===6&&checks.every(key=>object(value.quality)&&(value.quality[key]===null||typeof value.quality[key]==='boolean')));};
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').GraphicsWorkflowItem} */
    const workflowItem=value=>object(value)&&id(value.graphic_id)&&count(value.position)&&value.position<100&&id(value.source_version_id)&&['detect','edit','quality','publish','done'].includes(String(value.stage))&&['pending','running','waiting','completed','skipped','failed'].includes(String(value.state))&&[value.analysis_cache_key,value.quality_cache_key].every(key=>key===null||typeof key==='string'&&/^[a-f0-9]{64}$/.test(key))&&(value.image_job_id===null||id(value.image_job_id))&&(value.error_code===null||typeof value.error_code==='string')&&count(value.revision)&&typeof value.name==='string'&&object(value.result)&&(value.result.detect===undefined||analysis(value.result.detect))&&(value.result.quality===undefined||analysis(value.result.quality))&&(value.result.detected_text===undefined||typeof value.result.detected_text==='string'&&value.result.detected_text.length<=20000)&&(value.result.localized_version_id===undefined||id(value.result.localized_version_id));
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const attemptSummary=value=>object(value)&&id(value.id)&&typeof value.role==='string'&&typeof value.state==='string'&&['has_request','has_response','has_results'].every(key=>typeof value[key]==='boolean')&&['request','response','results'].every(key=>!Object.hasOwn(value,key));
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').TeamProposal} */
    const proposalRecord=value=>object(value)&&id(value.id)&&count(value.revision)&&count(value.base_revision)&&typeof value.rationale==='string'&&Array.isArray(value.diagnostics)&&typeof value.state==='string'&&typeof value.role==='string'&&typeof value.stale==='boolean'&&executionRecord(value.execution)&&(value.kind==='dialogues'&&documentIdentity(value.document_id)&&count(value.entry_id)&&value.entry_id>0&&typeof value.unit_id==='string'&&(value.speaker===null||typeof value.speaker==='string')&&typeof value.source_text==='string'&&typeof value.target_before==='string'&&typeof value.proposed_text==='string'&&(value.current_entry_revision===null||count(value.current_entry_revision))&&(value.current_text===null||typeof value.current_text==='string')||value.kind==='graphics'&&id(value.graphic_id)&&typeof value.graphic_name==='string'&&object(value.evidence)&&Array.isArray(value.actions)&&value.actions.length<=10&&value.actions.every(action=>object(action)&&typeof action.name==='string'&&object(action.arguments)));
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').TeamConfiguration} */
    const configurationRecord=value=>object(value)&&value.success===true&&typeof value.project_id==='string'&&typeof value.revision==='string'&&/^[a-f0-9]{64}$/.test(value.revision)&&typeof value.can_configure==='boolean'&&typeof value.can_start==='boolean'&&settings(value.settings)&&Array.isArray(value.presets)&&value.presets.every(preset=>object(preset)&&typeof preset.id==='string'&&settings(preset.settings))&&Array.isArray(value.providers)&&value.providers.every(provider=>object(provider)&&typeof provider.id==='string'&&(provider.name===undefined||typeof provider.name==='string')&&(provider.model_editable===undefined||typeof provider.model_editable==='boolean')&&(provider.model_default===undefined||typeof provider.model_default==='string'));
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').TeamDetail} */
    const detailRecord=value=>{
        if(!object(value)||value.success!==true||!runRecord(value.run)||!Array.isArray(value.entries)||value.entries.length>50||!value.entries.every(entryRecord))return false;
        const run=value.run,entries=value.entries;
        const pipeline=workflowRun(run),workflow=value.graphics_workflow;
        return (!pipeline||object(workflow)&&['detect_only','localize'].includes(String(workflow.mode))&&typeof workflow.source_locale==='string'&&typeof workflow.target_locale==='string'&&Array.isArray(workflow.items)&&workflow.items.length<=100&&workflow.items.every(workflowItem)&&new Set(workflow.items.map(item=>item.graphic_id)).size===workflow.items.length)&&new Set(entries.map(entry=>entry.id)).size===entries.length&&(run.kind==='graphics'?entries.length===0:entries.length===run.entry_keys.length&&entries.every((entry,index)=>entry.unit_id===run.entry_keys[index]))&&Array.isArray(value.proposals)&&value.proposals.length<=50&&value.proposals.every(proposalRecord)&&Array.isArray(value.attempts)&&value.attempts.length<=(pipeline?300:20)&&value.attempts.every(attemptSummary);
    };
    /** @param {unknown} value @returns {value is import('../docs/ai-team-workspace').TeamEntry} */
    const entryRecord=value=>object(value)&&count(value.id)&&value.id>0&&count(value.revision)&&typeof value.unit_id==='string'&&value.unit_id.length<=500&&typeof value.source_text==='string'&&typeof value.target_text==='string'&&(value.speaker===null||typeof value.speaker==='string');
    /** @returns {never} */
    function invalid() {throw new Error('Invalid AI team response');}
    /** @param {unknown} error */
    function errorText(error) {return error instanceof Error?error.message:'';}

    /** A single durable command survives a lost response. Only a human retries it. */
    /** @param {{api:import('../docs/ai-team-workspace').TeamAPI,storage:import('../docs/ai-team-workspace').TeamPorts['storage'],key:string,scope:string}} ports @returns {import('../docs/ai-team-workspace').TeamCommandClient} */
    function createCommandClient({api,storage,key,scope}) {
        let working=false;
        /** @param {unknown} command @returns {command is import('../docs/ai-team-workspace').TeamCommand} */
        const allowed=command=>object(command)&&typeof command.path==='string'&&command.path.startsWith(scope+'/')&&/^\/(?:api\/v1\/projects\/)[a-f0-9]{32}\/ai-team\/(?:config|runs(?:\/[a-f0-9]{32}\/control)?|proposals\/[a-f0-9]{32}\/task)$/.test(command.path)&&typeof command.method==='string'&&['POST','PATCH'].includes(command.method)&&object(command.payload)&&id(command.payload.operation_id);
        function pending() {
            const raw=storage.getItem(key);if(raw===null)return null;
            if(raw.length>262144)throw new Error('Invalid AI team pending command');
            let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid AI team pending command');}
            if(!allowed(value))throw new Error('Invalid AI team pending command');
            return value;
        }
        /** @param {import('../docs/ai-team-workspace').TeamCommand} [command] */
        async function execute(command) {
            if(working)throw new Error('AI team command already in progress');
            const saved=pending();
            if(saved&&command)throw new Error('Resolve the pending AI team operation first');
            const value=saved||command;if(!allowed(value))throw new Error('Invalid AI team command');
            const encoded=JSON.stringify(value);if(encoded.length>262144)throw new Error('AI team command is too large');
            storage.setItem(key,encoded);working=true;
            try {
                const response=await api.request(value.path,{method:value.method,json:value.payload});
                if(!object(response)||response.success!==true)invalid();
                storage.removeItem(key);return response;
            }catch(error){
                if(object(error)&&error.uncertain===false)storage.removeItem(key);
                throw error;
            }finally{working=false;}
        }
        return Object.freeze({pending,busy:()=>working,run:execute});
    }

    /** @param {import('../docs/ai-team-workspace').TeamPorts} ports */
    function create({document,window:view,projectId,isAdmin,api,storage,storageKey,t,live}) {
        if(!id(projectId))throw new Error('Canonical project identity required');
        const scope='/api/v1/projects/'+projectId,base=scope+'/ai-team';
        /** @param {string} name */
        const element=name=>{const value=document.getElementById('ai-team-'+name);if(!value)throw new Error('Missing AI team control: '+name);return value;};
        const panel=element('workspace'),status=element('status'),entryBox=element('entries'),runsBox=element('runs'),proposalBox=element('proposals');
        /** @param {string} name */
        const input=name=>{const value=element(name);if(!(value instanceof view.HTMLInputElement))throw new Error('AI team input missing: '+name);return value;};
        /** @param {string} name */
        const select=name=>{const value=element(name);if(!(value instanceof view.HTMLSelectElement))throw new Error('AI team select missing: '+name);return value;};
        /** @param {string} name */
        const control=name=>{const value=element(name);if(!(value instanceof view.HTMLButtonElement))throw new Error('AI team button missing: '+name);return value;};
        /** @param {string} name */
        const fieldset=name=>{const value=element(name);if(!(value instanceof view.HTMLFieldSetElement))throw new Error('AI team fieldset missing: '+name);return value;};
        /** @param {string} key @param {Record<string,string|number>} [values] */
        const text=(key,values)=>t('aiTeam.'+key,values);
        /** @param {string} code */
        const failureText=code=>text('error.'+(errorCodes.includes(code)?code:'generic'));
        /** @param {import('../docs/ai-team-workspace').TeamDetail} value */
        const savedResponse=value=>{const last=value.attempts.at(-1);return !!last&&last.state==='received'&&last.has_response===true;};
        /** @type {Array<()=>void>} */const listeners=[];
        /** @param {EventTarget} target @param {string} name @param {EventListener} handler */
        const listen=(target,name,handler)=>{target.addEventListener(name,handler);listeners.push(()=>target.removeEventListener(name,handler));};
        const client=createCommandClient({api,storage,key:storageKey,scope:base});
        /** @type {import('../docs/ai-team-workspace').TeamConfiguration|null} */let config=null;
        /** @type {Array<{document_id:string,file_key:string}>} */let files=[];
        /** @type {import('../docs/ai-team-workspace').TeamEntry[]} */let entries=[];
        /** @type {import('../docs/ai-team-workspace').TeamGraphic[]} */let graphics=[];
        /** @type {import('../docs/ai-team-workspace').TeamKind} */let kind='dialogues';
        /** @type {import('../docs/ai-team-workspace').AnyTeamRun[]} */let runs=[];
        /** @type {import('../docs/ai-team-workspace').TeamDetail|null} */let detail=null;
        /** @type {import('../docs/ai-team-workspace').TeamDemoDetail[]} */let demoRecords=[];
        /** @type {import('../docs/ai-team-workspace').TeamDemoSample[]} */let demoSamples=[];
        /** @type {AbortController|null} */let demoReader=null;
        let demoMode=false,demoSelectedRun='',demoRealTotal=0,demoLoading=false,demoGeneration=0,demoFailed=false,demoFailureDetail='';
        const displayDetail=()=>demoMode?demoRecords.find(record=>record.run.id===demoSelectedRun)||null:detail;
        let selectedItemId='';
        /** @param {import('../docs/ai-team-workspace').TeamDetail} shown */
        const detailItemIds=shown=>shown.graphics_workflow?shown.graphics_workflow.items.map(item=>item.graphic_id):shown.run.kind==='dialogues'?shown.entries.map(entry=>String(entry.id)):shown.proposals.map(proposal=>proposal.id);
        /** @type {Map<string,{file:File,operation_id:string,upload_id?:string,status:'uploading'|'ready'|'failed'}>} */const staged=new Map();
        let staging=0;
        let selectedRun='',documentId='',offset=0,totalEntries=0;
        /** @type {string|null} */let snapshot=null;
        /** @type {Set<string|number>} */const selected=new Set();
        let runOffset=0,runTotal=0,opened=false,disposed=false,reading=false,generation=0,entryGeneration=0;
        /** @type {import('../docs/ai-team-workspace').TeamKind|undefined} */let historyKind;
        /** @type {AbortController|null} */let reader=null;
        /** @type {AbortController|null} */let entryReader=null;
        /** @type {ReturnType<typeof setTimeout>|null} */let timer=null;
        let messageKey='',messageDetail='';
        let configDirty=false,storageFailed=false,hintPending=false,liveReady=false;
        let configDisplayRevision='';
        /** @type {Map<string,Record<string,unknown>>} */const exchangeCache=new Map();
        /** @type {Map<string,AbortController>} */const exchangeReaders=new Map();
        let exchangeGeneration=0,exchangeRun='';
        /** @type {Map<string,Record<string,unknown>>} */const assetDetails=new Map();
        /** @type {Map<string,AbortController>} */const assetReaders=new Map();
        const active=()=>opened&&!disposed&&!document.hidden;
        /** @template {keyof HTMLElementTagNameMap} K @param {K} tag @param {string} [className] @param {string} [value] @returns {HTMLElementTagNameMap[K]} */
        function node(tag,className='',value='') {const result=document.createElement(tag);result.className=className;result.textContent=value;return result;}
        /** @param {string} value @param {string} action @param {string} [identity] */
        function button(value,action,identity) {const result=node('button','btn btn-secondary',value);result.type='button';result.dataset.teamAction=action;if(identity)result.dataset.teamId=identity;return result;}
        /** @param {string} key @param {string} [extra] */
        function message(key,extra='') {messageKey=key;messageDetail=extra;status.textContent=key?text(key):'';if(key==='taskCreated'&&/^[1-9]\d*$/.test(extra)){const link=node('a','','#'+extra);link.href='#tab=tasks&task='+extra;status.append(' ',link);}else if(extra)status.append(' '+extra);}
        function pending() {try{return client.pending();}catch(error){storageFailed=true;message('storageError',errorText(error));return null;}}
        function controls() {
            const liveBlocked=client.busy()||!!pending()||storageFailed||staging>0,blocked=liveBlocked||demoMode;
            control('demo-toggle').hidden=!isAdmin||historyKind!==undefined;
            control('demo-toggle').disabled=liveBlocked||reading||demoLoading;
            control('demo-toggle').setAttribute('aria-pressed',String(demoMode));
            control('demo-toggle').textContent=text(demoMode?'demoPreview.hide':'demoPreview.show');
            element('demo-preview').hidden=!demoMode;
            element('demo-preview').setAttribute('aria-busy',String(demoLoading));
            element('demo-error').hidden=!demoMode||!demoFailed;
            element('demo-error').title=demoFailureDetail;
            control('demo-retry').disabled=liveBlocked||reading||demoLoading||!demoMode;
            control('demo-return').disabled=liveBlocked;
            fieldset('config-fields').disabled=!config?.can_configure||blocked;
            control('config-save').disabled=!config?.can_configure||blocked||!configDirty;
            select('document').disabled=reading||blocked;
            select('kind').disabled=reading||blocked;
            element('document-field').hidden=kind==='graphics';element('graphics-hint').hidden=kind!=='graphics';
            element('scope-title').textContent=text(kind==='graphics'?'kind.graphics':'scope');element('scope-hint').hidden=kind==='graphics';
            const graphicOption=select('kind').querySelector('[value="graphics"]');if(graphicOption instanceof view.HTMLOptionElement)graphicOption.disabled=config?.graphics_available!==true;
            input('confirm-cost').disabled=!isAdmin||blocked;
            control('start').disabled=!config?.can_start||!config.settings.enabled||configDirty||selected.size===0||!input('confirm-cost').checked||blocked||[...selected].some(value=>typeof value==='string'&&staged.has(value)&&staged.get(value)?.status!=='ready');
            control('retry').disabled=client.busy()||storageFailed||demoMode;
            element('pending').hidden=!pending();element('read-only').hidden=isAdmin;
            input('select-page').disabled=demoMode||blocked;
            for(const check of entryBox.querySelectorAll('input'))if(check instanceof view.HTMLInputElement)check.disabled=blocked;
            control('entry-prev').disabled=offset===0||reading||demoMode;
            control('entry-next').disabled=offset+(kind==='graphics'?graphics.length:entries.length)>=totalEntries||reading||demoMode;
            control('run-prev').disabled=runOffset===0||reading||demoMode;control('run-next').disabled=runOffset+runs.length>=runTotal||reading||demoMode;
            const shown=displayDetail(),identities=shown?detailItemIds(shown):[],position=identities.indexOf(selectedItemId);
            if(!shown)element('review').hidden=true;
            control('proposal-prev').disabled=position<=0;control('proposal-next').disabled=position<0||position>=identities.length-1;
            element('selection-count').textContent=text('selected',{count:selected.size});
            for(const control of proposalBox.closest('.sn-ai-team-results')?.querySelectorAll('button[data-team-action]')||[])if(control instanceof view.HTMLButtonElement)control.disabled=blocked||control.dataset.unavailable==='true';
        }
        /** @param {HTMLInputElement} field @param {string[]} [ids] */
        function suggestModels(field,ids){
            if(field.list){field.list.remove();field.removeAttribute('list');}
            if(!Array.isArray(ids)||!ids.length)return;
            const list=document.createElement('datalist');
            list.id='ai-team-model-'+field.dataset.roleModel+'-suggestions';
            for(const id of new Set(ids)){
                if(typeof id!=='string'||!id.trim()||id.length>200)continue;
                const option=document.createElement('option');option.value=id;list.append(option);
            }
            if(list.childElementCount){field.after(list);field.setAttribute('list',list.id);}
        }
        /** @param {import('../docs/ai-team-workspace').TeamSettings} value */
        function renderRoles(value) {
            if(!config)return;
            const box=element('roles'),expanded=new Set(Array.from(box.querySelectorAll('.sn-ai-team-role[open]'),details=>details.getAttribute('data-team-role'))),promptsExpanded=new Set(Array.from(box.querySelectorAll('.sn-ai-team-role-prompts[open]'),details=>details.closest('[data-team-role]')?.getAttribute('data-team-role')));box.replaceChildren();
            for(const role of roles) {
                const section=node('details','sn-ai-team-role');section.dataset.teamRole=role;section.open=expanded.has(role);
                const summary=node('summary'),toggle=document.createElement('input');toggle.type='checkbox';toggle.checked=value.roles[role].enabled;toggle.dataset.roleEnabled=role;toggle.setAttribute('aria-label',text('role.'+role));
                const copy=node('span','sn-ai-team-role-copy');copy.append(node('strong','',text('role.'+role)),node('small','sn-ai-team-role-description',roleSummary(role,value.roles[role])));summary.append(toggle,ScriptNekoAiRoleAvatar.create(document,role),copy);section.append(summary);
                const fields=node('div','sn-ai-team-role-fields');
                if(role==='coordinator')fields.append(node('p','sn-ai-team-coordinator-hint',text('coordinatorHint')));
                const providerLabel=node('label','sn-settings-field'),provider=document.createElement('select');provider.dataset.roleProvider=role;
                provider.append(new view.Option(text('projectProvider'),''));
                for(const descriptor of config.providers)provider.append(new view.Option(descriptor.name||descriptor.id,descriptor.id));
                if(value.roles[role].provider&&!config.providers.some(item=>item.id===value.roles[role].provider)){const missing=new view.Option(text('unavailableProvider',{provider:value.roles[role].provider}),value.roles[role].provider);missing.disabled=true;provider.append(missing);}
                provider.value=value.roles[role].provider;providerLabel.append(node('span','',text('provider')),provider);
                const modelLabel=node('label','sn-settings-field'),model=document.createElement('input');model.type='text';model.maxLength=200;model.value=value.roles[role].model;model.placeholder=text('providerModel');model.dataset.roleModel=role;modelLabel.append(node('span','',text('model')),model);
                const descriptor=config.providers.find(item=>item.id===provider.value);if(descriptor){model.placeholder=descriptor.model_default||text('providerModel');model.disabled=descriptor.model_editable===false;}
                if(!model.disabled)suggestModels(model,descriptor?.model_suggestions);
                fields.append(providerLabel,modelLabel);
                const prompts=node('details','sn-ai-team-role-prompts');prompts.open=promptsExpanded.has(role);prompts.append(node('summary','',text('roleInstructions')));
                for(const promptKind of ['dialogues','graphics']){const field=node('label','sn-settings-field'),instruction=node('textarea');instruction.rows=4;instruction.maxLength=16000;instruction.value=value.roles[role].prompts[/** @type {import('../docs/ai-team-workspace').TeamKind} */(promptKind)];instruction.dataset.rolePrompt=role;instruction.dataset.promptKind=promptKind;field.append(node('span','',text('kind.'+promptKind)),instruction);prompts.append(field);}
                prompts.append(node('p','v3-field-help',text('promptContractHint')));fields.append(prompts);section.append(fields);box.append(section);
            }
        }
        /** @param {import('../docs/ai-team-workspace').TeamRole} role @param {import('../docs/ai-team-workspace').RoleSettings} value */
        function roleSummary(role,value){const descriptor=config?.providers.find(item=>item.id===value.provider);return text('roleModelSummary',{provider:descriptor?.name||value.provider||text('projectProvider'),model:value.model||descriptor?.model_default||text('providerModel')});}
        function updateRoleSummaries(){for(const role of roles){const summary=element('roles').querySelector('[data-team-role="'+role+'"] .sn-ai-team-role-description'),provider=element('roles').querySelector('[data-role-provider="'+role+'"]'),model=element('roles').querySelector('[data-role-model="'+role+'"]');if(summary&&provider instanceof view.HTMLSelectElement&&model instanceof view.HTMLInputElement)summary.textContent=roleSummary(role,{enabled:true,provider:provider.value,model:model.value,prompts:{dialogues:'',graphics:''}});}}
        /** @param {import('../docs/ai-team-workspace').TeamSettings} [value] */
        function renderConfig(value) {
            if(!value)value=config?.settings;if(!value)return;
            configDisplayRevision=config?.revision||'';
            input('enabled').checked=value.enabled;select('preset').value=value.preset;
            input('rounds').value=String(value.max_rounds);input('calls').value=String(value.max_calls);input('tokens').value=String(value.token_budget);
            renderRoles(value);controls();
            document.dispatchEvent(new view.CustomEvent('ai-team:configuration-rendered'));
        }
        function configValue() {
            const values={enabled:input('enabled').checked,preset:select('preset').value,roles:/** @type {Record<import('../docs/ai-team-workspace').TeamRole,import('../docs/ai-team-workspace').RoleSettings>} */({}),max_rounds:Number(input('rounds').value),max_calls:Number(input('calls').value),token_budget:Number(input('tokens').value)};
            for(const role of roles){const enabled=element('roles').querySelector('[data-role-enabled="'+role+'"]'),provider=element('roles').querySelector('[data-role-provider="'+role+'"]'),model=element('roles').querySelector('[data-role-model="'+role+'"]');if(!(enabled instanceof view.HTMLInputElement)||!(provider instanceof view.HTMLSelectElement)||!(model instanceof view.HTMLInputElement))invalid();const prompts=/** @type {Record<import('../docs/ai-team-workspace').TeamKind,string>} */({});for(const promptKind of ['dialogues','graphics']){const instruction=element('roles').querySelector('[data-role-prompt="'+role+'"][data-prompt-kind="'+promptKind+'"]');if(!(instruction instanceof view.HTMLTextAreaElement))invalid();prompts[/** @type {import('../docs/ai-team-workspace').TeamKind} */(promptKind)]=instruction.value;}values.roles[role]={enabled:enabled.checked,provider:provider.value,model:model.value.trim(),prompts};}
            if(!settings(values))invalid();return values;
        }
        function renderDocuments() {
            const choice=select('document');choice.replaceChildren(new view.Option(text('chooseFile'),''));
            for(const file of files)choice.append(new view.Option(file.file_key,file.document_id));
            if(documentId&&!files.some(file=>file.document_id===documentId)){documentId='';entries=[];selected.clear();offset=0;snapshot=null;}
            choice.value=documentId;
        }
        function renderEntries() {
            entryBox.replaceChildren();
            if(kind==='graphics'){
                for(const graphic of graphics){const item=node('div','sn-ai-team-graphic-selection'),row=node('label','sn-ai-team-entry'),check=node('input');check.type='checkbox';check.dataset.teamGraphic=graphic.id;check.checked=selected.has(graphic.id);const copy=node('span','sn-ai-team-entry-copy');copy.append(node('strong','',graphic.name),node('span','',graphic.source_text));row.append(check,copy);item.append(row);
                    if(isAdmin){const label=node('label','sn-settings-field'),upload=node('input');upload.type='file';upload.accept='.png,.jpg,.jpeg';upload.dataset.teamGraphicFile=graphic.id;upload.disabled=staging>0||client.busy()||!!pending();label.append(node('span','',text('preparedVersion')),upload);item.append(label);const saved=staged.get(graphic.id);if(saved){item.append(node('small','v3-field-help',saved.file.name+' · '+text('uploadState.'+saved.status)));if(saved.status==='failed'){const retry=node('button','btn btn-secondary',text('retryPreparedVersion'));retry.type='button';retry.dataset.teamUploadRetry=graphic.id;item.append(retry);}if(saved.upload_id){const preview=node('img','sn-ai-team-prepared-preview');preview.alt=saved.file.name;preview.src=scope+'/graphics/uploads/'+saved.upload_id+'/preview';item.append(preview);}}}
                    entryBox.append(item);}
                if(!graphics.length)entryBox.append(node('p','sn-ai-team-empty',text('noGraphics')));
                input('select-page').checked=graphics.length>0&&graphics.every(graphic=>selected.has(graphic.id));input('select-page').indeterminate=graphics.some(graphic=>selected.has(graphic.id))&&!input('select-page').checked;
                element('entry-page').textContent=totalEntries?text('range',{first:offset+1,last:offset+graphics.length,total:totalEntries}):'';controls();return;
            }
            for(const entry of entries) {
                const row=node('label','sn-ai-team-entry'),check=document.createElement('input');check.type='checkbox';check.dataset.teamEntry=String(entry.id);check.checked=selected.has(entry.id);
                const copy=node('span','sn-ai-team-entry-copy');copy.append(node('strong','',entry.speaker||text('narrator')),node('span','',entry.source_text));row.append(check,copy);entryBox.append(row);
            }
            if(!entries.length)entryBox.append(node('p','sn-ai-team-empty',text(documentId?'noEntries':'chooseFile')));
            input('select-page').checked=entries.length>0&&entries.every(entry=>selected.has(entry.id));input('select-page').indeterminate=entries.some(entry=>selected.has(entry.id))&&!input('select-page').checked;
            element('entry-page').textContent=totalEntries?text('range',{first:offset+1,last:offset+entries.length,total:totalEntries}):'';controls();
        }
        /** @param {string} state */
        function stateLabel(state) {return text('state.'+state);}
        /** @param {boolean} enabled */
        async function demo(enabled){
            if(enabled&&(!isAdmin||client.busy()||pending()||storageFailed||staging>0||!root.ScriptNekoAiTeamDemo))return;
            const current=++demoGeneration;demoReader?.abort();demoReader=null;demoLoading=false;demoFailed=false;demoFailureDetail='';
            demoMode=enabled;input('confirm-cost').checked=false;
            demoSelectedRun='';demoRecords=[];demoSamples=[];selectedItemId='';
            if(enabled){demoRealTotal=runTotal;demoLoading=true;demoReader=new AbortController();if(!messageKey||messageKey.startsWith('demoPreview.sample'))message('demoPreview.sampleLoading');}
            else if(messageKey.startsWith('demoPreview.sample'))message('');
            renderRuns();renderDetail();controls();schedule();
            if(!enabled||!demoReader)return;
            const signal=demoReader.signal;
            try{
                // Read a small snapshot through the same authorized query as the editor.
                // The preview never sends these identities to a mutation or model endpoint.
                const candidates=[...files.filter(file=>file.document_id===documentId),...files.filter(file=>file.document_id!==documentId)].slice(0,3);
                const samples=await Promise.all(candidates.map(async file=>{
                    const value=await api.request(scope+'/documents/'+file.document_id+'/entries?'+new URLSearchParams({limit:'12',offset:'0'}),{signal});
                    if(!object(value)||value.success!==true||!Array.isArray(value.dialogues)||value.dialogues.length>12||!count(value.total)||value.offset!==0||typeof value.snapshot!=='string'||!/^[a-f0-9]{64}$/.test(value.snapshot)
                        ||!value.dialogues.every(entry=>entryRecord(entry)&&typeof entry.unit_id==='string'&&entry.unit_id.length<=500&&entry.source_text.length<=32000&&entry.target_text.length<=32000&&(entry.speaker===null||entry.speaker.length<=500)))invalid();
                    const visible=value.dialogues.filter(entry=>entry.source_text.trim());
                    const translated=visible.filter(entry=>entry.target_text.trim());
                    const chosen=[...translated,...visible.filter(entry=>!entry.target_text.trim())].slice(0,3);
                    return {document_id:file.document_id,file_key:file.file_key,entries:chosen};
                }));
                if(!active()||!demoMode||signal.aborted||current!==demoGeneration)return;
                demoSamples=samples.filter(sample=>sample.entries.length);
                demoRecords=root.ScriptNekoAiTeamDemo.create(t,demoSamples);demoSelectedRun=demoRecords[0]?.run.id||'';
                if(!messageKey||messageKey.startsWith('demoPreview.sample'))message(demoRecords.length?'':'demoPreview.sampleEmpty');
            }catch(error){
                if(active()&&demoMode&&!signal.aborted&&current===demoGeneration){demoSamples=[];demoRecords=[];demoFailed=true;demoFailureDetail=errorText(error);if(messageKey==='demoPreview.sampleLoading')message('');}
            }finally{
                if(current===demoGeneration){demoLoading=false;demoReader=null;renderRuns();renderDetail();controls();schedule();}
            }
        }
        function renderRuns() {
            runsBox.replaceChildren();
            element('demo').hidden=!demoMode&&!runs.some(run=>run.demo===true);
            const displayed=demoMode?demoRecords.map(record=>record.run):runs;
            const table=node('table','sn-ai-team-run-table'),head=node('thead'),heading=node('tr');
            for(const key of ['runRange','runDate','runStatus','runDescription','runPreview']){const cell=node('th','',text(key));cell.scope='col';heading.append(cell);}head.append(heading);table.append(head);const body=node('tbody');
            for(const run of displayed) {
                const row=node('tr');row.dataset.teamRunRow=run.id;row.dataset.selected=String((demoMode?demoSelectedRun:selectedRun)===run.id);row.dataset.state=run.state;
                const control=node('button','sn-ai-team-run');control.type='button';if(demoMode)control.dataset.teamDemoRun=run.id;else control.dataset.teamRun=run.id;control.setAttribute('aria-pressed',row.dataset.selected);
                const keys=run.entry_keys,range=keys.length?' · '+keys[0]+(keys.length>1?'–'+keys[keys.length-1]:''):'';
                const title=demoMode&&'display_name' in run?String(run.display_name):run.kind==='graphics'?text('graphicRun',{count:run.item_count||0}):(files.find(file=>file.document_id===run.document_id)?.file_key||text('passage'))+range;
                control.append(node('strong','',title));control.title=title;const name=node('td','sn-ai-team-run-name');name.append(control);row.append(name);
                const date=node('td','sn-ai-team-run-date'),time=node('time','',new Date(run.created_at*1000).toLocaleString(document.documentElement.lang||'en',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}));time.dateTime=new Date(run.created_at*1000).toISOString();date.append(time);row.append(date);
                const state=node('td');state.append(node('span','sn-ai-team-state',stateLabel(run.state)));row.append(state);
                const description=demoMode&&'summary' in run?String(run.summary):text('runSummary.'+run.state,{count:run.tokens_used,used:run.calls_used,max:run.settings.max_calls});const summary=node('td','sn-ai-team-run-description',description);summary.title=description;row.append(summary);
                const preview=node('td','sn-ai-team-run-preview');if(run.demo===true)preview.append(node('small','sn-ai-team-state',text('demoRun')));row.append(preview);body.append(row);
            }
            table.append(body);if(displayed.length)runsBox.append(table);
            if(!displayed.length&&!demoFailed)runsBox.append(node('p','sn-ai-team-empty',historyKind==='graphics'?t('graphicsAI.noRuns'):text(demoMode?(demoLoading?'demoPreview.sampleLoading':'demoPreview.sampleEmpty'):'noRuns')));
            element('runs-count').textContent=String(demoMode?demoRecords.length:runTotal);element('run-page').textContent=demoMode?text('demoPreview.count',{count:demoRecords.length}):runTotal?text('range',{first:runOffset+1,last:runOffset+runs.length,total:runTotal}):'';controls();
        }
        function renderProposals() {
            proposalBox.replaceChildren();const shown=displayDetail();if(!shown)return;
            const identities=detailItemIds(shown);if(!identities.includes(selectedItemId))selectedItemId=identities[0]||'';
            const entry=shown.run.kind==='dialogues'?shown.entries.find(item=>String(item.id)===selectedItemId):null;
            const selected=entry?shown.proposals.find(proposal=>proposal.kind==='dialogues'&&proposal.entry_id===entry.id):shown.proposals.find(proposal=>proposal.id===selectedItemId);
            const position=identities.indexOf(selectedItemId);element('proposal-page').textContent=position>=0?String(position+1)+' / '+identities.length:'';element('proposal-pager').hidden=position<0;
            renderRunScope(shown);
            if(shown.graphics_workflow){const item=shown.graphics_workflow.items.find(item=>item.graphic_id===selectedItemId);if(item)renderWorkflowItem(item);controls();return;}
            if(entry&&!selected){renderEntryWithoutResult(entry);controls();return;}
            if(selected){const proposal=selected;
                if(proposal.kind==='graphics'){renderGraphicProposal(proposal);controls();return;}
                const card=node('article','sn-ai-team-proposal');card.dataset.teamProposal=proposal.id;
                const sourceLabel=demoMode&&'source_labels' in shown?/** @type {import('../docs/ai-team-workspace').TeamDemoDetail} */(shown).source_labels[proposal.id]:null;
                const header=node('header'),label=node('strong','',text('demoPreview.dialogueLabel',{key:sourceLabel?.unit_id||proposal.unit_id,speaker:sourceLabel?.speaker||proposal.speaker||text('narrator')})),badge=node('span','sn-ai-team-state',stateLabel(proposal.state));header.append(label,badge);card.append(header);
                const columns=node('div','sn-ai-team-proposal-columns');
                for(const [key,value]of [['source',proposal.source_text],['before',proposal.target_before],['result',proposal.proposed_text]]){const column=node('section',key==='result'?'sn-ai-team-proposal-output':'');const input=node('textarea');input.rows=3;input.readOnly=true;input.value=value;input.setAttribute('aria-label',text(key));if(key==='result')input.dataset.proposalTarget=proposal.id;column.append(node('h4','',text(key)),input);columns.append(column);}card.append(columns);
                if(proposal.rationale){const rationale=node('section','sn-ai-team-rationale');rationale.append(node('h4','',text('rationale')),node('p','',proposal.rationale));card.append(rationale);}
                renderExecution(card,proposal);
                if(proposal.diagnostics.length){const issues=node('ul','sn-ai-team-issues');for(const issue of proposal.diagnostics)issues.append(node('li','',typeof issue==='string'?issue:object(issue)&&typeof issue.message==='string'?issue.message:JSON.stringify(issue)));card.append(issues);}
                if(proposal.stale&&proposal.state==='pending')card.append(node('p','sn-ai-team-stale',text('stale')));
                const actions=node('footer','sn-ai-team-actions'),task=button(text('createTask'),'task',proposal.id);
                task.dataset.unavailable=String(!!proposal.task_id);
                if(!demoMode)actions.append(task);else actions.append(node('small','sn-ai-team-demo-read-only',text('demoPreview.readOnly')));card.append(actions);proposalBox.append(card);
            }
            if(!shown.proposals.length)proposalBox.append(node('p','sn-ai-team-empty',text('noProposals')));controls();
        }
        /** @param {import('../docs/ai-team-workspace').TeamDetail} shown */
        function renderRunScope(shown){
            const section=element('run-scope'),items=element('run-scope-items'),top=items.scrollTop,left=items.scrollLeft;
            if(shown.graphics_workflow){section.hidden=false;items.replaceChildren();element('run-scope-title').textContent=t('graphicsAI.runAssets',{count:shown.graphics_workflow.items.length});
                const hint=section.querySelector('header p');if(hint){hint.removeAttribute('data-i18n');hint.textContent=shown.graphics_workflow.source_locale+' → '+shown.graphics_workflow.target_locale;}
                const table=node('table','sn-graphics-ai-item-table'),head=node('thead'),heading=node('tr');for(const key of ['asset','detectedLanguage','detectedConfidence','stage','itemStatus','result']){const th=node('th','',t('graphicsAI.'+key));th.scope='col';heading.append(th);}head.append(heading);table.append(head);const body=node('tbody');
                for(const item of shown.graphics_workflow.items){const row=node('tr');row.dataset.teamScopeEntry=item.graphic_id;row.dataset.selected=String(selectedItemId===item.graphic_id);const name=node('td'),image=node('img');image.loading='lazy';image.alt='';image.width=40;image.height=30;image.src=scope+'/graphics/'+item.graphic_id+'/versions/'+item.source_version_id+'/preview';const choose=node('button','sn-ai-team-scope-select',item.name);choose.type='button';choose.dataset.teamScopeSelect=item.graphic_id;name.append(image,choose);row.append(name);
                    row.append(node('td','',item.result.detect?.languages.map(language=>language.code).join(', ')||'—'),node('td','',item.result.detect?Math.round(item.result.detect.confidence*100)+'%':'—'),node('td','',t('graphicsAI.stage.'+item.stage)),node('td','',t('graphicsAI.itemState.'+item.state)),node('td','',workflowReason(item)));body.append(row);
                }table.append(body);items.append(table);items.scrollTop=top;items.scrollLeft=left;return;
            }
            section.hidden=shown.run.kind!=='dialogues';items.replaceChildren();if(section.hidden)return;
            const hint=section.querySelector('header p');if(hint){hint.setAttribute('data-i18n','aiTeam.frozenScope');hint.textContent=text('frozenScope');}
            element('run-scope-title').textContent=text('fullScope',{count:shown.entries.length});
            const table=node('table','sn-ai-team-scope-table'),head=node('thead'),heading=node('tr');
            for(const key of ['dialogueKey','speaker','source','before','result','runStatus']){const cell=node('th','',text(key));cell.scope='col';heading.append(cell);}head.append(heading);table.append(head);
            const body=node('tbody');
            for(const entry of shown.entries){
                const proposal=shown.proposals.find(item=>item.kind==='dialogues'&&item.entry_id===entry.id),row=node('tr');
                row.dataset.teamScopeEntry=String(entry.id);row.dataset.selected=String(selectedItemId===String(entry.id));
                const identity=node('td'),choose=node('button','sn-ai-team-scope-select',entry.unit_id);choose.type='button';choose.dataset.teamScopeSelect=String(entry.id);choose.setAttribute('aria-pressed',row.dataset.selected);choose.setAttribute('aria-label',text('openDialogueDetails',{key:entry.unit_id}));identity.dataset.label=text('dialogueKey');identity.append(choose);row.append(identity);
                for(const [key,value]of [['speaker',entry.speaker||text('narrator')],['source',entry.source_text],['before',entry.target_text],['result',proposal?.kind==='dialogues'?proposal.proposed_text:'—']]){
                    const cell=node('td');cell.dataset.label=text(key);cell.append(node('span','sn-ai-team-scope-text',value));row.append(cell);
                }
                const state=node('td');state.dataset.label=text('runStatus');state.append(node('span','sn-ai-team-state',proposal?stateLabel(proposal.state):text('noResult')));row.append(state);body.append(row);
            }
            table.append(body);if(shown.entries.length)items.append(table);else items.append(node('p','sn-ai-team-empty',text('noEntries')));
            items.scrollTop=top;items.scrollLeft=left;
        }
        /** @param {import('../docs/ai-team-workspace').GraphicsWorkflowItem} item */
        function workflowReason(item){const reason=item.result.reason;const known=['existing_localization','no_selected_language_text','uncertain_or_other_language','detected_ready','detected_text_marked','quality_not_confirmed','localized_and_verified','cancelled'];return typeof reason==='string'?known.includes(reason)?t('graphicsAI.reason.'+reason):reason:item.error_code?failureText(item.error_code):'—';}
        /** @param {import('../docs/ai-team-workspace').GraphicsWorkflowItem} item */
        function renderWorkflowItem(item){const card=node('article','sn-graphics-ai-item-detail'),header=node('header'),open=node('a','btn-editor',t('graphicsAI.openAsset'));open.href='#tab=graphics&graphic='+item.graphic_id;header.append(node('h4','',item.name),node('span','sn-ai-team-state',t('graphicsAI.itemState.'+item.state)),open);card.append(header);
            const pictures=node('div','sn-graphics-ai-item-images');const output=item.result.localized_version_id;
            for(const [label,path]of [[t('graphicsAI.original'),scope+'/graphics/'+item.graphic_id+'/versions/'+item.source_version_id+'/preview'],...(output?[[t('graphicsAI.result'),scope+'/graphics/'+item.graphic_id+'/versions/'+output+'/preview']]:[])]){const figure=node('figure'),image=node('img');image.alt=label;image.loading='lazy';image.src=path;figure.append(image,node('figcaption','',label));pictures.append(figure);}card.append(pictures);
            const source=node('textarea');source.rows=3;source.readOnly=true;source.value=typeof item.result.detected_text==='string'?item.result.detected_text:'';source.setAttribute('aria-label',t('graphicsAI.detectedText'));card.append(node('h4','',t('graphicsAI.detectedText')),source,node('p','sn-graphics-ai-item-outcome',workflowReason(item)));
            if(item.image_job_id)card.append(node('p','',t('graphicsAI.imageJob')+' · '+item.image_job_id));if(output)card.append(node('p','',t('graphicsAI.appliedVersion')+' · '+output));
            const issues=[...(item.result.detect?.uncertainties||[]),...(item.result.quality?.uncertainties||[])];if(issues.length){const list=node('ul','sn-ai-team-issues');for(const issue of issues)list.append(node('li','',issue));card.append(list);}
            if(item.result.quality){const qa=node('details','sn-ai-team-technical');qa.append(node('summary','',t('graphicsAI.quality')),node('pre','',JSON.stringify(item.result.quality,null,2)));card.append(qa);}const extra=node('div','sn-graphics-ai-asset-analysis');card.append(extra);proposalBox.append(card);void readWorkflowAsset(item,extra);
        }
        /** @param {HTMLElement} target @param {Record<string,unknown>} value */
        function renderWorkflowAsset(target,value){target.replaceChildren();const source=target.closest('article')?.querySelector('textarea');if(source instanceof view.HTMLTextAreaElement&&object(value.item)&&object(value.item.result)&&typeof value.item.result.detected_text==='string')source.value=value.item.result.detected_text;if(!object(value.analyses))return;for(const key of ['detect','quality']){const entry=value.analyses[key];if(!object(entry)||!object(entry.result))continue;const disclosure=node('details','sn-ai-team-technical');disclosure.append(node('summary','',t(key==='detect'?'graphicsAI.detector':'graphicsAI.quality')),node('pre','',JSON.stringify(entry.result,null,2)));target.append(disclosure);
            const reference=entry.image_reference;if(key==='quality'&&object(reference)){if(reference.kind==='external_missing')target.append(node('p','sn-ai-team-stale',t('graphicsAI.externalOutput')));else if(reference.kind==='image_job'&&id(reference.id)){const image=node('img');image.alt=t('graphicsAI.candidate');image.loading='lazy';image.addEventListener('error',()=>{image.remove();target.append(node('p','sn-ai-team-stale',t('graphicsAI.outputUnavailable')));},{once:true});image.src=scope+'/graphics/image-edits/'+reference.id+'/preview';target.append(image);}}
        }}
        /** @param {import('../docs/ai-team-workspace').GraphicsWorkflowItem} item @param {HTMLElement} target */
        async function readWorkflowAsset(item,target){const shown=displayDetail();if(!shown||!active()||demoMode)return;const runId=shown.run.id,key=runId+':'+item.graphic_id+':'+item.revision,cached=assetDetails.get(key);if(cached){renderWorkflowAsset(target,cached);return;}for(const [other,controller]of assetReaders)if(other!==key){controller.abort();assetReaders.delete(other);}if(assetReaders.has(key))return;const controller=new view.AbortController(),ticket=exchangeGeneration;assetReaders.set(key,controller);
            try{const value=await api.request(base+'/runs/'+runId+'/graphics/'+item.graphic_id,{signal:controller.signal});if(!active()||controller.signal.aborted||ticket!==exchangeGeneration||selectedRun!==runId)return;
                if(!object(value)||value.success!==true||value.run_id!==runId||!workflowItem(value.item)||value.item.graphic_id!==item.graphic_id||value.item.source_version_id!==item.source_version_id||!object(value.analyses)||new view.TextEncoder().encode(JSON.stringify(value)).length>2097152)invalid();
                if(assetDetails.size>=100){const first=assetDetails.keys().next().value;if(first)assetDetails.delete(first);}assetDetails.set(key,value);if(selectedItemId===item.graphic_id){const current=proposalBox.querySelector('.sn-graphics-ai-asset-analysis');if(current instanceof view.HTMLElement)renderWorkflowAsset(current,value);}
            }catch(error){if(active()&&ticket===exchangeGeneration&&!controller.signal.aborted&&target.isConnected)target.textContent=failureText('generic');}finally{if(assetReaders.get(key)===controller)assetReaders.delete(key);}
        }
        /** @param {import('../docs/ai-team-workspace').TeamEntry} entry */
        function renderEntryWithoutResult(entry){
            const card=node('article','sn-ai-team-proposal');card.dataset.teamScopeDetail=String(entry.id);
            const header=node('header');header.append(node('strong','',text('demoPreview.dialogueLabel',{key:entry.unit_id,speaker:entry.speaker||text('narrator')})),node('span','sn-ai-team-state',text('noResult')));card.append(header);
            const columns=node('div','sn-ai-team-proposal-columns');
            for(const [key,value]of [['source',entry.source_text],['before',entry.target_text],['result','']]){
                const column=node('section',key==='result'?'sn-ai-team-proposal-output':''),field=node('textarea');field.rows=3;field.readOnly=true;field.value=value;field.setAttribute('aria-label',text(key));if(key==='result')field.placeholder=text('noResult');column.append(node('h4','',text(key)),field);columns.append(column);
            }
            card.append(columns,node('p','sn-ai-team-empty',text('resultUnavailable')));proposalBox.append(card);
        }
        /** @param {HTMLElement} card @param {import('../docs/ai-team-workspace').TeamProposal} proposal */
        function renderExecution(card,proposal){
            if(!proposal.execution)return;
            const section=node('section','sn-ai-team-execution');section.dataset.teamExecution=proposal.execution.outcome;section.append(node('h4','',text('executionHeading')),node('p','',text('execution.'+proposal.execution.outcome)),node('small','',text('executionDecision',{role:text('role.'+proposal.execution.role),decision:text('decision.'+proposal.execution.decision)})));
            if(proposal.execution.reason)section.append(node('p','',['model_escalation','technical_qa','additional_cost'].includes(proposal.execution.reason)?text('executionReason.'+proposal.execution.reason):failureText(proposal.execution.reason)));card.append(section);
        }
        /** @param {import('../docs/ai-team-workspace').GraphicProposal} proposal */
        function renderGraphicProposal(proposal){
            const shown=displayDetail();if(!shown)return;
            const card=node('article','sn-ai-team-proposal sn-ai-team-graphic-proposal'),header=node('header');card.dataset.teamProposal=proposal.id;
            const link=demoMode?node('span','',proposal.graphic_name):node('a','',proposal.graphic_name);if(link instanceof view.HTMLAnchorElement)link.href='#tab=graphics&graphic='+proposal.graphic_id;header.append(link,node('span','sn-ai-team-state',stateLabel(proposal.state)));card.append(header);
            const previews=node('div','sn-ai-team-graphic-previews'),source=proposal.evidence.current_source_version_id,localized=object(proposal.evidence.localization)?proposal.evidence.localization.current_version_id:null;
            for(const version of new Set([source,localized]))if(id(version)){const image=node('img');image.loading='lazy';image.alt=proposal.graphic_name;image.src=scope+'/graphics/'+proposal.graphic_id+'/versions/'+version+'/thumbnail';previews.append(image);}card.append(previews);
            if(proposal.state==='pending'&&proposal.prepared_upload&&id(proposal.prepared_upload.upload_id)){const image=node('img');image.alt=proposal.prepared_upload.filename;image.src=base+'/runs/'+proposal.run_id+'/prepared-images/'+proposal.graphic_id;previews.append(image);}
            const list=node('ol','sn-ai-team-graphic-actions');
            for(const action of proposal.actions){const item=node('li');item.append(node('strong','',text('graphicAction.'+action.name)));const args=action.arguments;for(const field of ['target_text','notes','body','instruction','reason'])if(typeof args[field]==='string'&&args[field])item.append(node('p','sn-ai-team-text',args[field]));if(object(args.task)&&typeof args.task.title==='string')item.append(node('p','',args.task.title));if(object(args.changes)){const changes=node('dl');for(const [key,value]of Object.entries(args.changes)){changes.append(node('dt','',t('graphics.field.'+key)),node('dd','',String(value??'')));}item.append(changes);}const technical=node('details');technical.append(node('summary','',text('actionArguments')),node('pre','',JSON.stringify(args,null,2)));item.append(technical);list.append(item);}
            if(!proposal.actions.length)list.append(node('li','',text('graphicNoChanges')));card.append(list);
            for(const result of proposal.execution?.results||[]){if(result.resource==='version'&&id(result.id)){const image=node('img');image.alt=proposal.graphic_name;image.src=scope+'/graphics/'+proposal.graphic_id+'/versions/'+result.id+'/thumbnail';previews.append(image);}if(result.resource==='task'&&count(result.id)&&result.id>0){const link=node('a','btn btn-secondary','#'+result.id);link.href='#tab=tasks&task='+result.id;card.append(link);}}
            if(proposal.rationale)card.append(node('p','sn-ai-team-rationale',proposal.rationale));
            renderExecution(card,proposal);
            for(const issue of proposal.diagnostics)card.append(node('p','sn-ai-team-issues',object(issue)&&typeof issue.message==='string'?issue.message:JSON.stringify(issue)));
            if(proposal.stale&&proposal.state==='pending')card.append(node('p','sn-ai-team-stale',text('staleGraphic')));
            const footer=node('footer','sn-ai-team-actions'),task=button(text('createTask'),'task',proposal.id);task.dataset.unavailable=String(!!proposal.task_id);if(!demoMode)footer.append(task);else footer.append(node('small','sn-ai-team-demo-read-only',text('demoPreview.readOnly')));card.append(footer);proposalBox.append(card);
        }
        function renderDetail() {
            const shown=displayDetail();element('review').hidden=!shown;if(!shown)return;
            const run=shown.run;
            if(exchangeRun!==run.id){exchangeGeneration++;for(const reader of exchangeReaders.values())reader.abort();for(const reader of assetReaders.values())reader.abort();exchangeReaders.clear();assetReaders.clear();exchangeCache.clear();assetDetails.clear();exchangeRun=run.id;}
            element('run-meta').textContent=stateLabel(run.state)+' · '+text('calls',{used:run.calls_used,max:run.settings.max_calls})+' · '+(run.usage_known?text('tokens',{count:run.tokens_used}):text('usageUnknown'))+(run.kind==='graphics'?' · '+text('reservedTokens',{count:run.tokens_reserved}):'');
            if(typeof run.error_code==='string')element('run-meta').append(' · '+failureText(run.error_code));
            const actions=element('run-controls');actions.replaceChildren();
            if(demoMode&&'summary' in run)element('run-meta').append(' · '+String(run.summary));
            if(isAdmin&&!demoMode) {
                if(['queued','running'].includes(run.state))actions.append(button(text('pause'),'pause',run.id));
                const withinBudget=run.calls_used<run.settings.max_calls&&(!run.settings.token_budget||(workflowRun(run)?run.tokens_reserved:run.tokens_used)<run.settings.token_budget);
                if(['paused','failed','uncertain'].includes(run.state)&&(withinBudget||savedResponse(shown)))actions.append(button(text(savedResponse(shown)?'resumeSaved':'resume'),'resume',run.id));
                if(!['completed','cancelled','imported'].includes(run.state))actions.append(button(text('cancelRun'),'cancel',run.id));
            }
            const timeline=element('timeline');timeline.replaceChildren();
            const legacySettings=settings(run.settings)?run.settings:null;
            const pipelineRoles=workflowRun(run)?run.mode==='localize'?['graphic_detector','image_edit','graphic_quality','publish']:['graphic_detector']:null;
            const stageRoles=pipelineRoles||[...roles.filter(role=>legacySettings?.roles[role].enabled),'qa'];
            const stages=stageRoles.map(role=>{
                const key=role==='image_edit'?'graphic_editor':role;
                const chosen=['qa','publish'].includes(role)?null:/** @type {Record<string,unknown>|undefined} */(run.roles)?.[key];
                const model=object(chosen)&&typeof chosen.provider==='string'&&typeof chosen.model==='string'
                    ?{provider:chosen.provider,model:chosen.model}:null;
                return {role,key,model};
            });
            // The final automatic QA stage has no provider. Never combine distinct model choices.
            const caption=document.getElementById('ai-team-shared-model');
            const first=stages[0]?.model;
            const shared=caption&&!pipelineRoles&&stages.length>2&&first?.provider&&first.model
                &&stages.slice(0,-1).every(({model})=>model?.provider===first.provider&&model?.model===first.model);
            if(caption){
                caption.hidden=!shared;
                caption.textContent=shared?text('roleModelSummary',first):'';
            }
            for(const {role,key,model} of stages) {
                const count=shown.attempts.filter(attempt=>attempt.role===role).length;
                const stage=node('li');stage.dataset.teamRole=role;
                if(pipelineRoles&&role==='publish'){const icon=node('span','sn-ai-host-stage');icon.setAttribute('aria-hidden','true');icon.textContent='✓';stage.append(icon);}else stage.append(ScriptNekoAiRoleAvatar.create(document,key));
                stage.append(node('span','sn-ai-stage-title',pipelineRoles?t('graphicsAI.role.'+role):text('role.'+role)));
                if(shared&&model)stage.setAttribute('aria-describedby',caption.id);
                else if(model)stage.append(node('small','sn-ai-stage-info',[model.provider,model.model].filter(Boolean).join(' · ')));
                let progress=role==='qa'?text('automaticStage'):count?text('attemptCount',{count}):text('stageWaiting');
                if(pipelineRoles&&shown.graphics_workflow){const items=shown.graphics_workflow.items.filter(item=>item.result.reason!=='existing_localization'),finished=role==='graphic_detector'?items.some(item=>!!item.result.detect):role==='graphic_quality'?items.some(item=>!!item.result.quality):role==='image_edit'?items.some(item=>!!item.image_job_id||!!item.result.localized_version_id):items.some(item=>!!item.result.localized_version_id);if(finished)progress=t('graphicsAI.stage.done');else if(['completed','cancelled','imported'].includes(run.state))progress=t('graphicsAI.itemState.skipped');}
                stage.append(node('small','sn-ai-stage-progress',progress));timeline.append(stage);
            }
            renderProposals();const attempts=element('attempts'),expanded=new Set(Array.from(attempts.querySelectorAll('details[open]'),node=>node.getAttribute('data-team-attempt')));attempts.replaceChildren();
            for(const attempt of shown.attempts) {
                const disclosure=node('details','sn-ai-team-attempt'),summary=node('summary');summary.textContent=[typeof attempt.role==='string'?pipelineRoles?t('graphicsAI.role.'+attempt.role):text('role.'+attempt.role):'',typeof attempt.number==='number'?text('attemptNumber',{number:attempt.number}):'',typeof attempt.state==='string'?attempt.state==='dispatching'?t('graphicsAI.requestSending'):stateLabel(attempt.state):''].filter(Boolean).join(' · ');disclosure.append(summary);
                disclosure.dataset.teamAttempt=String(attempt.id);disclosure.append(node('div','sn-ai-team-attempt-body'));disclosure.addEventListener('toggle',()=>{if(disclosure.open)void readExchange(run.id,attempt,disclosure);});disclosure.open=expanded.has(String(attempt.id));attempts.append(disclosure);if(disclosure.open)void readExchange(run.id,attempt,disclosure);
            }
            controls();
        }
        /** @param {HTMLElement} target @param {Record<string,unknown>} value */
        function renderExchange(target,value){
            target.replaceChildren();
            for(const [caption,data]of [['aiTeam.request',value.request],['aiTeam.response',value.response],['graphicsAI.normalizedResult',value.results]]){
                const section=node('section'), heading=node('h4','',t(String(caption)));
                const content=data===undefined||data===null?text('notAvailable'):typeof data==='string'?data:JSON.stringify(data,null,2);
                if(data!==undefined&&data!==null){
                    const enlarge=node('button','btn-editor',text('expandLog'));
                    enlarge.type='button';
                    enlarge.setAttribute('aria-haspopup','dialog');
                    enlarge.setAttribute('aria-label',text('expandLog')+' · '+t(String(caption)));
                    enlarge.onclick=()=>{
                        const modal=node('dialog','sn-ai-log-reader'),header=node('header');
                        const close=node('button','btn-editor',t('common.close'));
                        close.type='button';close.onclick=()=>modal.close();
                        header.append(node('h3','',t(String(caption))),close);
                        modal.setAttribute('aria-label',t(String(caption)));
                        modal.append(header,node('pre','',content));
                        modal.onclose=()=>modal.remove();
                        section.append(modal);modal.showModal();
                    };
                    heading.append(enlarge);
                }
                section.append(heading,node('pre','',content));target.append(section);
            }
            if(typeof value.error_code==='string')target.append(node('p','sn-ai-team-stale',failureText(value.error_code)));
        }
        /** @param {string} runId @param {Record<string,unknown>} attempt @param {HTMLDetailsElement} disclosure */
        async function readExchange(runId,attempt,disclosure){const target=disclosure.querySelector('.sn-ai-team-attempt-body');if(!(target instanceof view.HTMLElement)||!disclosure.open)return;if(demoMode){renderExchange(target,attempt);return;}
            const key=runId+':'+attempt.id+':'+attempt.state+':'+attempt.has_response+':'+attempt.has_results,cached=exchangeCache.get(key);if(cached){renderExchange(target,cached);return;}if(exchangeReaders.has(key)||!active()||!id(attempt.id))return;
            const controller=new view.AbortController(),ticket=exchangeGeneration;exchangeReaders.set(key,controller);target.textContent=text('loading');
            try{const value=await api.request(base+'/runs/'+runId+'/attempts/'+attempt.id,{signal:controller.signal});if(!active()||ticket!==exchangeGeneration||exchangeRun!==runId||controller.signal.aborted)return;
                if(!object(value)||value.success!==true||value.run_id!==runId||!object(value.attempt)||value.attempt.id!==attempt.id||new view.TextEncoder().encode(JSON.stringify(value)).length>2097152)invalid();
                if(exchangeCache.size>=300){const oldest=exchangeCache.keys().next().value;if(oldest)exchangeCache.delete(oldest);}exchangeCache.set(key,value.attempt);const current=element('attempts').querySelector('[data-team-attempt="'+attempt.id+'"]');if(current instanceof view.HTMLDetailsElement&&current.open){const body=current.querySelector('.sn-ai-team-attempt-body');if(body instanceof view.HTMLElement)renderExchange(body,value.attempt);}
            }catch(error){if(active()&&ticket===exchangeGeneration&&!controller.signal.aborted)target.textContent=failureText('generic');}finally{if(exchangeReaders.get(key)===controller)exchangeReaders.delete(key);}
        }
        function stopTimer(){if(timer!==null)view.clearTimeout(timer);timer=null;}
        function schedule() {
            stopTimer();if(!active())return;
            if(hintPending){timer=view.setTimeout(()=>{void refresh();},400);return;}
            if(runs.some(run=>['queued','running'].includes(run.state))||detail&&['queued','running'].includes(detail.run.state))timer=view.setTimeout(()=>{void refresh();},liveReady?60000:5000);
        }
        /** @param {AbortSignal} signal */
        async function readDetail(signal) {
            if(!selectedRun||demoMode)return null;
            const value=await api.request(base+'/runs/'+selectedRun,{signal});
            if(!detailRecord(value)||value.run.id!==selectedRun)invalid();
            return value;
        }
        async function refresh() {
            if(!active()||reading)return;reading=true;hintPending=false;const current=++generation;reader=new AbortController();const signal=reader.signal;
            runsBox.setAttribute('aria-busy','true');controls();
            try {
                if(historyKind){const params=new URLSearchParams({limit:'10',offset:String(runOffset),kind:historyKind});const [page,runDetail]=await Promise.all([api.request(base+'/runs?'+params,{signal}),readDetail(signal)]);if(!active()||current!==generation)return;if(!object(page)||page.success!==true||!Array.isArray(page.items)||page.items.length>10||!page.items.every(runRecord)||!count(page.total))invalid();runs=page.items;runTotal=page.total;detail=runDetail;renderRuns();renderDetail();if(messageKey==='loading'||messageKey==='readFailed')message('');return;}
                const result=await Promise.all([api.request(base+'/config',{signal}),api.request(scope+'/files',{signal}),api.request(base+'/runs?'+new URLSearchParams({limit:'10',offset:String(runOffset)}),{signal}),readDetail(signal)]);
                if(!active()||current!==generation)return;
                const [configuration,catalog,page,runDetail]=result;
                if(!configurationRecord(configuration)||configuration.project_id!==projectId)invalid();
                if(!object(catalog)||catalog.success!==true||!Array.isArray(catalog.files))invalid();
                if(!object(page)||page.success!==true||!Array.isArray(page.items)||page.items.length>10||!page.items.every(runRecord)||!count(page.total))invalid();
                config=configuration;files=catalog.files.filter(file=>object(file)&&documentIdentity(file.document_id)&&typeof file.file_key==='string'&&!file.missing);runs=page.items;runTotal=page.total;detail=runDetail;
                if(demoMode&&runTotal>demoRealTotal){void demo(false);message('demoPreview.realRuns');}
                if(!configDirty&&!element('config-fields').contains(document.activeElement))renderConfig();renderDocuments();renderRuns();renderDetail();
                if(messageKey==='loading'||messageKey==='readFailed')message('');
            }catch(error){if(active()&&current===generation&&!signal.aborted)message('readFailed',errorText(error));}
            finally{if(current===generation){reading=false;reader=null;runsBox.setAttribute('aria-busy','false');controls();schedule();}}
        }
        async function readEntries(reset=false) {
            const current=++entryGeneration;entryReader?.abort();entryReader=new AbortController();const signal=entryReader.signal;
            if(reset){offset=0;snapshot=null;selected.clear();entries=[];graphics=[];totalEntries=0;}
            if(kind==='dialogues'&&!documentId){renderEntries();return;}
            entryBox.setAttribute('aria-busy','true');
            try {
                if(kind==='graphics'){
                    const value=await api.request(scope+'/graphics?'+new URLSearchParams({limit:'20',offset:String(offset)}),{signal});
                    if(!active()||current!==entryGeneration)return;
                    if(!object(value)||value.success!==true||!Array.isArray(value.graphics)||value.graphics.length>20||!count(value.total)||!value.graphics.every(graphic=>object(graphic)&&id(graphic.id)&&count(graphic.revision)&&typeof graphic.name==='string'&&typeof graphic.source_text==='string'&&(graphic.current_source_version_id===null||id(graphic.current_source_version_id))))invalid();
                    graphics=/** @type {import('../docs/ai-team-workspace').TeamGraphic[]} */(value.graphics);totalEntries=value.total;renderEntries();return;
                }
                const query=new URLSearchParams({limit:'50',offset:String(offset)});if(snapshot)query.set('snapshot',snapshot);
                const value=await api.request(scope+'/documents/'+documentId+'/entries?'+query,{signal});
                if(!active()||current!==entryGeneration)return;
                if(!object(value)||value.success!==true||!Array.isArray(value.dialogues)||value.dialogues.length>50||!count(value.total)||value.offset!==offset||typeof value.snapshot!=='string'||!/^[a-f0-9]{64}$/.test(value.snapshot)||snapshot&&snapshot!==value.snapshot||!value.dialogues.every(entryRecord))invalid();
                snapshot=value.snapshot;entries=value.dialogues;totalEntries=value.total;renderEntries();
            }catch(error){if(active()&&current===entryGeneration&&!signal.aborted){message('entriesFailed',errorText(error));if(object(error)&&error.status===409){snapshot=null;selected.clear();entries=[];renderEntries();}}}
            finally{if(current===entryGeneration){entryReader=null;entryBox.setAttribute('aria-busy','false');controls();}}
        }
        /** @param {string} [path] @param {Record<string,unknown>} [payload] @param {'POST'|'PATCH'} [method] */
        async function perform(path,payload,method='POST') {
            if(demoMode||client.busy()||storageFailed)return;
            stopTimer();controls();
            try {
                const response=client.run(path&&payload?{path:base+path,method,payload}:undefined);controls();const result=await response;
                if(object(result)&&object(result.run)&&id(result.run.id))selectedRun=result.run.id;
                if(object(result)&&count(result.task_id))message('taskCreated',String(result.task_id));else message('saved');
                if(object(result)&&object(result.proposal)&&result.proposal.kind==='graphics'&&result.proposal.state==='accepted'&&id(result.proposal.graphic_id)){staged.delete(result.proposal.graphic_id);renderEntries();}
                if(path==='/config')configDirty=false;input('confirm-cost').checked=false;
                if(active())await refresh();
            }catch(error){message('writeFailed',errorText(error));}
            finally{controls();schedule();}
        }
        /** @param {Record<string,unknown>} payload */
        function command(payload) {return {...payload,operation_id:api.operationId()};}
        /** @param {string} gid @param {File} file @param {boolean} [retry] */
        async function stageVersion(gid,file,retry=false){
            if(demoMode||staging||client.busy()||pending()||!isAdmin||!id(gid))return;
            if(!selected.has(gid)&&selected.size>=5){message('graphicsSelectionLimit');return;}
            if(!/\.(png|jpe?g)$/i.test(file.name)||file.size<1||file.size>32*1024*1024){message('invalidPreparedVersion');return;}
            const prior=staged.get(gid);const value=retry&&prior?prior:{file,operation_id:api.operationId(),status:/** @type {'uploading'|'ready'|'failed'} */('uploading')};value.status='uploading';staged.set(gid,value);selected.add(gid);staging++;renderEntries();controls();
            try{const form=new view.FormData();form.set('operation_id',value.operation_id);form.set('file',value.file,value.file.name);const result=await api.request(scope+'/graphics/uploads',{method:'POST',body:form});if(!object(result)||result.success!==true||!id(result.upload_id)||result.state!=='ready')invalid();value.upload_id=result.upload_id;value.status='ready';message('preparedVersionReady');}
            catch(error){value.status='failed';message('preparedVersionFailed',errorText(error));}
            finally{staging--;if(active())renderEntries();controls();}
        }
        listen(element('config-form'),'submit',event=>{event.preventDefault();if(demoMode||!isAdmin||!config||pending()||client.busy())return;try{void perform('/config',command({revision:configDisplayRevision,settings:configValue()}),'PATCH');}catch(error){message('invalidSettings',errorText(error));}});
        listen(fieldset('config-fields'),'input',()=>{if(demoMode)return;configDirty=true;controls();});
        listen(fieldset('config-fields'),'change',()=>{if(demoMode)return;configDirty=true;controls();});
        listen(element('roles'),'input',updateRoleSummaries);
        listen(element('roles'),'change',event=>{const target=event.target;if(!(target instanceof view.HTMLSelectElement)||!target.dataset.roleProvider||!config)return;const model=element('roles').querySelector('[data-role-model="'+target.dataset.roleProvider+'"]');if(!(model instanceof view.HTMLInputElement))return;const descriptor=config.providers.find(value=>value.id===target.value);model.disabled=descriptor?.model_editable===false;model.placeholder=descriptor?.model_default||text('providerModel');
            const previousChoice=model.list&&Array.from(model.list.options).some(option=>option.value===model.value);
            if(model.disabled||(previousChoice&&!descriptor?.model_suggestions?.includes(model.value)))model.value='';
            suggestModels(model,model.disabled?undefined:descriptor?.model_suggestions);
            updateRoleSummaries();
        });
        listen(select('preset'),'change',()=>{if(demoMode)return;const preset=config?.presets.find(item=>item.id===select('preset').value);if(preset&&settings(preset.settings)){const value={...preset.settings,enabled:input('enabled').checked};renderConfig(value);configDirty=true;controls();}});
        listen(select('document'),'change',()=>{documentId=select('document').value;void readEntries(true);});
        listen(select('kind'),'change',()=>{const value=select('kind').value;if(value!=='dialogues'&&value!=='graphics')return;kind=value;void readEntries(true);});
        listen(entryBox,'change',event=>{const input=event.target;if(!(input instanceof view.HTMLInputElement)||!id(input.dataset.teamGraphicFile)||!input.files?.[0])return;void stageVersion(input.dataset.teamGraphicFile,input.files[0]);});
        listen(entryBox,'click',event=>{const control=event.target instanceof view.Element?event.target.closest('[data-team-upload-retry]'):null;if(!(control instanceof view.HTMLButtonElement)||!id(control.dataset.teamUploadRetry))return;const value=staged.get(control.dataset.teamUploadRetry);if(value)void stageVersion(control.dataset.teamUploadRetry,value.file,true);});
        listen(entryBox,'change',event=>{const target=event.target;if(!(target instanceof view.HTMLInputElement))return;const identity=kind==='graphics'?target.dataset.teamGraphic:Number(target.dataset.teamEntry);if(identity===undefined||kind==='graphics'&&!id(identity)||kind==='dialogues'&&(!count(identity)||identity===0))return;if(target.checked){if(selected.size>=(kind==='graphics'?5:50)){target.checked=false;message(kind==='graphics'?'graphicsSelectionLimit':'selectionLimit');return;}selected.add(identity);}else selected.delete(identity);renderEntries();});
        listen(input('select-page'),'change',()=>{if(demoMode)return;const page=kind==='graphics'?graphics:entries;if(input('select-page').checked){if(new Set([...selected,...page.map(entry=>entry.id)]).size>(kind==='graphics'?5:50)){input('select-page').checked=false;message(kind==='graphics'?'graphicsSelectionLimit':'selectionLimit');return;}for(const entry of page)selected.add(entry.id);}else for(const entry of page)selected.delete(entry.id);renderEntries();});
        listen(control('entry-prev'),'click',()=>{offset=Math.max(0,offset-(kind==='graphics'?20:50));void readEntries();});
        listen(control('entry-next'),'click',()=>{offset+=kind==='graphics'?20:50;void readEntries();});
        listen(control('run-prev'),'click',()=>{runOffset=Math.max(0,runOffset-10);void refresh();});
        listen(control('run-next'),'click',()=>{runOffset+=10;void refresh();});
        listen(input('confirm-cost'),'change',controls);
        listen(control('start'),'click',()=>{if(demoMode||control('start').disabled||!config)return;const graphicIds=[...selected].filter(value=>typeof value==='string').sort();const uploads=graphicIds.flatMap(gid=>{const value=staged.get(gid);return value?.upload_id&&value.status==='ready'?[{graphic_id:gid,upload_id:value.upload_id}]:[];});const selection=kind==='graphics'?{graphic_ids:graphicIds,...(uploads.length?{graphic_uploads:uploads}:{})}:{document_id:documentId,entry_ids:[...selected].filter(value=>typeof value==='number').sort((a,b)=>a-b)};void perform('/runs',command({kind,...selection,config_revision:config.revision,confirm_cost:true}));});
        listen(element('refresh'),'click',()=>{void refresh();if(!historyKind&&(documentId||kind==='graphics'))void readEntries(true);});
        listen(control('retry'),'click',()=>{void perform();});
        listen(control('demo-toggle'),'click',()=>{const enabled=!demoMode;void demo(enabled);if(!enabled)void refresh();});
        listen(control('demo-return'),'click',()=>{void demo(false);void refresh();});
        listen(control('demo-retry'),'click',()=>{if(demoMode&&demoFailed&&!control('demo-retry').disabled)void demo(true);});
        listen(runsBox,'click',event=>{const target=event.target instanceof view.Element?event.target.closest('[data-team-run],[data-team-demo-run]')||event.target.closest('[data-team-run-row]')?.querySelector('[data-team-run],[data-team-demo-run]'):null;if(!(target instanceof view.HTMLButtonElement))return;if(demoMode){if(demoRecords.some(record=>record.run.id===target.dataset.teamDemoRun)){demoSelectedRun=target.dataset.teamDemoRun||'';selectedItemId='';renderRuns();renderDetail();}return;}if(!id(target.dataset.teamRun))return;selectedRun=target.dataset.teamRun;selectedItemId='';detail=null;++generation;reader?.abort();reader=null;reading=false;void refresh();});
        /** @param {number} direction */
        function changeProposal(direction){const shown=displayDetail();if(!shown)return;const identities=detailItemIds(shown),position=identities.indexOf(selectedItemId),next=identities[position+direction];if(next){selectedItemId=next;renderProposals();}}
        listen(control('proposal-prev'),'click',()=>changeProposal(-1));
        listen(control('proposal-next'),'click',()=>changeProposal(1));
        listen(element('run-scope-items'),'click',event=>{
            const target=event.target instanceof view.Element?event.target.closest('[data-team-scope-select]')||event.target.closest('[data-team-scope-entry]')?.querySelector('[data-team-scope-select]'):null;
            if(!(target instanceof view.HTMLButtonElement))return;
            const identity=target.dataset.teamScopeSelect,shown=displayDetail();if(!identity||!shown||shown.run.kind!=='dialogues'&&!shown.graphics_workflow||!detailItemIds(shown).includes(identity))return;
            selectedItemId=identity;renderProposals();
            const selectedButton=element('run-scope-items').querySelector('[data-team-scope-select="'+identity+'"]');if(selectedButton instanceof view.HTMLButtonElement)selectedButton.focus({preventScroll:true});
        });
        listen(proposalBox.closest('.sn-ai-team-results')||panel,'click',event=>{
            const target=event.target instanceof view.Element?event.target.closest('[data-team-action]'):null;if(demoMode||!(target instanceof view.HTMLButtonElement)||target.disabled||!detail)return;
            const action=target.dataset.teamAction,identity=target.dataset.teamId;
            if(action&&['pause','resume','cancel'].includes(action)) {
                if(!isAdmin||identity!==detail.run.id)return;
                const resume=action==='resume',local=resume&&savedResponse(detail);
                void(async()=>{if(resume&&!local&&!await root.ScriptNekoDialogs.confirm(text('resumeCost'),{tone:'warning'}))return;
                    if(!detail||detail.run.id!==identity)return;
                    await perform('/runs/'+identity+'/control',command({action,expected_revision:detail.run.revision,confirm_retry:resume&&!local}));})();
                return;
            }
            const proposal=detail.proposals.find(item=>item.id===identity);if(!proposal)return;
            if(action==='task'){void perform('/proposals/'+identity+'/task',command({}));return;}
        });
        listen(document,'visibilitychange',()=>{if(document.hidden)suspend();else if(opened)void refresh();});
        listen(view,'ai-team:changed',event=>{const value=/** @type {CustomEvent<{project_id?:string,run_id?:string}>} */(event).detail;if(!value||value.project_id!==projectId||!id(value.run_id)||!active())return;hintPending=true;schedule();});
        if(live?.projectId===projectId)listeners.push(live.subscribe(signal=>{liveReady=signal.ready===true;if(active())schedule();}));
        listen(document,'i18n:changed',()=>{message(messageKey,messageDetail);if(demoMode)demoRecords=root.ScriptNekoAiTeamDemo.create(t,demoSamples);if(!historyKind){if(!configDirty&&config)renderConfig();renderDocuments();renderEntries();}renderRuns();renderDetail();});
        function suspend(){stopTimer();hintPending=false;++generation;++entryGeneration;++demoGeneration;++exchangeGeneration;for(const reader of exchangeReaders.values())reader.abort();for(const reader of assetReaders.values())reader.abort();exchangeReaders.clear();assetReaders.clear();reader?.abort();entryReader?.abort();demoReader?.abort();reader=entryReader=demoReader=null;reading=false;if(demoLoading){demoLoading=false;void demo(false);}runsBox.setAttribute('aria-busy','false');entryBox.setAttribute('aria-busy','false');}
        /** @param {{historyKind?:import('../docs/ai-team-workspace').TeamKind,runId?:string}} [options] */
        async function open(options={}){if(disposed)return;if(historyKind!==options.historyKind){suspend();historyKind=options.historyKind;runOffset=0;runs=[];runTotal=0;selectedRun='';detail=null;selectedItemId='';if(demoMode)void demo(false);}if(id(options.runId)){selectedRun=options.runId;selectedItemId='';detail=null;suspend();}opened=true;controls();if(!config)message('loading');await refresh();if(!historyKind&&(documentId||kind==='graphics'))await readEntries();}
        return Object.freeze({open,refresh,
            suspend:()=>{opened=false;suspend();},dispose:()=>{disposed=true;opened=false;suspend();listeners.splice(0).forEach(remove=>remove());}});
    }

    const instances=new WeakMap();
    function init() {
        const document=root.document,bootstrap=document.getElementById('scriptneko-editor-bootstrap');
        if(!bootstrap||!document.getElementById('ai-team-workspace'))return null;
        if(instances.has(document))return instances.get(document);
        const config=JSON.parse(bootstrap.textContent||'{}'),scope=root.ScriptNekoBrowserScope.account(document);
        const owner=create({document,window:root,projectId:config.PROJECT_ID,isAdmin:config.IS_ADMIN===true,api:root.scriptNekoApi,storage:root.sessionStorage,
            storageKey:root.ScriptNekoBrowserScope.key(scope,'ai-team-'+config.PROJECT_ID,1),t:(key,values)=>root.I18N.t(key,values),live:root.ScriptNekoTranslationLive});
        const translator=document.getElementById('v3-translator-panel'),files=document.getElementById('ai-team-files-section'),team=document.getElementById('ai-team-workspace');
        if(!translator||!files||!team)throw new Error('Missing translator team containers');
        const nav=translator.querySelector('.sn-translator-sections');if(!(nav instanceof root.HTMLElement))throw new Error('Missing translator sections');let section='files';
        const filesPanel=files,teamPanel=team,sectionNav=nav;
        const selected=()=>document.body.dataset.v3Scope==='project'&&document.body.dataset.v3Tab==='translator'&&section==='team';
        const results=team.querySelector('.sn-ai-team-results'),status=document.getElementById('ai-team-status'),host=document.getElementById('graphics-ai-history-host');
        const resultsAnchor=document.createComment('AI team results owner'),statusAnchor=document.createComment('AI team status owner');
        if(results)results.before(resultsAnchor);if(status)status.before(statusAnchor);
        const graphicsSelected=()=>document.documentElement.dataset.v3Tab==='graphics'&&new URLSearchParams(root.location.hash.slice(1)).get('graphics_view')==='ai';
        /** @param {boolean} active */
        function mountHistory(active){if(!results||!status||!host)return;if(active){host.classList.add('sn-ai-team');host.append(status,results);}else{resultsAnchor.after(results);statusAnchor.after(status);}}
        /** @param {string} [runId] */
        function showGraphics(runId){mountHistory(true);void owner.open({historyKind:'graphics',...(runId?{runId}:{})});}
        /** @param {string|undefined} value */
        function select(value) {
            if(value!=='files'&&value!=='team')return;
            section=value;filesPanel.hidden=value==='team';teamPanel.hidden=value!=='team';
            for(const button of sectionNav.querySelectorAll('[data-translator-section]'))if(button instanceof root.HTMLButtonElement){const active=button.dataset.translatorSection===value;button.setAttribute('aria-selected',String(active));button.classList.toggle('active',active);button.tabIndex=active?0:-1;}
            if(graphicsSelected())showGraphics();else{mountHistory(false);if(selected())void owner.open();else owner.suspend();}
        }
        /** @param {Event} event */
        const onClick=event=>{const button=event.target instanceof root.Element?event.target.closest('[data-translator-section]'):null;if(button instanceof root.HTMLButtonElement)select(button.dataset.translatorSection);};
        /** @param {Event} event */
        const onKey=event=>{if(!(event instanceof root.KeyboardEvent)||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();select(event.key==='Home'?'files':event.key==='End'?'team':section==='files'?'team':'files');const chosen=nav.querySelector('[aria-selected="true"]');if(chosen instanceof root.HTMLButtonElement)chosen.focus();};
        const onTab=()=>{if(graphicsSelected())showGraphics();else{mountHistory(false);if(selected())void owner.open();else owner.suspend();}};
        /** @param {Event} event */
        const onGraphics=event=>{if(!(event instanceof root.CustomEvent)||event.detail?.project_id!==config.PROJECT_ID)return;if(event.detail.active===true&&graphicsSelected())showGraphics();else{mountHistory(false);if(selected())void owner.open();else owner.suspend();}};
        /** @param {Event} event */
        const onGraphicsRun=event=>{if(!(event instanceof root.CustomEvent)||event.detail?.project_id!==config.PROJECT_ID||!id(event.detail.run_id)||!graphicsSelected())return;showGraphics(event.detail.run_id);};
        const onHide=()=>{owner.suspend();mountHistory(false);},onShow=()=>{if(graphicsSelected())showGraphics();else if(selected())void owner.open();};
        nav.addEventListener('click',onClick);nav.addEventListener('keydown',onKey);document.addEventListener('v3:tab-changed',onTab);root.addEventListener('pagehide',onHide);root.addEventListener('pageshow',onShow);
        root.addEventListener('graphics-ai:visibility',onGraphics);root.addEventListener('graphics-ai:run-started',onGraphicsRun);
        const presenter=Object.freeze({...owner,dispose:()=>{nav.removeEventListener('click',onClick);nav.removeEventListener('keydown',onKey);document.removeEventListener('v3:tab-changed',onTab);root.removeEventListener('pagehide',onHide);root.removeEventListener('pageshow',onShow);root.removeEventListener('graphics-ai:visibility',onGraphics);root.removeEventListener('graphics-ai:run-started',onGraphicsRun);mountHistory(false);resultsAnchor.remove();statusAnchor.remove();owner.dispose();instances.delete(document);}});
        instances.set(document,presenter);if(graphicsSelected())showGraphics();return presenter;
    }
    const exports=Object.freeze({createCommandClient,create,init,contract:Object.freeze({analysis,run:runRecord,detail:detailRecord})});
    if(typeof module!=='undefined'&&module.exports)module.exports=exports;
    else {Object.assign(root,{ScriptNekoAiTeam:exports});if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',init,{once:true});else init();}
})(/** @type {Window & typeof globalThis & import('../docs/ai-team-workspace').TeamRuntime} */(globalThis));
