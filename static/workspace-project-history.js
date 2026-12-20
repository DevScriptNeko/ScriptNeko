/* Recent projects are an account-scoped browser preference, never an access list. */
/** @param {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} root */
(function(root) {
    'use strict';
    /** @param {unknown} value @returns {value is string} */
    const valid = value => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
    const limit = 50;
    /** @type {Storage|undefined} */ let storage;
    let key = '';
    /** @type {Record<string,number>} */ let memory = {};
    function read() {
        try {
            const parsed = JSON.parse(storage?.getItem(key) || '{}');
            if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') return {};
            return Object.fromEntries(Object.entries(parsed).filter(([id,time]) => valid(id) && Number.isSafeInteger(time) && time > 0 && time <= Date.now())
                .sort((a,b) => Number(b[1])-Number(a[1])).slice(0,limit));
        } catch {return memory;}
    }
    function init() {
        try {
            key = root.ScriptNekoBrowserScope.key(root.ScriptNekoBrowserScope.account(root.document),'recent-projects',1);
            storage = root.localStorage;
        } catch {return;}
        if (root.document.body.dataset.v3Scope !== 'project') return;
        const id = root.document.getElementById('v3-sidebar')?.dataset.projectId;
        if (!valid(id)) return;
        memory = Object.fromEntries([[id,Date.now()],...Object.entries(read()).filter(([identity])=>identity!==id)].slice(0,limit));
        try {storage.setItem(key,JSON.stringify(memory));} catch {}
    }
    root.ScriptNekoProjectHistory = Object.freeze({read});
    if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})(/** @type {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} */(globalThis));
