/* The browser owns the selected game-directory capability; the server never receives its path. */
(function(/** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationBrowser} */ root,
    /** @type {()=>import('../docs/editor-game-application.d.ts').EditorGameApplicationModule} */ factory){
    'use strict';
    const module=factory();
    if(typeof exports==='object'&&typeof require==='function')exports.mount=module.mount;
    else{
        root.ScriptNekoEditorGameApplication=module;
        const start=()=>{
            /** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationBootstrap|null} */
            let config=null;
            try{config=JSON.parse(root.document.getElementById('scriptneko-editor-bootstrap')?.textContent||'null');}catch{return;}
            if(!config?.IS_ADMIN)return;
            const ports={document:root.document,window:root,api:root.scriptNekoApi,
                projectId:config.PROJECT_ID,translate:(/** @type {string} */ key,/** @type {Record<string,string|number>|undefined} */ values)=>root.t(key,values)};
            const toggle=/** @type {HTMLButtonElement|null} */ (root.document.getElementById('game-apply-toggle'));
            const menu=root.document.getElementById('game-apply-menu'),status=root.document.getElementById('game-apply-status');
            if(!toggle||!menu||!status)return;
            const browser=()=>{
                root.ScriptNekoGameApplicationView?.dispose();
                root.ScriptNekoGameApplicationView=module.mount(ports);
            };
            const initialize=async()=>{
                const wasOpen=!menu.hidden;
                toggle.disabled=true;
                try{
                    const location=/** @type {import('../docs/native-game-application.d.ts').NativeGameLocation} */ (await root.scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(ports.projectId)+'/game-installation'));
                    if(!location||location.success!==true||typeof location.available!=='boolean')throw new Error('invalid_location');
                    toggle.removeEventListener('click',retry);
                    if(location.available){
                        if(!root.ScriptNekoNativeGameApplication)throw new Error('native_module_unavailable');
                        root.ScriptNekoGameApplicationView=root.ScriptNekoNativeGameApplication.mount({...ports,initial:location,
                            onBrowserRecovery(){browser();menu.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.click();}});
                    }else browser();
                    if(wasOpen){menu.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.disabled=false;toggle.click();}
                }catch{
                    status.textContent=root.t('gameApply.failed');
                    toggle.addEventListener('click',retry);
                }finally{toggle.disabled=false;}
            };
            const retry=()=>{menu.hidden=false;toggle.setAttribute('aria-expanded','true');void initialize();};
            void initialize();
        };
        if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});else start();
    }
})(/** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationBrowser} */ (globalThis),function(){
    'use strict';
    /** @type {Record<string,string|undefined>} */
    const errorKeys={
        wrong_folder:'gameApply.wrongFolder',source_changed:'gameApply.sourceChanged',output_mismatch:'gameApply.outputMismatch',
        recovery_required:'gameApply.recoveryRequired',busy:'gameApply.busy',aborted:'gameApply.aborted',
        NotAllowedError:'gameApply.permission',NotReadableError:'gameApply.permission',QuotaExceededError:'gameApply.diskSpace',
        unavailable:'gameApply.noNative',not_found:'gameApply.noNative',not_ready:'gameApply.notReady',
        binding_changed:'gameApply.bindingChanged',output_download:'gameApply.downloadFailed',
        permission_denied:'gameApply.permission',storage_full:'gameApply.diskSpace',locking_unavailable:'gameApply.unsupported',
        invalid_outputs:'gameApply.outputMismatch',invalid_stream:'gameApply.outputMismatch',invalid_backup:'gameApply.recoveryRequired',
        invalid_state:'gameApply.invalidState',invalid_journal:'gameApply.invalidState',invalid_metadata:'gameApply.invalidState',
        directory_store_unavailable:'gameApply.rememberFailed',directory_store_invalid:'gameApply.rememberFailed',
        directory_store_failed:'gameApply.rememberFailed'
    };
    /** @param {import('../docs/editor-game-application.d.ts').EditorGameApplicationPorts} ports
     * @returns {Readonly<import('../docs/editor-game-application.d.ts').EditorGameApplicationController>|null} */
    function mount({document,window,api,projectId,translate:t}){
        const root=document.getElementById('game-apply');
        if(!root)return null;
        const toggle=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-toggle')),menu=/** @type {HTMLElement} */ (document.getElementById('game-apply-menu'));
        const choose=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-folder')),folderName=/** @type {HTMLElement} */ (document.getElementById('game-apply-folder-name'));
        const confirm=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-confirm')),backup=/** @type {HTMLInputElement} */ (document.getElementById('game-apply-backup'));
        const images=/** @type {HTMLInputElement} */ (document.getElementById('game-apply-images'));
        const imageHelp=/** @type {HTMLElement} */ (document.getElementById('game-apply-images-help'));
        const recover=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-recover')),status=/** @type {HTMLElement} */ (document.getElementById('game-apply-status'));
        const meter=/** @type {HTMLElement} */ (document.getElementById('game-apply-meter')),progress=/** @type {HTMLProgressElement} */ (document.getElementById('game-apply-progress'));
        const progressText=/** @type {HTMLElement} */ (document.getElementById('game-apply-progress-text'));
        const cancel=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-cancel'));
        const supported=window.isSecureContext&&typeof window.showDirectoryPicker==='function'
            &&!!window.navigator.locks&&!!window.ScriptNekoGameApplication&&!!window.sha256;
        const exporter=window.ScriptNekoNativeGameExport?.createClient({api,EventSource:window.EventSource});
        /** @type {import('../docs/editor-game-application.d.ts').GameApplicationDirectory|null} */ let directory=null;
        /** @type {import('../docs/game-application.d.ts').GameApplicationPlan|null} */ let plan=null;
        let loading=false,busy=false,selecting=false,pendingRecovery=false,disposed=false;
        let cancellationRequested=false,cancellingExport=false,restoringActive=false,committing=false;
        /** @type {{id:string;includeImages:boolean}|null} */ let activeExport=null;
        /** @type {{id:string;includeImages:boolean}|null} */ let unconfirmedExport=null;
        /** @type {AbortController|null} */ let controller=null;
        /** @type {Map<string,string>} */ let outputs=new Map();
        /** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationProgress|null} */ let latest=null;
        let lastPaint=0;
        /** @type {Promise<void>|null} */ let loadPromise=null;
        const endpoint='/api/v1/projects/'+encodeURIComponent(projectId)+'/game-assets/application-plan';
        /** @param {string} code */
        const failure=code=>Object.assign(new Error(code),{code});
        /** @type {Readonly<import('../docs/game-directory-store.d.ts').GameDirectoryStore>|null} */ let directoryStore=null;
        try{
            const scope=window.ScriptNekoBrowserScope,stores=window.ScriptNekoGameDirectoryStore;
            if(!scope||!stores)throw failure('directory_store_unavailable');
            directoryStore=stores.create({indexedDB:window.indexedDB,
                key:scope.key(scope.editor(document,projectId),'game-directory',1)});
        }catch{/* A missing storage capability remains visible when the menu opens. */}
        const core=supported?(/** @type {import('../docs/game-application.d.ts').GameApplicationFactory} */ (window.ScriptNekoGameApplication)).create({
            createHash:()=>(/** @type {import('../docs/editor-game-application.d.ts').GameApplicationHashFactory} */ (window.sha256)).create(),locks:window.navigator.locks,
            async fetchOutput(output,{signal}={}){
                const url=outputs.get(output.name);
                if(!url)throw failure('output_download');
                const response=await window.fetch(url,{credentials:'same-origin',redirect:'error',signal});
                if(!response.ok||!response.body)throw failure('output_download');
                return response.body;
            }
        }):null;
        function controls(){
            if(disposed)return;
            const launch=/** @type {HTMLInputElement|null} */ (document.getElementById('game-apply-launch'));
            const launchOption=document.getElementById('game-apply-launch-option');
            if(launch){launch.checked=false;launch.disabled=true;}
            if(launchOption){launchOption.title=t('gameApply.launchLocalOnly');launchOption.dataset.i18nTitle='gameApply.launchLocalOnly';}
            confirm.disabled=!supported||!directoryStore||!exporter||!plan||loading||busy||selecting||pendingRecovery||!!unconfirmedExport;
            choose.disabled=!supported||!directoryStore||!plan||loading||busy||selecting||!!unconfirmedExport;
            backup.disabled=busy||selecting;
            images.disabled=!supported||busy||selecting||loading||pendingRecovery;imageHelp.hidden=images.checked;
            recover.hidden=!pendingRecovery;recover.disabled=busy||selecting||!directory||!!unconfirmedExport;
            cancel.hidden=(!busy||restoringActive)&&!unconfirmedExport;
            cancel.disabled=cancellingExport||committing||latest?.phase==='rolling_back'||busy&&cancellationRequested;
            const cancelKey=(cancellationRequested&&!unconfirmedExport)||cancellingExport?'gameApply.cancelling':'gameApply.cancel';
            cancel.textContent=t(cancelKey);cancel.dataset.i18n=cancelKey;
            menu.setAttribute('aria-busy',String(loading||busy||selecting));
        }
        /** @param {string} key @param {boolean} [error] @param {Record<string,string|number>} [values] */
        function message(key,error=false,values){
            if(disposed)return;
            status.textContent=t(key,values);status.dataset.i18n=key;
            if(values)status.dataset.i18nValues=JSON.stringify(values);else delete status.dataset.i18nValues;
            status.toggleAttribute('data-error',error);
            if(error){
                status.dataset.phase='error';latest=null;
                if(!meter.hidden){progress.hidden=true;progressText.textContent=status.textContent;meter.dataset.error='true';meter.dataset.phase='error';}
            }else if(key==='gameApply.cancelled'||key==='gameApply.restored'||key.startsWith('gameApply.completed')||key==='gameApply.noChanges'){
                meter.dataset.phase=key==='gameApply.cancelled'?'cancelled':'completed';
                delete meter.dataset.error;progress.hidden=key==='gameApply.cancelled';
                progressText.textContent=status.textContent;progressText.title=status.textContent;
            }else if(key==='gameApply.ready'&&directory){
                status.textContent='✓ '+t('gamePatch.previewFolder')+' — '+directory.name;delete status.dataset.i18n;meter.hidden=true;
            }
        }
        /** @param {import('../docs/editor-game-application.d.ts').EditorGameApplicationProgress} value @param {boolean} [force] */
        function paint(value,force=false){
            if(disposed)return;
            const previous=latest;latest=value;
            if(value.phase==='committing'||value.phase==='completed')committing=true;
            controls();
            const now=window.performance.now();
            if(!force&&previous?.phase===value.phase&&now-lastPaint<80)return;
            lastPaint=now;
            delete meter.dataset.error;
            const phase=value.phase,terminal=['completed','recovery_required'].includes(phase);
            const key='gameApply.phase.'+phase;
            const percentage=Number.isFinite(value.done)&&Number.isFinite(value.total)&&(/** @type {number} */ (value.total))>0
                ?Math.max(0,Math.min(terminal?100:99,Math.floor((/** @type {number} */ (value.done))/(/** @type {number} */ (value.total))*100))):null;
            meter.hidden=false;progress.hidden=false;meter.dataset.phase=phase;
            if(phase==='completed'){progress.max=100;progress.value=100;}
            else if(percentage===null)progress.removeAttribute('value');else{progress.max=100;progress.value=percentage;}
            const label=t(key)+(percentage===null?'':' · '+(phase==='completed'?100:percentage)+'%');
            progressText.textContent=label;progressText.title=value.file||label;
            status.textContent=label;delete status.dataset.i18n;delete status.dataset.i18nValues;
            status.dataset.phase=phase;status.toggleAttribute('data-error',phase==='recovery_required');
        }
        /** @returns {Promise<import('../docs/game-application.d.ts').GameApplicationPlan>} */
        async function fetchPlan(){
            const value=await api.request(/** @type {string} */ (endpoint));
            if(value?.schema_version!==1||value.project_id!==projectId||!Array.isArray(value.files))throw failure('binding_changed');
            return value;
        }
        async function load(){
            if(loadPromise)return loadPromise;
            loading=true;message(supported?'gameApply.loading':'gameApply.unsupported');controls();
            if(!supported){loading=false;controls();return;}
            loadPromise=(async()=>{
                let fetched=false;
                try{
                    plan=await fetchPlan();fetched=true;
                    if(disposed)return;
                    if(!directoryStore)throw failure('directory_store_unavailable');
                    const remembered=await directoryStore.get();
                    if(disposed)return;
                    if(remembered){
                        directory=/** @type {import('../docs/editor-game-application.d.ts').GameApplicationDirectory} */ (remembered.handle);
                        folderName.textContent=directory.name;delete folderName.dataset.i18n;
                        if(remembered.permission!=='granted'){message('gameApply.permission');return;}
                        await inspect();
                    }
                    if(!pendingRecovery)message('gameApply.ready');
                }
                catch(cause){
                    const error=/** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationFailure} */ (cause);
                    if(!fetched)plan=null;
                    message(errorKeys[/** @type {string} */ (error.code)]||(error.status===404?'gameApply.noNative':'gameApply.failed'),true);
                }
                finally{loading=false;loadPromise=null;controls();}
            })();
            return loadPromise;
        }
        async function inspect(){
            if(!directory||!plan)return;
            const state=await (/** @type {import('../docs/game-application.d.ts').GameApplicationClient} */ (core)).inspect(directory,{plan});
            pendingRecovery=state.pending;
            if(pendingRecovery){message('gameApply.recoveryRequired',true);status.dataset.phase='recovery_required';}
            controls();
        }
        async function selectFolder(){
            if(selecting||loading||busy||!supported||!plan||!directoryStore)return false;
            selecting=true;controls();
            try{
                // Call the picker directly from the user gesture, before any network read.
                const selected=await (/** @type {NonNullable<import('../docs/editor-game-application.d.ts').EditorGameApplicationRuntime['showDirectoryPicker']>} */ (window.showDirectoryPicker))({id:'scriptneko-game-application',mode:'readwrite',...(directory?{startIn:directory}:{})});
                if(disposed)return false;
                // Commit the capability before replacing the current in-memory selection.
                // Failed persistence must never be presented as a remembered folder.
                const saved=await directoryStore.set(selected);
                if(disposed)return false;
                directory=selected;folderName.textContent=selected.name;delete folderName.dataset.i18n;
                pendingRecovery=false;
                if(saved.permission!=='granted'){message('gameApply.permission');return true;}
                await inspect();
                if(!pendingRecovery)message('gameApply.ready');
                return true;
            }catch(cause){
                const error=/** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationFailure} */ (cause);
                if(error.name!=='AbortError')message(errorKeys[/** @type {string} */ (error.code)]||errorKeys[error.name]||'gameApply.failed',true);
                return false;
            }finally{selecting=false;controls();}
        }
        async function permission(){
            if(!directory&&!await selectFolder())return false;
            if(!directory) return false;
            if(await directory.queryPermission({mode:'readwrite'})!=='granted'
                &&(typeof directory.requestPermission!=='function'||await directory.requestPermission({mode:'readwrite'})!=='granted'))throw failure('NotAllowedError');
            return true;
        }
        /** @param {{id:string;includeImages:boolean}} operation */
        async function stopExport(operation){
            if(!exporter)throw failure('output_download');
            cancellingExport=true;controls();
            try{
                const receipt=await exporter.cancel(projectId,operation.id);
                if(receipt.selection.include_images!==operation.includeImages)throw failure('binding_changed');
                const terminal=await exporter.wait(projectId,operation.id,{initial:receipt,
                    onProgress:()=>paint({phase:'cancelling'},true)});
                if(!['cancelled','ready','failed'].includes(terminal.state))throw failure('output_download');
            }finally{cancellingExport=false;controls();}
        }
        function cancelled(){
            paint({phase:'cancelled',done:0,total:1},true);message('gameApply.cancelled');status.dataset.phase='cancelled';
        }
        async function cancelling(){
            if(cancel.disabled||disposed)return;
            if(unconfirmedExport){
                const operation=unconfirmedExport;
                try{
                    await stopExport(operation);
                }catch{message('gameApply.cancelUnconfirmed',true);controls();return;}
                unconfirmedExport=null;
                try{await inspect();}
                catch{pendingRecovery=true;message('gameApply.recoveryRequired',true);}
                if(!pendingRecovery)cancelled();
                controls();
                return;
            }
            if(!busy||restoringActive||!controller||committing)return;
            cancellationRequested=true;
            controller.abort(failure('aborted'));
            paint({phase:'cancelling'},true);controls();
        }
        async function run(restoring=false){
            if(busy||selecting||loading||unconfirmedExport||!plan||!supported||!directoryStore||!exporter||(!restoring&&pendingRecovery))return;
            try{if(!(await permission()))return;}
            catch(cause){
                const error=/** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationFailure} */ (cause);message(errorKeys[/** @type {string} */ (error.code)]||errorKeys[error.name]||'gameApply.permission',true);return;}
            if(busy||disposed)return;
            busy=true;restoringActive=restoring;committing=false;cancellationRequested=false;activeExport=null;latest=null;
            controller=new AbortController();controls();
            const includeImages=images.checked;
            const signal=controller.signal;
            try{
                await inspect();
                if(restoring){
                    const result=await (/** @type {import('../docs/game-application.d.ts').GameApplicationClient} */ (core)).recover(/** @type {import('../docs/editor-game-application.d.ts').GameApplicationDirectory} */ (directory),{plan,onProgress:value=>paint(value)});
                    pendingRecovery=false;paint({phase:'completed',done:1,total:1},true);
                    message(result.status==='recovered'?'gameApply.restored':result.status==='completed'?'gameApply.completed':'gameApply.ready');
                    status.dataset.phase='completed';return;
                }
                if(pendingRecovery)return;
                if(signal.aborted)throw failure('aborted');
                paint({phase:'exporting'},true);
                const operationId=api.operationId();
                activeExport={id:operationId,includeImages};
                // The command acknowledgement is needed even if the user asks
                // to cancel meanwhile. Aborting this POST only loses evidence
                // of admission; cancellation is a separate durable command.
                const initial=await exporter.prepare(projectId,operationId,{include_images:includeImages});
                if(signal.aborted)throw failure('aborted');
                const ready=await exporter.wait(projectId,operationId,{signal,initial,
                    onProgress:value=>paint({phase:'exporting',done:value.progress?.done,total:value.progress?.total})});
                if(ready.state!=='ready'||ready.selection.include_images!==includeImages)throw failure('output_download');
                const fresh=await fetchPlan();
                if(signal.aborted)throw failure('aborted');
                if(fresh.fingerprint!==plan.fingerprint||ready.source_import_id!==fresh.source_import_id)throw failure('binding_changed');
                outputs=new Map(exporter.downloads(ready).map(output=>[output.name,output.url]));
                const result=await (/** @type {import('../docs/game-application.d.ts').GameApplicationClient} */ (core)).apply(/** @type {import('../docs/editor-game-application.d.ts').GameApplicationDirectory} */ (directory),{plan:fresh,outputs:ready.outputs,operationId,
                    backup:backup.checked,onProgress:value=>paint(value),signal});
                paint({phase:'completed',done:1,total:1},true);
                message(result.changed===0?'gameApply.noChanges':result.cleanupPending?'gameApply.completedCleanup':result.backup?'gameApply.completedBackup':'gameApply.completed');
                status.dataset.phase='completed';
            }catch(cause){
                const error=/** @type {import('../docs/editor-game-application.d.ts').EditorGameApplicationFailure} */ (cause);
                if(cancellationRequested){
                    // Core.apply has already finished its non-cancellable
                    // rollback before rejecting. Stop its export worker too.
                    try{await inspect();}catch{pendingRecovery=true;}
                    if(activeExport)try{await stopExport(activeExport);}
                    catch{unconfirmedExport=activeExport;}
                    if(pendingRecovery)message('gameApply.recoveryRequired',true);
                    else if(unconfirmedExport)message('gameApply.cancelUnconfirmed',true);
                    else cancelled();
                }else{
                    message(errorKeys[/** @type {string} */ (error.code)]||errorKeys[error.name]||'gameApply.failed',true);
                    try{await inspect();}catch{pendingRecovery=true;controls();}
                }
            }finally{busy=false;restoringActive=false;controller=null;activeExport=null;outputs.clear();controls();}
        }
        function close(){menu.hidden=true;toggle.setAttribute('aria-expanded','false');}
        function clickToggle(){
            if(!menu.hidden){close();return;}
            menu.hidden=false;toggle.setAttribute('aria-expanded','true');
            if(!plan&&!loading)void load();else controls();
        }
        /** @param {MouseEvent} event */
        function outside(event){if(!(/** @type {HTMLElement} */ (root)).contains(/** @type {Node|null} */ (event.target)))close();}
        /** @param {KeyboardEvent} event */
        function keydown(event){if(event.key==='Escape'&&!menu.hidden){close();toggle.focus();event.preventDefault();}}
        /** @param {BeforeUnloadEvent} event */
        function unloading(event){if(busy||unconfirmedExport){event.preventDefault();event.returnValue='';}}
        const choosing=()=>void selectFolder(),applying=()=>void run(),restoring=()=>void run(true);
        images.addEventListener('change',controls);
        const dismiss=meter.querySelector('.sn-meter-dismiss');
        const hideNotice=()=>{meter.hidden=true;};
        dismiss?.addEventListener('click',hideNotice);
        cancel.addEventListener('click',cancelling);
        const language=()=>{if(latest)paint(latest,true);};
        toggle.addEventListener('click',clickToggle);choose.addEventListener('click',choosing);
        confirm.addEventListener('click',applying);recover.addEventListener('click',restoring);
        document.addEventListener('click',outside);document.addEventListener('keydown',keydown);
        document.addEventListener('i18n:changed',language);window.addEventListener('beforeunload',unloading);
        controls();
        return Object.freeze({dispose(){
            disposed=true;controller?.abort();close();
            toggle.removeEventListener('click',clickToggle);choose.removeEventListener('click',choosing);
            confirm.removeEventListener('click',applying);recover.removeEventListener('click',restoring);
            images.removeEventListener('change',controls);
            dismiss?.removeEventListener('click',hideNotice);cancel.removeEventListener('click',cancelling);
            document.removeEventListener('click',outside);document.removeEventListener('keydown',keydown);
            document.removeEventListener('i18n:changed',language);window.removeEventListener('beforeunload',unloading);
        }});
    }
    return Object.freeze({mount});
});
