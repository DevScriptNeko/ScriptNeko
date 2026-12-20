/* Queue pause owns one persisted command. A retry never reads a new scope. */
(function(root) {
    'use strict';
    const Store=typeof module!=='undefined'?require('./scoped-draft-store.js'):root.ScriptNekoDraftStore;
    const problem=code=>Object.assign(new Error(code),{code});
    const count=value=>Number.isSafeInteger(value)&&value>=0;
    const revision=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
    const fields=(value,names)=>Store.object(value)&&Object.keys(value).sort().join(',')===names;
    const project=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    const destination=command=>command.project_id??null;
    const valid=value=>fields(value,'command,expected,kind')&&value.kind==='queue_pause'&&
        (fields(value.command,'operation_id,revision')||fields(value.command,'operation_id,project_id,revision')&&project(value.command.project_id))&&revision(value.command.revision)&&
        typeof value.command.operation_id==='string'&&/^[A-Za-z0-9_-]{16,128}$/.test(value.command.operation_id)&&
        fields(value.expected,'count,pending_starts')&&count(value.expected.count)&&count(value.expected.pending_starts);
    const validRecords=records=>Store.object(records)&&Object.keys(records).every(slot=>slot==='pause'&&valid(records[slot]));
    const account=scope=>Array.isArray(scope)&&scope.length===2&&scope.every(Store.text)&&/^[1-9][0-9]*$/.test(scope[1]);
    const copy=value=>JSON.parse(JSON.stringify(value));
    function createClient({api,storage,key,scope}) {
        const store=account(scope)?Store.create({storage,key,scope,validate:validRecords}):null;
        const readable=!!store?.durable();let records=store?.records||{};
        let running=null,runningDestination=null;
        function pending() {
            if(!readable||!validRecords(records)||['draft_changed','draft_invalid'].includes(store.problem()))throw problem('storage');
            return records.pause?copy(records.pause):null;
        }
        function save(attempt) {
            pending();const next=attempt?{pause:copy(attempt)}:{};
            if(attempt)records=next; // Keep an unsent intent when storage is temporarily unavailable.
            if(!store.write(next))throw problem('storage');
            records=next;
        }
        async function execute(projectId) {
            let attempt=pending();
            if(!attempt) {
                const scope=await api.request('/api/v1/job-queue/pause-scope'+(projectId===undefined?'':'?project_id='+projectId));
                if(scope?.success!==true||scope.project_id!==(projectId??null)||!count(scope.count)||!revision(scope.revision)||!count(scope.pending_starts))throw problem('invalid_response');
                attempt={kind:'queue_pause',command:{revision:scope.revision,operation_id:api.operationId(),...(projectId===undefined?{}:{project_id:projectId})},expected:{count:scope.count,pending_starts:scope.pending_starts}};
                if(!valid(attempt))throw problem('invalid_command');
            }
            // Also compare-and-write on retry: a different writer must stop transport.
            save(attempt);
            const {command,expected}=attempt;
            // A later rejection cannot prove that an earlier request did not commit.
            const result=await api.request('/api/v1/job-queue/pause',{json:copy(command)});
            if(result?.success!==true||result.project_id!==destination(command)||result.operation_id!==command.operation_id||result.revision!==command.revision||
                typeof result.replayed!=='boolean'||result.affected!==expected.count||!count(result.paused)||
                !count(result.pause_requested)||result.paused+result.pause_requested!==result.affected||result.interrupted_starts!==expected.pending_starts)throw problem('invalid_response');
            save(null);return result;
        }
        function run(projectId) {
            try {
                if(projectId!==undefined&&!project(projectId))throw problem('invalid_command');
                const attempt=pending(),target=attempt?destination(attempt.command):projectId??null;
                if(projectId!==undefined&&target!==projectId)throw problem('scope_changed');
                if(running) {
                    if(projectId!==undefined&&runningDestination!==projectId)throw problem('scope_changed');
                    return running;
                }
                runningDestination=target;
                running=execute(projectId).finally(()=>{running=null;runningDestination=null;});return running;
            } catch(error) {return Promise.reject(error);}
        }
        function discard() {if(running)throw problem('busy');save(null);}
        return {run,pending,discard,busy:()=>!!running};
    }
    function createUI({api,storage,key,scope,document,t,confirm,alert,refresh,changed}) {
        const client=createClient({api,storage,key,scope});let active=false;
        const text=key=>t('queueControl.'+key);
        const globalButton=document.getElementById('global-start-stop-btn');
        const hold=control=>root.ScriptNekoUI.holdActionFocus(control,globalButton?.parentElement);
        function hasPending(projectId) {try {const attempt=client.pending();return !!attempt&&(projectId===undefined||destination(attempt.command)===projectId);}catch{return true;}}
        function panel() {
            let box=document.getElementById('queue-control-pending');
            if(!box) {box=document.createElement('div');box.id='queue-control-pending';box.className='job-control-pending';box.setAttribute('role','status');(document.querySelector('.v3-main')||document.body).prepend(box);}
            const focused=box.querySelector('button:focus'),action=focused?.dataset.queueAction;
            const restore=hold(focused);
            try {
                box.replaceChildren();box.hidden=!hasPending();
                if(box.hidden)return;
                try {client.pending();}catch {box.textContent=t('jobControl.storage');return;}
                const row=document.createElement('div');row.className='job-control-pending-row';
                const label=document.createElement('p'),projectId=destination(client.pending().command);
                const name=projectId===null?t('queueStart.globalScope'):t('queueStart.projectScope')+': '+(document.querySelector(`[data-project-id="${projectId}"] .project-name`)?.textContent||projectId);
                label.textContent=text('pending')+' · '+name;row.append(label);
                for(const [name,action] of [['retry',run],['discard',async()=>{
                    const expected=client.pending()?.command.operation_id;
                    if(await confirm(text('discardConfirm')) && !active && expected===client.pending()?.command.operation_id) {
                        try {client.discard();panel();changed();}
                        catch {alert(t('jobControl.storage'));}
                    }
                }]]) {
                    const button=document.createElement('button');button.type='button';button.className='btn btn-secondary';
                    button.dataset.queueAction=name;button.textContent=t('jobControl.'+name);button.disabled=active;button.onclick=()=>action();row.append(button);
                }
                box.append(row);
            } finally {restore(()=>box.querySelector(`[data-queue-action="${action}"]`)||globalButton);}
        }

        async function run(projectId) {
            if(active)return null;
            const control=document.activeElement,action=control?.closest('#queue-control-pending')?control.dataset.queueAction:null;
            const restore=hold(control===globalButton||action?control:null);
            active=true;changed();
            const request=client.run(projectId);panel();
            try {
                const result=await request;
                try {await refresh();}catch { /* A render failure cannot invalidate a durable ACK. */ }
                return result;
            }
            catch(error) {alert(error.code==='storage'?t('jobControl.storage'):text(hasPending()?'pending':'failed'));return null;}
            finally {active=false;panel();changed();restore(()=>document.querySelector(`#queue-control-pending [data-queue-action="${action}"]`)||globalButton);}
        }
        document.addEventListener('projects:rendered',panel);panel();
        return {run,hasPending,panel,busy:()=>active};
    }
    if(typeof module!=='undefined')module.exports={createClient};
    else root.ScriptNekoQueueControls=Object.freeze({createClient,createUI});
})(globalThis);
