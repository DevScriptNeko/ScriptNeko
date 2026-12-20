/* Restore layout before the body is parsed; navigation and i18n may load later. */
/** @param {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} root */
(function(root){
    'use strict';
    const document=root.document,scopes=root.ScriptNekoBrowserScope;
    /** @type {string|null} */ let preference=null;
    let collapsed=false;
    try{preference=scopes.key(scopes.workspace(document),'workspace-sidebar',1);}
    catch{/* Unverified sessions have no persistent preference. */}
    function paint(){document.documentElement.classList.toggle('v3-sidebar-collapsed',collapsed);}
    function read(){
        try{if(preference)collapsed=root.localStorage.getItem(preference)==='1';}
        catch{/* Keep the current layout if browser storage becomes unavailable. */}
        paint();
    }
    /** @param {boolean} enabled */
    function write(enabled){
        collapsed=enabled;paint();
        try{if(preference)root.localStorage.setItem(preference,enabled?'1':'0');}
        catch{/* Layout still works when the preference cannot be persisted. */}
    }
    Object.assign(root,{ScriptNekoWorkspaceSidebar:Object.freeze({read,write,collapsed:()=>collapsed})});
    read();
})(/** @type {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} */(globalThis));
