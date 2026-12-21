/* Progressive enhancement for the dialogue editor; no duplicate API/save handlers. */
(function(root){
    'use strict';
    /** @param {import('../docs/editor-mobile.d.ts').MobilePorts} ports
     * @returns {import('../docs/editor-mobile.d.ts').MobileController} */
    function create({document,window,t,createLifetime,actions,searchMore,searchHasMore,historyMore,historyHasMore}){
    const life=createLifetime();
    /** @type {Array<{target:EventTarget;type:string;handler:EventListener;options?:boolean|AddEventListenerOptions}>} */
    const bindings=[];
    /** @type {Array<{observer:MutationObserver|ResizeObserver;target:Element;options?:MutationObserverInit}>} */
    const observers=[];
    let mounted=false;
    /** @template {string} K @param {EventTarget} target @param {K} type
     * @param {(event: K extends 'editor:file-selected' ? CustomEvent<{name:string;background:boolean}> : K extends 'v3:tab-changed' ? CustomEvent<{tab:string;scope:string;initial:boolean}> : K extends keyof WindowEventMap ? WindowEventMap[K] : Event)=>void} handler
     * @param {boolean|AddEventListenerOptions} [options] */
    function bind(target,type,handler,options){bindings.push({target,type,handler:/** @type {EventListener} */(handler),options});}
    /** @param {MutationObserver|ResizeObserver} observer @param {Element} target @param {MutationObserverInit} [options] */
    function observe(observer,target,options){observers.push({observer,target,options});}

    const mobile = window.matchMedia('(max-width: 1024px)');
    const page = document.body;
    /** @param {string} id */
    const byId = id => /** @type {HTMLElement} */(document.getElementById(id));
    const files = byId('editor-files');
    const tools = byId('editor-project-tools');
    if (!files || !tools) return Object.freeze({closeTransient(){},suspend(){},resume(){},dispose(){}});
    const backdrop = byId('mobile-backdrop');
    const notes = byId('sticky-notes-panel');
    const translationInput = /** @type {HTMLTextAreaElement} */(byId('tgt-ta'));
    const translationBackdrop = byId('tgt-backdrop');
    function alignTranslationScroll() {
        translationBackdrop.scrollTop = translationInput.scrollTop;
        translationBackdrop.scrollLeft = translationInput.scrollLeft;
    }
    bind(translationInput,'scroll', alignTranslationScroll, {passive: true});
    observe(new window.ResizeObserver(alignTranslationScroll),translationInput);
    const presence = byId('presence-avatars');
    const toolsHeading = /** @type {HTMLElement} */(tools.querySelector('.mobile-sheet-heading'));
    const presenceOrigin = document.createComment('Desktop presence position');
    presence.before(presenceOrigin);
    function arrangeCompactLayout() {
        if (mobile.matches) {
            if (presence.parentElement !== toolsHeading) toolsHeading.insertBefore(presence, toolsHeading.lastElementChild);
        } else {
            if (presence.previousSibling !== presenceOrigin) presenceOrigin.after(presence);
        }
    }
    /** @type {HTMLElement|null} */ let drawer = null;
    /** @type {HTMLElement|null} */ let activeOverlay = null;
    /** @type {HTMLElement|null} */ let returnFocus = null;
    let frame = 0;
    /** @type {Array<[HTMLElement,boolean]>} */ let inertNodes = [];
    /** @type {Array<[string,string|null]>|null} */ let originalDialogAttributes = null;
    /** @type {WeakMap<HTMLElement,HTMLElement>} */ const nestedReturnFocus = new WeakMap();
    const focusable = 'button:not(:disabled), a[href], input:not(:disabled):not([type=hidden]), textarea:not(:disabled), select:not(:disabled), [tabindex="0"]';
    /** @param {Element|null|undefined} el */ const visible = el => !!el && window.getComputedStyle(el).display !== 'none' && el.getClientRects().length > 0;
    const candidates = () => [.../** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.modal-overlay, #lock-note-modal, #sticky-notes-panel, #notif-dropdown, #user-dropdown, #presence-menu, #assign-dropdown'))];
    const buttons = () => [.../** @type {NodeListOf<HTMLElement>|[]} */(activeOverlay?.querySelectorAll(focusable) || [])].filter(visible);
    function translate() {
        document.querySelectorAll('[data-mobile-text]').forEach(node=>{const el=/** @type {HTMLElement} */(node);el.textContent=t('mobile.'+el.dataset.mobileText);});
        document.querySelectorAll('[data-mobile-close], #mobile-backdrop, .modal-close').forEach(el => el.setAttribute('aria-label', t('mobile.close')));
        byId('search-input').setAttribute('aria-label', t('mobile.search'));
        byId('tgt-ta').setAttribute('aria-label', t('mobile.translation'));
        byId('pipeline-select').setAttribute('aria-label', t('mobile.status'));
        for (const [selector, key] of [['#editor-project-tools .btn-theme-toggle', 'theme'], ['#chat-bell', 'chat'], ['#notif-bell', 'notifications'], ['#user-avatar-btn', 'account'], ['#overlay-quick-btn', 'overlay']]) {
            const button = document.querySelector(selector);
            if (!button) continue;
            button.classList.add('mobile-labeled-action');
            /** @type {HTMLElement} */(button).dataset.mobileLabel = t('mobile.'+key);
            button.setAttribute('aria-label', t('mobile.'+key));
        }
        const assistant=document.getElementById('ai-assistant-toggle');
        if(assistant){assistant.classList.add('mobile-labeled-action');assistant.dataset.mobileLabel=t('aiChat.settings.title');assistant.setAttribute('aria-label',t('aiChat.settings.title'));}
        if(activeOverlay&&originalDialogAttributes?.find(([name])=>name==='aria-label')?.[1]===null){
            activeOverlay.setAttribute('aria-label',overlayName(activeOverlay));
        }
    }
    /** @param {HTMLElement} overlay */
    const overlayName=overlay=>overlay.querySelector('h3, .mobile-sheet-heading strong, .chatw-title')?.textContent||t('mobile.menu');
    /** @param {HTMLElement|null} next @param {boolean} [restore] */
    function setDrawer(next, restore = true) {
        const previous = drawer;
        drawer = next;
        page.classList.toggle('mobile-files-open', next === files);
        page.classList.toggle('mobile-tools-open', next === tools);
        byId('mobile-files-toggle').setAttribute('aria-expanded', String(next === files));
        byId('mobile-tools-toggle').setAttribute('aria-expanded', String(next === tools));
        if (!next && previous && restore) returnFocus = byId(previous === files ? 'mobile-files-toggle' : 'mobile-tools-toggle');
        schedule();
    }
    bind(byId('mobile-files-toggle'),'click', () => setDrawer(drawer === files ? null : files));
    bind(byId('mobile-tools-toggle'),'click', () => setDrawer(drawer === tools ? null : tools));
    bind(tools,'click', event => {
        if (/** @type {Element} */(event.target).closest('[data-editor-action="openHistoryPanel"], [onclick*="openHistoryPanel"]')) setDrawer(null);
    });
    document.querySelectorAll('[data-mobile-close]').forEach(button => bind(button,'click', () => setDrawer(null)));
    const options = /** @type {HTMLDialogElement|null} */(document.getElementById('editor-options-dialog'));
    bind(byId('mobile-options-toggle'),'click', () => {
        if(!options || options.open)return;
        options.showModal();byId('mobile-options-toggle').setAttribute('aria-expanded','true');
    });
    if(options) {
        bind(options,'close',()=>byId('mobile-options-toggle').setAttribute('aria-expanded','false'));
        bind(options,'click',event=>{
            const target=/** @type {Element} */(event.target);
            if(target.closest('[data-editor-options-close]'))options.close();
            else if(target===options){const box=options.getBoundingClientRect();const pointer=/** @type {MouseEvent} */(event);if(pointer.clientX<box.left||pointer.clientX>box.right||pointer.clientY<box.top||pointer.clientY>box.bottom)options.close();}
        });
    }
    bind(byId('mobile-notes-toggle'),'click', () => {
        if (notes.classList.contains('maximized')) actions.closeStickyMaximize();
        actions.toggleStickyNotes();
    });
    bind(document,'editor:file-selected', event => {
        const name = event.detail.name;
        byId('mobile-current-file').textContent = name.split(/[\\/]/).pop() || '';
        byId('mobile-current-file').title = name;
        if (mobile.matches && !event.detail.background) {
            const picked = drawer === files;
            setDrawer(null);
            if (picked) revealTranslation(true);
        }
    });
    bind(document,'v3:tab-changed', event => {
        if (event.detail?.scope === 'project' && event.detail.tab !== 'editor') closeTransient();
    });
    // Chat windows are nonmodal and own their focus/keyboard lifecycle. An
    // explicit chat launch releases a mobile tools drawer before focusing chat.
    bind(document,'editor:chat-opened',()=>{if(mobile.matches){setDrawer(null,false);sync();}});
    bind(document,'editor:assistant-opened',()=>{if(mobile.matches){setDrawer(null,false);sync();}});
    bind(document,'editor:focus-changed',event=>{
        if(event instanceof window.CustomEvent && event.detail?.enabled===true)closeTransient();
    });

    function closeTransient() {
        if (!life.current()) return;
        if(options?.open)options.close();
        const focused = !!activeOverlay?.contains(document.activeElement) || !!drawer?.contains(document.activeElement);
        setDrawer(null, false);
        document.querySelector('.editor-toolbar')?.classList.remove('mobile-options-open');
        byId('mobile-options-toggle').setAttribute('aria-expanded', 'false');
        if (mobile.matches) {
            // Close through the existing owners. Full-page V3 panels and native
            // review dialogs keep their own lifecycle and retained form state.
            if (visible(byId('notif-dropdown'))) actions.toggleNotifDropdown();
            if (visible(byId('user-dropdown'))) actions.closeUserMenu();
            if (visible(byId('presence-menu'))) actions.closePresenceMenu();
            if (visible(byId('assign-dropdown'))) actions.closeAssignDropdown();
            if (visible(byId('lock-note-modal'))) actions.closeLockModal();
            if (visible(byId('chat-widget'))) actions.closeChat();
            if (notes.classList.contains('open')) {
                if (notes.classList.contains('maximized')) actions.closeStickyMaximize();
                actions.toggleStickyNotes();
            }
        }
        // A hidden Editor launcher is not a valid return target after moving
        // to Tasks. Release the exact inert/ARIA state before navigation focuses
        // the new page; waiting for an observer would reject that focus request.
        returnFocus = null;
        sync();
        if (focused && mobile.matches && !activeOverlay && !document.querySelector('dialog[open]')) {
            const selected = document.querySelector('.v3-nav [aria-current="page"]');
            const target = selected instanceof window.HTMLElement && visible(selected) && window.getComputedStyle(selected).visibility !== 'hidden' ? selected : document.querySelector('.v3-menu-toggle');
            if (target instanceof window.HTMLElement && visible(target)) target.focus({preventScroll:true});
        }
    }

    function releaseInert() {
        inertNodes.forEach(([el, prior]) => { el.inert = prior; });
        inertNodes = [];
    }
    /** @param {HTMLElement} el */
    function containOverlay(el) {
        // Inert only siblings on the path to the overlay, never one of its ancestors.
        // This works for drawers inside the header as well as nested notification menus.
        /** @type {HTMLElement|null} */ let branch = el;
        while (branch && branch !== page) {
            for (const sibling of (branch.parentElement?.children||[])) {
                if (sibling === branch || sibling === backdrop || sibling.tagName === 'SCRIPT' || sibling.tagName === 'STYLE') continue;
                const node=/** @type {HTMLElement} */(sibling);inertNodes.push([node,node.inert]);node.inert=true;
            }
            branch = branch.parentElement;
        }
    }
    function restoreDialogAttributes() {
        if (!activeOverlay || !originalDialogAttributes) return;
        for (const [name, value] of originalDialogAttributes) {
            if (value === null) activeOverlay.removeAttribute(name);
            else activeOverlay.setAttribute(name, value);
        }
        originalDialogAttributes = null;
    }
    function closeTop() {
        if (!activeOverlay) return;
        if (activeOverlay === drawer) { setDrawer(null); return; }
        if (activeOverlay === notes) {
            if (notes.classList.contains('maximized')) actions.closeStickyMaximize();
            if (notes.classList.contains('open')) actions.toggleStickyNotes();
        } else if (activeOverlay.id === 'notif-dropdown') actions.toggleNotifDropdown();
        else if (activeOverlay.id === 'user-dropdown') actions.closeUserMenu();
        else if (activeOverlay.id === 'presence-menu') actions.closePresenceMenu();
        else if (activeOverlay.id === 'assign-dropdown') actions.closeAssignDropdown();
        else if (activeOverlay.id === 'lock-note-modal') actions.closeLockModal();
        else /** @type {HTMLElement|null} */(activeOverlay.querySelector('.modal-close'))?.click();
        schedule();
    }
    bind(backdrop,'click', closeTop);
    bind(document,'keydown', event => {
        if (!mobile.matches || !activeOverlay || document.querySelector('dialog[open]')) return;
        if (event.key === 'Escape') {
            event.preventDefault(); event.stopImmediatePropagation(); closeTop();
        } else if (event.key === 'Tab') {
            const elements = buttons();
            const first = elements[0], last = elements.at(-1);
            if (!first) { event.preventDefault(); activeOverlay.focus({preventScroll: true}); return; }
            if (event.shiftKey && (document.activeElement === first || !activeOverlay.contains(document.activeElement))) {
                event.preventDefault(); last?.focus();
            } else if (!event.shiftKey && (document.activeElement === last || !activeOverlay.contains(document.activeElement))) {
                event.preventDefault(); first.focus();
            }
        }
    }, true);

    let previousMobileMode = mobile.matches;
    function sync() {
        frame = 0;
        if (!mobile.matches && drawer) setDrawer(null, false);
        let overlays = mobile.matches ? candidates().filter(el => visible(el) && (el !== notes || el.classList.contains('open'))) : [];
        // A module launched from project tools replaces that drawer. Its own close button
        // returns to the mobile menu trigger, rather than a now hidden desktop button.
        if (drawer && overlays.some(el => el.matches('.modal-overlay, #sticky-notes-panel'))) setDrawer(null, false);
        overlays.sort((a, b) => (parseInt(window.getComputedStyle(a).zIndex, 10) || 0) - (parseInt(window.getComputedStyle(b).zIndex, 10) || 0));
        const next = overlays.at(-1) || (mobile.matches ? drawer : null);
        if (next !== activeOverlay) {
            // A popup returns to its launcher even when it lives outside the parent in DOM.
            // Stable IDs also recover launchers replaced by a presence or file refresh.
            const previous = activeOverlay;
            let resumeFocus = previous && nestedReturnFocus.get(previous);
            if (resumeFocus && !resumeFocus.isConnected) resumeFocus = byId(resumeFocus.id);
            if (previous && next && (previous.contains(next) || previous.contains(document.activeElement))) nestedReturnFocus.set(next, /** @type {HTMLElement} */(document.activeElement));
            releaseInert();
            restoreDialogAttributes();
            if (!activeOverlay && next) {
                // A modal may focus its close control before this observer runs.
                // Explicit launcher IDs keep mobile return focus on the tool
                // that opened it, including tools outside the header drawer.
                const launcher = next.dataset.returnFocusId ? byId(next.dataset.returnFocusId) : null;
                returnFocus = launcher && visible(launcher) ? launcher : /** @type {HTMLElement} */(document.activeElement);
            }
            activeOverlay = next;
            if (next) {
                originalDialogAttributes = ['role', 'aria-modal', 'aria-label', 'tabindex'].map(name => [name, next.getAttribute(name)]);
                next.setAttribute('role', 'dialog');
                next.setAttribute('aria-modal', 'true');
                if (!next.getAttribute('aria-label')) next.setAttribute('aria-label',overlayName(next));
                next.setAttribute('tabindex', '-1');
                containOverlay(next);
                if (resumeFocus && next.contains(resumeFocus) && visible(resumeFocus)) resumeFocus.focus({preventScroll:true});
                else if (!next.contains(document.activeElement)) (buttons()[0] || next).focus({preventScroll: true});
            } else if (returnFocus && mobile.matches) {
                if (!returnFocus.isConnected && returnFocus.id) returnFocus = byId(returnFocus.id);
                let target = visible(returnFocus) ? returnFocus : byId('mobile-tools-toggle');
                if (target instanceof window.HTMLButtonElement && target.disabled && target.parentElement?.hasAttribute('tabindex')) {
                    target = target.parentElement;
                }
                target.focus({preventScroll: true});
                returnFocus = null;
            }
        }
        if (next && (!next.contains(document.activeElement) || !visible(document.activeElement))) {
            (buttons()[0] || next).focus({preventScroll: true});
        }
        page.classList.toggle('mobile-scroll-locked', !!next);
        // Release inert/ARIA before the desktop modal coordinator takes over.
        // A resize can otherwise focus a still-inert dialog and leave focus on body.
        if (previousMobileMode && !mobile.matches) {
            document.dispatchEvent(new Event('editor:mobile-overlays-released'));
        }
        previousMobileMode = mobile.matches;
        backdrop.hidden = !mobile.matches || !(drawer || (next === notes));
        byId('mobile-notes-toggle').setAttribute('aria-expanded', String(notes.classList.contains('open')));
        const unread = ['notif-badge', 'chat-badge', 'tasks-badge'].some(id => {
            const el = byId(id);
            return el && el.style.display !== 'none' && parseInt(el.textContent, 10) > 0
                && (id !== 'tasks-badge' || el.classList.contains('badge-unread'));
        });
        byId('mobile-unread').hidden = !unread;
        for (const [button, state] of pagingButtons) button.hidden = !state();
    }
    // Accessibility state must settle before the next input event, even when
    // rendering frames are delayed. Otherwise a newly opened form stays inert.
    function schedule(){if(!life.current()||frame)return;frame=1;const current=life.ticket();window.queueMicrotask(()=>{if(current())sync();});}
    // Only observe state-bearing surfaces, not the textarea/highlight rendering subtree.
    for (const el of [...candidates(), byId('notif-badge'), byId('chat-badge'), byId('tasks-badge')].filter(Boolean)) {
        observe(new window.MutationObserver(schedule),el, {attributes: true, attributeFilter: ['class', 'style'], childList: true});
    }
    const viewport = window.visualViewport;
    let revealFrame = 0;
    // A compact layout moves the translation below the toolbar. Wait for
    // drawer focus restoration and layout, without refocusing or opening a keyboard.
    function revealTranslation(picked = false) {
        if (!mobile.matches || (!picked && document.activeElement !== translationInput)) return;
        window.cancelAnimationFrame(revealFrame);
        const current = life.ticket();
        revealFrame = window.requestAnimationFrame(() => {
            revealFrame = 0;
            if (!current() || !mobile.matches || drawer || activeOverlay ||
                (!picked && document.activeElement !== translationInput) ||
                !visible(translationInput) || translationInput.closest('[inert]')) return;
            const box = translationInput.getBoundingClientRect();
            const top = viewport?.offsetTop || 0;
            const bottom = top + (viewport?.height || window.innerHeight);
            if (box.top < top || box.bottom > bottom) {
                translationInput.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'});
            }
        });
    }
    function resize() {
        arrangeCompactLayout();
        const height = viewport?.height || window.innerHeight;
        document.documentElement.style.setProperty('--mobile-vv-height', `${height}px`);
        document.documentElement.style.setProperty('--mobile-vv-top', `${viewport?.offsetTop || 0}px`);
        schedule();
    }
    function resizeEditor() {
        resize();
        revealTranslation();
    }
    if(viewport)bind(viewport,'resize',resizeEditor,{passive:true});
    if(viewport)bind(viewport,'scroll',resize,{passive:true});
    bind(window,'resize', resizeEditor, {passive: true});
    bind(mobile,'change', resizeEditor);
    bind(document,'i18n:changed',translate);

    // The desktop glossary uses mouseover; a tap must expose the same information.
    bind(byId('src-ta'),'click', event => {
        if (!mobile.matches && !window.matchMedia('(hover: none)').matches) return;
        const term = /** @type {HTMLElement|null} */(/** @type {Element} */(event.target).closest('.gls-hl'));
        if (!term) return;
        const tip = byId('gls-tooltip');
        tip.replaceChildren();
        const heading = document.createElement('strong');
        heading.textContent = term.dataset.term || '';
        tip.append(heading, document.createTextNode(term.dataset.translation || '—'));
        if (term.dataset.notes) {
            const text = document.createElement('div');
            text.className = 'gls-tooltip-notes'; text.textContent = term.dataset.notes; tip.append(text);
        }
        tip.style.display = 'block';
    });
    bind(document,'click', event => {
        if (!/** @type {Element} */(event.target).closest('.gls-hl, #gls-tooltip')) byId('gls-tooltip').style.display = 'none';
    });

    // Keyboard access for the same dynamic controls exposed to touch users.
    // The workspace uses the document scroller. Explicit pagination remains available
    // at every width and uses the same catalogue/activity owner as infinite scroll.
    /** @type {Array<[HTMLButtonElement,()=>boolean]>} */ const pagingButtons = [];
    /** @type {Array<[string,()=>Promise<void>,()=>boolean]>} */
    const paging=[
        ['search-panel', searchMore, searchHasMore],
        ['history-panel', historyMore, historyHasMore]
    ];
    for(const [id,load,state] of paging){
        const panel = byId(id);
        if (!panel) continue;
        const button = document.createElement('button');
        button.type = 'button'; button.className = 'btn-editor mobile-load-more'; button.hidden = true;
        button.dataset.mobileText = 'loadMore';
        bind(button,'click', async () => {
            const current=life.ticket();
            button.disabled = true;
            try { await load(); } finally { if(current()){button.disabled=false;schedule();} }
        });
        panel.append(button); pagingButtons.push([button, state]);
    }
    // Task list rows own their nested controls and keyboard navigation.
    const dynamicSelector = '.file-item, .fl-menu-btn, .tasks-pill, .tasks-cat-pill, .task-card:not(.sn-task-list-row), .group-sidebar-hd, .assign-opt[role="button"], .tm-card, .dlg-ref-link, .gls-hl, .chat-user, .search-result-item';
    /** @type {Map<HTMLElement,{role:string|null;tabindex:string|null}>} */ const enhanced=new Map();
    /** @type {Set<HTMLElement>} */ const tableWrappers=new Set();
    /** @param {HTMLElement} root */
    function enhance(root) {
        const controls = [.../** @type {NodeListOf<HTMLElement>} */(root.querySelectorAll(dynamicSelector))];
        if (root.matches(dynamicSelector)) controls.unshift(root);
        for (const el of controls) {
            if (!el.matches('button, a, input, label')) {
                if(!enhanced.has(el))enhanced.set(el,{role:el.getAttribute('role'),tabindex:el.getAttribute('tabindex')});
                el.setAttribute('role', 'button'); el.tabIndex = 0;
            }
        }
        const tables = [...root.querySelectorAll('table')];
        if (root.matches('table')) tables.unshift(root);
        for (const table of tables) {
            if (table.parentElement?.classList.contains('mobile-table-scroll')) continue;
            const wrap = document.createElement('div'); wrap.className = 'mobile-table-scroll';
            tableWrappers.add(wrap);
            wrap.tabIndex = 0; table.before(wrap); wrap.append(table);
        }
        for(const el of enhanced.keys())if(!el.isConnected)enhanced.delete(el);
        for(const wrap of tableWrappers)if(!wrap.isConnected)tableWrappers.delete(wrap);
    }
    bind(document,'keydown', event => {
        if ((event.key === 'Enter' || event.key === ' ') && /** @type {Element} */(event.target).matches(dynamicSelector)) {
            event.preventDefault(); event.stopPropagation(); /** @type {HTMLElement} */(event.target).click();
        }
    });
    let enhanceFrame = 0;
    /** @type {Set<HTMLElement>} */ const addedRoots = new Set();
    const contentObserver = new window.MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes) {
            if (node.nodeType === Node.ELEMENT_NODE) addedRoots.add(/** @type {HTMLElement} */(node));
        }
        if (!life.current())return;
        if (!enhanceFrame) {const current=life.ticket();enhanceFrame=window.requestAnimationFrame(() => {
            if(!current())return;
            enhanceFrame = 0;
            for (const root of addedRoots) if (root.isConnected) enhance(root);
            addedRoots.clear();
            schedule();
        });}
    });
    observe(contentObserver,page,{childList:true,subtree:true});
    function releaseView(){
        if(options?.open)options.close();
        window.cancelAnimationFrame(revealFrame);revealFrame=0;
        window.cancelAnimationFrame(enhanceFrame);enhanceFrame=0;frame=0;addedRoots.clear();
        releaseInert();restoreDialogAttributes();activeOverlay=null;drawer=null;
        for(const [el,prior] of enhanced){
            /** @type {Array<[string,string|null]>} */ const attributes=[['role',prior.role],['tabindex',prior.tabindex]];
            for(const [name,value] of attributes){
                if(value===null)el.removeAttribute(name);else el.setAttribute(name,value);
            }
        }
        enhanced.clear();for(const wrap of tableWrappers){wrap.replaceWith(...wrap.childNodes);}tableWrappers.clear();
        page.classList.remove('mobile-files-open','mobile-tools-open','mobile-scroll-locked');
        document.querySelector('.editor-toolbar')?.classList.remove('mobile-options-open');
        for(const id of ['mobile-files-toggle','mobile-tools-toggle','mobile-options-toggle'])byId(id).setAttribute('aria-expanded','false');
        backdrop.hidden=true;for(const [button] of pagingButtons)button.hidden=true;
        presenceOrigin.after(presence);
        if(returnFocus?.isConnected&&visible(returnFocus))returnFocus.focus({preventScroll:true});returnFocus=null;
        document.documentElement.style.removeProperty('--mobile-vv-height');
        document.documentElement.style.removeProperty('--mobile-vv-top');
        document.dispatchEvent(new Event('editor:mobile-overlays-released'));
    }
    function mount(){
        if(mounted||!life.current())return;mounted=true;
        life.own(()=>{mounted=false;releaseView();});
        for(const {target,type,handler,options} of bindings)life.listen(target,type,handler,options);
        for(const {observer,target,options} of observers){
            life.own(()=>observer.disconnect());
            if(observer instanceof window.MutationObserver)observer.observe(target,options);else observer.observe(target);
        }
        for(const [button] of pagingButtons)button.disabled=false;
        translate();enhance(page);resize();
    }
    mount();
    return Object.freeze({closeTransient,suspend(){life.suspend();},resume(){life.resume();mount();},dispose(){life.dispose();
        presenceOrigin.remove();
        for(const [button] of pagingButtons)button.remove();}});
    }
    Object.assign(root,{ScriptNekoEditorMobile:Object.freeze({create})});
})(globalThis);
