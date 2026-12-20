/* Bounded local SHA-256. No network, game code, or whole-file buffers. */
(function(scope){
    'use strict';
    const CHUNK_BYTES=1024*1024;
    async function hashFile(file,createHash,onProgress=()=>{}) {
        if(!file || !Number.isSafeInteger(file.size) || file.size<1 || typeof file.slice!=='function')throw new Error('Invalid detection source');
        const hash=createHash();
        for(let offset=0;offset<file.size;offset+=CHUNK_BYTES) {
            const end=Math.min(file.size,offset+CHUNK_BYTES),bytes=await file.slice(offset,end).arrayBuffer();
            if(bytes.byteLength!==end-offset || bytes.byteLength>CHUNK_BYTES)throw new Error('Invalid detection chunk');
            hash.update(new Uint8Array(bytes));
            if(end===file.size || end%(4*CHUNK_BYTES)===0)onProgress(end);
        }
        return hash.hex();
    }
    if(typeof module==='object' && module.exports)module.exports={hashFile,CHUNK_BYTES};
    else {
        // Vendored js-sha256 1.0.0 (MIT). Kept as a pinned local asset.
        scope.importScripts('sha256.min.js');
        let busy=false;
        scope.onmessage=async event=>{
            const {id,file}=event.data || {};
            if(busy || !Number.isSafeInteger(id) || id<1)return;
            busy=true;
            try {
                const sha256=await hashFile(file,()=>scope.sha256.create(),done=>scope.postMessage({id,done,total:file.size}));
                scope.postMessage({id,sha256});
            } catch(_) {scope.postMessage({id,error:true});}
            finally {busy=false;}
        };
    }
})(typeof self==='object'?self:globalThis);
