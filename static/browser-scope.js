/* Storage namespaces come from the rendered host, never a folder or a URL. */
(function(root, factory) {
    const api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.ScriptNekoBrowserScope = api;
})(typeof globalThis === 'object' ? globalThis : this, function() {
    'use strict';
    function account(document) {
        const installation = document.querySelector('meta[name="scriptneko-installation-id"]')?.content;
        const user = document.querySelector('meta[name="scriptneko-user-id"]')?.content;
        if (!installation || !/^[1-9][0-9]*$/.test(user || '')) throw new Error('Browser account identity unavailable');
        return Object.freeze([installation, user]);
    }
    function key(scope, feature, version) {
        if (!Array.isArray(scope) || scope.length < 2 || scope.some(v => typeof v !== 'string' || !v)) {
            throw new Error('Browser account identity unavailable');
        }
        return 'scriptneko:' + feature + ':v' + version + ':' + JSON.stringify(scope);
    }
    // Workspace presentation follows the account or verified guest session,
    // across projects, and is available in the head before the editor mounts.
    function workspace(document) {
        if (document.querySelector('meta[name="scriptneko-user-id"]')?.content) return account(document);
        const installation = document.querySelector('meta[name="scriptneko-installation-id"]')?.content;
        const guest = document.querySelector('meta[name="scriptneko-guest-id"]')?.content;
        if (!installation || !/^[a-f0-9]{64}$/.test(guest || '')) throw new Error('Missing workspace session identity');
        return Object.freeze([installation, 'guest', guest]);
    }
    function editor(document, projectId) {
        if (!/^[a-f0-9]{32}$/.test(projectId || '')) throw new Error('Missing project identity');
        const user = document.querySelector('meta[name="scriptneko-user-id"]')?.content;
        if (user) {const [installation, id] = account(document); return [installation, 'account', id, projectId];}
        const installation = document.querySelector('meta[name="scriptneko-installation-id"]')?.content;
        const guest = document.querySelector('meta[name="scriptneko-guest-id"]')?.content;
        if (!installation || !/^[a-f0-9]{64}$/.test(guest || '')) throw new Error('Missing guest session identity');
        return [installation, 'guest', guest, projectId];
    }
    return {account, editor, workspace, key};
});
