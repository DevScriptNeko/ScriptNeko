/* Settings owns policy CAS attempts and info drafts. Started commands settle independently of views. */
(function(root) {
    'use strict';
    /** Only a complete, project-bound authoritative receipt can change graphics access.
     * @param {unknown} value @param {string} projectId
     * @returns {value is import('../docs/editor-project-settings').FeatureSnapshot} */
    function validFeatureSnapshot(value,projectId) {
        if(!value || typeof value!=='object' || Array.isArray(value))return false;
        const result=/** @type {Record<string,unknown>} */(value);
        return /^[a-f0-9]{32}$/.test(projectId) && result.success===true && result.project_id===projectId &&
            typeof result.revision==='string' && /^[a-f0-9]{64}$/.test(result.revision) &&
            ['allow_chat','allow_user_uploads','stats_public','allow_graphics','graphics_available'].every(key=>typeof result[key]==='boolean') &&
            (result.graphics_available!==true || result.allow_graphics===true);
    }
    /** @param {unknown} value @param {string} projectId */
    function graphicsAvailabilityChange(value,projectId) {
        return validFeatureSnapshot(value,projectId)?Object.freeze({project_id:projectId,revision:value.revision,enabled:value.graphics_available}):null;
    }
    /** @typedef {import('../docs/editor-project-settings.d.ts').SettingsResult} Result */
    /** @param {import('../docs/editor-project-settings.d.ts').SettingsPorts} ports
     * @returns {import('../docs/editor-project-settings.d.ts').ProjectSettingsController} */
    function create(ports) {
        const {document,window,t,toast} = ports;
        const modalLife = ports.createLifetime(), infoLife = ports.createLifetime(), sidebarLife = ports.createLifetime();
        let opened = false, modalGeneration = 0, formVersion = 0, moduleAccessStale = false;
        // This marker belongs to the page, not the suspended settings view.
        /** @param {Event} event */const authorityChanged=event=>{if(event instanceof window.CustomEvent && event.detail?.project_id===ports.projectId)moduleAccessStale=true;};
        document.addEventListener('module-access:stale',authorityChanged);
        let settingsSection = 'general', presentationMounted = false;
        const notesAllowed=()=>ports.canUseNotes?.()!==false;
        /** @returns {HTMLButtonElement[]} */
        function sectionTabs() {
            return [...document.querySelectorAll('#settings-modal [data-project-settings-tab]')]
                .filter(/** @returns {node is HTMLButtonElement} */ node => node instanceof window.HTMLButtonElement && !node.hidden);
        }
        /** Visibility belongs to the presenter; configuration drafts and CAS owners stay mounted.
         * @param {string} section */
        function selectSection(section) {
            const tabs = sectionTabs();
            if (!tabs.some(tab => tab.dataset.projectSettingsTab === section)) return;
            settingsSection = section;
            for (const tab of tabs) {
                const selected = tab.dataset.projectSettingsTab === section;
                tab.classList.toggle('active',selected);
                tab.setAttribute('aria-selected',String(selected));
                tab.tabIndex = selected ? 0 : -1;
            }
            document.querySelectorAll('#settings-modal [data-project-settings-section]').forEach(node => {
                if (!(node instanceof window.HTMLElement)) return;
                const visible = (node.dataset.projectSettingsSection || '').split(' ').includes(section);
                node.hidden = !visible;
                if (node.classList.contains('settings-pane')) node.classList.toggle('active',visible);
            });
            const configuration=document.getElementById('v3-project-configuration');if(configuration)configuration.dataset.snSection=section;
            const chooser=document.getElementById('project-settings-section-select');if(chooser instanceof window.HTMLSelectElement)chooser.value=section;
        }
        function mountPresentation() {
            if (presentationMounted || !modalLife.current()) return;
            if(!notesAllowed()){
                for(const id of ['project-settings-tab-info','settings-pane-info','sidebar-info-wrap'])document.getElementById(id)?.setAttribute('hidden','');
                document.querySelector('#project-settings-section-select option[value="info"]')?.setAttribute('hidden','');
                if(settingsSection==='info')settingsSection='general';
            }
            const navigation = document.querySelector('#settings-modal .v3-settings-tabs');
            if (!navigation) return;
            presentationMounted = true;
            modalLife.own(() => {presentationMounted = false;});
            modalLife.listen(document,'project:sharing-changed',event=>{
                if(!opened || !(event instanceof window.CustomEvent) || event.detail?.projectId!==ports.projectId)return;
                void access.load(true);void sharing.refresh();observeTunnel();
            });
            modalLife.listen(navigation,'keydown',event => {
                if (!(event instanceof window.KeyboardEvent) || !(event.target instanceof window.HTMLElement)) return;
                const tabs = sectionTabs(), selected = event.target.closest('[data-project-settings-tab]');
                const index = tabs.findIndex(tab => tab === selected);
                if (index < 0) return;
                let destination = index;
                if (event.key === 'ArrowRight') destination = (index + 1) % tabs.length;
                else if (event.key === 'ArrowLeft') destination = (index + tabs.length - 1) % tabs.length;
                else if (event.key === 'Home') destination = 0;
                else if (event.key === 'End') destination = tabs.length - 1;
                else return;
                event.preventDefault();
                const tab = tabs[destination];
                switchTab(tab,tab.dataset.projectSettingsTab || 'general');
                tab.focus({preventScroll:true});
                tab.scrollIntoView({block:'nearest',inline:'nearest'});
            });
            const form = document.getElementById('v3-config-form');
            if (form) modalLife.listen(form,'invalid',event => {
                // Native required-field validation must reveal its real control,
                // including when Save was pressed from another configuration section.
                if (!(event.target instanceof window.HTMLElement)) return;
                const pane = event.target.closest('[data-project-settings-section]');
                if (pane instanceof window.HTMLElement) selectSection((pane.dataset.projectSettingsSection || '').split(' ')[0]);
            },true);
            const chooser=document.getElementById('project-settings-section-select');
            if(chooser instanceof window.HTMLSelectElement)modalLife.listen(chooser,'change',()=>switchTab(chooser,chooser.value));
            const bulk=document.getElementById('settings-pane-bulk');
            if(bulk)modalLife.listen(bulk,'click',event=>{
                const target=event.target instanceof window.HTMLElement?event.target.closest('[data-settings-tool]'):null;if(!(target instanceof window.HTMLButtonElement))return;
                bulk.querySelectorAll('[data-settings-tool]').forEach(button=>{if(!(button instanceof window.HTMLElement))return;const selected=button === target;button.setAttribute('aria-pressed',String(selected));button.classList.toggle('is-selected',selected);});
                bulk.querySelectorAll('[data-settings-tool-pane]').forEach(pane=>{if(pane instanceof window.HTMLElement)pane.hidden=pane.dataset.settingsToolPane !== target.dataset.settingsTool;});
            });
            const info=document.getElementById('project-info-ta');if(info)modalLife.listen(info,'input',renderInfoPreview);
            selectSection(settingsSection);
        }
        /** @param {string} id */
        function element(id) {const node = document.getElementById(id); if (!node) throw new Error('Missing project setting: '+id); return node;}
        /** @param {string} id */ const field = id => /** @type {HTMLInputElement} */ (element(id));
        const infoField = () => /** @type {HTMLTextAreaElement} */ (element('project-info-ta'));
        function renderInfoPreview() {const preview=document.getElementById('project-info-preview');if(preview)preview.textContent=infoField().value;}
        /** @param {Result} result */ const validRevision = result => result.success && typeof result.revision === 'string' && /^[a-f0-9]{64}$/.test(result.revision);
        /** @param {unknown} error */ const errorText = error => error instanceof Error ? error.message : t('common.networkError');
        /** @returns {Result} */ const networkFailure = () => ({success:false,uncertain:true,error:t('common.networkError')});
        /** @param {EventTarget} target @param {() => void} action @param {import('../docs/editor-runtime.d.ts').EditorLifetime} life */
        function click(target,action,life) {const current = life.ticket(); return life.listen(target,'click',() => {if (current() && opened) action();});}

        /** The shared helper is restricted to these two atomic desired-state policy forms.
         * @param {'/features'|'/guest-access'} path
         * @param {ReadonlyArray<readonly [import('../docs/editor-project-settings.d.ts').PolicyField,string]>} fields
         * @param {string} statusId @param {(snapshot:Result) => void} extraRender */
        function policy(path,fields,statusId,extraRender) {
            const life = ports.createLifetime(); let generation = 0;
            /** @type {Readonly<Result>|null} */ let snapshot = null;
            /** @type {Readonly<Record<string,unknown>>|null} */ let attempt = null;
            /** @type {Promise<Result>|null} */ let pending = null;
            /** @type {Result|null} */ let lastResult = null;
            /** @type {{body:Readonly<Record<string,unknown>>,form:number}|null} */ let completed = null;
            /** @type {Array<() => void>} */ const actions = [];
            const guest = path === '/guest-access';
            function status() {
                let node = document.getElementById(statusId);
                if (!node) {
                    node = document.createElement('div'); node.id = statusId; node.setAttribute('role','status');
                    if (guest) element('guest-password-status').before(node);
                    else field('stats-public-toggle').closest('label')?.before(node);
                }
                return node;
            }
            function clearActions() {for (const release of actions.splice(0)) release();}
            function busy() {
                if (!life.current() || !opened) return;
                for (const [,id] of fields) field(id).disabled = !!pending || !snapshot;
                if (guest) document.querySelectorAll('[onclick="ScriptNekoEditor.actions.setGuestPassword()"], [onclick="ScriptNekoEditor.actions.clearGuestPassword()"]')
                    .forEach(node => {if (node instanceof window.HTMLButtonElement) node.disabled = !!pending || !snapshot;});
            }
            /** @param {Result} result @returns {Result} */
            function validate(result) {
                if (typeof result.success !== 'boolean' || (result.success && (!validRevision(result) || !fields.every(([name]) => typeof result[name] === 'boolean') || (guest && typeof result.has_password !== 'boolean') || (!guest && !validFeatureSnapshot(result,ports.projectId))))) {
                    return {success:false,uncertain:true,error:t('editor.settingsInvalidAcknowledgement')};
                }
                return result;
            }
            /** @param {Result} result @param {() => Promise<void>} retry */
            function failure(result,retry) {
                clearActions(); const node = status(); node.replaceChildren(document.createTextNode(result.error || t(guest ? 'editor.accessLoadFailed' : 'editor.featuresLoadFailed')));
                for (const [label,action] of /** @type {Array<[string,()=>Promise<void>]>} */ ([[t('editor.groupRetry'),retry],[t('editor.settingsReload'),() => load(true)]])) {
                    const button = document.createElement('button'); button.className = 'btn-editor'; button.textContent = label;
                    actions.push(click(button,() => {button.disabled = true; void action();},life)); node.append(button);
                }
            }
            /** @param {Readonly<Result>} result */
            function render(result) {for (const [name,id] of fields) field(id).checked = result[name] === true; extraRender(result);}
            function settleCompleted() {
                if (!completed || !opened || !life.current()) return;
                const password = document.getElementById('guest-password-input');
                if (guest && completed.form === formVersion && password instanceof window.HTMLInputElement &&
                    Object.hasOwn(completed.body,'password') && password.value === completed.body.password) password.value = '';
                completed = null;
            }
            /** @param {boolean} [explicit] */
            async function load(explicit = false) {
                if (!life.current() || !opened) return;
                const current = life.ticket(), owner = ++generation; snapshot = null; busy(); clearActions();
                status().textContent = t(guest ? 'editor.accessLoading' : 'editor.featuresLoading');
                if (pending) await pending;
                if (!current() || !opened || owner !== generation) return;
                settleCompleted();
                if (explicit) {attempt = null; lastResult = null;}
                const result = validate(await ports.request(path));
                if (!current() || !opened || owner !== generation) return;
                if (attempt && lastResult && !lastResult.success) {
                    failure(lastResult,lastResult.code === 'conflict' ? () => load(true) : () => save(attempt)); busy(); return;
                }
                if (result.success) {snapshot = Object.freeze({...result}); render(snapshot); status().replaceChildren();}
                else failure(result,() => load(true));
                busy();
            }
            /** @param {Readonly<Record<string,unknown>>|null} [body] */
            async function save(body = null) {
                if (!life.current() || !opened || pending || (!body && !snapshot)) return;
                body ||= Object.freeze({revision:snapshot?.revision,...Object.fromEntries(fields.map(([name,id]) => [name,field(id).checked]))});
                attempt = body; const submitted = body, current = life.ticket(), owner = ++generation, form = formVersion;
                pending = ports.request(path,'PATCH',submitted).then(validate).catch(networkFailure)
                    .then(result => {pending = null; lastResult = result; if (result.success) {snapshot = Object.freeze({...result}); attempt = null; completed = {body:submitted,form};} else snapshot = null; return result;});
                busy(); clearActions(); status().textContent = t(guest ? 'editor.accessSaving' : 'editor.featuresSaving');
                const result = await pending;
                if (!current() || !opened) return;
                if (owner !== generation) {void load(); return;}
                finish(result,submitted);
            }
            /** @param {Result} result @param {Readonly<Record<string,unknown>>} submitted */
            function finish(result,submitted) {
                if (!life.current() || !opened) return;
                if (result.success) {
                    render(result); status().replaceChildren();
                    settleCompleted();
                    toast(t(guest ? 'editor.accessSaved' : 'editor.featuresSaved'),'ok');
                } else failure(result,result.code === 'conflict' ? () => load(true) : () => save(submitted));
                busy();
            }
            /** @param {string} password */
            async function password(password) {
                if (!snapshot) return;
                await save(Object.freeze({revision:snapshot.revision,...Object.fromEntries(fields.map(([name,id]) => [name,field(id).checked])),password}));
            }
            function invalidate() {++generation; clearActions();}
            function suspend() {invalidate(); life.suspend();}
            function resume() {
                if (life.current()) return; life.resume();
                if (!opened) return;
                void load();
            }
            function dispose() {invalidate(); life.dispose(); if (!pending) attempt = null; snapshot = null;}
            return {load,save,password,invalidate,suspend,resume,dispose};
        }
        const features = policy('/features',[['allow_chat','chat-enabled-toggle'],['allow_user_uploads','user-uploads-toggle'],['stats_public','stats-public-toggle'],['allow_graphics','graphics-enabled-toggle']], 'project-features-status',snapshot => {
            const change=graphicsAvailabilityChange(snapshot,ports.projectId);if(!moduleAccessStale && change)document.dispatchEvent(new window.CustomEvent('project:graphics-enabled-changed',{detail:change}));
        });
        const access = policy('/guest-access',[['allow_guest_edit','guest-edit-toggle'],['download_allow_user','download-allow-user-toggle'],['download_allow_guest','download-allow-guest-toggle']], 'guest-access-status',snapshot => {
            element('guest-password-status').textContent = t(snapshot.has_password ? 'editor.guestPasswordProtected' : 'editor.guestNoPassword');
            void sharing.refresh();
        });
        const sharing = ScriptNekoProjectLinkSettings.create({document,window,t,projectId:ports.projectId,
            createLifetime:ports.createLifetime,format:ports.format,confirm:ports.confirm,policyChanged:()=>{void access.load();},
            client:ScriptNekoProjectLinks.createClient({request:(path,options)=>window.scriptNekoApi.request(path,options),origin:window.location.origin,t})});

        let infoGeneration = 0, sidebarGeneration = 0, infoReady = false;
        /** @type {string|null} */ let infoRevision = null;
        let infoCanonicalText = '';
        /** @type {Readonly<{info_text:string,revision:string}>|null} */ let infoAttempt = null;
        /** @type {Promise<Result>|null} */ let infoPending = null;
        /** @type {Result|null} */ let infoLastResult = null;
        /** @type {Array<() => void>} */ const infoActions = [];
        function infoBusy() {
            if (!infoLife.current() || !opened) return;
            const pane = element('settings-pane-info'); pane.setAttribute('aria-busy',String(!infoReady || !!infoPending));
            pane.querySelectorAll('textarea,button').forEach(node => {
                // An acknowledged command can settle while the user writes the next draft.
                if (node instanceof window.HTMLTextAreaElement) node.disabled = !infoReady;
                else if (node instanceof window.HTMLButtonElement) node.disabled = !infoReady || !!infoPending;
            });
        }
        /** @param {string} text @param {boolean} [retry] @param {boolean} [reload] */
        function infoMessage(text,retry = false,reload = false) {
            for (const release of infoActions.splice(0)) release(); const status = element('project-info-status'); status.setAttribute('role','status'); status.replaceChildren(document.createTextNode(text));
            if (retry) {const button = document.createElement('button'); button.className = 'btn-editor'; button.textContent = reload ? t('editor.infoReload') : t('editor.groupRetry'); infoActions.push(click(button,() => void loadInfo(false),infoLife)); status.append(button);}
        }
        function holdInfoFocus() {
            const pane = element('settings-pane-info'), focused = document.activeElement;
            if (!(focused instanceof window.HTMLElement) || !pane.contains(focused)) return /** @param {HTMLElement|null} _fallback */ (_fallback) => {};
            pane.tabIndex = -1; pane.focus({preventScroll:true});
            /** @param {HTMLElement|null} fallback */
            return fallback => {if (document.activeElement !== pane || !pane.getClientRects().length) return; const disabled = (focused instanceof window.HTMLButtonElement || focused instanceof window.HTMLTextAreaElement) && focused.disabled; (focused.isConnected && !disabled && focused !== pane ? focused : fallback)?.focus({preventScroll:true});};
        }
        /** @param {Result} result @returns {Result} */
        function validateInfo(result) {return typeof result.success !== 'boolean' || (result.success && (!validRevision(result) || typeof result.info_text !== 'string')) ? {success:false,uncertain:true,error:t('editor.infoInvalidAcknowledgement')} : result;}
        /** @param {boolean} preserveDraft */
        async function loadInfo(preserveDraft) {
            if (!infoLife.current() || !opened || !notesAllowed()) return;
            const current = infoLife.ticket(), owner = ++infoGeneration, restoreFocus = holdInfoFocus();
            const text = infoField().value, dirty = preserveDraft && (text !== infoCanonicalText || !!infoAttempt), originalRevision = infoRevision;
            infoReady = false; infoBusy(); infoMessage('…');
            const held = infoPending ? await infoPending : null;
            if (!current() || !opened || owner !== infoGeneration) return;
            const result = validateInfo(await ports.request('/info'));
            if (!current() || !opened || owner !== infoGeneration) return;
            if (!result.success) {infoMessage(result.error || t('common.error'),true); restoreFocus(element('project-info-status').querySelector('button')); return;}
            if (dirty && (text !== infoCanonicalText || infoAttempt)) {infoField().value = text; infoRevision = held?.success ? infoRevision : originalRevision;}
            else {infoField().value = result.info_text || ''; infoRevision = result.revision || null; infoCanonicalText = result.info_text || ''; infoAttempt = null;}
            infoReady = !!infoRevision; infoBusy();renderInfoPreview();
            infoMessage(dirty && infoAttempt && infoLastResult && !infoLastResult.success ? (infoLastResult.error || t('common.error')) : '',
                !!(dirty && infoAttempt && infoLastResult?.code === 'conflict'),true); restoreFocus(infoField());
        }
        async function saveInfo() {
            if (!infoLife.current() || !opened || !infoReady || !infoRevision || infoPending || !notesAllowed()) return;
            const current = infoLife.ticket(), owner = infoGeneration, text = infoField().value, restoreFocus = holdInfoFocus();
            if (!infoAttempt || infoAttempt.info_text !== text) infoAttempt = Object.freeze({info_text:text,revision:infoRevision});
            const submitted = infoAttempt; ++sidebarGeneration;
            const pending = ports.request('/info','PATCH',submitted).then(validateInfo).catch(networkFailure).then(result => {
                infoPending = null; infoLastResult = result;
                if (result.success) {
                    // Adopt normalization only for this opening's unchanged submitted intent.
                    // A newer draft uses the confirmed revision without losing its own text.
                    if (current() && opened && owner === infoGeneration && infoField().value === submitted.info_text) {
                        infoField().value = result.info_text || '';renderInfoPreview();
                    }
                    infoRevision = result.revision || null; infoCanonicalText = result.info_text || ''; infoAttempt = null;
                }
                return result;
            });
            infoPending = pending; infoBusy(); infoMessage('…');
            const result = await pending;
            if (!current() || !opened) return;
            if (owner === infoGeneration) {
                infoBusy();
                const successKey = infoField().value === infoCanonicalText ? 'editor.notesSaved' : 'review.remainingDrafts';
                infoMessage(result.success ? t(successKey) : (result.error || t('common.error')),result.code === 'conflict',true); restoreFocus(infoField());
            }
            if (result.success) await loadSidebar();
        }
        async function loadSidebar() {
            if (!sidebarLife.current() || !notesAllowed()) return;
            const current = sidebarLife.ticket(), generation = ++sidebarGeneration, result = validateInfo(await ports.request('/info'));
            if (!current() || generation !== sidebarGeneration || infoPending || !result.success) return;
            const body = element('sidebar-info-body'); body.textContent = result.info_text || ''; element('sidebar-info-wrap').style.display = result.info_text ? '' : 'none';
            const collapsed = ports.readPreference('editor_info_collapsed') === '1'; body.style.display = collapsed ? 'none' : ''; element('sidebar-info-chevron').style.transform = collapsed ? 'rotate(-90deg)' : '';
        }
        function toggleSidebar() {
            if (!sidebarLife.current() || !notesAllowed()) return;
            const body = element('sidebar-info-body'), collapsed = body.style.display === 'none'; body.style.display = collapsed ? '' : 'none'; element('sidebar-info-chevron').style.transform = collapsed ? '' : 'rotate(-90deg)'; ports.writePreference('editor_info_collapsed',collapsed ? '0' : '1');
        }

        /** @type {(() => void)|null} */ let tunnelPoll = null;
        /** @type {Promise<{state:import('../docs/editor-project-settings.d.ts').TunnelState|null,unavailable?:boolean}>|null} */ let tunnelPending = null;
        let tunnelStatus = 'stopped';
        function stopTunnelPoll() {tunnelPoll?.(); tunnelPoll = null;}
        /** @param {{state:import('../docs/editor-project-settings.d.ts').TunnelState|null,unavailable?:boolean}} response */
        function renderTunnel(response) {
            if (!modalLife.current() || !opened) return;
            if (response.unavailable) {document.getElementById('editor-public-link-section')?.setAttribute('hidden',''); stopTunnelPoll(); return;}
            const data = response.state, button = document.getElementById('btn-tunnel-toggle'); if (!data || !button) return;
            sharing.tunnelChanged(data);
            tunnelStatus = data.status; const status = element('tunnel-status'), row = element('tunnel-link-row'), link = field('tunnel-link-input');
            if (data.status === 'running' && data.url) {button.textContent = t('editor.tunnelStop'); status.textContent = t('editor.tunnelActive'); row.style.display = 'flex'; link.value = data.url.replace(/\/$/,'')+'/editor/'+encodeURIComponent(ports.folder)+'/?project_id='+encodeURIComponent(ports.projectId); stopTunnelPoll();}
            else if (data.status === 'starting') {button.textContent = t('editor.tunnelStop'); status.textContent = t('editor.tunnelStarting'); row.style.display = 'none'; if (!tunnelPoll) tunnelPoll = modalLife.interval(() => void pollTunnel(),1500);}
            else {button.textContent = t('editor.tunnelStart'); status.textContent = data.status === 'error' ? t('editor.tunnelError')+(data.error || '') : ''; row.style.display = 'none'; stopTunnelPoll();}
        }
        async function pollTunnel() {
            if (!modalLife.current() || !opened || !document.getElementById('btn-tunnel-toggle') || tunnelPending) return;
            const current = modalLife.ticket(), owner = modalGeneration;
            const pending = ports.tunnel('status').catch(error => ({state:{status:'error',error:errorText(error)}})); tunnelPending = pending;
            const response = await pending; if (tunnelPending === pending) tunnelPending = null;
            if (current() && opened && owner === modalGeneration) renderTunnel(response);
        }
        async function toggleTunnel() {
            if (!modalLife.current() || !opened || tunnelPending) return;
            const button = document.getElementById('btn-tunnel-toggle'); if (!(button instanceof window.HTMLButtonElement)) return;
            const current = modalLife.ticket(), owner = modalGeneration; button.disabled = true;
            const pending = ports.tunnel(['running','starting'].includes(tunnelStatus) ? 'stop' : 'start').catch(error => ({state:{status:'error',error:errorText(error)}})); tunnelPending = pending;
            const response = await pending; if (tunnelPending === pending) tunnelPending = null;
            if (current() && opened && owner === modalGeneration) {button.disabled = false; renderTunnel(response);}
        }
        function copyTunnelLink() {
            if (!modalLife.current() || !opened) return;
            const link = field('tunnel-link-input'); if (!link.value) return; link.select(); const current = modalLife.ticket();
            if (window.navigator.clipboard?.writeText) void window.navigator.clipboard.writeText(link.value).catch(() => {if (current()) document.execCommand('copy');});
            else document.execCommand('copy');
        }
        function observeTunnel() {
            if (!tunnelPending) {void pollTunnel(); return;}
            const current = modalLife.ticket(), owner = modalGeneration;
            void tunnelPending.then(() => {if (current() && opened && owner === modalGeneration) {const button = document.getElementById('btn-tunnel-toggle'); if (button instanceof window.HTMLButtonElement) button.disabled = false; void pollTunnel();}});
        }
        function open() {
            if (!modalLife.current() || !ports.isAdmin) return;
            if (element('settings-modal').dataset.v3Panel && document.body.dataset.v3Tab !== 'settings') {
                document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'settings'}})); return;
            }
            opened = true; ++modalGeneration; ++formVersion; ports.prepareBatch(); ports.invalidateGroups();
            selectSection(settingsSection);
            if (element('settings-pane-groups').classList.contains('active')) void ports.loadGroups();
            element('settings-modal').style.display = 'flex'; sharing.open(); void access.load(); void features.load(); void loadInfo(!!element('settings-modal').dataset.v3Panel); observeTunnel();
        }
        function close() {
            if (element('settings-modal').dataset.v3Panel && document.body.dataset.v3Tab === 'settings') {
                document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'editor'}})); return;
            }
            opened = false; ++modalGeneration; ++infoGeneration; sharing.close(); features.invalidate(); access.invalidate(); stopTunnelPoll();
            ports.closeBatch(); ports.invalidateGroups();
            if (modalLife.current()) element('settings-modal').style.display = 'none';
        }
        /** @param {HTMLElement} target @param {string} tab */
        function switchTab(target,tab) {
            if (!modalLife.current() || (!opened && document.body.dataset.v3Tab !== 'settings')) return;
            if (!sectionTabs().some(button => button.dataset.projectSettingsTab === tab)) return;
            if (ports.isAdmin) ports.invalidateGroups();
            selectSection(tab);
            if (ports.isAdmin && tab === 'tools') void ports.loadGroups();
        }
        async function setPassword() {const input = field('guest-password-input'), password = input.value; if (!password) {toast(t('editor.guestPasswordRequired'),'err'); return;} if (Array.from(password).length < 15 || Array.from(password).length > 1024) {toast(t('editor.guestPasswordLength'),'err'); return;} await access.password(password);}
        async function clearPassword() {await access.password('');}
        function start() {mountPresentation(); sharing.start(); void loadSidebar();
            const toggle=document.getElementById('graphics-enabled-toggle');
            if(toggle)modalLife.listen(toggle,'change',()=>void features.save());
        }
        function suspend() {++modalGeneration; ++infoGeneration; ++sidebarGeneration; stopTunnelPoll(); sharing.suspend(); modalLife.suspend(); infoLife.suspend(); sidebarLife.suspend(); features.suspend(); access.suspend();}
        function resume() {
            if (modalLife.current()) return;
            modalLife.resume(); infoLife.resume(); sidebarLife.resume(); features.resume(); access.resume(); sharing.resume();
            mountPresentation();
            void loadSidebar();
            if (opened) {void loadInfo(true); observeTunnel();}
        }
        function dispose() {moduleAccessStale=true;document.removeEventListener('module-access:stale',authorityChanged);opened = false; ++modalGeneration; ++infoGeneration; ++sidebarGeneration; stopTunnelPoll(); sharing.dispose(); modalLife.dispose(); infoLife.dispose(); sidebarLife.dispose(); features.dispose(); access.dispose(); if (!infoPending) infoAttempt = null; for (const release of infoActions.splice(0)) release();}
        return Object.freeze({start,open,close,switchTab,saveFeatures:() => features.save(),saveAccess:() => access.save(),setPassword,clearPassword,saveInfo,loadSidebar,toggleSidebar,toggleTunnel,copyTunnelLink,suspend,resume,dispose});
    }
    if(typeof module!=='undefined')module.exports={validFeatureSnapshot,graphicsAvailabilityChange};
    else Object.assign(root,{ScriptNekoEditorProjectSettings:Object.freeze({create})});
})(globalThis);
