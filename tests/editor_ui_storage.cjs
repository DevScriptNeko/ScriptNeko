// Read the existing durable browser contract, without access to a controller instance.
function installStorageProbe() {
    window.scriptNekoTestStorage = Object.freeze({chat() {
        const scope = ScriptNekoBrowserScope.account(document);
        const key = ScriptNekoBrowserScope.key(scope, 'chat-commands', 1);
        const raw = sessionStorage.getItem(key);
        return {scope, key, raw, records: raw ? JSON.parse(raw).records : {}};
    }, editor() {
        const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        const scope=ScriptNekoBrowserScope.editor(document,config.PROJECT_ID);
        const key=ScriptNekoBrowserScope.key(scope,'editor-drafts',1),raw=sessionStorage.getItem(key);
        return {scope,key,raw,records:raw?JSON.parse(raw).records:{}};
    }, batch() {
        const config=JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
        const scope=ScriptNekoBrowserScope.editor(document,config.PROJECT_ID);
        const key=ScriptNekoBrowserScope.key(scope,'batch-edits',1),raw=sessionStorage.getItem(key);
        return {scope,key,raw,records:raw?JSON.parse(raw).records:{}};
    }});
}
module.exports = {installStorageProbe};
