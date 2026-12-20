/* Monotone per-entry read acknowledgements; never adopt historical folder keys. */
(function(root) {
    'use strict';
    function create({storage, scope, key, lock}) {
        const owner=JSON.stringify(scope);
        if (!Array.isArray(scope) || scope.length!==4 || scope.some(v=>typeof v!=='string'||!v)) throw Error('Missing reader identity');
        const projectId=scope[3];
        function entryKey(entry) {
            if (entry.project_id!==projectId || !entry.document_id || !Number.isSafeInteger(entry.id) || entry.id<1) throw Error('Invalid read destination');
            return key+':'+JSON.stringify([entry.document_id,entry.id]);
        }
        function read(entry) {
            const raw=storage.getItem(entryKey(entry));if (raw===null) return 0;
            const saved=JSON.parse(raw);
            if (!saved || Object.keys(saved).length!==5 || saved.version!==1 || JSON.stringify(saved.scope)!==owner
                || saved.document_id!==entry.document_id || saved.entry_id!==entry.id
                || !Number.isSafeInteger(saved.seen_id) || saved.seen_id<0) throw Error('Invalid read marker');
            return saved.seen_id;
        }
        async function mark(entry,id) {
            if (!Number.isSafeInteger(id)||id<0) throw Error('Invalid comment snapshot');
            const destination={...entry}, destinationKey=entryKey(destination);
            if (!lock) throw Error('Read marker storage unavailable');
            return lock(destinationKey,()=>{
                const seen=Math.max(read(destination),id);
                storage.setItem(destinationKey,JSON.stringify({version:1,scope:JSON.parse(owner),
                    document_id:destination.document_id,entry_id:destination.id,seen_id:seen}));
                return seen;
            });
        }
        return {read,mark};
    }
    const api={create};if(typeof module!=='undefined')module.exports=api;else root.ScriptNekoCommentReadStore=api;
})(globalThis);
