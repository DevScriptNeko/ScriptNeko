/* TranslationDiagnostics/v1. Server pagination, literal DOM, explicit maintenance. */
(function(root) {
    'use strict';
    const Store=typeof module!=='undefined'?require('./scoped-draft-store.js'):root.ScriptNekoDraftStore;
    const Scope=typeof module!=='undefined'?require('./browser-scope.js'):root.ScriptNekoBrowserScope;
    const base='/api/v1/operations/diagnostic-files';
    const revision=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value);
    const operation=value=>typeof value==='string'&&/^[A-Za-z0-9_-]{16,128}$/.test(value);
    const problem=code=>Object.assign(new Error(code),{code});
    function createClearClient({api,storage,scope}) {
        if(!Array.isArray(scope)||scope.length!==2||!Store.text(scope[0])||typeof scope[1]!=='string'||!/^[1-9][0-9]*$/.test(scope[1]))throw problem('storage');
        const exact=(value,keys)=>Store.object(value)&&Object.keys(value).sort().join(',')===keys;
        const valid=records=>Store.object(records)&&(!Object.keys(records).length||exact(records,'pending')&&(records.pending===null
            ||exact(records.pending,'command,kind')&&records.pending.kind==='diagnostic-clear'
                &&exact(records.pending.command,'operation_id,revision')&&revision(records.pending.command.revision)&&operation(records.pending.command.operation_id)));
        const store=Store.create({storage,scope,key:Scope.key(scope,'diagnostic-clear',1),validate:valid});
        const blocked=!store.durable();
        let saved=store.records.pending?.command||null;
        if(saved)saved=Object.freeze({...saved});
        let state=null,running=null,readGeneration=0;
        function pending() {
            if(blocked)throw problem('storage');
            return saved;
        }
        function save(value) {
            if(blocked||!store.write({pending:value?{kind:'diagnostic-clear',command:value}:null}))throw problem('storage');
            saved=value?Object.freeze({...value}):null;
        }
        async function read() {
            const generation=++readGeneration;
            const value=await api.request(base);
            if(!revision(value?.revision)||value.scope!=='active_files'||typeof value.available!=='boolean'||value.history_preserved!==true||value.rotations_preserved!==true) throw problem('invalid_response');
            if(generation===readGeneration)state=value;return value;
        }
        async function execute() {
            ++readGeneration;
            let command=pending();
            if(!command) {
                if(!state?.available) throw problem('unavailable');
                command=Object.freeze({revision:state.revision,operation_id:api.operationId()});
            }
            save(command);
            const result=await api.request(base+'/clear',{method:'POST',json:command});
            if(result?.success!==true||result.previous_revision!==command.revision||result.operation_id!==command.operation_id||!revision(result.revision)||result.revision===command.revision||typeof result.replayed!=='boolean'||!['cleared','partial'].includes(result.outcome)||!Array.isArray(result.files)||result.files.length!==2||result.files.map(f=>f.name).sort().join(',')!=='api,errors'||result.files.some(f=>!['cleared','failed'].includes(f.state))|| (result.outcome==='cleared')!==result.files.every(f=>f.state==='cleared')) throw problem('invalid_response');
            save(null);state=null;return result;
        }
        function run() {
            if(running)return running;
            running=execute().finally(()=>{running=null;});return running;
        }
        function discard() {if(running)throw problem('busy');++readGeneration;save(null);state=null;}
        return {read,pending,run,discard};
    }
    function createUI({api,document,t,resolveDestination,storage,confirm}) {
        let file=null,page=1,filter='all',generation=0,loading=false,tab='translation',diagnosticGeneration=0,clearing=false,receipt=null;
        let destination=null;
        let client;
        try {client=createClearClient({api,storage,scope:Scope.account(document)});}
        catch {const unavailable=()=>{throw problem('storage');};client={read:unavailable,pending:unavailable,run:unavailable,discard:unavailable};}
        const modal=()=>document.getElementById('logs-modal');
        const active=()=>modal()?.classList.contains('active');
        const node=(tag,text,css)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(css)el.className=css;return el;};
        const button=(text,action,disabled=false)=>{const el=node('button',text,'btn btn-secondary');el.type='button';el.disabled=disabled;el.onclick=action;return el;};
        const focusKeys=new WeakMap();
        function preserveFocus(container,render) {
            const focused=document.activeElement,owned=container.contains(focused);
            const key=focused?.dataset.diagnosticFocus||focusKeys.get(container);
            render();
            // Never pull focus back from a tab or another modal after an async read.
            if(!owned)return;
            const controls=Array.from(container.querySelectorAll('button:not(:disabled), summary'));
            const target=controls.find(el=>el.dataset.diagnosticFocus===key)||controls[0];
            if(target){focusKeys.delete(container);target.focus({preventScroll:true});}
            else {
                if(key)focusKeys.set(container,key);
                container.tabIndex=-1;container.focus({preventScroll:true});
            }
        }
        function errorBox(container,error,retry) {
            preserveFocus(container,()=>container.replaceChildren(node('p',t('diagnostics.'+(['storage','conflict','unavailable','invalid_response'].includes(error.code)?error.code:'loadError')),'log-empty'),button(t('diagnostics.retry'),retry)));
        }
        async function load(silent=false) {
            if(!active()||tab!=='translation'||(silent&&loading))return;
            const request=++generation,selected=file,selectedPage=page,selectedFilter=filter;
            const current=()=>request===generation&&active()&&tab==='translation';
            const container=document.getElementById('translation-logs');
            loading=true;
            if(!silent)preserveFocus(container,()=>container.replaceChildren(node('p',t('diagnostics.loading'),'log-empty')));
            try {
                if(!destination?.project_id||!destination?.file_key)throw problem('loadError');
                const {project_id:projectId,file_key:fileKey}=destination;
                const query=new URLSearchParams({file_key:fileKey,page:String(selectedPage),per_page:'20',filter:selectedFilter});
                const result=await api.request(`/api/v1/projects/${encodeURIComponent(projectId)}/translation-attempts?${query}`);
                if(!current())return;
                if(result.project_id!==projectId||result.file_key!==fileKey||result.page!==selectedPage||result.per_page!==20||result.filter!==selectedFilter||!Number.isSafeInteger(result.total)||result.total<0||!Array.isArray(result.items)||result.items.length>20||result.items.some(item=>typeof item.id!=='string'||typeof item.job_id!=='string'||!['dispatched','received','failed','uncertain'].includes(item.state)||!Number.isFinite(item.started_at)))throw problem('invalid_response');
                preserveFocus(container,()=>renderHistory(container,result));
            } catch(error) {if(current())errorBox(container,error,()=>load());}
            finally {if(request===generation)loading=false;}
        }
        function renderHistory(container,result) {
            const open=new Set(Array.from(container.querySelectorAll('details[open]')).map(el=>el.dataset.id));
            container.replaceChildren();
            const toolbar=node('div',undefined,'log-toolbar'),filters=node('div',undefined,'log-filters');
            for(const [value,label] of [['all','logs.filterAll'],['error','logs.filterErrors'],['success','logs.filterSuccess']]) {
                const el=button(t(label),()=>{filter=value;page=1;load();});el.dataset.diagnosticFocus='filter-'+value;el.className='filter-btn'+(filter===value?' active':'');el.setAttribute('aria-pressed',String(filter===value));filters.append(el);
            }
            const refresh=button(t('diagnostics.refresh'),()=>load());refresh.dataset.diagnosticFocus='refresh';
            toolbar.append(filters,node('span',`${result.total} ${t('logs.entries')}`),refresh);container.append(toolbar);
            const list=node('div',undefined,'log-list');
            for(const item of result.items) {
                const details=node('details',undefined,'log-item');details.dataset.id=item.id;details.open=open.has(item.id);
                details.classList.toggle('open',details.open);
                details.ontoggle=()=>details.classList.toggle('open',details.open);
                const summary=node('summary',undefined,'log-item-header');
                summary.dataset.diagnosticFocus='attempt-'+item.id;
                summary.append(node('span',t('diagnostics.state.'+item.state)),node('span',new Date(item.started_at*1000).toLocaleString()));
                const body=node('div',undefined,'log-body');
                for(const [label,value] of [['diagnostics.attempt',item.number],['diagnostics.job',item.job_id],['diagnostics.batch',item.batch_position],['diagnostics.provider',item.provider],['diagnostics.errorCode',item.error_code||'—'],['diagnostics.id',item.id]])body.append(node('p',`${t(label)}: ${value}`));
                body.append(node('p',t('diagnostics.meaning.'+item.state)));
                details.append(summary,body);list.append(details);
            }
            if(!result.items.length)list.append(node('p',t('logs.empty'),'log-empty'));container.append(list);
            const pages=Math.max(1,Math.ceil(result.total/20));
            const pagination=node('div',undefined,'log-pagination');
            const previous=button('◀',()=>{page--;load();},page<=1),next=button('▶',()=>{page++;load();},page>=pages);
            previous.setAttribute('aria-label',t('diagnostics.previousPage'));next.setAttribute('aria-label',t('diagnostics.nextPage'));
            previous.dataset.diagnosticFocus='previous';next.dataset.diagnosticFocus='next';
            pagination.append(previous,node('span',`${t('logs.page')} ${page} / ${pages}`),next);container.append(pagination);
        }
        function renderDiagnostics(container,available) {
            preserveFocus(container,()=>renderDiagnosticContent(container,available));
        }
        function renderDiagnosticContent(container,available) {
            container.replaceChildren(node('p',t('diagnostics.scope'),'form-help'));
            let pending=false;
            try {pending=!!client.pending();}catch(error){container.append(node('p',t('diagnostics.storage'),'log-empty'));return;}
            if(receipt) {
                container.append(node('p',t('diagnostics.'+receipt.outcome),'diagnostics-result'));
                for(const item of receipt.files)container.append(node('p',`${t('diagnostics.file.'+item.name)}: ${t('diagnostics.file.'+item.state)}`));
            }
            container.append(button(t(pending?'diagnostics.retryClear':'logs.clear'),clear,clearing||(!pending&&!available)));
            if(pending)container.append(button(t('diagnostics.discard'),async()=>{
                const expected=client.pending();
                if(await confirm(t('diagnostics.discardConfirm')) && active() && tab!=='translation' && !clearing && expected===client.pending()){try{client.discard();receipt=null;loadDiagnostics();}catch(error){errorBox(container,error,loadDiagnostics);}}
            },clearing));
            if(!available)container.append(node('p',t('diagnostics.unavailable'),'form-help'));
        }
        async function loadDiagnostics() {
            if(!active()||tab==='translation'||clearing)return;
            const request=++diagnosticGeneration,container=document.getElementById('error-logs');
            preserveFocus(container,()=>container.replaceChildren(node('p',t('diagnostics.loading'),'log-empty')));
            try {const state=await client.read();if(request===diagnosticGeneration&&active()&&tab!=='translation')renderDiagnostics(container,state.available);}
            catch(error){if(request===diagnosticGeneration&&active()&&tab!=='translation')errorBox(container,error,loadDiagnostics);}
        }
        async function clear() {
            if(clearing)return;
            const container=document.getElementById('error-logs');
            try {
                const ticket=diagnosticGeneration;
                if(!client.pending()&&!await confirm(t('logs.clearConfirm')))return;
                if(clearing || !active() || tab==='translation' || ticket!==diagnosticGeneration)return;
                receipt=null;clearing=true;++diagnosticGeneration;renderDiagnostics(container,false);
                receipt=await client.run();
            } catch(error) {
                if(active()&&tab!=='translation') {
                    renderDiagnostics(container,false);
                    container.prepend(node('p',t('diagnostics.'+(['storage','conflict','invalid_response','unavailable'].includes(error.code)?error.code:'uncertain')),'log-empty'));
                }
                return;
            } finally {
                clearing=false;
                preserveFocus(container,()=>container.querySelectorAll('button').forEach(el=>{el.disabled=false;}));
            }
            await loadDiagnostics();
        }
        function switchTab(event,value) {
            tab=value;++generation;loading=false;++diagnosticGeneration;
            modal().querySelectorAll('.modal-tab').forEach((el,index)=>el.classList.toggle('active',(el.dataset.logTab||(index===0?'translation':'errors'))===value));
            document.getElementById('translation-logs').classList.toggle('active',value==='translation');
            document.getElementById('error-logs').classList.toggle('active',value!=='translation');
            value==='translation'?load():loadDiagnostics();
        }
        function open(value) {file=value;destination=resolveDestination(value);page=1;filter='all';document.getElementById('modal-filename').textContent=value;modal().classList.add('active');switchTab(null,'translation');}
        function close() {++generation;++diagnosticGeneration;loading=false;modal()?.classList.remove('active');}
        function refresh(value) {if(file===value)load(true);}
        return {open,close,switchTab,refresh,clear};
    }
    const exports={createClearClient,createUI};
    if(typeof module!=='undefined')module.exports=exports;else root.ScriptNekoTranslationDiagnostics=exports;
})(globalThis);
