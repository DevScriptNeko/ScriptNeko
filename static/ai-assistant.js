/* Account-private model chat. No edits or tags are applied without a human action. */
/** @param {Window & typeof globalThis & import('../docs/ai-assistant').AssistantRuntime} root */
(function(root){
    'use strict';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is string} */
    const id=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    const states=['queued','running','uncertain','failed','completed','cancelled'];
    /** @param {unknown} value @returns {value is number} */
    const count=value=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').AssistantNavigation} */
    function navigation(value){
        if(!object(value)||!id(value.project_id)||typeof value.kind!=='string')return false;
        const shapes={dialogue:['document_id','entry_id','file_key'],document:['document_id','file_key'],graphic:['graphic_id'],task:['task_id'],module:['module']};
        const fields=Object.hasOwn(shapes,value.kind)?shapes[/** @type {keyof typeof shapes} */(value.kind)]:undefined;
        if(!fields||Object.keys(value).sort().join(',')!==['kind','project_id',...fields].sort().join(','))return false;
        if(value.kind==='dialogue'||value.kind==='document'){
            const file=value.file_key;if(!id(value.document_id)||typeof file!=='string'||!file||file.length>1024||/[\\:\x00-\x1f\x7f]/.test(file)||file.split('/').some(part=>!part||part==='.'||part==='..'))return false;
            return value.kind==='document'||count(value.entry_id)&&value.entry_id>0;
        }
        return value.kind==='graphic'?id(value.graphic_id):value.kind==='task'?count(value.task_id)&&value.task_id>0:typeof value.module==='string'&&['dialogues','tasks','translation','characters','glossary','statistics','graphics'].includes(value.module);
    }
    /** Only explicit local admissions enter this in-memory cohort. History never does.
     * @param {{projectId:string,read:(turnId:string)=>Promise<unknown>,navigate:(target:import('../docs/ai-assistant').AssistantNavigation,current:()=>boolean)=>Promise<import('../docs/ai-assistant').AssistantNavigationResult>,failed:(code:string)=>void}} ports
     * @returns {import('../docs/ai-assistant').AssistantNavigationGate} */
    function navigationGate({projectId,read,navigate,failed}){
        /** @type {Set<string>} */const eligible=new Set(),handled=new Set();let epoch=0;
        return Object.freeze({
            /** @param {string} turnId */
            admit(turnId){if(id(turnId)&&!handled.has(turnId)){eligible.add(turnId);if(eligible.size>20){const first=eligible.values().next().value;if(first)eligible.delete(first);}}},clear(){eligible.clear();epoch++;},
            /** @param {import('../docs/ai-assistant').AssistantTurn} item @param {()=>boolean} current */
            async observe(item,current){
                if(!eligible.has(item.id))return false;
                if(['failed','cancelled'].includes(item.state)){eligible.delete(item.id);return false;}
                if(item.state!=='completed')return false;
                // Consume before any asynchronous read, even when access or dirty state denies the move.
                eligible.delete(item.id);handled.add(item.id);if(handled.size>40){const first=handled.values().next().value;if(first)handled.delete(first);}const ticket=epoch,active=()=>ticket===epoch&&current(),target=item.navigation;
                if(!target)return false;
                try{
                    if(!navigation(target)||target.project_id!==projectId)throw new Error('Invalid navigation');
                    if(!active())return false;
                    const result=await read(item.id);if(!active())return false;
                    if(!object(result)||result.success!==true||!navigation(result.navigation)||result.navigation.project_id!==projectId)throw new Error('Navigation unavailable');
                    /** @param {import('../docs/ai-assistant').AssistantNavigation} value */
                    const identity=value=>JSON.stringify(Object.fromEntries(Object.entries(value).filter(([key])=>key!=='file_key').sort(([a],[b])=>a.localeCompare(b))));
                    const fresh=result.navigation;
                    if(identity(fresh)!==identity(target))throw new Error('Navigation changed');
                    const opened=await navigate(fresh,active);if(!active())return false;
                    if(opened.success!==true){failed(opened.code==='unsaved'?'unsaved':'unavailable');return false;}
                    return true;
                }catch{if(active())failed('unavailable');return false;}
            }});
    }
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').AssistantTurn} */
    const turn=value=>object(value)&&id(value.id)&&typeof value.message==='string'&&typeof value.state==='string'&&states.includes(value.state)&&(value.answer===null||typeof value.answer==='string')&&Array.isArray(value.proposals)&&Array.isArray(value.graphics_actions)&&value.graphics_actions.length<=10&&value.graphics_actions.every(row=>object(row)&&typeof row.name==='string'&&object(row.arguments)&&typeof row.rationale==='string')&&Array.isArray(value.tag_suggestions)&&count(value.calls_used)&&value.calls_used<=2&&count(value.tokens_used)&&typeof value.usage_known==='boolean'&&object(value.facts)&&typeof value.created_at==='number'&&typeof value.provider==='string'&&typeof value.model==='string';
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').GraphicImageEditJob} */
    const imageJob=value=>object(value)&&id(value.id)&&id(value.project_id)&&id(value.graphic_id)&&id(value.version_id)&&typeof value.state==='string'&&['queued','running','received','ready','applied','uncertain','failed','cancelled'].includes(value.state)&&count(value.revision)&&typeof value.provider==='string'&&typeof value.model==='string'&&typeof value.instruction==='string'&&count(value.reserved_tokens)&&count(value.tokens_used)&&typeof value.usage_known==='boolean'&&(value.applied_version_id===null||id(value.applied_version_id))&&(value.output===null||object(value.output))&&Array.isArray(value.warnings)&&value.warnings.every(item=>typeof item==='string');
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').GraphicUpload} */
    const upload=value=>object(value)&&value.success===true&&id(value.upload_id)&&['receiving','ready','consumed','cancelled'].includes(String(value.state))&&count(value.total_bytes)&&count(value.received_bytes)&&typeof value.sha256==='string'&&/^[a-f0-9]{64}$/.test(value.sha256)&&typeof value.expires_at==='number';
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').BudgetScope} */
    const budgetScope=value=>{if(!object(value)||!object(value.limits)||!object(value.used))return false;const limits=value.limits,used=value.used;return ['daily_tokens','daily_calls','monthly_tokens'].every(key=>count(limits[key])&&limits[key]>0&&count(used[key]))&&count(used.retained_tokens);};
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').AssistantBudget} */
    const budget=value=>object(value)&&budgetScope(value.installation)&&object(value.installation)&&count(value.installation.unreconciled_calls)&&budgetScope(value.account)&&(value.membership===null||budgetScope(value.membership))&&value.reset_timezone==='UTC';
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').ImageInputCapability} */
    const imageCapability=value=>object(value)&&count(value.max_images)&&value.max_images>=1&&value.max_images<=10&&count(value.input_token_bound)&&value.input_token_bound>0&&value.input_token_bound<=65536&&count(value.max_bytes)&&value.max_bytes>0&&value.max_bytes<=131072&&count(value.max_edge)&&value.max_edge>0&&value.max_edge<=1024&&Array.isArray(value.mime_types)&&value.mime_types.length===2&&value.mime_types.includes('image/png')&&value.mime_types.includes('image/jpeg');
    /** @param {unknown} value @returns {value is import('../docs/ai-assistant').AssistantConfiguration} */
    const configuration=value=>object(value)&&value.success===true&&typeof value.enabled==='boolean'&&typeof value.can_chat==='boolean'&&typeof value.cost_approved==='boolean'&&typeof value.supports_apply==='boolean'&&typeof value.can_apply==='boolean'&&typeof value.supports_graphics==='boolean'&&typeof value.can_apply_graphics==='boolean'&&budget(value.budget)&&Array.isArray(value.providers)&&value.providers.every(item=>object(item)&&typeof item.id==='string'&&typeof item.name==='string'&&typeof item.model_default==='string'&&typeof item.model_editable==='boolean'&&item.output_token_limit===true&&(item.image_input===null||imageCapability(item.image_input)));
    const errorCodes=['uncertain','disabled','provider_changed','response_invalid','forbidden','too_large','budget','budget_calls','budget_tokens','budget_request','call_limit','history_limit','context_too_large','output_limit_changed','provider','cancelled'];
    function weeklyPeriod(now=new Date()){
        const start=new Date(now);start.setHours(0,0,0,0);start.setDate(start.getDate()-((start.getDay()+6)%7));
        return {start:start.toISOString(),end:now.toISOString()};
    }
    /** Account/installation storage is shared between projects, never with another account.
     * @param {Pick<Storage,'getItem'|'setItem'>} storage @param {string} key
     * @param {()=>import('../docs/ai-assistant').AssistantShortcut[]} [defaults]
     */
    function shortcutStore(storage,key,defaults=()=>[]){
        /** @param {unknown} row @returns {row is import('../docs/ai-assistant').AssistantShortcut} */
        const valid=row=>object(row)&&id(row.id)&&typeof row.name==='string'&&!!row.name.trim()&&row.name.length<=60&&typeof row.prompt==='string'&&!!row.prompt.trim()&&row.prompt.length<=4000;
        function read(){const raw=storage.getItem(key);if(raw===null)return {items:[],builtins:{}};if(raw.length>200000)throw new Error('Invalid assistant shortcuts');const value=JSON.parse(raw);if(!object(value)||(value.version!==1&&value.version!==2)||!Array.isArray(value.items)||value.items.length>40)throw new Error('Invalid assistant shortcuts');
            const known=new Set(defaults().map(row=>row.id)),seen=new Set();const items=value.items.map(row=>{if(!valid(row)||seen.has(row.id)||known.has(row.id))throw new Error('Invalid assistant shortcut');seen.add(row.id);return {id:row.id,name:row.name,prompt:row.prompt};});
            /** @type {Record<string,(import('../docs/ai-assistant').AssistantShortcut&{defaultPrompt?:boolean})|null>} */const builtins={};
            if(value.version===2){if(!object(value.builtins)||Object.keys(value.builtins).length>2)throw new Error('Invalid assistant defaults');for(const [key,row] of Object.entries(value.builtins)){if(!known.has(key)||(row!==null&&(!valid(row)||row.id!==key||('defaultPrompt' in row&&typeof row.defaultPrompt!=='boolean'))))throw new Error('Invalid assistant default');builtins[key]=row===null?null:{id:key,name:row.name,prompt:row.prompt,...('defaultPrompt' in row&&row.defaultPrompt===true?{defaultPrompt:true}:{})};}}
            return {items,builtins};}
        /** @param {ReturnType<typeof read>} value */
        function write(value){const raw=JSON.stringify({version:2,...value});if(raw.length>200000)throw new Error('Assistant shortcuts full');storage.setItem(key,raw);}
        /** @returns {import('../docs/ai-assistant').AssistantShortcut[]} */
        function list(){const value=read();return [...defaults().flatMap(row=>{const saved=Object.hasOwn(value.builtins,row.id)?value.builtins[row.id]:row;if(saved===null)return [];const prompt='defaultPrompt' in saved&&saved.defaultPrompt===true?row.prompt:saved.prompt;return [{id:saved.id,name:saved.name,prompt,...(prompt===row.prompt&&row.quickAction?{quickAction:row.quickAction}:{})}];}),...value.items];}
        /** @param {import('../docs/ai-assistant').AssistantShortcut} value */
        function save(value){if(!valid(value))throw new Error('Invalid assistant shortcut');const state=read(),saved={id:value.id,name:value.name.trim(),prompt:value.prompt.trim()},builtin=defaults().find(row=>row.id===value.id);if(builtin)state.builtins[value.id]={...saved,...(saved.prompt===builtin.prompt?{defaultPrompt:true}:{})};else {const index=state.items.findIndex(row=>row.id===value.id);if(index<0){if(state.items.length>=40)throw new Error('Assistant shortcuts full');state.items.push(saved);}else state.items[index]=saved;}write(state);return list();}
        /** @param {string} identity */
        function remove(identity){const state=read();if(defaults().some(row=>row.id===identity))state.builtins[identity]=null;else state.items=state.items.filter(row=>row.id!==identity);write(state);return list();}
        return Object.freeze({list,save,remove});
    }
    /** @param {{api:import('../docs/ai-assistant').AssistantApi,storage:import('../docs/ai-assistant').AssistantPorts['storage'],key:string,base:string}} ports @returns {import('../docs/ai-assistant').AssistantCommandClient} */
    function commandClient({api,storage,key,base}){
        let working=false;
        /** @param {unknown} value @returns {value is import('../docs/ai-assistant').AssistantCommand} */
        const allowed=value=>object(value)&&typeof value.path==='string'&&value.path.startsWith(base+'/')&&new RegExp('^'+base.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'/(?:turns(?:/[a-f0-9]{32}/(?:cancel|tags|apply|apply-graphics|image-edits/[a-f0-9]{32}/apply))?|history/clear)$').test(value.path)&&object(value.body)&&id(value.body.operation_id);
        function pending(){const raw=storage.getItem(key);if(raw===null)return null;if(raw.length>65536)throw new Error('Invalid assistant command');let value;try{value=JSON.parse(raw);}catch{throw new Error('Invalid assistant command');}if(!allowed(value))throw new Error('Invalid assistant command');return value;}
        /** @param {import('../docs/ai-assistant').AssistantCommand} [command] */
        async function run(command){
            if(working)throw new Error('Assistant command is already pending');
            const saved=pending();if(saved&&command)throw new Error('Resolve the saved assistant command first');
            const value=saved||command;if(!allowed(value))throw new Error('Invalid assistant command');
            const raw=JSON.stringify(value);if(raw.length>65536)throw new Error('Assistant command is too large');storage.setItem(key,raw);working=true;
            try{const result=await api.request(value.path,{method:'POST',json:value.body});if(!object(result)||result.success!==true)throw new Error('Invalid assistant response');
                if(value.path.includes('/image-edits/') && (result.operation_id!==value.body.operation_id || result.kind!=='graphic_image_edit' || !id(result.job_id) || !value.path.endsWith('/image-edits/'+result.job_id+'/apply') || !object(result.result) || !id(result.result.version_id)))throw new Error('Invalid applied image receipt');
                if(value.path.endsWith('/apply') && !value.path.includes('/image-edits/') && (result.operation_id!==value.body.operation_id || !Array.isArray(result.entries) || !Array.isArray(result.proposal_indexes) || JSON.stringify(result.proposal_indexes)!==JSON.stringify(value.body.proposal_indexes)))throw new Error('Invalid applied changes receipt');
                if(value.path.endsWith('/apply-graphics') && (result.operation_id!==value.body.operation_id || result.kind!=='graphics_actions' || !Array.isArray(result.results) || !Array.isArray(result.action_indexes) || JSON.stringify(result.action_indexes)!==JSON.stringify(value.body.action_indexes)))throw new Error('Invalid applied graphics receipt');
                storage.removeItem(key);return result;}
            catch(error){if(object(error)&&error.uncertain===false)storage.removeItem(key);throw error;}finally{working=false;}
        }
        return Object.freeze({pending,run,busy:()=>working});
    }
    /** @param {import('../docs/ai-assistant').AssistantPorts} ports @returns {import('../docs/ai-assistant').AssistantController} */
    function create({document,window:view,api,projectId,canAccess,storage,storageKey,shortcutsStorage,shortcutsKey,selectedDialogue,navigate,t}){
        if(!id(projectId))throw new Error('Canonical assistant project required');
        const base='/api/v1/projects/'+projectId+'/ai-assistant',client=commandClient({api,storage,key:storageKey,base});
        /** @param {string} name */
        const element=name=>{const node=document.getElementById('ai-assistant-'+name);if(!node)throw new Error('Missing assistant control');return node;};
        /** @param {string} name */
        const control=name=>{const value=element(name);if(!(value instanceof view.HTMLButtonElement))throw new Error('Missing assistant button');return value;};
        const panel=element('panel'),messages=element('messages'),status=element('status'),provider=/** @type {HTMLSelectElement} */(element('provider')),model=/** @type {HTMLInputElement} */(element('model')),message=/** @type {HTMLTextAreaElement} */(element('message')),cost=/** @type {HTMLInputElement} */(element('cost'));
        /** @type {import('../docs/ai-assistant').AssistantConfiguration|null} */let config=null;
        /** @type {import('../docs/ai-assistant').AssistantTurn[]} */let items=[];
        /** @type {import('../docs/ai-assistant').SelectedGraphicImage|null} */let selectedImage=null;
        /** @type {import('../docs/ai-assistant').SelectedGraphicUpload|null} */let selectedUpload=null;
        /** @type {Map<string,import('../docs/ai-assistant').GraphicImageEditJob>} */const imageJobs=new Map();
        /** @type {Map<string,string>} */const jobErrors=new Map();
        let staging=false,preparing=false;
        /** @type {import('../docs/ai-assistant').ImageInputCapability|null} */let resolvedImageCapability=null;
        /** @type {ReturnType<typeof setTimeout>|null} */let modelTimer=null;
        /** @type {AbortController|null} */let modelRequest=null;
        let modelTicket=0,resolvedModelKey='',checkingModelKey='',selectionInitialized=false,unavailableProvider='';
        /** @type {ReturnType<typeof setTimeout>|null} */let timer=null;
        let opened=false,disposed=false,reading=false,refreshAgain=false,total=0,offset=0,generation=0,delay=2000,lastSignature='',statusKey='';
        let navigationIssue='';
        /** @type {Map<string,number>} */const localCreations=new Map();
        const navigationOwner=navigationGate({projectId,read:turnId=>api.request(base+'/turns/'+turnId+'/navigation'),
            navigate:(target,current)=>navigate? navigate(target,current):Promise.resolve({success:false,code:'unavailable'}),
            failed:code=>{navigationIssue=code==='unsaved'?'navigationUnsaved':'navigationUnavailable';showStatus('');}});
        /** @type {Array<()=>void>} */const refreshWaiters=[];
        /** @type {Array<()=>void>} */const listeners=[];
        /** @param {EventTarget} target @param {string} name @param {EventListener} fn */
        const listen=(target,name,fn)=>{target.addEventListener(name,fn);listeners.push(()=>target.removeEventListener(name,fn));};
        /** @param {string} key @param {Record<string,string|number>} [values] */
        const text=(key,values)=>t('aiAssistant.'+key,values);
        /** @template {keyof HTMLElementTagNameMap} K @param {K} tag @param {string} [className] @param {string} [value] @returns {HTMLElementTagNameMap[K]} */
        const node=(tag,className='',value='')=>{const result=document.createElement(tag);result.className=className;result.textContent=value;return result;};
        /** Stable identities keep edits and removals across projects and language changes. */
        const builtinIds={recent:'00000000000000000000000000000001',week:'00000000000000000000000000000002'};
        /** @returns {import('../docs/ai-assistant').AssistantShortcut[]} */
        const defaultShortcuts=()=>[{id:builtinIds.recent,name:text('recent'),prompt:text('recentMessage'),quickAction:'recent_dialogues'},{id:builtinIds.week,name:text('week'),prompt:text('weekMessage'),quickAction:'weekly_progress'}];
        const shortcuts=shortcutsStorage&&shortcutsKey?shortcutStore(shortcutsStorage,shortcutsKey,defaultShortcuts):null;
        let editingShortcut='';
        const shortcutStatus=document.getElementById('ai-assistant-shortcut-status');
        const shortcutForm=/** @type {HTMLFormElement|null} */(document.getElementById('ai-assistant-shortcut-form'));
        const shortcutName=/** @type {HTMLInputElement|null} */(document.getElementById('ai-assistant-shortcut-name'));
        const shortcutPrompt=/** @type {HTMLTextAreaElement|null} */(document.getElementById('ai-assistant-shortcut-prompt'));
        function shortcutFailure(){if(shortcutStatus)shortcutStatus.textContent=text('shortcutsFailed');}
        /** @param {import('../docs/ai-assistant').AssistantShortcut|null} [value] */
        function editShortcut(value=null){if(!shortcutForm||!shortcutName||!shortcutPrompt)return;editingShortcut=value?.id||'';shortcutName.value=value?.name||'';shortcutPrompt.value=value?.prompt||'';shortcutForm.hidden=false;if(shortcutStatus)shortcutStatus.textContent='';shortcutName.focus();shortcutForm.scrollIntoView({block:'nearest'});}
        function renderShortcuts(){const quick=document.getElementById('ai-assistant-custom-quick'),builtins=document.getElementById('ai-assistant-builtin-quick'),list=document.getElementById('ai-assistant-shortcut-list');if(!quick||!builtins||!list)return;
            quick.replaceChildren();builtins.replaceChildren();list.replaceChildren();let values=defaultShortcuts(),failed=false;try{if(shortcuts)values=shortcuts.list();}catch{failed=true;shortcutFailure();}
            for(const value of values){const builtin=Object.values(builtinIds).includes(value.id),button=node('button','btn btn-secondary',value.name);button.type='button';button.title=value.prompt;button.dataset.shortcutUse=value.id;if(builtin)button.id='ai-assistant-'+(value.id===builtinIds.recent?'recent':'week');(builtin?builtins:quick).append(button);
                const row=node('div','sn-ai-assistant-shortcut-row');row.append(node('span','',value.name));for(const kind of ['edit','delete']){const action=node('button','btn btn-secondary',text(kind==='edit'?'shortcutEdit':'shortcutDelete'));action.type='button';action.dataset.shortcutAction=kind;action.dataset.shortcutId=value.id;action.disabled=failed||!shortcuts;row.append(action);}list.append(row);}
            builtins.hidden=!builtins.childElementCount;quick.hidden=!quick.childElementCount;
            const add=document.getElementById('ai-assistant-shortcut-new');if(add instanceof view.HTMLButtonElement)add.disabled=failed||!shortcuts||values.filter(row=>!Object.values(builtinIds).includes(row.id)).length>=40;}
        const activeTurn=()=>items.find(item=>['queued','running','uncertain'].includes(item.state));
        const costApproved=()=>config?.cost_approved===true||cost.checked;
        /** @param {import('../docs/ai-assistant').AssistantConfiguration} value */
        function acceptConfiguration(value){cost.checked=value.cost_approved;config=value;chooser();}
        function selectedModel(){const chosen=config?.providers.find(item=>item.id===provider.value);const name=model.value.trim()||chosen?.model_default||'';return {chosen,name,key:provider.value+'\n'+name};}
        function imageAllowed(){const chosen=selectedModel();return !!config?.supports_graphics&&(chosen.name===chosen.chosen?.model_default?!!chosen.chosen.image_input:resolvedModelKey===chosen.key&&!!resolvedImageCapability);}
        function stopModelLookup(){if(modelTimer!==null)view.clearTimeout(modelTimer);modelTimer=null;modelRequest?.abort();modelRequest=null;modelTicket++;checkingModelKey='';}
        function scheduleModelLookup(){stopModelLookup();const selected=selectedModel();if(!selectedImage||!config?.supports_graphics||!selected.chosen||!selected.name||selected.name===selected.chosen.model_default||selected.key===resolvedModelKey){controls();return;}
            const ticket=modelTicket;checkingModelKey=selected.key;controls();modelTimer=view.setTimeout(()=>{modelTimer=null;const controller=new view.AbortController();modelRequest=controller;void(async()=>{try{const result=await api.request(base+'/model?provider='+encodeURIComponent(provider.value)+'&model='+encodeURIComponent(selected.name),{signal:controller.signal});if(ticket!==modelTicket||disposed||!opened||selectedModel().key!==selected.key)return;if(!object(result)||result.success!==true||result.provider!==selected.chosen?.id||result.model!==selected.name||(result.image_input!==null&&!imageCapability(result.image_input)))throw new Error('Invalid model image capability');resolvedModelKey=selected.key;resolvedImageCapability=result.image_input;}
                catch{if(ticket===modelTicket){resolvedModelKey=selected.key;resolvedImageCapability=null;}}
                finally{if(ticket===modelTicket){checkingModelKey='';modelRequest=null;controls();}}})();},250);}
        function remaining(){if(!config)return null;const scopes=[config.budget.installation,config.budget.account,...(config.budget.membership?[config.budget.membership]:[])];return {daily_tokens:Math.max(0,Math.min(...scopes.map(item=>item.limits.daily_tokens-item.used.daily_tokens))),daily_calls:Math.max(0,Math.min(...scopes.map(item=>item.limits.daily_calls-item.used.daily_calls))),monthly_tokens:Math.max(0,Math.min(...scopes.map(item=>item.limits.monthly_tokens-item.used.monthly_tokens)))};}
        function quota(){const box=document.getElementById('ai-assistant-budget');if(!box)return;const value=remaining(),unreconciled=!!config?.budget.installation.unreconciled_calls;box.textContent=unreconciled?text('budgetUnreconciled'):value?text('remaining',{tokens:value.daily_tokens.toLocaleString(document.documentElement.lang||'en'),calls:value.daily_calls.toLocaleString(document.documentElement.lang||'en'),month:value.monthly_tokens.toLocaleString(document.documentElement.lang||'en')}):'';const details=document.getElementById('ai-assistant-quota'),summary=details?.querySelector('summary');if(details)details.toggleAttribute('data-limited',unreconciled||!!value&&Object.values(value).some(item=>item<=0));if(summary)summary.setAttribute('title',t('aiTeam.limits')+(box.textContent?': '+box.textContent:''));}

        /** @param {string} key */
        function showStatus(key){
            statusKey=key;
            if(key){
                status.textContent=text(key);
                if(key==='readUnavailable'||key==='loadFailed'){
                    const retry=node('button','btn-editor',t('editor.groupRetry'));
                    retry.type='button';retry.onclick=()=>{retry.disabled=true;void refresh(true);};
                    status.append(retry);
                }
                return;
            }
            if(navigationIssue==='navigationUnsaved'){status.textContent=t('moduleAccess.unsaved');return;}
            status.textContent=navigationIssue==='navigationUnavailable'?t('editor.notificationTargetUnavailable'):'';
        }
        function controls(){
            quota();
            const blocked=staging||preparing||client.busy()||!!client.pending()||!config?.enabled||!!activeTurn(),available=remaining();
            const consent=cost.closest('.sn-ai-assistant-cost');if(consent instanceof view.HTMLElement)consent.hidden=config?.cost_approved===true;
            control('send').disabled=!canAccess || !config?.can_chat || !!config?.budget.installation.unreconciled_calls || !!(available&&Object.values(available).some(value=>value<=0)) || blocked||!costApproved()||!message.value.trim()||!provider.value||!!(selectedImage&&!imageAllowed());
            for(const button of document.querySelectorAll('[data-shortcut-use]'))if(button instanceof view.HTMLButtonElement)button.disabled=blocked||!canAccess||!config?.can_chat;
            provider.disabled=blocked;model.disabled=blocked||config?.providers.find(item=>item.id===provider.value)?.model_editable===false;
            element('pending').hidden=!client.pending();control('retry').disabled=preparing||client.busy()||!!(client.pending()?.path===base+'/turns'&&!costApproved());
            element('older').hidden=items.length>=total;
            control('clear').disabled=preparing||client.busy()||!!client.pending()||!!activeTurn()||!items.length;
            const imageBox=document.getElementById('ai-assistant-graphic-image');if(imageBox){imageBox.hidden=!selectedImage;const name=document.getElementById('ai-assistant-graphic-image-name'),description=document.getElementById('ai-assistant-graphic-image-description');if(name)name.textContent=selectedImage?.name||text('selectedImage');if(description)description.textContent=selectedImage?checkingModelKey===selectedModel().key?text('imageChecking'):imageAllowed()?text('imageAttached',{version:selectedImage.versionId.slice(0,8)}):text('imageUnsupported'):'';const remove=document.getElementById('ai-assistant-graphic-image-remove');if(remove instanceof view.HTMLButtonElement)remove.disabled=blocked;}
            const uploadBox=document.getElementById('ai-assistant-graphic-upload');if(uploadBox){uploadBox.hidden=!selectedUpload;const name=document.getElementById('ai-assistant-graphic-upload-name'),description=document.getElementById('ai-assistant-graphic-upload-description');if(name)name.textContent=selectedUpload?.filename||'';if(description)description.textContent=selectedUpload?text('uploadReady',{id:selectedUpload.id.slice(0,8),bytes:selectedUpload.size,hash:selectedUpload.sha256.slice(0,12)}):'';}
            const file=document.getElementById('ai-assistant-graphic-file');if(file instanceof view.HTMLInputElement){file.disabled=blocked||!config?.supports_graphics||!config?.graphics_capabilities?.can_edit;file.closest('.sn-ai-assistant-upload')?.toggleAttribute('hidden',!config?.supports_graphics||!config?.graphics_capabilities?.can_edit);const attach=document.getElementById('ai-assistant-attach');if(attach instanceof view.HTMLButtonElement)attach.disabled=file.disabled;}
        }
        /** @param {string} value @param {string} kind @param {string} turnId */
        function action(value,kind,turnId){const result=node('button','btn btn-secondary',value);result.type='button';result.dataset.assistantAction=kind;result.dataset.turnId=turnId;result.disabled=client.busy()||!!client.pending();return result;}
        /** @param {import('../docs/ai-assistant').GraphicAction} suggestion */
        function graphicAllowed(suggestion){const caps=config?.graphics_capabilities;if(!caps)return false;const name=suggestion.name;
            if(name==='request_graphic_image_edit')return config?.can_start_image_edits===true;
            if(name==='purge_graphic')return caps.can_purge;
            if(name==='review_graphic_version')return suggestion.arguments.state==='in_review'?caps.can_edit:caps.can_review;
            if(['add_graphic_comment','edit_graphic_comment','create_graphic_task','link_graphic_task'].includes(name))return caps.can_comment;
            return caps.can_edit;}
        /** @param {import('../docs/ai-assistant').AssistantTurn} item */
        function knownJobs(item){/** @type {Map<string,import('../docs/ai-assistant').GraphicImageEditJob>} */const found=new Map();
            for(const value of Object.values(item.facts))if(object(value)){if(imageJob(value.job))found.set(value.job.id,value.job);if(Array.isArray(value.jobs))for(const job of value.jobs)if(imageJob(job))found.set(job.id,job);}
            for(const result of item.review_result?.graphics_actions?.results||[])if(imageJob(result.result?.job))found.set(result.result.job.id,result.result.job);
            return found;}
        function hasImageWork(){return items.some(item=>[...knownJobs(item).values()].some(job=>!jobErrors.has(job.id)&&['queued','running','received'].includes((imageJobs.get(job.id)||job).state)));}
        /** @param {import('../docs/ai-assistant').AssistantTurn} item @param {HTMLElement} section */
        function renderJobs(item,section){for(const saved of knownJobs(item).values()){const job=imageJobs.get(saved.id)||saved,card=node('section','sn-ai-assistant-image-job');card.dataset.imageJob=job.id;
            card.append(node('strong','',text('imageJob',{id:job.id.slice(0,8)})+' · '+text('imageState.'+job.state)),node('small','',job.provider+' · '+job.model),node('p','',job.instruction));
            if(jobErrors.has(job.id)){card.append(node('p','sn-ai-assistant-error',text('imageJobUnavailable')));section.append(card);continue;}
            card.append(node('small','',job.usage_known?text('imageUsage',{tokens:job.tokens_used,reserved:job.reserved_tokens}):text('imageUnknownUsage',{reserved:job.reserved_tokens})));
            if(job.warnings.length)card.append(node('p','sn-ai-assistant-error',job.warnings.join(' · ')));
            if(job.error_code)card.append(node('p','sn-ai-assistant-error',text('error.'+(['uncertain','disabled','provider_changed','budget','provider','cancelled','conflict'].includes(job.error_code)?job.error_code:'generic'))));
            if(['ready','applied'].includes(job.state)&&job.output){const image=node('img','sn-ai-assistant-image-result');image.src='/api/v1/projects/'+projectId+'/graphics/image-edits/'+job.id+'/preview';image.alt=text('imageResult');image.loading='lazy';card.append(image);}
            if(job.state==='ready'&&!job.applied_version_id){const approve=action(text('applyImage'),'apply-image',item.id);approve.dataset.jobId=job.id;approve.disabled=approve.disabled||!config?.graphics_capabilities?.can_edit;card.append(approve);}
            if(job.applied_version_id)card.append(node('small','',text('imageApplied',{version:job.applied_version_id.slice(0,8)})));
            section.append(card);}}
        function render(){
            const oldTop=messages.scrollTop,nearEnd=messages.scrollHeight-messages.clientHeight-oldTop<70;
            messages.replaceChildren();
            for(const item of [...items].reverse()){
                const section=node('section','sn-ai-assistant-turn');section.dataset.assistantTurn=item.id;
                section.append(node('p','sn-ai-assistant-bubble sn-ai-assistant-human',item.message));
                if(item.answer!==null)section.append(node('p','sn-ai-assistant-bubble sn-ai-assistant-answer',item.answer));
                const footer=node('div','sn-ai-assistant-receipt');footer.append(node('span','',text('state.'+item.state)));
                if(item.calls_used)footer.append(node('span','',text('usage',{calls:item.calls_used,tokens:item.usage_known?item.tokens_used:text('unknownUsage')})));
                if(item.error_code)footer.append(node('span','sn-ai-assistant-error',text('error.'+(errorCodes.includes(item.error_code)?item.error_code:'generic'))));
                if(['queued','running','uncertain'].includes(item.state))footer.append(action(text('cancel'),'cancel',item.id));
                section.append(footer);
                if(item.proposals.length){const proposals=node('details','sn-ai-assistant-suggestions');proposals.append(node('summary','',text('proposals',{count:item.proposals.length})));
                    const evidence=new Map();for(const value of Object.values(item.facts))if(object(value)&&Array.isArray(value.dialogues))for(const row of value.dialogues)if(object(row)&&typeof row.id==='number')evidence.set(row.id,row);
                    const appliedIndexes=new Set(item.review_result?.changes?.proposal_indexes||[]);
                    item.proposals.forEach((suggestion,index)=>{const row=node('div','sn-ai-assistant-suggestion'),label=node('label'),check=node('input');check.type='checkbox';check.checked=!appliedIndexes.has(index);check.disabled=appliedIndexes.has(index)||!config?.can_apply;check.dataset.proposalIndex=String(index);label.append(check,node('strong','',text('dialogue',{id:suggestion.entry_id})));row.append(label);
                        const comparison=node('div','sn-ai-assistant-comparison'),old=node('div'),next=node('div');old.append(node('small','',text('before')),node('p','',typeof evidence.get(suggestion.entry_id)?.target_text==='string'?evidence.get(suggestion.entry_id).target_text:''));next.append(node('small','',text('after')),node('p','',suggestion.target_text));comparison.append(old,next);row.append(comparison,node('small','',suggestion.rationale));proposals.append(row);});
                    if(config?.supports_apply&&config.can_apply){const apply=action(text('applyChanges'),'apply',item.id);apply.disabled=apply.disabled||appliedIndexes.size===item.proposals.length;proposals.append(apply);}proposals.addEventListener('toggle',()=>{if(proposals.open)proposals.scrollIntoView({block:'nearest'});});
                    section.append(proposals);}
                if(item.tag_suggestions.length){const suggestions=node('details','sn-ai-assistant-suggestions');suggestions.append(node('summary','',text('tags',{count:item.tag_suggestions.length})));
                    const catalogue=item.facts.tag_catalog;const names=new Map();if(object(catalogue)&&Array.isArray(catalogue.tags))for(const tag of catalogue.tags)if(object(tag)&&typeof tag.id==='string'&&typeof tag.name==='string')names.set(tag.id,tag.name);
                    for(const suggestion of item.tag_suggestions){const row=node('p','sn-ai-assistant-suggestion',text('dialogue',{id:suggestion.entry_id})+' · '+suggestion.tag_ids.map(id=>names.get(id)||'#'+id).join(', '));suggestions.append(row);}
                    const applied=!!item.review_result?.tags?.every(result=>result.state==='applied');const button=action(text(applied?'tagsApplied':'applyTags'),'tags',item.id);button.disabled=button.disabled||applied;suggestions.append(button);section.append(suggestions);}
                if(item.graphics_actions.length){const suggestions=node('details','sn-ai-assistant-suggestions');suggestions.append(node('summary','',text('graphicActions',{count:item.graphics_actions.length})));
                    const evidence=new Map();for(const value of Object.values(item.facts))if(object(value)){if(object(value.graphic)&&id(value.graphic.id))evidence.set(value.graphic.id,value.graphic);if(Array.isArray(value.graphics))for(const row of value.graphics)if(object(row)&&id(row.id))evidence.set(row.id,row);}
                    const applied=new Set(item.review_result?.graphics_actions?.action_indexes||[]),retired=new Set(item.review_result?.graphics_actions?.retired_indexes||[]);
                    item.graphics_actions.forEach((suggestion,index)=>{const args=suggestion.arguments,row=node('div','sn-ai-assistant-suggestion'),label=node('label'),check=node('input'),saved=evidence.get(args.graphic_id);check.type='checkbox';check.checked=!applied.has(index)&&!retired.has(index)&&graphicAllowed(suggestion);check.disabled=applied.has(index)||retired.has(index)||!graphicAllowed(suggestion);check.dataset.graphicActionIndex=String(index);label.append(check,node('strong','',text('graphicAction.'+suggestion.name)));row.append(label,node('small','',typeof saved?.name==='string'?saved.name:text('projectGraphics')));
                        if(suggestion.name==='update_graphic_text'){const comparison=node('div','sn-ai-assistant-comparison'),before=node('div'),after=node('div');before.append(node('small','',text('before')),node('p','',object(saved?.localization)&&typeof saved.localization.target_text==='string'?saved.localization.target_text:''));after.append(node('small','',text('after')),node('p','',typeof args.target_text==='string'?args.target_text:''));comparison.append(before,after);row.append(comparison);}
                        else {const detail=node('dl','sn-ai-assistant-action-fields');const shown=suggestion.name==='update_graphic_metadata'&&object(args.changes)?args.changes:args;for(const [key,value] of Object.entries(shown)){if(key.startsWith('expected_')||['graphic_id','version_id','source_version_id','upload_id','job_id','confirm'].includes(key))continue;detail.append(node('dt','',text('graphicField.'+key)),node('dd','',typeof value==='string'?value:JSON.stringify(value)));}row.append(detail);}
                        row.append(node('small','',suggestion.rationale));if(applied.has(index))row.append(node('small','',text('graphicActionApplied')));if(retired.has(index))row.append(node('small','sn-ai-assistant-error',text('graphicActionRetired')));
                        const technical=node('details','sn-ai-assistant-evidence');technical.append(node('summary','',text('actionDetails')),node('pre','',JSON.stringify({name:suggestion.name,arguments:args},null,2)));row.append(technical);suggestions.append(row);});
                    if(item.graphics_actions.some(value=>value.name==='request_graphic_image_edit')){const label=node('label','sn-ai-assistant-cost'),check=node('input');check.type='checkbox';check.dataset.imageCost='true';label.append(check,node('span','',text('imageCost')));suggestions.append(label);}
                    if(config?.can_apply_graphics){const apply=action(text('applyGraphicActions'),'apply-graphics',item.id);apply.disabled=apply.disabled||!item.graphics_actions.some((value,index)=>graphicAllowed(value)&&!applied.has(index)&&!retired.has(index));suggestions.append(apply);}section.append(suggestions);}
                renderJobs(item,section);
                if(Object.values(item.facts).some(value=>object(value)&&value.unavailable_code==='module_forbidden'))section.append(node('p','sn-ai-assistant-receipt',text('moduleUnavailable')));
                if(Object.keys(item.facts).length){const facts=node('details','sn-ai-assistant-evidence');facts.append(node('summary','',text('evidence')));const detail=item.facts.dialogue_details;
                    if(object(detail)&&Array.isArray(detail.dialogues)){
                        for(const row of detail.dialogues){
                            if(!object(row)||typeof row.source_text!=='string')continue;
                            const label=node('strong','',text('dialogue',{id:String(row.unit_id??row.id)}));
                            facts.append(label,node('p','',row.source_text));
                        }
                    }
                    const raw=node('details','sn-ai-technical');
                    raw.append(node('summary','',text('technicalData')),node('pre','',JSON.stringify(item.facts,null,2)));
                    facts.append(raw);section.append(facts);}
                messages.append(section);
            }
            if(!items.length)messages.append(node('p','sn-ai-assistant-empty',text('empty')));
            messages.scrollTop=nearEnd?messages.scrollHeight:oldTop;controls();
        }
        /** @param {HTMLInputElement} field @param {string[]} [ids] */
        function suggestModels(field,ids){
            if(field.list){field.list.remove();field.removeAttribute('list');}
            if(!Array.isArray(ids)||!ids.length)return;
            const list=document.createElement('datalist');
            list.id=field.id+'-suggestions';
            for(const id of new Set(ids)){
                if(typeof id!=='string'||!id.trim()||id.length>200)continue;
                const option=document.createElement('option');option.value=id;list.append(option);
            }
            if(list.childElementCount){field.after(list);field.setAttribute('list',list.id);}
        }
        function chooser(){
            if(!config)return;
            const chosen=selectionInitialized?provider.value||unavailableProvider:config.defaults?.provider||provider.value;provider.replaceChildren();
            if(!selectionInitialized){model.value=config.defaults?.model||'';selectionInitialized=true;}
            for(const item of config.providers)provider.append(new view.Option(item.name||item.id,item.id));
            if(config.providers.some(item=>item.id===chosen)){provider.value=chosen;unavailableProvider='';}
            else if(chosen){unavailableProvider=chosen;const unavailable=new view.Option(text('providerUnavailable'),'');unavailable.disabled=true;provider.prepend(unavailable);provider.value='';}
            const selected=config.providers.find(item=>item.id===provider.value);model.placeholder=selected?.model_default||text('providerModel');
            suggestModels(model,selected?.model_editable?selected.model_suggestions:undefined);
            controls();
        }
        function stop(){if(timer!==null)view.clearTimeout(timer);timer=null;}
        function schedule(){stop();const current=activeTurn();if(opened&&!disposed&&!document.hidden&&(current&&current.state!=='uncertain'||hasImageWork()))timer=view.setTimeout(()=>void refresh(false),delay);}
        /** @param {number} token */
        async function refreshJobs(token){const wanted=new Map();for(const item of items)for(const [key,value] of knownJobs(item))wanted.set(key,value);
            // Bound concurrent reads to the ten newest job cards. Unknown paid
            // outcomes never trigger a new editing request or automatic retry.
            const values=[...wanted.values()].slice(0,10);await Promise.all(values.map(async saved=>{try{const result=await api.request('/api/v1/projects/'+projectId+'/graphics/image-edits/'+saved.id);if(token!==generation||disposed||!opened)return;if(!object(result)||result.success!==true||!imageJob(result.job)||result.job.id!==saved.id||result.job.project_id!==projectId||result.job.graphic_id!==saved.graphic_id)throw new Error('Invalid private image editing job');imageJobs.set(saved.id,result.job);jobErrors.delete(saved.id);}catch{if(token===generation){jobErrors.set(saved.id,'unavailable');imageJobs.delete(saved.id);}}}));}
        async function refresh(loadConfig=true){
            if(disposed||!opened)return;if(reading){refreshAgain=true;return new Promise(resolve=>refreshWaiters.push(()=>resolve(undefined)));}reading=true;stop();const token=generation;
            try{
                if(loadConfig){const value=await api.request(base+'/config');if(!configuration(value))throw new Error('Invalid assistant configuration');if(token!==generation)return;acceptConfiguration(value);}
                const result=await api.request(base+'/turns?limit=10&offset=0');if(!object(result)||result.success!==true||!Array.isArray(result.items)||!result.items.every(turn)||!count(result.total))throw new Error('Invalid assistant turns');
                if(token!==generation)return;if(!config?.supports_graphics){items=items.filter(item=>!item.graphics_actions.length&&!['selected_graphic','selected_graphic_upload','list_graphics','graphic_details'].some(key=>key in item.facts));imageJobs.clear();jobErrors.clear();}const byId=new Map((loadConfig?[]:items).map(item=>[item.id,item]));for(const item of result.items)byId.set(item.id,item);items=[...byId.values()].sort((a,b)=>b.created_at-a.created_at||b.id.localeCompare(a.id));total=result.total;offset=Math.max(10,items.length);
                if(config?.supports_graphics)await refreshJobs(token);if(token!==generation)return;
                const signature=items.map(item=>item.id+':'+item.state+':'+item.calls_used).join(',')+'|'+[...imageJobs.values()].map(job=>job.id+':'+job.state+':'+job.revision).join(',');
                if(!loadConfig&&signature!==lastSignature){const value=await api.request(base+'/config');if(!configuration(value))throw new Error('Invalid assistant configuration');if(token!==generation)return;acceptConfiguration(value);}
                delay=signature===lastSignature?Math.min(delay*2,8000):2000;lastSignature=signature;
                showStatus(config?.enabled?'':'disabled');render();
                for(const item of items)await navigationOwner.observe(item,()=>token===generation&&!disposed&&opened&&canAccess&&config?.enabled===true&&config.can_chat===true);
            }catch(error){if(token===generation){if(object(error)&&['forbidden','sign_in_required','disabled'].includes(String(error.code))){config=null;cost.checked=false;items=[];imageJobs.clear();jobErrors.clear();navigationOwner.clear();localCreations.clear();render();showStatus('loadFailed');}else showStatus('readUnavailable');}}
            finally{reading=false;if(refreshAgain&&opened&&!disposed){refreshAgain=false;void refresh(true);}else{refreshAgain=false;for(const resolve of refreshWaiters.splice(0))resolve();schedule();}}
        }
        /** @param {import('../docs/ai-assistant').AssistantCommand} [command] */
        async function execute(command){
            let requestCommand;try{requestCommand=command||client.pending();}catch{showStatus('sendFailed');return false;}
            const creation=requestCommand?.path===base+'/turns',ticket=generation,operation=String(requestCommand?.body.operation_id||'');
            if(command&&creation){localCreations.set(operation,ticket);navigationIssue='';}
            try{const request=client.run(command);controls();const result=await request;
                if(result.turn&&turn(result.turn)){const admitted=result.turn;if(creation&&localCreations.get(operation)===generation&&ticket===generation&&opened&&!disposed&&admitted.project_id===projectId){navigationOwner.admit(admitted.id);localCreations.delete(operation);}items=[admitted,...items.filter(item=>item.id!==admitted.id)];message.value='';selectedImage=null;selectedUpload=null;}
                if(Number.isSafeInteger(result.deleted)){items=[];total=0;offset=0;imageJobs.clear();jobErrors.clear();navigationOwner.clear();localCreations.clear();}
                const conflicts=Array.isArray(result.results)&&result.results.some(item=>object(item)&&item.state==='conflict');
                showStatus('');
                await refresh(true);
                if(conflicts)showStatus('reviewConflict');
                return true;
            }catch(error){const code=object(error)&&typeof error.code==='string'?error.code:'',pending=client.pending();if(creation&&!pending)localCreations.delete(operation);showStatus(pending?'pending':errorCodes.includes(code)?'error.'+code:'sendFailed');return false;}
            finally{render();schedule();}
        }
        /** @param {string} [quickAction] */
        async function send(quickAction){if(!canAccess||!config?.can_chat||!config?.enabled||!costApproved()||!message.value.trim()||staging||preparing||activeTurn()||client.busy()||client.pending()||selectedImage&&!imageAllowed())return;
            const token=generation,body={operation_id:view.crypto.randomUUID().replaceAll('-',''),message:message.value.trim(),provider:provider.value,model:model.value.trim(),confirm_cost:true,period:weeklyPeriod(),...(quickAction?{quick_action:quickAction}:{}),...(selectedImage?{graphic_image:{graphic_id:selectedImage.graphicId,version_id:selectedImage.versionId}}:{}),...(selectedUpload?{graphic_upload:{upload_id:selectedUpload.id}}:{})};
            preparing=true;controls();
            try{const selected=await selectedDialogue?.();if(token!==generation||disposed||!opened||!config?.enabled||!config?.can_chat)return;
                const context=selected&&id(selected.document_id)&&count(selected.entry_id)&&selected.entry_id>0?{selected_dialogue:{document_id:selected.document_id,entry_id:selected.entry_id}}:{};
                await execute({path:base+'/turns',body:{...body,...context}});
            }catch{showStatus('sendFailed');}finally{preparing=false;controls();}}
        async function older(){if(reading||items.length>=total)return;reading=true;try{const result=await api.request(base+'/turns?limit=10&offset='+offset);if(!object(result)||!Array.isArray(result.items)||!result.items.every(turn)||!count(result.total))throw new Error();const ids=new Set(items.map(item=>item.id));items.push(...result.items.filter(item=>!ids.has(item.id)));total=result.total;offset+=result.items.length;render();}catch{showStatus('loadFailed');}finally{reading=false;if(refreshAgain&&opened){refreshAgain=false;void refresh(true);}else schedule();}}
        function close(){opened=false;panel.hidden=true;navigationOwner.clear();localCreations.clear();navigationIssue='';const quota=document.getElementById('ai-assistant-quota');if(quota instanceof view.HTMLDetailsElement)quota.open=false;generation++;stop();stopModelLookup();const button=document.getElementById('ai-assistant-toggle');button?.setAttribute('aria-expanded','false');button?.focus();}
        async function open(){if(disposed)return;navigationOwner.clear();localCreations.clear();opened=true;panel.hidden=false;generation++;renderShortcuts();document.getElementById('ai-assistant-toggle')?.setAttribute('aria-expanded','true');document.dispatchEvent(new view.CustomEvent('editor:assistant-opened'));await refresh();if(opened)message.focus();}
        listen(element('form'),'submit',event=>{event.preventDefault();const kind=message.dataset.quickAction;delete message.dataset.quickAction;void send(kind);});
        listen(message,'input',()=>{delete message.dataset.quickAction;controls();});listen(cost,'change',controls);listen(provider,'change',()=>{model.value='';resolvedModelKey='';chooser();scheduleModelLookup();});
        listen(model,'input',()=>{scheduleModelLookup();});
        const removeImage=document.getElementById('ai-assistant-graphic-image-remove');if(removeImage)listen(removeImage,'click',()=>{if(client.busy()||client.pending())return;selectedImage=null;controls();});
        const removeUpload=document.getElementById('ai-assistant-graphic-upload-remove');if(removeUpload)listen(removeUpload,'click',()=>{if(staging||client.busy()||client.pending())return;selectedUpload=null;controls();});
        const fileInput=document.getElementById('ai-assistant-graphic-file');if(fileInput instanceof view.HTMLInputElement)listen(fileInput,'change',()=>{void(async()=>{const file=fileInput.files?.[0];if(!file||staging||client.busy()||client.pending()||!config?.graphics_capabilities?.can_edit)return;const state=document.getElementById('ai-assistant-upload-status');
            if(file.size<=0||file.size>32*1024*1024||!['image/png','image/jpeg'].includes(file.type)){if(state)state.textContent=text('uploadInvalid');fileInput.value='';return;}
            staging=true;controls();if(state)state.textContent=text('uploadPreparing');const data=new view.FormData();data.set('operation_id',view.crypto.randomUUID().replaceAll('-',''));data.set('file',file,file.name);
            try{const result=await api.request('/api/v1/projects/'+projectId+'/graphics/uploads',{method:'POST',body:data});if(!upload(result)||result.state!=='ready'||result.total_bytes!==file.size)throw new Error('Invalid private graphic upload');selectedUpload={id:result.upload_id,filename:file.name.slice(0,300),size:result.total_bytes,sha256:result.sha256,expiresAt:result.expires_at};delete message.dataset.quickAction;if(state)state.textContent='';}
            catch{if(state)state.textContent=text('uploadFailed');}finally{staging=false;fileInput.value='';controls();}})();});
        const attach=document.getElementById('ai-assistant-attach');if(attach)listen(attach,'click',()=>{if(fileInput instanceof view.HTMLInputElement&&!fileInput.disabled)fileInput.click();});
        const shortcutOptions=document.getElementById('ai-assistant-options'),shortcutOpen=document.getElementById('ai-assistant-shortcut-open');if(shortcutOptions instanceof view.HTMLDetailsElement&&shortcutOpen){listen(shortcutOpen,'click',()=>{shortcutOptions.open=true;shortcutOpen.setAttribute('aria-expanded','true');const first=panel.querySelector('[data-shortcut-action="edit"]')||document.getElementById('ai-assistant-shortcut-new');if(first instanceof view.HTMLElement)first.focus();});listen(shortcutOptions,'toggle',()=>shortcutOpen.setAttribute('aria-expanded',String(shortcutOptions.open)));}
        const shortcutNew=document.getElementById('ai-assistant-shortcut-new');if(shortcutNew)listen(shortcutNew,'click',()=>editShortcut());
        const shortcutCancel=document.getElementById('ai-assistant-shortcut-cancel');if(shortcutCancel)listen(shortcutCancel,'click',()=>{if(shortcutForm)shortcutForm.hidden=true;editingShortcut='';});
        if(shortcutForm)listen(shortcutForm,'submit',event=>{event.preventDefault();if(!shortcuts||!shortcutName||!shortcutPrompt||!shortcutForm.reportValidity())return;try{shortcuts.save({id:editingShortcut||view.crypto.randomUUID().replaceAll('-',''),name:shortcutName.value,prompt:shortcutPrompt.value});shortcutForm.hidden=true;editingShortcut='';if(shortcutStatus)shortcutStatus.textContent=text('shortcutSaved');renderShortcuts();controls();}catch{shortcutFailure();}});
        const shortcutList=document.getElementById('ai-assistant-shortcut-list');if(shortcutList)listen(shortcutList,'click',event=>{const button=event.target instanceof view.Element?event.target.closest('[data-shortcut-action]'):null;if(!(button instanceof view.HTMLButtonElement)||!shortcuts)return;try{const value=shortcuts.list().find(row=>row.id===button.dataset.shortcutId);if(!value)return;if(button.dataset.shortcutAction==='edit')editShortcut(value);else if(button.dataset.shortcutAction==='delete'){shortcuts.remove(value.id);if(editingShortcut===value.id&&shortcutForm){shortcutForm.hidden=true;editingShortcut='';}renderShortcuts();controls();}}catch{shortcutFailure();}});
        for(const container of [document.getElementById('ai-assistant-custom-quick'),document.getElementById('ai-assistant-builtin-quick')])if(container)listen(container,'click',event=>{const button=event.target instanceof view.Element?event.target.closest('[data-shortcut-use]'):null;if(!(button instanceof view.HTMLButtonElement)||button.disabled||staging||preparing||activeTurn()||client.busy()||client.pending())return;let values=defaultShortcuts();try{if(shortcuts)values=shortcuts.list();}catch{shortcutFailure();}const value=values.find(row=>row.id===button.dataset.shortcutUse);if(!value)return;message.value=value.prompt;delete message.dataset.quickAction;if(value.quickAction){selectedImage=null;selectedUpload=null;message.dataset.quickAction=value.quickAction;}controls();message.focus();});
        listen(view,'storage',event=>{if(event instanceof view.StorageEvent&&event.storageArea===shortcutsStorage&&(event.key===shortcutsKey||event.key===null)){renderShortcuts();controls();}});
        listen(document,'editor:assistant-graphic-image',event=>{void(async()=>{if(!(event instanceof view.CustomEvent)||!object(event.detail)||!id(event.detail.graphicId)||!id(event.detail.versionId)||typeof event.detail.name!=='string'||event.detail.name.length>300||!canAccess)return;
            await open();if(!opened||!config?.supports_graphics||preparing||activeTurn()||client.busy()||client.pending()){showStatus('imageUnavailable');return;}
            selectedImage={graphicId:event.detail.graphicId,versionId:event.detail.versionId,name:event.detail.name};delete message.dataset.quickAction;if(!message.value.trim())message.value=text('imageMessage');
            const chosen=config.providers.find(item=>item.id===provider.value),capable=chosen?.image_input?chosen:config.providers.find(item=>item.image_input!==null);if(capable&&!model.value.trim()&&capable.id!==provider.value){provider.value=capable.id;chooser();}scheduleModelLookup();controls();message.focus();})();});
        listen(element('close'),'click',close);listen(element('retry'),'click',()=>void execute());listen(element('older'),'click',()=>void older());
        listen(element('clear'),'click',()=>{void(async()=>{if(control('clear').disabled||!await view.ScriptNekoDialogs.confirm(text('clearConfirm'),{tone:'warning'}))return;await execute({path:base+'/history/clear',body:{operation_id:view.crypto.randomUUID().replaceAll('-','')}});})();});
        listen(messages,'click',async event=>{const button=event.target instanceof view.Element?event.target.closest('[data-assistant-action]'):null;if(!(button instanceof view.HTMLButtonElement)||button.disabled)return;const action=button.dataset.assistantAction,id=button.dataset.turnId;if(!action||!['cancel','tags','apply','apply-graphics','apply-image'].includes(action)||!id)return;
            if(action==='apply-image'){const jobId=button.dataset.jobId,job=jobId?imageJobs.get(jobId):null;if(!jobId||!job||job.state!=='ready'||jobErrors.has(jobId)||!config?.graphics_capabilities?.can_edit)return;const ticket=generation;if(!await view.ScriptNekoDialogs.confirm(text('confirmImageApply'),{tone:'warning'})||ticket!==generation||!opened||!config?.enabled)return;const saved=await execute({path:base+'/turns/'+id+'/image-edits/'+jobId+'/apply',body:{operation_id:view.crypto.randomUUID().replaceAll('-',''),confirm:true}});if(saved){document.dispatchEvent(new view.CustomEvent('v3:graphics-changed'));showStatus('imageAppliedStatus');}return;}
            if(action==='apply-graphics'){const current=items.find(item=>item.id===id);if(!current||!config?.can_apply_graphics)return;const container=button.closest('.sn-ai-assistant-turn'),indexes=[...(container?.querySelectorAll('[data-graphic-action-index]:checked')||[])].map(node=>Number(/** @type {HTMLElement} */(node).dataset.graphicActionIndex));if(!indexes.length){showStatus('selectChanges');return;}const paid=indexes.some(index=>current.graphics_actions[index]?.name==='request_graphic_image_edit'),approved=container?.querySelector('[data-image-cost]');if(paid&&(!(approved instanceof view.HTMLInputElement)||!approved.checked)){showStatus('imageCostRequired');return;}
                const ticket=generation;if(!await root.ScriptNekoDialogs.confirm(text('confirmGraphicApply',{count:indexes.length}),{tone:'warning'})||ticket!==generation||!opened||!config?.enabled)return;
                const saved=await execute({path:base+'/turns/'+id+'/apply-graphics',body:{operation_id:view.crypto.randomUUID().replaceAll('-',''),action_indexes:indexes,confirm:true,...(paid?{confirm_cost:true}:{})}});if(saved){document.dispatchEvent(new view.CustomEvent('v3:graphics-changed'));showStatus('graphicChangesApplied');}return;}
            if(action==='apply'){const current=items.find(item=>item.id===id);if(!current||!config?.can_apply)return;const indexes=[...(button.closest('.sn-ai-assistant-turn')?.querySelectorAll('[data-proposal-index]:checked')||[])].map(node=>Number(/** @type {HTMLElement} */(node).dataset.proposalIndex));if(!indexes.length){showStatus('selectChanges');return;}
                const ticket=generation;if(!await root.ScriptNekoDialogs.confirm(text('confirmApply',{count:indexes.length}),{tone:'warning'})||ticket!==generation||!opened||!config?.enabled)return;
                const saved=await execute({path:base+'/turns/'+id+'/apply',body:{operation_id:view.crypto.randomUUID().replaceAll('-',''),proposal_indexes:indexes,confirm:true}});if(saved)showStatus('changesApplied');return;}
            void execute({path:base+'/turns/'+id+'/'+action,body:{operation_id:view.crypto.randomUUID().replaceAll('-','')}});});
        listen(document,'visibilitychange',()=>{if(document.hidden)stop();else if(opened)void refresh(false);});listen(document,'keydown',event=>{if(opened&&event instanceof view.KeyboardEvent&&event.key==='Escape'){event.preventDefault();const quota=document.getElementById('ai-assistant-quota');if(quota instanceof view.HTMLDetailsElement&&quota.open){quota.open=false;quota.querySelector('summary')?.focus();}else close();}});listen(document,'click',event=>{const quota=document.getElementById('ai-assistant-quota');if(quota instanceof view.HTMLDetailsElement&&quota.open&&event.target instanceof view.Node&&!quota.contains(event.target))quota.open=false;});listen(document,'i18n:changed',()=>{showStatus(statusKey);if(config)chooser();renderShortcuts();render();});
        listen(view,'ai-assistant:enabled',event=>{const enabled=event instanceof view.CustomEvent&&event.detail===true;const button=document.getElementById('ai-assistant-toggle');if(button)button.hidden=!enabled||!canAccess;if(config)config.enabled=enabled;if(!enabled)close();controls();});
        listen(view,'graphics:changed',event=>{if(event instanceof view.CustomEvent&&object(event.detail)&&event.detail.project_id===projectId&&opened)void refresh(true);});
        return Object.freeze({open,close,toggle:()=>opened?close():void open(),refresh:()=>refresh(),dispose:()=>{disposed=true;generation++;close();for(const remove of listeners)remove();}});
    }
    /** @type {WeakMap<Document,import('../docs/ai-assistant').AssistantController>} */const instances=new WeakMap();
    function init(){const document=root.document,bootstrap=document.getElementById('scriptneko-editor-bootstrap'),button=document.getElementById('ai-assistant-toggle');if(!bootstrap||!button||!document.getElementById('ai-assistant-panel'))return null;
        if(instances.has(document))return instances.get(document)||null;
        const config=JSON.parse(bootstrap.textContent||'{}'),scope=root.ScriptNekoBrowserScope.account(document);
        const owner=create({document,window:root,api:root.scriptNekoApi,projectId:config.PROJECT_ID,canAccess:config.AI_CHAT_ALLOWED===true,storage:root.sessionStorage,storageKey:root.ScriptNekoBrowserScope.key(scope,'ai-assistant-'+config.PROJECT_ID,1),shortcutsStorage:root.localStorage,shortcutsKey:root.ScriptNekoBrowserScope.key(scope,'ai-assistant-shortcuts',1),selectedDialogue:()=>{
            /** @type {import('../docs/ai-assistant').SelectedDialogue|null|Promise<import('../docs/ai-assistant').SelectedDialogue|null>} */let selection=null;
            /** @type {import('../docs/ai-assistant').AssistantSelectionRequest} */const detail={project_id:config.PROJECT_ID,respond:value=>{selection=value;}};
            document.dispatchEvent(new root.CustomEvent('editor:assistant-selection-request',{detail}));return selection;
        },navigate:(navigation,current)=>{
            /** @type {import('../docs/ai-assistant').AssistantNavigationResult|Promise<import('../docs/ai-assistant').AssistantNavigationResult>} */let result={success:false,code:'unavailable'};
            /** @type {import('../docs/ai-assistant').AssistantNavigationRequest} */const detail={project_id:config.PROJECT_ID,navigation,current,respond:value=>{result=value;}};
            document.dispatchEvent(new root.CustomEvent('editor:assistant-navigation-request',{detail}));return Promise.resolve(result);
        },t:(key,values)=>root.I18N.t(key,values)});
        button.addEventListener('click',owner.toggle);root.addEventListener('pagehide',owner.close);
        const presenter=Object.freeze({...owner,dispose:()=>{button.removeEventListener('click',owner.toggle);root.removeEventListener('pagehide',owner.close);owner.dispose();instances.delete(document);}});instances.set(document,presenter);return presenter;}
    const exports=Object.freeze({weeklyPeriod,shortcutStore,commandClient,navigation,navigationGate,create,init});
    if(typeof module!=='undefined'&&module.exports)module.exports=exports;else{root.ScriptNekoAiAssistant=exports;if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',init,{once:true});else init();}
})(/** @type {Window & typeof globalThis & import('../docs/ai-assistant').AssistantRuntime} */(globalThis));
