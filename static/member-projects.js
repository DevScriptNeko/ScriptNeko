/* Hydrate server-authorized cards with the shared literal-text presenter.
 * No administrative controls, mutation client or background queue is created. */
/** @param {Window & typeof globalThis & import('../docs/workspace-project-card').ProjectCardRuntime} root */
(function(root) {
    'use strict';
    async function init() {
        const document=root.document, payload=document.getElementById('v3-member-projects');
        if (!payload) return;
        const {projects,providers}=/** @type {import('../docs/workspace-project-card').MemberProjectsBootstrap} */(JSON.parse(payload.textContent||'{}'));
        await root.I18N.ready;
        function render() {
            for (const project of projects) {
                const card=document.querySelector('.project-section[data-project-id="'+project.id+'"]');
                if (!(card instanceof root.HTMLElement)) continue;
                if (card) root.ScriptNekoProjectCard.fill(card,project,{document,t:(key,values)=>root.I18N.t(key,values),
                    language:root.I18N.getLang(),providerName:providers.find(value=>value.id===project.engine)?.name});
            }
            document.dispatchEvent(new Event('projects:rendered'));
        }
        document.addEventListener('i18n:changed',render);render();
    }
    if (root.document.readyState==='loading') root.document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})(/** @type {Window & typeof globalThis & import('../docs/workspace-project-card').ProjectCardRuntime} */(globalThis));
