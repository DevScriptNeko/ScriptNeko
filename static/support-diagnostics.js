/* Private support evidence. Paid requests have actor-scoped, stable operation IDs. */
(function(root){
    'use strict';
    const Scope=typeof module!=='undefined'?require('./browser-scope.js'):root.ScriptNekoBrowserScope;
    const Store=typeof module!=='undefined'?require('./scoped-draft-store.js'):root.ScriptNekoDraftStore;
    const object=Store.object;
    const id=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value);
    const command=value=>object(value)&&Object.keys(value).length===4&&typeof value.operation_id==='string'&&/^[A-Za-z0-9_-]{16,128}$/.test(value.operation_id)
        &&object(value.checks)&&Object.keys(value.checks).length===2&&typeof value.checks.local_port==='boolean'&&typeof value.checks.translation==='boolean'
        &&typeof value.provider==='string'&&value.provider.length<=100&&typeof value.confirm_cost==='boolean'
        &&(value.checks.translation?!!value.provider&&value.confirm_cost:!value.provider&&!value.confirm_cost);
    const record=value=>object(value)&&value.success===true&&id(value.id)&&['running','completed','failed','interrupted'].includes(value.state)
        &&typeof value.operation_id==='string'&&/^[A-Za-z0-9_-]{16,128}$/.test(value.operation_id)
        &&Number.isFinite(value.created_at)&&Number.isFinite(value.expires_at)&&(value.report===null||object(value.report))
        &&JSON.stringify(value).length<=2*1024*1024;
    function create({api,document,t,storage,scope}){
        const endpoint='/api/v1/operations/support',el=name=>document.getElementById(name);
        if(storage===undefined){try{storage=document.defaultView.sessionStorage;}catch{storage=null;}}
        scope=scope||Scope.account(document);
        const journal=Store.create({storage,scope,key:Scope.key(scope,'support-diagnostics',1),validate:value=>object(value)
            &&Object.keys(value).length===2&&(value.pending===null||command(value.pending))&&(value.report_id===null||id(value.report_id))});
        let pending=journal.records.pending||null,reportId=journal.records.report_id||null,snapshot=null,options=null;
        let busy=false,reading=null,timer=null,polls=0,message='',disposed=false;
        const clone=value=>JSON.parse(JSON.stringify(value));
        function remember(nextPending,nextReport){
            if(!journal.write({pending:nextPending,report_id:nextReport})){message=t('support.storage');render();return false;}
            pending=nextPending;reportId=nextReport;return true;
        }
        function render(){
            if(!el('support-diagnostics'))return;
            const translating=el('support-translation').checked;
            el('support-provider-options').hidden=!translating;
            el('support-provider').disabled=busy||!!pending||!options||!translating;
            for(const name of ['support-local-port','support-translation','support-confirm-cost'])el(name).disabled=busy||!!pending||!options;
            el('support-create').disabled=busy||!options||!journal.durable()||(!pending&&translating&&(!el('support-confirm-cost').checked||!el('support-provider').value));
            const collecting=!!(snapshot?.state==='running'||(busy&&pending));
            el('support-create').textContent=t(collecting?'support.running':pending?'support.retry':'support.create');
            el('support-dismiss').hidden=!pending;
            el('support-dismiss').disabled=busy;
            el('support-refresh').disabled=busy;
            el('support-download').disabled=busy||!snapshot||snapshot.state==='running'||!snapshot.report;
            el('support-diagnostics-status').textContent=!journal.durable()?t('support.storage'):message||t(pending?'support.pending':snapshot?.state==='running'?'support.running':snapshot?.state==='completed'?'support.complete':snapshot?.state==='interrupted'?'support.interrupted':snapshot?.state==='failed'?'support.collectionFailed':'support.ready');
            const list=el('support-check-results');list.replaceChildren();
            for(const [name,result] of Object.entries(snapshot?.report?.checks||{})){
                if(!object(result)||typeof result.status!=='string')continue;
                const row=document.createElement('li'),label=document.createElement('span'),state=document.createElement('strong');
                label.textContent=t('support.check.'+name);state.textContent=t('support.state.'+result.status);row.dataset.state=result.status;
                row.append(label,state);list.append(row);
            }
            list.hidden=!list.childElementCount;
            el('support-report-details').hidden=!snapshot?.report;
            el('support-report-preview').textContent=snapshot?.report?JSON.stringify(snapshot.report,null,2):'';
            const preview=el('support-report-empty');
            preview.hidden=!!snapshot?.report&&!collecting;
            preview.textContent=t(collecting?'support.running':'support.empty');
            preview.setAttribute?.('aria-busy',String(collecting));
        }
        function errorText(error){
            if(['forbidden','authentication_required','unauthenticated'].includes(error?.code))return t('support.denied');
            if(error?.code==='expired'||error?.code==='not_found')return t('support.expired');
            if(error?.code==='busy')return t('support.busy');
            if(error?.code==='confirmation')return t('support.confirmRequired');
            return t('support.failed');
        }
        function stop(){clearTimeout(timer);timer=null;}
        function visible(){return document.visibilityState!=='hidden'&&!el('support-diagnostics')?.closest('.settings-section')?.hidden&&!!el('support-diagnostics')?.getClientRects().length;}
        function schedule(){
            stop();
            if(disposed||snapshot?.state!=='running'||polls>=90||!visible())return;
            timer=setTimeout(()=>{
                if(!visible()){stop();return;}
                ++polls;void refreshReport().catch(()=>{});
            },2000);
        }
        async function refreshReport(){
            if(!reportId)return null;
            const result=await api.request(endpoint+'/reports/'+reportId);
            if(!record(result)||result.id!==reportId)throw new Error('Invalid support report response');
            snapshot=result;message='';render();schedule();return result;
        }
        function load(){
            if(reading)return reading;
            reading=(async()=>{
                try{
                    const result=await api.request(endpoint);
                    if(!object(result)||result.success!==true||!Array.isArray(result.providers)||result.providers.length>200
                        ||result.providers.some(item=>!object(item)||typeof item.id!=='string'||item.id.length>100||typeof item.name!=='string'||item.name.length>200))throw new Error('Invalid diagnostic options');
                    options=result;const picker=el('support-provider'),selected=picker.value;picker.replaceChildren();
                    for(const provider of options.providers){const choice=document.createElement('option');choice.value=provider.id;choice.textContent=provider.name;picker.append(choice);}
                    if(options.providers.some(item=>item.id===selected))picker.value=selected;
                    if(pending){el('support-local-port').checked=pending.checks.local_port;el('support-translation').checked=pending.checks.translation;
                        picker.value=pending.provider;el('support-confirm-cost').checked=pending.confirm_cost;}
                    message='';if(reportId)await refreshReport();
                }catch(error){if(['expired','not_found'].includes(error?.code))snapshot=null;message=errorText(error);}
                finally{reading=null;render();}
            })();return reading;
        }
        async function submit(){
            if(busy||!options||!journal.durable())return;
            const value=pending||{operation_id:api.operationId(),checks:{local_port:el('support-local-port').checked,translation:el('support-translation').checked},
                provider:el('support-translation').checked?el('support-provider').value:'',confirm_cost:el('support-translation').checked&&el('support-confirm-cost').checked};
            if(!command(value)){message=t('support.confirmRequired');render();return;}
            if(!pending&&!remember(clone(value),null))return;
            busy=true;message=t('support.running');render();
            try{
                const result=await api.request(endpoint+'/reports',{method:'POST',json:clone(pending)});
                if(!record(result)||result.operation_id!==pending.operation_id)throw new Error('Invalid support report response');
                if(!remember(null,result.id))return;
                snapshot=result;polls=0;message='';schedule();
            }catch(error){message=error?.uncertain?t('support.pending'):errorText(error);}
            finally{busy=false;render();}
        }
        async function download(){
            if(busy||!snapshot?.report||snapshot.state==='running')return;
            busy=true;render();
            try{
                const response=await api.raw(endpoint+'/reports/'+snapshot.id+'/download',{redirect:'error'});
                if(!response.ok||!(response.headers.get('Content-Type')||'').includes('application/zip'))throw new Error('Invalid diagnostic archive');
                const blob=await response.blob();if(blob.size>2*1024*1024)throw new Error('Diagnostic archive exceeds boundary');
                const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='scriptneko-support-report.zip';link.click();
                setTimeout(()=>URL.revokeObjectURL(url),1000);
            }catch(error){message=errorText(error);}
            finally{busy=false;render();}
        }
        el('support-diagnostics-form')?.addEventListener('submit',event=>{event.preventDefault();void submit();});
        for(const name of ['support-local-port','support-translation','support-confirm-cost','support-provider'])el(name)?.addEventListener('change',render);
        el('support-refresh')?.addEventListener('click',()=>{void load();});
        el('support-download')?.addEventListener('click',()=>{void download();});
        el('support-dismiss')?.addEventListener('click',()=>{if(!busy&&remember(null,reportId)){el('support-confirm-cost').checked=false;message=t('support.dismissed');render();}});
        document.addEventListener('i18n:changed',render);
        document.addEventListener('visibilitychange',schedule);
        render();
        return {load,submit,download,snapshot:()=>snapshot,pending:()=>pending,dispose:()=>{disposed=true;stop();document.removeEventListener('i18n:changed',render);document.removeEventListener('visibilitychange',schedule);}};
    }
    const publicApi={create,command,record};
    if(typeof module!=='undefined')module.exports=publicApi;
    else{
        let client=null;
        root.ScriptNekoSupportDiagnostics={load(){if(!client&&document.getElementById('support-diagnostics'))client=create({api:root.scriptNekoApi,document,t:key=>root.I18N?.t(key)||key});return client?.load();}};
    }
})(globalThis);
