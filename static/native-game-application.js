/* Native application uses the same remembered host installation as Run game. */
(function(/** @type {import('../docs/native-game-application.d.ts').NativeApplicationBrowser} */ root,
    /** @type {()=>import('../docs/native-game-application.d.ts').NativeApplicationModule} */ factory){
    'use strict';
    const module=factory();
    if(typeof exports==='object'&&typeof require==='function')exports.mount=module.mount;
    else root.ScriptNekoNativeGameApplication=module;
})(/** @type {import('../docs/native-game-application.d.ts').NativeApplicationBrowser} */ (globalThis),function(){
    'use strict';
    /** @type {Record<string,string|undefined>} */
    const errors={wrong_folder:'gameApply.wrongFolder',source_changed:'gameApply.sourceChanged',directory_changed:'gameApply.sourceChanged',
        output_mismatch:'gameApply.outputMismatch',permission_denied:'gameApply.permission',storage_full:'gameApply.diskSpace',export_failed:'gameApply.exportFailed',
        bc1_alpha_ambiguous:'gameAssets.bc1AlphaUnsupported',
        bc1_palette_unsupported:'gameAssets.bc1PaletteUnsupported',
        recovery_required:'gameApply.recoveryRequired',invalid_journal:'gameApply.invalidState',invalid_state:'gameApply.invalidState',
        foreign_recovery_required:'gameApply.browserRecovery',binding_changed:'gameApply.bindingChanged',
        busy:'gameApply.busy',conflict:'gameApply.busy',location_changed:'gameApply.locationChanged',executable_required:'gameApply.launchChooseExe',not_found:'gameApply.noNative',not_ready:'gameApply.notReady'};
    /** @typedef {{operation_id:string;kind:'apply'|'recover'|'folder';request?:{operation_id:string;location_revision?:string;backup?:boolean;launch_game?:boolean;include_images?:boolean}}} Pending */
    /** @param {unknown} item @returns {item is Pending} */
    const validPending=item=>{
        const value=/** @type {Pending} */ (item);
        if(!value||typeof value.operation_id!=='string'||!/^[a-f0-9]{32}$/.test(value.operation_id)
            ||!['apply','recover','folder'].includes(value.kind))return false;
        if(value.request===undefined)return true;
        const body=value.request,fields=value.kind==='folder'?['operation_id']:value.kind==='apply'
            ?['operation_id','location_revision','backup','launch_game','include_images']:['operation_id','location_revision'];
        return !!body&&body.operation_id===value.operation_id&&Object.keys(body).length===fields.length
            &&Object.keys(body).every(field=>fields.includes(field))
            &&(value.kind==='folder'||typeof body.location_revision==='string'&&/^[a-f0-9]{64}$/.test(body.location_revision))
            &&(value.kind!=='apply'||typeof body.backup==='boolean'&&typeof body.launch_game==='boolean'&&typeof body.include_images==='boolean');
    };
    /** @param {import('../docs/native-game-application.d.ts').NativeApplicationPorts} ports */
    function mount({document,window,api,projectId,initial,translate:t,onBrowserRecovery}){
        const root=document.getElementById('game-apply');if(!root)return null;
        const toggle=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-toggle'));
        const menu=/** @type {HTMLElement} */ (document.getElementById('game-apply-menu'));
        const choose=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-folder'));
        const name=/** @type {HTMLElement} */ (document.getElementById('game-apply-folder-name'));
        const confirm=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-confirm'));
        const backup=/** @type {HTMLInputElement} */ (document.getElementById('game-apply-backup'));
        const images=/** @type {HTMLInputElement} */ (document.getElementById('game-apply-images'));
        const imageHelp=/** @type {HTMLElement} */ (document.getElementById('game-apply-images-help'));
        const launch=/** @type {HTMLInputElement} */ (document.getElementById('game-apply-launch'));
        const launchOption=/** @type {HTMLLabelElement} */ (document.getElementById('game-apply-launch-option'));
        const recover=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-recover'));
        const status=/** @type {HTMLElement} */ (document.getElementById('game-apply-status'));
        const meter=/** @type {HTMLElement} */ (document.getElementById('game-apply-meter'));
        const progress=/** @type {HTMLProgressElement} */ (document.getElementById('game-apply-progress'));
        const progressText=/** @type {HTMLElement} */ (document.getElementById('game-apply-progress-text'));
        const cancel=/** @type {HTMLButtonElement} */ (document.getElementById('game-apply-cancel'));
        const base='/api/v1/projects/'+encodeURIComponent(projectId)+'/game-installation';
        let location=initial,busy=false,disposed=false,recovery=false,foreign=false,blocked=false,missing=false,key='',revision=0;
        /** @type {Pending|null} */ let pending=null;
        /** @type {import('../docs/native-game-application.d.ts').NativeApplicationReceipt|null} */ let application=null;
        let cancelSending=false;
        /** @type {EventSource|null} */ let stream=null;
        /** @type {number|undefined} */ let timer;
        let lastMessage='gameApply.ready',lastError=false;
        function controls(){
            confirm.disabled=busy||!!pending||blocked||recovery||!location.directory||!location.revision;
            choose.disabled=busy||!!pending||blocked||recovery;
            backup.disabled=busy||!!pending;
            images.disabled=busy||!!pending||blocked||recovery;imageHelp.hidden=images.checked;
            launch.disabled=busy||!!pending||blocked||recovery||!location.executable;
            if(!pending&&!location.executable)launch.checked=false;
            if(!location.executable){launchOption.title=t('gameApply.launchChooseExe');launchOption.dataset.i18nTitle='gameApply.launchChooseExe';}
            else{launchOption.title='';delete launchOption.dataset.i18nTitle;}
            recover.hidden=!recovery&&!pending;recover.disabled=busy||!!stream;
            const recoverKey=pending?(missing?'gameLaunch.retryOriginal':'gameLaunch.reconcile'):foreign?'gameApply.recoverBrowser':'gameApply.recover';
            recover.textContent=t(recoverKey);recover.dataset.i18n=recoverKey;
            menu.setAttribute('aria-busy',String(busy||!!stream||!!pending));
            const active=pending?.kind==='apply'&&application?.operation_id===pending.operation_id
                &&['preparing','running','launching'].includes(application.state);
            cancel.hidden=!active;
            cancel.disabled=!active||cancelSending||!!application?.cancellation_requested
                ||application?.state==='launching'||['committing','completed','rolling_back','recovery_required'].includes(application?.progress.phase||'');
            const cancelKey=cancelSending||application?.cancellation_requested?'gameApply.cancelling':'gameApply.cancel';
            cancel.textContent=t(cancelKey);cancel.dataset.i18n=cancelKey;
            name.textContent=location.directory?.name||t('gameApply.noFolder');
            if(location.directory)delete name.dataset.i18n;else name.dataset.i18n='gameApply.noFolder';
        }
        /** @param {string} message @param {boolean} [error] */
        function say(message,error=false){
            // The menu and floating progress panel must describe the same outcome.
            if(message==='gameApply.ready'&&location.directory&&!recovery){
                status.textContent='✓ '+t('gamePatch.previewFolder')+' — '+location.directory.name;delete status.dataset.i18n;
                status.removeAttribute('data-error');delete status.dataset.phase;
                lastMessage=message;lastError=false;meter.hidden=true;
                return;
            }
            lastMessage=message;lastError=error;status.textContent=t(message);status.dataset.i18n=message;
            status.toggleAttribute('data-error',error);
            if(error){
                status.dataset.phase='error';meter.hidden=false;meter.dataset.error='true';
                meter.dataset.phase='error';progress.hidden=true;progressText.textContent=status.textContent;
            }else if(message==='gameApply.cancelled'||message==='gameApply.restored'||message.startsWith('gameApply.completed')||message==='gameApply.noChanges'){
                delete meter.dataset.error;
                meter.dataset.phase=message==='gameApply.cancelled'?'cancelled':'completed';
                progress.hidden=message==='gameApply.cancelled';
                progressText.textContent=status.textContent;
            }
        }
        /** @param {import('../docs/native-game-application.d.ts').NativeApplicationReceipt} receipt */
        function failure(receipt){say(errors[receipt.error?.code||'']||'gameApply.failed',true);}
        function stop(){stream?.close();stream=null;if(timer!==undefined)window.clearTimeout(timer);timer=undefined;}
        /** @param {Pending} item */
        function remember(item){
            window.sessionStorage.setItem(key,JSON.stringify(item));
            if(window.sessionStorage.getItem(key)!==JSON.stringify(item))throw new Error('storage');
            pending=item;
        }
        function retire(){pending=null;missing=false;stop();try{window.sessionStorage.removeItem(key);}catch{blocked=true;}}
        /** @param {{phase:string;done?:number;total?:number}} value */
        function paint(value){
            meter.hidden=false;progress.hidden=false;delete meter.dataset.error;
            const phase=value.phase==='restoring'?'rolling_back':['exporting','checking','staging','backup','applying','committing','launching','rolling_back','cancelling','cancelled','completed','recovery_required'].includes(value.phase)?value.phase:'checking';
            meter.dataset.phase=phase;
            const message=t('gameApply.phase.'+phase);
            const percentage=Number.isFinite(value.done)&&Number.isFinite(value.total)&&(value.total||0)>0
                ?Math.max(0,Math.min(phase==='completed'?100:99,Math.floor((value.done||0)/(value.total||1)*100))):null;
            if(percentage===null)progress.removeAttribute('value');else{progress.max=100;progress.value=percentage;}
            const label=message+(percentage===null?'':' · '+percentage+'%');
            status.textContent=label;delete status.dataset.i18n;status.dataset.phase=phase;
            status.toggleAttribute('data-error',false);progressText.textContent=label;
        }
        function changed(){document.dispatchEvent(new window.CustomEvent('scriptneko:game-installation-changed'));}
        /** @param {unknown} item */
        function accept(item){
            const value=/** @type {import('../docs/native-game-application.d.ts').NativeApplicationReceipt|import('../docs/native-game-application.d.ts').NativeFolderReceipt} */ (item);
            if(!pending||!value||value.success!==true||value.operation_id!==pending.operation_id||value.kind!==pending.kind
                ||!Number.isSafeInteger(value.revision)||value.revision<1)throw new Error('invalid_receipt');
            missing=false;
            if(value.revision<revision)return;
            revision=value.revision;
            if(value.kind==='folder'){
                if(!['selecting','selected','cancelled','failed'].includes(value.state))throw new Error('invalid_folder_receipt');
                if(value.state==='selecting'){say('gameApply.choosingFolder');controls();return;}
                if(value.state==='selected'){
                    if(!value.binding||typeof value.binding.name!=='string'||/[\\/\x00-\x1f]/.test(value.binding.name))throw new Error('invalid_folder_binding');
                    location={...location,directory:{name:value.binding.name},revision:null};say('gameApply.ready');
                }else if(value.state==='failed')say(errors[value.error?.code||'']||'gameApply.failed',true);
                else say('gameApply.ready');
                retire();controls();changed();return;
            }
            if(!['preparing','running','launching','completed','failed','cancelled','recovery_required'].includes(value.state)
                ||!value.progress||typeof value.cancellation_requested!=='boolean')throw new Error('invalid_application_receipt');
            application=value;
            if(value.state==='preparing'||value.state==='running'||value.state==='launching'){
                paint(value.cancellation_requested&&value.progress.phase!=='rolling_back'?{phase:'cancelling'}:value.progress);controls();return;
            }
            recovery=value.state==='recovery_required';
            foreign=value.error?.code==='foreign_recovery_required';
            if(value.state==='completed'){
                if(!value.result||!['completed','recovered','none'].includes(value.result.status))throw new Error('invalid_result');
                paint({phase:'completed',done:1,total:1});
                say(value.kind==='recover'?(value.result.status==='recovered'?'gameApply.restored':'gameApply.ready')
                    :value.result.changed===0?'gameApply.noChanges':value.result.cleanupPending?'gameApply.completedCleanup'
                    :value.result.backup?'gameApply.completedBackup':'gameApply.completed');
                if(value.launch_game){
                    if(!value.launch||!['launched','failed','uncertain'].includes(value.launch.state))throw new Error('invalid_launch_result');
                    say(value.launch.state==='launched'?'gameApply.completedLaunched':value.launch.state==='uncertain'
                        ?'gameApply.completedLaunchUncertain':'gameApply.completedLaunchFailed',value.launch.state!=='launched');
                    status.dataset.launchState=value.launch.state;
                }else delete status.dataset.launchState;
                status.dataset.phase='completed';
            }else if(value.state==='cancelled'){paint({phase:'cancelled',done:0,total:1});say('gameApply.cancelled');}
            else if(recovery)say(errors[value.error?.code||'']||'gameApply.recoveryRequired',true);
            else failure(value);
            retire();controls();changed();
        }
        function observe(){
            if(!pending||disposed)return;
            stop();const suffix=pending.kind==='folder'?'/operations/':'/applications/';
            const source=new window.EventSource(base+suffix+encodeURIComponent(pending.operation_id)+'/events');stream=source;
            source.addEventListener('progress',event=>{
                if(disposed||stream!==source||!pending)return;
                try{accept(JSON.parse((/** @type {MessageEvent<string>} */ (event)).data));}
                catch{stop();say('gameLaunch.unconfirmed',true);controls();}
            });
            const failed=()=>{if(stream!==source)return;stop();say('gameLaunch.unconfirmed',true);controls();};
            source.addEventListener('revoked',failed);source.onerror=failed;
            timer=window.setTimeout(failed,10*60*1000);controls();
        }
        async function check(){
            if(!pending||busy)return;
            busy=true;stop();controls();
            try{accept(await api.request(base+(pending.kind==='folder'?'/operations/':'/applications/')+encodeURIComponent(pending.operation_id)));if(pending)observe();}
            catch(cause){
                const error=/** @type {{status?:number}} */ (cause);
                missing=error.status===404&&!!pending?.request;
                say(missing?'gameLaunch.notAdmittedPrompt':'gameLaunch.unconfirmed',true);
            }
            finally{busy=false;controls();}
        }
        async function cancelling(){
            if(cancel.disabled||!pending||pending.kind!=='apply'||cancelSending)return;
            const operation=pending.operation_id;
            cancelSending=true;controls();
            try{
                const value=await api.request(base+'/applications/'+encodeURIComponent(operation)+'/cancel',{method:'POST',json:{}});
                if(!disposed&&pending?.operation_id===operation){accept(value);if(pending&&!stream)observe();}
            }catch{
                // A lost acknowledgement never proves that work stopped. Keep
                // observing this same durable operation and permit a safe retry.
                if(!disposed&&pending?.operation_id===operation&&!application?.cancellation_requested)say('gameApply.cancelUnconfirmed',true);
            }finally{cancelSending=false;if(!disposed)controls();}
        }
        async function refresh(){
            const result=/** @type {import('../docs/native-game-application.d.ts').NativeGameLocation} */ (await api.request(base));
            if(!result||result.success!==true||!result.available||typeof result.revision!=='string'||!/^[a-f0-9]{64}$/.test(result.revision))throw new Error('invalid_location');
            location=result;return result;
        }
        /** @param {'folder'|'apply'|'recover'} kind */
        async function command(kind){
            if(busy||pending||blocked||(kind!=='recover'&&recovery)||(kind!=='folder'&&!location.directory))return;
            const id=api.operationId();
            /** @type {Pending} */
            const operation={operation_id:id,kind,request:kind==='folder'?{operation_id:id}
                :kind==='apply'?{operation_id:id,backup:backup.checked,launch_game:launch.checked,include_images:images.checked,location_revision:location.revision||undefined}
                :{operation_id:id,location_revision:location.revision||undefined}};
            if(!validPending(operation)){say('gameApply.failed',true);return;}
            try{remember(operation);}catch{blocked=true;say('gameLaunch.storage',true);controls();return;}
            await send();
        }
        async function send(){
            if(busy||!pending?.request||blocked)return;
            const operation=pending,kind=operation.kind;
            missing=false;
            busy=true;revision=0;controls();
            if(kind==='folder')say('gameApply.choosingFolder');else paint({phase:kind==='recover'?'rolling_back':'exporting'});
            try{
                const suffix=kind==='folder'?'/directory-selections':kind==='recover'?'/recoveries':'/applications';
                accept(await api.request(base+suffix,{method:'POST',json:operation.request}));
                if(pending)observe();
            }catch(cause){
                const error=/** @type {{status?:number;code?:string}} */ (cause);
                if([400,401,403,404,409,413,429].includes(error.status||0)){retire();say(errors[error.code||'']||'gameApply.failed',true);}
                else say('gameLaunch.unconfirmed',true);
            }finally{
                busy=false;
                if(kind==='folder'&&!pending)try{await refresh();}catch{say('gameApply.failed',true);}
                controls();
            }
        }
        function close(){menu.hidden=true;toggle.setAttribute('aria-expanded','false');}
        async function open(){
            if(!menu.hidden){close();return;}
            menu.hidden=false;toggle.setAttribute('aria-expanded','true');
            try{
                const latest=await refresh();
                if(!pending){
                    const current=latest.application;
                    recovery=current?.state==='recovery_required';foreign=current?.error?.code==='foreign_recovery_required';
                    if(current&&(current.state==='preparing'||current.state==='running'||current.state==='launching')){
                        launch.checked=current.launch_game;
                        images.checked=current.include_images;
                        try{remember({operation_id:current.operation_id,kind:current.kind});}
                        catch{blocked=true;say('gameLaunch.storage',true);controls();return;}
                        revision=0;await check();
                    }else if(recovery)say(foreign?'gameApply.browserRecovery':'gameApply.recoveryRequired',true);
                    else if(current?.state==='failed')failure(current);
                    else if(current?.state==='cancelled'){paint({phase:'cancelled',done:0,total:1});say('gameApply.cancelled');}
                    else say('gameApply.ready');
                }
            }catch{say('gameApply.failed',true);}
            controls();
        }
        /** @param {MouseEvent} event */
        function outside(event){if(!root?.contains(/** @type {Node|null} */ (event.target)))close();}
        /** @param {KeyboardEvent} event */
        function keyboard(event){if(event.key==='Escape'&&!menu.hidden){close();toggle.focus();event.preventDefault();}}
        const selecting=()=>void command('folder'),applying=()=>void command('apply');
        const restoring=()=>{if(pending){if(missing)void send();else void check();}else if(foreign&&onBrowserRecovery)onBrowserRecovery();else void command('recover');};
        const language=()=>{
            if(pending&&application?.operation_id===pending.operation_id)
                paint(application.cancellation_requested&&application.progress.phase!=='rolling_back'?{phase:'cancelling'}:application.progress);
            else say(lastMessage,lastError);
            controls();
        };
        const locationChanged=()=>{if(!busy&&!pending)void refresh().then(()=>{if(lastMessage==='gameApply.ready')say(lastMessage);controls();}).catch(()=>{say('gameApply.failed',true);controls();});};
        try{
            const scope=window.ScriptNekoBrowserScope;if(!scope)throw new Error('missing_scope');
            key=scope.key(scope.editor(document,projectId),'game-installation-action',1);
            const saved=window.sessionStorage.getItem(key);
            if(saved!==null){
                const item=JSON.parse(saved);
                // In-flight receipts survive a command-contract update. An
                // incomplete old intent is read only and can never be replayed.
                const readOnly={operation_id:item?.operation_id,kind:item?.kind};
                if(validPending(item))pending=item;
                else if(validPending(readOnly))pending=readOnly;
                else throw new Error('invalid_pending');
            }
        }catch{blocked=true;say('gameLaunch.storage',true);}
        if(!pending&&initial.application){
            const prior=initial.application;
            if(prior.state==='preparing'||prior.state==='running'||prior.state==='launching'){
                launch.checked=prior.launch_game;
                images.checked=prior.include_images;
                try{remember({operation_id:prior.operation_id,kind:prior.kind});}catch{blocked=true;say('gameLaunch.storage',true);}
            }else if(prior.state==='recovery_required'){
                recovery=true;foreign=prior.error?.code==='foreign_recovery_required';
                say(foreign?'gameApply.browserRecovery':'gameApply.recoveryRequired',true);
            }
        }
        if(pending?.kind==='apply'&&typeof pending.request?.backup==='boolean')backup.checked=pending.request.backup;
        if(pending?.kind==='apply'&&typeof pending.request?.launch_game==='boolean')launch.checked=pending.request.launch_game;
        if(pending?.kind==='apply'&&typeof pending.request?.include_images==='boolean')images.checked=pending.request.include_images;
        if(!pending&&!recovery&&!blocked){
            if(initial.application?.state==='failed')failure(initial.application);
            else if(initial.application?.state==='cancelled'){paint({phase:'cancelled',done:0,total:1});say('gameApply.cancelled');}
            else say('gameApply.ready');
        }
        toggle.addEventListener('click',open);choose.addEventListener('click',selecting);confirm.addEventListener('click',applying);
        images.addEventListener('change',controls);
        const dismiss=meter.querySelector('.sn-meter-dismiss');
        const hideNotice=()=>{meter.hidden=true;};
        dismiss?.addEventListener('click',hideNotice);
        cancel.addEventListener('click',cancelling);
        recover.addEventListener('click',restoring);document.addEventListener('click',outside);document.addEventListener('keydown',keyboard);
        document.addEventListener('i18n:changed',language);document.addEventListener('scriptneko:game-installation-changed',locationChanged);
        controls();if(pending)void check();
        return Object.freeze({dispose(){disposed=true;stop();close();toggle.removeEventListener('click',open);
            choose.removeEventListener('click',selecting);confirm.removeEventListener('click',applying);recover.removeEventListener('click',restoring);
            images.removeEventListener('change',controls);
            dismiss?.removeEventListener('click',hideNotice);cancel.removeEventListener('click',cancelling);
            document.removeEventListener('click',outside);document.removeEventListener('keydown',keyboard);
            document.removeEventListener('i18n:changed',language);document.removeEventListener('scriptneko:game-installation-changed',locationChanged);}});
    }
    return Object.freeze({mount});
});
