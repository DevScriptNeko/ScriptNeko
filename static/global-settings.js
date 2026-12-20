/* GlobalSettings/v1. Each editor owns a revision and an immutable pending command. */
(function(root) {
    'use strict';
    const Store = typeof module !== 'undefined' ? require('./scoped-draft-store.js') : root.ScriptNekoDraftStore;
    const Scope = typeof module !== 'undefined' ? require('./browser-scope.js') : root.ScriptNekoBrowserScope;
    const fields = {
        general:{SERVER_PORT:'server-port'},
        translation:{max_parallel:'max-parallel', BATCH_SIZE:'batch-size', MAX_RETRIES:'max-retries',
            TIMEOUT_SECONDS:'timeout-seconds', BATCH_DELAY:'batch-delay', technical_prompt:'technical-prompt', default_project_prompt:'default-project-prompt'},
    };
    const previousFields = {...fields.general, ...fields.translation};
    const statuses = {general:'global-settings-status', translation:'translation-settings-status', presets:'preset-settings-status'};
    const limits = {SERVER_PORT:[1,65535], max_parallel:[1,32], BATCH_SIZE:[1,1000], MAX_RETRIES:[0,20], TIMEOUT_SECONDS:[1,3600], BATCH_DELAY:[0,3600]};
    const exact = (value, fields) => Store.object(value) && Object.keys(value).sort().join(',') === fields.slice().sort().join(',');
    const text = (value, limit) => typeof value === 'string' && value.isWellFormed() && Array.from(value).length <= limit;
    const freeze = value => {if (value && typeof value === 'object') {Object.values(value).forEach(freeze); Object.freeze(value);} return value;};
    function validValues(values, section) {
        const names = section === 'previous' ? Object.keys(previousFields) : section === 'presets' ? ['PROMPT_PRESETS'] : Object.keys(fields[section]);
        if (!exact(values, names)) return false;
        if (new TextEncoder().encode(JSON.stringify(values)).length > 1024 * 1024) return false;
        if (section === 'presets') {
            const presets = values.PROMPT_PRESETS;
            return Array.isArray(presets) && presets.length <= 100 && new Set(presets.map(p => p?.id)).size === presets.length
                && presets.every(p => exact(p, ['id','name','prompt']) && text(p.id,128) && p.id.trim()
                    && text(p.name,200) && p.name.trim() && text(p.prompt,100000));
        }
        return names.every(key => ['technical_prompt','default_project_prompt'].includes(key) ? text(values[key],100000) :
            typeof values[key] === 'number' && Number.isFinite(values[key]) && values[key] >= limits[key][0] && values[key] <= limits[key][1]
                && (key === 'BATCH_DELAY' || Number.isSafeInteger(values[key])));
    }
    function validDraft(draft, section) {
        return draft === null || (section !== 'presets' ? exact(draft,Object.keys(section === 'previous' ? previousFields : fields[section])) && Object.values(draft).every(v => text(v,100000))
            : exact(draft,['id','name','prompt','open']) && text(draft.id,128) && text(draft.name,200) && text(draft.prompt,100000) && typeof draft.open === 'boolean');
    }
    function journal({storage, scope, section, key}) {
        const owner = section === 'previous' ? 'general' : section;
        const valid = records => Store.object(records) && (!Object.keys(records).length || exact(records,['pending','draft'])
            && validDraft(records.draft,section) && (records.pending === null || exact(records.pending,['kind','section','command','editId'])
                && records.pending.kind === 'global-settings' && records.pending.section === owner
                && exact(records.pending.command,['revision','operation_id','values'])
                && typeof records.pending.command.revision === 'string' && /^[a-f0-9]{64}$/.test(records.pending.command.revision)
                && typeof records.pending.command.operation_id === 'string' && /^[A-Za-z0-9_-]{16,128}$/.test(records.pending.command.operation_id)
                && validValues(records.pending.command.values,section)
                && (records.pending.editId === null || section === 'presets' && text(records.pending.editId,128)
                    && records.pending.command.values.PROMPT_PRESETS.some(p => p.id === records.pending.editId))));
        const store = Store.create({storage,scope,key,validate:valid});
        let records = freeze(store.records);
        return {pending:() => records.pending || null, draft:() => records.draft || null, durable:store.durable,
            write(pending, draft) {
                const next = {pending,draft};
                if (!store.write(next)) return false;
                records = freeze(JSON.parse(JSON.stringify(next))); return true;
            }};
    }
    function createPendingStore({storage, scope, section}) {
        if (!Array.isArray(scope) || scope.length !== 2 || !Store.text(scope[0]) || !/^[1-9][0-9]*$/.test(scope[1] || '') || !['general','translation','presets'].includes(section)) throw new Error('Missing settings owner');
        return journal({storage,scope,section,key:Scope.key(scope,'global-settings-' + section,section === 'general' || section === 'translation' ? 2 : 1)});
    }
    function createController({api, document, t, refreshDynamicLabels, loadTemplateData, loadUsersTab, storage = root.sessionStorage}) {
        const endpoint = '/api/v1/settings/global';
        const el = id => document.getElementById(id);
        const states = {general:{}, translation:{}, presets:{}};
        const previous = {pending:null, blocked:false, busy:false};
        let ownersRestored = false;
        let historicalPromptJournal = null;
        let allPresets = [], presetsAvailable = false, defaultProjectPrompt = null, catalogGeneration = 0;
        function canonical(value) {
            if (Array.isArray(value)) return value.map(canonical);
            if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
            return value;
        }
        function recoverPromptDraft(snapshot) {
            const state=states.translation;
            if(state.promptRecoveryChecked || !state.store || state.draft || state.pending)return;
            state.promptRecoveryChecked=true;
            try {
                const scope=Scope.account(document),raw=storage.getItem(Scope.key(scope,'global-settings-translation',1)) || historicalPromptJournal;
                if(!raw)return;
                const saved=JSON.parse(raw);
                if(saved.version!==1 || JSON.stringify(saved.scope)!==JSON.stringify(scope))return;
                const old=saved.records?.draft || saved.records?.pending?.command?.values;
                if(!old || !text(old.system_message,100000))return;
                const draft=Object.fromEntries(Object.keys(fields.translation).map(key=>[key,
                    key==='default_project_prompt'?old.system_message:
                    key==='technical_prompt'?snapshot.values.technical_prompt:String(old[key] ?? snapshot.values[key])]));
                if(!validDraft(draft,'translation') || !state.store.write(null,draft))return;
                state.draft=draft;state.promptRecovered=true;
                if(old.SERVER_PORT!==undefined && !states.general.draft && !states.general.pending){
                    const generalDraft={SERVER_PORT:String(old.SERVER_PORT)};
                    if(validDraft(generalDraft,'general') && states.general.store?.write(null,generalDraft))states.general.draft=generalDraft;
                }
            } catch { /* The original journal remains unchanged for explicit recovery. */ }
        }
        function checked(snapshot) {
            if (!/^[a-f0-9]{64}$/.test(snapshot?.revision) || !snapshot.values || !snapshot.runtime ||
                !validValues(Object.fromEntries(Object.keys(fields.general).map(key => [key,snapshot.values[key]])), 'general') ||
                !validValues(Object.fromEntries(Object.keys(fields.translation).map(key => [key,snapshot.values[key]])), 'translation') ||
                !validValues({PROMPT_PRESETS:snapshot.values.PROMPT_PRESETS}, 'presets')) {
                throw new Error(t('globalSettings.invalidResponse'));
            }
            recoverPromptDraft(snapshot);
            return snapshot;
        }
        function status(name, text, actions = [], runtime = null) {
            const box = el(statuses[name]);
            if (!box) return;
            box.replaceChildren();
            if (text) {const info = document.createElement('p'); info.textContent = text; box.append(info);}
            if (runtime) {
                const details = document.createElement('details'); details.className = 'sn-settings-runtime'; const summary = document.createElement('summary');
                summary.textContent = t('globalSettings.runtimeTitle');
                const info = document.createElement('p'); info.textContent = describeRuntime(name,runtime);
                details.append(summary, info); box.append(details);
            }
            for (const [label, action] of actions) {
                const button = document.createElement('button'); button.type = 'button';
                button.className = 'btn btn-secondary btn-sm'; button.textContent = label;
                button.addEventListener('click', action); box.append(button);
            }
        }
        function otherWrite(name) {
            return previous.blocked || previous.busy || !!previous.pending || Object.entries(states).some(([owner,state]) => owner !== name && (state.busy || state.pending || state.storageBlocked));
        }
        function updateControls() {for (const name of Object.keys(states)) controls(name);}
        function controls(name) {
            const state = states[name];
            const inputs = name === 'presets' ? [...document.querySelectorAll('#settings-presets input, #settings-presets textarea')] : Object.values(fields[name]).map(el).filter(Boolean);
            inputs.forEach(input => {input.disabled = !state.snapshot || !!state.blocked;});
            const selector = name === 'presets' ? '#settings-presets [onclick^="openPresetForm"], #settings-presets [onclick="savePreset()"], #presets-management-list button'
                : '#settings-' + name + ' form.settings-form button[type="submit"]';
            document.querySelectorAll(selector).forEach(button => {
                button.disabled = !state.snapshot || !!state.pending || !!state.busy || !!state.blocked || otherWrite(name);
            });
        }
        function storageProblem(name) {
            const state = states[name];
            const text = t('globalSettings.storage');
            if (state.pending) pendingStatus(name,text); else status(name,text);
            controls(name);
        }
        function captureDraft(name) {
            if (name !== 'presets') return Object.fromEntries(Object.entries(fields[name]).map(([key,id]) => [key,el(id)?.value || '']));
            return {id:el('preset-edit-id').value,name:el('preset-name').value,prompt:el('preset-prompt').value,open:el('presets-form-view').style.display !== 'none'};
        }
        function matchesPending(name) {
            const draft = captureDraft(name), pending = states[name].pending;
            if (name !== 'presets') return Object.entries(pending.command.values).every(([key,value]) => ['technical_prompt','default_project_prompt'].includes(key) ? draft[key] === value : draft[key] !== '' && Number(draft[key]) === value);
            if (!pending.editId) return !draft.open;
            const preset = pending.command.values.PROMPT_PRESETS.find(p => p.id === pending.editId);
            return draft.name === preset.name && draft.prompt === preset.prompt && (!draft.id || draft.id === preset.id);
        }
        function persist(name, pending = states[name].pending, draft = states[name].draft) {
            const state = states[name];
            if (state.store?.write(pending || null,draft || null)) return true;
            storageProblem(name); return false;
        }
        function restore(name) {
            const state = states[name];
            if (state.restored) return;
            state.restored = true;
            try {
                state.store = createPendingStore({storage,scope:Scope.account(document),section:name});
                if (!state.store.durable()) throw new Error('Invalid pending store');
                state.pending = state.store.pending(); state.draft = state.store.draft();
                const inputs = name === 'presets' ? [...document.querySelectorAll('#settings-presets input, #settings-presets textarea')] : Object.values(fields[name]).map(el).filter(Boolean);
                inputs.forEach(input => input.addEventListener('input',() => {
                    if (!state.snapshot || state.blocked) return;
                    state.draft = captureDraft(name);
                    persist(name);
                }));
            } catch {
                state.blocked = state.storageBlocked = true;
                storageProblem(name);
            }
        }
        function migratePreviousDraft() {
            const saved = previous.store.draft();
            if (!saved) return true;
            const command = previous.pending?.command.values;
            // The unchanged text is already represented by the pending operation.
            if (command && Object.entries(command).every(([key,value]) => ['technical_prompt','default_project_prompt'].includes(key) ? saved[key] === value : saved[key] !== '' && Number(saved[key]) === value)) return true;
            for (const name of ['general','translation']) {
                const state = states[name];
                if (state.draft || state.pending) continue;
                const draft = Object.fromEntries(Object.keys(fields[name]).map(key => [key,saved[key]]));
                if (!state.store?.write(null,draft)) return false;
                state.draft = draft;
            }
            return true;
        }
        function previousStatus(message = t('globalSettings.upgradePending')) {
            const recoverable = previous.pending || previous.store?.draft();
            const actions = recoverable && !previous.busy ? [...(previous.pending && !previous.blocked ? [[t('globalSettings.retrySave'),retryPrevious]] : []),[t('globalSettings.reload'),reloadPrevious]] : [];
            status('general',message,actions);
        }
        function restoreOwners() {
            if (ownersRestored) return;
            ownersRestored = true;
            for (const name of Object.keys(states)) restore(name);
            try {
                // This read-only upgrade boundary is not a second settings API.
                // An old combined operation stays intact until its receipt is verified.
                const oldKey=Scope.key(Scope.account(document),'global-settings-general',1),oldRaw=storage.getItem(oldKey);
                const oldRecord=oldRaw?JSON.parse(oldRaw):null;
                if(oldRecord?.version===1 && JSON.stringify(oldRecord.scope)===JSON.stringify(Scope.account(document))
                    && (oldRecord.records?.draft?.system_message!==undefined || oldRecord.records?.pending?.command?.values?.system_message!==undefined)){
                    // Retain the exact retired command as evidence. Copy only its
                    // text into a current draft after fetching the new contract.
                    historicalPromptJournal=oldRaw;updateControls();return;
                }
                previous.store = journal({storage,scope:Scope.account(document),section:'previous',key:oldKey});
                if (!previous.store.durable()) throw new Error('Previous settings journal unreadable');
                previous.pending = previous.store.pending();
                if (!migratePreviousDraft()) throw new Error('Previous draft could not be preserved');
                if (!previous.pending && previous.store.draft() && !previous.store.write(null,null)) throw new Error('Previous draft recovery could not finish');
            } catch {previous.blocked = true; previousStatus(t('globalSettings.upgradeBlocked'));}
            updateControls();
        }
        const reloadAction = name => [[t('globalSettings.reload'), () => reload(name)]];
        function fillFields(name, values) {
            for (const [key, id] of Object.entries(fields[name])) if (el(id)) el(id).value = values[key];
        }
        function acceptCatalog(values) {
            ++catalogGeneration;
            allPresets = values.PROMPT_PRESETS; defaultProjectPrompt = values.default_project_prompt; presetsAvailable = true;
            refreshPresetDropdowns();
        }
        function describeRuntime(name,runtime) {
            return t(name === 'general' ? 'globalSettings.serverRuntimeDescription' : 'globalSettings.translationRuntimeDescription',runtime);
        }
        function receipt(result, command) {
            if (result.success !== true || typeof result.replayed !== 'boolean' || result.operation_id !== command.operation_id || result.revision === command.revision || Object.keys(command.values).some(key => JSON.stringify(canonical(result.values[key])) !== JSON.stringify(canonical(command.values[key])))) throw new Error(t('globalSettings.unconfirmedSave'));
            return result;
        }
        function acceptOwnReceipt(result, command, owner) {
            // Only an idle, clean sibling that shared this exact command base may
            // follow this verified publication. A draft retains its original CAS.
            for (const [name,state] of Object.entries(states)) {
                if (name === owner || state.busy || state.pending || state.draft || state.blocked || state.snapshot?.revision !== command.revision) continue;
                state.snapshot = result;
                if (name === 'presets') renderPresetsManagementList();
                else fillFields(name,result.values);
                status(name,'',reloadAction(name),name === 'presets' ? null : result.runtime);
            }
        }
        async function retryPrevious() {
            if (!previous.pending || previous.blocked || previous.busy || Object.values(states).some(state => state.busy || state.pending || state.storageBlocked)) return;
            previous.busy = true; previous.failure = null; updateControls(); previousStatus(t('globalSettings.saving'));
            try {
                const command = previous.pending.command;
                if (!previous.store.write(previous.pending,previous.store.draft())) throw new Error(t('globalSettings.upgradeBlocked'));
                const result = receipt(checked(await api.request(endpoint,{method:'PATCH',json:command})),command);
                if (!migratePreviousDraft() || !previous.store.write(null,null)) throw new Error(t('globalSettings.upgradeBlocked'));
                previous.pending = null;
                acceptOwnReceipt(result,command,null);
                acceptCatalog(result.values);
                status('general',t('globalSettings.saved'),reloadAction('general'),result.runtime);
            } catch (error) {
                if (error.status && error.status < 500 && !error.uncertain) previous.blocked = true;
                previous.failure = error.message + t('globalSettings.uncertain');
            } finally {previous.busy = false; updateControls(); if (previous.pending) previousStatus(previous.failure || undefined);}
        }
        async function reloadPrevious() {
            if (!(previous.pending || previous.store?.draft()) || previous.busy || Object.values(states).some(state => state.busy || state.pending)) return;
            const pending = previous.pending;
            if (!await root.ScriptNekoDialogs.confirm(t('globalSettings.upgradeReloadConfirm')) || previous.pending !== pending || previous.busy || Object.values(states).some(state => state.busy || state.pending)) return;
            if (!migratePreviousDraft() || !previous.store.write(null,null)) {previousStatus(t('globalSettings.upgradeBlocked')); return;}
            previous.pending = null; previous.blocked = false;
            for (const name of ['general','translation']) states[name].snapshot = null;
            await Promise.allSettled([load('general'),load('translation')]);
            updateControls();
        }
        function pendingStatus(name, text) {
            status(name, text, [[t('globalSettings.retrySave'), () => send(name)], ...reloadAction(name)]);
        }
        async function load(name) {
            restoreOwners();
            const state = states[name];
            if (state.blocked || state.busy || state.snapshot) {controls(name); return;}
            const generation = state.generation = (state.generation || 0) + 1;
            state.busy = true; updateControls();
            status(name, t('common.loading'));
            try {
                const snapshot = checked(await api.request(endpoint));
                if (state.generation !== generation) return;
                state.snapshot = snapshot;
                if (name !== 'presets') fillFields(name,state.draft || state.pending?.command.values || previous.pending?.command.values || snapshot.values);
                else {
                    acceptCatalog(snapshot.values); renderPresetsManagementList();
                    if (state.pending?.editId) {
                        const preset = state.pending.command.values.PROMPT_PRESETS.find(p => p.id === state.pending.editId);
                        if (preset) showPreset(preset);
                    }
                    if (state.draft?.open) showPreset(state.draft);
                }
                if (state.pending) pendingStatus(name, t('globalSettings.unconfirmed'));
                else status(name, state.promptRecovered?t('v3.prompts.draftRecovered'):'', reloadAction(name), name !== 'presets' ? snapshot.runtime : null);
                if (name === 'general' && (previous.pending || previous.blocked)) previousStatus(previous.blocked ? t('globalSettings.upgradeBlocked') : undefined);
            } catch (error) {
                if (state.generation === generation) status(name, error.message, reloadAction(name));
            } finally {if (state.generation === generation) {state.busy = false; updateControls();}}
        }
        async function reload(name) {
            const state = states[name]; if (state.busy) return;
            if (!await root.ScriptNekoDialogs.confirm(t('globalSettings.reloadConfirm')) || state.busy) return;
            if (!persist(name,null,null)) return;
            state.pending = null; state.draft = null; state.blocked = false;
            state.snapshot = null;
            if (name === 'presets') closePresetForm();
            await load(name);
        }
        async function send(name) {
            const state = states[name];
            if (state.busy || state.blocked || !state.pending || otherWrite(name)) return;
            if (!persist(name)) return;
            state.busy = true; updateControls();
            status(name, t('globalSettings.saving'));
            try {
                const command = state.pending.command;
                const result = receipt(checked(await api.request(endpoint, {method:'PATCH', json:command})),command);
                const unchanged = matchesPending(name);
                const draft = unchanged ? null : captureDraft(name);
                if (name === 'presets' && draft?.open && !draft.id && state.pending.editId) draft.id = state.pending.editId;
                if (!persist(name,null,draft)) return;
                state.pending = null; state.draft = draft; state.snapshot = result;
                acceptOwnReceipt(result,command,name);
                if (name === 'presets' && draft?.open) el('preset-edit-id').value = draft.id;
                acceptCatalog(result.values);
                if (name === 'presets') {if (unchanged) closePresetForm(); renderPresetsManagementList();}
                status(name, t('globalSettings.saved'), reloadAction(name), name !== 'presets' ? result.runtime : null);
            } catch (error) {
                if (error.status && error.status < 500 && !error.uncertain) {
                    // Keep the journal and newer text until an explicit replacement.
                    state.blocked = true;
                    status(name, error.message + t('globalSettings.draftKept'), reloadAction(name));
                } else pendingStatus(name, error.message + t('globalSettings.uncertain'));
            } finally {
                state.busy = false; updateControls();
                const box = el(statuses[name]);
                if (el('settings-modal')?.classList.contains('active') && box?.closest('.settings-section')?.classList.contains('active')) box.scrollIntoView({block:'nearest'});
            }
        }
        function submit(name, values, editId = null) {
            const state = states[name];
            if (!state.snapshot || state.busy || state.pending || state.blocked || otherWrite(name)) return;
            state.draft = captureDraft(name);
            state.pending = freeze({kind:'global-settings',section:name,command:{revision:state.snapshot.revision, operation_id:api.operationId(), values:JSON.parse(JSON.stringify(values))}, editId});
            if (persist(name)) return send(name);
        }
        function openSettings() {
            if (el('settings-modal').dataset.v3Panel && document.body.dataset.v3Tab !== 'settings') {
                document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'settings'}})); return;
            }
            el('settings-modal').classList.add('active');
            root.I18N?.refresh().catch(() => {});
            if (el('language-select') && root.I18N) el('language-select').value = root.I18N.getLang();
            const reads = [];
            if (el('server-port')) reads.push(load('general'));
            if (el('settings-translation')?.classList.contains('active')) reads.push(loadTranslation());
            if (el('settings-spellcheck')?.classList.contains('active')) reads.push(root.ScriptNekoSpellingSettings?.get({api,document,t})?.load());
            loadTemplateData?.();
            return Promise.allSettled(reads);
        }
        function closeSettings() {
            el('plugin-config-dialog')?.classList.remove('active');
            if (el('settings-modal').dataset.v3Panel && document.body.dataset.v3Tab === 'settings') {
                document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'projects'}})); return;
            }
            el('settings-modal').classList.remove('active');
        }
        document.querySelectorAll('.sn-settings-link').forEach(link=>link.addEventListener('click',event=>{
            event.preventDefault();
            const destination=el(link.hash.slice(1));
            if(destination){destination.tabIndex=-1;destination.focus({preventScroll:true});destination.scrollIntoView({block:'center'});}
        }));
        function switchSettingsTab(event, tab) {
            const panel = el('settings-' + tab);
            const selected = document.querySelector('#settings-modal [data-global-settings-tab="' + tab + '"]');
            if (!panel || !selected) return;
            if (!['plugins','translation'].includes(tab)) el('plugin-config-dialog')?.classList.remove('active');
            document.querySelectorAll('#settings-modal [data-global-settings-tab]').forEach(button => {
                const active = button === selected;
                button.classList.toggle('active', active);
                button.setAttribute('aria-selected', String(active));
                button.tabIndex = active ? 0 : -1;
            });
            document.querySelectorAll('#settings-modal .settings-section').forEach(section => {
                section.classList.toggle('active', section === panel); section.hidden = section !== panel;
            });
            if (el('global-settings-section')) el('global-settings-section').value = tab;
            if (el('global-settings-section')?.getClientRects?.().length) el('global-settings-section').scrollIntoView?.({block:'center'});
            if (tab === 'users') loadUsersTab?.();
            if (tab === 'general' && el('server-port')) return load('general');
            if (tab === 'translation') return loadTranslation();
            if (tab === 'plugins') root.loadPluginSettings?.();
            if (tab === 'appearance') root.loadAppearanceSettings?.();
            if (tab === 'spellcheck') return root.ScriptNekoSpellingSettings?.get({api,document,t})?.load().catch(()=>{});
            if (tab === 'mcp') return root.ScriptNekoMcpSettings?.load();
            if (tab === 'diagnostics') return root.ScriptNekoSupportDiagnostics?.load();
        }
        document.querySelectorAll('#settings-modal [data-global-settings-tab]').forEach(button => button.addEventListener('keydown', event => {
            const tabs = [...document.querySelectorAll('#settings-modal [data-global-settings-tab]')];
            const index = tabs.indexOf(button);
            const next = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1)
                : ['ArrowRight', 'ArrowDown'].includes(event.key) ? tabs[(index + 1) % tabs.length]
                : ['ArrowLeft', 'ArrowUp'].includes(event.key) ? tabs[(index + tabs.length - 1) % tabs.length] : null;
            if (!next) return;
            event.preventDefault(); switchSettingsTab(event, next.dataset.globalSettingsTab); next.focus();
        }));
        function loadTranslation() {
            const reads = [load('translation'),load('presets'),root.ScriptNekoAiAssistantSettings?.load()];
            root.loadPluginSettings?.();
            return Promise.allSettled(reads);
        }
        function switchTranslationSettingsTab(event, tab) {
            const buttons = [...document.querySelectorAll('#settings-translation [data-global-translation-tab]')];
            const selected = buttons.find(button => button.dataset.globalTranslationTab === tab);
            if (!selected) return;
            if (tab !== 'providers') el('plugin-config-dialog')?.classList.remove('active');
            buttons.forEach(button => {
                const active = button === selected;
                button.classList.toggle('active',active); button.setAttribute('aria-selected',String(active)); button.tabIndex = active ? 0 : -1;
            });
            document.querySelectorAll('#settings-translation [data-global-translation-panel]').forEach(panel => {
                const active = panel.dataset.globalTranslationPanel === tab;
                panel.hidden = !active; panel.classList.toggle('active',active);
            });
            if (tab === 'ai-assistant') return root.ScriptNekoAiAssistantSettings?.load();
        }
        document.querySelectorAll('#settings-translation [data-global-translation-tab]').forEach(button => button.addEventListener('keydown',event => {
            const tabs = [...document.querySelectorAll('#settings-translation [data-global-translation-tab]')], index = tabs.indexOf(button);
            const next = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1)
                : ['ArrowRight','ArrowDown'].includes(event.key) ? tabs[(index + 1) % tabs.length]
                : ['ArrowLeft','ArrowUp'].includes(event.key) ? tabs[(index + tabs.length - 1) % tabs.length] : null;
            if (!next) return;
            event.preventDefault(); switchTranslationSettingsTab(event,next.dataset.globalTranslationTab); next.focus();
        }));
        async function loadPromptPresets() {
            const generation = ++catalogGeneration;
            try {
                const result = checked(await api.request(endpoint));
                if (generation === catalogGeneration) {allPresets = result.values.PROMPT_PRESETS; defaultProjectPrompt = result.values.default_project_prompt; presetsAvailable = true;}
            } catch {
                if (generation === catalogGeneration) presetsAvailable = false;
            }
            refreshPresetDropdowns(); return presetsAvailable ? allPresets : [];
        }
        function loadPresetsTab() {return load('presets');}
        function renderPresetsManagementList() {
            const list = el('presets-management-list'); if (!list) return;
            list.replaceChildren();
            // The management list belongs to its snapshot, not a wizard's later read.
            const presets = states.presets.snapshot?.values.PROMPT_PRESETS || [];
            if (!presets.length) {const empty = document.createElement('p'); empty.className = 'sn-settings-card sn-settings-empty'; empty.textContent = t('presets.empty'); list.append(empty);}
            for (const preset of presets) {
                const row = document.createElement('section'); row.className = 'sn-settings-card sn-settings-preset-card';
                const name = document.createElement('h3'); name.textContent = preset.name;
                const preview = document.createElement('p'); preview.className = 'sn-settings-preset-copy'; preview.textContent = preset.prompt;
                const actions = document.createElement('div'); actions.className = 'sn-settings-actions';
                row.append(name, preview, actions);
                for (const [label, action] of [[t('globalSettings.edit'), () => openPresetForm(preset.id)], [t('globalSettings.delete'), () => deletePreset(preset.id)]]) {
                    const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-secondary btn-sm';
                    button.textContent = label; button.addEventListener('click', action); actions.append(button);
                }
                list.append(row);
            }
            controls('presets');
        }
        function showPreset(preset) {
            el('presets-list-view').style.display = 'none'; el('presets-form-view').style.display = 'block';
            el('preset-edit-id').value = preset?.id || ''; el('preset-name').value = preset?.name || ''; el('preset-prompt').value = preset?.prompt || '';
        }
        function openPresetForm(id) {
            const state = states.presets;
            if (!state.snapshot || state.busy || state.pending || state.blocked) return;
            showPreset(state.snapshot.values.PROMPT_PRESETS.find(p => p.id === id));
            el('presets-form-view')?.scrollIntoView?.({block:'start'});
            el('preset-name')?.focus?.({preventScroll:true});
        }
        function closePresetForm() {
            if (!el('presets-form-view')) return;
            el('presets-form-view').style.display = 'none'; el('presets-list-view').style.display = 'block';
        }
        function savePreset() {
            const state = states.presets; if (!state.snapshot) return;
            const name = el('preset-name').value.trim();
            if (!name) {status('presets', t('presets.nameRequired')); return;}
            const id = el('preset-edit-id').value || api.operationId();
            const preset = {id, name, prompt:el('preset-prompt').value};
            const presets = state.snapshot.values.PROMPT_PRESETS;
            return submit('presets', {PROMPT_PRESETS:presets.some(p => p.id === id) ? presets.map(p => p.id === id ? preset : p) : [...presets, preset]}, id);
        }
        async function deletePreset(id) {
            const presets = states.presets.snapshot?.values.PROMPT_PRESETS;
            const preset = presets?.find(p => p.id === id);
            if (preset && await root.ScriptNekoDialogs.confirm(t('presets.deleteConfirm').replace('{name}', preset.name),{tone:'danger'}) && presets===states.presets.snapshot?.values.PROMPT_PRESETS) return submit('presets', {PROMPT_PRESETS:presets.filter(p => p.id !== id)});
        }
        function populatePresetSelect(select) {
            if (!select) return;
            const current = select.value; select.replaceChildren();
            const add = (value, label) => {const option = document.createElement('option'); option.value = value; option.textContent = label; select.append(option);};
            add('', presetsAvailable ? t('presets.selectPlaceholder') : t('globalSettings.presetsUnavailable'));
            add('global:instructions',t('v3.config.globalInstructions'));
            if (presetsAvailable) {
                for (const preset of allPresets) add('preset:' + preset.id, preset.name);
            }
            select.value = current === 'global:instructions' || presetsAvailable && allPresets.some(preset => 'preset:' + preset.id === current) ? current : '';
        }
        function refreshPresetDropdowns() {populatePresetSelect(el('np-preset-select'));}
        function applyWizardPreset() {
            const selected = el('np-preset-select')?.value;
            const prompt = selected === 'global:instructions' ? defaultProjectPrompt
                : presetsAvailable ? allPresets.find(p => 'preset:' + p.id === selected)?.prompt : null;
            if (typeof prompt === 'string') el('np-prompt').value = prompt;
            else if (selected) root.alert(t('globalSettings.presetsUnavailable'));
        }
        function saveFields(name,event) {
            event.preventDefault();
            const values = {};
            for (const [key, id] of Object.entries(fields[name])) {
                if (!el(id)) continue;
                if (!el(id).reportValidity() || (!['technical_prompt','default_project_prompt'].includes(key) && el(id).value === '')) return;
                values[key] = ['technical_prompt','default_project_prompt'].includes(key) ? el(id).value : Number(el(id).value);
            }
            return submit(name, values);
        }
        const saveSettings = event => saveFields('general',event);
        const saveTranslationSettings = event => saveFields('translation',event);
        document.addEventListener('i18n:changed',()=>{refreshDynamicLabels?.();refreshPresetDropdowns();renderPresetsManagementList();});
        return Object.freeze({openSettings, closeSettings, switchSettingsTab, switchTranslationSettingsTab,
            loadPromptPresets, loadPresetsTab, renderPresetsManagementList, openPresetForm,
            closePresetForm, savePreset, deletePreset, refreshPresetDropdowns,
            applyWizardPreset, saveSettings, saveTranslationSettings});
    }
    root.ScriptNekoGlobalSettings = createController;
    if (typeof module !== 'undefined') module.exports = {createPendingStore,createController};
})(globalThis);
