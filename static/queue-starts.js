/* Continue a persisted manifest; never rediscover its scope after an uncertain ACK. */
(function(root) {
    'use strict';
    const Store=typeof module!=='undefined'?require('./scoped-draft-store.js'):root.ScriptNekoDraftStore;
    const problem=code=>Object.assign(new Error(code),{code});
    const count=value=>Number.isSafeInteger(value)&&value>=0;
    const fields=(value,names)=>Store.object(value)&&Object.keys(value).sort().join(',')===names;
    const project=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    const destination=command=>command.project_id??null;
    const valid=value=>fields(value,'command,kind')&&value.kind==='queue_start'&&
        (fields(value.command,'operation_id')||fields(value.command,'operation_id,project_id')&&project(value.command.project_id))&&
        typeof value.command.operation_id==='string'&&/^[A-Za-z0-9_-]{16,128}$/.test(value.command.operation_id);
    const validRecords=records=>Store.object(records)&&Object.keys(records).every(slot=>slot==='start'&&valid(records[slot]));
    const account=scope=>Array.isArray(scope)&&scope.length===2&&scope.every(Store.text)&&/^[1-9][0-9]*$/.test(scope[1]);
    const copy=value=>JSON.parse(JSON.stringify(value));
    function validResult(result,command) {
        return result?.success===true&&result.operation_id===command.operation_id&&result.project_id===destination(command)&&['pending','completed','interrupted'].includes(result.state)&&
            ['total','pending','started','skipped','rejected'].every(key=>count(result[key]))&&
            result.total===result.pending+result.started+result.skipped+result.rejected&&
            (result.state!=='completed'||result.pending===0)&&(result.state!=='pending'||result.pending>0)&&
            Array.isArray(result.errors)&&result.errors.length<=Math.min(100,result.rejected)&&
            result.errors.every(row=>project(row.project_id)&&(destination(command)===null||row.project_id===command.project_id)&&typeof row.folder==='string'&&typeof row.file_key==='string'&&['input','changed'].includes(row.code));
    }
    function createClient({api,storage,key,scope,progress=()=>{}}) {
        const store=account(scope)?Store.create({storage,key,scope,validate:validRecords}):null;
        const readable=!!store?.durable();let records=store?.records||{};
        let running=null,runningDestination=null,suspended=false;
        function pending() {
            if(!readable||!validRecords(records)||['draft_changed','draft_invalid'].includes(store.problem()))throw problem('storage');
            return records.start?copy(records.start):null;
        }
        function save(attempt) {
            pending();const next=attempt?{start:copy(attempt)}:{};
            if(attempt)records=next;
            if(!store.write(next))throw problem('storage');
            records=next;
        }
        async function execute(projectId) {
            let attempt=pending();
            if(!attempt)attempt={kind:'queue_start',command:{operation_id:api.operationId(),...(projectId===undefined?{}:{project_id:projectId})}};
            if(!valid(attempt))throw problem('invalid_command');
            const {command}=attempt;
            do {
                save(attempt);
                // Every failure retains identity: the manifest may already contain jobs.
                // Discovery and each parse-only preflight may span large local inputs.
                const result=await api.request('/api/v1/job-queue/start',{json:copy(command),timeoutMs:120000});
                if(!validResult(result,command))throw problem('invalid_response');
                if(result.state!=='pending')save(null);
                progress(result);
                if(result.state!=='pending'||suspended)return result;
            } while(true);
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
                suspended=false;running=execute(projectId).finally(()=>{running=null;runningDestination=null;});return running;
            } catch(error) {return Promise.reject(error);}
        }
        return {pending,run,suspend:()=>{suspended=true;},busy:()=>!!running,
            discard:()=>{if(running)throw problem('busy');save(null);}};
    }
    function createUI({api,storage,key,scope,document,t,alert,confirm,refresh,changed}) {
        let active=false,last=null,previewBusy=false;
        const text=key=>t('queueStart.'+key);
        const client=createClient({api,storage,key,scope,progress:result=>{last=result;panel();}});
        const box=document.createElement('section');box.id='queue-start-panel';box.className='job-control-pending';box.setAttribute('role','status');(document.querySelector('.v3-main')||document.body).prepend(box);
        const globalButton=document.getElementById('global-start-stop-btn');
        const hold=control=>root.ScriptNekoUI.holdActionFocus(control,globalButton?.parentElement);
        const previewButton=document.createElement('button');previewButton.type='button';previewButton.id='queue-preview-btn';
        previewButton.className=globalButton?.dataset.iconMode==='1'?'rail-icon-btn':'btn btn-secondary';
        previewButton.onclick=()=>preview();globalButton?.after(previewButton);
        function hasPending(projectId) {try {const attempt=client.pending();return !!attempt&&(projectId===undefined||destination(attempt.command)===projectId);}catch{return true;}}
        function scopeLabel(projectId) {
            if(projectId===null)return text('globalScope');
            const card=document.querySelector(`[data-project-id="${projectId}"]`);
            return text('projectScope')+': '+(card?.querySelector('.project-name')?.textContent||projectId);
        }
        function panel() {
            const focused=box.querySelector('button:focus'),action=focused?.dataset.queueAction;
            const fallback=focused?.dataset.queueFocusTarget;
            const restore=hold(focused);
            try {
                previewButton.title=text('preview');previewButton.setAttribute('aria-label',text('preview'));
                previewButton.textContent=globalButton?.dataset.iconMode==='1'?'☷':text('preview');previewButton.disabled=previewBusy||active;
                box.replaceChildren();box.hidden=!hasPending()&&!last;if(box.hidden)return;
                const row=document.createElement('div');row.className='job-control-pending-row';box.append(row);
                const label=document.createElement('p');row.append(label);
                try {client.pending();}catch {label.textContent=t('jobControl.storage');return;}
                label.textContent=hasPending()?text(active?'working':'pending'):text(last?.files?'preview':'finished');
                const attempt=client.pending();label.textContent+=' · '+scopeLabel(attempt?destination(attempt.command):last?.project_id??null);
                if(last&&!last.files)label.textContent+=' · '+text(last.state==='pending'?'pendingState':last.state)+' · '+last.started+' / '+last.total+' · '+text('rejected')+': '+last.rejected;
                if(last?.files)label.textContent+=' · '+text('files')+': '+last.total+' · '+text('units')+': '+last.units;
                const actions=hasPending()?[['continue',run],['discard',async()=>{
                    const expected=client.pending()?.command.operation_id;
                    if(await confirm(text('discardConfirm')) && !active && expected===client.pending()?.command.operation_id) {
                        try {client.discard();last=null;panel();changed();}
                        catch {alert(t('jobControl.storage'));}
                    }
                }]]:[['close',()=>{last=null;panel();}]];
                for(const [name,action] of actions) {
                    const button=document.createElement('button');button.type='button';button.className='btn btn-secondary';button.dataset.queueAction=name;button.dataset.queueFocusTarget=last?.files?'queue-preview-btn':'global-start-stop-btn';button.textContent=text(name);button.onclick=()=>action();button.disabled=active;row.append(button);
                }
                const entries=last?.files||last?.errors||[];
                if(entries.length) {
                    const list=document.createElement('ul');list.className='queue-start-files';
                    for(const entry of entries.slice(0,100)) {const li=document.createElement('li');li.textContent=entry.folder+'/'+entry.file_key+' · '+text(entry.code||entry.status)+(entry.units!==undefined?' · '+entry.units:'');list.append(li);}
                    if(entries.length>100){const li=document.createElement('li');li.textContent=text('limited');list.append(li);}box.append(list);
                }
            } finally {restore(()=>box.querySelector(`[data-queue-action="${action}"]`)||(!box.hidden&&box.querySelector('button'))||document.getElementById(fallback)||globalButton);}
        }

        async function run(projectId) {
            if(active)return null;
            const focused=box.querySelector('button:focus'),action=focused?.dataset.queueAction;
            const restore=hold(focused);
            active=true;last=null;panel();changed();
            try {
                const result=await client.run(projectId);
                try {await refresh();}catch { /* A render failure cannot invalidate a durable ACK. */ }
                return result;
            }
            catch(error) {alert(error.code==='storage'?t('jobControl.storage'):text('pending'));return null;}
            finally {active=false;panel();changed();restore(()=>box.querySelector(`[data-queue-action="${action}"]`)||(!box.hidden&&box.querySelector("button"))||globalButton);}
        }
        async function preview(projectId) {
            if(previewBusy||active)return null;
            const restore=hold(previewButton);
            previewBusy=true;panel();
            try {
                // Parse-only discovery visits all active projects, unlike a normal read.
                if(projectId!==undefined&&!project(projectId))throw problem('invalid_command');
                const result=await api.request('/api/v1/job-queue/preview',{json:projectId===undefined?{}:{project_id:projectId},timeoutMs:120000});
                if(result?.success!==true||result.project_id!==(projectId??null)||!count(result.total)||!count(result.units)||!Array.isArray(result.files)||result.files.length!==result.total||
                    result.files.some(row=>!project(row.project_id)||(projectId!==undefined&&row.project_id!==projectId)||typeof row.folder!=='string'||typeof row.file_key!=='string'||!count(row.units)||!['ready','empty','rejected'].includes(row.status)||![null,'input','changed'].includes(row.code)))throw problem('invalid_response');
                last=result;return result;
            } catch {alert(text('previewFailed'));return null;}
            finally {previewBusy=false;panel();restore(()=>previewButton);}
        }
        document.addEventListener('projects:rendered',panel);
        panel();return {run,preview,panel,hasPending,busy:()=>active,suspend:client.suspend};
    }
    if(typeof module!=='undefined')module.exports={createClient};
    else root.ScriptNekoQueueStarts=Object.freeze({createClient,createUI});
})(globalThis);
