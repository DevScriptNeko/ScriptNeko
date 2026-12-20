/* One declarative language owner. Catalogs are data, never executable scripts. */
(function (root) {
    'use strict';
    const DEFAULT_LANG = 'en', STORAGE_KEY = 'gtr_lang';
    const PARAMETER = /\{([a-zA-Z][a-zA-Z0-9_]*)\}/g;
    const localePattern = /^[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|[0-9]{3}))?$/;
    const keyPattern = /^[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z][A-Za-z0-9_-]*)*$/;
    let snapshot, catalogs, language = DEFAULT_LANG, refreshing = null, choiceGeneration = 0, commitGeneration = 0, ready;

    function checked(value) {
        if (!value || value.schema_version !== 1 || value.default_language !== DEFAULT_LANG
            || !/^[a-f0-9]{64}$/.test(value.revision || '') || !Array.isArray(value.languages)
            || !value.languages.length || value.languages.length > 128 || !Array.isArray(value.diagnostics)
            || !value.catalogs || typeof value.catalogs !== 'object' || Array.isArray(value.catalogs)) throw new TypeError('Invalid language registry');
        const seen = new Set();
        for (const locale of value.languages) {
            if (!locale || !localePattern.test(locale.language) || seen.has(locale.language)
                || !['name','native_name'].every(key => typeof locale[key] === 'string' && locale[key].trim() && locale[key].isWellFormed() && Array.from(locale[key]).length <= 100 && !/[\u0000-\u001f]/.test(locale[key]))
                || !['ltr','rtl'].includes(locale.direction)) throw new TypeError('Invalid language metadata');
            seen.add(locale.language);
        }
        if (!seen.has(DEFAULT_LANG) || !seen.has(value.language) || !Object.hasOwn(value.catalogs,DEFAULT_LANG)
            || !Object.hasOwn(value.catalogs,value.language) || Object.keys(value.catalogs).some(key => ![DEFAULT_LANG,value.language].includes(key))) throw new TypeError('Invalid language catalogs');
        const english = value.catalogs[DEFAULT_LANG];
        if(!english||typeof english!=='object'||Array.isArray(english)||!Object.keys(english).length)throw new TypeError('Invalid English source');
        for (const dictionary of Object.values(value.catalogs)) {
            if (!dictionary || typeof dictionary !== 'object' || Array.isArray(dictionary) || Object.keys(dictionary).length > 20000) throw new TypeError('Invalid language catalog');
            for (const [key,text] of Object.entries(dictionary)) {
                if (!keyPattern.test(key) || key.split('.').some(part => ['__proto__','constructor','prototype'].includes(part))
                    || key.length > 256 || typeof text !== 'string' || !text.isWellFormed() || !text || Array.from(text).length > 16384
                    || /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(text) || !Object.hasOwn(english,key)) throw new TypeError('Invalid language message');
                const parameters=value=>[...new Set(Array.from(value.matchAll(PARAMETER),match=>match[1]))].sort().join('\0');
                if(parameters(text)!==parameters(english[key]))throw new TypeError('Invalid language message parameters');
            }
        }
        return value;
    }
    const bootstrap = document.getElementById('scriptneko-localization-bootstrap');
    if (!bootstrap) throw new Error('The host localization bootstrap must precede i18n.js');
    snapshot = checked(JSON.parse(bootstrap.textContent));
    catalogs=Object.assign(Object.create(null),snapshot.catalogs);language=snapshot.language;
    let startupLanguage=language;
    try { const saved=root.localStorage.getItem(STORAGE_KEY);if (snapshot.languages.some(item=>item.language===saved)) startupLanguage=saved; } catch { /* Storage is optional for reading UI text. */ }

    function getLang() { return language; }
    function t(key,values = {}) {
        const selected=catalogs[language],english=catalogs[DEFAULT_LANG];
        const text=Object.hasOwn(selected,key)?selected[key]:Object.hasOwn(english,key)?english[key]:key;
        return text.replace(PARAMETER,(match,name)=>Object.hasOwn(values,name)&&['string','number'].includes(typeof values[name])?String(values[name]):match);
    }
    function accept(next) {
        if(next.revision!==snapshot.revision)catalogs=Object.create(null);
        snapshot=next;Object.assign(catalogs,next.catalogs);
    }
    async function fetchBundle(value) {
        const response=await root.fetch('/api/v1/localization?language='+encodeURIComponent(value),{credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'}});
        if(!response.ok)throw new Error('Language registry unavailable');
        return checked(await response.json());
    }
    async function setLang(value) {
        const generation=++choiceGeneration;
        let requested=snapshot.languages.some(item=>item.language===value)?value:DEFAULT_LANG;
        if(!Object.hasOwn(catalogs,requested)) {
            synchronizeSelectors();
            try {
                const next=await fetchBundle(requested);
                if(generation!==choiceGeneration)return language;
                accept(next);requested=next.language;
            } catch(error) {
                if(generation===choiceGeneration){synchronizeSelectors();showFailure();}
                throw error;
            }
        }
        if(generation!==choiceGeneration)return language;
        commit(requested);
        return language;
    }
    function commit(value) {
        language=value;
        commitGeneration++;
        try {root.localStorage.setItem(STORAGE_KEY,language);} catch { /* The current tab still changes language. */ }
        document.cookie='scriptneko_ui_language='+encodeURIComponent(language)+'; Path=/; Max-Age=31536000; SameSite=Lax'+(root.location?.protocol==='https:'?'; Secure':'');
        apply();
    }
    function synchronizeSelectors() {
        document.querySelectorAll('select#language-select,select[data-ui-language-select]').forEach(select=>{
            const expected=snapshot.languages.map(locale=>locale.language+'\0'+locale.native_name).join('\n');
            const actual=Array.from(select.options).map(option=>option.value+'\0'+option.textContent).join('\n');
            if (expected !== actual) {
                select.replaceChildren();
                for (const locale of snapshot.languages) {
                    const option=document.createElement('option');option.value=locale.language;option.textContent=locale.native_name;select.append(option);
                }
            }
            select.value=language;
            if (!select.dataset.i18nDiscovery) {
                select.dataset.i18nDiscovery='true';
                select.addEventListener('focus',()=>{refresh().catch(()=>{});});
                select.addEventListener('change',()=>{setLang(select.value).catch(()=>{});});
            }
        });
        showDiagnostics();
    }
    function diagnosticsNode() {
        const select=document.getElementById('language-select');if (!select) return null;
        let node=document.getElementById('language-catalog-status');
        if (!node) {node=document.createElement('p');node.id='language-catalog-status';node.setAttribute('role','status');node.setAttribute('aria-live','polite');select.after(node);}
        return node;
    }
    function showDiagnostics() {
        const node=diagnosticsNode();if (!node) return;
        node.textContent=snapshot.diagnostics.length?t('i18n.catalogDiagnostics',{files:snapshot.diagnostics.map(item=>item.file).join(', ')}):'';
        node.hidden=!node.textContent;
    }
    function showFailure() {
        const node=diagnosticsNode();if(node){node.textContent=t('i18n.catalogUnavailable');node.hidden=false;}
    }
    function parameters(node) {
        try {const values=JSON.parse(node.getAttribute('data-i18n-values')||'{}');return values&&typeof values==='object'&&!Array.isArray(values)?values:{};} catch {return {};}
    }
    function safeEmphasis(text) {
        // Only exact emphasis tags are permitted; no attributes, URLs or executable HTML.
        return text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
            .replace(/&lt;(\/?)(b|strong|em|code|br)&gt;/gi,'<$1$2>');
    }
    function apply(value,scope = document) {
        const chosen=value&&Object.hasOwn(catalogs,value)?value:language;
        const selected=catalogs[chosen],english=catalogs[DEFAULT_LANG];
        function message(key,values) {
            const text=Object.hasOwn(selected,key)?selected[key]:Object.hasOwn(english,key)?english[key]:undefined;
            return text === undefined?undefined:text.replace(PARAMETER,(match,name)=>Object.hasOwn(values,name)&&['string','number'].includes(typeof values[name])?String(values[name]):match);
        }
        for (const attribute of ['text','placeholder','title','aria-label','label','data-label']) {
            const marker=attribute==='text'?'data-i18n':'data-i18n-'+attribute;
            scope.querySelectorAll('['+marker+']').forEach(node=>{
                const translated=message(node.getAttribute(marker),parameters(node));if(translated===undefined)return;
                if(attribute==='text') {
                    if(node.hasAttribute('data-i18n-html')) {
                        const key=node.getAttribute(marker),raw=Object.hasOwn(selected,key)?selected[key]:english[key],values=parameters(node);
                        node.innerHTML=safeEmphasis(raw).replace(PARAMETER,(match,name)=>Object.hasOwn(values,name)&&['string','number'].includes(typeof values[name])?String(values[name]).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'):match);
                    } else node.textContent=translated;
                } else node.setAttribute(attribute,translated);
            });
        }
        if (scope === document) {
            const locale=snapshot.languages.find(item=>item.language===chosen);
            document.documentElement.setAttribute('lang',chosen);document.documentElement.setAttribute('dir',locale.direction);
            synchronizeSelectors();
            document.dispatchEvent(new CustomEvent('i18n:changed',{detail:{language:chosen}}));
        }
    }
    function refresh() {
        if (refreshing) return refreshing;
        const generation=choiceGeneration, committed=commitGeneration;
        refreshing=(async()=>{
            const next=await fetchBundle(language);
            if(generation===choiceGeneration&&committed===commitGeneration){accept(next);commit(next.language);}
            return snapshot.languages.map(locale=>Object.freeze({...locale}));
        })().catch(error=>{if(generation===choiceGeneration&&committed===commitGeneration)showFailure();throw error;}).finally(()=>{refreshing=null;});
        return refreshing;
    }
    root.I18N=Object.freeze({t,apply,setLang,getLang,refresh,get ready(){return ready;},get langs(){return Object.freeze(snapshot.languages.map(locale=>locale.language));},
        get languages(){return Object.freeze(snapshot.languages.map(locale=>Object.freeze({...locale})));}});
    root.t=t;
    ready=startupLanguage===language?Promise.resolve(language):setLang(startupLanguage).catch(()=>language);
    // Apply the stored locale before displaying a partially translated workspace.
    const html = document.documentElement;
    if (html?.hasAttribute?.('data-neko-page')) {
        html.setAttribute('data-i18n-loading','');
        const expose = () => html.removeAttribute('data-i18n-loading');
        const fallback = root.setTimeout(expose, 3500);
        document.addEventListener('DOMContentLoaded', async () => {
            try { await ready; apply(); }
            finally { root.clearTimeout(fallback); expose(); }
        }, {once:true});
    } else document.addEventListener('DOMContentLoaded',()=>apply());
    root.addEventListener('storage',event=>{
        if(event.key===STORAGE_KEY&&event.newValue!==language)setLang(event.newValue).catch(()=>{});
    });
})(globalThis);
