/* Dashboard presentation derives counts/filtering from the canonical live projection. */
/** @param {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} root */
(function(root) {
    'use strict';
    function init() {
        const document = root.document;
        if (document.body.dataset.v3Scope !== 'global') return;
        const target = document.getElementById('projects-container');
        if (!target) return;
        const container = target;
        let filter = 'all';
        const search = document.querySelector('input#project-search');
        const sort = document.querySelector('select#v3-project-sort');
        let previousSort = 'name';
        /** @param {string} next */
        function changeFilter(next) {
            if (sort instanceof root.HTMLSelectElement) {
                if (next === 'recent' && filter !== 'recent') {previousSort=sort.value;sort.value='recent';}
                else if (filter === 'recent' && next !== 'recent' && sort.value === 'recent') sort.value=previousSort;
            }
            filter=next;apply();
        }
        function apply() {
            const cards = [...container.querySelectorAll('.project-section')].filter(/** @returns {card is HTMLElement} */ card=>card instanceof root.HTMLElement);
            const query = (search instanceof root.HTMLInputElement ? search.value : '').trim().toLocaleLowerCase();
            const mode = sort instanceof root.HTMLSelectElement ? sort.value : 'name';
            const history = root.ScriptNekoProjectHistory.read();
            const recent = new Set(cards.filter(card=>card.dataset.projectId && history[card.dataset.projectId] && !card.classList.contains('draft-section'))
                .sort((a,b)=>history[b.dataset.projectId||'']-history[a.dataset.projectId||'']).slice(0,10).map(card=>card.dataset.projectId));
            /** @param {HTMLElement} card @param {string} kind */
            const qualifies = (card,kind) => kind === 'all' || kind === 'recent' && recent.has(card.dataset.projectId) ||
                kind === 'tasks' && Number(card.dataset.projectOpenTasks) > 0 || kind === 'drafts' && card.classList.contains('draft-section');
            for (const card of cards) {
                const haystack = [card.dataset.projectName, card.dataset.folder].filter(Boolean).join(' ') || card.textContent || '';
                const matches = (!query || haystack.toLocaleLowerCase().includes(query)) &&
                    qualifies(card,filter);
                card.hidden = !matches;
                card.style.display = matches ? '' : 'none';
            }
            const sorted = cards.sort((a,b) => mode === 'recent' ? (history[b.dataset.projectId||'']||0)-(history[a.dataset.projectId||'']||0) || (a.dataset.projectName||'').localeCompare(b.dataset.projectName||'') :
                mode === 'progress' ? Number(b.dataset.projectProgress||0)-Number(a.dataset.projectProgress||0) || (a.dataset.projectName||'').localeCompare(b.dataset.projectName||'') :
                mode === 'status' ? (a.dataset.projectStatus||'').localeCompare(b.dataset.projectStatus||'') || (a.dataset.projectName||'').localeCompare(b.dataset.projectName||'') :
                (a.dataset.projectName||'').localeCompare(b.dataset.projectName||'', root.I18N?.getLang?.() || 'pl', {numeric:true}));
            sorted.forEach(card => container.append(card));
            /** @type {Record<string,number>} */
            const counts = Object.fromEntries(['all','recent','tasks','drafts'].map(kind=>[kind,cards.filter(card=>qualifies(card,kind)).length]));
            for (const item of document.querySelectorAll('[data-project-count]')) {
                if (!(item instanceof root.HTMLElement)) continue;
                const visible = cards.filter(card=>!card.hidden).length;
                item.textContent = item.dataset.projectCount === 'all' && visible !== counts.all
                    ? visible + ' / ' + counts.all : String(counts[item.dataset.projectCount || ''] || 0);
            }
            for (const item of document.querySelectorAll('[data-project-filter-count]')) {
                if (item instanceof root.HTMLElement) item.textContent=String(counts[item.dataset.projectFilterCount || '']||0);
            }
            let status=document.getElementById('projects-search-status');
            if (!status) {status=document.createElement('p');status.id='projects-search-status';status.setAttribute('role','status');container.before(status);}
            const noMatches=cards.length>0 && cards.every(card=>card.hidden);
            status.hidden=!noMatches;
            status.textContent=noMatches?root.I18N.t(query?'projects.noMatches':filter==='recent'?'v3.projects.noRecent':filter==='tasks'?'v3.projects.noOpenTasks':'v3.projects.noDrafts'):'';
            document.querySelectorAll('[data-project-filter]').forEach(button => {
                if (!(button instanceof root.HTMLElement)) return;
                button.classList.toggle('active',button.dataset.projectFilter===filter);
                button.setAttribute('aria-pressed',String(button.dataset.projectFilter===filter));
            });
            document.querySelectorAll('select[data-project-status-select]').forEach(select => {
                if (select instanceof root.HTMLSelectElement) select.value=filter;
            });
        }
        document.querySelectorAll('[data-project-filter]').forEach(button=>button.addEventListener('click',()=>{if(button instanceof root.HTMLElement)changeFilter(button.dataset.projectFilter || 'all');}));
        document.querySelectorAll('select[data-project-status-select]').forEach(select=>select.addEventListener('change',()=>{
            if (select instanceof root.HTMLSelectElement) changeFilter(select.value);
        }));
        document.querySelectorAll('[data-project-layout]').forEach(button=>button.addEventListener('click',()=>{
            if (button instanceof root.HTMLElement) container.dataset.layout=button.dataset.projectLayout;
            document.querySelectorAll('[data-project-layout]').forEach(control=>control.setAttribute('aria-pressed',String(control instanceof root.HTMLElement && control.dataset.projectLayout===container.dataset.layout)));
        }));
        search?.addEventListener('input',apply);sort?.addEventListener('change',apply);
        document.addEventListener('projects:rendered',apply);
        document.addEventListener('i18n:changed',apply);
        root.addEventListener('storage',apply);
        root.addEventListener('pageshow',apply);
        apply();
    }
    if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})(/** @type {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} */(globalThis));
