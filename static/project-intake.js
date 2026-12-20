/* Canonical local selection for loose project sources; never reads game code. */
/** @param {typeof globalThis} root @param {()=>import('../docs/project-intake').ProjectIntakeModule} factory */
(function(root,factory){
    const api=factory();
    if(typeof module==='object' && module.exports)module.exports=api;
    else Object.assign(root,{ScriptNekoProjectIntake:api});
})(typeof globalThis==='object'?globalThis:this,function(){
    'use strict';
    const EXTENSIONS={dialogue:['txt','json','csv','xls','xlsx','ods','xml','xliff','sc'],image:['png','jpg','jpeg']};
    const MAX_FILES=5000,MAX_BYTES=63*1024**2;
    /** @param {string} code @returns {never} */
    const fail=code=>{throw Object.assign(new Error(code),{code});};
    /** @param {string} value */
    function path(value) {
        if(typeof value!=='string' || !value.isWellFormed())fail('wizard.intake.invalidPath');
        const normalized=value.normalize('NFC');
        if(!normalized || Array.from(normalized).length>1024 || normalized.split('/').length>32 || /[\\:\x00-\x1f\x7f*?<>|"]/.test(normalized)
            || normalized.split('/').some(part=>!part || part==='.' || part==='..' || part.length>255
                || /[ .]$/.test(part) || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(part)))fail('wizard.intake.invalidPath');
        return normalized;
    }
    /** Match Python's codepoint ordering for the canonical collection manifest.
     * @param {string} left @param {string} right */
    function comparePaths(left,right) {
        const a=Array.from(left),b=Array.from(right);
        for(let i=0;i<Math.min(a.length,b.length);i++) {
            const difference=/** @type {number} */(a[i].codePointAt(0))-/** @type {number} */(b[i].codePointAt(0));
            if(difference)return difference;
        }
        return a.length-b.length;
    }
    /** @param {Iterable<File>|ArrayLike<File>} input @param {{directory?:boolean;import_kinds?:Array<'dialogue'|'image'>}} [options]
     * @returns {import('../docs/project-intake').ProjectInputSelection} */
    function select(input,{directory=false,import_kinds=['dialogue','image']}={}) {
        if(!Array.isArray(import_kinds) || !import_kinds.length || import_kinds.length>2
            || new Set(import_kinds).size!==import_kinds.length || import_kinds.some(kind=>!Object.hasOwn(EXTENSIONS,kind))
            || JSON.stringify(import_kinds)!==JSON.stringify(['dialogue','image'].filter(kind=>import_kinds.includes(/** @type {'dialogue'|'image'} */(kind)))))fail('wizard.intake.chooseContent');
        const kinds=/** @type {Array<'dialogue'|'image'>} */(['dialogue','image'].filter(kind=>import_kinds.includes(/** @type {'dialogue'|'image'} */(kind))));
        const allowed=new Set(kinds.flatMap(kind=>EXTENSIONS[kind]));
        const files=Array.from(input);
        if(!files.length)fail('wizard.intake.empty');
        if(!directory && files.length===1 && /\.zip$/i.test(files[0].name)) {
            if(files[0].size>MAX_BYTES)fail('wizard.intake.tooLarge');
            return {kind:'zip',files:[{path:path(files[0].name),file:files[0]}],import_kinds:kinds,ignored:0,bytes:files[0].size};
        }
        /** @type {Array<{path:string;file:File}>} */
        const selected=[];
        /** @type {Map<string,string>} */
        const seen=new Map(),parents=new Map();
        /** @type {string|null} */
        let root=null;
        let bytes=0,ignored=0;
        for(const file of files) {
            let name=file.name;
            if(directory) {
                const relative=file.webkitRelativePath;
                if(typeof relative!=='string')fail('wizard.intake.invalidPath');
                const split=relative.indexOf('/');
                if(split<1)fail('wizard.intake.invalidPath');
                const prefix=path(relative.slice(0,split));
                if(root!==null && prefix!==root)fail('wizard.intake.invalidPath');
                root=prefix;name=relative.slice(split+1);
            }
            const extension=name.slice(name.lastIndexOf('.')+1).toLowerCase();
            if(!allowed.has(extension)) {
                if(!directory && !Object.values(EXTENSIONS).some(values=>values.includes(extension)))fail('wizard.intake.unsupported');
                ignored++;continue;
            }
            name=path(name);const key=name.toLocaleLowerCase('en-US');
            if(seen.has(key))fail('wizard.intake.duplicatePath');
            seen.set(key,name);
            const parts=name.split('/');
            for(let i=1;i<parts.length;i++) {
                const parent=parts.slice(0,i).join('/'),folded=parent.toLocaleLowerCase('en-US');
                if(parents.has(folded) && parents.get(folded)!==parent)fail('wizard.intake.duplicatePath');
                parents.set(folded,parent);
            }
            if(!Number.isSafeInteger(file.size) || file.size<0)fail('wizard.intake.invalidPath');
            bytes+=file.size;selected.push({path:name,file});
            if(selected.length>MAX_FILES)fail('wizard.intake.tooMany');
            if(bytes>MAX_BYTES)fail('wizard.intake.tooLarge');
        }
        if(!selected.length)fail('wizard.intake.empty');
        if([...parents.keys()].some(key=>seen.has(key)))fail('wizard.intake.duplicatePath');
        selected.sort((a,b)=>comparePaths(a.path,b.path));
        if(new TextEncoder().encode(JSON.stringify(selected.map(item=>item.path))).length>3*1024**2)fail('wizard.intake.tooMany');
        return {kind:'files',files:selected,import_kinds:kinds,ignored,bytes};
    }
    /** @param {import('../docs/project-intake').ProjectInputSelection} selection
     * @param {(file:File)=>Promise<string>} hashFile @param {Pick<Crypto,'subtle'>} [crypto] */
    async function fingerprint(selection,hashFile,crypto=globalThis.crypto) {
        if(selection.kind==='zip')return hashFile(selection.files[0].file);
        const rows=[];
        for(const item of selection.files)rows.push([item.path,item.file.size,await hashFile(item.file)]);
        const raw=new TextEncoder().encode('scriptneko-project-files-v1\0'+JSON.stringify(rows));
        const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',raw));
        return Array.from(digest,byte=>byte.toString(16).padStart(2,'0')).join('');
    }
    /** @param {File[]} files */
    function counts(files) {
        const result={dialogue:0,image:0};
        for(const file of files) {
            const extension=file.name.split('.').pop()?.toLowerCase() || '';
            if(EXTENSIONS.dialogue.includes(extension))result.dialogue++;
            if(EXTENSIONS.image.includes(extension))result.image++;
        }
        return result;
    }
    return Object.freeze({select,fingerprint,counts,MAX_BYTES,MAX_FILES});
});
