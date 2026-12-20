/* A release consumes the existing native export. It never applies files to a local game. */
(function(/** @type {import('../docs/editor-game-patch').PatchBrowser} */ root,
    /** @type {()=>import('../docs/editor-game-patch').PatchModule} */ factory){
    'use strict';
    const module=factory();
    if(typeof exports==='object'&&typeof require==='function')Object.assign(exports,module);
    else{
        root.ScriptNekoEditorGamePatch=module;
        const start=()=>{
            let config;
            try{config=JSON.parse(root.document.getElementById('scriptneko-editor-bootstrap')?.textContent||'null');}catch{return;}
            if(!config?.IS_ADMIN)return;
            root.ScriptNekoGamePatchView=module.mount({document:root.document,window:root,api:root.scriptNekoApi,
                projectId:config.PROJECT_ID,projectName:config.PROJECT_NAME,translate:(key,values)=>root.t(key,values)});
        };
        if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});else start();
    }
})(/** @type {import('../docs/editor-game-patch').PatchBrowser} */ (globalThis),function(){
    'use strict';
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
    /** @param {unknown} value @returns {value is string} */
    const id=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
    /** @param {unknown} value @returns {value is number} */
    const count=value=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
    /** @param {string} code */
    const fail=code=>Object.assign(new Error(code),{code});
    /** @param {unknown} value @param {string} projectId @param {import('../docs/editor-game-patch').PatchDraft} draft @returns {import('../docs/editor-game-patch').PatchReceipt} */
    function receipt(value,projectId,draft){
        if(!object(value)||value.operation_id!==draft.operation_id||value.export_id!==draft.export_id||value.project_id!==projectId
            ||!count(value.revision)||!['preparing','cancelling','cancelled','ready','failed'].includes(String(value.state))
            ||typeof value.can_cancel!=='boolean'||!object(value.progress)||typeof value.progress.phase!=='string'
            ||!count(value.progress.done)||!count(value.progress.total)
            ||!(value.error===null||object(value.error)&&typeof value.error.code==='string'&&typeof value.error.message==='string'))throw fail('invalid_receipt');
        if(value.state==='ready'){
            const pack=value.package;
            if(!object(pack)||!count(pack.size)||pack.size===0||typeof pack.sha256!=='string'||!/^[a-f0-9]{64}$/.test(pack.sha256)
                ||!count(pack.changed_files)||!count(pack.payload_size)||typeof pack.runtime_version!=='string'
                ||typeof pack.filename!=='string'||!pack.filename.endsWith('.zip')||/[\\/\x00-\x1f]/.test(pack.filename))throw fail('invalid_receipt');
        }else if(value.package!==null)throw fail('invalid_receipt');
        return /** @type {import('../docs/editor-game-patch').PatchReceipt} */ (/** @type {unknown} */ (value));
    }
    /** @param {Parameters<import('../docs/editor-game-patch').PatchModule['createClient']>[0]} options */
    function createClient({api,projectId,EventSource,delay}){
        if(!id(projectId))throw fail('invalid_receipt');
        const endpoint='/api/v1/projects/'+projectId+'/game-patches';
        /** @param {import('../docs/editor-game-patch').PatchDraft} draft */
        const path=draft=>{if(!id(draft.operation_id)||!id(draft.export_id)||draft.extra_upload_id!==undefined&&!id(draft.extra_upload_id))throw fail('invalid_receipt');return endpoint+'/'+draft.operation_id;};
        /** @param {import('../docs/editor-game-patch').PatchDraft} draft @param {AbortSignal} [signal] */
        const status=async(draft,signal)=>receipt(await api.request(path(draft),{signal}),projectId,draft);
        /** @param {import('../docs/editor-game-patch').PatchDraft} draft @param {import('../docs/editor-game-patch').PatchBranding} branding */
        const create=async(draft,branding)=>{path(draft);return receipt(await api.request(endpoint,{method:'POST',json:{operation_id:draft.operation_id,export_id:draft.export_id,branding,...(draft.extra_upload_id?{extra_upload_id:draft.extra_upload_id}:{})}}),projectId,draft);};
        /** @param {import('../docs/editor-game-patch').PatchDraft} draft */
        const cancel=async draft=>receipt(await api.request(path(draft)+'/cancel',{method:'POST',json:{}}),projectId,draft);
        /** @param {number} milliseconds @param {AbortSignal} signal */
        function pause(milliseconds,signal){
            if(delay)return delay(milliseconds,signal);
            return new Promise((resolve,reject)=>{
                if(signal.aborted){reject(fail('detached'));return;}
                const abort=()=>{clearTimeout(timer);reject(fail('detached'));};
                const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve(undefined);},milliseconds);
                signal.addEventListener('abort',abort,{once:true});
            });
        }
        /** @param {import('../docs/editor-game-patch').PatchDraft} draft @param {Parameters<import('../docs/editor-game-patch').PatchClient['wait']>[1]} options */
        async function wait(draft,{initial,signal,onProgress}){
            let latest=receipt(initial||await status(draft,signal),projectId,draft);
            const active=()=>['preparing','cancelling'].includes(latest.state);
            onProgress(latest);if(!active())return latest;
            if(EventSource)return new Promise((resolve,reject)=>{
                const stream=new EventSource(path(draft)+'/events');let closed=false;
                const stop=()=>{if(closed)return;closed=true;stream.close();signal.removeEventListener('abort',abort);};
                const abort=()=>{stop();reject(fail('detached'));};
                if(signal.aborted){abort();return;}signal.addEventListener('abort',abort,{once:true});
                stream.addEventListener('progress',event=>{try{
                    const next=receipt(JSON.parse(event.data),projectId,draft);if(next.revision<latest.revision)return;
                    latest=next;onProgress(latest);if(!active()){stop();resolve(latest);}
                }catch(error){stop();reject(error);}});
                stream.addEventListener('revoked',()=>{stop();reject(fail('forbidden'));});
                stream.addEventListener('error',()=>{if(stream.readyState===2){stop();reject(fail('interrupted'));}});
            });
            let interval=2000;
            while(active()){
                await pause(interval,signal);const old=latest.revision;
                const next=await status(draft,signal);if(next.revision>=old)latest=next;onProgress(latest);
                interval=latest.revision===old?Math.min(30000,interval*2):2000;
            }
            return latest;
        }
        return Object.freeze({status,create,cancel,wait,download:(/** @type {import('../docs/editor-game-patch').PatchDraft} */ draft)=>path(draft)+'/download'});
    }
    /** @param {import('../docs/editor-game-patch').PatchExtraFile[]} files */
    function extraFilesValid(files){
        if(!Array.isArray(files)||files.length===0||files.length>4096)return false;
        let total=0;const names=new Set();
        for(const value of files){
            if(!object(value)||typeof value.path!=='string'||value.path.length>4096||value.path!==value.path.normalize('NFC')||!count(value.size))return false;
            const parts=value.path.split('/');
            if(parts.length>64||parts.some(p=>!p||p==='.'||p==='..'||p.length>255||/[\\:\x00-\x1f\x7f<>"|?*]/.test(p)||/[\uD800-\uDFFF]/u.test(p)||/[ .]$/.test(p)||/^\.scriptneko/i.test(p)||/^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/i.test(p)))return false;
            const key=value.path.toLocaleLowerCase('en-US');if(names.has(key))return false;names.add(key);
            total+=value.size;if(!Number.isSafeInteger(total)||total>16*1024**3)return false;
        }
        const directories=new Map();
        for(const value of files){const parts=value.path.split('/');for(let n=1;n<parts.length;n++){
            const prefix=parts.slice(0,n).join('/'),key=prefix.toLocaleLowerCase('en-US');
            if(names.has(key)||directories.has(key)&&directories.get(key)!==prefix)return false;
            directories.set(key,prefix);
        }}
        return true;
    }
    /** @param {unknown} value @param {string} uploadId @param {import('../docs/editor-game-patch').PatchExtraFile[]} files @returns {import('../docs/editor-game-patch').PatchExtraReceipt} */
    function extraReceipt(value,uploadId,files){
        if(!extraFilesValid(files)||!object(value)||value.upload_id!==uploadId||!['uploading','sealing','sealed','cancelled','failed'].includes(String(value.state))
            ||!Array.isArray(value.files)||value.files.length!==files.length||!count(value.total_size)||!count(value.received_size))throw fail('invalid_receipt');
        let total=0,received=0;
        for(let n=0;n<files.length;n++){
            const row=value.files[n],expected=files[n];
            if(!object(row)||row.path!==expected.path||row.size!==expected.size||!count(row.received)||row.received>expected.size)throw fail('invalid_receipt');
            if(value.state==='sealed'&&(row.received!==row.size||typeof row.sha256!=='string'||!/^[a-f0-9]{64}$/.test(row.sha256)))throw fail('invalid_receipt');
            total+=expected.size;received+=row.received;
        }
        if(total!==value.total_size||received!==value.received_size||value.state==='sealed'&&(typeof value.receipt_digest!=='string'||!/^[a-f0-9]{64}$/.test(value.receipt_digest)))throw fail('invalid_receipt');
        return /** @type {import('../docs/editor-game-patch').PatchExtraReceipt} */ (/** @type {unknown} */ (value));
    }
    /** @param {{api:import('../docs/frontend-sdk').ApiClient;projectId:string}} options */
    function createExtraClient({api,projectId}){
        if(!id(projectId))throw fail('invalid_receipt');
        const base='/api/v1/projects/'+projectId+'/game-patch-files/';
        const endpoint=(/** @type {string} */ uploadId)=>{if(!id(uploadId))throw fail('invalid_receipt');return base+uploadId;};
        /** @param {string} uploadId @param {import('../docs/editor-game-patch').PatchExtraFile[]} files @param {AbortSignal} [signal] */
        const status=async(uploadId,files,signal)=>extraReceipt(await api.request(endpoint(uploadId),{signal}),uploadId,files);
        const create=async(/** @type {string} */ uploadId,/** @type {import('../docs/editor-game-patch').PatchExtraFile[]} */ files)=>{
            if(!extraFilesValid(files))throw fail('invalid_extra_files');
            return extraReceipt(await api.request(endpoint(uploadId),{method:'POST',json:{files:files.map(({path,size})=>({path,size}))}}),uploadId,files);
        };
        /** @type {import('../docs/editor-game-patch').PatchExtraClient['upload']} */
        async function upload(uploadId,files,initial,{signal,onProgress}){
            let value=extraReceipt(initial,uploadId,files);onProgress(value);
            const active=()=>{if(signal.aborted)throw fail('detached');if(value.state==='failed')throw fail(value.error?.code||'extra_upload_failed');if(value.state==='cancelled')throw fail('extra_upload_cancelled');};
            active();
            if(value.state==='uploading'){
                for(let n=0;n<files.length;n++){
                    const source=files[n],file=source.file;
                    while(value.files[n].received<source.size){
                        active();if(!file||file.size!==source.size)throw fail('extra_reselect');
                        const offset=value.files[n].received;
                        value=extraReceipt(await api.request(endpoint(uploadId)+'/files/'+n+'?offset='+offset,{method:'PUT',headers:{'Content-Type':'application/octet-stream'},body:file.slice(offset,Math.min(source.size,offset+4*1024*1024)),signal}),uploadId,files);
                        if(value.files[n].received<=offset)throw fail('invalid_receipt');onProgress(value);
                    }
                }
                active();value=extraReceipt(await api.request(endpoint(uploadId)+'/seal',{method:'POST',json:{},signal}),uploadId,files);onProgress(value);
            }
            while(value.state==='sealing'){
                await new Promise((resolve,reject)=>{
                    if(signal.aborted){reject(fail('detached'));return;}
                    const abort=()=>{clearTimeout(timer);reject(fail('detached'));};
                    const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve(undefined);},1500);signal.addEventListener('abort',abort,{once:true});
                });
                value=await status(uploadId,files,signal);onProgress(value);active();
            }
            active();if(value.state!=='sealed')throw fail('invalid_receipt');return value;
        }
        return Object.freeze({create,status,upload,cancel:(/** @type {string} */ uploadId)=>api.request(endpoint(uploadId),{method:'DELETE'})});
    }
    const limits={title:160,version:40,author:120,accent:7,welcome:4000,instructions:4000,changelog:4000,credits:4000,completion:2000,readme_text:20000};
    const defaultColors={background:'#101322',surface:'#1b2035',field:'#242a43',text:'#f0edff',muted:'#b5b5cf',border:'#373b59',accent_text:'#ffffff',progress:'#9674ed'};
    const preferenceLimit=2_750_000;
    /** @param {unknown} value @returns {value is NonNullable<import('../docs/editor-game-patch').PatchBranding['banner']>} */
    function savedBanner(value){
        if(!object(value)||Object.keys(value).length!==2||value.mime!=='image/png'||typeof value.data!=='string'
            ||value.data.length===0||value.data.length>=1_900_000||!/^[A-Za-z0-9+/]+={0,2}$/.test(value.data)||!value.data.startsWith('iVBORw0KGgo'))return false;
        try{
            const header=atob(value.data.slice(0,44));
            const size=(/** @type {number} */ offset)=>[0,1,2,3].reduce((total,n)=>total*256+header.charCodeAt(offset+n),0);
            return header.slice(12,16)==='IHDR'&&size(16)===1160&&size(20)===290;
        }catch{return false;}
    }
    /** @param {unknown} value @returns {value is {mime:'image/png';data:string}} */
    function savedIcon(value){
        if(!object(value)||Object.keys(value).length!==2||value.mime!=='image/png'||typeof value.data!=='string'
            ||!value.data||value.data.length>699052||!/^[A-Za-z0-9+/]+={0,2}$/.test(value.data)||!value.data.startsWith('iVBORw0KGgo'))return false;
        try{const header=atob(value.data.slice(0,44));const size=(/** @type {number} */ offset)=>[0,1,2,3].reduce((total,n)=>total*256+header.charCodeAt(offset+n),0);
            return header.slice(12,16)==='IHDR'&&size(16)===256&&size(20)===256;}catch{return false;}
    }
    /** @param {import('../docs/editor-game-patch').PatchPorts} ports */
    function mount({document,window,api,projectId,projectName,translate:t}){
        const dialog=/** @type {HTMLDialogElement|null} */ (document.getElementById('game-patch-dialog'));
        const toggle=document.getElementById('game-patch-toggle');if(!dialog||!toggle)return null;
        const form=/** @type {HTMLFormElement} */ (document.getElementById('game-patch-form'));
        const create=/** @type {HTMLButtonElement} */ (document.getElementById('game-patch-create'));
        const check=/** @type {HTMLButtonElement} */ (document.getElementById('game-patch-check'));
        const cancel=/** @type {HTMLButtonElement} */ (document.getElementById('game-patch-cancel'));
        const close=/** @type {HTMLButtonElement} */ (document.getElementById('game-patch-close'));
        const download=/** @type {HTMLAnchorElement} */ (document.getElementById('game-patch-download'));
        const status=/** @type {HTMLElement} */ (document.getElementById('game-patch-status'));
        const errorDetails=/** @type {HTMLDetailsElement} */ (document.getElementById('game-patch-error-details'));
        const errorText=/** @type {HTMLElement} */ (document.getElementById('game-patch-error-text'));
        const progress=/** @type {HTMLProgressElement} */ (document.getElementById('game-patch-progress'));
        const estimate=typeof createGameProgress==='function'?createGameProgress(document.documentElement.lang):null;
        const imageChoice=/** @type {HTMLInputElement} */ (document.getElementById('game-patch-images'));
        const bannerInput=/** @type {HTMLInputElement} */ (document.getElementById('game-patch-banner'));
        const bannerRemove=/** @type {HTMLButtonElement} */ (document.getElementById('game-patch-banner-remove'));
        const iconInput=/** @type {HTMLInputElement|null} */ (document.getElementById('game-patch-icon'));
        const iconRemove=/** @type {HTMLButtonElement|null} */ (document.getElementById('game-patch-icon-remove'));
        const previewIcon=/** @type {HTMLImageElement|null} */ (document.getElementById('game-patch-preview-icon'));
        const previewBanner=/** @type {HTMLImageElement} */ (document.getElementById('game-patch-preview-banner'));
        const previewArt=/** @type {HTMLElement} */ (document.getElementById('game-patch-art'));
        const preferenceStatus=/** @type {HTMLElement} */ (document.getElementById('game-patch-preference-status'));
        const extraFilesInput=/** @type {HTMLInputElement} */ (document.getElementById('game-patch-extra-files'));
        const extraFolderInput=/** @type {HTMLInputElement} */ (document.getElementById('game-patch-extra-folder'));
        const extraList=/** @type {HTMLElement} */ (document.getElementById('game-patch-extra-list'));
        const extraCount=/** @type {HTMLElement} */ (document.getElementById('game-patch-extra-count'));
        const extraStatus=/** @type {HTMLElement} */ (document.getElementById('game-patch-extra-status'));
        const extraClear=/** @type {HTMLButtonElement} */ (document.getElementById('game-patch-extra-clear'));
        const exporter=window.ScriptNekoNativeGameExport?.createClient({api,EventSource:window.EventSource});
        const client=createClient({api,projectId,EventSource:window.EventSource});
        const extraClient=createExtraClient({api,projectId});
        /** @type {Array<import('../docs/editor-game-patch').PatchExtraFile & {file?:File}>} */ let selectedExtras=[];
        /** @type {import('../docs/editor-game-patch').PatchExtraReceipt|null} */ let latestExtra=null;
        /** @type {string|undefined} */ let extraUploadId;
        /** @type {import('../docs/editor-game-patch').PatchDraft|null} */ let draft=null;
        /** @type {import('../docs/editor-game-patch').PatchReceipt|null} */ let latest=null;
        /** @type {import('../docs/editor-game-patch').PatchBranding['banner']} */ let banner=null;
        /** @type {import('../docs/editor-game-patch').PatchBranding['icon']} */ let customIcon=null;
        let iconLoading=false,iconVersion=0;
        /** @type {AbortController|null} */ let observer=null;
        /** @type {{kind:'export'|'patch';id:string;loaded:boolean}|null} */ let failureDetails=null;
        let loaded=false,checking=false,available=false,busy=false,disposed=false,uncertain=false,exportReady=false,bannerLoading=false,bannerVersion=0,runVersion=0;
        let storageKey='',legacyStorageKey='',operationKey='',storageAvailable=true;
        /** @param {string} name */
        const field=name=>/** @type {HTMLInputElement|HTMLTextAreaElement} */ (form.elements.namedItem(name));
        field('title').value=projectName;
        for(const [name,color] of Object.entries(defaultColors))field('color_'+name).value=color;
        /** @param {string} key @param {boolean} [error] */
        function message(key,error=false){
            dialog?.toggleAttribute('data-unavailable',key==='gamePatch.unsupported');
            bannerInput.setAttribute('aria-invalid',String(key==='gamePatch.invalidBanner'));
            iconInput?.setAttribute('aria-invalid',String(key==='gamePatch.invalidIcon'));
            status.textContent=t(key);status.dataset.i18n=key;status.toggleAttribute('data-error',error);if(!error){failureDetails=null;errorDetails.hidden=true;errorDetails.open=false;errorText.textContent='';}}
        /** @param {'export'|'patch'} kind @param {string} identity @param {string|undefined} code */
        function showFailure(kind,identity,code){
            message(kind==='export'&&errorKey(code)==='gamePatch.failed'?'gamePatch.exportFailed':errorKey(code),true);
            progress.hidden=true;
            if(code==='stream_write_unsupported'){
                imageChoice.scrollIntoView({block:'center'});
                imageChoice.focus({preventScroll:true});
            }
            failureDetails={kind,id:identity,loaded:false};errorDetails.hidden=false;errorDetails.open=false;
            errorText.textContent=t('gamePatch.errorCode',{code:/^[a-z][a-z0-9_]{0,63}$/.test(code||'')?code||'unavailable':'unavailable'});
        }
        /** @param {unknown} detail @param {string} identity */
        function diagnosticText(detail,identity){
            if(!object(detail)||typeof detail.code!=='string'||!/^[a-z][a-z0-9_]{0,63}$/.test(detail.code)
                ||typeof detail.phase!=='string'||!/^[a-z][a-z0-9_]{0,63}$/.test(detail.phase)
                ||typeof detail.message!=='string'||detail.message.length>2000
                ||typeof detail.exception!=='string'||detail.exception.length>60||typeof detail.legacy!=='boolean')throw fail('invalid_receipt');
            return [t('gamePatch.errorCode',{code:detail.code}),t('gamePatch.errorPhase',{phase:detail.phase}),
                t('gamePatch.errorOperation',{id:identity}),detail.exception,detail.message,detail.legacy?t('gamePatch.detailsLegacy'):''].filter(Boolean).join('\n');
        }
        async function loadFailureDetails(){
            const current=failureDetails;if(!errorDetails.open||!current||current.loaded)return;
            current.loaded=true;errorText.textContent=t('gamePatch.detailsLoading');
            try{
                const base='/api/v1/projects/'+projectId+(current.kind==='export'?'/game-assets/exports/':'/game-patches/');
                const value=await api.request(base+current.id+'/diagnostics');
                if(disposed||failureDetails!==current)return;
                if(!object(value)||value.operation_id!==current.id||value.project_id!==projectId||value.state!=='failed'||!object(value.diagnostic))throw fail('invalid_receipt');
                errorText.textContent=diagnosticText(value.diagnostic,current.id);
            }catch{
                if(disposed||failureDetails!==current)return;
                current.loaded=false;errorText.textContent=t('gamePatch.detailsUnavailable');
            }
        }
        function remember(){
            if(!operationKey)throw fail('storage_unavailable');
            try{if(draft)window.sessionStorage.setItem(operationKey,JSON.stringify(draft));else window.sessionStorage.removeItem(operationKey);}
            catch{storageAvailable=false;throw fail('storage_unavailable');}
        }
        try{
            const scope=window.ScriptNekoBrowserScope;if(!scope)throw fail('storage_unavailable');
            storageKey=scope.key(scope.editor(document,projectId),'game-patch-branding',2);
            legacyStorageKey=scope.key(scope.editor(document,projectId),'game-patch-branding',1);
            operationKey=scope.key(scope.editor(document,projectId),'game-patch-operation',1);
            const saved=window.localStorage.getItem(storageKey)??window.localStorage.getItem(legacyStorageKey);
            if(saved&&saved.length<=preferenceLimit){const value=JSON.parse(saved);if(object(value)){
                for(const [name,max] of Object.entries(limits)){const v=value[name];if(typeof v==='string'&&v.length<=max&&(name!=='accent'||/^#[a-f0-9]{6}$/i.test(v)))field(name).value=v;}
                if(object(value.colors))for(const name of Object.keys(defaultColors)){const v=value.colors[name];if(typeof v==='string'&&/^#[a-f0-9]{6}$/i.test(v))field('color_'+name).value=v;}
                if(typeof value.include_images==='boolean')imageChoice.checked=value.include_images;
                if(savedBanner(value.banner))banner=value.banner;
                if(savedIcon(value.icon))customIcon=value.icon;
            }}
        }catch{preferenceStatus.hidden=false;}
        try{
            if(!operationKey)throw fail('storage_unavailable');
            const saved=window.sessionStorage.getItem(operationKey);
            if(saved){const value=JSON.parse(saved);if(!object(value)||!id(value.operation_id)||!id(value.export_id)||typeof value.include_images!=='boolean'||!['upload','export','patch'].includes(String(value.stage)))throw fail('invalid_receipt');
                if(value.extra_upload_id!==undefined&&(!id(value.extra_upload_id)||!Array.isArray(value.extra_files)||!extraFilesValid(value.extra_files)))throw fail('invalid_receipt');
                if(value.stage==='upload'&&!value.extra_upload_id)throw fail('invalid_receipt');
                draft=/** @type {import('../docs/editor-game-patch').PatchDraft} */ (/** @type {unknown} */ (value));imageChoice.checked=draft.include_images;
                if(draft.extra_upload_id){extraUploadId=draft.extra_upload_id;selectedExtras=(draft.extra_files||[]).map(({path,size})=>({path,size}));}}
        }catch{storageAvailable=false;message('gamePatch.storageUnavailable',true);}
        function branding(){
            const values=Object.fromEntries(Object.keys(limits).map(name=>[name,field(name).value.trim()]));
            const colors=Object.fromEntries(Object.keys(defaultColors).map(name=>[name,field('color_'+name).value]));
            return /** @type {import('../docs/editor-game-patch').PatchBranding} */ ({...values,colors,banner,...(customIcon?{icon:customIcon}:{})});
        }
        function preview(){
            const value=branding();dialog?.style.setProperty('--sn-game-patch-accent',value.accent);
            for(const [name,color] of Object.entries(value.colors))dialog?.style.setProperty('--sn-game-patch-'+name.replace('_','-'),color);
            for(const [suffix,text] of [['name',value.title],['version',value.version],['author',value.author],['welcome',value.welcome],['instructions',value.instructions],['changelog',value.changelog],['credits',value.credits]]){
                const node=document.getElementById('game-patch-preview-'+suffix);if(node)node.textContent=text;
                const section=document.getElementById('game-patch-preview-section-'+suffix);if(section)section.hidden=!text;
            }
            if(banner){previewBanner.src='data:'+banner.mime+';base64,'+banner.data;previewBanner.hidden=false;previewArt.classList.add('sn-game-patch-has-banner');}
            else{previewBanner.removeAttribute('src');previewBanner.hidden=true;previewArt.classList.remove('sn-game-patch-has-banner');}
            bannerRemove.hidden=!banner;
            if(previewIcon){if(customIcon){previewIcon.src='data:image/png;base64,'+customIcon.data;previewIcon.hidden=false;}
                else{previewIcon.removeAttribute('src');previewIcon.hidden=true;}}
            if(iconRemove)iconRemove.hidden=!customIcon;
        }
        function save(){
            preview();try{
                if(!storageKey)throw fail('storage_unavailable');
                const saved=JSON.stringify({...branding(),include_images:imageChoice.checked});if(saved.length>preferenceLimit)throw fail('storage_unavailable');
                window.localStorage.setItem(storageKey,saved);window.localStorage.removeItem(legacyStorageKey);preferenceStatus.hidden=true;
            }catch{preferenceStatus.hidden=false;}
        }
        const extrasLocked=()=>busy||uncertain||!!draft&&!latest;
        /** @param {number} bytes */
        const bytesLabel=bytes=>bytes<1024?bytes+' B':(bytes/1024**(bytes<1024**2?1:bytes<1024**3?2:3)).toFixed(1)+' '+(bytes<1024**2?'KiB':bytes<1024**3?'MiB':'GiB');
        function validateExtraPaths(){
            const valid=!selectedExtras.length||extraFilesValid(selectedExtras);
            // Validate the full set once. Directory conflicts may concern more than one row.
            const paths=extraList.querySelectorAll('input');
            const hint=t('gamePatch.extraInvalid');
            for(const input of paths){
                input.setCustomValidity(valid?'':hint);
                input.setAttribute('aria-invalid',String(!valid));
                if(!valid)input.setAttribute('aria-describedby',status.id);else input.removeAttribute('aria-describedby');
            }
            if(!valid)message('gamePatch.extraInvalid',true);
            else if(status.dataset.i18n==='gamePatch.extraInvalid')message('gamePatch.readyToCreate');
        }
        function renderExtras(){
            extraList.replaceChildren();extraCount.textContent=selectedExtras.length?'('+selectedExtras.length+')':'';extraClear.hidden=!selectedExtras.length;
            for(const [index,item] of selectedExtras.entries()){
                const row=document.createElement('div');row.className='sn-game-patch-extra-file';
                const path=document.createElement('input');path.type='text';path.value=item.path;path.maxLength=4096;path.autocomplete='off';path.setAttribute('aria-label',t('gamePatch.extraPath'));path.dataset.extraIndex=String(index);
                const size=document.createElement('span');size.textContent=bytesLabel(item.size);
                const remove=document.createElement('button');remove.type='button';remove.className='sn-game-patch-extra-remove';remove.textContent='×';remove.setAttribute('aria-label',t('gamePatch.extraRemove',{path:item.path}));remove.dataset.removeIndex=String(index);
                row.append(path,size,remove);extraList.append(row);
            }
            validateExtraPaths();
            extraStatus.textContent=selectedExtras.length?t('gamePatch.extraTotal',{count:selectedExtras.length,size:bytesLabel(selectedExtras.reduce((sum,item)=>sum+item.size,0))}):'';
        }
        function invalidateExtraUpload(cleanup=true){
            const obsolete=extraUploadId;extraUploadId=undefined;latestExtra=null;
            if(draft&&latest){delete draft.extra_upload_id;delete draft.extra_files;try{remember();}catch{storageAvailable=false;}}
            // Referenced sealed uploads are retained by the server. Only an
            // unused staging upload can be deleted by this best-effort cleanup.
            if(cleanup&&obsolete)void extraClient.cancel(obsolete).catch(()=>{});
        }
        function selectExtras(/** @type {Event} */ event){
            const input=/** @type {HTMLInputElement} */ (event.currentTarget);
            if(extrasLocked()){input.value='';return;}
            const added=Array.from(input.files||[]).map(file=>({path:(file.webkitRelativePath||file.name).normalize('NFC'),size:file.size,file}));input.value='';
            if(!added.length)return;
            const next=[...selectedExtras,...added];
            if(!extraFilesValid(next)){message('gamePatch.extraInvalid',true);return;}
            selectedExtras=next;invalidateExtraUpload();renderExtras();controls();
        }
        function editExtra(/** @type {Event} */ event){
            const target=event.target;if(!(target instanceof window.HTMLInputElement)||target.dataset.extraIndex===undefined||extrasLocked())return;
            const item=selectedExtras[Number(target.dataset.extraIndex)];if(!item)return;
            item.path=target.value;invalidateExtraUpload();
            validateExtraPaths();
            if(target.getAttribute('aria-invalid')==='true')target.scrollIntoView({block:'nearest'});
            if(!item.file)message('gamePatch.extraReselect',true);
            controls();
        }
        function removeExtra(/** @type {Event} */ event){
            const target=event.target;if(!(target instanceof window.HTMLButtonElement)||target.dataset.removeIndex===undefined||extrasLocked())return;
            selectedExtras.splice(Number(target.dataset.removeIndex),1);invalidateExtraUpload();renderExtras();controls();
        }
        const clearExtras=()=>{if(extrasLocked())return;selectedExtras=[];invalidateExtraUpload();renderExtras();controls();};
        function controls(){
            const pending=!!draft&&!latest&&(draft.stage==='upload'?!latestExtra:(!exportReady||draft.stage==='patch'));
            const extra=latestExtra;
            const missingExtraBytes=draft?.stage==='upload'&&extra?.state==='uploading'&&selectedExtras.some((item,n)=>!item.file&&extra.files[n].received<item.size);
            const missingSelectedBytes=!extraUploadId&&selectedExtras.some(item=>!item.file);
            const extraTerminal=draft?.stage==='upload'&&extra&&['cancelled','failed'].includes(extra.state);
            create.disabled=!loaded||!available||!exporter||!storageAvailable||busy||bannerLoading||iconLoading||uncertain||pending||missingSelectedBytes||!!missingExtraBytes||!!extraTerminal||!!selectedExtras.length&&!extraFilesValid(selectedExtras);
            for(const input of form.querySelectorAll('input,textarea'))/** @type {HTMLInputElement} */ (input).disabled=busy||uncertain||pending;
            for(const input of extraList.querySelectorAll('input,button'))/** @type {HTMLInputElement} */ (input).disabled=extrasLocked();
            extraFilesInput.disabled=extraFolderInput.disabled=extraClear.disabled=extrasLocked();
            if(exportReady)imageChoice.disabled=true;
            bannerRemove.disabled=busy||uncertain||pending;
            if(iconRemove)iconRemove.disabled=busy||uncertain||pending;
            cancel.hidden=!draft||!!latest&&['ready','failed','cancelled'].includes(latest.state)||exportReady;
            cancel.disabled=busy&&latest?.state==='cancelling'||latest?.can_cancel===false;
            check.hidden=!uncertain;check.disabled=busy;
            download.hidden=latest?.state!=='ready';
            if(draft&&latest?.state==='ready'){download.href=client.download(draft);download.download=latest.package?.filename||'';}
            const continuing=exportReady||draft?.stage==='upload'&&!!latestExtra;
            const action=status.dataset.i18n==='gamePatch.runtimeUnavailable'?'gamePatch.retryRuntime':
                continuing?'gamePatch.continue':latest?.state==='ready'?'gamePatch.newPackage':'gamePatch.generate';
            create.textContent=t(action);
            create.dataset.i18n=action;
        }
        /** @param {string} key @param {string} stage @param {number} done @param {number} total */
        function paintStage(key,stage,done,total){
            message(key);progress.hidden=false;
            if(total>0&&done>=0&&done<total){
                progress.value=Math.min(99,Math.floor(done/total*100));
                const timing=estimate?.(stage,done,total);
                if(timing)status.textContent+=' · '+timing;
            }else progress.removeAttribute('value');
        }
        /** @param {import('../docs/editor-game-application').NativeGameExportReceipt} value */
        function paintExport(value){
            paintStage(value.state==='cancelling'?'gamePatch.cancelling':'gamePatch.exporting',
                value.import_id+'/'+value.progress?.phase,value.progress?.done??0,value.progress?.total??0);
        }
        /** @param {import('../docs/editor-game-patch').PatchReceipt} value */
        function paint(value){
            latest=value;progress.hidden=false;
            if(value.state==='ready'){progress.value=100;message('gamePatch.ready');}
            else if(value.state==='cancelled'){progress.value=0;message('gamePatch.cancelled');}
            else if(value.state==='failed'){progress.value=0;showFailure('patch',value.operation_id,value.error?.code);}
            else paintStage(value.state==='cancelling'?'gamePatch.cancelling':'gamePatch.packaging',
                value.operation_id+'/'+value.progress.phase,value.progress.done,value.progress.total);
            controls();
        }
        /** @param {string|undefined} code */
        function errorKey(code){
            if(code==='stream_write_unsupported')return 'gameAssets.streamWriteUnsupported';
            if(code==='bc1_alpha_ambiguous')return 'gameAssets.bc1AlphaUnsupported';
            if(code==='bc1_palette_unsupported')return 'gameAssets.bc1PaletteUnsupported';
            if(code==='source_missing')return 'gamePatch.missingOriginal';
            if(['unknown_format','version','plugin_unavailable','codec_unavailable'].includes(code||''))return 'gamePatch.codecUnavailable';
            if(['not_supported','unsupported','no_native_export','native_export_unavailable'].includes(code||''))return 'gamePatch.unsupported';
            if(['nothing_changed','no_changes'].includes(code||''))return 'gamePatch.noChanges';
            if(['forbidden','unauthenticated','permission_denied'].includes(code||''))return 'gamePatch.forbidden';
            if(['storage_full','insufficient_space','disk_full','disk_space'].includes(code||''))return 'gamePatch.diskSpace';
            if(code==='runtime_unavailable')return 'gamePatch.runtimeUnavailable';
            if(['invalid_extra_files','invalid_path','path_conflict','extra_upload_invalid','extra_files_conflict'].includes(code||''))return 'gamePatch.extraInvalid';
            if(code==='upload_changed')return 'gamePatch.extraChanged';
            if(code==='extra_reselect')return 'gamePatch.extraReselect';
            if(code==='busy')return 'gamePatch.busy';
            if(['source_changed','snapshot_changed','lineage','output_changed'].includes(code||''))return 'gamePatch.changed';
            if(code==='invalid_banner')return 'gamePatch.invalidBanner';
            if(code==='invalid_icon')return 'gamePatch.invalidIcon';
            if(code==='icon_runtime_unsupported')return 'gamePatch.iconUnsupported';
            return 'gamePatch.failed';
        }
        /** @param {unknown} cause @param {boolean} [commandRejected] */
        function interrupted(cause,commandRejected=false){
            if(disposed)return;
            if(commandRejected&&object(cause)&&cause.uncertain===false&&typeof cause.status==='number'&&cause.status>=400&&cause.status<500
                &&['invalid','invalid_branding','invalid_banner','invalid_icon','invalid_extra_files','extra_files_conflict','invalid_path','path_conflict',
                    'conflict','not_ready','unsupported','runtime_unavailable','no_changes','limit','busy','source_missing','unknown_format','version',
                    'plugin_unavailable','codec_unavailable','snapshot_changed','source_changed','lineage','output_changed'].includes(String(cause.code))){
                const key=errorKey(typeof cause.code==='string'?cause.code:undefined);
                if(draft?.stage==='upload'){uncertain=false;message(['invalid','conflict','limit'].includes(String(cause.code))?'gamePatch.extraInvalid':key,true);return;}
                // A definitive command rejection created no release. An interrupted transport
                // has no such guarantee and must retain both original operation identities.
                const rejected=draft;draft=null;latest=null;exportReady=false;uncertain=false;try{remember();}catch{storageAvailable=false;}
                message(key,true);progress.hidden=true;
                if(rejected&&object(cause.data)&&object(cause.data.diagnostic))try{
                    const kind=rejected.stage==='export'?'export':'patch',identity=kind==='export'?rejected.export_id:rejected.operation_id;
                    const text=diagnosticText(cause.data.diagnostic,identity);
                    failureDetails={kind,id:identity,loaded:true};errorDetails.hidden=false;errorDetails.open=false;errorText.textContent=text;
                }catch{/* Only the server's bounded structured diagnostic is displayable. */}
                return;
            }
            uncertain=true;message(object(cause)&&cause.code==='storage_unavailable'?'gamePatch.storageUnavailable':'gamePatch.interrupted',true);
        }
        /** @param {import('../docs/editor-game-patch').PatchReceipt} [initial] */
        async function observePatch(initial){
            if(!draft)return;observer?.abort();observer=new window.AbortController();
            paint(await client.wait(draft,{initial,signal:observer.signal,onProgress:paint}));
        }
        async function observeExport(){
            if(!draft||!exporter)return;observer?.abort();observer=new window.AbortController();
            const expected=draft.include_images;
            const result=await exporter.wait(projectId,draft.export_id,{signal:observer.signal,onProgress:value=>{
                if(value.selection.include_images!==expected)throw fail('invalid_receipt');
                paintExport(value);
            }});
            if(result.selection.include_images!==expected)throw fail('invalid_receipt');
            if(result.state==='ready'){exportReady=true;message('gamePatch.exportReady');}
            else{if(result.state==='cancelled')message('gamePatch.cancelled');else showFailure('export',draft.export_id,result.error?.code);draft=null;remember();}
        }
        /** @param {import('../docs/editor-game-patch').PatchExtraReceipt} value */
        function paintExtras(value){
            latestExtra=value;progress.hidden=false;
            if(value.state==='sealed'){progress.value=100;message('gamePatch.extraReady');}
            else if(value.state==='failed'){progress.value=0;message(errorKey(value.error?.code),true);}
            else if(value.state==='cancelled'){progress.value=0;message('gamePatch.cancelled');}
            else if(value.state==='sealing'){progress.removeAttribute('value');message('gamePatch.extraSealing');}
            else{progress.value=value.total_size?Math.floor(value.received_size/value.total_size*100):0;message('gamePatch.extraUploading');}
            extraStatus.textContent=t('gamePatch.extraProgress',{done:bytesLabel(value.received_size),total:bytesLabel(value.total_size)});
        }
        async function reconcile(){
            if(busy||!draft||disposed)return;busy=true;uncertain=false;controls();
            try{
                if(draft.stage==='upload'){
                    if(!draft.extra_upload_id||!draft.extra_files)throw fail('invalid_receipt');
                    const extra=await extraClient.status(draft.extra_upload_id,draft.extra_files);paintExtras(extra);
                    if(extra.state==='uploading'&&selectedExtras.some((item,n)=>!item.file&&extra.files[n].received<item.size))message('gamePatch.extraReselect',true);
                }else if(draft.stage==='patch')await observePatch();else await observeExport();
            }
            catch(error){interrupted(error);}finally{busy=false;controls();}
        }
        async function generate(){
            field('title').value=field('title').value.trim();field('version').value=field('version').value.trim();
            if(busy||uncertain||!available||!exporter||!storageAvailable||bannerLoading||iconLoading||!form.reportValidity())return;
            const run=++runVersion;
            let commandPending=false;
            busy=true;download.hidden=true;progress.hidden=false;progress.removeAttribute('value');
            const payload=branding();
            try{
                if(!draft||latest){
                    if(selectedExtras.length&&!extraFilesValid(selectedExtras))throw fail('invalid_extra_files');
                    if(selectedExtras.length&&!extraUploadId)extraUploadId=api.operationId();
                    draft={operation_id:api.operationId(),export_id:api.operationId(),include_images:imageChoice.checked,stage:selectedExtras.length?'upload':'export',
                        ...(selectedExtras.length?{extra_upload_id:extraUploadId,extra_files:selectedExtras.map(({path,size})=>({path,size}))}:{})};latest=null;exportReady=false;
                    try{remember();}catch(error){draft=null;throw error;}}
                controls();
                if(draft.stage==='upload'){
                    if(!draft.extra_upload_id||!draft.extra_files)throw fail('invalid_receipt');
                    message('gamePatch.extraUploading');observer?.abort();observer=new window.AbortController();
                    if(!latestExtra){
                        commandPending=true;latestExtra=await extraClient.create(draft.extra_upload_id,draft.extra_files);commandPending=false;
                    }
                    if(run!==runVersion)return;
                    // Every body-changing command is issued once. Lost acknowledgements
                    // leave this frozen upload for explicit GET reconciliation.
                    commandPending=true;latestExtra=await extraClient.upload(draft.extra_upload_id,selectedExtras,latestExtra,{signal:observer.signal,onProgress:paintExtras});commandPending=false;
                    if(run!==runVersion)return;
                    draft.stage='export';remember();
                }
                if(draft.stage==='export'&&!exportReady){
                    message('gamePatch.exporting');
                    commandPending=true;const first=await exporter.prepare(projectId,draft.export_id,{include_images:draft.include_images});commandPending=false;
                    if(run!==runVersion)return;
                    observer?.abort();observer=new window.AbortController();
                    const expected=draft.include_images;
                    const result=await exporter.wait(projectId,draft.export_id,{initial:first,signal:observer.signal,onProgress:value=>{
                        if(run!==runVersion)return;
                        if(value.selection.include_images!==expected)throw fail('invalid_receipt');
                        paintExport(value);
                    }});
                    if(run!==runVersion)return;
                    if(result.state!=='ready'){if(result.state==='cancelled')message('gamePatch.cancelled');else showFailure('export',draft.export_id,result.error?.code);draft=null;remember();return;}
                    exportReady=true;
                }
                draft.stage='patch';remember();message('gamePatch.packaging');
                commandPending=true;const result=await client.create(draft,payload);commandPending=false;exportReady=false;
                if(run!==runVersion)return;
                await observePatch(result);
            }catch(error){if(run===runVersion)interrupted(error,commandPending);}finally{if(run===runVersion){busy=false;controls();}}
        }
        async function stop(){
            if(!draft||cancel.disabled||!storageAvailable)return;runVersion++;cancel.disabled=true;
            try{
                if(draft.stage==='upload'){
                    observer?.abort();
                    try{await extraClient.cancel(draft.extra_upload_id||'');}catch(error){if(!object(error)||error.code!=='not_found'||error.uncertain!==false)throw error;}
                    draft=null;latest=null;exportReady=false;uncertain=false;invalidateExtraUpload(false);remember();message('gamePatch.cancelled');progress.value=0;
                }else if(draft.stage==='patch'){const value=await client.cancel(draft);uncertain=false;observer?.abort();busy=true;await observePatch(value);}
                else if(exporter){await exporter.cancel(projectId,draft.export_id);observer?.abort();await observeExport();uncertain=false;
                    if(exportReady){exportReady=false;draft=null;remember();message('gamePatch.cancelled');progress.value=0;}}
            }catch(error){interrupted(error);}finally{busy=false;controls();}
        }
        /** @param {string} kind @param {string} filename */
        function setAssetName(kind,filename){
            const name=document.getElementById('game-patch-'+kind+'-name');
            if(name)name.textContent=filename;
        }
        async function selectBanner(){
            const file=bannerInput.files?.[0],version=++bannerVersion;
            bannerLoading=false;
            if(!file){controls();return;}
            if(!['image/png','image/jpeg'].includes(file.type)||file.size>2*1024*1024||file.size===0){bannerInput.value='';message('gamePatch.invalidBanner',true);controls();return;}
            bannerLoading=true;controls();
            try{
                const reader=new window.FileReader();const data=await new Promise((resolve,reject)=>{reader.onload=()=>resolve(String(reader.result));reader.onerror=reject;reader.readAsDataURL(file);});
                const image=new window.Image();image.src=String(data);await image.decode();
                if(image.width>16384||image.height>16384||image.width*image.height>20_000_000)throw fail('invalid_banner');
                if(disposed||version!==bannerVersion)return;
                // The persisted draft contains only a bounded, metadata-free raster,
                // matching the server's 4:1 crop. A 2 MiB original cannot exhaust
                // localStorage by becoming an unrestricted base64 preference.
                const canvas=document.createElement('canvas');canvas.width=1160;canvas.height=290;
                const context=canvas.getContext('2d');if(!context)throw fail('invalid_banner');
                const ratio=Math.max(canvas.width/image.width,canvas.height/image.height),width=image.width*ratio,height=image.height*ratio;
                context.drawImage(image,(canvas.width-width)/2,(canvas.height-height)/2,width,height);
                const clean={mime:/** @type {'image/png'} */ ('image/png'),data:canvas.toDataURL('image/png').split(',')[1]};if(!savedBanner(clean))throw fail('invalid_banner');
                banner=clean;setAssetName('banner',file.name);save();message('gamePatch.readyToCreate');
            }catch{if(version===bannerVersion)message('gamePatch.invalidBanner',true);}
            finally{if(version===bannerVersion){bannerLoading=false;bannerInput.value='';controls();}}
        }
        async function selectIcon(){
            const file=iconInput?.files?.[0];if(!file||busy||uncertain)return;
            const version=++iconVersion;
            if(!file.size||file.size>2*1024*1024||!['image/png','image/jpeg','image/x-icon','image/vnd.microsoft.icon','image/ico'].includes(file.type)&&!(file.type===''&&/\.ico$/i.test(file.name))){iconLoading=false;message('gamePatch.invalidIcon',true);if(iconInput)iconInput.value='';controls();return;}
            iconLoading=true;controls();
            try{
                const reader=new window.FileReader();const data=await new Promise((resolve,reject)=>{reader.onload=()=>resolve(String(reader.result));reader.onerror=reject;reader.readAsDataURL(file);});
                const image=new window.Image();image.src=String(data);await image.decode();
                if(!image.width||!image.height||image.width>16384||image.height>16384||image.width*image.height>20_000_000)throw fail('invalid_icon');
                if(disposed||version!==iconVersion)return;
                const canvas=document.createElement('canvas');canvas.width=canvas.height=256;
                const context=canvas.getContext('2d');if(!context)throw fail('invalid_icon');
                const ratio=Math.min(256/image.width,256/image.height),width=image.width*ratio,height=image.height*ratio;
                context.drawImage(image,(256-width)/2,(256-height)/2,width,height);
                const clean={mime:/** @type {'image/png'} */ ('image/png'),data:canvas.toDataURL('image/png').split(',')[1]};
                if(!savedIcon(clean))throw fail('invalid_icon');
                customIcon=clean;setAssetName('icon',file.name);save();message('gamePatch.readyToCreate');
            }catch{if(version===iconVersion)message('gamePatch.invalidIcon',true);}
            finally{if(version===iconVersion){iconLoading=false;if(iconInput)iconInput.value='';controls();}}
        }
        const removeIcon=()=>{iconVersion++;iconLoading=false;customIcon=null;setAssetName('icon','');if(iconInput)iconInput.value='';save();message('gamePatch.readyToCreate');controls();};
        function open(){
            if(!dialog?.open)dialog?.showModal();preview();controls();
            if(!loaded){
                if(checking)return;
                if(!exporter){message('gamePatch.unsupported',true);return;}
                checking=true;message('gamePatch.checking');
                void exporter.available(projectId).then(value=>{
                    if(disposed)return;
                    available=value;loaded=true;
                    if(!draft)message(value?'gamePatch.readyToCreate':'gamePatch.unsupported',!value);
                    controls();if(draft)void reconcile();
                }).catch(()=>{if(!disposed){message('gamePatch.failed',true);controls();}})
                    .finally(()=>{checking=false;});
            }
            else if(draft&&uncertain)void reconcile();
        }
        const closeDialog=()=>dialog?.close();
        const submit=(/** @type {SubmitEvent} */ event)=>{event.preventDefault();void generate();};
        const removeBanner=()=>{bannerVersion++;bannerLoading=false;banner=null;setAssetName('banner','');bannerInput.value='';save();message('gamePatch.readyToCreate');controls();};
        const checkClick=()=>{void reconcile();},cancelClick=()=>{void stop();};
        const detach=()=>{observer?.abort();};
        form.addEventListener('submit',submit);form.addEventListener('input',save);toggle.addEventListener('click',open);
        errorDetails.addEventListener('toggle',loadFailureDetails);
        close.addEventListener('click',closeDialog);check.addEventListener('click',checkClick);cancel.addEventListener('click',cancelClick);
        bannerInput.addEventListener('change',selectBanner);bannerRemove.addEventListener('click',removeBanner);window.addEventListener('pagehide',detach);
        iconInput?.addEventListener('change',selectIcon);iconRemove?.addEventListener('click',removeIcon);
        extraFilesInput.addEventListener('change',selectExtras);extraFolderInput.addEventListener('change',selectExtras);extraList.addEventListener('input',editExtra);extraList.addEventListener('click',removeExtra);extraClear.addEventListener('click',clearExtras);
        renderExtras();preview();controls();
        return {dispose(){if(disposed)return;disposed=true;bannerVersion++;iconVersion++;detach();form.removeEventListener('submit',submit);form.removeEventListener('input',save);toggle.removeEventListener('click',open);errorDetails.removeEventListener('toggle',loadFailureDetails);close.removeEventListener('click',closeDialog);check.removeEventListener('click',checkClick);cancel.removeEventListener('click',cancelClick);bannerInput.removeEventListener('change',selectBanner);bannerRemove.removeEventListener('click',removeBanner);iconInput?.removeEventListener('change',selectIcon);iconRemove?.removeEventListener('click',removeIcon);extraFilesInput.removeEventListener('change',selectExtras);extraFolderInput.removeEventListener('change',selectExtras);extraList.removeEventListener('input',editExtra);extraList.removeEventListener('click',removeExtra);extraClear.removeEventListener('click',clearExtras);window.removeEventListener('pagehide',detach);}};
    }
    return Object.freeze({mount,createClient,createExtraClient,extraFilesValid,receipt});
});
