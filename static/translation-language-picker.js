/* Searchable translation languages. The bundled catalogue is loaded once, on demand. */
(function (root) {
    'use strict';
    /** @typedef {{tag:string,name:string,aliases:ReadonlyArray<string>}} Language */
    /** @typedef {Language & {label:string,native:string,search:string}} Choice */
    /** @typedef {import('../docs/translation-language-picker').LanguagePicker} Picker */
    const script = document.currentScript;
    const i18n = /** @type {import('../docs/workspace-i18n').WorkspaceI18nRuntime} */(/** @type {unknown} */(root)).I18N;
    const catalogUrl = script instanceof HTMLScriptElement && script.src
        ? new URL('data/translation-languages.json', script.src).href
        : '/static/data/translation-languages.json';
    /** @type {Promise<Language[]> | null} */ let catalogPromise = null;
    /** @type {Map<string, Promise<Choice[]>>} */ const indexes = new Map();
    /** @type {Map<string, string>} */ const nativeNames = new Map();
    /** @type {Promise<void>|null} */ let nativePromise = null;
    /** @type {WeakMap<HTMLSelectElement, Picker>} */ const mounted = new WeakMap();
    let sequence = 0;
    const pageSize = 20;
    const preferred = ['en','pl','ja','ko','zh-Hans','zh-Hant','es','fr','de','pt-BR','ru','uk','it','ar'];

    /** @param {unknown} value @returns {string|null} */
    function normalizeTag(value) {
        if (typeof value !== 'string' || !/^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/.test(value)) return null;
        const [language, ...parts] = value.split('-');
        return [language.toLowerCase(), ...parts.map(part => part.length === 2 ? part.toUpperCase()
            : part.length === 4 ? part.toLowerCase().replace(/(^|[^a-z])([a-z])/g,(_,prefix,letter)=>prefix+letter.toUpperCase()) : part.toLowerCase())].join('-');
    }
    /** @param {string} value */
    function fold(value) { return value.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase(); }
    /** @param {string} key @param {Record<string,string|number>} [parameters] */
    function text(key, parameters = {}) { return i18n.t('translationLanguages.'+key, parameters); }
    function locale() { return document.documentElement.lang || i18n.getLang(); }

    /** @param {unknown} value @returns {Language[]} */
    function validateCatalog(value) {
        const catalog = /** @type {{version?:unknown,languages?:unknown}} */ (value);
        if (!catalog || catalog.version !== 1 || !Array.isArray(catalog.languages)
            || !catalog.languages.length || catalog.languages.length > 12000) throw new Error('Invalid language catalogue');
        const seen = new Set();
        return catalog.languages.map(row => {
            if (!row || Object.keys(row).sort().join(',') !== 'aliases,name,tag'
                || normalizeTag(row.tag) !== row.tag || seen.has(row.tag)
                || typeof row.name !== 'string' || !row.name.trim() || row.name.length > 1024
                || !Array.isArray(row.aliases) || row.aliases.length > 32
                || !row.aliases.every((/** @type {unknown} */ name) => typeof name === 'string' && name.length <= 1024)) {
                throw new Error('Invalid language entry');
            }
            seen.add(row.tag);
            return Object.freeze({tag:row.tag, name:row.name, aliases:Object.freeze([...row.aliases])});
        });
    }
    /** @returns {Promise<Language[]>} */
    function loadCatalog() {
        if (!catalogPromise) {
            catalogPromise = root.fetch(catalogUrl, {credentials:'same-origin', cache:'no-cache'})
                .then(response => { if (!response.ok) throw new Error('Language catalogue unavailable'); return response.json(); })
                .then(validateCatalog)
                .catch(error => { catalogPromise = null; throw error; });
        }
        return catalogPromise;
    }
    /** @param {string} language @returns {Intl.DisplayNames|null} */
    function displayNames(language) {
        try { return new Intl.DisplayNames([language], {type:'language', fallback:'none'}); } catch { return null; }
    }
    /** @param {Intl.DisplayNames|null} names @param {string} tag @param {string} fallback */
    function nameOf(names, tag, fallback) { try { return names?.of(tag) || fallback; } catch { return fallback; } }
    /** Yield between small batches so a cold catalogue never freezes typing. */
    function yieldInput() { return new Promise(resolve=>root.setTimeout(resolve,0)); }
    /** @param {Language[]} languages @returns {Promise<void>} */
    function nativeLabels(languages) {
        if (!nativePromise) nativePromise=(async()=>{
            for(let offset=0;offset<languages.length;offset+=128) {
                const supported=Intl.DateTimeFormat.supportedLocalesOf(languages.slice(offset,offset+128).map(row=>row.tag));
                for(const tag of supported) nativeNames.set(tag,nameOf(displayNames(tag),tag,''));
                await yieldInput();
            }
        })().catch(error=>{nativePromise=null;throw error;});
        return nativePromise;
    }
    /** @param {Language[]} languages @param {string} language @returns {Promise<Choice[]>} */
    function index(languages, language) {
        const cached = indexes.get(language);
        if (cached) return cached;
        const pending=(async()=>{
            await nativeLabels(languages);
            const names=displayNames(language), collator=new Intl.Collator(language);
            /** @type {Choice[]} */ const entries=[];
            for(let offset=0;offset<languages.length;offset+=256) {
                for(const row of languages.slice(offset,offset+256)) {
                    const label=nameOf(names,row.tag,row.name), native=nativeNames.get(row.tag)||'';
                    entries.push({...row,label,native,search:fold([row.tag,row.name,label,native,...row.aliases].join('\n'))});
                }
                await yieldInput();
            }
            const rank=new Map(preferred.map((tag,position)=>[tag,position]));
            entries.sort((left,right)=>(rank.get(left.tag)??preferred.length)-(rank.get(right.tag)??preferred.length)
                ||collator.compare(left.label,right.label)||collator.compare(left.tag,right.tag));
            return entries;
        })().catch(error=>{indexes.delete(language);throw error;});
        indexes.set(language,pending);
        return pending;
    }

    /** @param {HTMLSelectElement} select @param {{role:'source'|'target'}} options @returns {Picker} */
    function mount(select, options) {
        const previous = mounted.get(select);
        if (previous) return previous;
        if (!select.id) throw new TypeError('A labelled language select is required');
        const id = 'sn-language-'+(++sequence), wrapper = document.createElement('div');
        wrapper.className = 'sn-language-picker'; wrapper.dataset.languageFor = select.id;
        const input = document.createElement('input'), toggle = document.createElement('button');
        input.id = id; input.type = 'text'; input.autocomplete = 'off'; input.spellcheck = false;
        input.maxLength = 128; input.className = 'sn-language-input';
        input.setAttribute('role','combobox'); input.setAttribute('aria-autocomplete','list');
        input.setAttribute('aria-expanded','false'); input.setAttribute('aria-controls',id+'-list');
        const describedBy=select.getAttribute('aria-describedby');
        if (describedBy) input.setAttribute('aria-describedby',describedBy);
        const label = select.labels?.[0];
        if (label) { if (!label.id) label.id=id+'-label'; input.setAttribute('aria-labelledby',label.id); label.htmlFor=id; }
        else input.setAttribute('aria-label',options.role==='source'?text('source'):text('target'));
        toggle.type='button'; toggle.className='sn-language-toggle'; toggle.textContent='⌄'; toggle.tabIndex=-1;
        const panel=document.createElement('div'), list=document.createElement('div');
        panel.className='sn-language-panel'; panel.hidden=true;
        const popover = typeof panel.showPopover === 'function';
        if (popover) panel.setAttribute('popover','manual');
        list.id=id+'-list'; list.className='sn-language-list'; list.setAttribute('role','listbox');
        list.setAttribute('aria-labelledby',label?.id || input.id);
        const status=document.createElement('div'), more=document.createElement('button'), retry=document.createElement('button');
        status.className='sn-language-status'; status.setAttribute('role','status');
        more.type='button'; more.className='sn-language-more'; retry.type='button'; retry.className='sn-language-more';
        panel.append(list,status,more,retry); wrapper.append(input,toggle,panel); select.after(wrapper);
        const originallyHidden=select.hidden; select.hidden=true;
        let selected=normalizeTag(select.value) || (options.role==='source'?'en':'pl');
        /** @type {Choice[]} */ let choices=[];
        /** @type {Choice[]} */ let matches=[];
        /** @type {HTMLButtonElement[]} */ let buttons=[];
        let opened=false, disposed=false, loading=false, failed=false, query='', limit=pageSize, active=-1, generation=0;
        /** @type {Array<()=>void>} */ const cleanup=[];
        /** @type {number|null} */ let blurTimer=null;
        /** @param {EventTarget} target @param {string} name @param {EventListener} listener @param {boolean} [capture] */
        function listen(target,name,listener,capture=false) { target.addEventListener(name,listener,capture); cleanup.push(()=>target.removeEventListener(name,listener,capture)); }
        function paintLabel() {
            if (opened) return;
            const row=choices.find(row=>row.tag===selected), label=row?.label || nameOf(displayNames(locale()),selected,selected);
            input.value=label===selected?selected:label+' · '+selected;
            toggle.setAttribute('aria-label',text('open')); input.placeholder=text('search');
        }
        function place() {
            if (!opened) return;
            const box=input.getBoundingClientRect(), viewport=root.visualViewport;
            const visibleTop=viewport?.offsetTop||0, visibleLeft=viewport?.offsetLeft||0;
            const visibleBottom=visibleTop+(viewport?.height||root.innerHeight), visibleWidth=viewport?.width||root.innerWidth;
            const wizardBody=input.closest('.sn-project-wizard-body');
            const bottom=wizardBody?Math.min(visibleBottom,wizardBody.getBoundingClientRect().bottom):visibleBottom;
            const below=bottom-box.bottom-12, above=box.top-visibleTop-12, upwards=below<(wizardBody?310:200) && above>below;
            const available=Math.max(64,Math.min(340,upwards?above:below));
            panel.style.maxHeight=available+'px';
            if (popover) {
                const width=Math.min(box.width,visibleWidth-16);
                panel.style.width=width+'px'; panel.style.left=Math.max(visibleLeft+8,Math.min(box.left,visibleLeft+visibleWidth-width-8))+'px';
            }
            const footer=status.getBoundingClientRect().height+more.getBoundingClientRect().height+retry.getBoundingClientRect().height+10;
            const rowHeight=wizardBody?buttons[0]?.getBoundingClientRect().height:0;
            const room=Math.max(36,available-footer);
            list.style.maxHeight=(rowHeight && room>=rowHeight?Math.floor(room/rowHeight)*rowHeight:room)+'px';
            if (popover) {
                const panelHeight=panel.getBoundingClientRect().height;
                const top=upwards?box.top-panelHeight-6:box.bottom+6;
                panel.style.top=Math.max(visibleTop+8,Math.min(top,visibleBottom-panelHeight-8))+'px';
            } else { panel.style.top=upwards?'auto':'calc(100% + 6px)'; panel.style.bottom=upwards?'calc(100% + 6px)':'auto'; }
        }
        function highlight() {
            buttons.forEach((button,position)=>button.classList.toggle('is-active',position===active));
            if (active>=0 && buttons[active]) input.setAttribute('aria-activedescendant',buttons[active].id);
            else input.removeAttribute('aria-activedescendant');
        }
        function render() {
            if (!opened || disposed) return;
            const needle=fold(query.trim());
            matches=choices.filter(row=>!needle || row.search.includes(needle));
            const tag=normalizeTag(query.trim());
            if (tag && /^[a-z]{2,3}(?:-[A-Za-z0-9]{1,8})*$/.test(tag) && !choices.some(row=>row.tag===tag)) {
                matches.unshift({tag,name:tag,aliases:[],label:text('useTag',{tag}),native:'',search:tag});
            }
            const visible=matches.slice(0,limit);
            list.replaceChildren(); buttons=visible.map((row,position)=>{
                const button=document.createElement('button'); button.type='button'; button.tabIndex=-1;
                button.className='sn-language-option'; button.id=id+'-option-'+position;
                button.dataset.languageTag=row.tag; button.setAttribute('role','option');
                button.setAttribute('aria-selected',String(row.tag===selected));
                const copy=document.createElement('span'), name=document.createElement('strong'), code=document.createElement('span');
                copy.className='sn-language-option-copy'; name.textContent=row.label; copy.append(name);
                const extra=[...new Set([row.native,row.name].filter(value=>value && value!==row.label && value!==row.tag))];
                if (extra.length) {const note=document.createElement('small'); note.textContent=extra.join(' · '); copy.append(note);}
                code.className='sn-language-option-code'; code.textContent=row.tag; button.append(copy,code);
                list.append(button); return button;
            });
            list.hidden=loading || failed; more.hidden=loading || failed || matches.length<=visible.length;
            retry.hidden=!failed; retry.textContent=text('retry'); more.textContent=text('more');
            status.textContent=loading?text('loading'):failed?text('loadError'):
                !matches.length?text('noResults'):text('matches',{shown:visible.length,count:matches.length});
            active=-1; highlight(); place();
        }
        async function ensureChoices() {
            if (choices.length || loading) return;
            const current=++generation; loading=true; failed=false; render();
            try {const rows=await loadCatalog(); const indexed=await index(rows,locale()); if (disposed || generation!==current) return; choices=indexed;}
            catch { if (disposed || generation!==current) return; failed=true; }
            finally { if (!disposed && generation===current) {loading=false; paintLabel(); render();} }
        }
        function close() {
            if (!opened) return;
            opened=false; if (popover && panel.matches(':popover-open')) panel.hidePopover();
            panel.hidden=true; input.setAttribute('aria-expanded','false'); input.removeAttribute('aria-activedescendant'); paintLabel();
        }
        function open() {
            if (disposed || input.disabled) return;
            if (!opened) { opened=true; query=''; limit=pageSize; panel.hidden=false; input.setAttribute('aria-expanded','true'); if (popover) panel.showPopover(); render(); }
            void ensureChoices();
        }
        /** @param {string} tag @param {boolean} [emit] */
        function setValue(tag,emit=false) {
            const normalized=normalizeTag(tag);
            if (!normalized) throw new TypeError('Invalid language tag');
            const changed=selected!==normalized; selected=normalized;
            let option=[...select.options].find(option=>option.value===normalized);
            if (!option) {option=new Option(normalized,normalized); select.add(option);}
            select.value=normalized; close(); paintLabel();
            if (emit && changed) select.dispatchEvent(new Event('change',{bubbles:true}));
        }
        listen(input,'focus',()=>{open(); input.select();});
        listen(input,'input',()=>{open(); query=input.value; limit=pageSize; render();});
        listen(toggle,'click',()=>{if(opened)close();else{input.focus();open();}});
        listen(input,'keydown',event=>{
            const key=/** @type {KeyboardEvent} */(event).key;
            // Commit requires selection; Tab closes the search and advances to
            // the next form control, rather than entering popup paging actions.
            if (key==='Tab') {close();return;}
            if (key==='Escape') {if(opened){event.preventDefault();event.stopPropagation();close();}return;}
            if (key==='ArrowDown'||key==='ArrowUp') {event.preventDefault();open();active=buttons.length?(active<0?(key==='ArrowDown'?0:buttons.length-1):(active+(key==='ArrowDown'?1:-1)+buttons.length)%buttons.length):-1;highlight();buttons[active]?.scrollIntoView({block:'nearest'});}
            if (key==='Enter'&&opened) {event.preventDefault();const row=matches[active>=0?active:0];if(row&&!loading&&!failed)setValue(row.tag,true);}
        });
        // Keep focus on the combobox until the click arrives. WebKit can
        // otherwise blur it and dismiss the panel before pointerup.
        for (const part of [list, more, retry]) listen(part,'pointerdown',event=>event.preventDefault());
        listen(list,'click',event=>{const button=event.target instanceof Element?event.target.closest('[data-language-tag]'):null;if(button instanceof HTMLButtonElement&&button.dataset.languageTag)setValue(button.dataset.languageTag,true);});
        listen(more,'click',()=>{input.focus();limit+=pageSize;render();}); listen(retry,'click',()=>{input.focus();void ensureChoices();});
        listen(document,'pointerdown',event=>{if(event.target instanceof Node&&!wrapper.contains(event.target))close();});
        listen(wrapper,'focusout',()=>{if(blurTimer!==null)root.clearTimeout(blurTimer);blurTimer=root.setTimeout(()=>{blurTimer=null;if(!wrapper.contains(document.activeElement))close();},0);});
        listen(select,'change',()=>setValue(select.value));
        listen(root,'resize',place);
        listen(document,'scroll',place,true);
        if (root.visualViewport) {listen(root.visualViewport,'resize',place);listen(root.visualViewport,'scroll',place);}
        listen(document,'i18n:changed',()=>{close();++generation;loading=false;choices=[];paintLabel();void ensureChoices();});
        /** @type {Picker} */
        const api={setValue,refresh:()=>{setValue(select.value);api.setDisabled(select.disabled);},
            setDisabled:disabled=>{select.disabled=disabled;input.disabled=disabled;toggle.disabled=disabled;if(disabled)close();},
            dispose:()=>{close();disposed=true;++generation;cleanup.forEach(remove=>remove());if(blurTimer!==null)root.clearTimeout(blurTimer);wrapper.remove();select.hidden=originallyHidden;if(label)label.htmlFor=select.id;mounted.delete(select);}};
        mounted.set(select,api);setValue(selected);api.setDisabled(select.disabled);void ensureChoices();return api;
    }
    root.ScriptNekoLanguagePicker=Object.freeze({mount,normalizeTag,isValidTag:(/** @type {unknown} */value)=>normalizeTag(value)!==null});
})(window);
