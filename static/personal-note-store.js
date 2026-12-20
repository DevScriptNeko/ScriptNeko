/* Shared notes have one locked writer; this tab journals unsaved text synchronously. */
(function(root) {
    'use strict';
    const fail = code => {throw Object.assign(new Error(code), {noteCode:code});};
    function create({storage, journal, key, scope, lock}) {
        if (!Array.isArray(scope) || scope.length !== 4 || scope.some(v => typeof v !== 'string' || !v)) fail('identity');
        const owner=JSON.stringify(scope), draftKey=key+':draft';
        let observed, pending=null, journalObserved, content='', problem=null, flight=Promise.resolve(), generation=0;
        let receipt=null;
        const get=(disk,k)=>{try {return disk.getItem(k);} catch {return fail('storage');}};
        function decode(raw, draft=false) {
            if (raw===null) return null;
            let value;try {value=JSON.parse(raw);} catch {return fail('invalid');}
            const stamped=!draft && value?.version===2;
            if (!value || Array.isArray(value) || Object.keys(value).length!==(draft?4:stamped?5:3)
                || JSON.stringify(value.scope)!==owner || typeof value.content!=='string'
                || (draft && value.base!==null && typeof value.base!=='string')
                || (stamped ? !revision(value.id) || (value.parent!==null && !revision(value.parent))
                            : value.version!==1)) fail('invalid');
            if (draft && value.base!==null) decode(value.base);
            return value;
        }
        const revision=id=>typeof id==='string' && /^[a-f0-9]{32}$/.test(id);
        function record(text,previous) {
            const id=Array.from(root.crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
            return JSON.stringify({version:2,scope:JSON.parse(owner),content:text,id,parent:previous?.id ?? null});
        }
        function load(snapshot) {
            try {
                const draftRaw=get(journal,draftKey), draft=decode(draftRaw,true);
                journalObserved=draftRaw;pending=draft;content=draft?.content ?? '';
                const raw=snapshot===undefined ? get(storage,key) : snapshot, saved=decode(raw);
                if (observed!==raw) receipt=null;
                observed=raw;content=draft?.content ?? saved?.content ?? '';
                problem=draft && draft.base!==raw && draft.content!==saved?.content ? 'changed' : null;
                return content;
            } catch(error) {problem=error.noteCode;throw error;}
        }
        function persistPending() {
            if (get(journal,draftKey)!==journalObserved) fail('changed');
            const raw=JSON.stringify(pending);
            try {journal.setItem(draftKey,raw);} catch {return fail('storage');}
            journalObserved=raw;
        }
        function stage(text) {
            if (typeof text!=='string') fail('invalid');
            content=text;
            pending={version:1,scope:JSON.parse(owner),base:pending ? pending.base : observed ?? null,content:text};
            try {persistPending();} catch(error) {problem=error.noteCode;throw error;}
        }
        async function saveNow(force=false) {
            if (!pending) return;
            try {
                // Do not overwrite an unreadable journal even with explicit conflict resolution.
                if (journalObserved===undefined) {journalObserved=get(journal,draftKey);decode(journalObserved,true);}
                persistPending();
                if (!lock) fail('unavailable');
                const candidate=pending, epoch=generation;
                await lock(key,()=>{
                    if(epoch!==generation)return;
                    const raw=get(storage,key), saved=decode(raw);
                    const same=saved?.content===candidate.content;
                    if (!force && raw!==candidate.base && !same) fail('changed');
                    const target=same ? raw : record(candidate.content,saved);
                    if (!same) {
                        try {storage.setItem(key,target);} catch {return fail('storage');}
                        receipt={parent:saved?.id ?? null};
                    } else if (raw!==observed) receipt=null;
                    observed=target;
                    // A storage event in the final checkpoint can set a new
                    // conflict, so clear the old error only inside the lock.
                    problem=null;
                    if (pending===candidate) {
                        if (get(journal,draftKey)!==journalObserved) fail('changed');
                        try {journal.removeItem(draftKey);} catch {return fail('storage');}
                        journalObserved=null;pending=null;
                    } else {
                        // Typing while waiting for the lock is a newer draft based on our receipt.
                        pending.base=target;persistPending();
                    }
                });
            } catch(error) {problem=error.noteCode || 'storage';throw error;}
        }
        function save(force=false) {
            flight=flight.catch(()=>{}).then(()=>saveNow(force));return flight;
        }
        function refresh(published) {
            if (pending) {problem='changed';return content;}
            try {
                // A different browser process can still read a stale snapshot
                // under the lock. Sibling writes share a parent. Recover our
                // displaced text before the UI adopts the winning record.
                const raw=get(storage,key);
                if (receipt && raw!==observed) {
                    const saved=decode(raw), own=decode(observed);
                    // The other tab may have typed again before we handled
                    // the event. Check the original publication as well.
                    const sibling=value=>value?.version===2 && value.parent===receipt.parent && value.id!==own.id;
                    let first=null;
                    if (published) try {first=decode(published);} catch { /* use the current record */ }
                    if (saved?.version===2 && saved.content!==content && saved.parent!==own.id
                        && (sibling(saved) || sibling(first))) {
                        stage(content);problem='changed';return content;
                    }
                }
                return load(raw);
            } catch(error) {problem=error.noteCode || 'storage';throw error;}
        }
        function discard() {
            try {
                const raw=get(storage,key), saved=decode(raw);
                if (get(journal,draftKey)!==journalObserved) fail('changed');
                journal.removeItem(draftKey);generation++;journalObserved=null;pending=null;observed=raw;receipt=null;
                content=saved?.content ?? '';problem=null;return content;
            } catch(error) {problem=error.noteCode || 'storage';throw error;}
        }
        return {load,stage,save,refresh,discard,text:()=>content,problem:()=>problem,dirty:()=>!!pending};
    }
    function historical(storages) {
        const items=[],failures=[];
        for (const storage of storages) {
            try {
                for(let i=0;i<storage.length;i++) {
                    const key=storage.key(i);
                    if (!key || (!key.startsWith('scriptneko.notes.v2:') && !key.startsWith('editor_notes_'))
                        || key.startsWith('editor_notes_open_') || key.endsWith(':open')) continue;
                    const text=storage.getItem(key);
                    if (typeof text==='string' && text) items.push({label:key,text});
                }
            } catch {failures.push('storage');}
        }
        return {items,failures};
    }
    const api={create,historical};
    if (typeof module!=='undefined') module.exports=api;else root.ScriptNekoPersonalNoteStore=api;
})(globalThis);
