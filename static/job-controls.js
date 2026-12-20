/* Existing job commands. Persist before POST; replay never resolves a newer job. */
(function(root) {
    'use strict';
    const Store=typeof module!=='undefined'?require('./scoped-draft-store.js'):root.ScriptNekoDraftStore;
    const actions=['pause','resume','cancel'];
    const submission=command=>['create','reset'].includes(command?.action);
    const problem=code=>Object.assign(new Error(code),{code});
    const revision=value=>Number.isSafeInteger(value)&&value>=0&&value<Number.MAX_SAFE_INTEGER;
    const fields=(value,names)=>Store.object(value)&&Object.keys(value).sort().join(',')===names;
    const project=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    const unicode=value=>typeof value==='string'&&!/[\uD800-\uDFFF]/u.test(value);
    const fileKey=value=>unicode(value)&&[...value].length>=1&&[...value].length<=1024&&
        !/[\\:\0]/.test(value)&&value.split('/').every(part=>part&&!['.','..'].includes(part));
    const destination=value=>fields(value,'file_key,project_id')&&project(value.project_id)&&fileKey(value.file_key);
    const slot=value=>JSON.stringify([value.project_id,value.file_key]);
    const copy=value=>JSON.parse(JSON.stringify(value));
    const valid=command=>{
        if(!Store.object(command)||typeof command.confirm_retry!=='boolean'||typeof command.operation_id!=='string'||!/^[A-Za-z0-9_-]{16,128}$/.test(command.operation_id))return false;
        if(submission(command))return project(command.project_id)&&fileKey(command.file_key)&&
            (command.action==='create'?command.previous_job_id===null&&command.revision===null:unicode(command.previous_job_id)&&[...command.previous_job_id].length>=1&&[...command.previous_job_id].length<=128&&revision(command.revision)&&command.confirm_retry)&&
            fields(command,'action,confirm_retry,file_key,operation_id,previous_job_id,project_id,revision');
        return typeof command.job_id==='string'&&/^[A-Za-z0-9_-]{1,128}$/.test(command.job_id)&&actions.includes(command.action)&&revision(command.revision)&&
            fields(command,'action,confirm_retry,job_id,operation_id,revision');
    };
    const validAttempt=value=>fields(value,'command,destination,kind,label')&&destination(value.destination)&&
        unicode(value.label)&&!!value.label&&valid(value.command)&&
        value.kind===(submission(value.command)?'job_submission':'job_control')&&
        (!submission(value.command)||(value.command.project_id===value.destination.project_id&&value.command.file_key===value.destination.file_key))&&
        new TextEncoder().encode(JSON.stringify(body(value.command))).length<=2048;
    const validRecords=records=>Store.object(records)&&Object.entries(records).every(([key,value])=>validAttempt(value)&&key===slot(value.destination));
    const account=scope=>Array.isArray(scope)&&scope.length===2&&scope.every(Store.text)&&/^[1-9][0-9]*$/.test(scope[1]);
    function body(command) {
        const {job_id,action,project_id,...rest}=command;
        return submission(command)?{...rest,action}:rest;
    }
    function createClient({api,storage,key,scope}) {
        const store=account(scope)?Store.create({storage,key,scope,validate:validRecords}):null;
        const readable=!!store?.durable();let records=store?.records||{};
        const running=new Map();
        function pending() {
            if(!readable||!validRecords(records)||['draft_changed','draft_invalid'].includes(store.problem()))throw problem('storage');
            return copy(records);
        }
        function save(key,attempt) {
            const next=pending();if(attempt)next[key]=copy(attempt);else delete next[key];
            if(attempt)records=next;
            if(!store.write(next))throw problem('storage');
            records=next;
        }
        async function execute(target,command,label) {
            if(!destination(target))throw problem('invalid_command');
            const key=slot(target);let attempt=pending()[key];
            if(!attempt) {
                if(!valid(command))throw problem('invalid_command');
                attempt={kind:submission(command)?'job_submission':'job_control',destination:copy(target),command:copy(command),label:label||target.file_key};
                if(!validAttempt(attempt))throw problem('invalid_command');
            }
            save(key,attempt);
            const current=attempt.command;
            const {job_id,action,project_id,...rest}=current;
            const body=submission(current)?{...rest,action}:rest;
            const url=submission(current)?'/api/v1/projects/'+encodeURIComponent(project_id)+'/translation-jobs':'/api/v1/jobs/'+encodeURIComponent(job_id)+'/'+action;
            // Credentials/availability may change after a lost ACK; retain every rejection.
            const result=await api.request(url,{method:'POST',json:body});
            if(submission(current)) {
                if(result?.success!==true||result.project_id!==project_id||result.file_key!==body.file_key||
                    result.operation_id!==body.operation_id||result.action!==action||result.previous_job_id!==body.previous_job_id||
                    result.previous_revision!==body.revision||typeof result.replayed!=='boolean'||
                    typeof result.job?.id!=='string'||!result.job.id||result.job.id===body.previous_job_id||
                    result.job.project_id!==project_id||!Store.text(result.job.document_id)||result.job.file_key!==body.file_key||result.job.state!=='queued'||!revision(result.job.revision))throw problem('invalid_response');
                save(key,null);return result;
            }
            const allowed=action==='resume'?['queued']:action==='pause'?['paused','running']:['cancelled','running'];
            if(result?.success!==true||result.job_id!==job_id||result.operation_id!==body.operation_id||
                result.previous_revision!==body.revision||result.action!==action||typeof result.replayed!=='boolean'||
                result.job?.id!==job_id||result.job.project_id!==target.project_id||!(result.job.document_id===null||Store.text(result.job.document_id))||!revision(result.job.revision)||result.job.revision<body.revision||
                !allowed.includes(result.job.state)||(result.job.state==='running'&&result.job.cancel_requested!==true)) {
                throw problem('invalid_response');
            }
            save(key,null);return result;
        }
        function run(target,command,label) {
            const key=destination(target)?slot(target):'';
            if(running.has(key))return running.get(key);
            const promise=execute(target,command,label).finally(()=>running.delete(key));running.set(key,promise);return promise;
        }
        function discard(key) {if(running.has(key))throw problem('busy');save(key,null);}
        return {pending,run,discard,slot,busy:key=>running.has(key)};
    }
    function createUI({api,storage,key,scope,document,t,confirm,alert,getDestination,refresh}) {
        const client=createClient({api,storage,key,scope}), active=new Set();
        const text=key=>t('jobControl.'+key);
        // Resolve replacements by literal file identity, not a detached row/button.
        function holdFocus(file, keepMenu=false) {
            const focused=document.activeElement, key=focused?.dataset.jobFile;
            if(!key||(file!==undefined&&file!==key))return ()=>{};
            const pendingAction=focused.dataset.jobPending;
            const pendingSlot=focused.dataset.jobSlot;
            const fallback=()=>document.getElementById('job-run-'+encodeURIComponent(key))||document.getElementById('job-menu-'+encodeURIComponent(key));
            const restore=root.ScriptNekoUI.holdActionFocus(focused,document.getElementById('projects-container'));
            return ()=>restore(()=>{
                if(pendingAction)return [...document.querySelectorAll('#job-control-pending button')].find(button=>button.dataset.jobSlot===pendingSlot&&button.dataset.jobPending===pendingAction)||fallback();
                if(focused.closest('.file-menu')){
                    const item=document.getElementById(focused.id);
                    return keepMenu&&item?.closest('.file-menu')?.matches(':popover-open')?item:document.getElementById('job-menu-'+encodeURIComponent(key));
                }
                return document.getElementById(focused.id)||fallback();
            });
        }
        function syncBusy() {
            document.querySelectorAll('[data-job-command]').forEach(button=>{button.disabled=active.has(button.dataset.jobFile);});
        }
        function panel() {
            let box=document.getElementById('job-control-pending');
            if(!box) {box=document.createElement('div');box.id='job-control-pending';box.className='job-control-pending';box.setAttribute('role','status');document.body.prepend(box);}
            const restore=box.contains(document.activeElement)?holdFocus():()=>{};
            try {
                syncBusy();box.replaceChildren();
                let commands;
                try {commands=client.pending();}
                catch {box.hidden=false;box.textContent=text('storage');return;}
                box.hidden=!Object.keys(commands).length;
                for(const [key,attempt] of Object.entries(commands)) {
                    const {label:file,command}=attempt;
                    const row=document.createElement('div');row.className='job-control-pending-row';
                    const label=document.createElement('p');label.textContent=file+' · '+text(command.action)+' — '+text('pending');row.append(label);
                    for(const [name,action] of [['retry',()=>run(file,command.action,undefined,key)],['discard',async()=>{
                        if(await confirm(text('discardConfirm')) && !active.has(file) && client.pending()[key]?.command.operation_id===command.operation_id) {
                            try {client.discard(key);panel();}catch {alert(text('storage'));}
                        }
                    }]]) {
                        const button=document.createElement('button');button.type='button';button.className='btn btn-secondary';button.dataset.jobFile=file;button.dataset.jobSlot=key;button.dataset.jobPending=name;button.textContent=text(name);button.disabled=active.has(file);button.onclick=action;row.append(button);
                    }
                    box.append(row);
                }
            } finally {restore();}
        }
        function hasPending(file) {try{const target=getDestination(file);return destination(target)&&!!client.pending()[slot(target)];}catch{return true;}}
        async function run(file,action,button,retrySlot) {
            if(active.has(file))return 'handled';
            const restore=holdFocus(file);
            active.add(file);if(button)button.disabled=true;panel();
            try {
                const commands=client.pending(),saved=retrySlot?commands[retrySlot]:null;
                // The pending panel owns its original destination, including after retirement/rename.
                const target=saved?.destination||getDestination(file);
                if(!destination(target)||retrySlot&&!saved)throw problem('invalid_command');
                const attempt=saved||commands[slot(target)];
                let command=attempt?.command;
                if(!command) {
                    const {project_id:projectId,file_key:fileKey}=target;
                    const response=await api.request('/api/v1/projects/'+encodeURIComponent(projectId)+'/translation-job?'+new URLSearchParams({file_key:fileKey}));
                    if(response?.success!==true||response.project_id!==projectId||response.file_key!==fileKey||!(response.job===null||Store.object(response.job)))throw problem('invalid_response');
                    const job=response.job;
                    if(job&&(typeof job.id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(job.id)||job.project_id!==projectId||!Store.text(job.document_id)||!revision(job.revision)||job.file_key!==fileKey))throw problem('invalid_response');
                    if(action==='start') {
                        if(job&&['queued','running'].includes(job.state)){await refresh();return 'handled';}
                        action=job&&['completed','cancelled'].includes(job.state)?'reset':'resume';
                    }
                    if(!job||action==='reset') {
                        if(!job&&!['resume','reset','create'].includes(action))return 'handled';
                        if(job&&!await confirm(text('costConfirm')))return 'handled';
                        command={project_id:projectId,file_key:fileKey,previous_job_id:job?.id??null,revision:job?.revision??null,
                            operation_id:api.operationId(),action:job?'reset':'create',confirm_retry:!!job};
                    } else {
                        const retry=action==='resume'&&['uncertain','failed'].includes(job.state);
                        if(retry&&!await confirm(text('costConfirm')))return 'handled';
                        command={job_id:job.id,revision:job.revision,operation_id:api.operationId(),action,confirm_retry:retry};
                    }
                }
                await client.run(target,command,attempt?.label||file);
                await refresh();
            } catch(error) {
                const code=['conflict','confirmation','storage'].includes(error.code)?error.code:hasPending(file)?'pending':'failed';
                alert(text(code));
            } finally {active.delete(file);if(button)button.disabled=false;panel();restore();}
            return 'handled';
        }
        panel();
        return {run,hasPending,busy:file=>active.has(file),panel,holdFocus};
    }
    if(typeof module!=='undefined')module.exports={createClient};
    else root.ScriptNekoJobControls=Object.freeze({createClient,createUI});
})(globalThis);
