/* Persist user-granted directory capabilities, scoped by the host's BrowserScope key. */
(function(/** @type {import('../docs/game-directory-store.d.ts').GameDirectoryStoreBrowser} */ root,
    /** @type {()=>import('../docs/game-directory-store.d.ts').GameDirectoryStoreModule} */ factory){
    'use strict';
    const api=factory();
    if(typeof module==='object'&&module.exports)module.exports=api;
    else root.ScriptNekoGameDirectoryStore=api;
})(/** @type {import('../docs/game-directory-store.d.ts').GameDirectoryStoreBrowser} */ (globalThis),function(){
    'use strict';
    const database='scriptneko-game-directories',version=1,table='directories';
    /** @param {import('../docs/game-directory-store.d.ts').GameDirectoryStoreFailure['code']} code */
    const failure=code=>Object.assign(new Error(code),{code});
    /** @param {unknown} value @returns {value is import('../docs/game-directory-store.d.ts').RememberedGameDirectory} */
    function directory(value){
        if(!value||typeof value!=='object')return false;
        const handle=/** @type {Partial<import('../docs/game-directory-store.d.ts').RememberedGameDirectory>} */ (value);
        return handle.kind==='directory'&&typeof handle.name==='string'&&handle.name.length>0&&handle.name.length<=255
            &&typeof handle.getDirectoryHandle==='function'&&typeof handle.getFileHandle==='function'
            &&typeof handle.isSameEntry==='function'&&typeof handle.queryPermission==='function';
    }
    /** @param {import('../docs/game-directory-store.d.ts').RememberedGameDirectory} handle
     * @returns {Promise<import('../docs/game-directory-store.d.ts').GameDirectorySelection>} */
    async function selection(handle){
        if(!directory(handle))throw failure('directory_store_invalid');
        let permission;
        try{permission=await handle.queryPermission({mode:'readwrite'});}
        catch(error){
            // A removed directory is retained so the UI can offer an explicit replacement.
            if(error instanceof DOMException&&['NotAllowedError','NotFoundError'].includes(error.name))permission='denied';
            else throw failure('directory_store_failed');
        }
        if(!['granted','prompt','denied'].includes(permission))throw failure('directory_store_invalid');
        return {handle,permission:/** @type {PermissionState} */ (permission)};
    }
    /** @param {{indexedDB:IDBFactory,key:string}} options
     * @returns {Readonly<import('../docs/game-directory-store.d.ts').GameDirectoryStore>} */
    function create({indexedDB,key}){
        if(!indexedDB||typeof indexedDB.open!=='function')throw failure('directory_store_unavailable');
        if(typeof key!=='string'||!key||key.length>2048||/[\u0000-\u001f\u007f]/.test(key))throw failure('directory_store_invalid');
        /** @type {Promise<unknown>} */ let flight=Promise.resolve();
        /** @template T @param {()=>Promise<T>} operation @returns {Promise<T>} */
        function serialize(operation){const result=flight.catch(()=>{}).then(operation);flight=result;return result;}
        /** @returns {Promise<IDBDatabase>} */
        function open(){
            return new Promise((resolve,reject)=>{
                let settled=false;
                const rejectOpen=()=>{settled=true;reject(failure('directory_store_failed'));};
                /** @type {IDBOpenDBRequest} */ let request;
                try{request=indexedDB.open(database,version);}catch{rejectOpen();return;}
                request.onerror=rejectOpen;
                request.onblocked=rejectOpen;
                request.onupgradeneeded=()=>{
                    const db=request.result;
                    if(!db.objectStoreNames.contains(table))db.createObjectStore(table);
                };
                request.onsuccess=()=>{
                    const db=request.result;
                    if(settled){db.close();return;}
                    db.onversionchange=()=>db.close();settled=true;resolve(db);
                };
            });
        }
        /** @template T @param {IDBTransactionMode} mode
         * @param {(store:IDBObjectStore)=>IDBRequest<T>} operation @returns {Promise<T>} */
        async function transact(mode,operation){
            const db=await open();
            try{
                return await new Promise((resolve,reject)=>{
                    /** @type {IDBTransaction} */ let transaction;
                    /** @type {IDBRequest<T>} */ let request;
                    try{transaction=db.transaction(table,mode);request=operation(transaction.objectStore(table));}
                    catch{reject(failure('directory_store_failed'));return;}
                    transaction.oncomplete=()=>resolve(request.result);
                    transaction.onabort=()=>reject(failure('directory_store_failed'));
                    transaction.onerror=()=>reject(failure('directory_store_failed'));
                });
            }finally{db.close();}
        }
        return Object.freeze({
            get:()=>serialize(async()=>{
                const value=await transact('readonly',store=>store.get(key));
                if(value===undefined)return null;
                if(!value||typeof value!=='object'||Object.keys(value).length!==2||value.version!==1||!directory(value.handle)){
                    throw failure('directory_store_invalid');
                }
                return selection(value.handle);
            }),
            set:/** @param {import('../docs/game-directory-store.d.ts').RememberedGameDirectory} handle */ handle=>serialize(async()=>{
                const value=await selection(handle);
                await transact('readwrite',store=>store.put({version:1,handle},key));
                return value;
            }),
            clear:()=>serialize(async()=>{await transact('readwrite',store=>store.delete(key));})
        });
    }
    return {create};
});
