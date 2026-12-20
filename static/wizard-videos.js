/* SPDX-License-Identifier: GPL-3.0-only */
/* Wizard media stays in this browser. Never include a video Blob in project uploads. */
(() => {
    'use strict';
    const types = new Map([
        ['mp4','video/mp4'], ['webm','video/webm'], ['mkv','video/x-matroska'], ['ogv','video/ogg']
    ]);
    const extension = name => /\.([^.\/]+)$/.exec(name)?.[1].toLowerCase();
    const isVideo = file => types.has(extension(file.name));
    const maxFiles = 5000, MiB = 1024**2;
    const failure = (code,cause) => Object.assign(new Error(code,{cause}),{code});
    const invalid = () => { throw failure('wizard.intake.dropReadFailed'); };
    const check = signal => {
        if (signal?.aborted) throw Object.assign(failure('wizard.intake.cancelled'),{name:'AbortError'});
    };
    function portable(name) {
        const parts = name.split('/');
        return name.isWellFormed() && name.length <= 1024 && parts.length <= 32 &&
            !/[\\:\x00-\x1f\x7f-\x9f*?<>|"]/.test(name) &&
            parts.every(p => p && p.length <= 255 && !/[ .]$/.test(p) &&
                !/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(p));
    }
    function kind(name) {
        if (isVideo({name})) return 'video';
        const leaf = name.slice(name.lastIndexOf('/') + 1);
        if (/^(prompt\.txt$|glossary(?:\..*)?\.csv$|characters\.csv$|\.scriptneko-)/i.test(leaf)) return null;
        if (/\.(png|jpe?g)$/i.test(leaf)) return 'image';
        if (/\.(txt|json|csv|xls|xlsx|ods|xml|xliff|sc)$/i.test(leaf)) return 'dialogue';
        return null;
    }
    async function signature(file) {
        const b = new Uint8Array(await file.slice(0,512).arrayBuffer());
        const header = String.fromCharCode(...b);
        switch (extension(file.name)) {
            case 'mp4': return header.slice(4,8) === 'ftyp';
            case 'ogv': return header.startsWith('OggS') && header.includes('\x80theora');
            case 'mkv': return header.startsWith('\x1aE\xdf\xa3') && header.includes('matroska');
            case 'webm': return header.startsWith('\x1aE\xdf\xa3') && header.includes('webm');
            default: return false;
        }
    }
    async function scan(files,{directory=false,signal}={}) {
        check(signal);
        const selected = [], names = new Set();
        for (const file of files) {
            check(signal);
            if (!isVideo(file) || !file.size) continue;
            const relative = directory ? file.webkitRelativePath : file.name;
            if (!relative || !portable(relative)) continue;
            const name = (directory ? relative.split('/').slice(1).join('/') : relative).normalize('NFC');
            if (!name || name.length > 512 || !isVideo({name})) continue;
            if (selected.length >= maxFiles) throw failure('wizard.intake.tooMany');
            if (file.size > 16*1024*MiB) throw failure('wizard.intake.tooLarge');
            if (!await signature(file)) continue;
            const id = name.toLowerCase();
            if (names.has(id)) throw failure('wizard.intake.duplicatePath');
            names.add(id);
            selected.push(new File([file],name,{type:types.get(extension(name)),lastModified:file.lastModified}));
        }
        check(signal);
        return selected;
    }

    // Only ZIPs with media are unpacked here. All other archives keep their normal
    // server import protocol. No embedded paths are resolved on the filesystem.
    async function zipIndex(file,signal) {
        check(signal);
        if (file.size > 63*MiB) throw failure('wizard.intake.tooLarge');
        const tail = new DataView(await file.slice(-65557).arrayBuffer());
        let end = tail.byteLength - 22;
        while (end >= 0 && (tail.getUint32(end,true) !== 0x06054b50 ||
                end+22+tail.getUint16(end+20,true) !== tail.byteLength)) end--;
        if (end < 0 || tail.getUint32(end+4,true) !== 0) invalid();
        const count = tail.getUint16(end+10,true), size = tail.getUint32(end+12,true);
        const offset = tail.getUint32(end+16,true);
        if (count > maxFiles) throw failure('wizard.intake.tooMany');
        if (count !== tail.getUint16(end+8,true) || offset+size !== file.size-tail.byteLength+end) invalid();
        const dir = new DataView(await file.slice(offset,offset+size).arrayBuffer());
        const decoder = new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
        const names = new Map(), rows = [];
        let cursor = 0, total = 0;
        for (let n=0; n<count; n++) {
            check(signal);
            if (cursor+46 > size || dir.getUint32(cursor,true) !== 0x02014b50) invalid();
            const u16 = i => dir.getUint16(cursor+i,true), u32 = i => dir.getUint32(cursor+i,true);
            const flags = u16(8), method = u16(10), mode = u32(38) >>> 28;
            const next = cursor + 46 + u16(28) + u16(30) + u16(32);
            if (next > size || u16(34) || (flags & ~0x080e) || ![0,8].includes(method)) invalid();
            const rawName = new Uint8Array(dir.buffer,cursor+46,u16(28));
            let name;
            try { name = decoder.decode(rawName).normalize('NFC'); } catch { invalid(); }
            const folder = name.endsWith('/');
            if (folder) name = name.slice(0,-1);
            if (!portable(name) || (mode !== 0 && mode !== (folder ? 4 : 8)))
                throw failure('wizard.intake.invalidPath');
            const id = name.toLowerCase();
            if (names.has(id)) throw failure('wizard.intake.duplicatePath');
            names.set(id,folder);
            total += u32(24);
            if (total > 512*MiB) throw failure('wizard.intake.tooLarge');
            if (!folder && kind(name)) rows.push({name,rawName,flags,method,crc:u32(16),packed:u32(20),
                size:u32(24),start:u32(42),limit:offset});
            cursor = next;
        }
        if (cursor !== size) invalid();
        for (const id of names.keys()) {
            let slash = id.indexOf('/');
            while (slash !== -1) {
                if (names.get(id.slice(0,slash)) === false) throw failure('wizard.intake.duplicatePath');
                slash = id.indexOf('/',slash+1);
            }
        }
        check(signal);
        return rows;
    }
    async function inspectZip(file,{signal}={}) {
        const result = {dialogue:0,image:0,video:0};
        for (const row of await zipIndex(file,signal)) result[kind(row.name)]++;
        return result;
    }
    const crcTable = Uint32Array.from({length:256},(_,byte) => {
        for (let i=0;i<8;i++) byte = (byte >>> 1) ^ ((byte & 1) ? 0xedb88320 : 0);
        return byte;
    });
    async function unpackEntry(file,row,signal) {
        const {start,rawName,method,size,packed,flags,limit,name} = row;
        const end = start+30+rawName.length;
        if (end > limit) invalid();
        const head = new DataView(await file.slice(start,end).arrayBuffer());
        if (head.getUint32(0,true) !== 0x04034b50 || flags !== head.getUint16(6,true) ||
                method !== head.getUint16(8,true) || rawName.length !== head.getUint16(26,true) ||
                !rawName.every((byte,i)=>head.getUint8(30+i) === byte)) invalid();
        const offset = end + head.getUint16(28,true);
        if (offset+packed > limit || (method === 0 && packed !== size)) invalid();
        let stream = file.slice(offset,offset+packed).stream();
        if (method === 8) stream = stream.pipeThrough(new DecompressionStream('deflate-raw'));
        const reader = stream.getReader(), chunks = [];
        let used = 0, crc = -1;
        try {
            for (;;) {
                check(signal);
                const {done,value} = await reader.read();
                if (done) break;
                used += value.length;
                if (used > size) invalid();
                for (let j=0;j<value.length;j++) crc = (crc>>>8) ^ crcTable[(crc ^ value[j]) & 255];
                chunks.push(value);
            }
        } finally { await reader.cancel().catch(()=>{}); }
        if (used !== size || (~crc >>> 0) !== row.crc) invalid();
        return new File(chunks,name,{type:types.get(extension(name)) || '',lastModified:file.lastModified});
    }
    async function unpack(file,{signal}={}) {
        const files = [];
        try {
            for (const row of await zipIndex(file,signal)) {
                check(signal);
                files.push(await unpackEntry(file,row,signal));
            }
        } catch (error) {
            if (String(error.code).startsWith('wizard.intake.')) throw error;
            invalid();
        }
        check(signal);
        return files;
    }

    // One transaction replaces the complete browser-local selection. The IDB key
    // comes from the signed-in account, installation and persistent project ID.
    function scopeKey(projectId) {
        const scope = window.ScriptNekoBrowserScope;
        scope.account(document); // Never associate local media with a guest link.
        return scope.key(scope.editor(document,projectId),'wizard-videos',1);
    }
    async function store(projectId,op,value) {
        const key = scopeKey(projectId);
        return new Promise((resolve,reject) => {
            const dbRequest = indexedDB.open('scriptneko-wizard-videos',1);
            let blocked = false;
            dbRequest.onupgradeneeded = () => dbRequest.result.createObjectStore('projects');
            dbRequest.onblocked = () => {blocked=true;reject(failure('wizard.draft.storage'));};
            dbRequest.onerror = () => reject(dbRequest.error);
            dbRequest.onsuccess = () => {
                const db = dbRequest.result;
                if (blocked) {db.close();return;}
                try {
                    const tx = db.transaction('projects',op === 'get' ? 'readonly' : 'readwrite');
                    const table = tx.objectStore('projects');
                    const request = op === 'put' ? table.put(value,key) : table[op](key);
                    tx.oncomplete = () => resolve(request.result);
                    tx.onabort = () => reject(tx.error);
                } catch (error) { reject(error); }
                finally { db.close(); }
            };
        });
    }
    async function save(projectId,files,enabled) {
        const items = [];
        scopeKey(projectId);
        if (enabled) {
            for (const file of files) {
                const fingerprint = await window.ScriptNekoGameAssets.hashFile(file);
                items.push({info:{name:file.name,size:file.size,fingerprint},file});
            }
        }
        try { await store(projectId,'put',{enabled:!!enabled,items}); }
        catch (error) { throw failure('wizard.draft.storage',error); }
    }
    async function load(projectId) {
        const record = await store(projectId,'get');
        if (!record || typeof record.enabled !== 'boolean' || !Array.isArray(record.items)) return null;
        return {enabled:record.enabled,items:record.enabled ? record.items.filter(({info,file}) =>
            file instanceof Blob && file.size === info?.size && isVideo(info) && portable(info.name) &&
            info.name.length <= 512 && /^[a-f0-9]{64}$/.test(info.fingerprint)) : []};
    }
    const clear = projectId => store(projectId,'delete');
    window.ScriptNekoWizardVideos = Object.freeze({isVideo,scan,inspectZip,unpack,save,load,clear});
})();

