/* Metadata-only browser drop traversal; source bytes belong to downstream intake. */
/** @param {typeof globalThis} root @param {()=>import('../docs/project-input-drop').ProjectInputDropModule} factory */
(function(root,factory){
    const api=factory();
    if(typeof module==='object' && module.exports)module.exports=api;
    else Object.assign(root,{ScriptNekoProjectInputDrop:api});
})(typeof globalThis==='object'?globalThis:this,function(){
    'use strict';
    // Same raw handle ceiling as native game-assets inputIndex, not the smaller
    // generic upload limit. Native archives may be gigabytes before recognition.
    const MAX_FILES=250000,MAX_DEPTH=32,CALLBACK_TIMEOUT=30000;
    /** @param {string} code @param {unknown} [cause] */
    const failure=(code,cause)=>Object.assign(new Error(code,{cause}),{code});
    /** @param {string} code @param {unknown} [cause] @returns {never} */
    const fail=(code,cause)=>{throw failure(code,cause);};
    /** @param {AbortSignal|undefined} signal */
    function active(signal){
        if(signal?.aborted)throw Object.assign(failure('wizard.intake.cancelled',signal.reason),{name:'AbortError'});
    }
    /** @param {string} value */
    function component(value){
        if(typeof value!=='string' || !value.isWellFormed())fail('wizard.intake.invalidPath');
        const name=value.normalize('NFC');
        if(!name || name==='.' || name==='..' || name.length>255 || /[\\/:\x00-\x1f\x7f*?<>|"]/.test(name)
            || /[ .]$/.test(name) || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name))fail('wizard.intake.invalidPath');
        return name;
    }
    /** @param {File} file */
    function checkedFile(file){
        if(!file || typeof file.name!=='string' || !Number.isSafeInteger(file.size) || file.size<0
            || !Number.isSafeInteger(file.lastModified) || file.lastModified<0)fail('wizard.intake.dropReadFailed');
        // Browser brand checks use only immutable metadata, never source bytes.
        // A forged File-like object must not become the string "[object Object]"
        // when placed in a Blob wrapper.
        if(Object.getOwnPropertyDescriptor(Blob.prototype,'size')?.get?.call(file)!==file.size
            || Object.getOwnPropertyDescriptor(File.prototype,'name')?.get?.call(file)!==file.name)fail('wizard.intake.dropReadFailed');
        component(file.name);
        return file;
    }
    /** @template T @param {(success:(value:T)=>void,error:(error:unknown)=>void)=>void} start
     * @param {AbortSignal|undefined} signal @returns {Promise<T>} */
    function callback(start,signal){
        active(signal);
        return new Promise((resolve,reject)=>{
            let settled=false;
            /** @param {unknown} error @param {T} [value] */
            const finish=(error,value)=>{
                if(settled)return;settled=true;clearTimeout(timer);signal?.removeEventListener('abort',cancel);
                if(error)reject(error);else resolve(/** @type {T} */(value));
            };
            const cancel=()=>finish(Object.assign(failure('wizard.intake.cancelled',signal?.reason),{name:'AbortError'}));
            const timer=setTimeout(()=>finish(failure('wizard.intake.dropReadFailed')),CALLBACK_TIMEOUT);
            signal?.addEventListener('abort',cancel,{once:true});
            if(signal?.aborted){cancel();return;}
            try{start(value=>finish(null,value),error=>finish(failure('wizard.intake.dropReadFailed',error)));}
            catch(error){finish(failure('wizard.intake.dropReadFailed',error));}
        });
    }
    /** @param {Pick<DataTransfer,'items'|'files'>} transfer @param {import('../docs/project-input-drop').ProjectInputDropOptions} [options]
     * @returns {Promise<import('../docs/project-input-drop').ProjectInputDropResult>} */
    async function readSelection(transfer,{signal,maxFiles=MAX_FILES}={}){
        active(signal);
        if(!Number.isSafeInteger(maxFiles) || maxFiles<1 || maxFiles>MAX_FILES)fail('wizard.intake.dropTooMany');
        /** @type {Array<{entry:FileSystemEntry|null;file:File|null}>} */
        const roots=[];
        /** @type {File[]} */
        let fallback=[];
        try{
            // DataTransfer becomes protected outside the drop event. Capture
            // every entry and File now, not after an asynchronous traversal.
            const fileList=transfer.files || [],itemList=transfer.items || [];
            if(!Number.isSafeInteger(fileList.length) || fileList.length<0 || fileList.length>maxFiles
                || !Number.isSafeInteger(itemList.length) || itemList.length<0
                || itemList.length>maxFiles*2+MAX_DEPTH+1)fail('wizard.intake.dropTooMany');
            fallback=Array.from(fileList);
            for(const item of Array.from(itemList)){
                if(item.kind!=='file')continue;
                const entry=typeof item.webkitGetAsEntry==='function'?item.webkitGetAsEntry():null;
                const file=item.getAsFile();
                if(!entry && !file)fail('wizard.intake.dropReadFailed');
                roots.push({entry,file});
                if(roots.length>maxFiles)fail('wizard.intake.dropTooMany');
            }
        }catch(error){
            if(error instanceof Error && 'code' in error)throw error;
            fail('wizard.intake.dropReadFailed',error);
        }
        if(!roots.length)for(const file of fallback)roots.push({entry:null,file});
        if(!roots.length)fail('wizard.intake.empty');
        if(roots.length>maxFiles)fail('wizard.intake.dropTooMany');
        const directories=roots.filter(root=>root.entry?.isDirectory);
        if(directories.length && (directories.length!==1 || roots.length!==1))fail('wizard.intake.mixedSources');
        /** @type {File[]} */
        const files=[];
        const seen=new Set(),entries=new WeakSet();
        let visited=0;
        /** @param {string} name */
        function unique(name){
            if(Array.from(name).length>1024)fail('wizard.intake.invalidPath');
            const key=name.toLocaleLowerCase('en-US');
            if(seen.has(key))fail('wizard.intake.duplicatePath');
            seen.add(key);
        }
        /** @param {File} original @param {string} relative */
        function append(original,relative){
            active(signal);checkedFile(original);
            if(files.length>=maxFiles)fail('wizard.intake.dropTooMany');
            unique(relative || component(original.name));
            if(relative){
                const wrapped=new File([original],original.name,{type:original.type,lastModified:original.lastModified});
                Object.defineProperty(wrapped,'webkitRelativePath',{value:relative,writable:false,configurable:false});
                files.push(wrapped);
            }else files.push(original);
        }
        /** @param {FileSystemEntry} entry @param {string[]} parents @param {number} depth */
        async function visit(entry,parents,depth){
            active(signal);
            if(!entry || entries.has(entry) || typeof entry.isFile!=='boolean' || typeof entry.isDirectory!=='boolean'
                || entry.isFile===entry.isDirectory)fail('wizard.intake.invalidPath');
            entries.add(entry);
            if(++visited>maxFiles*2+MAX_DEPTH+1)fail('wizard.intake.dropTooMany');
            if(depth>MAX_DEPTH)fail('wizard.intake.invalidPath');
            const name=component(entry.name),parts=[...parents,name],relative=parts.join('/');
            if(entry.isDirectory){
                unique(relative);
                /** @type {FileSystemDirectoryReader} */
                let reader;
                try{reader=/** @type {FileSystemDirectoryEntry} */(entry).createReader();}
                catch(error){fail('wizard.intake.dropReadFailed',error);}
                for(;;){
                    const batch=await callback((success,error)=>reader.readEntries(success,error),signal);
                    if(!Array.isArray(batch))fail('wizard.intake.dropReadFailed');
                    if(!batch.length)break;
                    if(batch.length>maxFiles*2+MAX_DEPTH+1-visited)fail('wizard.intake.dropTooMany');
                    for(const child of batch)await visit(child,parts,depth+1);
                }
            }else if(entry.isFile){
                const file=await callback((success,error)=>/** @type {FileSystemFileEntry} */(entry).file(success,error),signal);
                if(file.name!==entry.name)fail('wizard.intake.invalidPath');
                append(file,relative);
            }else fail('wizard.intake.dropReadFailed');
        }
        if(directories.length){
            await visit(/** @type {FileSystemEntry} */(directories[0].entry),[],0);
            if(!files.length)fail('wizard.intake.empty');
            return {files,directory:true};
        }
        let directory=false,rootName='';
        for(const root of roots){
            active(signal);
            const file=checkedFile(root.file || await callback((success,error)=>{
                if(!root.entry?.isFile)fail('wizard.intake.dropReadFailed');
                /** @type {FileSystemFileEntry} */(root.entry).file(success,error);
            },signal));
            const relative=file.webkitRelativePath || '';
            if(relative){
                const parts=relative.split('/').map(component);
                if(parts.length<2 || parts.length>MAX_DEPTH+1 || files.length && !directory)fail('wizard.intake.mixedSources');
                if(rootName && rootName!==parts[0])fail('wizard.intake.mixedSources');
                directory=true;rootName=parts[0];append(file,parts.join('/'));
            }else{
                if(directory)fail('wizard.intake.mixedSources');
                append(file,'');
            }
        }
        if(!directory && files.some(file=>/\.zip$/i.test(file.name)) && files.length!==1)fail('wizard.intake.mixedSources');
        return {files,directory};
    }
    /** @param {Pick<DataTransfer,'items'|'files'>} transfer @param {import('../docs/project-input-drop').ProjectInputDropOptions} [options] */
    function read(transfer,options){
        return readSelection(transfer,options).catch(error=>{
            if(error instanceof Error && 'code' in error && typeof error.code==='string'
                && error.code.startsWith('wizard.intake.'))throw error;
            active(options?.signal);
            throw failure('wizard.intake.dropReadFailed',error);
        });
    }
    return Object.freeze({read,MAX_FILES,MAX_DEPTH});
});
