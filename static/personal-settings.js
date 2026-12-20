/* Member pages mount the same settings owner with personal sections only. */
(function(root){
    'use strict';
    async function start(){
        await root.I18N.ready;
        const globalSettings=root.ScriptNekoGlobalSettings({api:root.scriptNekoApi,document:root.document,t:(key,values)=>root.I18N.t(key,values)});
        for(const name of ['openSettings','closeSettings','switchSettingsTab'])root[name]=globalSettings[name];
        root.ScriptNekoWorkspace.init({globalSettings});
    }
    if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',start,{once:true});else void start();
})(globalThis);
