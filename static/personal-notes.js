/* Browser-local notes. The host supplies identity, translations and navigation. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-personal-notes.d.ts').PersonalNotesPorts} ports
     * @returns {import('../docs/editor-personal-notes.d.ts').PersonalNotesController} */
    function create(ports) {
        const {document,window,t,navigate,account,key} = ports, lifetime = ports.createLifetime();
        /** @param {string} id */
        function element(id) {const node = document.getElementById(id); if (!node) throw new Error('Missing note control: '+id); return node;}
        const candidatePanel=document.getElementById('sticky-notes-panel'), textarea=document.getElementById('sticky-ta');
        if (!candidatePanel || !(textarea instanceof window.HTMLTextAreaElement)) return Object.freeze({toggle(){}, maximize(){}, restore(){}, suspend(){lifetime.suspend();}, resume(){lifetime.resume();}, dispose(){lifetime.dispose();}});
        const panel=candidatePanel, ta=textarea, footer=element('sticky-ft'), links=element('sticky-links');
        const backdrop=element('sticky-backdrop'), maxButton=element('sticky-maximize-btn');
        const count=element('sticky-count');
        const clear=element('sticky-clear'), done=element('sticky-done');
        let conflict=false, error=false, mounted=false, saving=0;
        /** @type {Storage|null} */ let storage=null;
        /** @type {Storage|null} */ let journal=null;
        /** @type {(() => void)|null} */ let focusTimer=null;
        /** @type {HTMLElement|null} */ let opener=null;
        /** @type {Set<Promise<void>>} */ const pending=new Set();
        /** @type {Array<() => void>} */ const footerListeners=[];
        /** @type {Array<() => void>} */ const linkListeners=[];
        /** @param {Array<() => void>} releases */ const releaseAll=releases=>{for(const release of releases.splice(0))release();};
        try {storage=account ? window.localStorage : window.sessionStorage;journal=window.sessionStorage;} catch {}
        const store=ports.createStore(storage,journal);
        try {ta.value=store.load();} catch {ta.value=store.text();}
        const legacy=account && ports.isAdmin ? ports.historical([storage,journal]) : {items:[],failures:[]};
        function problem(){conflict=store.problem()==='changed';error=!!store.problem() && !conflict;}
        problem();
        try {if(storage?.getItem(key+':open')==='1')panel.classList.add('open');} catch {}
        footer.setAttribute('role','status');
        /** @param {string} label @param {() => void} action */
        function button(label,action){const el=document.createElement('button');el.type='button';el.className='btn-editor';el.dataset.i18n=label;el.textContent=t(label);const current=lifetime.ticket();footerListeners.push(lifetime.listen(el,'click',()=>{if(current())action();}));return el;}
        function status(){
            if(!lifetime.current())return;
            const state=conflict?'conflict':error?'error':saving?'saving':store.dirty()?'pending':account?'saved':'session';
            footer.dataset.state=state;
            count.textContent=Array.from(ta.value).length+' '+t('notes.characters');
            clear.toggleAttribute('disabled',!ta.value);
            releaseAll(footerListeners);
            const focused=document.activeElement, restoreFocus=footer.contains(focused);
            const action=focused instanceof window.HTMLElement ? focused.dataset.i18n : null;
            footer.replaceChildren();
            const message=conflict?'notes.conflict':store.problem()==='unavailable'?'notes.unavailable':error?'notes.failed':saving?'notes.saving':store.dirty()?'notes.pending':null;
            if(message) {
                const text=document.createElement('span');
                text.dataset.i18n=message;text.textContent=t(message);footer.append(text);
            }
            if(error)footer.append(button('editor.groupRetry',()=>save()));
            if(conflict) {
                footer.append(button('notes.overwrite',async()=>{const current=lifetime.ticket(),text=ta.value;if(await ports.confirm(t('notes.overwriteConfirm')) && current() && ta.value===text && conflict)void save(true);}));
                footer.append(button('notes.load',async()=>{
                    const current=lifetime.ticket(),text=ta.value;
                    if(!await ports.confirm(t('notes.loadConfirm'))||!current()||ta.value!==text||!conflict)return;
                    try {ta.value=store.discard();renderLinks();}catch{}
                    problem();status();
                }));
            }
            if((legacy.items.length || legacy.failures.length) && !ta.value && ports.isAdmin)footer.append(button('notes.import',()=>{
                const previous=ta.value;
                const current=lifetime.ticket();
                /** @type {Record<string,string>} */
                const labels={'draftRecovery.title':'notes.import','draftRecovery.explanation':'notes.importConfirm',
                    'draftRecovery.copy':'notes.copy','draftRecovery.changed':'notes.recoveryChanged'};
                ports.openRecovery(legacy,label=>t(labels[label] || label),text=>{
                    if(!current() || ta.value!==previous || ta.value || store.problem())return false;
                    ta.value=text;capture();renderLinks();void save();return true;
                });
            }));
            footer.hidden=!footer.childElementCount;
            if(restoreFocus && panel.classList.contains('open')) {
                const replacement=Array.from(footer.querySelectorAll('button')).find(el=>el.dataset.i18n===action);
                (replacement || ta).focus({preventScroll:true});
            }
        }
        function capture(){try {store.stage(ta.value);}catch{}problem();}
        /** @param {boolean} [force] */
        async function save(force=false){
            if(!store.dirty() && !error && !force)return;
            if(!store.dirty())capture();
            const current=lifetime.ticket();++saving;status();
            const write=store.save(force).catch(()=>{});pending.add(write);
            try {await write;}finally{pending.delete(write);--saving;problem();if(current())status();}
        }
        function renderLinks(){
            if(!lifetime.current())return;
            releaseAll(linkListeners);const current=lifetime.ticket();
            links.replaceChildren();
            // Numeric IDs, including decimal game keys; no number coercion or HTML interpolation.
            const refs=[...new Set([...ta.value.matchAll(/#(\d+(?:\.\d+)*)(?!\w|\.\w)/g)].map(m=>m[1]))];
            for(const ref of refs){const el=document.createElement('button');el.type='button';el.className='dlg-ref-link';el.textContent='#'+ref;linkListeners.push(lifetime.listen(el,'click',()=>{if(current() && navigate(ref))collapse();}));links.append(el);}
        }
        function updateExpanded(){
            const open=panel.classList.contains('open');
            document.getElementById('sticky-tab')?.setAttribute('aria-expanded',String(open));
            const body=document.getElementById('sticky-body');if(body)body.inert=!open;
        }
        function rememberOpen(){updateExpanded();try {storage?.setItem(key+':open',panel.classList.contains('open')?'1':'0');}catch{}}
        function noteLauncher(){
            const mobile=document.getElementById('mobile-notes-toggle');
            return mobile?.getClientRects().length ? mobile : document.getElementById('sticky-tab');
        }
        /** @param {boolean} maximized */
        function paintMaximize(maximized){
            const path=maximized?'M3 8h5V3m8 0v5h5M8 21v-5H3m18 0h-5v5':'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5';
            maxButton.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="'+path+'"/></svg>';
            maxButton.dataset.i18nTitle=maximized?'notes.restore':'notes.maximize';
            maxButton.dataset.i18nAriaLabel=maxButton.dataset.i18nTitle;
            maxButton.title=t(maxButton.dataset.i18nTitle);maxButton.setAttribute('aria-label',maxButton.title);
        }
        function restore(){if(!lifetime.current())return;panel.classList.remove('maximized');backdrop.classList.remove('show');paintMaximize(false);}
        function collapse(){
            if(!lifetime.current())return;
            const focused=document.activeElement;
            const returnFocus=panel.contains(focused) || focused===document.body;
            focusTimer?.();focusTimer=null;void save();restore();panel.classList.remove('open');rememberOpen();
            if(returnFocus) {
                const target=opener?.isConnected && opener.getClientRects().length ? opener : noteLauncher();
                // The mobile coordinator releases inert in a microtask. Defer the
                // return until then, without replacing a newer navigation focus.
                focusTimer=lifetime.timeout(()=>{
                    focusTimer=null;
                    const active=document.activeElement;
                    if(!panel.classList.contains('open') && (active===focused || active===document.body)
                        && target?.isConnected && target.getClientRects().length && !target.closest('[inert],[hidden]'))target.focus({preventScroll:true});
                },0);
            }
            opener=null;
        }
        function toggle(){
            if(!lifetime.current())return;
            if(panel.classList.contains('open')){collapse();return;}
            // Pointer clicks do not focus buttons in every browser. Remember the
            // actual launcher rather than body or the previously edited field.
            opener=noteLauncher();
            panel.classList.add('open');rememberOpen();focusTimer?.();
            focusTimer=lifetime.timeout(()=>{focusTimer=null;if(panel.classList.contains('open'))ta.focus();},220);
        }
        function maximize(){
            if(!lifetime.current())return;
            if(panel.classList.contains('maximized'))restore();
            else {panel.classList.add('open','maximized');backdrop.classList.add('show');paintMaximize(true);rememberOpen();}
            ta.focus();
        }
        function mount(){
            if(mounted || !lifetime.current())return;
            mounted=true;lifetime.own(()=>{mounted=false;focusTimer=null;});const current=lifetime.ticket();
            lifetime.listen(document,'i18n:changed',()=>{if(current())status();});
            lifetime.listen(ta,'input',()=>{if(current()){capture();renderLinks();void save();}});
            lifetime.listen(done,'click',()=>{if(current())collapse();});
            lifetime.listen(clear,'click',async()=>{
                const previous=ta.value;
                if(!current() || !previous || !await ports.confirm(t('notes.clearConfirm'))
                    || !current() || ta.value!==previous || !panel.classList.contains('open'))return;
                ta.value='';capture();renderLinks();status();void save();ta.focus({preventScroll:true});
            });
            lifetime.listen(document,'visibilitychange',()=>{if(current() && document.visibilityState==='hidden')void save();});
            lifetime.listen(document,'keydown',event=>{if(current() && /** @type {KeyboardEvent} */ (event).key==='Escape' && panel.classList.contains('maximized'))restore();});
            lifetime.listen(window,'storage',event=>{
                const changed=/** @type {StorageEvent} */ (event);
                if(!current() || changed.key!==key || changed.storageArea!==storage)return;
                try{ta.value=store.refresh(changed.newValue);renderLinks();}catch{}
                problem();status();
            });
        }
        function suspend(){if(!lifetime.current())return;void save();lifetime.suspend();}
        function resume(){
            if(lifetime.current())return;lifetime.resume();mount();
            if(!store.dirty())try{ta.value=store.refresh();}catch{}
            problem();renderLinks();status();
            const current=lifetime.ticket();if(pending.size)void Promise.allSettled([...pending]).then(()=>{if(current()){problem();status();}});
        }
        function dispose(){if(lifetime.current())void save();lifetime.dispose();releaseAll(footerListeners);releaseAll(linkListeners);}
        updateExpanded();mount();renderLinks();status();if(store.dirty() && !store.problem())void save();
        return Object.freeze({toggle,maximize,restore,suspend,resume,dispose});
    }
    Object.assign(root,{ScriptNekoPersonalNotes:create});
})(globalThis);
