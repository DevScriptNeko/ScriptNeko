/* Standalone statistics are another presentation of the workspace read owner. */
/** @param {Window & typeof globalThis & import('../docs/editor-statistics').StatisticsRuntime} root */
(function(root) {
    'use strict';
    const node = root.document.getElementById('page-bootstrap');
    if (!node) throw new Error('Missing statistics bootstrap');
    const data = JSON.parse(node.textContent || '{}');
    if (typeof data.projectId !== 'string' || !/^[0-9a-f]{32}$/.test(data.projectId)) throw new Error('Invalid statistics project ID');
    const projectId = data.projectId;
    /** @param {string} [text] */
    const esc = text => String(text || '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character] || character));
    const controller = root.ScriptNekoEditorStatistics.create({
        document:root.document, projectId, pageMode:true, bodyId:'sp-body-wrap',
        readLanguage:()=>root.I18N.getLang(), t:(key,values)=>root.I18N.t(key,values), esc,
        createLifetime:() => root.ScriptNekoEditorLifetime.create(root),
        request:signal => root.scriptNekoApi.result(`/api/v1/projects/${projectId}/statistics/summary`,{signal}),
        requestPage:signal => root.scriptNekoApi.result(`/api/v1/projects/${projectId}/statistics/page`,{signal})
    });
    root.addEventListener('pagehide',() => controller.suspend());
    root.addEventListener('pageshow',event => {if (event.persisted) controller.resume();});
    void root.I18N.ready.then(()=>controller.open());
})(/** @type {Window & typeof globalThis & import('../docs/editor-statistics').StatisticsRuntime} */(globalThis));
