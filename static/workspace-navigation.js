/* One workspace presenter. Editing state and mutations stay in their existing owners. */
/** @param {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} root */
(function (root) {
    'use strict';
    /** This state accepts only project-bound effective receipts, never a raw checkbox.
     * @param {string} projectId @param {boolean} initial @param {boolean} linkOnly */
    function createGraphicsAuthority(projectId,initial,linkOnly) {
        let available=initial===true && !linkOnly, stale=false;
        return Object.freeze({available:()=>available && !stale && !linkOnly,
            /** @param {unknown} value */
            apply(value) {
                if(stale || !value || typeof value!=='object' || Array.isArray(value))return false;
                const detail=/** @type {Record<string,unknown>} */(value);
                if(!/^[a-f0-9]{32}$/.test(projectId) || detail.project_id!==projectId || typeof detail.enabled!=='boolean' || typeof detail.revision!=='string' || !/^[a-f0-9]{64}$/.test(detail.revision))return false;
                available=detail.enabled && !linkOnly;return true;
            },
            /** @param {unknown} identity */
            invalidate(identity) {if(identity!==projectId)return false;stale=true;available=false;return true;}
        });
    }
    /** @type {WeakMap<Document,{presenter:Readonly<import('../docs/workspace').WorkspacePresenter>,bind:(ports:import('../docs/workspace').WorkspacePorts)=>void}>} */
    const instances = new WeakMap();
    /** @param {import('../docs/workspace').WorkspacePorts} [ports] */
    function init(ports = {}) {
        const document = root.document, body = document.body;
        const existing = instances.get(document);
        if(existing){existing.bind(ports);return existing.presenter;}
        const scope = body.dataset.v3Scope;
        if (!scope) return null;
        const project = scope === 'project';
        /** @type {import('../docs/workspace').WorkspaceTab[]} */
        const allNames = project ? ['editor','translator','tasks','characters','glossary','statistics','graphics','movies','settings'] : ['projects','settings'];
        const bootstrap = document.getElementById('scriptneko-editor-bootstrap');
        /** @type {import('../docs/editor-runtime').EditorWorkspaceAccess|null} */
        const access = bootstrap ? JSON.parse(bootstrap.textContent || '{}') : null;
        const linkOnly = project && access?.guestLinkOnly === true;
        const graphicsAuthority=createGraphicsAuthority(document.getElementById('v3-sidebar')?.dataset.projectId||'',access?.GRAPHICS_ENABLED===true && (access?.MODULE_ACCESS===undefined || access.MODULE_ACCESS.graphics===true),linkOnly);
        /** @type {Partial<Record<import('../docs/workspace').WorkspaceTab,import('../docs/module-access-settings').ModuleCode>>} */
        const tabModules={editor:'dialogues',translator:'translation',tasks:'tasks',characters:'characters',glossary:'glossary',statistics:'statistics',graphics:'graphics',movies:'movies'};
        /** @param {import('../docs/workspace').WorkspaceTab} tab */
        const allowed=tab=>tab==='graphics'?graphicsAuthority.available():!tabModules[tab] || access?.MODULE_ACCESS===undefined || access.MODULE_ACCESS[/** @type {import('../docs/module-access-settings').ModuleCode} */(tabModules[tab])]===true;
        /** @type {() => import('../docs/workspace').WorkspaceTab[]} */
        const names = () => (linkOnly ? /** @type {import('../docs/workspace').WorkspaceTab[]} */(['editor','glossary']) : allNames).filter(allowed);
        /** @type {import('../docs/workspace').WorkspaceTab|''} */ let selected = '';
        let globalSettings = ports.globalSettings;
        let ready = !project || !!root.ScriptNekoEditor;
        const actions = () => root.ScriptNekoEditor?.actions;
        /** @type {Partial<Record<string,['openTasks'|'openGlossary'|'openStatsModal'|'openSettingsModal','closeTasks'|'closeGlossary'|'closeStatsModal'|'closeSettingsModal']>>} */
        const owners = {
            tasks: ['openTasks','closeTasks'], glossary: ['openGlossary','closeGlossary'],
            statistics: ['openStatsModal','closeStatsModal'], settings: ['openSettingsModal','closeSettingsModal']
        };
        /** @param {string} tab */
        const panelFor = tab => document.querySelector('[data-v3-panel="'+tab+'"]');
        const sidebar = document.getElementById('v3-sidebar');
        const projectId = project ? sidebar?.dataset.projectId : undefined;
        // A floating tool can prepend its own main element before the workspace.
        const workspaceMain = document.querySelector('main.v3-main');
        const main = workspaceMain instanceof root.HTMLElement ? workspaceMain : document.querySelector('main');
        const mobile = root.matchMedia('(max-width:900px)');
        const collapseButton = document.getElementById('v3-sidebar-collapse');
        const sidebarState = root.ScriptNekoWorkspaceSidebar;
        function renderCollapse() {
            const collapsed = sidebarState.collapsed();
            if (!collapseButton) return;
            collapseButton.setAttribute('aria-expanded', String(!collapsed));
            const key = collapsed ? 'shell.expandNavigation' : 'shell.collapseNavigation';
            root.ScriptNekoWorkspaceI18n.label(collapseButton, key, 'aria-label');
            root.ScriptNekoWorkspaceI18n.label(collapseButton, key, 'title');
        }
        /** @param {boolean} enabled */
        function collapse(enabled) {
            sidebarState.write(enabled); renderCollapse();
        }
        /** @type {HTMLElement|null} */ let drawerTrigger = null;
        let previousInert = false;
        /** @param {string|null|undefined} tab @returns {tab is import('../docs/workspace').WorkspaceTab} */
        const validTab = tab => !!tab && names().some(name=>name===tab) && !!panelFor(tab);
        const fallbackTab=()=>names().find(name=>validTab(name));
        const currentFromURL = () => {
            const params = new URLSearchParams(root.location.hash.slice(1));
            const proposed = params.get('tab') || root.location.hash.slice(1).split('&')[0];
            if (linkOnly && ((proposed && !validTab(proposed)) || params.has('task') || new URLSearchParams(root.location.search).has('task'))) {
                const fallback = validTab(proposed) ? proposed : fallbackTab();
                if(fallback)root.history.replaceState(root.history.state, '', selectionURL(fallback, true));
                return fallback;
            }
            if (project && !linkOnly && new URLSearchParams(root.location.search).has('task') && !proposed && validTab('tasks')) return 'tasks';
            if(validTab(proposed))return proposed;
            const fallback=fallbackTab();
            if(project && fallback && (proposed || new URLSearchParams(root.location.search).has('task')))root.history.replaceState(root.history.state,'',selectionURL(fallback,true));
            return fallback;
        };
        /** @param {import('../docs/workspace').WorkspaceTab} tab */
        function selectionURL(tab, taskList = false) {
            const url = new URL(root.location.href);
            const params = new URLSearchParams(url.hash.slice(1).includes('=') ? url.hash.slice(1) : '');
            params.set('tab', tab);
            if (tab !== 'tasks' || taskList) params.delete('task');
            if (tab !== 'graphics' || taskList) {params.delete('graphic');params.delete('version');}
            if (taskList) url.searchParams.delete('task');
            if (projectId) url.searchParams.set('project_id', projectId);
            url.hash = params.toString();
            return url;
        }
        function refreshProjectLinks() {
            if (!project) return;
            sidebar?.querySelectorAll('a[data-v3-tab]').forEach(link => {
                if (link instanceof root.HTMLAnchorElement && validTab(link.dataset.v3Tab)) link.href = selectionURL(link.dataset.v3Tab, true).href;
            });
        }
        /** @param {boolean} open @param {boolean} [restoreFocus] @param {HTMLElement|null} [trigger] */
        function drawer(open, restoreFocus = false, trigger = null) {
            open = open && mobile.matches;
            const wasOpen = body.classList.contains('v3-navigation-open');
            if (open && !wasOpen) {
                drawerTrigger = trigger || (document.activeElement instanceof root.HTMLElement ? document.activeElement : null);
                previousInert = main?.inert || false;
            }
            body.classList.toggle('v3-navigation-open', open);
            // Only release the inert state acquired by this drawer. Other dialogs
            // may own an independent inert state when the drawer is closed.
            if (main && (open || wasOpen)) main.inert = open || previousInert || !!document.getElementById('module-access-reload-notice');
            document.querySelectorAll('.v3-menu-toggle').forEach(button => button.setAttribute('aria-expanded', String(open)));
            const backdrop = document.querySelector('.v3-nav-backdrop');
            if (backdrop instanceof root.HTMLElement) backdrop.hidden = !open;
            if (open) {
                const close = document.querySelector('.v3-nav-close');
                if (close instanceof root.HTMLElement) close.focus();
            }
            if (!open && wasOpen && restoreFocus && drawerTrigger?.isConnected) drawerTrigger.focus();
        }
        /** @param {import('../docs/workspace').WorkspaceTab} tab */
        function focusPanel(tab) {
            const panel = panelFor(tab);
            if (!(panel instanceof root.HTMLElement)) return;
            const heading = [...panel.querySelectorAll('h2,h3,h1')].find(node =>
                node instanceof root.HTMLElement && node.getClientRects().length > 0 && root.getComputedStyle(node).visibility !== 'hidden');
            const target = heading instanceof root.HTMLElement ? heading : panel;
            target.tabIndex = -1;
            target.focus({preventScroll:true});
        }
        /** @param {string|undefined} requested @param {import('../docs/workspace').WorkspaceSelection} [options] */
        function select(requested, {history = true, focus = false, resetView = false} = {}) {
            const tab = validTab(requested) ? requested : fallbackTab();
            if(!tab){for(const name of allNames){const panel=panelFor(name);if(panel instanceof root.HTMLElement)panel.hidden=true;}return;}
            const previous = selected;
            if (previous === tab) {
                if (resetView && project && tab === 'tasks' && ready) {
                    const destination = selectionURL(tab, true);
                    // Keep the detail URL in history so Back can reopen it.
                    if (history && destination.href !== root.location.href) root.history.pushState(null, '', destination);
                    actions()?.closeTaskDetail();
                }
                // The selected link also lives in the mobile drawer. Closing it
                // must never leave keyboard focus in the now hidden sidebar.
                drawer(false, !focus && !!sidebar?.contains(document.activeElement));
                refreshProjectLinks();
                if (focus) focusPanel(tab);
                return;
            }
            selected = tab;
            body.dataset.v3Tab = tab;
            document.documentElement.dataset.v3Tab = tab;
            if (history) {
                root.history.pushState(null, '', selectionURL(tab, resetView));
            }
            const previousOwner = owners[previous];
            if (ready && project && previousOwner) actions()?.[previousOwner[1]]();
            if (!project && previous === 'settings') globalSettings?.closeSettings();
            for (const name of allNames) {
                const panel = panelFor(name);
                if (!(panel instanceof root.HTMLElement)) continue;
                panel.hidden = name !== tab;
                if (name !== tab && panel.classList.contains('v3-docked')) panel.style.display = 'none';
            }
            document.querySelectorAll('a[data-v3-tab],button[data-v3-tab]').forEach(button => {
                if (!(button instanceof root.HTMLElement)) return;
                const active = button.dataset.v3Tab === tab;
                button.classList.toggle('active', active);
                if (active) button.setAttribute('aria-current','page'); else button.removeAttribute('aria-current');
            });
            const nextOwner = owners[tab];
            // A menu activation means the task list. Programmatic activation
            // keeps a form intention or a destination encoded in the URL.
            if (resetView && ready && project && tab === 'tasks') actions()?.closeTaskDetail();
            if (ready && project && nextOwner) actions()?.[nextOwner[0]]();
            if (!project && tab === 'settings') globalSettings?.openSettings();
            const selectedPanel = panelFor(tab);
            if (selectedPanel instanceof root.HTMLElement && selectedPanel.classList.contains('v3-docked')) selectedPanel.style.display = 'block';
            document.dispatchEvent(new CustomEvent('v3:tab-changed',{detail:{tab,previous,scope,initial:!previous}}));
            refreshProjectLinks();
            drawer(false, !focus && !!sidebar?.contains(document.activeElement));
            if (focus) focusPanel(tab);
        }
        document.addEventListener('click', event => {
            const trigger = event.target instanceof root.Element ? event.target.closest('a[data-v3-tab],button[data-v3-tab]') : null;
            if (trigger instanceof root.HTMLElement && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && event.button === 0) {
                event.preventDefault(); select(trigger.dataset.v3Tab, {focus:true, resetView:true});
            }
            const menuTrigger = event.target instanceof root.Element ? event.target.closest('.v3-menu-toggle') : null;
            if (menuTrigger instanceof root.HTMLElement) drawer(!body.classList.contains('v3-navigation-open'), false, menuTrigger);
            if (event.target instanceof root.Element && event.target.closest('.v3-nav-close,.v3-nav-backdrop')) drawer(false,true);
            if (!mobile.matches && event.target instanceof root.Element && event.target.closest('#v3-sidebar-collapse')) collapse(!sidebarState.collapsed());
        });
        // Native new-tab/copy-link gestures use the latest selectors as well;
        // owners may replace the current URL without dispatching hashchange.
        sidebar?.addEventListener('pointerdown', refreshProjectLinks);
        sidebar?.addEventListener('contextmenu', refreshProjectLinks);
        sidebar?.addEventListener('focusin', refreshProjectLinks);
        document.addEventListener('keydown', event => {
            if (!body.classList.contains('v3-navigation-open')) return;
            // A native dialog owns the top layer and its keyboard until closed.
            if (document.querySelector('dialog[open]')) return;
            if (event.key === 'Escape') {event.preventDefault(); drawer(false,true);}
            if (event.key === 'Tab' && sidebar) {
                const controls = [...sidebar.querySelectorAll('a[href],button:not(:disabled),input,select,textarea,[tabindex]')]
                    .filter(/** @returns {node is HTMLElement} */ node => node instanceof root.HTMLElement && node.tabIndex >= 0 && node.getAttribute('aria-disabled') !== 'true' && node.getClientRects().length > 0);
                const first = controls[0], last = controls.at(-1);
                if (!first || !last) return;
                if (event.shiftKey && (document.activeElement === first || !sidebar.contains(document.activeElement))) {event.preventDefault();last.focus();}
                else if (!event.shiftKey && (document.activeElement === last || !sidebar.contains(document.activeElement))) {event.preventDefault();first.focus();}
            }
        });
        mobile.addEventListener('change',()=>{if (!mobile.matches) drawer(false,true);});
        document.addEventListener('i18n:changed', renderCollapse);
        root.addEventListener('pageshow', event => {
            if (!event.persisted) return;
            // Back may restore an older document while another page of this
            // account has changed the preference. Never overwrite that choice.
            sidebarState.read(); renderCollapse();
        });
        document.addEventListener('editor:focus-changed', event => {
            if (event instanceof root.CustomEvent && event.detail?.enabled === true) drawer(false, false);
        });
        root.addEventListener('popstate', () => select(currentFromURL(), {history:false}));
        root.addEventListener('hashchange', () => select(currentFromURL(), {history:false}));
        document.addEventListener('v3:show-tab', event => {
            if (!(event instanceof root.CustomEvent) || !event.detail || typeof event.detail !== 'object') return;
            select(typeof event.detail.tab === 'string' ? event.detail.tab : undefined,{history:event.detail.history !== false});
        });
        document.addEventListener('project:graphics-enabled-changed', event => {
            if(!(event instanceof root.CustomEvent)||!graphicsAuthority.apply(event.detail))return;
            const link=sidebar?.querySelector('[data-v3-tab="graphics"]');
            if(link instanceof root.HTMLElement)link.hidden=!graphicsAuthority.available();
            if(!graphicsAuthority.available()&&selected==='graphics')select('editor');
            refreshProjectLinks();
        });
        document.addEventListener('module-access:stale',event=>{if(!(event instanceof root.CustomEvent)||!graphicsAuthority.invalidate(event.detail?.project_id))return;const link=sidebar?.querySelector('[data-v3-tab="graphics"]');if(link instanceof root.HTMLElement)link.hidden=true;});
        document.addEventListener('editor:ready', () => {
            ready = true;
            const tab = currentFromURL(); selected = ''; select(tab,{history:false});
        }, {once:true});
        /** @param {import('../docs/workspace').WorkspacePorts} incoming */
        function bind(incoming) {
            if (!incoming.globalSettings || incoming.globalSettings === globalSettings) return;
            if (globalSettings) throw new Error('Workspace already has a global settings owner');
            globalSettings = incoming.globalSettings;
            if (!project && selected === 'settings') globalSettings.openSettings();
        }
        const workspace=Object.freeze({select,current:()=>selected,collapse,collapsed:sidebarState.collapsed});
        instances.set(document,{presenter:workspace,bind});
        document.querySelectorAll('[data-v3-tab]').forEach(button=>{if(button instanceof root.HTMLElement && project && allNames.some(name=>name===button.dataset.v3Tab) && !names().some(name=>name===button.dataset.v3Tab))button.hidden=true;});
        renderCollapse();
        select(currentFromURL(),{history:false});
        return workspace;
    }
    if(typeof module!=='undefined'){module.exports={createGraphicsAuthority};return;}
    Object.assign(root,{ScriptNekoWorkspace:Object.freeze({init})});
    const start = () => {
        const languageReady=root.I18N?.ready;
        if(languageReady)void languageReady.then(()=>init());
        else init();
    };
    if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', start, {once:true}); else start();
})(/** @type {Window & typeof globalThis & import('../docs/workspace').WorkspaceRuntime} */(globalThis));
