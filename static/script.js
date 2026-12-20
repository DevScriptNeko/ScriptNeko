const globalSettings = ScriptNekoGlobalSettings({api:window.scriptNekoApi, document, t:(...args)=>t(...args),
    refreshDynamicLabels, loadTemplateData, loadUsersTab});
const {
    openSettings, closeSettings, switchSettingsTab, switchTranslationSettingsTab,
    loadPromptPresets, loadPresetsTab, renderPresetsManagementList, openPresetForm,
    closePresetForm, savePreset, deletePreset,
    refreshPresetDropdowns, applyWizardPreset,
    saveSettings, saveTranslationSettings
} = globalSettings;
// The global settings owner is lexical, so bind it explicitly to the presenter.
// Binding is independent of deferred script order and activates an initial settings URL.
document.addEventListener('DOMContentLoaded', async () => {
    await window.I18N.ready;
    window.ScriptNekoWorkspace?.init({globalSettings});
}, {once:true});
// ==========================================
// 1. KONFIGURACJA I ZMIENNE GLOBALNE
// ==========================================
// One optional status socket belongs to this page, independently of UI startup.
function createStatusSocketOwner({target, load, handlers, release, onError}) {
    let active = true, disposed = false, generation = 0, session = null, starting = null;
    const ready = Promise.resolve().then(load);
    const current = token => active && !disposed && generation === token;
    const report = error => { try { onError(error); } catch {} };
    function close() {
        ++generation;
        const own = session; session = null;
        if (!own) return;
        for (const [event, handler] of own.handlers) {
            try { own.socket.off(event, handler); } catch (error) { report(error); }
        }
        try { release(own.socket); } catch (error) { report(error); }
        finally { try { own.socket.disconnect(); } catch (error) { report(error); } }
    }
    function start() {
        if (!active || disposed || session || starting === generation) return;
        const token = generation; starting = token;
        void ready.then(({io, Fetch}) => {
            if (!current(token) || session) return;
            const socket = io({autoConnect:false, forceNew:true, transports:[Fetch], withCredentials:true, upgrade:false});
            const own = {socket, handlers:new Map()}; session = own;
            try {
                for (const [event, callback] of Object.entries(handlers)) {
                    const handler = data => { if (session === own && current(token)) callback(data); };
                    own.handlers.set(event, handler); socket.on(event, handler);
                }
                socket.connect();
            } catch (error) { report(error); close(); }
        }).catch(error => { if (current(token)) report(error); })
          .finally(() => { if (starting === token) starting = null; });
    }
    const hide = event => {
        active = false;
        if (!event.persisted) { disposed = true; unbind(); }
        close();
    };
    const show = event => {
        if (!event.persisted || disposed || active) return;
        active = true; ++generation; start();
    };
    const unbind = () => { target.removeEventListener('pagehide', hide); target.removeEventListener('pageshow', show); };
    target.addEventListener('pagehide', hide); target.addEventListener('pageshow', show);
    start();
    return Object.freeze({dispose() { if (disposed) return; disposed = true; active = false; unbind(); close(); }});
}
const statusSocketScriptUrl = document.currentScript.src;

let allTemplates = [];
let openProjectViews = new Set();
const projectView = typeof GTR_PROJECT_ID === 'string' && typeof ScriptNekoTranslatorView === 'function'
    ? ScriptNekoTranslatorView({document, projectId:GTR_PROJECT_ID, createSection:createProjectSection,
        bindRunButton:setRunButtonMode, bindFileMenu:setFileMenu, jobLabel:durableJobLabel,
        openLogs:key=>openLogsModal(key), openReview:(key,destination)=>openReviewEditor(key,destination),
        emptyLabel:()=>t('wizard.noFiles'), t, readLanguage:()=>I18N.getLang()}) : null;
if (projectView) openProjectViews.add(GTR_PROJECT_ID);
let isProcessingRunning = false;
let queueControls = null;
let queueStarts = null;
// File labels locate rendered rows; their command destinations come from the same API snapshot.
const renderedJobDestinations = new Map();
let renderedSnapshotSignature = null;
let renderedViewsSignature = null;

// Zmienne dla ETA
let etaStartTime = null;
let etaStartProgressSum = 0;
let etaLastUpdate = 0;

// Zmienne dla UI
let activeMenuId = null;

// ==========================================
// 2. SOCKET.IO EVENTS
// ==========================================

function statusSocketHandlers() { return {
connect: () => {
    console.log("✅ Connected to WebSocket server");
    fetchStatusSnapshot();
},

global_status: (data) => {
    isProcessingRunning = data.is_processing;
    updateGlobalButtonUI();

    if (data.is_processing) {
        if (!etaStartTime) {
            etaStartTime = Date.now();
            etaStartProgressSum = calculateTotalProgressSum();
        }
    } else {
        etaStartTime = null;
        const eta = document.getElementById('global-eta');
        if (eta) eta.textContent = '';
        invalidateProjectPresentation();
    }

    // FIX: po Uruchom/Zatrzymaj od razu odśwież listę projektów i panel
    // "Aktualnie tłumaczone" (wcześniej trzeba było ręcznie odświeżać stronę).
    fetchStatusSnapshot();
},

file_update: (msg) => {
    // A transport hint never replaces an authorized, scoped API snapshot.
    fetchStatusSnapshot();
    if (typeof msg?.key === 'string') translationDiagnostics.refresh(msg.key);
},

}; }

const statusSocketOwner = createStatusSocketOwner({
    target:window, handlers:statusSocketHandlers(),
    load:async () => {
        let io;
        const Fetch = await ScriptNekoEditorRealtime.loadPollingTransport({
            origin:window.location.origin, scriptUrl:statusSocketScriptUrl,
            importModule:url => import(url), installIo:factory => { window.io = factory; io = window.io; },
            fetch:(url, options) => fetch(url, options)
        });
        return {io, Fetch};
    },
    release:socket => ScriptNekoEditorRealtime.releasePollingTransport(socket, {
        origin:window.location.origin, fetch:(url, options) => fetch(url, options)
    }),
    onError:error => console.error('Workspace connection startup failed', error)
});

// ==========================================
// 3. DASHBOARD - START / STOP / STATUS
// ==========================================

async function toggleGlobalProcessing() {
    const btn = document.getElementById('global-start-stop-btn');
    if (!btn || btn.disabled) return;

    if (isProcessingRunning || queueControls.hasPending() || queueStarts.hasPending() || queueStarts.busy()) {
        queueStarts.suspend();
        await queueControls.run();
    } else {
        await queueStarts.run();
    }
}

function updateGlobalButtonUI() {
    const btn = document.getElementById('global-start-stop-btn');
    if (!btn) return;
    btn.disabled = !!queueControls?.busy();
    // Tryb ikony (przycisk w bocznym railu) — sama ikona + tooltip zamiast tekstu
    const iconMode = btn.dataset.iconMode === '1';
    // W trybie ikony przycisk nie ma tekstu — ikonę play/stop rysuje CSS ::before
    if (queueControls?.hasPending()) {
        btn.textContent = iconMode ? '' : t('jobControl.retry');
        btn.title = t('queueControl.pending');
        btn.className = (iconMode ? 'rail-icon-btn ' : '') + 'btn-global-toggle stop';
    } else if (isProcessingRunning || queueStarts?.hasPending() || queueStarts?.busy()) {
        btn.textContent = iconMode ? '' : t('app.stop');
        btn.title = t('app.stop');
        btn.className = (iconMode ? 'rail-icon-btn ' : '') + 'btn-global-toggle stop';
    } else {
        btn.textContent = iconMode ? '' : t('app.run');
        btn.title = t('app.run');
        btn.className = (iconMode ? 'rail-icon-btn ' : '') + 'btn-global-toggle start';
    }
}

// Odświeża etykiety generowane dynamicznie przez JS po zmianie języka
function refreshDynamicLabels() {
    updateGlobalButtonUI();
    queueControls?.panel();
    queueStarts?.panel();
    invalidateProjectPresentation();
    if (latestDashboardProjection) renderDashboardProjection(latestDashboardProjection);
}

let statusSnapshotRevision = 0;
let latestDashboardProjection = null;
let statusSnapshotRequest = null;
const projectActions = new Set();
const projectFileFilters = new Map();
function projectListLoading(loading) {
    const status = document.getElementById('projects-loading');
    if (!status) return;
    const art = status.querySelector('img[data-animations]');
    if (art && loading && (status.hidden || !art.dataset.active)) {
        const choices = art.dataset.animations.trim().split(/\s+/);
        let index = Number(art.dataset.next) || 0;
        try {
            const saved = Number(sessionStorage.getItem('sn.projectLoader.next'));
            if (Number.isInteger(saved) && saved >= 0 && saved < choices.length) index = saved;
        } catch { /* Per-page rotation when browser storage is disabled. */ }
        art.dataset.next = String((index + 1) % choices.length);
        try { sessionStorage.setItem('sn.projectLoader.next', art.dataset.next); } catch {}
        art.dataset.active = 'true';
        if (art.getAttribute('src') !== choices[index]) art.src = choices[index];
    }
    status.hidden = !loading;
    document.getElementById('projects-container')?.setAttribute('aria-busy', String(loading));
}
function projectListMessage(message = '', retry = false) {
    const container = document.getElementById('projects-container');
    if (!container) return;
    let status = document.getElementById('projects-status');
    if (!status) { status = document.createElement('div'); status.id = 'projects-status'; status.setAttribute('role','status'); container.before(status); }
    status.replaceChildren(document.createTextNode(message)); status.hidden = !message;
    if (retry) {
        const button = document.createElement('button'); button.className = 'btn btn-secondary btn-sm';
        button.textContent = t('editor.groupRetry'); button.onclick = () => fetchStatusSnapshot(); status.append(button);
    }
}
function projectActionBusy(projectId) {
    document.querySelectorAll('.project-section').forEach(section => {
        if (section.dataset.projectId !== projectId) return;
        const busy = projectActions.has(projectId); section.setAttribute('aria-busy', String(busy));
        section.querySelectorAll('.btn-delete').forEach(button => button.disabled = busy);
    });
}
function fetchStatusSnapshot() {
    const pending = statusSnapshotRequest;
    if (pending?.revision === statusSnapshotRevision) {
        // A caller arriving during a read needs one following read. Coalesce
        // that read, while still rendering every valid completed snapshot.
        return pending.promise.then(() => statusSnapshotRequest?.promise || fetchStatusSnapshot());
    }
    const request = {revision:statusSnapshotRevision, promise:null};
    statusSnapshotRequest = request;
    if (!latestDashboardProjection) {projectListMessage();projectListLoading(true);}
    request.promise = readStatusSnapshot(request.revision).catch(() => {
        if (request.revision === statusSnapshotRevision && !projectActions.size) projectListMessage(t('projects.loadFailed'), true);
    }).finally(() => {
        if (statusSnapshotRequest === request) {statusSnapshotRequest = null;projectListLoading(false);}
    });
    return request.promise;
}
async function readStatusSnapshot(revision) {
    const data = await scriptNekoApi.result('/api/v1/dashboard');
    if (revision !== statusSnapshotRevision || projectActions.size) return;
    if (data.success === false) { projectListMessage(data.error, true); return; }
    latestDashboardProjection=data;
    renderDashboardProjection(data);
}
function renderDashboardProjection(data) {
    isProcessingRunning = data.is_processing;
    if (isProcessingRunning && !etaStartTime) {
        etaStartTime = Date.now();
        setTimeout(() => { etaStartProgressSum = calculateTotalProgressSum(); }, 200);
    }
    const projectLauncherSelector = 'a[data-card-entry],a.v3-project-open,button.v3-project-open';
    const focusedProject = document.activeElement?.matches(projectLauncherSelector) ? document.activeElement : null;
    const focusedProjectId = focusedProject?.closest('.project-section')?.dataset.projectId;
    const openFileMenuId=activeMenuId,restoreJobFocus=jobControls.holdFocus(undefined,true);
    try {
        closeFileMenu();
        updateGlobalButtonUI();
        const rebuilt = renderProjects(data.projects);
        updateStatsUI();
        window.__projectsCache = data.projects;
        updateActiveTasks(data.projects); projectListMessage();
        for (const projectId of projectActions) projectActionBusy(projectId);
        if (rebuilt) document.querySelectorAll('.project-section[data-folder]').forEach(section => {
            const folder = section.dataset.folder, selected = projectFileFilters.get(section.dataset.projectId) || 'all';
            const chip = Array.from(section.querySelectorAll('[data-file-filter]')).find(el => el.dataset.fileFilter === selected);
            if (chip) filterProjectFiles(folder, selected, chip);
        });
        if(openFileMenuId)showFileMenu(openFileMenuId);
    } finally {restoreJobFocus();}
    // A post-save snapshot or poll can replace the launcher after the modal closes.
    if (focusedProjectId && !focusedProject.isConnected && document.activeElement === document.body) {
        const replacementCard = document.querySelector('.project-section[data-project-id="'+CSS.escape(focusedProjectId)+'"]');
        const replacement = replacementCard?.querySelector(projectLauncherSelector);
        if (replacement && !replacement.disabled && replacement.getClientRects().length) replacement.focus({preventScroll:true});
    }
}

// ==========================================
// 4. RENDEROWANIE PROJEKTÓW
// ==========================================

function _getWizardDraft() {
    try { return createWizardDraftStore().read(); }
    catch (error) { projectListMessage(t('wizard.draft.' + (error.draftCode || 'storage'))); return null; }
}

// Karta niedokończonego projektu (szkic kreatora) — klik wznawia kreator
function createDraftSection(draft) {
    const section = document.createElement('div');
    section.className = 'project-section draft-section';
    const name = draft.name?.trim() || t('projects.untitled');
    section.dataset.projectKind = 'draft';
    section.dataset.projectName = name;
    if (draft.projectId) section.dataset.projectId = draft.projectId;
    section.dataset.folder = draft.wizFolder || '';
    const icoSettings = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>`;
    const icoTrash = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/></svg>`;
    section.innerHTML = `
        <div class="project-bar" style="cursor:pointer">
            <div class="project-name-container">
                <span class="project-name">📝 ${escapeHtml(name)}</span>
                <span class="draft-badge">${escapeHtml(t('projects.draftLabel'))}</span>
            </div>
            <div class="project-controls">
                <button class="btn-control" title="${escapeHtml(t('projects.draftResume'))}" aria-label="${escapeHtml(t('projects.draftResume'))}" data-project-action="resume-draft">${escapeHtml(t('wizard.feedback.resume'))}</button>
                <button class="btn-control btn-delete" title="${escapeHtml(t('projects.draftDelete'))}" aria-label="${escapeHtml(t('projects.draftDelete'))}" data-project-action="delete-draft">${icoTrash}</button>
            </div>
        </div>`;
    const resume = () => openNewProjectModal(true, draft.projectId ? draft : null);
    section.querySelector('.project-bar').onclick = resume;
    section.querySelector('[data-project-action="resume-draft"]').onclick = event => { event.stopPropagation(); void resume(); };
    section.querySelector('[data-project-action="delete-draft"]').onclick = event => { event.stopPropagation(); void deleteWizardDraft(draft.projectId || ''); };
    return section;
}

// Usuwa szkic: czyści zapis lokalny i (jeśli był upload) wpis + folder na serwerze
const draftDeletions = new Set();
async function deleteWizardDraft(projectId) {
    if (draftDeletions.has(projectId)) return;
    draftDeletions.add(projectId);
    try {
        if (!(await ScriptNekoDialogs.confirm(t('projects.draftDeleteConfirm'),{tone:'danger'}))) return;
        ++statusSnapshotRevision;
        const store = createWizardDraftStore(), draft = store.read(), snapshot = store.snapshot();
        if (projectId) {
            if (!/^[a-f0-9]{32}$/.test(projectId)) throw new Error(t('project.invalidIdentity'));
            await scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(projectId),
                {method:'DELETE', json:{delete_folder:true}, responseType:'empty'});
        }
        if (draft && draft.projectId === projectId) await store.remove(snapshot);
    } catch (error) {
        projectListMessage(error.code==='unsupported_filesystem' ? t('project.unsupportedFilesystem')
            : error.draftCode ? t('wizard.draft.' + error.draftCode) : error.message);
        return;
    } finally { draftDeletions.delete(projectId); ++statusSnapshotRevision; }
    await fetchStatusSnapshot();
}

function renderProjects(projects) {
    renderedJobDestinations.clear();
    for (const project of Object.values(projects)) {
        const folder = project.folder;
        if (project.status === 'draft' || !/^[a-f0-9]{32}$/.test(project.id || '')) continue;
        for (const fileKey of Object.keys(project.files)) {
            renderedJobDestinations.set(folder + '/' + fileKey, Object.freeze({project_id:project.id, file_key:fileKey}));
        }
    }
    const container = document.getElementById('projects-container');
    // An acknowledged project uses its canonical ID. Before acknowledgement,
    // only the server's import-operation reference can link the two drafts.
    const draft = projectView ? null : _getWizardDraft();
    // Every poll still authenticates and reads the API. Stable projections keep
    // the DOM, selection and scroll intact instead of blocking the main thread.
    // A translator's table depends only on its own project, not other projects.
    const signature = JSON.stringify([I18N.getLang(), projectView ? projects[GTR_PROJECT_ID] : projects, draft]);
    const viewsSignature = JSON.stringify([...openProjectViews].sort());
    if (renderedSnapshotSignature === signature && container.childElementCount) {
        if (renderedViewsSignature !== viewsSignature) {
            container.querySelectorAll('.project-section[data-project-id]').forEach(section => {
                const open = openProjectViews.has(section.dataset.projectId);
                section.classList.toggle('open', open);
                const filters = section.querySelector('.project-filters');
                if (filters) filters.style.display = open ? 'flex' : 'none';
            });
            renderedViewsSignature = viewsSignature;
        }
        return false;
    }
    renderedSnapshotSignature = null;
    if (projectView) {
        projectView.renderProjects(projects);
        renderedSnapshotSignature = signature;
        renderedViewsSignature = viewsSignature;
        return true;
    }
    container.innerHTML = '';
    const showDraft = !!(draft && !Object.values(projects).some(project => project.id === draft.projectId));
    const nativeImport = draft?.pluginDrafts?.game_assets?.data;
    const pendingImport = draft && !draft.projectId
        ? nativeImport?.enabled && nativeImport.operation_id
            ? {kind:'native',operation_id:nativeImport.operation_id}
            : draft.uploadIntent && draft.uploadId ? {kind:'sources',operation_id:draft.uploadId} : null
        : null;
    const matchingImports = pendingImport ? Object.values(projects).filter(project => project.status === 'draft'
        && project.draft_import?.kind === pendingImport.kind
        && project.draft_import.operation_id === pendingImport.operation_id) : [];
    // Retain the local card while its import is pending: it resumes the durable
    // operation, whereas the server project alone may still be preparing.
    // Ambiguous evidence stays visible rather than hiding an unrelated project.
    const pendingProjectId = matchingImports.length === 1 ? matchingImports[0].id : null;
    const hasProjects = Object.keys(projects).length > 0;

    if (!hasProjects && !showDraft) {
        container.innerHTML = `
            <div class="projects-empty">
                <div class="pe-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h7l2 2h9v11H3ZM3 7V4h6l3 3"/><path d="M9 14h6m-3-3v6"/></svg></div>
                <div class="pe-title">${escapeHtml(t('projects.emptyTitle'))}</div>
                <div class="pe-sub">${escapeHtml(t('projects.emptySub'))}</div>
                <button class="btn-new-project" onclick="openNewProjectModal()">${escapeHtml(t('projects.emptyCta'))}</button>
            </div>`;
        renderedSnapshotSignature = signature;
        renderedViewsSignature = viewsSignature;
        document.dispatchEvent(new Event('projects:rendered'));
        return true;
    }

    for (const pData of Object.values(projects)) {
        if (pData.id === pendingProjectId) continue;
        const folder = pData.folder;
        // Projekt zarejestrowany przez kreator, ale niedokończony (status 'draft')
        if (pData.status === 'draft') {
            container.appendChild(createDraftSection({ name:pData.name, folder, wizFolder:folder, projectId:pData.id, files:Object.keys(pData.files) }));
            continue;
        }
        container.appendChild(createProjectSection(folder, pData));
    }
    if (showDraft) container.appendChild(createDraftSection(draft));
    renderedSnapshotSignature = signature;
    renderedViewsSignature = viewsSignature;
    document.dispatchEvent(new Event('projects:rendered'));
    return true;
}

function createProjectSection(folder, pData, renderFiles = null) {
    const section = ScriptNekoProjectCard.create(pData,{document,t:(key,values)=>I18N.t(key,values),language:I18N.getLang(),
        providerName:window.ScriptNeko?.providers.find(provider=>provider.id===pData.engine)?.name});
    section.querySelector('[data-project-action="delete"]')?.addEventListener('click',event=>{
        event.preventDefault();event.stopPropagation();void deleteProjectInternal(pData.id);
    });
    // The dashboard is a project list. File controls belong to the translator.
    if (!projectView) return section;
    section.classList.toggle('open',openProjectViews.has(pData.id));
    const totalFiles = pData.stats.total;
    const safeFolder = folder.replace(/[^a-zA-Z0-9-_]/g, '-');
    const content = document.createElement('div');
    content.innerHTML = `
        <div class="project-filters" id="filters-${safeFolder}" style="display: ${openProjectViews.has(pData.id) ? 'flex' : 'none'}">
            <div class="filter-chip active" data-file-filter="all">${escapeHtml(t('filter.all'))} (${totalFiles})</div>
            <div class="filter-chip" data-file-filter="completed">${escapeHtml(t('filter.completed'))}</div>
            <div class="filter-chip" data-file-filter="processing">${escapeHtml(t('filter.processing'))}</div>
            <div class="filter-chip" data-file-filter="error">${escapeHtml(t('filter.error'))}</div>
            <div class="filter-chip" data-file-filter="pending">${escapeHtml(t('filter.pending'))}</div>
        </div>
        <div class="project-files-grid" id="grid-${escapeHtml(folder)}"></div>`;
    section.append(...content.children);
    section.querySelectorAll('[data-file-filter]').forEach(button => {
        button.onclick = () => filterProjectFiles(folder, button.dataset.fileFilter, button);
    });

    const grid = section.querySelector('.project-files-grid');
    renderFiles(folder, pData.files, grid);

    return section;
}

// --- MENU I KAFELKI ---

function fileProgress(info) {
    return info.status === 'completed' ? 100 : Number.isFinite(info.progress) ? Math.max(0, Math.min(100, info.progress)) : 0;
}

function createFileMenu(cardId, key, status, jobState) {
    const actions = document.createElement('div'); actions.className = 'card-actions';
    const toggle = document.createElement('button');
    toggle.type = 'button'; toggle.className = 'btn-gear'; toggle.textContent = '⚙️';
    toggle.id='job-menu-'+encodeURIComponent(key);toggle.dataset.jobFile=key;
    toggle.setAttribute('aria-label', t('common.settings')+' · '+key);
    toggle.setAttribute('aria-controls', 'menu-' + cardId);
    toggle.setAttribute('aria-expanded', 'false');
    toggle.onclick = event => toggleFileMenu(event, cardId);
    const menu = document.createElement('div'); menu.className = 'file-menu'; menu.id = 'menu-' + cardId;menu.setAttribute('popover','manual');
    const commands = [];
    if (status === 'processing' || status === 'running') commands.push(['pause','pause'], ['stop','stop']);
    else if (status === 'pending') commands.push(['pause','suspend']);
    else if (['error','paused','stopped'].includes(status)&&!['cancelled','completed'].includes(jobState)) commands.push(['resume','resume']);
    commands.push(['reset','reset']);
    if (typeof openReviewEditor === 'function') commands.push(['review','review']);
    const reviewDestination = renderedJobDestinations.get(key);
    for (const [command, label] of commands) {
        const button = document.createElement('button');
        button.type = 'button'; button.className = 'file-menu-item' + (command === 'reset' ? ' danger' : '');
        button.dataset.fileAction = command; button.textContent = t('fileMenu.' + label);
        button.dataset.jobFile=key;button.id='job-action-'+command+'-'+encodeURIComponent(key);
        if(command!=='review'){button.dataset.jobCommand=command;button.disabled=jobControls.busy(key);}
        button.onclick = event => {
            event.stopPropagation();
            if (command === 'review') {closeFileMenu();toggle.focus({preventScroll:true});openReviewEditor(key,reviewDestination);}
            else {const result=performFileAction(key, command, button);closeFileMenu();return result;}
        };
        menu.append(button);
    }
    actions.append(toggle, menu);
    return actions;
}

function setFileMenu(container, key, status, jobState) {
    const old=container.querySelector('.card-actions');
    const wasOpen=old?.querySelector('.file-menu')?.id===activeMenuId;
    const restore=old?.contains(document.activeElement)?jobControls.holdFocus(key,true):()=>{};
    try {
        if(wasOpen)closeFileMenu();
        const menu=createFileMenu('file-'+encodeURIComponent(key),key,status,jobState);
        if(old)old.replaceWith(menu);else container.append(menu);
        if(wasOpen)showFileMenu(menu.querySelector('.file-menu').id);
    } finally {restore();}
}







function updateTreeRowContent(row, key, info) {
    const status = info.status || 'pending';
    row.dataset.status = status;
    row.className = 'tree-file-row status-' + (status === 'running' ? 'processing' : status);
    row.querySelector('.tf-icon').textContent = status === 'completed' ? '✅'
        : ['processing','running'].includes(status) ? '⏳' : status === 'error' ? '❌' : status === 'empty' ? '⚪' : '📄';
    row.querySelector('.tf-progress').textContent = status === 'empty' ? '—' : fileProgress(info) + '%';
    setRunButtonMode(row.querySelector('.btn-mini-run'), key, status);
    setFileMenu(row.querySelector('.tf-actions'), key, status, info.job?.state);
}

function filterProjectFiles(folder, status, btnElement) {
    projectFileFilters.set(btnElement.closest('.project-section').dataset.projectId, status);
    const container = btnElement.parentElement;
    container.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
    btnElement.classList.add('active');
    const grid = btnElement.closest('.project-section').querySelector('.project-files-grid, .file-tree-container');
    
    // Tree rows live inside <li>; table rows and cards are filtered directly.
    grid.querySelectorAll('.file-card, .tree-file-row').forEach(item => {
        let itemStatus = item.dataset.status;
        if (!itemStatus) {
            itemStatus = ['completed', 'processing', 'error', 'empty'].find(value =>
                item.classList.contains('status-' + value)) || 'pending';
        }
        if (itemStatus === 'running') itemStatus = 'processing';
        const target = item.classList.contains('tree-file-row') && item.parentElement.tagName === 'LI'
            ? item.parentElement : item;
        target.style.display = status === 'all' || itemStatus === status ? '' : 'none';
    });
}

function closeFileMenu() {
    if (!activeMenuId) return;
    const menu = document.getElementById(activeMenuId);
    if(menu?.matches(':popover-open'))menu.hidePopover();
    menu?.classList.remove('open');
    menu?.parentElement.querySelector('.btn-gear')?.setAttribute('aria-expanded', 'false');
    activeMenuId = null;
}
function positionFileMenu() {
    const menu=document.getElementById(activeMenuId);
    if(!menu)return;
    const anchor=menu.parentElement.querySelector('.btn-gear').getBoundingClientRect();
    const below=Math.max(0,innerHeight-anchor.bottom-12),above=Math.max(0,anchor.top-12);
    const bounds=menu.getBoundingClientRect();
    const downward=bounds.height<=below || below>=above;
    menu.style.maxHeight=(downward?below:above)+'px';
    const height=menu.getBoundingClientRect().height;
    menu.style.left=Math.max(8,Math.min(anchor.right-bounds.width,innerWidth-bounds.width-8))+'px';
    menu.style.top=(downward?anchor.bottom+4:anchor.top-height-4)+'px';
}
window.addEventListener('resize',positionFileMenu);
document.addEventListener('scroll',positionFileMenu,true);
function toggleFileMenu(event, cardId) {
    event.stopPropagation();
    const menu = document.getElementById('menu-' + cardId);
    if (!menu) return;
    const opening = !menu.classList.contains('open');
    closeFileMenu();
    if (opening) showFileMenu(menu.id);
}
function showFileMenu(id) {
    const menu=document.getElementById(id),toggle=menu?.parentElement.querySelector('.btn-gear');
    if(!toggle?.getClientRects().length||toggle.closest('[inert]'))return;
    menu.classList.add('open');activeMenuId=menu.id;menu.showPopover();
    positionFileMenu();toggle.setAttribute('aria-expanded','true');
}

document.addEventListener('click', event => {
    if (!event.target.closest('.file-menu,.btn-gear')) closeFileMenu();
});
document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && activeMenuId) {
        event.preventDefault(); event.stopImmediatePropagation();
        const toggle = document.getElementById(activeMenuId)?.parentElement.querySelector('.btn-gear');
        closeFileMenu(); toggle?.focus();
    }
});

function queueCommandStore(feature) {
    try {
        const scope = ScriptNekoBrowserScope.account(document);
        return {scope, key:ScriptNekoBrowserScope.key(scope, feature, 1)};
    } catch { return {scope:null, key:''}; }
}

queueControls = ScriptNekoQueueControls.createUI({api:window.scriptNekoApi,
    storage:{getItem:key=>sessionStorage.getItem(key),setItem:(key,value)=>sessionStorage.setItem(key,value),removeItem:key=>sessionStorage.removeItem(key)},
    ...queueCommandStore('queue-pause'),
    document,t:(...args)=>t(...args),confirm:message=>ScriptNekoDialogs.confirm(message),alert:message=>alert(message),
    refresh:()=>fetchStatusSnapshot(),changed:()=>updateGlobalButtonUI()});

queueStarts = ScriptNekoQueueStarts.createUI({api:window.scriptNekoApi,
    storage:{getItem:key=>sessionStorage.getItem(key),setItem:(key,value)=>sessionStorage.setItem(key,value),removeItem:key=>sessionStorage.removeItem(key)},
    ...queueCommandStore('queue-start'),
    document,t:(...args)=>t(...args),confirm:message=>ScriptNekoDialogs.confirm(message),alert:message=>alert(message),
    refresh:()=>fetchStatusSnapshot(),changed:()=>updateGlobalButtonUI()});
updateGlobalButtonUI();

const jobControls=ScriptNekoJobControls.createUI({api:scriptNekoApi,document,t:(key)=>t(key),
    storage:{getItem:key=>sessionStorage.getItem(key),setItem:(key,value)=>sessionStorage.setItem(key,value),removeItem:key=>sessionStorage.removeItem(key)},
    ...queueCommandStore('job-controls'),
    confirm:message=>ScriptNekoDialogs.confirm(message),alert:message=>alert(message),refresh:()=>fetchStatusSnapshot(),
    getDestination:file=>renderedJobDestinations.get(file)
});
async function performFileAction(fileKey, action, button) {
    const result=jobControls.run(fileKey,action==='stop'?'cancel':action,button);
    closeFileMenu();
    return result;
}

// --- ETA ---

// A single DOM projection for tree rows, fallback cards and translator rows.
// Visibility filters never change totals; only the completed status means done.
function summarizeFileItems(root = document) {
    let total = 0, done = 0, proc = 0, err = 0, sum = 0;
    root.querySelectorAll('.file-card, .tree-file-row').forEach(item => {
        if (item.classList.contains('status-empty')) return;
        total++;
        const completed = item.classList.contains('status-completed');
        const raw = item.classList.contains('tree-file-row')
            ? parseFloat(item.querySelector('.tf-progress')?.textContent) : Number(item.dataset.progress);
        sum += completed ? 100 : Number.isFinite(raw) ? Math.max(0, Math.min(100, raw)) : 0;
        if (completed) done++;
        if (item.classList.contains('status-processing')) proc++;
        if (item.classList.contains('status-error')) err++;
    });
    const pct = total ? done === total ? 100 : Math.min(99, Math.round(sum / total)) : 0;
    return {total, done, proc, err, sum, pct};
}

function calculateTotalProgressSum() {
    return summarizeFileItems().sum;
}

function updateStatsUI() {
    const summary = summarizeFileItems();
    const {total, proc, done:comp, err} = summary;
    for (const [id, value] of Object.entries({'total-files':total,'processing-files':proc,'completed-files':comp,'error-files':err})) {
        const counter = document.getElementById(id);
        if (counter) counter.textContent = value;
    }
    window.refreshDashboardSummary?.(summary);

    const globalEtaEl = document.getElementById('global-eta');
    if (globalEtaEl && isProcessingRunning && etaStartTime && total > 0) {
        const now = Date.now();
        if (now - etaLastUpdate > 1000) {
            const currentSum = calculateTotalProgressSum();
            const doneSinceStart = currentSum - etaStartProgressSum;
            const timeElapsed = (now - etaStartTime) / 1000;
            if (doneSinceStart > 0.1 && timeElapsed > 2) { 
                const speed = doneSinceStart / timeElapsed;
                if (speed <= 0) globalEtaEl.textContent = t('eta.estimating');
                else {
                    const rem = (total * 100) - currentSum;
                    globalEtaEl.textContent = `${t('eta.timePrefix')}: ${formatTime(rem / speed)}`;
                }
            } else globalEtaEl.textContent = t('eta.calculating');
            etaLastUpdate = now;
        }
    } else if (globalEtaEl && !isProcessingRunning) globalEtaEl.textContent = "";

    // Timer siedzi w środku kółka postępu: gdy działa — pokazuje ETA,
    // gdy pusty — wraca podpis "Ukończone" (#ring-cap-idle)
    const idleCap = document.getElementById('ring-cap-idle');
    if (globalEtaEl && idleCap) {
        const hasEta = !!globalEtaEl.textContent;
        globalEtaEl.style.display = hasEta ? '' : 'none';
        idleCap.style.display = hasEta ? 'none' : '';
    }
}

function formatTime(s) {
    if (s < 0 || !isFinite(s)) return "...";
    if (s < 60) return "< 1 min";
    if (s < 3600) return `~${Math.round(s/60)} min`;
    return `~${(s/3600).toFixed(1)} h`;
}

function invalidateProjectPresentation() {
    // Only an authorized snapshot changes project states. Locale/catalog
    // refresh invalidates markup even when the selected language stays the same.
    renderedSnapshotSignature = null;
}

// ==========================================
// 6. USTAWIENIA GLOBALNE I PROJEKTU
// ==========================================

function durableJobLabel(info, fallback) {
    const keys={uncertain:'diagnostics.state.uncertain',export_pending:'v3.translator.exportPending',queued:'v3.translator.queued',cancelled:'v3.translator.cancelled'};
    return keys[info.job?.state]?t(keys[info.job.state]):fallback;
}

// Reconnect and polling both read durable state; socket events are hints only.
setInterval(() => {
    if (!document.hidden && typeof fetchStatusSnapshot === 'function') fetchStatusSnapshot();
}, 5000);

// --- SHARED PROJECT WIZARD / RECIPE HELPERS ---

function normalizeTemplateSelection(value) {
    const values = Array.isArray(value) ? value : (value ? [value] : []);
    return [...new Set(values.map(v => String(v || '').trim()).filter(Boolean))];
}

function getSelectedTemplateNames(containerId) {
    const container = document.getElementById(containerId);
    if (!container) return [];
    return Array.from(container.querySelectorAll('input[type="checkbox"]:checked')).map(input => input.value);
}

function renderTemplateChecklist(containerId, selectedNames = []) {
    const container = document.getElementById(containerId);
    if (!container) return;
    const selected = new Set(normalizeTemplateSelection(selectedNames));
    container.innerHTML = '';
    // Checked rows are read in DOM order on save. Retain parser priority even
    // when the recipe catalog is sorted differently from project assignments.
    const byName = new Map(allTemplates.map(template => [template.name, template]));
    const ordered = [...selected].map(name => byName.get(name)).filter(Boolean)
        .concat(allTemplates.filter(template => !selected.has(template.name)));
    ordered.forEach((template, index) => {
        const label = document.createElement('label');
        label.className = 'template-choice';
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.name = `${containerId}-choice`;
        input.value = template.name;
        input.checked = selected.has(template.name);
        input.id = `${containerId}-${index}`;
        const text = document.createElement('span');
        text.className = 'template-choice-text';
        const name = document.createElement('strong');
        name.textContent = template.name;
        const extension = document.createElement('small');
        extension.textContent = template.file_extension || '';
        text.append(name, extension);
        label.append(input, text);
        container.appendChild(label);
    });
    if (!allTemplates.length) {
        const empty = document.createElement('div');
        empty.className = 'template-choice-empty';
        const wizard = containerId === 'np-template';
        empty.toggleAttribute('data-empty-format',wizard);
        empty.textContent = t(wizard?'wizard.feedback.noFormats':'templates.noTemplates');
        container.appendChild(empty);
    }
}

// Shared canonical reads and character normalization for the project wizard.
async function readProjectConfiguration(projectId) {
    const configuration = await scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(projectId) + '/configuration');
    if (configuration.id !== projectId) throw new Error(t('project.invalidSelectionReceipt'));
    return configuration;
}

function _parseGender(s) {
    s = s.trim();
    if (/^[Mm][.,]?$/.test(s)) return 'M';
    if (/^[Ff][.,]?$/.test(s)) return 'F';
    if (/^[Nn][.,]?$/.test(s)) return 'N';
    if (/Gender:\s*M/i.test(s)) return 'M';
    if (/Gender:\s*F/i.test(s)) return 'F';
    return 'N';
}

function formatListFeedback(message = '', kind = 'error') {
    const list = document.getElementById('templates-management-list');
    if (!list) return;
    let status = document.getElementById('formats-feedback');
    if (!message) {
        status?.remove();
        return;
    }
    if (!status) {
        status = document.createElement('div');
        status.id = 'formats-feedback';
        list.before(status);
    }
    status.dataset.kind = kind;
    status.setAttribute('role',kind === 'error' ? 'alert' : 'status');
    status.textContent = message;
    status.scrollIntoView({block:'nearest'});
}

let templateListGeneration = 0;
function loadTemplateData() {
    formatListFeedback();
    const generation = ++templateListGeneration;
    // Old row revisions must not remain actionable while a fresh list is loading.
    for (const id of ['association-list','templates-management-list']) {
        const list = document.getElementById(id);
        if (list) list.textContent = t('common.loading');
    }
    return Promise.all([scriptNekoApi.request('/api/v1/recipes'), listAccessProjects()]).then(([d, projects]) => {
        if (generation !== templateListGeneration) return;
        allTemplates = d.templates;
        const list = document.getElementById('association-list');
        const tmplList = document.getElementById('templates-management-list');
        const empty = (container, message) => {
            const label = document.createElement('div');
            label.className = 'log-empty';
            label.textContent = message;
            container.append(label);
        };
        if (list) {
            list.replaceChildren();
            projects.forEach(project => {
                const row = document.createElement('div');
                row.className = 'template-assoc-item sn-settings-format-row';
                const title = document.createElement('div');title.className = 'sn-settings-format-copy';
                const name = document.createElement('b');
                name.textContent = project.name;
                const folder = document.createElement('small');
                folder.textContent = project.folder;
                title.append(name, folder);
                const assigned = document.createElement('span');
                assigned.className = 'sn-settings-badge';
                assigned.textContent = project.templates.length ? project.templates.join(', ') : t('templates.noTemplates');
                row.append(title, assigned);
                list.append(row);
            });
            if (!projects.length) empty(list, t('templates.noProjects'));
        }
        if (tmplList) {
            tmplList.replaceChildren();
            d.templates.forEach(recipe => {
                const row = document.createElement('div');
                row.className = 'template-assoc-item sn-settings-format-row';
                // Only fixed markup goes through the HTML parser. Names remain data,
                // including in event handlers (quotes and angle brackets are valid).
                row.innerHTML = `<div class="sn-settings-format-copy"><b></b><span></span></div>
                    <div class="sn-settings-format-actions sn-settings-actions">
                        <button type="button" class="btn btn-secondary btn-sm" data-i18n="common.edit"></button>
                        <button type="button" class="btn btn-danger btn-sm" data-i18n="common.delete"></button>
                    </div>`;
                row.querySelector('b').textContent = recipe.name;
                row.querySelector('span').textContent = [recipe.file_extension, recipe.description].filter(Boolean).join(' · ');
                const [edit, remove] = row.querySelectorAll('button');
                edit.textContent = t('common.edit');remove.textContent = t('common.delete');
                edit.addEventListener('click', () => editTemplate(recipe.name));
                remove.addEventListener('click', () => deleteTemplate(recipe.name, recipe.revision));
                tmplList.append(row);
            });
            if (!d.templates.length) empty(tmplList, t('templates.noTemplates'));
        }
    }).catch(error => {
        if (generation !== templateListGeneration) return;
        for (const id of ['association-list','templates-management-list']) {
            const list = document.getElementById(id);
            if (list) list.textContent = t('common.errorPrefix') + error.message;
        }
    });
}

const recipeDeletions = new Map();
const recipeDeletionPrompts = new Set();
async function deleteTemplate(name, revision) {
    if (recipeDeletions.get(name)?.saving || recipeDeletionPrompts.has(name)) return;
    recipeDeletionPrompts.add(name);
    let approved;
    try {approved = await ScriptNekoDialogs.confirm(t('tpl.deleteConfirm').replace('{name}', name),{tone:'danger',title:t('wizard.feedback.deleteFormat'),confirmLabel:t('common.delete')});}
    finally {recipeDeletionPrompts.delete(name);}
    if (!approved || recipeDeletions.get(name)?.saving) return;
    const pending = recipeDeletions.get(name) || {command:{name, revision, operation_id:scriptNekoApi.operationId()}};
    recipeDeletions.set(name, pending); pending.saving = true;
    try {
        const result = await scriptNekoApi.request('/api/v1/recipes/item', {method:'DELETE', json:pending.command});
        if (result.success !== true || result.name !== name || result.deleted !== true ||
                !/^[a-f0-9]{64}$/.test(result.revision || '')) {
            throw Object.assign(new Error(t('tpl.invalidReceipt')), {uncertain:true});
        }
        recipeDeletions.delete(name); await loadTemplateData();
    } catch (error) {
        if (!error.uncertain) recipeDeletions.delete(name);
        formatListFeedback(t('common.errorPrefix') + error.message);
    } finally { pending.saving = false; }
}

async function mutateProject(projectId, suffix, options, onSuccess = () => {}) {
    if (projectActions.has(projectId)) return;
    projectActions.add(projectId); ++statusSnapshotRevision; projectActionBusy(projectId);
    try {
        await scriptNekoApi.request(`/api/v1/projects/${encodeURIComponent(projectId)}${suffix}`, options);
        onSuccess();
    } catch (error) {
        projectListMessage(error.code==='unsupported_filesystem' ? t('project.unsupportedFilesystem') : error.message || t('common.commErrorShort'));
        return;
    } finally { projectActions.delete(projectId); ++statusSnapshotRevision; projectActionBusy(projectId); }
    await fetchStatusSnapshot();
    return true;
}
// Ręczne tłumaczenie pojedynczego pliku (niezależnie od globalnego Uruchom).
// Używane przez widok drzewa (dashboard) i tabelę (strona translatora).
function translateSingleFile(key, btn) {
    return jobControls.run(key,'start',btn);
}

// Zatrzymanie tłumaczenia pojedynczego pliku (przerywa po bieżącym batchu)
async function stopSingleFile(key, btn) {
    return jobControls.run(key,'pause',btn);
}

// Ustawia przycisk akcji pliku w tryb play (▶) lub stop (⏹) zależnie od statusu
function setRunButtonMode(btn, key, status) {
    if (!btn) return;
    btn.id='job-run-'+encodeURIComponent(key);btn.dataset.jobFile=key;btn.dataset.jobCommand='start';
    if (status === 'empty') { btn.style.display = 'none'; return; }
    btn.disabled = jobControls.busy(key);
    btn.style.display = '';
    if (status === 'processing' || status === 'running') {
        btn.textContent = '⏹';
        btn.classList.add('btn-run-stop');
        btn.title = t('fileMenu.stopNow');
        btn.setAttribute('aria-label',btn.title+' · '+key);
        btn.onclick = function (e) { e.stopPropagation(); stopSingleFile(key, btn); };
    } else {
        btn.textContent = '▶';
        btn.classList.remove('btn-run-stop');
        btn.title = t('fileMenu.translateNow');
        btn.setAttribute('aria-label',btn.title+' · '+key);
        btn.onclick = function (e) { e.stopPropagation(); translateSingleFile(key, btn); };
    }
}
let processRestartClient = null;
let processRestartBusy = false;
async function restartServer() {
    if (processRestartBusy) return;
    const button = document.getElementById('btn-restart-server');
    const status = document.getElementById('restart-status');
    if (!button || !status) return;
    if (!processRestartClient) {
        let storage;
        try {storage = sessionStorage;} catch {storage = null;}
        let scope=null, key='';
        try {
            scope=ScriptNekoBrowserScope.account(document);
            key=ScriptNekoBrowserScope.key(scope,'process-restart',1);
        } catch {}
        processRestartClient = ScriptNekoProcessClient.create({api:scriptNekoApi,storage,
            key,scope});
    }
    processRestartBusy = true; button.disabled = true;
    try {
        if (!processRestartClient.pending() && !(await ScriptNekoDialogs.confirm(t('settings.restartConfirm'),{tone:'warning'}))) return;
        status.textContent = t('settings.restarting');
        await processRestartClient.run();
        status.textContent = t('settings.restartDone');
        window.location.reload();
    } catch (error) {
        const localized = ['unsupported','conflict','storage','failed','timeout','invalid_response'].includes(error.code);
        status.textContent = localized ? t('process.' + error.code) : error.message;
        try {
            if (processRestartClient.pending()) {button.dataset.i18n = 'process.check'; button.textContent = t('process.check');}
        } catch {}
    } finally {
        processRestartBusy = false; button.disabled = false;
    }
}

const projectDeletionPrompts = new Set();
async function deleteProjectInternal(projectId) {
    if (projectActions.has(projectId) || projectDeletionPrompts.has(projectId)) return;
    projectDeletionPrompts.add(projectId);
    try {
        const project = window.__projectsCache?.[projectId];
        const card = document.querySelector('.project-section[data-project-id="'+projectId+'"]');
        const name = project?.name || card?.dataset.projectName || projectId;
        const folder = project?.folder || card?.dataset.folder || '';
        const choice = await ScriptNekoDialogs.confirmWithOptions(t('v3.design.projects.deleteDescription'),{
            tone:'danger', title:t('v3.design.projects.deleteTitle',{name}),confirmLabel:t('common.delete'),
            option:{label:t('v3.design.projects.deleteFiles'),help:t('v3.design.projects.deleteFilesHelp',{folder}),checked:false}
        });
        if (!choice.confirmed || projectActions.has(projectId)) return;
        await mutateProject(projectId, '', {method:'DELETE', json:{delete_folder:choice.checked}, responseType:'empty'}, () => {
            openProjectViews.delete(projectId); projectFileFilters.delete(projectId);
            void window.ScriptNekoWizardVideos?.clear(projectId).catch(()=>{});
        });
    } finally { projectDeletionPrompts.delete(projectId); }
}
async function _downloadZipFrom(url, filename) {
    try {
        const res = await scriptNekoApi.raw(url, {redirect:'error', signal:AbortSignal.timeout(120000)});
        if (!res.ok) {
            const failure = await res.json().catch(() => ({}));
            throw new Error(failure.error || t('project.downloadEmpty'));
        }
        if (!(res.headers.get('Content-Type') || '').includes('application/zip')) throw new Error(t('editor.downloadFailed'));
        const blob = await res.blob();
        const objUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(objUrl);
        return true;
    } catch (e) {
        alert(e.message || t('editor.downloadFailed'));
        return false;
    }
}

let _downloadChoice = null;
let downloadChoiceGeneration = 0;
const projectDownloads = new Set();

function downloadProjectOutput(projectId, folder) {
    if (projectDownloads.has(projectId)) return;
    ++downloadChoiceGeneration;
    _downloadChoice = Object.freeze({projectId, folder});
    const modal = document.getElementById('download-choice-modal');
    if (modal) {
        modal.querySelectorAll('[onclick^="confirmDownloadChoice"]').forEach(button => button.disabled = false);
        modal.removeAttribute('aria-busy');
        modal.classList.add('active');
    }
}

function closeDownloadChoice() {
    ++downloadChoiceGeneration;
    document.getElementById('download-choice-modal').classList.remove('active');
    _downloadChoice = null;
}

async function confirmDownloadChoice(kind) {
    const destination = _downloadChoice;
    if (!destination) { closeDownloadChoice(); return; }
    const {projectId, folder} = destination;
    if (!['ai', 'edited'].includes(kind) || projectDownloads.has(projectId)) return;
    const generation = downloadChoiceGeneration;
    projectDownloads.add(projectId);
    const modal = document.getElementById('download-choice-modal');
    const buttons = [...modal.querySelectorAll('[onclick^="confirmDownloadChoice"]')];
    const focusedChoice = buttons.includes(document.activeElement) ? document.activeElement : null;
    if (focusedChoice) {
        modal.tabIndex = -1;
        modal.focus({preventScroll:true});
    }
    buttons.forEach(button => button.disabled = true);
    modal.setAttribute('aria-busy', 'true');
    try {
        const variant = kind === 'ai' ? 'output' : 'edited';
        const success = await _downloadZipFrom(`/api/v1/projects/${encodeURIComponent(projectId)}/exports/${variant}`, `${folder}_${variant}.zip`);
        if (success && generation === downloadChoiceGeneration) closeDownloadChoice();
    } catch (error) {
        alert(error.message || t('editor.downloadFailed'));
    } finally {
        projectDownloads.delete(projectId);
        if (generation === downloadChoiceGeneration || !_downloadChoice) {
            buttons.forEach(button => button.disabled = false);
            modal.removeAttribute('aria-busy');
        }
        if (generation === downloadChoiceGeneration && focusedChoice &&
                modal.classList.contains('active') && document.activeElement === modal) {
            focusedChoice.focus({preventScroll:true});
        }
    }
}

// ==========================================
// 9. LOGI I FORMATOWANIE
// ==========================================

const translationDiagnostics = ScriptNekoTranslationDiagnostics.createUI({
    api:scriptNekoApi,document,t:(...args)=>t(...args),resolveDestination:key=>renderedJobDestinations.get(key),
    storage:{getItem:key=>sessionStorage.getItem(key),setItem:(key,value)=>sessionStorage.setItem(key,value),removeItem:key=>sessionStorage.removeItem(key)},
    confirm:message=>ScriptNekoDialogs.confirm(message)
});
function openLogsModal(fileKey) {translationDiagnostics.open(fileKey);}
function closeLogsModal() {translationDiagnostics.close();}
function switchLogsTab(event,tab) {translationDiagnostics.switchTab(event,tab);}

// Listeners
function closeSettingsDialog() {
    if (!document.getElementById('settings-modal')?.dataset.v3Panel) closeSettings();
}
document.querySelectorAll('.modal-overlay').forEach(o => o.addEventListener('click', e => {
    if(e.target===o) { closeLogsModal(); closeSettingsDialog(); if(typeof closeNewProjectWizard === 'function') closeNewProjectWizard(); if(typeof closeTemplateEditor === 'function') closeTemplateEditor(); if(typeof closeReviewModal === 'function') closeReviewModal(); }
}));
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]:not(.sn-game-library-inline)')) {
        closeLogsModal(); closeSettingsDialog(); if(typeof closeNewProjectWizard === 'function') closeNewProjectWizard(); if(typeof closeTemplateEditor === 'function') closeTemplateEditor(); if(typeof closeReviewModal === 'function') closeReviewModal();
    }
});
window.addEventListener('load', () => {
    fetchStatusSnapshot();
    if(typeof loadTemplateData === 'function') loadTemplateData();
});
// Ta funkcja musi być wywoływana przez SocketIO lub w pętli odświeżania
function updateActiveTasks(projects) {
    if (projectView) return;
    const list = document.getElementById('active-list'), container = document.getElementById('active-tasks-container');
    if (!list || !container) return;
    const cards = [];
    for (const project of Object.values(projects)) {
        const folder = project.folder;
        for (const [path, info] of Object.entries(project.files)) {
            if (!['processing','running'].includes(info.status)) continue;
            const key = folder + '/' + path, pct = fileProgress(info);
            const card = document.createElement('button');
            card.type = 'button'; card.className = 'active-task-card'; card.dataset.key = key;
            card.onclick = () => openLogsModal(key);
            card.innerHTML = `<span class="active-task-heading"><span class="active-task-name"></span><span class="active-task-progress"></span></span>
                <span class="progress"><span class="progress-bar"></span></span>`;
            card.querySelector('.active-task-name').textContent = path;
            card.querySelector('.active-task-name').title = path;
            card.querySelector('.active-task-progress').textContent = pct + '%';
            card.querySelector('.progress-bar').style.width = pct + '%';
            cards.push(card);
        }
    }
    list.replaceChildren(...cards);
    container.style.display = cards.length ? 'block' : 'none';
    const badge = document.getElementById('active-count-badge');
    if (badge) badge.textContent = cards.length;
}

// ==========================================
// USER MANAGEMENT (admin only)
// ==========================================

function openUserManagement() {
    const modal = document.getElementById('user-mgmt-modal');
    if (!modal) return;
    modal.classList.add('active');
    loadUserList();
}
function closeUserManagement() {
    document.getElementById('user-mgmt-modal').classList.remove('active');
}

async function listAccounts() {
    const users = [];
    let offset = 0;
    while (true) {
        const page = await scriptNekoApi.request(`/api/v1/users?limit=100&offset=${offset}`);
        users.push(...page.items);
        offset += page.items.length;
        if (offset >= page.total || !page.items.length) return users;
    }
}

let userListRequest = 0;
const accountMutations = new Set();
const accountForms = new WeakSet();

// Hold focus on a stable surface while controls are disabled or replaced.
// Only restore if the user has stayed here; late reads/writes must not steal
// focus from another field, tab or a reopened modal.
function holdAccountFocus(container) {
    const field = document.activeElement;
    if (!container?.contains(field) || field === container) return () => {};
    const uid = field.closest('[data-account-id]')?.dataset.accountId;
    const action = field.dataset.accountAction;
    container.tabIndex = -1; container.focus({preventScroll:true});
    return () => {
        if (document.activeElement !== container || !container.getClientRects().length) return;
        const replacement = [...container.querySelectorAll('[data-account-action]')].find(el =>
            el.dataset.accountAction === action && el.closest('[data-account-id]')?.dataset.accountId === uid);
        const target = field.isConnected && !field.disabled ? field : replacement;
        if (target && !target.disabled && target.getClientRects().length) target.focus({preventScroll:true});
    };
}

async function loadUserList() {
    const request = ++userListRequest;
    const tbody = document.getElementById('user-table-body');
    if (!tbody) return;
    try {
        const users = await listAccounts();
        if (request !== userListRequest) return;
        const restoreFocus = holdAccountFocus(tbody);
        tbody.replaceChildren();
        users.forEach(user => {
            const tr = document.createElement('tr');
            tr.dataset.accountId = user.id;
            for (const text of [user.username, t('roles.'+user.role), user.is_active ? '✅' : '❌']) {
                const td = document.createElement('td'); td.textContent = text; tr.append(td);
            }
            const actions = document.createElement('td');
            for (const [text, action, actionId] of [[user.is_active ? t('users.deactivate') : t('users.activate'), () => toggleUserActive(user.id, !user.is_active), 'activation'],
                                         [t('users.resetPw'), () => adminResetPassword(user.id), 'password']]) {
                const button = document.createElement('button');
                button.dataset.accountAction = actionId;
                button.className = 'btn-mini-user'; button.textContent = text;
                button.disabled = accountMutations.has(user.id);
                button.addEventListener('click', action); actions.append(button);
            }
            tr.append(actions); tbody.append(tr);
        });
        restoreFocus();
    } catch (error) {
        if (request === userListRequest) tbody.textContent = error.message;
    }
}

async function submitAccount(form, role, reload) {
    if (accountForms.has(form)) return;
    const fields = [...form.querySelectorAll('input,select,button')].map(el => [el, el.disabled]);
    const data = {username: form.querySelector('[name=username]').value.trim(),
        password: form.querySelector('[name=password]').value, role};
    const restoreFocus = holdAccountFocus(form);
    accountForms.add(form); fields.forEach(([el]) => { el.disabled = true; });
    try {
        await scriptNekoApi.request('/api/v1/users', {method:'POST',json:data});
        form.reset(); await reload();
    } catch (error) { alert(t('common.errorPrefix') + error.message); }
    finally { accountForms.delete(form); fields.forEach(([el, disabled]) => { el.disabled = disabled; }); restoreFocus(); }
}

function createUser(event) {
    event.preventDefault();
    return submitAccount(event.target, event.target.querySelector('[name=role]').value, loadUserList);
}

async function changeAccountActive(uid, active, reload) {
    if (accountMutations.has(uid)) return;
    accountMutations.add(uid);
    try {
        await scriptNekoApi.request(`/api/v1/users/${uid}/activation`, {method:'PUT',json:{active}});
    } catch (error) { alert(t('common.errorPrefix') + error.message); }
    finally { accountMutations.delete(uid); await reload(); }
}

function toggleUserActive(uid, active) { return changeAccountActive(uid, active, loadUserList); }

let passwordDialogUser = null, passwordDialogGeneration = 0;
function closeUserPasswordDialog() {
    passwordDialogGeneration++;
    document.getElementById('user-password-dialog').classList.remove('active');
    document.getElementById('user-password-value').value = '';
    passwordDialogUser = null;
}
function adminResetPassword(uid) {
    if (accountMutations.has(uid)) return;
    const modal = document.getElementById('user-password-dialog');
    if (!modal) return;
    passwordDialogUser = uid; passwordDialogGeneration++;
    document.getElementById('user-password-value').value = '';
    document.getElementById('user-password-status').textContent = '';
    const account = _usersTabUsers.find(user => user.id === uid);
    document.getElementById('user-password-target').textContent = account?.username || '';
    modal.querySelectorAll('input, button[type=submit]').forEach(control => control.disabled = false);
    modal.classList.add('active');
}
async function saveUserPassword(event) {
    event.preventDefault();
    const uid = passwordDialogUser, generation = passwordDialogGeneration;
    if (uid === null || accountMutations.has(uid)) return;
    const form = event.target, input = document.getElementById('user-password-value');
    if (!input.reportValidity()) return;
    const password = input.value;
    accountMutations.add(uid); form.querySelectorAll('input, button[type=submit]').forEach(control => control.disabled = true);
    try {
        await scriptNekoApi.request(`/api/v1/users/${uid}/password`, {method:'PUT',json:{password}});
        if (generation !== passwordDialogGeneration) return;
        input.value = ''; ScriptNekoUI.message(document.getElementById('user-password-status'), t('users.passwordUpdated'));
    } catch (error) {
        if (generation === passwordDialogGeneration) ScriptNekoUI.message(document.getElementById('user-password-status'), error.message, true);
    } finally {
        accountMutations.delete(uid);
        if (generation === passwordDialogGeneration) form.querySelectorAll('input, button[type=submit]').forEach(control => control.disabled = false);
    }
}
document.getElementById('user-password-dialog')?.addEventListener('click', event => {if (event.target === event.currentTarget) closeUserPasswordDialog();});
const passwordDialog = document.getElementById('user-password-dialog');
if (passwordDialog) new MutationObserver(() => {
    if (!passwordDialog.classList.contains('active') && passwordDialogUser !== null) closeUserPasswordDialog();
}).observe(passwordDialog, {attributes:true,attributeFilter:['class']});

// ==========================================
// USERS TAB (global settings — ranks + project assignment)
// ==========================================

// PUT replaces the full role set. Keep the same six choices as Team and roles.
const GLOBAL_RANKS = [
    ['translator', 'roles.translator'], ['editor', 'roles.editor'], ['proofreader', 'roles.proofreader'],
    ['graphics_editor', 'v3.config.graphicsEditor'], ['graphics_reviewer', 'v3.config.graphicsReviewer'],
    ['graphics_ai', 'v3.config.graphicsAI']
];
let _usersTabUsers = [];
let _usersTabProjectList = [];
let _usersTabRequest = 0;
const _usersTabSaving = new Set();

function _usersTabProjects() {
    return _usersTabProjectList.filter(project => project.status !== 'draft');
}

async function loadUsersTab() {
    void window.ScriptNekoModuleAccessSettings?.load();
    const box = document.getElementById('users-tab-list');
    if (!box) return;
    const request = ++_usersTabRequest;
    try {
        const [users, projects] = await Promise.all([listAccounts(), listAccessProjects()]);
        if (request !== _usersTabRequest) return;
        _usersTabProjectList = projects;
        _usersTabUsers = users;
        const selections = new Map([...box.querySelectorAll('[data-account-id]')].map(row =>
            [row.dataset.accountId, row.querySelector('select')?.value]));
        const restoreFocus = holdAccountFocus(box);
        const visibleProjects = _usersTabProjects();
        const options = visibleProjects.map(p => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`).join('');
        box.innerHTML = users.map(u => {
            const isAdmin = u.role === 'admin';
            const projLine = isAdmin
                ? `<span class="user-proj-all">${escapeHtml(t('users.adminAllProjects'))}</span>`
                : `<select data-account-action="project" aria-label="${escapeHtml(t('users.projects') + ' — ' + u.username)}" ${_usersTabSaving.has(u.id) ? 'disabled' : ''} class="form-select" onchange="renderUserProjPanel(${u.id}, this.value)">
                       <option value="">${escapeHtml(t('users.selectProject'))}</option>${options}
                   </select>
                   <div class="user-proj-panel" id="user-proj-panel-${u.id}"></div>`;
            return `
            <div class="user-row-card sn-settings-user-card" data-account-id="${u.id}">
                <div class="user-row-head">
                    <span class="sn-settings-user-avatar" aria-hidden="true">${escapeHtml(Array.from(u.username).slice(0,2).join('').toUpperCase())}</span><b>${escapeHtml(u.username)}</b>
                    <span class="sn-settings-badge">${escapeHtml(t(isAdmin ? 'roles.admin' : 'roles.user'))}</span>
                    <span class="sn-settings-badge${u.is_active ? ' sn-settings-badge-active' : ''}">${escapeHtml(t(u.is_active ? 'v3.settingsDesign.global.active' : 'users.inactive'))}</span>
                    <div class="sn-settings-actions"><button data-account-action="password" type="button" class="btn btn-secondary btn-mini-user" onclick="adminResetPassword(${u.id})">${escapeHtml(t('users.resetPw'))}</button>
                    <button data-account-action="activation" type="button" class="btn btn-secondary btn-mini-user" onclick="toggleUserActiveTab(${u.id}, ${!u.is_active})">${u.is_active ? escapeHtml(t('users.deactivate')) : escapeHtml(t('users.activate'))}</button></div>
                </div>
                <div class="user-row-line"><span class="user-row-label">${escapeHtml(t('users.projects'))}</span>${projLine}</div>
            </div>`;
        }).join('');
        for (const [uid, projectId] of selections) {
            const select = box.querySelector(`[data-account-id="${uid}"] select`);
            if (select && visibleProjects.some(project => project.id === projectId)) {
                select.value = projectId; renderUserProjPanel(Number(uid), projectId);
            }
        }
        restoreFocus();
    } catch (error) {
        if (request !== _usersTabRequest) return;
        box.textContent = error.message;
    }
}

// Panel rang dla wybranego z dropdownu projektu.
// Zaznaczenie dowolnej rangi automatycznie nadaje dostęp do edytora dialogów
// (0 rang = brak dostępu) — synchronizuje to backend przy zapisie rang.
function renderUserProjPanel(uid, projectId) {
    const u = _usersTabUsers.find(x => x.id === uid);
    const panel = document.getElementById(`user-proj-panel-${uid}`);
    if (!u || !panel) return;
    panel.dataset.projectId = projectId;
    panel.replaceChildren();
    if (!projectId) return;
    const roles = ((u.project_roles || {})[projectId]) || [];
    const notice = document.createElement('small');notice.className='sn-role-hint';notice.textContent=t('users.roleAutoSave');panel.append(notice);
    GLOBAL_RANKS.forEach(([role, labelKey]) => {
        const label = document.createElement('label');
        label.className = 'user-rank-chk';
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.dataset.role = role;
        input.dataset.accountAction = 'role-' + role;
        input.checked = roles.includes(role);
        input.disabled = _usersTabSaving.has(uid);
        input.addEventListener('change', () => tabToggleProjRole(uid, projectId, input));
        label.append(input, document.createTextNode(' ' + t(labelKey)));
        panel.append(label);
    });
}

async function tabToggleProjRole(uid, projectId, el) {
    if (_usersTabSaving.has(uid)) return;
    const panel = el.closest('.user-proj-panel');
    const roles = Array.from(panel.querySelectorAll('input[data-role]:checked')).map(c => c.dataset.role);
    _usersTabSaving.add(uid);
    const restoreFocus = holdAccountFocus(document.getElementById('users-tab-list'));
    // One outstanding write per account; replacing the panel must not unlock it.
    panel.closest('.user-row-card').querySelectorAll('input, select').forEach(c => { c.disabled = true; });
    try {
        const project = _usersTabProjectList.find(project => project.id === projectId);
        if (!project) throw new Error(t('users.projectNotFound'));
        await scriptNekoApi.request(`/api/v1/projects/${encodeURIComponent(project.id)}/members/${uid}/roles`, {
            method: 'PUT', json: {roles}
        });
    } catch (error) {
        alert(t('common.errorPrefix') + error.message);
    } finally {
        _usersTabSaving.delete(uid);
        // An ACK describes our commit, not a later write by another administrator.
        // Reconcile even after an uncertain failure; the GET generation also
        // invalidates list requests started before the mutation completed.
        await loadUsersTab();
        restoreFocus();
    }
}

function createUserFromTab(event) {
    event.preventDefault();
    const rank = event.target.querySelector('[name=rank]').value;
    return submitAccount(event.target, rank === 'admin' ? 'admin' : 'translator', loadUsersTab);
}

function toggleUserActiveTab(uid, active) { return changeAccountActive(uid, active, loadUsersTab); }

// ==========================================
// PROJECT ACCESS MANAGEMENT
// ==========================================

async function listAccessProjects() {
    const projects = [];
    let offset = 0;
    while (true) {
        const page = await scriptNekoApi.request(`/api/v1/projects?limit=100&offset=${offset}`);
        projects.push(...page.items);
        offset += page.items.length;
        if (offset >= page.total || !page.items.length) return projects;
    }
}

let projectAccessRequest = 0;
const projectAccessSaving = new Set();

function openProjectAccess(folder) {
    const modal = document.getElementById('project-access-modal');
    if (!modal) return;
    modal.dataset.folder = folder;
    document.getElementById('access-project-name').textContent = folder;
    modal.classList.add('active');
    return loadProjectAccess(folder);
}
function closeProjectAccess() {
    ++projectAccessRequest;
    document.getElementById('project-access-modal').classList.remove('active');
}

async function loadProjectAccess(folder) {
    const modal = document.getElementById('project-access-modal');
    const list = document.getElementById('access-user-list');
    if (!list || modal.dataset.folder !== folder) return;
    const request = ++projectAccessRequest;
    const current = () => request === projectAccessRequest && modal.classList.contains('active') && modal.dataset.folder === folder;
    const restoreFocus = holdAccountFocus(list);
    delete modal.dataset.projectId;
    list.textContent = t('common.loading');
    try {
        const [projects, users] = await Promise.all([listAccessProjects(), listAccounts()]);
        if (!current()) return;
        const project = projects.find(item => item.folder === folder);
        if (!project) throw new Error(t('users.projectNotFound'));
        const members = await scriptNekoApi.request(`/api/v1/projects/${project.id}/members`);
        if (!current()) return;
        modal.dataset.projectId = project.id;
        const assigned = new Set(members.items.map(user => user.id));
        list.replaceChildren();
        users.forEach(user => {
            const row = document.createElement('div'); row.className = 'user-row-card';
            row.dataset.accountId = user.id;
            const label = document.createElement('span');
            label.textContent = `${user.username} [${t('roles.'+user.role)}]${user.is_active ? '' : ' — '+t('users.inactive')}`;
            const has = assigned.has(user.id);
            const button = document.createElement('button'); button.className = 'btn-mini-user';
            button.dataset.accountAction = 'access';
            button.textContent = has ? t('users.revoke') : t('users.grant');
            button.disabled = projectAccessSaving.has(`${project.id}:${user.id}`) || (!has && !user.is_active);
            button.addEventListener('click', () => toggleProjectAccess(folder, user.id, has));
            row.append(label, button); list.append(row);
        });
        if (!users.length) list.textContent = t('users.noAccounts');
    } catch (error) {
        if (!current()) return;
        list.textContent = error.message;
        const retry = document.createElement('button'); retry.className = 'btn-mini-user'; retry.textContent = t('common.retry');
        retry.addEventListener('click', () => loadProjectAccess(folder)); list.append(retry);
    } finally {
        if (current()) restoreFocus();
    }
}

async function toggleProjectAccess(folder, uid, hasAccess) {
    const modal = document.getElementById('project-access-modal');
    const projectId = modal?.dataset.projectId;
    if (!projectId || modal.dataset.folder !== folder || !modal.classList.contains('active')) return;
    const key = `${projectId}:${uid}`;
    if (projectAccessSaving.has(key)) return;
    projectAccessSaving.add(key);
    const owner = projectAccessRequest;
    const restoreFocus = holdAccountFocus(document.getElementById('access-user-list'));
    modal.querySelectorAll('#access-user-list button').forEach(button => { button.disabled = true; });
    try {
        await scriptNekoApi.request(`/api/v1/projects/${projectId}/members/${uid}`, {
            method: hasAccess ? 'DELETE' : 'PUT', responseType: 'empty'
        });
    } catch (error) {
        if (owner === projectAccessRequest) alert(t('common.errorPrefix') + error.message);
    } finally {
        projectAccessSaving.delete(key);
        const sameView = owner === projectAccessRequest;
        if (modal.dataset.folder === folder && modal.classList.contains('active')) await loadProjectAccess(folder);
        if (sameView) restoreFocus();
    }
}

// ==========================================
// COMMENTS & HISTORY
// ==========================================

/* Review discussion lifetime is per canonical project/document/entry, never a filename. */
(() => {
    'use strict';
    const drafts = new Map();
    let current = null;
    const el = id => document.getElementById(id);
    const label = key => window.t('review.' + key);
    const api = (url, options) => window.scriptNekoApi.request(url, options);
    const active = owner => current === owner;

    function message(container, text, retry) {
        container.replaceChildren(document.createTextNode(text));
        if (retry) {
            const button = document.createElement('button');
            button.type = 'button'; button.className = 'btn review-discussion-action btn-sm';
            button.textContent = label('retry'); button.addEventListener('click', retry);
            container.append(button);
        }
    }
    function form() {
        const state = current?.state;
        el('review-comment-input').value = state?.text || '';
        el('review-comment-input').disabled = !state || state.pending;
        el('review-comment-submit').disabled = !state || state.pending || !state.text.trim();
        el('review-comment-status').textContent = state?.message || '';
        el('review-comment-form').setAttribute('aria-busy', String(!!state?.pending));
    }
    function card(row, history) {
        const item = document.createElement('article'); item.className = 'review-discussion-item';
        const meta = document.createElement('div'); meta.className = 'review-discussion-meta';
        meta.textContent = [row.username || label('unknownAuthor'), row.created_at || row.edited_at || ''].join(' · ');
        item.append(meta);
        if (history) {
            for (const [key, value] of [['before', row.old_text], ['after', row.new_text]]) {
                const text = document.createElement('p'); text.textContent = label(key) + ': ' + (value || ''); item.append(text);
            }
        } else {
            const text = document.createElement('p'); text.className = 'review-comment-body'; text.tabIndex = 0;
            text.textContent = row.comment_text; item.append(text);
        }
        return item;
    }
    function pagination() {
        let nav = el('review-comments-pages');
        if (!nav) {
            nav = document.createElement('nav'); nav.id = 'review-comments-pages';
            nav.className = 'review-comments-pagination';
            nav.setAttribute('aria-label', window.t('comments.pages'));
            el('review-comments').before(nav);
        }
        return nav;
    }
    function pages(owner, result, focused) {
        const nav = pagination(); nav.replaceChildren();
        const status = document.createElement('span'); status.setAttribute('role', 'status');
        status.textContent = window.t('comments.results').replace('{start}', result.total ? result.offset+1 : 0)
            .replace('{end}', result.offset+result.comments.length).replace('{total}', result.total);
        nav.append(status);
        const last = Math.max(0, Math.floor((result.total-1)/result.limit)*result.limit);
        function button(key, text, selection, disabled) {
            const button = document.createElement('button'); button.type = 'button';
            button.className = 'btn review-discussion-action btn-sm'; button.dataset.reviewPage = key;
            button.textContent = text; button.disabled = disabled;
            button.setAttribute('aria-label', window.t('tasks.'+key));
            button.title = button.getAttribute('aria-label');
            button.onclick = () => load(owner, 'comments', selection, true); nav.append(button);
        }
        if (result.total > result.limit) {
            button('first', '«', {offset:0}, result.offset === 0);
            button('previous', '‹', {offset:Math.max(0,result.offset-result.limit)}, result.offset === 0);
            button('next', '›', {offset:Math.min(last,result.offset+result.limit)}, result.offset >= last);
            button('last', '»', {offset:'last'}, result.offset >= last && owner.selection.offset === 'last');
        }
        if (focused) (nav.querySelector(`[data-review-page="${focused}"]:not(:disabled)`) || el('review-discussion-refresh')).focus({preventScroll:true});
    }
    async function load(owner, resource, selection, scroll = false) {
        if (!active(owner)) return false;
        const comments = resource === 'comments';
        if (comments && selection) owner.selection = selection;
        selection = owner.selection;
        const request = ++owner.requests[resource];
        const container = el('review-' + resource), nav = comments ? pagination() : null;
        const focused = nav?.contains(document.activeElement) ? document.activeElement.dataset.reviewPage : null;
        nav?.querySelectorAll('button').forEach(button => button.disabled = true);
        container.setAttribute('aria-busy', 'true');
        message(container, label('discussionLoading'));
        try {
            const query = comments ? '?' + new URLSearchParams({limit:'20', ...selection}) : '';
            const result = await api(owner.url + '/' + resource + query);
            if (!active(owner) || request !== owner.requests[resource]) return false;
            const restoreFocus = focused && (document.activeElement === document.body || nav.contains(document.activeElement));
            container.replaceChildren();
            const rows = result[resource];
            if (comments) {
                owner.selection = selection.offset === 'last' ? {offset:'last'} : {offset:result.offset};
                pages(owner, result, restoreFocus ? focused : null);
            }
            if (!rows.length) message(container, label(comments ? 'noComments' : 'noHistory'));
            for (const row of rows) {
                const item = card(row, !comments);
                if (comments) { item.dataset.commentId = row.id; item.tabIndex = -1; }
                if (comments && row.can_delete) {
                    const button = document.createElement('button'); button.type = 'button';
                    button.className = 'btn review-discussion-action btn-sm'; button.textContent = label('deleteComment');
                    button.disabled = owner.state.deleting.has(row.id);
                    button.addEventListener('click', () => remove(owner, row.id, button)); item.append(button);
                }
                container.append(item);
            }
            if (comments && scroll) {
                const target = selection.around ? container.querySelector(`[data-comment-id="${selection.around}"]`) : nav;
                (target || nav).scrollIntoView({block:'nearest'});
                if (selection.around && target) target.focus({preventScroll:true});
            }
            return true;
        } catch (error) {
            if (!active(owner) || request !== owner.requests[resource]) return false;
            if (comments && selection.around && error.status === 404) {
                // A receipt confirms creation even if someone has since deleted the comment.
                const loaded = await load(owner, resource, {offset:'last'}, scroll);
                if (loaded && active(owner)) { owner.state.message = label('savedCommentMissing'); form(); }
                return loaded;
            }
            nav?.replaceChildren();
            message(container, error.message, () => load(owner, resource));
            if (focused) container.querySelector('button')?.focus({preventScroll:true});
            return false;
        } finally {
            if (active(owner) && request === owner.requests[resource]) container.setAttribute('aria-busy', 'false');
        }
    }
    async function remove(owner, identity, button) {
        if (!active(owner) || owner.state.deleting.has(identity)) return;
        const focused = document.activeElement === button;
        owner.state.deleting.add(identity); button.disabled = true;
        try {
            if (!(await ScriptNekoDialogs.confirm(label('deleteConfirm'),{tone:'danger'})) || !active(owner)) return;
            await api(owner.url + '/comments/' + identity, {method: 'DELETE'});
            owner.state.message = '';
        } catch (error) { owner.state.message = error.message; }
        finally {
            owner.state.deleting.delete(identity);
            if (current?.state === owner.state) form();
            if (active(owner)) {
                await load(owner, 'comments');
                if (focused && active(owner) && document.activeElement === document.body)
                    (el('review-comments').querySelector('button') || el('review-discussion-refresh')).focus({preventScroll:true});
            }
        }
    }
    async function submit(event) {
        event.preventDefault();
        const owner = current, state = owner?.state;
        if (!state || state.pending || !state.text.trim()) return;
        const text = state.text.trim();
        if (state.operation?.text !== text) state.operation = {text, operation_id: window.scriptNekoApi.operationId()};
        state.pending = true; state.message = label('discussionSaving'); form();
        let saved;
        try {
            saved = await api(owner.url + '/comments', {json: state.operation});
            if (state.text.trim() === text) state.text = '';
            state.operation = null; state.message = label('commentSaved');
        } catch (error) { state.message = error.message; }
        finally {
            state.pending = false;
            if (current?.state === state) form();
            if (active(owner)) await load(owner, 'comments', saved ? {around:saved.comment_id} : undefined, !!saved);
        }
    }
    window.resetReviewDiscussion = () => {
        current = null;
        if (!el('review-comment-form')) return;
        el('review-extras-context').textContent = label('chooseUnit');
        for (const resource of ['comments', 'history']) {
            el('review-' + resource).replaceChildren(); el('review-' + resource).setAttribute('aria-busy', 'false');
        }
        el('review-comments-pages')?.replaceChildren();
        form();
    };
    window.loadReviewExtras = row => {
        if (!el('review-comment-form')) return;
        const url = '/api/v1/projects/' + encodeURIComponent(row.project_id) + '/documents/' + encodeURIComponent(row.document_id) + '/entries/' + row.entry_id + '/review';
        if (current?.url === url) return;
        if (!drafts.has(url)) drafts.set(url, {text: '', operation: null, pending: false, message: '', deleting: new Set()});
        current = {url, state: drafts.get(url), selection:{offset:'last'}, requests: {comments: 0, history: 0}};
        pagination().replaceChildren();
        el('review-extras-context').textContent = row.id;
        form(); return Promise.all([load(current, 'comments'), load(current, 'history')]);
    };
    document.addEventListener('DOMContentLoaded', () => {
        if (!el('review-comment-form')) return;
        el('review-comment-form').addEventListener('submit', submit);
        el('review-comment-input').addEventListener('input', event => {
            if (!current) return;
            current.state.text = event.target.value;
            el('review-comment-submit').disabled = current.state.pending || !event.target.value.trim();
        });
        el('review-discussion-refresh').addEventListener('click', () => {
            if (current) { load(current, 'comments'); load(current, 'history'); }
        });
        window.resetReviewDiscussion();
    });
})();


// ==========================================
// GLOSSARY
// ==========================================

let reviewGlossary = null, reviewGlossaryProject = null, reviewGlossaryGeneration = 0;
const reviewGlossaryClients = new Map();
async function loadGlossary(projectId) {
    const container = document.getElementById('review-glossary');
    if (!container || !projectId) return;
    reviewGlossaryProject = projectId;
    if (!reviewGlossaryClients.has(projectId)) reviewGlossaryClients.set(projectId,
        ScriptNekoGlossaryClient((path, method='GET', body=null) => scriptNekoApi.result(path, {method, ...(body ? {json:body} : {})}),
            `/api/v1/projects/${encodeURIComponent(projectId)}/review/glossary`));
    const client = reviewGlossary = reviewGlossaryClients.get(projectId);
    const generation = ++reviewGlossaryGeneration;
    const result = await client.read();
    if (generation !== reviewGlossaryGeneration) return;
    container.replaceChildren();
    if (!result.success) { container.textContent = result.error; return; }
    for (const row of result.terms) {
        const item = document.createElement('div'); item.className = 'gls-item';
        const text = document.createElement('span'); text.textContent = `${row.term} → ${row.translation} ${row.notes}`;
        const button = document.createElement('button'); button.type='button'; button.textContent='✕';
        button.addEventListener('click', () => { if (reviewGlossary === client) deleteGlossaryTerm(row.id); });
        item.append(text, button); container.append(item);
    }
}
async function deleteGlossaryTerm(id) {
    const client = reviewGlossary, project = reviewGlossaryProject, base = client?.snapshot();
    if (!base) return;
    const result = await client.save(base.terms.filter(row => row.id !== id), base);
    if (result.success && client === reviewGlossary) loadGlossary(project);
    else if (!result.success) alert(result.error);
}

// ==========================================
// TRANSLATION MEMORY
// ==========================================

let tmReviewGeneration = 0;
let tmReviewController = null;

function resetReviewTM() {
    ++tmReviewGeneration;
    tmReviewController?.abort();
    tmReviewController = null;
    document.getElementById('tm-suggestions')?.replaceChildren();
}

function fetchTMSuggestions(projectId, sourceText) {
    resetReviewTM();
    const generation = tmReviewGeneration;
    const target = window._activeReviewTextarea || document.getElementById('review-target-input');
    const isCurrent = () => generation === tmReviewGeneration && target === (window._activeReviewTextarea || document.getElementById('review-target-input'));
    const container = document.getElementById('tm-suggestions');
    if (!container || !projectId || !sourceText?.trim()) {
        if (container) container.innerHTML = '';
        return;
    }
    tmReviewController = new AbortController();
    return window.scriptNekoApi.result(`/api/v1/projects/${encodeURIComponent(projectId)}/review/translation-memory/suggestions`, {
        method: 'POST', json: {source: sourceText}, signal: tmReviewController.signal
    }).then(res => {
        if (!isCurrent()) return;
        container.innerHTML = '';
        if (!res.success || !res.suggestions.length) return;
        res.suggestions.forEach(function(s) {
            if (!s.target_text || s.target_text === target?.value) return;
            const div = document.createElement('button');
            div.type = 'button';
            div.style.cssText = 'display:block;width:100%;text-align:start;white-space:pre-wrap;overflow-wrap:anywhere;padding:6px 8px;background:var(--surface);color:var(--text);border-radius:5px;margin-bottom:4px;font-size:11px;cursor:pointer;border:1px solid var(--border);';
            const match = s.match_type === 'exact' ? t('tm.exact') : s.match_type === 'normalized' ? t('tm.normalized') : `${t('tm.similarity')}: ${Math.floor(s.similarity * 100)}%`;
            div.innerHTML =
                '<div style="color:var(--muted)">' + escapeHtml(s.source_text) + '</div>' +
                '<div style="margin-top:2px">' + escapeHtml(s.target_text) + '</div>' +
                '<div style="color:var(--muted);font-size:10px;margin-top:2px">' + escapeHtml(`${match} · ${t('tm.saves')}: ${s.usage_count}`) + '</div>';
            div.addEventListener('click', function() {
                if (isCurrent() && target && !target.readOnly) { target.value = s.target_text; target.dispatchEvent(new Event('input')); target.dispatchEvent(new Event('change')); }
            });
            container.appendChild(div);
        });
    }).catch(() => { if (isCurrent()) container.replaceChildren(); });
}

function escapeHtml(str) {
    return String(str ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#039;');
}
