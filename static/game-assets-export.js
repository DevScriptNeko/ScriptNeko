/* Native export receipts. Healthy SSE streams never run a timer poll. */
(function(root,factory){
    'use strict';
    const api=factory();
    if(typeof module==='object'&&module.exports)module.exports=api;
    else {
        root.ScriptNekoNativeGameExport=api;
        const start=()=>{
            let config;
            try{config=JSON.parse(root.document.getElementById('scriptneko-editor-bootstrap')?.textContent||'null');}catch{return;}
            if(!config)return;
            root.ScriptNekoNativeGameExportView=api.mount({document:root.document,window:root,
                api:root.scriptNekoApi,projectId:config.PROJECT_ID,actorId:config.USER_ID,isAdmin:config.IS_ADMIN,
                translate:(key,values)=>root.t(key,values),EventSource:root.EventSource});
        };
        if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});
        else start();
    }
})(globalThis,function(){
    'use strict';
    const MAX_GAME_SOURCES=8192;
    const ID=/^[a-f0-9]{32}$/;
    const HASH=/^[a-f0-9]{64}$/;
    const validId=value=>typeof value==='string'&&value.length===32&&ID.test(value);
    const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
    const fail=code=>Object.assign(new Error(code),{code});
    function safeName(name){
        return typeof name==='string'&&name.length>0&&name.length<=1024
            &&!/[\\:\x00-\x1f\x7f]/.test(name)&&!name.startsWith('/')
            &&name.split('/').every(part=>part&&part!=='.'&&part!=='..'&&!/[ .]$/.test(part));
    }
    function receipt(value,projectId,operationId){
        if(!validId(projectId)||!validId(operationId)||!object(value)||value.import_id!==operationId||value.kind!=='export'||!validId(value.source_import_id)
                ||!object(value.project)||value.project.id!==projectId
                ||!object(value.selection)||typeof value.selection.include_images!=='boolean'
                ||!['preparing','cancelling','ready','failed','cancelled'].includes(value.state)
                ||!Number.isSafeInteger(value.revision)||value.revision<0)throw fail('gameAssets.invalidReceipt');
        if(value.state==='ready'){
            if(!Array.isArray(value.outputs)||!value.outputs.length||value.outputs.length>MAX_GAME_SOURCES
                    ||!value.outputs.every(item=>object(item)&&safeName(item.name)&&typeof item.sha256==='string'
                        &&item.sha256.length===64&&HASH.test(item.sha256)
                        &&Number.isSafeInteger(item.size)&&item.size>0&&item.size<=16*1024**3)
                    ||new Set(value.outputs.map(item=>item.name.toLocaleLowerCase('en-US'))).size!==value.outputs.length
                    ||value.outputs.reduce((total,item)=>total+item.size,0)>16*1024**3)
                throw fail('gameAssets.invalidReceipt');
        }
        return value;
    }
    function createClient({api,EventSource,delay}){
        const path=projectId=>'/api/v1/projects/'+projectId+'/game-assets';
        async function pause(milliseconds,signal){
            if(signal?.aborted)throw signal.reason||fail('gameAssets.detached');
            let timer,onAbort;
            const cancelled=signal&&new Promise((resolve,reject)=>{
                onAbort=()=>reject(signal.reason||fail('gameAssets.detached'));
                signal.addEventListener('abort',onAbort,{once:true});
            });
            try{
                const waiting=delay?delay(milliseconds):new Promise(resolve=>{timer=setTimeout(resolve,milliseconds);});
                await(cancelled?Promise.race([waiting,cancelled]):waiting);
            }finally{
                if(timer!==undefined)clearTimeout(timer);
                if(onAbort)signal.removeEventListener('abort',onAbort);
            }
        }
        async function available(projectId,signal){
            if(!validId(projectId))throw fail('gameAssets.invalidReceipt');
            const value=await api.request(path(projectId),{signal});
            if(!object(value)||typeof value.available!=='boolean')throw fail('gameAssets.invalidReceipt');
            return value.available;
        }
        async function prepare(projectId,operationId,options){
            if(!validId(projectId)||!validId(operationId)||!object(options)||typeof options.include_images!=='boolean')throw fail('gameAssets.invalidReceipt');
            const {include_images,signal}=options;
            const value=receipt(await api.request(path(projectId)+'/exports',
                {method:'POST',json:{operation_id:operationId,include_images},signal}),projectId,operationId);
            if(value.selection.include_images!==include_images)throw fail('gameAssets.invalidReceipt');
            return value;
        }
        async function cancel(projectId,operationId){
            if(!validId(projectId)||!validId(operationId))throw fail('gameAssets.invalidReceipt');
            return receipt(await api.request(path(projectId)+'/exports/'+operationId+'/cancel',
                {method:'POST',json:{}}),projectId,operationId);
        }
        async function wait(projectId,operationId,{signal,onProgress=()=>{},initial}={}){
            if(!validId(projectId)||!validId(operationId))throw fail('gameAssets.invalidReceipt');
            const endpoint='/api/v1/game-assets/imports/'+operationId;
            let latest=receipt(initial||await api.request(endpoint,{signal}),projectId,operationId);
            // A receipt's immutable selection and lineage cannot change under its operation ID.
            const includeImages=latest.selection.include_images,sourceImport=latest.source_import_id;
            function nextReceipt(value){
                const next=receipt(value,projectId,operationId);
                if(next.selection.include_images!==includeImages||next.source_import_id!==sourceImport)throw fail('gameAssets.invalidReceipt');
                return next;
            }
            onProgress(latest);
            if(!['preparing','cancelling'].includes(latest.state))return latest;
            if(EventSource)return new Promise((resolve,reject)=>{
                const stream=new EventSource(endpoint+'/events');
                let stopped=false;
                const stop=()=>{if(stopped)return;stopped=true;stream.close();signal?.removeEventListener('abort',abort);};
                const abort=()=>{stop();reject(signal.reason||fail('gameAssets.detached'));};
                if(signal?.aborted)return abort();
                signal?.addEventListener('abort',abort,{once:true});
                stream.addEventListener('progress',event=>{
                    try{
                        const next=nextReceipt(JSON.parse(event.data));
                        if(next.revision<latest.revision)return;
                        latest=next;onProgress(latest);
                        if(!['preparing','cancelling'].includes(latest.state)){stop();resolve(latest);}
                    }catch(error){stop();reject(error);}
                });
                stream.addEventListener('revoked',()=>{stop();reject(fail('gameAssets.connectionLost'));});
                stream.addEventListener('error',()=>{
                    if(stream.readyState===2){stop();reject(fail('gameAssets.exportInterrupted'));}
                    else onProgress({...latest,reconnecting:true});
                });
            });
            let interval=2000;
            while(['preparing','cancelling'].includes(latest.state)){
                if(signal?.aborted)throw signal.reason||fail('gameAssets.detached');
                await pause(interval,signal);
                const previous=latest.revision;
                latest=nextReceipt(await api.request(endpoint,{signal}));onProgress(latest);
                interval=latest.revision===previous?Math.min(30000,interval*2):2000;
            }
            return latest;
        }
        function ready(value){
            receipt(value,value?.project?.id,value?.import_id);
            if(value.state!=='ready')throw fail('gameAssets.invalidReceipt');
            return path(value.project.id)+'/exports/'+value.import_id;
        }
        function bundle(value){return ready(value)+'/bundle';}
        async function renpyLanguage(value,signal){
            ready(value);
            if(!isRenpySource(value))throw fail('gameAssets.renpyUnsupported');
            const url='/api/v1/local-game-library/projects/'+value.project.id+'/exports/'+value.import_id+'/renpy-language';
            const response=await api.raw(url,{method:'POST',redirect:'error',signal});
            if(!response.ok){
                const error=await response.json().catch(()=>null);
                switch(error?.code){
                case 'renpy_repeated':throw fail('gameAssets.renpyRepeated');
                case 'renpy_empty':throw fail('gameAssets.renpyEmpty');
                case 'renpy_conflict':throw fail('gameAssets.renpyConflict');
                case 'renpy_mixed':throw fail('gameAssets.renpyMixed');
                case 'renpy_unsupported':case 'forbidden':throw fail('gameAssets.renpyUnsupported');
                case 'source_changed':case 'lineage':case 'output_changed':throw fail('gameAssets.renpyChanged');
                default:throw fail('gameAssets.exportFailed');
                }
            }
            const language=response.headers.get('X-ScriptNeko-Language');
            if(!/^application\/zip(?:;|$)/i.test(response.headers.get('Content-Type')||'')
                    ||!/^scriptneko_[a-z]{2,3}(?:_[a-z0-9]{2,8}){0,2}$/.test(language||''))
                throw fail('gameAssets.invalidReceipt');
            const blob=await response.blob();
            if(!blob.size||blob.size>17*1024**2)throw fail('gameAssets.invalidReceipt');
            return {blob,name:language+'.zip'};
        }
        function downloads(value){
            const endpoint=ready(value);
            return value.outputs.map(item=>({...item,url:endpoint+'/files/'+item.name.split('/').map(encodeURIComponent).join('/')}));
        }
        return Object.freeze({available,prepare,cancel,wait,bundle,downloads,renpyLanguage});
    }
    function isRenpySource(value){
        return value.outputs.some(item=>/^game\/(?!tl\/).+\.rpy$/i.test(item.name))
            &&!value.outputs.some(item=>/\.rpa$|^game\/tl\/.*\.rpyc?$/i.test(item.name));
    }
    function mount({document,window,api,projectId,actorId,isAdmin,translate,EventSource}){
        const button=document.getElementById('native-game-export-button');
        const modal=document.getElementById('editor-download-choice');
        const status=document.getElementById('native-game-export-status');
        const progress=document.getElementById('native-game-export-progress');
        const cancelButton=document.getElementById('native-game-export-cancel');
        const estimate=typeof createGameProgress==='function'?createGameProgress(document.documentElement.lang):null;
        let cancelling=false,languageDownload=null;
        const files=document.getElementById('native-game-export-files');
        if(!button||!modal||!status||!progress||!files||!api||!isAdmin||!validId(projectId))return null;
        const client=createClient({api,EventSource});
        const storageKey='scriptneko:native-export:v1:'+actorId+':'+projectId;
        let operation=null,pending=null,controller=null,disposed=false,loaded=false,starting=false,last=null,renderedReady=null;
        let availabilityKnown=false,checking=false;
        try{const saved=window.sessionStorage.getItem(storageKey);if(validId(saved))operation=saved;}catch{}
        const opened=()=>modal.classList.contains('active')&&modal.style.display!=='none'&&!document.hidden;
        const remember=()=>{try{if(operation)window.sessionStorage.setItem(storageKey,operation);else window.sessionStorage.removeItem(storageKey);}catch{}};
        function message(key){status.hidden=false;status.textContent=translate(key);status.dataset.i18n=key;}
        function renpyChoice(value){
            const group=document.createElement('div'),action=document.createElement('button'),note=document.createElement('p');
            action.type='button';action.className='btn btn-secondary native-game-export-toggle native-game-export-file';
            note.className='download-choice-desc';
            action.textContent=translate('gameAssets.renpyDownload');action.dataset.i18n='gameAssets.renpyDownload';
            note.setAttribute('role','status');
            function explain(key){note.textContent=translate(key);note.dataset.i18n=key;}
            explain('gameAssets.renpyHint');
            action.addEventListener('click',async()=>{
                if(disposed||languageDownload||!opened()||renderedReady!==value)return;
                const request=new window.AbortController();
                languageDownload=request;action.disabled=true;
                explain('gameAssets.exporting');
                try{
                    const {blob,name}=await client.renpyLanguage(value,request.signal);
                    if(disposed||!opened()||request.signal.aborted||renderedReady!==value)return;
                    const link=document.createElement('a'),url=window.URL.createObjectURL(blob);
                    link.href=url;link.download=name;link.hidden=true;
                    document.body.append(link);
                    try{link.click();}finally{link.remove();window.setTimeout(()=>window.URL.revokeObjectURL(url),60000);}
                    explain('gameAssets.renpyInstall');
                }catch(error){
                    if(!disposed&&!request.signal.aborted&&renderedReady===value)
                        explain(typeof error?.code==='string'&&error.code.startsWith('gameAssets.')?error.code:'gameAssets.exportFailed');
                }finally{
                    if(request.signal.aborted)explain('gameAssets.renpyHint');
                    if(languageDownload===request)languageDownload=null;
                    action.disabled=false;
                }
            });
            group.append(action,note);
            return group;
        }
        function readyFiles(value){
            if(renderedReady===value)return;
            const bundle=document.createElement('a');bundle.className='btn btn-primary native-game-export-bundle';bundle.href=client.bundle(value);
            bundle.download='';bundle.textContent=translate('gameAssets.downloadBundle');bundle.dataset.i18n='gameAssets.downloadBundle';
            const details=document.createElement('details'),summary=document.createElement('summary');
            summary.className='btn btn-secondary native-game-export-toggle';
            const label=document.createElement('span'),indicator=document.createElement('span');
            label.textContent=translate('gameAssets.individualDownloads',{count:value.outputs.length});
            label.dataset.i18n='gameAssets.individualDownloads';label.dataset.i18nValues=JSON.stringify({count:value.outputs.length});
            indicator.textContent='▸';indicator.setAttribute('aria-hidden','true');summary.append(label,indicator);
            const list=document.createElement('div');list.className='download-choice-list native-game-export-list';
            details.append(summary,list);
            let built=false;
            details.addEventListener('toggle',()=>{
                indicator.textContent=details.open?'▾':'▸';
                if(!details.open||built||disposed)return;
                const links=client.downloads(value).map(output=>{
                    const link=document.createElement('a');link.className='btn btn-secondary native-game-export-file';link.href=output.url;
                    link.download=output.name.split('/').pop();link.textContent=translate('gameAssets.download')+' '+output.name;
                    return link;
                });
                list.replaceChildren(...links);built=true;
            });
            const options=isRenpySource(value)&&typeof api.raw==='function'?[renpyChoice(value)]:[];
            files.replaceChildren(bundle,...options,details);files.hidden=false;renderedReady=value;
        }
        function paint(value){
            if(last?.import_id===value.import_id&&last.revision>value.revision)return;
            last=value;
            if(disposed||!opened())return;
            if(cancelButton){
                cancelButton.hidden=value.state!=='preparing'||value.can_cancel===false;
                cancelButton.disabled=cancelling;
            }
            progress.hidden=!['preparing','cancelling'].includes(value.state);
            if(['preparing','cancelling'].includes(value.state)){
                message(value.state==='cancelling'?'gameApply.cancelling':value.reconnecting?'gameAssets.exportInterrupted':'gameAssets.exporting');
                const total=value.progress?.total,done=value.progress?.done;
                if(value.state==='preparing'&&Number.isSafeInteger(total)&&total>0&&Number.isSafeInteger(done)&&done>=0&&done<total){
                    progress.max=total;progress.value=done;
                    const timing=estimate?.(value.import_id+'/'+value.progress.phase,done,total);
                    if(timing&&!value.reconnecting)status.textContent+=' · '+timing;
                }
                else progress.removeAttribute('value');
            }else if(value.state==='cancelled'){
                message('v3.translator.cancelled');operation=null;remember();
            }else if(value.state==='ready'){
                message('gameAssets.exportReady');readyFiles(value);
            }else{
                message('gameAssets.exportFailed');operation=null;remember();
                if(value.error?.code==='stream_write_unsupported'){
                    message('gameAssets.streamWriteUnsupported');
                }else if(value.error?.code==='bc1_alpha_ambiguous'){
                    message('gameAssets.bc1AlphaUnsupported');
                }else if(value.error?.code==='bc1_palette_unsupported'){
                    message('gameAssets.bc1PaletteUnsupported');
                }else if(typeof value.error?.message==='string'){
                    delete status.dataset.i18n;status.textContent=translate('gameAssets.exportFailed')+' '+value.error.message.slice(0,2000);
                }
            }
        }
        async function cancelExport(){
            if(cancelling||disposed||!opened()||!operation||last?.state!=='preparing'||last.can_cancel===false)return;
            const id=operation;
            cancelling=true;cancelButton.disabled=true;
            try{
                const value=await client.cancel(projectId,id);
                if(!disposed&&operation===id){
                    if(value.source_import_id!==last.source_import_id||value.selection.include_images!==last.selection.include_images)
                        throw fail('gameAssets.invalidReceipt');
                    paint(value);
                    if(!pending&&value.state==='cancelling')void observe(value);
                }
            }catch{
                if(!disposed&&opened()&&operation===id&&last?.state==='preparing')message('gameApply.cancelUnconfirmed');
            }finally{cancelling=false;cancelButton.disabled=false;}
        }
        async function observe(initial){
            if(!operation||pending||disposed||!opened())return;
            controller=new window.AbortController();button.disabled=true;
            const signal=controller.signal,current=operation;
            pending=client.wait(projectId,current,{signal,initial,onProgress:paint});
            try{const final=await pending;if(operation===current)paint(final);}catch(error){if(operation===current&&!signal.aborted&&opened())message(error.code==='gameAssets.exportInterrupted'?'gameAssets.exportInterrupted':'gameAssets.exportFailed');}
            finally{
                pending=null;controller=null;if(!disposed)button.disabled=false;
                if(signal.aborted&&!disposed&&opened())void observe();
            }
        }
        async function start(){
            if(starting||pending||disposed||!loaded||cancelling)return;
            languageDownload?.abort();
            starting=true;
            button.disabled=true;files.hidden=true;files.replaceChildren();renderedReady=null;message('gameAssets.exporting');
            if(!operation||last?.state==='ready'){
                operation=api.operationId();
                // A missing response must retry this ID, even after an earlier success.
                last=null;
            }
            remember();
            const current=operation;
            try{
                const value=await client.prepare(projectId,current,{include_images:true});
                if(disposed)return;
                paint(value);button.disabled=false;
                await observe(value);
            }catch{
                // A lost POST response does not prove that the server rejected
                // the operation. Retain its identity; reopening checks that id.
                if(!disposed&&opened())message('gameAssets.exportInterrupted');
            }finally{starting=false;if(!disposed)button.disabled=false;}
        }
        function stop(){controller?.abort();languageDownload?.abort();}
        async function checkAvailability(){
            if(checking||disposed||availabilityKnown)return;
            checking=true;
            try{
                const value=await client.available(projectId);
                if(disposed)return;
                availabilityKnown=true;loaded=value;button.hidden=!value;
                if(value&&opened())void observe();
            }catch{
                // Retry a failed capability read on the next open, never a POST.
                if(operation&&!disposed&&opened())message('gameAssets.exportInterrupted');
            }finally{checking=false;}
        }
        function visibility(){
            if(!opened())stop();
            else if(!availabilityKnown)void checkAvailability();
            else if(loaded)void observe();
        }
        const observer=new window.MutationObserver(visibility);
        observer.observe(modal,{attributes:true,attributeFilter:['class','style','aria-hidden']});
        button.addEventListener('click',start);document.addEventListener('visibilitychange',visibility);
        cancelButton?.addEventListener('click',cancelExport);
        window.addEventListener('pagehide',stop);window.addEventListener('pageshow',visibility);
        void checkAvailability();
        function dispose(){
            cancelButton?.removeEventListener('click',cancelExport);
            if(disposed)return;disposed=true;stop();observer.disconnect();button.removeEventListener('click',start);
            document.removeEventListener('visibilitychange',visibility);window.removeEventListener('pagehide',stop);window.removeEventListener('pageshow',visibility);
        }
        return Object.freeze({dispose,start,resume:()=>observe()});
    }
    return Object.freeze({createClient,mount,receipt,safeName});
});
