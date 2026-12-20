/* Local execution authority comes only from the native picker, never a browser path. */
(function(/** @type {import('../docs/editor-game-launch.d.ts').EditorGameLaunchBrowser} */ root,
    /** @type {()=>import('../docs/editor-game-launch.d.ts').EditorGameLaunchModule} */ factory){
    'use strict';
    const module=factory();
    if(typeof exports==='object'&&typeof require==='function')exports.mount=module.mount;
    else{
        root.ScriptNekoEditorGameLaunch=module;
        const start=()=>{
            /** @type {{IS_ADMIN:boolean;PROJECT_ID:string}|null} */ let config=null;
            try{config=JSON.parse(root.document.getElementById('scriptneko-editor-bootstrap')?.textContent||'null');}catch{return;}
            if(!config?.IS_ADMIN)return;
            root.ScriptNekoGameLaunchView=module.mount({document:root.document,window:root,api:root.scriptNekoApi,
                projectId:config.PROJECT_ID,translate:(key,values)=>root.t(key,values)});
        };
        if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});else start();
    }
})(/** @type {import('../docs/editor-game-launch.d.ts').EditorGameLaunchBrowser} */ (globalThis),function(){
    'use strict';
    const terminal=new Set(['selected','cancelled','launched','failed','uncertain']);
    const states=new Set(['selecting','selected','cancelled','launching','launched','failed','uncertain']);
    /** @type {Record<string,string|undefined>} */
    const failures={source_changed:'gameLaunch.changed',executable_changed:'gameLaunch.changed',binding_changed:'gameLaunch.changed',location_changed:'gameApply.locationChanged',
        invalid_executable:'gameLaunch.invalidExecutable',unsafe_path:'gameLaunch.invalidExecutable',
        remote_path:'gameLaunch.invalidExecutable',linked_path:'gameLaunch.invalidExecutable',
        no_binding:'gameLaunch.noExecutable',busy:'gameLaunch.busy',conflict:'gameLaunch.busy',limit:'gameLaunch.limit',
        unavailable:'gameLaunch.unavailable',forbidden:'gameLaunch.unavailable',unauthenticated:'gameLaunch.unavailable'};
    /** @param {unknown} value @returns {value is import('../docs/editor-game-launch.d.ts').LocalGameBinding|null} */
    function validBinding(value){
        if(value===null)return true;
        if(!value||typeof value!=='object')return false;
        const item=/** @type {{filename?:unknown}} */ (value);
        return typeof item.filename==='string'&&item.filename.length>0&&item.filename.length<=255&&!/[\x00-\x1f/\\]/.test(item.filename);
    }
    /** @param {unknown} value @returns {value is import('../docs/editor-game-launch.d.ts').GameLaunchPending} */
    function validPending(value){
        if(!value||typeof value!=='object')return false;
        const item=/** @type {Partial<import('../docs/editor-game-launch.d.ts').GameLaunchPending>} */ (value);
        if(typeof item.operation_id!=='string'||item.operation_id.length!==32||!/^[a-f0-9]+$/.test(item.operation_id))return false;
        const keys=Object.keys(item).sort().join(',');
        if(item.kind==='selection')return keys==='kind,operation_id';
        // Receipts saved before revision-bound execution remain read-only.
        // Never manufacture their missing original revision from current state.
        return item.kind==='launch'&&(keys==='kind,operation_id'||(keys==='kind,location_revision,operation_id'
            &&typeof item.location_revision==='string'&&item.location_revision.length===64&&/^[a-f0-9]{64}$/.test(item.location_revision)));
    }
    /** @param {import('../docs/editor-game-launch.d.ts').EditorGameLaunchPorts} ports
     * @returns {Readonly<import('../docs/editor-game-launch.d.ts').EditorGameLaunchController>|null} */
    function mount({document,window,api,projectId,translate:t}){
        const root=document.getElementById('game-launch');if(!root)return null;
        const toggle=/** @type {HTMLButtonElement} */ (document.getElementById('game-launch-toggle'));
        const menu=/** @type {HTMLElement} */ (document.getElementById('game-launch-menu'));
        const choose=/** @type {HTMLButtonElement} */ (document.getElementById('game-launch-choose'));
        const confirm=/** @type {HTMLButtonElement} */ (document.getElementById('game-launch-confirm'));
        const forget=/** @type {HTMLButtonElement} */ (document.getElementById('game-launch-forget'));
        const reconcile=/** @type {HTMLButtonElement} */ (document.getElementById('game-launch-reconcile'));
        const name=/** @type {HTMLElement} */ (document.getElementById('game-launch-name'));
        const status=/** @type {HTMLElement} */ (document.getElementById('game-launch-status'));
        const application=document.getElementById('game-apply-menu');
        const applying=()=>application?.getAttribute('aria-busy')==='true';
        const base='/api/v1/projects/'+encodeURIComponent(projectId)+'/game-installation';
        let key='';
        /** @type {import('../docs/editor-game-launch.d.ts').LocalGameBinding|null} */ let binding=null;
        /** @type {import('../docs/editor-game-launch.d.ts').GameLaunchPending|null} */ let pending=null;
        /** @type {EventSource|null} */ let stream=null;
        let available=false,loaded=false,busy=false,disposed=false,storageBlocked=false,installationBusy=false,notAdmitted=false,revision=0,locationRevision='';
        let lastKey='gameLaunch.loading',lastError=false;
        /** @type {number|undefined} */ let timer;
        function controls(){
            choose.disabled=!available||busy||!!pending||storageBlocked||installationBusy;
            confirm.disabled=!available||busy||!!pending||!binding||storageBlocked||applying()||installationBusy;
            forget.disabled=!available||busy||!!pending||!binding||installationBusy;
            reconcile.hidden=!pending;reconcile.disabled=busy||!!stream||!available||(notAdmitted&&(installationBusy||applying()));
            const reconcileKey=notAdmitted?'gameLaunch.retryOriginal':'gameLaunch.reconcile';
            reconcile.textContent=t(reconcileKey);reconcile.dataset.i18n=reconcileKey;
            menu.setAttribute('aria-busy',String(busy||!!stream));
            name.textContent=binding?.filename||t('gameLaunch.noExecutable');
            if(binding)delete name.dataset.i18n;else name.dataset.i18n='gameLaunch.noExecutable';
            if(available&&!busy&&!pending){
                if(applying())say('gameLaunch.applying');else if(lastKey==='gameLaunch.applying')say('gameLaunch.ready');
            }
        }
        /** @param {string} message @param {boolean} [error] */
        function say(message,error=false){
            lastKey=message;lastError=error;status.textContent=t(message);status.dataset.i18n=message;
            status.toggleAttribute('data-error',error);
            if(!menu.hidden&&message!=='gameLaunch.loading')window.requestAnimationFrame(()=>{
                if(!disposed&&!menu.hidden&&!application?.hidden)root?.scrollIntoView({block:'center'});
            });
        }
        function stopStream(){stream?.close();stream=null;if(timer!==undefined)window.clearTimeout(timer);timer=undefined;}
        /** Persist before POST. A reload reconciles the same ID and never repeats the command. */
        function readPending(){
            try{
                const scope=window.ScriptNekoBrowserScope.editor(document,projectId);
                key=window.ScriptNekoBrowserScope.key(scope,'game-launch',1);
                const text=window.sessionStorage.getItem(key);if(text===null)return;
                const value=JSON.parse(text);
                if(!validPending(value))throw new Error('invalid_pending');
                pending=value;
            }catch{storageBlocked=true;say('gameLaunch.storage',true);}
        }
        function retire(){
            pending=null;notAdmitted=false;stopStream();
            try{window.sessionStorage.removeItem(key);}catch{storageBlocked=true;}
        }
        /** @param {unknown} value @returns {import('../docs/editor-game-launch.d.ts').GameLaunchReceipt} */
        function receipt(value){
            const item=/** @type {import('../docs/editor-game-launch.d.ts').GameLaunchReceipt} */ (value);
            if(!pending||!item||item.success!==true||item.operation_id!==pending.operation_id||item.kind!==pending.kind
                ||!states.has(item.state)||!Number.isSafeInteger(item.revision)||item.revision<1||!validBinding(item.binding)
                ||!(item.error===null||(typeof item.error?.code==='string'&&typeof item.error?.message==='string'))
                ||(item.kind==='selection'&&['launching','launched','uncertain'].includes(item.state))
                ||(item.kind==='launch'&&['selecting','selected','cancelled'].includes(item.state)))throw new Error('invalid_receipt');
            return item;
        }
        /** @param {unknown} value */
        function accept(value){
            const item=receipt(value);if(item.revision<revision)return;
            revision=item.revision;binding=item.binding;
            status.dataset.state=item.state;
            if(terminal.has(item.state)){
                retire();
                if(item.state==='failed')say(failures[item.error?.code||'']||'gameLaunch.failed',true);
                else say('gameLaunch.state.'+item.state,item.state==='uncertain');
                document.dispatchEvent(new window.CustomEvent('scriptneko:game-installation-changed',{detail:{source:'game-launch'}}));
            }else say('gameLaunch.state.'+item.state);
            controls();
        }
        function observe(){
            if(!pending||disposed)return;
            stopStream();
            try{
                const source=new window.EventSource(base+'/operations/'+encodeURIComponent(pending.operation_id)+'/events');
                stream=source;
                source.addEventListener('progress',event=>{
                    if(disposed||!pending||stream!==source)return;
                    try{accept(JSON.parse((/** @type {MessageEvent<string>} */ (event)).data));}
                    catch{stopStream();say('gameLaunch.unconfirmed',true);controls();}
                });
                source.addEventListener('revoked',()=>{
                    if(stream!==source)return;
                    stopStream();available=false;say('gameLaunch.unavailable',true);controls();
                });
                source.onerror=()=>{if(stream!==source)return;stopStream();say('gameLaunch.unconfirmed',true);controls();};
                timer=window.setTimeout(()=>{stopStream();say('gameLaunch.unconfirmed',true);controls();},10*60*1000);
            }catch{stopStream();say('gameLaunch.unconfirmed',true);}
            controls();
        }
        async function check(){
            if(!pending||busy||disposed||!available)return;
            busy=true;notAdmitted=false;stopStream();say('gameLaunch.checking');controls();
            try{
                accept(await api.request(base+'/operations/'+encodeURIComponent(pending.operation_id)));
                if(pending)observe();
            }catch(cause){
                const error=/** @type {{status?:number}} */ (cause);
                notAdmitted=error.status===404&&!!pending&&(pending.kind==='selection'||typeof pending.location_revision==='string');
                say(notAdmitted?'gameLaunch.notAdmittedPrompt':'gameLaunch.unconfirmed',true);
            }
            finally{busy=false;controls();}
        }
        async function load(keepOutcome=false){
            if(busy||disposed)return;
            busy=true;if(!keepOutcome)say('gameLaunch.loading');controls();
            try{
                const overview=/** @type {import('../docs/editor-game-launch.d.ts').GameLaunchOverview} */ (await api.request(base));
                if(!overview||overview.success!==true||typeof overview.available!=='boolean'||!validBinding(overview.executable))throw new Error('invalid_overview');
                available=overview.available;binding=available?overview.executable:null;loaded=true;
                if(available&&(typeof overview.revision!=='string'||!/^[a-f0-9]{64}$/.test(overview.revision)))throw new Error('invalid_location_revision');
                locationRevision=overview.revision||'';
                const application=/** @type {{state?:string}|null} */ (overview.application);
                installationBusy=!!application&&['preparing','running','launching','recovery_required'].includes(application.state||'');
                if(!keepOutcome||!available||storageBlocked||pending)say(!available?'gameLaunch.unavailable':storageBlocked?'gameLaunch.storage':pending?'gameLaunch.checking':'gameLaunch.ready',!available||storageBlocked);
                if(installationBusy&&!pending)say(application?.state==='recovery_required'?'gameApply.recoveryRequired':'gameLaunch.applying');
            }catch{available=false;say('gameLaunch.failed',true);}
            finally{busy=false;controls();}
            if(available&&pending)await check();
        }
        /** @param {import('../docs/editor-game-launch.d.ts').GameLaunchKind} kind */
        async function command(kind){
            if(!available||busy||pending||storageBlocked||installationBusy||(kind==='launch'&&(!binding||applying())))return;
            const operation={operation_id:api.operationId(),kind,...(kind==='launch'?{location_revision:locationRevision}:{})};
            try{
                window.sessionStorage.setItem(key,JSON.stringify(operation));
                if(window.sessionStorage.getItem(key)!==JSON.stringify(operation))throw new Error('storage_failed');
            }catch{storageBlocked=true;say('gameLaunch.storage',true);controls();return;}
            pending=operation;revision=0;await submitPending();
        }
        async function submitPending(){
            if(!pending||busy||disposed||!available)return;
            const operation=pending;
            if(operation.kind==='launch'&&typeof operation.location_revision!=='string')return;
            notAdmitted=false;busy=true;say('gameLaunch.state.'+(operation.kind==='selection'?'selecting':'launching'));controls();
            try{
                accept(await api.request(base+(operation.kind==='selection'?'/executable-selections':'/launches'),{method:'POST',
                    json:operation.kind==='launch'?{operation_id:operation.operation_id,location_revision:operation.location_revision}:{operation_id:operation.operation_id}}));
                if(pending)observe();
            }catch(cause){
                const error=/** @type {{status?:number;code?:string}} */ (cause);
                // Definite command rejection has no native effect. A transport failure
                // retains its complete immutable intent. Reload only reads it;
                // an absent operation permits an explicit same-ID resubmission.
                if([400,401,403,404,409,413,429].includes(error.status||0)){
                    retire();loaded=false;
                    if([401,403,404].includes(error.status||0))available=false;
                    say(failures[error.code||'']||'gameLaunch.failed',true);
                }else say('gameLaunch.unconfirmed',true);
            }finally{busy=false;controls();}
        }
        async function retryOriginal(){
            if(!notAdmitted||!pending||busy||disposed||storageBlocked||installationBusy||applying())return;
            await submitPending();
        }
        async function clear(){
            if(!available||busy||pending||!binding||installationBusy)return;
            busy=true;controls();
            try{
                const overview=/** @type {import('../docs/editor-game-launch.d.ts').GameLaunchOverview} */ (await api.request(base+'/executable',{method:'DELETE',json:{}}));
                if(overview?.success!==true||overview.executable!==null)throw new Error('invalid_overview');
                binding=null;say('gameLaunch.forgotten');
                document.dispatchEvent(new window.CustomEvent('scriptneko:game-installation-changed',{detail:{source:'game-launch'}}));
            }catch{loaded=false;say('gameLaunch.failed',true);}
            finally{busy=false;controls();}
        }
        function close(){menu.hidden=true;toggle.setAttribute('aria-expanded','false');}
        function open(){
            if(!menu.hidden){close();return;}
            menu.hidden=false;toggle.setAttribute('aria-expanded','true');
            if(!loaded)void load();else controls();
            window.requestAnimationFrame(()=>{if(!disposed&&!menu.hidden)root?.scrollIntoView({block:'center'});});
        }
        /** @param {MouseEvent} event */
        function outside(event){if(!root?.contains(/** @type {Node|null} */ (event.target)))close();}
        /** @param {KeyboardEvent} event */
        function keyboard(event){if(event.key==='Escape'&&!menu.hidden){close();toggle.focus();event.preventDefault();}}
        const select=()=>void command('selection'),run=()=>void command('launch'),remove=()=>void clear();
        const recheck=()=>void (notAdmitted?retryOriginal():check());
        const language=()=>{say(lastKey,lastError);controls();};
        // Refresh the revision after selection without replacing the outcome of our own operation.
        const locationChanged=/** @param {Event} event */event=>{
            loaded=false;
            if(!busy&&!pending&&!menu.hidden)void load(/** @type {CustomEvent} */(event).detail?.source==='game-launch');
        };
        const applicationObserver=new window.MutationObserver(controls);
        if(application)applicationObserver.observe(application,{attributes:true,attributeFilter:['aria-busy']});
        readPending();controls();
        toggle.addEventListener('click',open);choose.addEventListener('click',select);confirm.addEventListener('click',run);
        forget.addEventListener('click',remove);reconcile.addEventListener('click',recheck);
        document.addEventListener('click',outside);document.addEventListener('keydown',keyboard);document.addEventListener('i18n:changed',language);
        document.addEventListener('scriptneko:game-installation-changed',locationChanged);
        return Object.freeze({dispose(){
            disposed=true;stopStream();applicationObserver.disconnect();close();toggle.removeEventListener('click',open);
            choose.removeEventListener('click',select);confirm.removeEventListener('click',run);forget.removeEventListener('click',remove);
            reconcile.removeEventListener('click',recheck);document.removeEventListener('click',outside);
            document.removeEventListener('keydown',keyboard);document.removeEventListener('i18n:changed',language);
            document.removeEventListener('scriptneko:game-installation-changed',locationChanged);
        }});
    }
    return Object.freeze({mount});
});
