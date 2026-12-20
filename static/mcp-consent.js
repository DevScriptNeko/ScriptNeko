/* Browser consent selection: paged account ACL, explicit selection, text only. */
(() => {
    'use strict';
    const form = document.getElementById('mcp-consent-form');
    if (!form) return;
    const writeConsent = form.querySelector('input[name=allow_write]');
    if (writeConsent) {
        writeConsent.checked = false;
        // Browsers may restore form state after back/forward navigation.
        window.addEventListener('pageshow', event => { if (event.persisted) writeConsent.checked = false; });
    }
    const list = document.getElementById('mcp-projects');
    const search = document.getElementById('mcp-project-search');
    const previous = document.getElementById('mcp-project-prev');
    const next = document.getElementById('mcp-project-next');
    const page = document.getElementById('mcp-project-page');
    const selected = new Set();
    const allow = document.getElementById('mcp-consent-allow');
    const pages = document.getElementById('mcp-consent-pages');
    let offset = 0, total = Number(list.dataset.total || 0), generation = 0, timer;
    function updatePage() {
        allow.disabled = !selected.size;
        allow.hidden = !total && !selected.size;
        pages.hidden = total <= 50;
        previous.disabled = offset === 0;
        next.disabled = offset + 50 >= total;
        page.textContent = `${total ? offset + 1 : 0}–${Math.min(offset + 50, total)} / ${total}`;
    }
    function bindChecks() {
        list.querySelectorAll('input[type=checkbox]').forEach(input => {
            input.removeAttribute('name');
            input.checked = selected.has(input.value);
            input.addEventListener('change', () => {
                if (input.checked && selected.size >= 100) { input.checked = false; return; }
                if (input.checked) selected.add(input.value); else selected.delete(input.value);
                allow.disabled = !selected.size;
            });
        });
    }
    async function load(newOffset) {
        const current = ++generation;
        const params = new URLSearchParams({request_id: form.elements.request_id.value, offset: String(newOffset), q: search.value});
        previous.disabled = next.disabled = true;
        try {
            const response = await fetch(`/oauth/consent/projects?${params}`, {credentials: 'same-origin', cache: 'no-store', redirect: 'error'});
            if (!response.ok) throw new Error('Consent selection unavailable');
            const data = await response.json();
            if (current !== generation) return;
            const fragment = document.createDocumentFragment();
            for (const project of data.items) {
                const label = document.createElement('label');
                const checkbox = document.createElement('input');
                checkbox.type = 'checkbox'; checkbox.value = project.id;
                const name = document.createElement('span'); name.textContent = project.name;
                label.append(checkbox, name); fragment.append(label);
            }
            if (!data.items.length) {
                const empty = document.createElement('p');
                empty.textContent = window.t('projects.noMatches');
                fragment.append(empty);
            }
            list.replaceChildren(fragment);
            offset = data.offset; total = data.total;
            bindChecks(); updatePage();
        } catch (_) {
            if (current !== generation) return;
            updatePage();
            pages.hidden = false;
            page.textContent = window.t ? window.t('mcp.consent.error') : 'Selection unavailable; restart authorization.';
        }
    }
    previous.addEventListener('click', () => load(Math.max(0, offset - 50)));
    next.addEventListener('click', () => load(offset + 50));
    search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => load(0), 250); });
    form.addEventListener('submit', () => {
        const fields = document.getElementById('mcp-selected-projects');
        fields.replaceChildren();
        for (const id of selected) {
            const input = document.createElement('input');
            input.type = 'hidden'; input.name = 'project_ids'; input.value = id; fields.append(input);
        }
    });
    bindChecks(); updatePage();
})();
