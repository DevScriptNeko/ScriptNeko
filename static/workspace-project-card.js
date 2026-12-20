/* One card projection for the administrator dashboard and member project list.
 * The theme supplies its DOM; this presenter owns no requests or mutations. */
/** @param {Window & typeof globalThis & import('../docs/workspace-project-card').ProjectCardRuntime} root
 * @param {()=>Readonly<import('../docs/workspace-project-card').ProjectCardPresenter>} factory */
(function(root, factory) {
    const api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.ScriptNekoProjectCard = api;
})(/** @type {Window & typeof globalThis & import('../docs/workspace-project-card').ProjectCardRuntime} */(globalThis), function() {
    'use strict';
    /** @type {Record<string,string>} */
    const captions = {
        translation:'v3.projects.translation', review:'v3.projects.dialogueReview', tasks:'v3.tasks.heading'
    };
    /** @param {ParentNode} parent @param {string} selector @returns {HTMLElement} */
    function required(parent,selector) {
        const element=parent.querySelector(selector);
        if (!element) throw new Error('Project card DOM missing: '+selector);
        return /** @type {HTMLElement} */(element);
    }
    /** @param {HTMLElement} card @param {import('../docs/workspace-project-card').TranslationProgress} value
     * @param {import('../docs/workspace-project-card').ProjectCardPorts} ports */
    function updateTranslation(card, value, ports) {
        const {t, language} = ports;
        const status = value.status;
        card.dataset.projectStatus = status;
        card.dataset.projectProgress = String(value.percent);
        card.classList.toggle('paused',status==='paused');
        const meta = required(card,'[data-card-status]');
        meta.textContent = t('v3.projects.state.'+status);
        meta.className = 'project-meta-info'+(status==='processing'?' active':'');
        updateMeter(required(card,'[data-project-meter="translation"]'),value,t,language);
    }
    /** @param {HTMLElement} element @param {import('../docs/workspace-project-card').ProgressMeter} meter
     * @param {import('../docs/workspace-project-card').ProjectCardPorts['t']} t @param {string} language */
    function updateMeter(element, meter, t, language) {
        /** @param {number} value */
        const number = value=>Number(value).toLocaleString([language,'en']);
        const percent = number(meter.percent)+'%';
        const count = t(required(element,'[data-count-key]').dataset.countKey||'',{done:number(meter.done),total:number(meter.total)});
        required(element,'.project-progress-fill').style.width = meter.percent+'%';
        required(element,'.project-progress-text').textContent = percent;
        required(element,'.v3-project-meter-count').textContent = count;
        const bar = required(element,'[role="progressbar"]');
        bar.setAttribute('aria-valuenow',String(meter.percent));
        bar.setAttribute('aria-valuetext',count+' ('+percent+')');
        bar.setAttribute('aria-label',t(captions[element.dataset.projectMeter||'']));
    }
    /** @param {HTMLElement} card @param {import('../docs/workspace-project-card').CardProject} project
     * @param {import('../docs/workspace-project-card').ProjectCardPorts} ports */
    function fill(card, project, ports) {
        const {document,t,language,providerName} = ports;
        const url = '/editor/'+encodeURIComponent(project.folder)+'/?project_id='+encodeURIComponent(project.id);
        card.id = 'project-'+project.folder;
        card.dataset.projectId = project.id;
        card.dataset.projectName = project.name;
        card.dataset.folder = project.folder;
        card.dataset.projectOpenTasks = String(Math.max(0,project.progress.tasks.total-project.progress.tasks.done));
        required(card,'[data-card-name]').textContent = project.name;
        required(card,'[data-card-folder]').textContent = project.folder;
        required(card,'[data-card-provider]').textContent = providerName || project.engine;
        required(card,'[data-card-provider]').hidden = !project.engine;
        // The default theme has one native link for the entire bar. Older themes
        // can keep their separate title, cover and action links.
        for (const anchor of card.querySelectorAll('a[data-card-entry],a[data-card-name],a[data-card-cover],a[data-project-action="editor"]')) anchor.setAttribute('href',url);
        /** @type {NodeListOf<HTMLElement>} */
        const labels=card.querySelectorAll('[data-i18n]');
        /** @type {NodeListOf<HTMLElement>} */
        const titles=card.querySelectorAll('[data-i18n-title]');
        /** @type {NodeListOf<HTMLElement>} */
        const accessibleLabels=card.querySelectorAll('[data-i18n-aria-label]');
        for (const element of labels) element.textContent = t(element.dataset.i18n||'');
        for (const element of titles) element.title = t(element.dataset.i18nTitle||'');
        for (const element of accessibleLabels) element.setAttribute('aria-label',t(element.dataset.i18nAriaLabel||''));
        for (const anchor of card.querySelectorAll('a[data-card-entry],a[data-card-cover]')) anchor.setAttribute('aria-label',project.name+' · '+t('v3.projects.openProject'));
        const cover = required(card,'[data-card-cover]'), fallback = required(cover,'[data-card-cover-fallback]');
        let image = cover.querySelector('img');
        if (project.cover) {
            if (!image) {image=document.createElement('img');image.alt='';image.loading='lazy';image.decoding='async';cover.prepend(image);}
            const source='/api/v1/projects/'+encodeURIComponent(project.id)+'/cover/thumbnail?revision='+encodeURIComponent(project.cover.revision);
            if (image.getAttribute('src')!==source) image.setAttribute('src',source);
        } else image?.remove();
        fallback.toggleAttribute('hidden',!!project.cover);
        for (const kind of /** @type {const} */(['review','tasks'])) updateMeter(required(card,'[data-project-meter="'+kind+'"]'),project.progress[kind],t,language);
        updateTranslation(card,project.progress.translation,ports);
        return card;
    }
    /** @param {import('../docs/workspace-project-card').CardProject} project
     * @param {import('../docs/workspace-project-card').ProjectCardPorts} ports */
    function create(project, ports) {
        const template = /** @type {HTMLTemplateElement|null} */(ports.document.getElementById('v3-project-card-template'));
        if (!template?.content?.firstElementChild) throw new Error('Project card template missing');
        return fill(/** @type {HTMLElement} */(ports.document.importNode(template.content.firstElementChild,true)),project,ports);
    }
    return Object.freeze({create,fill});
});
