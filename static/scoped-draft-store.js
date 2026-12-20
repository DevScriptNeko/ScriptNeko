/* Synchronous session drafts: capture on input/unload, retain invalid evidence. */
(function(root) {
    'use strict';
    const object = value => !!value && typeof value === 'object' && !Array.isArray(value);
    const text = value => typeof value === 'string' && value.length > 0;
    const revision = value => Number.isSafeInteger(value) && value >= 0;
    const entry = value => object(value) && text(value.project_id) && text(value.document_id)
        && Number.isSafeInteger(value.id) && value.id > 0;
    function create({storage, key, scope, validate}) {
        if (!Array.isArray(scope) || scope.length < 2 || !scope.every(text)) throw new Error('Missing draft owner');
        const owner = JSON.stringify(scope);
        let observed, blocked = false, problem = null, records = {};
        try {
            if (!storage) throw new Error('Storage unavailable');
            observed = storage.getItem(key) ?? null;
            if (observed !== null) {
                const saved = JSON.parse(observed);
                if (!object(saved) || Object.keys(saved).length !== 3 || saved.version !== 1
                    || JSON.stringify(saved.scope) !== owner || !validate(saved.records)) throw new Error('Invalid draft');
                records = saved.records;
            }
        } catch { blocked = true; problem = 'draft_storage'; }
        function write(value) {
            if (blocked) return false;
            try {
                if (!validate(value)) {blocked = true; problem = 'draft_invalid'; return false;}
                // sessionStorage belongs to this tab; shared popup recovery uses one authoritative store.
                if ((storage.getItem(key) ?? null) !== observed) {blocked = true; problem = 'draft_changed'; return false;}
                const saved = JSON.stringify({version:1, scope:JSON.parse(owner), records:value});
                storage.setItem(key, saved); observed = saved; problem = null; return true;
            } catch {problem = 'draft_storage'; return false;}
        }
        return {records, write, problem:()=>problem, durable:()=>!problem,
            failure:()=>({success:false, code:problem || 'draft_storage', error:'Draft storage unavailable or changed. Keep this tab open; restore access or recover the text explicitly.'})};
    }
    const api = {create, object, text, revision, entry};
    if (typeof module !== 'undefined') module.exports = api;
    else root.ScriptNekoDraftStore = api;
})(globalThis);
