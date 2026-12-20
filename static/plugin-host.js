/* ScriptNeko browser plugin API v2. Uses DOM nodes, never interpolated plugin HTML. */
(() => {
    'use strict';
    const bootstrap = document.getElementById('scriptneko-plugin-bootstrap');
    if (!bootstrap) return;
    const config = JSON.parse(bootstrap.textContent);
    const registered = new Map();
    const projectStates = new Map();
    document.addEventListener('project:configuration-state', event => {
        const value = event.detail;
        if (!value || !/^[a-f0-9]{32}$/.test(value.projectId || '')) return;
        projectStates.set(value.projectId, Object.freeze({ready:value.ready === true,dirty:value.dirty === true,busy:value.busy === true}));
    });
    const report = (id, phase) => console.error(`Plugin ${id}: ${phase}`);
    /** A wizard draft is JSON data, never an executable or an object instance. */
    function wizardData(value) {
        let nodes = 0;
        const visit = (item, depth) => {
            if (++nodes > 100000 || depth > 64) throw new TypeError('Wizard data is too complex');
            if (item === null || typeof item === 'string' || typeof item === 'boolean') return item;
            if (typeof item === 'number' && Number.isFinite(item)) return item;
            if (typeof item !== 'object') throw new TypeError('Expected JSON wizard data');
            const array = Array.isArray(item);
            const prototype = Object.getPrototypeOf(item);
            if (!array && prototype !== null &&
                (Object.getPrototypeOf(prototype) !== null || Object.getOwnPropertyDescriptor(prototype, 'constructor')?.value?.name !== 'Object')) {
                throw new TypeError('Expected JSON wizard data');
            }
            const keys = Reflect.ownKeys(item);
            if (keys.some(key => typeof key !== 'string')) throw new TypeError('Expected JSON wizard data');
            if (array && keys.length !== item.length + 1) throw new TypeError('Expected JSON wizard data');
            const copy = array ? [] : Object.create(null);
            for (const key of keys) {
                if (array && key === 'length') continue;
                const field = Object.getOwnPropertyDescriptor(item, key);
                if (!field.enumerable || !('value' in field) || (array && !/^(?:0|[1-9]\d*)$/.test(key))) throw new TypeError('Expected JSON wizard data');
                copy[key] = visit(field.value, depth + 1);
            }
            return copy;
        };
        if (value !== null && (typeof value !== 'object' || Array.isArray(value))) throw new TypeError('Expected a wizard data object or null');
        const encoded = JSON.stringify(visit(value, 0));
        if (new TextEncoder().encode(encoded).byteLength > 256 * 1024) throw new TypeError('Wizard data exceeds 256 KiB');
        return JSON.parse(encoded);
    }
    function dispose(id) {
        const state = registered.get(id);
        if (!state) return;
        state.disposed = true;
        registered.delete(id);
        for (const cleanup of [...state.cleanup].reverse()) {
            try { cleanup(); } catch (_) { report(id, 'cleanup failed'); }
        }
    }
    const sdk = {
        apiVersion: 2,
        sdkVersion: "2.27.0",
        surface: config.surface,
        projectId: config.projectId,
        defaultProvider: config.defaultProvider,
        providers: Object.freeze(config.providers.map(provider => Object.freeze({...provider}))),
        dispose,
        selectProvider(select, id) {
            if (id && ![...select.options].some(option => option.value === id)) {
                const option = new Option(window.I18N.t('pluginAdmin.unavailableProvider',{id}), id);
                option.disabled = true; select.add(option);
            }
            select.value = id;
        },
        register(id, setup) {
            if (registered.has(id) || !config.plugins.some(plugin => plugin.id === id)) throw new Error('Plugin is disabled, unknown or already registered');
            if (typeof setup !== 'function') throw new TypeError('Expected a setup function');
            const state = {cleanup: new Set(), disposed: false, journals:new Map()};
            registered.set(id, state);
            const active = () => { if (state.disposed) throw new Error('Plugin is disposed'); };
            const track = cleanup => {
                active();
                if (typeof cleanup !== 'function') throw new TypeError('Expected a cleanup function');
                let done = false;
                const once = () => {
                    if (done) return;
                    done = true;
                    state.cleanup.delete(once);
                    const result = cleanup();
                    if (result?.then) {
                        Promise.resolve(result).catch(() => {});
                        report(id, 'cleanup must be synchronous');
                    }
                };
                state.cleanup.add(once); return once;
            };
            const declaration = config.plugins.find(plugin => plugin.id === id);
            const bridge = () => {
                active();
                const owner = window.ScriptNekoWizardBridge;
                if (!owner || ['read', 'write', 'suggest', 'onReady', 'busy'].some(name => typeof owner[name] !== 'function')) throw new Error('Wizard bridge unavailable');
                return owner;
            };
            let preparationOwner = null;
            const wizard = config.surface === 'dashboard' && declaration.assets.slots?.some(slot => ['wizard.start', 'wizard.context', 'wizard.enrichment'].includes(slot)) ? Object.freeze({
                read() { return wizardData(bridge().read(id)); },
                busy(value) {
                    if (typeof value !== 'boolean') throw new TypeError('Expected a wizard busy state');
                    const owner = bridge();
                    owner.busy(id, value);
                    preparationOwner = value ? owner : null;
                },
                async write(value) {
                    const owner = bridge();
                    const result = await owner.write(id, wizardData(value));
                    active();
                    if (typeof result !== 'boolean') throw new TypeError('Expected a wizard write result');
                    return result;
                },
                async suggest(value) {
                    const owner = bridge(), copy = wizardData(value);
                    if (!copy || Object.keys(copy).some(key => !['name', 'prompt'].includes(key)) ||
                        Object.entries(copy).some(([key, text]) => typeof text !== 'string' || [...text].length > (key === 'name' ? 200 : 100000))) {
                        throw new TypeError('Expected a wizard name or prompt suggestion');
                    }
                    const result = await owner.suggest(id, copy);
                    active();
                    if (typeof result !== 'boolean') throw new TypeError('Expected a wizard suggestion result');
                    return result;
                },
                onReady(callback) {
                    if (typeof callback !== 'function') throw new TypeError('Expected a wizard ready callback');
                    let subscribed = true;
                    const unsubscribe = bridge().onReady(id, async value => {
                        active();
                        if (!subscribed) throw new Error('Wizard callback disposed');
                        if (!value || typeof value.projectId !== 'string' || !/^[a-f0-9]{32}$/.test(value.projectId)) throw new TypeError('Expected a project ID');
                        const result = await callback({projectId: value.projectId});
                        active();
                        if (!subscribed) throw new Error('Wizard callback disposed');
                        if (typeof result !== 'boolean') throw new TypeError('Expected a wizard ready result');
                        return result;
                    }, {stage: declaration.assets.slots.includes('wizard.enrichment') ? 'enrichment' : 'project'});
                    if (typeof unsubscribe !== 'function') throw new TypeError('Expected a wizard callback disposer');
                    return track(() => { subscribed = false; unsubscribe(); });
                }
            }) : null;
            if (wizard) track(() => {
                if (preparationOwner) preparationOwner.busy(id, false);
                preparationOwner = null;
            });
            try {
                const result = setup(Object.freeze({
                    surface: config.surface, projectId: config.projectId,
                    ...(wizard ? {wizard} : {}),
                    /** Resolve this plugin's declarative locale messages. */
                    t(key, values) {
                        active();
                        if (typeof key !== 'string' || !/^[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z][A-Za-z0-9_-]*)*$/.test(key)) throw new TypeError('Expected a local message key');
                        return window.I18N.t(`plugins.${id}.${key}`, values);
                    },
                    onDispose: track,
                    on(event, listener) {
                        active();
                        if (typeof event !== 'string' || typeof listener !== 'function') throw new TypeError('Expected event and listener');
                        const handler = value => {
                            if (state.disposed) return;
                            try {
                                const result = listener(structuredClone(value.detail));
                                if (result?.catch) result.catch(() => report(id, 'event handler failed'));
                            } catch (_) { report(id, 'event handler failed'); }
                        };
                        document.addEventListener(event, handler);
                        return track(() => document.removeEventListener(event, handler));
                    },
                    mount(title, options = {}) {
                        active();
                        const panel = document.createElement('section'); panel.className = 'plugin-extension-panel';
                        panel.dataset.pluginId = id;
                        const heading = document.createElement('h3'); heading.textContent = title; panel.append(heading);
                        const body = document.createElement('div'); panel.append(body);
                        const slots = ['characters.import','wizard.context','wizard.start','wizard.enrichment'];
                        if (options.slot !== undefined && !slots.includes(options.slot)) throw new TypeError('Unknown plugin mount slot');
                        if (options.slot === 'characters.import' && !['editor', 'translator'].includes(config.surface)) throw new Error('Character import slot unavailable on this surface');
                        if (options.slot === 'wizard.enrichment' && config.surface !== 'dashboard') throw new Error('Wizard enrichment slot unavailable on this surface');
                        if (options.slot !== undefined && !config.plugins.find(plugin=>plugin.id===id).assets.slots?.includes(options.slot)) throw new Error('Plugin mount slot is not declared');
                        const target = options.slot === undefined
                            ? config.surface === 'editor' ? document.querySelector('.dlg-body-scroll') : document.querySelector('main, .app-main, .container')
                            : document.querySelector('[data-plugin-slot="'+options.slot+'"]');
                        if (options.slot !== undefined && !target) throw new Error('Plugin mount slot unavailable');
                        (target || document.body).append(panel);
                        track(() => panel.remove());
                        return body;
                    },
                    projectState(options = {}) {
                        active();
                        const projectId = options.projectId || config.projectId;
                        if (!/^[a-f0-9]{32}$/.test(projectId || '')) throw new Error('Project ID required');
                        return projectStates.get(projectId) || Object.freeze({ready:false,dirty:false,busy:false});
                    },
                    commandJournal(name, options = {}) {
                        active();
                        if (typeof name !== 'string' || !/^[a-z][a-z0-9_-]{0,63}$/.test(name) || typeof options.validate !== 'function') throw new TypeError('Expected a command name and validator');
                        const projectId = options.projectId || config.projectId;
                        const scope = [...window.ScriptNekoBrowserScope.editor(document,projectId),id,name];
                        const key = window.ScriptNekoBrowserScope.key(scope,'plugin-command',1);
                        if (state.journals.has(key)) return state.journals.get(key);
                        let storage;try {storage=window.sessionStorage;} catch {storage=null;}
                        const object = value => !!value && typeof value === 'object' && !Array.isArray(value);
                        const valid = value => object(value) && options.validate(structuredClone(value)) === true && new TextEncoder().encode(JSON.stringify(value)).byteLength <= 256 * 1024;
                        const store = window.ScriptNekoDraftStore.create({storage,key,scope,validate:value=>object(value) && Object.keys(value).length===1 && (value.intent===null || valid(value.intent))});
                        let records = structuredClone(store.records), problem = null;
                        const checkpoint = value => {
                            active();
                            if (problem) return false;
                            if (!store.write(value)) return false;
                            records=structuredClone(value);return true;
                        };
                        const journal = Object.freeze({
                            read() {active();return records.intent ? structuredClone(records.intent) : null;},
                            write(value) {
                                active();
                                try {
                                    const copy=structuredClone(value);
                                    if (!valid(copy) || (records.intent && JSON.stringify(records.intent)!==JSON.stringify(copy))) {problem='command_journal_invalid';return false;}
                                    return checkpoint({intent:copy});
                                } catch {problem='command_journal_invalid';return false;}
                            },
                            clear() {return checkpoint({intent:null});},
                            problem() {active();return problem || (store.problem() ? store.problem().replace(/^draft_/,'command_journal_') : null);}
                        });
                        state.journals.set(key,journal);return journal;
                    },
                    beforeEnrichmentApply(projectId = config.projectId) {
                        active();
                        if (!/^[a-f0-9]{32}$/.test(projectId || '')) throw new Error('Project ID required');
                        return document.dispatchEvent(new CustomEvent('project:enrichment-before-apply', {cancelable:true,detail:{projectId}}));
                    },
                    enrichmentApplyState(projectId, busy) {
                        active();
                        if (!/^[a-f0-9]{32}$/.test(projectId || '') || typeof busy !== 'boolean') throw new TypeError('Expected a project ID and busy state');
                        document.dispatchEvent(new CustomEvent('project:enrichment-apply-state', {detail:{projectId,busy}}));
                    },
                    enrichmentApplied(snapshot) {
                        active();
                        if (!snapshot || !/^[a-f0-9]{32}$/.test(snapshot.project_id || '') || typeof snapshot.revision !== 'string' || !/^[a-f0-9]{64}$/.test(snapshot.configuration_revision || '')) throw new TypeError('Expected a project enrichment snapshot with a configuration revision');
                        document.dispatchEvent(new CustomEvent('project:enriched', {detail:structuredClone(snapshot)}));
                    },
                    async action(name, payload = {}, options = {}) {
                        active();
                        if (!payload || typeof payload !== 'object' || Array.isArray(payload)) throw new TypeError('Expected an object payload');
                        const declaration = config.plugins.find(plugin => plugin.id === id).actions.find(action => action.id === name);
                        if (!declaration) throw new Error('Unknown plugin action');
                        const projectScope = declaration.scope === 'project';
                        const projectId = options.projectId || config.projectId;
                        if (projectScope && !/^[a-f0-9]{32}$/.test(projectId || '')) throw new Error('Project ID required');
                        if (!projectScope && options.projectId !== undefined) throw new TypeError('Global actions do not accept a project scope');
                        const prefix = projectScope ? `/api/v1/projects/${encodeURIComponent(projectId)}/plugins` : '/api/v1/plugins';
                        const controller = new AbortController();
                        const cancel = track(() => controller.abort());
                        try {
                            const data = await window.scriptNekoApi.request(`${prefix}/${encodeURIComponent(id)}/actions/${encodeURIComponent(name)}`, {
                                method: 'POST', signal: controller.signal, timeoutMs: 120000,
                                json: {payload}});
                            active();
                            return data.result;
                        } finally {
                            cancel();
                        }
                    }
                }));
                if (result?.then) {
                    Promise.resolve(result).catch(() => {});
                    throw new TypeError('Plugin setup must be synchronous');
                }
                if (typeof result === 'function') track(result);
            } catch (_) {
                dispose(id);
                report(id, 'initialization failed');
            }
        }
    };
    window.ScriptNeko = Object.freeze(sdk);
    const assetUrl = (id, name) => `/plugins/assets/${encodeURIComponent(id)}/${name.split('/').map(encodeURIComponent).join('/')}`;
    for (const plugin of config.plugins) {
        for (const name of plugin.assets.css || []) {
            const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = assetUrl(plugin.id, name); document.head.append(link);
        }
        for (const name of plugin.assets.js || []) {
            const script = document.createElement('script'); script.src = assetUrl(plugin.id, name); script.async = false; script.onerror = () => { dispose(plugin.id); report(plugin.id, 'asset could not load'); }; document.head.append(script);
        }
    }
    window.addEventListener('pagehide', event => { if (!event.persisted) for (const id of [...registered.keys()]) dispose(id); });
    document.dispatchEvent(new CustomEvent('scriptneko:ready', {detail: {surface: config.surface, projectId: config.projectId}}));
    if (config.surface === 'editor') {
        const input = document.getElementById('tgt-ta');
        input?.addEventListener('input', () => document.dispatchEvent(new CustomEvent('editor:translation-input', {detail: {text: input.value, projectId: config.projectId}})));
    }
})();
