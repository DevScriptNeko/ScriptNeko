/* Data-only appearance ZIPs stage preferences; ordinary Save owns the revision. */
(function(root){
    'use strict';
    const customization=typeof module!=='undefined'&&module.exports?require('./appearance-customization.js'):root.ScriptNekoAppearanceCustomizer;
    const MAX_ARCHIVE_BYTES=16*1024*1024+64*1024;
    const failure=key=>Object.assign(new Error('appearance.transfer.'+key),{code:'appearance.transfer.'+key});
    const copy=value=>JSON.parse(JSON.stringify(value));
    function createTransfer(api,settings,changed=()=>{}){
        const state={busy:false};
        const available=()=>!!settings.state.snapshot&&!settings.state.busy&&!settings.state.pending&&!settings.state.blocked&&!state.busy;
        function values(value){
            if(!value||Object.keys(value).length!==2||!Object.hasOwn(value,'template')||!Object.hasOwn(value,'customization')||
                !settings.state.snapshot.templates.some(item=>item.id===value.template)||!customization.isCustomization(value.customization))throw failure('invalidArchive');
            return copy(value);
        }
        async function run(work){
            if(!available())throw failure('wait');
            state.busy=true;changed();
            try{return await work();}finally{state.busy=false;changed();}
        }
        async function boundedBlob(response){
            const declared=response.headers.get('Content-Length');
            if(declared&&(!/^\d+$/.test(declared)||Number(declared)>MAX_ARCHIVE_BYTES))throw failure('tooLarge');
            if(!response.body){const blob=await response.blob();if(blob.size>MAX_ARCHIVE_BYTES)throw failure('tooLarge');return blob;}
            const reader=response.body.getReader(),chunks=[];let length=0;
            try{
                for(;;){const part=await reader.read();if(part.done)break;length+=part.value.byteLength;if(length>MAX_ARCHIVE_BYTES){await reader.cancel();throw failure('tooLarge');}chunks.push(part.value);}
            }finally{reader.releaseLock();}
            return new root.Blob(chunks,{type:'application/zip'});
        }
        async function exportDraft(draft){
            return run(async()=>{
                const intent=values(draft),abort=new root.AbortController();
                const timer=root.setTimeout(()=>abort.abort(),30000);
                try{
                    const response=await api.raw('/api/v1/settings/appearance/export',{method:'POST',redirect:'error',signal:abort.signal,
                        headers:{'Content-Type':'application/json',Accept:'application/zip'},body:JSON.stringify(intent)});
                    if(!response.ok||!/^application\/zip(?:;|$)/i.test(response.headers.get('Content-Type')||''))throw failure('exportFailed');
                    const blob=await boundedBlob(response);
                    const signature=new Uint8Array(await blob.slice(0,4).arrayBuffer());
                    if(signature.length!==4||signature[0]!==80||signature[1]!==75||signature[2]!==3||signature[3]!==4)throw failure('exportFailed');
                    return {blob,filename:intent.template+'_scriptneko_theme.zip'};
                }finally{root.clearTimeout(timer);abort.abort();}
            });
        }
        async function importArchive(file,confirm=async()=>true){
            return run(async()=>{
                if(!file||file.size===0)throw failure('invalidArchive');
                if(file.size>MAX_ARCHIVE_BYTES)throw failure('tooLarge');
                if(!await confirm())return null;
                const body=new root.FormData();body.append('archive',file);
                const result=await api.request('/api/v1/settings/appearance/import',{method:'POST',body});
                if(result?.success!==true)throw failure('invalidArchive');
                return values(result.values);
            });
        }
        return {state,available,exportDraft,importArchive};
    }
    const api=Object.freeze({createTransfer,MAX_ARCHIVE_BYTES});
    if(typeof module!=='undefined'&&module.exports)module.exports=api;
    else root.ScriptNekoAppearanceTransfer=api;
})(globalThis);
