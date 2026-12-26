(() => {
'use strict';
// Capture the host asset URL while this classic script owns currentScript.
// The matched ESM pair keeps teardown on fetch instead of starting an XHR in pagehide.
const editorTransportReady = ScriptNekoEditorRealtime.loadPollingTransport({
    origin: window.location.origin, scriptUrl: document.currentScript.src,
    importModule: url => import(url), installIo: factory => { window.io = factory; },
    fetch: (url, options) => fetch(url, options)
});
let pollingTransport = null;
const editorConfig = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
const FOLDER = editorConfig.FOLDER;
const TARGET_LOCALE = editorConfig.TARGET_LOCALE;
const SERVER_PYTHON = editorConfig.SERVER_PYTHON;
const SERVER_APPDIR = editorConfig.SERVER_APPDIR;
const SERVER_DATADIR = editorConfig.SERVER_DATADIR;
const LOCAL_OVERLAY_ALLOWED = editorConfig.LOCAL_OVERLAY_ALLOWED;
const IS_ADMIN = editorConfig.IS_ADMIN;
const GUEST_LINK_ONLY = editorConfig.guestLinkOnly;
const USER_ID = editorConfig.USER_ID;
const USER_ROLES = editorConfig.USER_ROLES;
// Module switches are a presentation ceiling; every request is authorized again by the server.
let moduleAccessStale=false;
function moduleAllowed(name) { return !moduleAccessStale && (editorConfig.MODULE_ACCESS===undefined || editorConfig.MODULE_ACCESS?.[name]===true); }
// Limit etapu pipeline wg rangi: tłumacz→translated, korektor→edited, redaktor→approved
const RANK_MAX_IDX = { translator: 1, proofreader: 2, editor: 3 };
function maxPipelineIdx() {
    if (GUEST_LINK_ONLY) return 1;
    if (IS_ADMIN) return 3;
    const idxs = USER_ROLES.map(r => RANK_MAX_IDX[r]).filter(x => x !== undefined);
    return idxs.length ? Math.max(...idxs) : editorConfig.isLoggedIn ? 0 : 1;
}
let _currentUserName = editorConfig.username;
const PLACEHOLDER_AVATAR = window.PLACEHOLDER_AVATAR;
const createEditorLifetime = () => ScriptNekoEditorLifetime.create(window,
    () => console.error('Editor resource cleanup failed'));
const editorBackground = createEditorLifetime();
const editorPageBoundary = createEditorLifetime();
let editorBackgroundMounted = false;
function mountEditorBackground() {
    if (editorBackgroundMounted) return;
    editorBackgroundMounted = true;
    editorBackground.own(() => { editorBackgroundMounted = false; });
    editorBackground.listen(document, 'v3:project-members-changed', event => {
        if (!GUEST_LINK_ONLY && !moduleAccessStale && event.detail?.projectId === editorConfig.PROJECT_ID) void loadProjectUsers();
    });
    if (editorConfig.isLoggedIn && !GUEST_LINK_ONLY) {
        void loadNotifications();
    }
}

let resumeFileStartup = null;
/** @type {() => void} */
let finishForegroundStartup = () => {};
/** @type {Promise<void>} */
let foregroundStartup = new Promise(resolve => { finishForegroundStartup = resolve; });
let editorLanguageReady = false, editorCoreInitialized = false, startupSyncScheduled = false;
let initialFileRefresh = null;
/** @type {number | null} */
let startupSelectionGeneration = null;
let startupSelectionSuperseded = false;
const initialStartupEntryLink = (() => {
    const query = new URLSearchParams(window.location.search);
    const file = query.get('file'), entry = query.get('entry'), id = Number(entry);
    return file && Number.isSafeInteger(id) && id > 0 ? Object.freeze({file, entry}) : null;
})();
let startupEntryLinkRetired = false;
/** @type {null | (() => boolean)} */
let foregroundStartupOwner = null;
function openImportReview(recipe, file, opener) { return imports.openReview(recipe, file, opener); }
const editorDraftStorage = ScriptNekoDrafts.storageForWindow(window,
    new URLSearchParams(window.location.search).get('standalone_overlay') === '1');
const editorDraftScope = ScriptNekoBrowserScope.editor(document, editorConfig.PROJECT_ID);
const editDrafts = new ScriptNekoDrafts({storage:editorDraftStorage, scope:editorDraftScope,
    key:ScriptNekoBrowserScope.key(editorDraftScope, 'editor-drafts', 1)});
const entryEdits = ScriptNekoEntryEdits.createClient({request:(...args) => window.scriptNekoApi.result(...args),
    storage:editorDraftStorage,
    key:ScriptNekoBrowserScope.key(editorDraftScope, 'entry-commands', 1), scope:editorDraftScope, id:() => scriptNekoOperationId()});
const dialogue = new ScriptNekoDialogue({drafts: editDrafts, send: body => entryEdits.saveDraft(body)});
const preferences=ScriptNekoEditorPreferences.create({document,createLifetime:createEditorLifetime,
    readPreference:lsGet,writePreference:lsSet,
    readGlobal:key=>{try{return localStorage.getItem(key);}catch{return null;}},
    writeGlobal:(key,value)=>{try{localStorage.setItem(key,value);}catch{}},t,
    spelling:ScriptNekoSpellingSettings.get({api:window.scriptNekoApi,document,t}),targetLocale:TARGET_LOCALE,
    spellcheckOverlay:(enabled,language)=>overlay.spellcheck(enabled,language),
    refreshTags:()=>{if(dialogue.current)entryView.source(dialogue.current);entryView.backdrop();},
    refreshCounters:()=>entryView.counters(),
    markCommentsSeen:()=>commentPanel.markCommentsSeen()});

const entryView = ScriptNekoEditorEntryView.create({document,isAdmin:IS_ADMIN,canEdit:moduleAllowed('dialogues') && maxPipelineIdx()>0,createLifetime:createEditorLifetime,
    t,esc,fmtDate,renderSource:source=>renderTagPills(highlightGlossary(source)),inlineGlossary:source=>renderInlineGlossary(source),
    renderAvatar:speaker=>media.renderAvatar(speaker),updatePipeline:()=>updatePipelineUI(),tagHighlight:()=>_tagHighlightEnabled(),
    previous:prevDialogue,next:nextDialogue,galleryStep:direction=>attachGalleryStep(direction),closeGallery:()=>closeAttachmentGallery()});
const editing = ScriptNekoEditorEditing.create({document,canEdit:moduleAllowed('dialogues') && maxPipelineIdx()>0,createLifetime:createEditorLifetime,drafts:editDrafts,view:entryView,
    selected:()=>dialogue.current?Object.freeze({...dialogue.current}):null,
    findEntry:id=>{const entry=dialogue.entries.find(row=>row.id===id);return entry?Object.freeze({...entry}):null;},
    cancelAutosave:()=>dialogue.cancelAutosave(),
    input:(entry,text,flush)=>dialogue.input(dialogue.entries.find(row=>row.id===entry.id),text,flush),
    save:(entry,content)=>dialogue.save(dialogue.entries.find(row=>row.id===entry.id)||{...entry},content),metadata:entryEdits,
    accept:entry=>{const row=dialogue.entries.find(row=>row.id===entry.id);if(row&&row.revision<=entry.revision)Object.assign(row,entry);},
    refreshView:()=>{if(dialogue.current)showDialogue(dialogue.index,{restored:true});},
    changed:()=>{hook.refreshIndex();void loadFiles();if(_hasAdvFilter())void search.refreshFilters();},
    overlayTarget:()=>overlay.target(),
    refreshOverlay:()=>overlay.render(),t,toast});
const {capture:captureDraft,flush:flushSave,save:doSave,writeMetadata:writeEntryMetadata}=editing;
// The assistant asks the editor owner for a canonical selection at send time.
// A pending translation is saved through the editing owner before AI admission.
editorPageBoundary.listen(document,'editor:assistant-selection-request',event=>{
    if(!(event instanceof CustomEvent)||event.detail?.project_id!==editorConfig.PROJECT_ID||typeof event.detail.respond!=='function')return;
    const entry=dialogue.current,documentId=entry?.document_id||dialogue.file?.document_id;
    if(!moduleAllowed('dialogues')||!entry||!documentId){event.detail.respond(null);return;}
    const selection={document_id:documentId,entry_id:entry.id};
    captureDraft();const draft=editDrafts.get(entry.id);
    event.detail.respond(draft?editing.save(entry.id,draft.content,entry).then(saved=>{if(!saved)throw new Error('Selected dialogue is not saved');return selection;}):selection);
});
const {warnTags:warnTagsIfNeeded}=entryView;
// Theme API 4 and mobile still call these public actions through Window.
// R6 migrates every consumer together with the versioned theme contract.
function onTargetInput() { return editing.input(); }
function toggleLock() { return editing.toggleLock(); }
function closeLockModal() { return editing.closeLockModal(); }
function confirmLock() { return editing.confirmLock(); }
function updateCharCounters() { return entryView.counters(); }
function syncTagBackdrop() { return entryView.backdrop(); }

const recoverEditorDrafts=document.createElement('button');recoverEditorDrafts.type='button';
recoverEditorDrafts.id='editor-recover-drafts';recoverEditorDrafts.className='btn-editor';
recoverEditorDrafts.dataset.i18n='draftRecovery.title';
recoverEditorDrafts.textContent=t('draftRecovery.title');
let historicalEditorDrafts;try {historicalEditorDrafts=ScriptNekoDraftRecovery.collect(sessionStorage);} catch {}
recoverEditorDrafts.hidden=!historicalEditorDrafts?.items.length && !historicalEditorDrafts?.failures.length;
recoverEditorDrafts.onclick=()=>{
    const entry=dialogue.current, generation=dialogue.generation;
    if (!entry) {toast(t('draftRecovery.chooseEntry'),'err');return;}
    let storage;try {storage=sessionStorage;} catch {}
    ScriptNekoDraftRecovery.open({document,storage,destination:String(entry.unit_id || entry.id),t,apply:text=>{
        if (generation!==dialogue.generation || dialogue.current!==entry || entry.is_locked || editDrafts.get(entry.id)?.request) return false;
        if(!editing.prepare(entry.id,text))return false;
        toast(t('draftRecovery.prepared'),'ok');return true;
    }});
};
if (!recoverEditorDrafts.hidden) document.getElementById('save-indicator').after(recoverEditorDrafts);


const suggestions = ScriptNekoSuggestions({
    memoryApi:(...args)=>projectApi(...args),
    selected:()=>dialogue.current?Object.freeze({id:dialogue.current.id,source_text:dialogue.current.source_text}):null,
    beginRead:name=>dialogue.task(name),cancelRead:name=>dialogue.cancelTask(name),createLifetime:createEditorLifetime,
    aiApi: (...args) => projectApi(...args), document, t: (...args) => t(...args),
    onInput: () => onTargetInput(), onError: message => toast(message, 'err')});
const {resetTM, fetchTM, applyTM, aiTranslate, useAiTranslation}=suggestions;

function selectedTaskContext() {
    const row=dialogue.current;
    return row?Object.freeze({document_id:row.document_id,file_key:row.file_key||dialogue.file?.file_key||'',entry_id:row.id,unit_id:row.unit_id}):null;
}
const tasks = ScriptNekoTasks({projectId:editorConfig.PROJECT_ID,api:(...args)=>projectApi(...args),lookupEntry:id=>projectApi(`/entries/${id}/location`),
    attachmentRequest:(path,options)=>scriptNekoApi.result('/api/v1/projects/'+encodeURIComponent(editorConfig.PROJECT_ID)+path,options),
    attachmentUrl:(taskId,id)=>'/api/v1/projects/'+encodeURIComponent(editorConfig.PROJECT_ID)+'/tasks/'+taskId+'/attachments/'+id+'/content',
    attachmentArchiveUrl:taskId=>'/api/v1/projects/'+encodeURIComponent(editorConfig.PROJECT_ID)+'/tasks/'+taskId+'/attachments/archive',
    document,window,createLifetime:createEditorLifetime,operationId:()=>scriptNekoApi.operationId(),
    readPreference:lsGet,writePreference:lsSet,
    projectName:editorConfig.PROJECT_NAME,currentUserName:()=>_currentUserName,
    canAccess:()=>!GUEST_LINK_ONLY && moduleAllowed('tasks'),isLoggedIn:()=>IS_LOGGED_IN,getUsers:()=>workflow.users(),t:(...args)=>t(...args),esc,fmtDate,toast,confirm:(message,options)=>ScriptNekoDialogs.confirm(message,options),
    selectedContext:selectedTaskContext,
    captureNavigation:()=>dialogue.task('tasks-reference').isCurrent,navigate:gotoEntryById});
const dialogueTags = moduleAllowed('dialogues') && editorConfig.isLoggedIn && !GUEST_LINK_ONLY && document.getElementById('dialogue-tags')
    ? ScriptNekoDialogueTags.create({document,window,projectId:editorConfig.PROJECT_ID,
        api:window.scriptNekoApi,storage:editorDraftStorage,
        storageKey:ScriptNekoBrowserScope.key(editorDraftScope,'dialogue-tags',1),
        operationId:()=>scriptNekoApi.operationId(),t,
        openEntry:entry=>gotoEntryById(entry.file_key,entry.id,editorBackground.ticket())}) : null;
editorPageBoundary.listen(window,'dialogue-tags:changed',event=>{
    if (event.detail?.project_id===editorConfig.PROJECT_ID &&
        (event.detail.entry_id===null || event.detail.entry_id===dialogue.current?.id)) void dialogueTags?.refresh();
});
const {setTasksSearch,setTasksCategoryFilter,gotoTasksPage,setTasksStatusFilter,
    openTasks,closeTasks,showTasksListView,loadTasks,openNewTaskForm,closeNewTaskForm,submitNewTask,
    openTaskDetail,closeTaskDetail,deleteCurrentTask,postTaskComment,openTaskFromEntry}=tasks;

const commentReadStorage=(()=>{try{return editorDraftScope[1]==='account' ? localStorage : sessionStorage;}catch{return null;}})();
const browserStorageLock=editorDraftScope[1]==='account'
    ? ScriptNekoStorageLock.create(navigator.locks) : async(_key,action)=>action();
const commentReadState=ScriptNekoCommentReadStore.create({storage:commentReadStorage,scope:editorDraftScope,
    key:ScriptNekoBrowserScope.key(editorDraftScope,'comment-reads',1),
    lock:browserStorageLock});
const commentPanel = ScriptNekoComments({document,readState:commentReadState,operationId:()=>scriptNekoApi.operationId(),
    getUsers:()=>workflow.users(),
    selected:()=>dialogue.current?Object.freeze({id:dialogue.current.id,project_id:dialogue.current.project_id,document_id:dialogue.current.document_id,unit_id:dialogue.current.unit_id}):null,
    beginRead:name=>dialogue.task(name),
    readComments:(id,query,signal)=>projectApi(`/entries/${id}/comments?${query}`,'GET',null,{signal}),
    readHistory:(id,signal)=>projectApi(`/entries/${id}/history`,'GET',null,{signal}),
    writeComment:(id,body)=>projectApi(`/entries/${id}/comments`,'POST',body),
    t:(...args)=>t(...args), esc, fmtDate, linkDialogueRefs, toast,
    createLifetime: createEditorLifetime, navigateReference: jumpToDialogueByKey,
    onChanged: () => { search.invalidateFilterCounts();if (_hasAdvFilter()) void search.refreshFilters(); }});
const {loadComments, markCommentsSeen, postComment, loadHistory} = commentPanel;

const glossary = ScriptNekoGlossary({document, window, client:ScriptNekoGlossaryClient(projectApi,'/glossary'),
    parseCsv:buffer=>ScriptNekoGlossaryCsv.parse(buffer,Papa),
    serializeCsv:rows=>ScriptNekoGlossaryCsv.serialize(rows),
    createLifetime:createEditorLifetime, operationId:scriptNekoOperationId, canWrite:()=>!GUEST_LINK_ONLY && moduleAllowed('glossary'),
    selectedSource:() => dialogue.current?.source_text ?? null,
    t, esc, toast, confirm:(message,options) => ScriptNekoDialogs.confirm(message,options),
    onChanged:()=>{const row=dialogue.current;if(row)entryView.source(row);}});
const {openGlossary,closeGlossary,loadGlossary,cancelEditGlossaryTerm,submitGlossaryTerm,renderInlineGlossary,highlightGlossary} = glossary;

const overlay=ScriptNekoEditorOverlay.create({document,window,projectId:editorConfig.PROJECT_ID,locale:TARGET_LOCALE,stylesheet:editorConfig.overlayStylesheet,
    localAllowed:LOCAL_OVERLAY_ALLOWED,canEdit:maxPipelineIdx()>0,createLifetime:createEditorLifetime,readPreference:lsGet,writePreference:lsSet,t,esc,toast,
    selection:()=>Object.freeze({entry:dialogue.current?Object.freeze({...dialogue.current}):null,index:dialogue.index,total:dialogue.entries.length}),
    findEntry:id=>{const entry=dialogue.entries.find(row=>row.id===id);return entry?Object.freeze({...entry}):null;},
    draftContent:id=>editDrafts.get(id)?.content??null,prepare:(id,text)=>editing.prepare(id,text),
    save:(id,text,entry,source)=>editing.save(id,text,entry,source),previous:prevDialogue,next:nextDialogue,
    spellcheckEnabled,spellcheckLanguage:()=>preferences.spellcheckLanguage(),toggleSpellcheck,supported:()=>!!window.documentPictureInPicture,
    requestPiP:options=>window.documentPictureInPicture.requestWindow(options),translateDocument:doc=>I18N.apply(undefined,doc),showBrowserLauncher:()=>devices.openOverlaySettings(),
    createWindowControl:(setTitle,onError,schedule,cancel)=>ScriptNekoOverlayWindow.create({api:projectApi,setTitle,onError,schedule,cancel,
        sendDisposal:(path,body)=>window.scriptNekoApi.raw(`/api/v1/projects/${encodeURIComponent(editorConfig.PROJECT_ID)}${path}`,{
            method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),keepalive:true}).catch(()=>{})})});

const hook=ScriptNekoEditorHook.create({document,createLifetime:createEditorLifetime,
    readPreference:hookPreferenceGet,writePreference:hookPreferenceSet,t,toast,openSocket:url=>new WebSocket(url),
    launchIntent:()=>devices.consumeLunaLaunchIntent(),
    readIndex:current=>ScriptNekoDialogueQueries.collect(projectApi,'/hook-index','entries',{},current),
    captureNavigation:()=>dialogue.task('hook-match').isCurrent,navigate:navigateHook,
    onError:()=>console.error('Luna hook message failed')});

const devices=ScriptNekoEditorDevices.create({document,window,folder:FOLDER,projectId:editorConfig.PROJECT_ID,
    serverPython:SERVER_PYTHON,serverAppDir:SERVER_APPDIR,serverDataDir:SERVER_DATADIR,
    localAllowed:LOCAL_OVERLAY_ALLOWED,request:projectApi,readPreference:lsGet,writePreference:lsSet,
    prepareHookSettings:()=>hook.settings(),language:()=>I18N.getLang(),spellcheckEnabled,openPiP:()=>overlay.open(),
    openStandalone:()=>overlay.openStandalone(),t,toast,createLifetime:createEditorLifetime});

async function navigateHook(entry,current) {
    const navigation=dialogue.task('hook-navigation').isCurrent;
    const canRead=()=>current()&&navigation();
    if(!canRead())return 'missing';
    const needsFileSwitch=dialogue.file?.file_key!==entry.file_key;
    if(needsFileSwitch) {
        const file=fileCatalogue.snapshot().find(row=>row.document_id===entry.document_id&&row.file_key===entry.file_key);
        if(!file)return 'missing';
        const loaded=await readFileDialogues(file,canRead);
        if(!canRead()||!loaded.success)return 'missing';
        flushSave();
        const selection=selectFile(file,{loaded});
        const accepted=dialogue.task('hook-publish').isCurrent;
        if(!await selection||!current()||!accepted()||dialogue.file?.document_id!==entry.document_id)return 'missing';
    }
    if(!current())return 'missing';
    const index=dialogue.entries.findIndex(row=>row.id===entry.id&&row.document_id===entry.document_id);
    if(index<0)return 'missing';
    if(index===dialogue.index)return 'current';
    if(!needsFileSwitch)flushSave();
    showDialogue(index);return 'jumped';
}
function emitFileSelection(fileKey) {
    const file=dialogue.file?.file_key===fileKey?dialogue.file:fileCatalogue.snapshot().find(f=>f.file_key===fileKey);
    void editorRealtime?.select(file?.document_id,null);
}
function emitEntrySelection(entryId) {
    const entry=dialogue.entries.find(row=>row.id===entryId);
    void editorRealtime?.select(entry?.document_id||dialogue.file?.document_id,entryId);
}
let IS_LOGGED_IN = editorConfig.isLoggedIn;

let queueMode = false;

// ---- Position memory (localStorage) ----

function editorPreferenceKey(key) { return ScriptNekoBrowserScope.key(editorDraftScope, 'editor-preferences', 1) + ':' + key; }
function lsGet(key) { try { return localStorage.getItem(editorPreferenceKey(key)); } catch { return null; } }
function lsSet(key, val) { try { localStorage.setItem(editorPreferenceKey(key), val); } catch {} }
function hookPreferenceGet(key) {
    if(key!=='hook_enabled')return lsGet(key);
    try { return localStorage.getItem(ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document),'luna-sync',1)); } catch { return null; }
}
function hookPreferenceSet(key, value) {
    if(key!=='hook_enabled'){lsSet(key,value);return;}
    try { localStorage.setItem(ScriptNekoBrowserScope.key(ScriptNekoBrowserScope.account(document),'luna-sync',1),value); } catch {}
}

function rememberPosition(documentId, entryId) {
    if (typeof documentId !== 'string' || !documentId || !Number.isSafeInteger(entryId) || entryId < 1) return;
    lsSet('last-document', documentId);
    lsSet('last-entry:' + documentId, String(entryId));
}

// ---- Startup ----

function retireInitialStartupEntryLink() {
    if (startupEntryLinkRetired || !initialStartupEntryLink) return;
    startupEntryLinkRetired = true;
    const current = new URL(window.location.href);
    if (current.searchParams.get('file') !== initialStartupEntryLink.file
        || current.searchParams.get('entry') !== initialStartupEntryLink.entry) return;
    current.searchParams.delete('file'); current.searchParams.delete('entry');
    history.replaceState(history.state, '', current.pathname + current.search + current.hash);
}

async function startEditor() {
    const startupCurrent = editorBackground.ticket();
    if (!startupCurrent()) return;
    foregroundStartupOwner = startupCurrent;
    const finishStartup = finishForegroundStartup;
    if(moduleAllowed('dialogues')) {
        const list = document.getElementById('file-list');
        list.setAttribute('aria-busy','true');
        list.textContent = t('editor.catalogLoading');
        document.getElementById('placeholder-area').textContent = t('editor.catalogLoading');
    }
    const _dlParams = new URLSearchParams(window.location.search);
    const _dlFile = _dlParams.get('file');
    const _dlEntry = Number(_dlParams.get('entry'));
    const hasEntryLink = !!_dlFile && Number.isSafeInteger(_dlEntry) && _dlEntry > 0;
    const _openOverlayAtStartup = _dlParams.get('overlay') === '1';
    const _standaloneOverlay = _dlParams.get('standalone_overlay') === '1';
    const startupGeneration = dialogue.generation;
    startupSelectionGeneration = startupGeneration;
    let readyPublished = false;
    const publishReady = () => {
        if (readyPublished || !startupCurrent()) return;
        readyPublished = true;
        document.documentElement.dataset.editorReady = 'true';
        document.dispatchEvent(new CustomEvent('editor:ready'));
        if (LOCAL_OVERLAY_ALLOWED && editorConfig.isLoggedIn && !GUEST_LINK_ONLY &&
            moduleAllowed('dialogues') && !_standaloneOverlay) {
            editorBackground.timeout(() => {
                if (!startupCurrent()) return;
                // Local-only, authorized preparation. Failures never block the
                // editor or the ordinary explicit overlay action.
                void projectApi('/local-devices/native-prepare', 'POST', {language:I18N.getLang()}).catch(() => {});
            }, 1000);
        }
    };
    const consumeParameters = names => {
        const current = new URL(window.location.href);
        for (const name of names) {
            if (current.searchParams.get(name) === _dlParams.get(name)) current.searchParams.delete(name);
        }
        history.replaceState(history.state, '', current);
    };
    if (_openOverlayAtStartup && moduleAllowed('dialogues')) overlay.autostart();
    // Sync w tle — nie blokuje ładowania UI (przy dużych projektach trwał długo).
    // Po zakończeniu odświeża listę plików i dialogi aktualnie wybranego pliku.
    // To jest ważne, gdy sync dopisał nowe jednostki już po pierwszym pobraniu
    // zawartości pliku przez przeglądarkę.
    if(!startupSyncScheduled && moduleAllowed('dialogues')) {
        startupSyncScheduled = true;
        initialFileRefresh = imports.startupSync().then(async () => {
            // A successful background catalogue read can recover the initial read.
            // The selection generation inside resumeFileStartup still owns this retry.
            if (startupCurrent() && resumeFileStartup && fileCatalogue.available()) await resumeFileStartup();
        }).catch(() => {}).finally(() => { initialFileRefresh = null; });
    }
    try {
        const resourceReads = Promise.all([
            ...(moduleAllowed('glossary')?[loadGlossary()]:[]),
            ...(moduleAllowed('dialogues')?[loadGroupsSidebar()]:[]),
            ...(moduleAllowed('characters')?[loadSpeakerAvatarCache()]:[]),
            ...(!GUEST_LINK_ONLY ? [loadProjectUsers(),...(moduleAllowed('tasks')?[loadTasks()]:[])] : [])]);
        if(!moduleAllowed('dialogues')){await resourceReads;return;}
        // A standalone window can show its selected dialogue while independent
        // resources load. Their owners still enrich the current selection later.
        if (_standaloneOverlay) void resourceReads.catch(() => {});
        else await resourceReads;
        if (!startupCurrent()) return;
        // A concurrent catalogue refresh can supersede the first read. Consume
        // only an accepted snapshot; the background sync refresh waits below.
        resumeFileStartup = async () => {
            if (!startupCurrent()) return;
            const r = {files:fileCatalogue.snapshot()};
            if (!r.files.length) {
                for(const id of ['file-list','placeholder-area']) {
                    const message = document.createElement('p');
                    message.className = 'sn-editor-placeholder';
                    message.dataset.i18n = 'editor.catalogEmpty';
                    message.textContent = t('editor.catalogEmpty');
                    document.getElementById(id).replaceChildren(message);
                }
                return;
            }
            resumeFileStartup = null;
            // A manual file/entry selection owns the editor now. A delayed catalogue
            // or retry must not replace it with the startup default/deep link.
            if (startupSelectionSuperseded || dialogue.generation !== startupGeneration) {
                startupSelectionSuperseded = true;
                return;
            }
            // Deep link: /editor/<folder>/?file=<key>&entry=<id> (from notification click).
            if (hasEntryLink) {
                const f = r.files.find(x => x.file_key === _dlFile) || {file_key: _dlFile, entry_count: 0, translated_count: 0, status: 'incomplete', pipeline_status: 'untranslated'};
                const selected = selectFile(f), generation = dialogue.generation;
                startupSelectionGeneration = generation;
                if (await selected && startupCurrent() && generation === dialogue.generation && dialogue.file?.file_key === _dlFile) {
                    const idx = dialogue.entries.findIndex(d => d.id === _dlEntry);
                    if (idx >= 0) {
                        showDialogue(idx);
                        const current = new URL(window.location.href);
                        if (startupCurrent() && current.searchParams.get('file') === _dlFile
                            && current.searchParams.get('entry') === _dlParams.get('entry')) consumeParameters(['file','entry']);
                    }
                }
            } else {
                const lastDocumentId = lsGet('last-document');
                const lastFile = lastDocumentId ? r.files.find(f => f.document_id === lastDocumentId) : null;
                const selected = selectFile(lastFile || r.files[0]);
                startupSelectionGeneration = dialogue.generation;
                await selected;
            }
            if (!startupCurrent()) return;
            if (_standaloneOverlay) overlay.enterStandalone();
        };
        let loaded;
        do { loaded = await loadFiles(); if (!startupCurrent()) return; } while (loaded === null);
        if (!loaded.success) {
            if (!dialogue.file) {
                const placeholder = document.getElementById('placeholder-area');
                const retry = document.createElement('button');
                retry.type='button'; retry.className='btn-editor'; retry.textContent=t('editor.groupRetry');
                retry.onclick=()=>document.querySelector('#file-list-status button')?.click();
                placeholder.replaceChildren(t('editor.filesLoadFailed'),retry);
            }
            return;
        }
        if (resumeFileStartup) await resumeFileStartup();
        // Keep the published readiness barrier after all startup resources,
        // even when the standalone window has already become usable.
        if (_standaloneOverlay) await resourceReads;
    } finally {
        // Consume only the original one-shot flag, retaining the current hash
        // and any parameters a newer navigation added while startup was busy.
        if (_openOverlayAtStartup && startupCurrent()) consumeParameters(['overlay']);
        publishReady();
        finishStartup();
    }
}

// ---- Files ----

const PIPELINE_ORDER = ['untranslated','translated','edited','approved'];

// Zablokuj w selektorze etapy powyżej limitu rangi użytkownika
(function () {
    const max = maxPipelineIdx();
    document.querySelectorAll('#pipeline-select option').forEach(opt => {
        const st = opt.value.replace('file:', '');
        if (PIPELINE_ORDER.indexOf(st) > max) opt.disabled = true;
    });
})();
async function loadFiles() { if(!moduleAllowed('dialogues'))return {success:false,code:'module_disabled'};const result=await fileCatalogue.refresh();if(result?.success)search.invalidateFilterCounts();return result; }
function applyFileFilter() { fileCatalogue.filter(); }
function setFileStatusFilter(status) { fileCatalogue.setStatus(status); }

function toggleFilterPanel() { search.toggleFilters(); }
function clearAdvFilters() { return search.clearFilters(); }
function applyAdvFilters() { return search.applyFilters(); }
function _populateEditedBySelect() { search.populateUsers(); }
function _hasAdvFilter() { return search.hasFilters(); }
function _dlgMatchesAdvFilter(entry) { return search.matches(entry); }
function _updateAdvFilterInfo() { search.updateInfo(); }

function toggleMineFiles() { fileCatalogue.toggleMine(); }

async function selectFile(file, {loaded = null} = {}) {
    if(!moduleAllowed('dialogues'))return false;
    const f = {...file, document_id: file.document_id || loaded?.document_id || null};
    document.getElementById('workflow-status-error')?.remove();
    closeHistoryPanel(true);
    captureDraft();
    flushSave();
    resetTM();
    void tasks.selectEntry(null);
    const loadGeneration = dialogue.beginFile(f);
    queueMode = false;
    document.getElementById('queue-banner').classList.remove('show');
    dialogue.file = f;
    fileCatalogue.selectionChanged();
    presenceView.entry();
    hook.resetMatches();
    emitFileSelection(f.file_key);
    closeSearch();
    closeAssignDropdown();
    document.getElementById('dialogue-view').style.display = 'none';
    document.getElementById('placeholder-area').style.display = 'block';
    document.getElementById('placeholder-area').textContent = t('editor.fileOpening');
    if (!fileCatalogue.find(f.file_key)) void loadFiles();
    document.getElementById('pipeline-controls').style.display = 'flex';
    updatePipelineUI();

    const r = loaded || await readFileDialogues(f, () => loadGeneration === dialogue.generation);
    // A newer selectFile() started while this request was in flight. Its
    // dialogue.file is already active, so this stale response must not replace
    // dialogue.entries and create a dialogue.file/dialogue.entries split-brain state.
    if (loadGeneration !== dialogue.generation) return false;
    if (!r.success) {
        const placeholder = document.getElementById('placeholder-area');
        const retry = document.createElement('button');
        retry.className='btn-editor'; retry.type='button'; retry.textContent=t('editor.groupRetry');
        retry.onclick = () => { if (loadGeneration === dialogue.generation) void selectFile(f); };
        const fileName=document.createElement('strong');fileName.textContent=f.file_key;
        placeholder.replaceChildren(fileName, t('editor.fileLoadFailed'),retry);
        return;
    }
    dialogue.file.document_id = r.document_id || dialogue.file.document_id;
    dialogue.acceptFile(loadGeneration, r.dialogues);
    emitFileSelection(f.file_key);
    _updateAdvFilterInfo();
    document.dispatchEvent(new CustomEvent('editor:file-selected', {detail: {name: f.filename || f.file_key, background:false}}));
    if (!dialogue.entries.length) {
        document.getElementById('dialogue-view').style.display = 'none';
        document.getElementById('placeholder-area').style.display = 'block';
        const placeholder = document.getElementById('placeholder-area');
        // A newly created project can have a file before its first sync has
        // populated the rows. Never block startup here: sync waits for it.
        if (!loaded && initialFileRefresh) {
            const active = editorBackground.ticket();
            placeholder.textContent = t('editor.fileOpening');
            void initialFileRefresh.then(() => {
                // A completed refresh selects the populated (or genuinely
                // empty) file itself. Only a failed refresh leaves us here.
                if (active() && loadGeneration === dialogue.generation && !queueMode && !dialogue.entries.length)
                    placeholder.textContent = t('editor.fileRefreshFailed');
            });
        } else placeholder.textContent = t('editor.noEntries');
        return true;
    }
    document.getElementById('placeholder-area').style.display = 'none';
    document.getElementById('dialogue-view').style.display = 'flex';

    const savedEntryId = Number(lsGet('last-entry:' + dialogue.file.document_id));
    const savedIdx = dialogue.entries.findIndex(entry => entry.id === savedEntryId);
    const startIdx = savedIdx >= 0 ? savedIdx : 0;
    dialogue.index = startIdx;
    showDialogue(startIdx);
    return true;
}

// ---- Pipeline status (per-dialog by default; file:* prefix = whole file) ----

function updatePipelineUI() { workflow.render(); }

async function readFileDialogues(file, current = () => true) {
    if(!moduleAllowed('dialogues'))return {success:false,code:'module_disabled'};
    const known = fileCatalogue.snapshot().find(item => item.file_key === file.file_key);
    let documentId = file.document_id || known?.document_id;
    if (!documentId) {
        const resolved = await workflow.read(file);
        if (!current()) return {success:false, code:'cancelled'};
        if (!resolved.success) return resolved;
        documentId = resolved.workflow.document_id;
    }
    if (!current()) return {success:false, code:'cancelled'};
    const result = await ScriptNekoDialogueQueries.collect(projectApi, `/documents/${encodeURIComponent(documentId)}/entries`, 'dialogues', {}, current);
    return {...result, document_id: documentId};
}

function setPipelineStatus(value) { return workflow.setStatus(value); }
function advancePipeline() { return workflow.advance(); }
async function loadProjectUsers() { if(moduleAccessStale)return;const users=await workflow.loadUsers();if(moduleAllowed('dialogues'))search.populateUsers();return users; }
function fileAssignmentTriggerId(fileKey) { return workflow.assignmentControlId(fileKey); }
function closeAssignDropdown(restoreFocus) { workflow.closeAssignment(restoreFocus); }
function showAssignDropdown(event, fileKey) { return workflow.openAssignment(event, fileKey); }

function adoptWorkflowFile(file, current) {
    if (current && current.workflow_revision >= (file.workflow_revision || 0)) {
        for (const key of ['document_id', 'workflow_revision', 'pipeline_status', 'assigned_to']) file[key] = current[key];
    }
}

function syncAll() { return imports.syncAll(); }

let syncRefreshGeneration = 0;
async function refreshFilesAfterSync() {
    // A file snapshot is owned by the file generation, not by an entry. Moving
    // within the same file must neither cancel it nor replay an older selection.
    const file = !queueMode ? dialogue.file : null;
    const generation = dialogue.generation, refresh = ++syncRefreshGeneration;
    const active = editorBackground.ticket();
    const current = () => active() && refresh === syncRefreshGeneration &&
        generation === dialogue.generation && file === dialogue.file && !queueMode;
    try {
        let filesResult;
        do { filesResult = await loadFiles(); } while (filesResult === null && current());
        if (!filesResult?.success || !current() || !file) return;
        const refreshedFile = fileCatalogue.snapshot().find(x => x.file_key === file.file_key);
        if (!refreshedFile) return;
        const result = await readFileDialogues(refreshedFile, current);
        if (!current()) return;
        if (!result.success) {
            toast(result.error || t('editor.fileRefreshFailed'), 'err');
            return;
        }
        const selectedId = dialogue.current?.id, source = dialogue.current?.source_text;
        // Only an actual removed selection (or an initially empty file gaining
        // entries) needs a foreground selection. Drafts retain their own owner.
        if (selectedId === undefined || !result.dialogues.some(row => row.id === selectedId)) {
            await selectFile(refreshedFile, {loaded:result});
            return;
        }
        const previous = new Map(dialogue.entries.map(row => [row.id, row]));
        // The editing owner merges revisions monotonically and presents changed
        // data without rebinding the editor or clearing its pending save state.
        editing.refresh(result.dialogues);
        dialogue.entries = result.dialogues.map(row => previous.get(row.id) || row);
        dialogue.index = dialogue.entries.findIndex(row => row.id === selectedId);
        if (source !== dialogue.current.source_text) {
            suggestions.sourceChanged(dialogue.current.source_text || '', dialogue.current.target_text || '');
        }
        adoptWorkflowFile(file, refreshedFile);
        file.document_id = result.document_id || file.document_id;
        entryView.navigation({index:dialogue.index, total:dialogue.entries.length});
        updatePipelineUI();
        _updateAdvFilterInfo();
        document.dispatchEvent(new CustomEvent('editor:file-selected', {
            detail:{name:file.filename || file.file_key, background:true}
        }));
    } finally {
        if (active()) hook.refreshIndex();
    }
}

// ---- Dialogue navigation ----

function showDialogue(idx, {restored = false} = {}) {
    if (!restored) captureDraft();
    if (idx < 0 || idx >= dialogue.entries.length) return;
    // Refreshing the same selection must preserve canonical reads already in flight.
    // Explicit navigation still invalidates them through dialogue.select().
    const selected = dialogue.current;
    const d = restored && idx === dialogue.index && selected ? selected : dialogue.select(idx);
    _updateAdvFilterInfo();
    editing.bind(d, restored);
    emitEntrySelection(d.id);
    presenceView.entry();

    entryView.render(d,{index:idx,total:dialogue.entries.length,queue:queueMode,
        draft:editDrafts.get(d.id)?.content??null,durable:editDrafts.durable()});
    if(moduleAllowed('tasks'))void tasks.selectEntry(selectedTaskContext());
    void dialogueTags?.show(d);

    if (!restored) {
        document.getElementById('btn-ai-translate').disabled = false;
        document.getElementById('btn-ai-translate').dataset.i18n = 'editor.translateAI';
        document.getElementById('btn-ai-translate').textContent = t('editor.translateAI');
        document.getElementById('ai-ta').value = '';
        document.getElementById('btn-ai-copy').disabled = true;
    }

    loadHistory(d.id);
    loadComments(d.id);
    loadAttachments(d.id);
    fetchTM(d.source_text || '', d.target_text || '');

    if (dialogue.file && !queueMode) rememberPosition(dialogue.file.document_id, dialogue.entries[idx]?.id);
    // Only a committed newer selection retires the original notification intent.
    // A disposed/aborted read alone never consumes it, nor can a newer URL pair.
    if (!restored && editorBackground.current() && startupSelectionGeneration !== null
        && dialogue.generation !== startupSelectionGeneration) {
        startupSelectionSuperseded = true;
        retireInitialStartupEntryLink();
    }

    overlay.render();  // Keep this runtime's overlay in step.
}

function _warnTagsOnNav() {
    const d = dialogue.entries[dialogue.index];
    const ta = document.getElementById('tgt-ta');
    if (d && ta) warnTagsIfNeeded(d.source_text || '', ta.value);
}

function prevDialogue() {
    _warnTagsOnNav();
    flushSave();
    const index = dialogue.adjacent(-1, _hasAdvFilter() ? _dlgMatchesAdvFilter : undefined);
    if (index >= 0) showDialogue(index);
}
function nextDialogue() {
    _warnTagsOnNav();
    flushSave();
    const index = dialogue.adjacent(1, _hasAdvFilter() ? _dlgMatchesAdvFilter : undefined);
    if (index >= 0) showDialogue(index);
}

// Public theme API 4 actions; private windows/timers belong to Overlay.
function toggleOverlay() {devices.closeHookSettings();devices.closeOverlaySettings();return overlay.open();}
function openStandaloneOverlayWindow() {devices.closeOverlaySettings();overlay.openStandalone();}
function launchNativeOverlay(){return devices.launchNativeOverlay();}
function setHookMatchField(field,on){hook.matchField(field,on);}
function saveLunaHookSettings(){hook.saveSettings();}
function toggleLunaHook(enabled){hook.enable(enabled);}
function openHookSettings(){devices.openHookSettings();}
function closeHookSettings(){devices.closeHookSettings();}
function chooseLunaFolder(){return devices.chooseLunaFolder();}
function openOverlaySettings(){devices.openOverlaySettings();}
function closeOverlaySettings(){devices.closeOverlaySettings();}
function setLauncherOverlayMode(mode,checked){devices.setLauncherOverlayMode(mode,checked);}
function openSelectedOverlay(){return devices.openSelectedOverlay();}
function downloadSelfbuildSnippet(){return devices.downloadSelfbuildSnippet();}
function revokeLocalCredentials(){return devices.revokeLocalCredentials();}
function downloadGameLauncher(){return devices.downloadGameLauncher();}
function spellcheckEnabled(){return preferences.spellcheckEnabled();}
function toggleSpellcheck(enabled){preferences.toggleSpellcheck(enabled);}
function changeFontSize(delta){preferences.changeFontSize(delta);}
function setCharacterLimit(value){preferences.setCharacterLimit(value);}
function toggleFocusMode(){preferences.toggleFocusMode();}
function toggleUserMenu(){preferences.toggleUserMenu();}
function closeUserMenu(){preferences.closeUserMenu();}

async function gotoSearchResult(result) {
    const trigger = document.activeElement;
    const restoreFocus = trigger.matches('.search-result-item');
    queueMode = false;
    document.getElementById('queue-banner').classList.remove('show');
    if (!dialogue.file || dialogue.file.file_key !== result.file_key) {
        const loaded = await selectFile({file_key: result.file_key, entry_count: 0, translated_count: 0, status: 'incomplete', pipeline_status: 'untranslated'});
        if (!loaded || document.getElementById('search-input').value) return;
    }
    closeSearch();
    const index = dialogue.entries.findIndex(entry => entry.id === result.id);
    if (index >= 0) {
        showDialogue(index);
        if (restoreFocus && (document.activeElement === trigger || document.activeElement === document.body)) {
            document.getElementById('tgt-ta').focus({preventScroll:true});
        }
    }
}

function onSearchInput(query, immediate) { return search.input(query, immediate); }
function runSearch(query) { return search.run(query); }
function closeSearch(keepView, keepInput) { search.close(keepView, keepInput); }
function loadMoreSearchResults() { return search.loadMore(); }
function hasMoreSearchResults() { return search.hasMore(); }

// Current theme API 4 activity actions; bindings migrate with the theme contract.
function openHistoryPanel() { return activity.open(); }
function closeHistoryPanel(keepCurrentView) { activity.close(keepCurrentView); }
function loadMoreRecentEdits() { return activity.loadMore(); }
function hasMoreRecentEdits() { return activity.hasMore(); }

async function navigateHistory(target, current) {
    const ticket = editorBackground.ticket();
    let loaded = null;
    if (!dialogue.file || dialogue.file.file_key !== target.file_key) {
        loaded = await readFileDialogues({file_key:target.file_key}, current);
    }
    if (!current()) return {success:false};
    const entries = loaded ? loaded.dialogues : dialogue.entries;
    if ((loaded && !loaded.success) || !entries?.some(entry => entry.id === target.entry_id)) {
        return {success:false,error:loaded?.error || t('editor.dialogueUnavailable')};
    }
    activity.close(true);
    if (loaded) await selectFile({file_key:target.file_key,entry_count:entries.length,status:'incomplete',pipeline_status:'untranslated'}, {loaded});
    if (!ticket() || dialogue.file?.file_key !== target.file_key) return {success:false};
    queueMode = false; document.getElementById('queue-banner').classList.remove('show');
    closeSearch(); document.getElementById('dialogue-view').style.display = 'flex';
    showDialogue(dialogue.entries.findIndex(entry => entry.id === target.entry_id));
    return {success:true};
}

// ---- Virtual queue (browse all search matches with Previous/Next) ----

function openSearchAsQueue() { return search.queue(); }
function activateSearchQueue(rows, query) {
    flushSave();
    void tasks.selectEntry(null);

    queueMode = true;
    const fileGeneration = dialogue.beginFile(null);
    dialogue.acceptFile(fileGeneration, rows);
    dialogue.index = 0;

    document.getElementById('pipeline-controls').style.display = 'none';
    document.getElementById('queue-banner-text').textContent =
        t('editor.queueSummary',{query,count:rows.length});
    document.getElementById('queue-banner').classList.add('show');
    document.getElementById('placeholder-area').style.display = 'none';
    document.getElementById('dialogue-view').style.display = 'flex';
    closeSearch(true);
    loadFiles();   // de-highlight the active file in the sidebar
    showDialogue(0);
    toast(t('editor.queueCreated',{count:rows.length}), 'ok');
}

function exitQueue() {
    resetTM();
    void tasks.selectEntry(null);
    queueMode = false;
    document.getElementById('queue-banner').classList.remove('show');
    const lastDocumentId = lsGet('last-document');
    if (lastDocumentId) {
        projectApi('/files').then(r => {
            const f = r.success && r.files.find(x => x.document_id === lastDocumentId);
            if (f) selectFile(f);
            else { dialogue.entries = []; document.getElementById('dialogue-view').style.display = 'none'; document.getElementById('placeholder-area').style.display = 'block'; }
        });
    } else {
        dialogue.entries = [];
        document.getElementById('dialogue-view').style.display = 'none';
        document.getElementById('placeholder-area').style.display = 'block';
    }
}

// Current theme API 4 media actions; bindings migrate with the theme contract.
function loadAttachments(entryId) { return media.loadAttachments(entryId); }
function uploadAttachment(input) { media.upload(input); }
function setDrawTool(tool) { media.setTool(tool); }
function drawPointerDown(event) { media.pointerDown(event); }
function drawPointerMove(event) { media.pointerMove(event); }
function drawPointerUp() { media.pointerUp(); }
function undoDraw() { media.undo(); }
function cancelDraw() { media.cancelDrawing(); }
function saveDrawing() { return media.saveDrawing(); }
function openAttachmentGallery(index) { media.openGallery(index); }
function closeAttachmentGallery() { media.closeGallery(); }
function attachGalleryStep(delta) { media.stepGallery(delta); }
function deleteCurrentGalleryAttachment() { return media.deleteCurrent(); }

// ---- Download files (ZIP of this project's current editor-corrected content) ----

function downloadEditorFiles() { return downloads.download(); }

// ---- Glossary ----

// Current theme API 4 project settings actions; bindings migrate with the theme contract.
function openSettingsModal() { projectSettings.open(); }
function closeSettingsModal() { projectSettings.close(); }
function switchEditorSettingsTab(event, tab) { projectSettings.switchTab(event.target, tab); }
function toggleStatsPublic() { return projectSettings.saveFeatures(); }
function toggleUserUploads() { return projectSettings.saveFeatures(); }
function toggleChatEnabled() { return projectSettings.saveFeatures(); }
function toggleDownloadAccess() { return projectSettings.saveAccess(); }
function toggleGuestEdit() { return projectSettings.saveAccess(); }
function setGuestPassword() { return projectSettings.setPassword(); }
function clearGuestPassword() { return projectSettings.clearPassword(); }
function toggleTunnel() { return projectSettings.toggleTunnel(); }
function copyTunnelLink() { projectSettings.copyTunnelLink(); }

async function requestEditorTunnel(action) {
    try {
        const data = await scriptNekoApi.request(`/api/v1/plugins/cloudflare_quick_tunnel/actions/${action}`, {json:{payload:{}}});
        return {state:data.result};
    } catch (error) {
        if ([401,403,404].includes(error.status)) return {state:null,unavailable:true};
        throw error;
    }
}

// ---- Bulk find & replace (admin only) ----

const batchEdits = ScriptNekoBatchEdits.createClient({request:(...args)=>window.scriptNekoApi.result(...args),
    projectId:editorConfig.PROJECT_ID, storage:(()=>{try{return sessionStorage;}catch{return null;}})(),
    scope:editorDraftScope, key:ScriptNekoBrowserScope.key(editorDraftScope,'batch-edits',1), id:()=>scriptNekoOperationId()});
const batch = ScriptNekoBatchEditor({document,window,t,confirm:message=>ScriptNekoDialogs.confirm(message),
    createLifetime:createEditorLifetime,client:batchEdits,getFiles:()=>fileCatalogue.snapshot(),acceptEntries:entries=>editing.accept(entries),
    refreshEntryView:()=>{if(dialogue.current)showDialogue(dialogue.index);},
    refreshFiles:()=>{hook.refreshIndex();void loadFiles();}});
const {restoreBatchCommands,invalidateBatchPreviews,previewBulkReplace,copySourceToTarget,applyBulkReplace} = batch;


function saveProjectInfo() { return projectSettings.saveInfo(); }
function toggleSidebarInfo() { projectSettings.toggleSidebar(); }

function loadSpeakerAvatarCache() { return media.loadAvatarCache(); }

// ---- Helpers ----

async function projectApi(path, method = 'GET', body = null, options = {}) {
    const url = `/api/v1/projects/${encodeURIComponent(editorConfig.PROJECT_ID)}${path}`;
    const init = {method, ...(body !== null ? {json:body} : {}), ...options};
    // A superseded page must release actual reads, not only ignore their result.
    // Started mutations keep their existing command/receipt owner across pagehide.
    if (init.method.toUpperCase() !== 'GET') return window.scriptNekoApi.result(url, init);
    if (!editorBackground.current()) return {success:false,code:'cancelled'};
    return editorBackground.read(signal => window.scriptNekoApi.result(url, {...init, signal}),
        new window.AbortController(), init.signal);
}

function esc(s) {
    if (!s) return '';
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function jumpToDialogueByKey(ref) {
    // Keys are strings. A dotted key such as 54.660 must never select 54.
    let index = dialogue.entries.findIndex(entry => String(entry.unit_id) === ref);
    if (index < 0 && /^\d+$/.test(ref)) {
        const ordinal = Number(ref);
        if (Number.isSafeInteger(ordinal) && ordinal >= 1 && ordinal <= dialogue.entries.length) index = ordinal - 1;
    }
    if (index < 0) { toast(t('editor.dialogueNotFound',{reference:ref}), 'err'); return false; }
    showDialogue(index);
    return true;
}

function linkDialogueRefs(rawText) {
    return esc(rawText).replace(/#(\d+(?:\.\d+)*)(?!\w|\.\w)/g, (_, num) =>
        `<span class="dlg-ref-link" data-dialogue-ref="${num}" title="${esc(t('editor.goToDialogue',{reference:num}))}">#${num}</span>`
    );
}

function fmtDate(s) {
    if (!s) return '';
    try { return new Date(s).toLocaleString(); } catch { return s; }
}

// Kompaktowy czas dla czatu: HH:MM (dziś) lub DD.MM HH:MM (starsze).
// Serwerowe znaczniki SQLite są w UTC bez strefy — dopisujemy 'Z', żeby czas
// zgadzał się z optymistycznym (ISO w UTC).
function fmtChatTime(s) {
    if (!s) return '';
    let iso = s;
    if (typeof s === 'string' && s.indexOf('T') === -1 && s.indexOf('Z') === -1) {
        iso = s.replace(' ', 'T') + 'Z';
    }
    try {
        const d = new Date(iso), now = new Date();
        const hm = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        if (d.toDateString() === now.toDateString()) return hm;
        return d.toLocaleDateString([], { day: '2-digit', month: '2-digit' }) + ' ' + hm;
    } catch { return ''; }
}

function toast(msg, type = 'ok') {
    const message = type === 'err' && msg === 'Could not reach the server'
        ? t('presence.disconnected') : msg;
    preferences.toast(message,type);
}

function openStatsModal() { statistics.open(); }
function closeStatsModal() { statistics.close(); }

// ---- Groups ----

function groupNode(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

async function loadGroupsSidebar() { await fileGroups.loadSidebar(); fileCatalogue.selectionChanged(); }
function loadGroupsSettings() { return fileGroups.loadSettings(); }
function invalidateGroupsSettings() { fileGroups.invalidateSettings(); }
function cancelGroupEdit() { fileGroups.cancelEdit(); }
function groupSelectAll(checked) { fileGroups.selectAll(checked); }
function createGroup() { return fileGroups.save(); }

// ---- Notifications ----

const notificationPanel = ScriptNekoNotifications({
    document, api: (path, options) => window.scriptNekoApi.result(path, options), t, fmtDate, toast,
    createLifetime: createEditorLifetime,
    navigationToken: () => `${dialogue.generation}:${dialogue.current?.id}:${tasks.generation}`,
    navigate: async notification => {
        if (!notification.target_available || !notification.project_id || !notification.editor_url) return false;
        mobile.closeTransient();
        if (notification.project_id !== editorConfig.PROJECT_ID) {
            window.location.href = notification.editor_url;
            return;
        }
        if (notification.target_kind === 'task' && notification.task_id) return openTaskDetail(notification.task_id);
        if (notification.target_kind === 'graphic') {
            const url = new URL(notification.editor_url, window.location.origin);
            if (url.origin !== window.location.origin) return false;
            window.history.pushState(null, '', url);
            document.dispatchEvent(new CustomEvent('v3:show-tab', {detail: {tab: 'graphics'}}));
            window.dispatchEvent(new HashChangeEvent('hashchange'));
            return true;
        }
        if (notification.target_kind === 'entry' && notification.document_id && notification.entry_id && notification.file_key) {
            return gotoEntryById(notification.file_key, notification.entry_id);
        }
        return false;
    }
});
// Theme actions call the notification controller through these entry points.
async function loadNotifications() { if (!GUEST_LINK_ONLY) return notificationPanel.loadNotifications(); }
function renderNotifList(rows) { return notificationPanel.renderNotifList(rows); }
function toggleNotifDropdown() { return notificationPanel.toggleNotifDropdown(); }
function closeNotifDropdown() { return notificationPanel.closeNotifDropdown(); }
function openNotif(notification) { return notificationPanel.openNotif(notification); }
function markAllNotifsRead() { return notificationPanel.markAllNotifsRead(); }

async function gotoEntryById(file_key, entry_id, current=()=>true) {
    if(!current())return false;
    if (!dialogue.file || dialogue.file.file_key !== file_key) {
        if (!await selectFile({file_key, entry_count: 0, translated_count: 0, status: 'incomplete', pipeline_status: 'untranslated'})) return false;
    }
    if(!current())return false;
    closeSearch();
    const idx = dialogue.entries.findIndex(d => d.id === entry_id);
    if (idx >= 0) showDialogue(idx);
    return idx >= 0;
}

// ChatCommands remains the sole durable command owner; the panel owns its view state.
const chatAccountScope=editorConfig.isLoggedIn ? ScriptNekoBrowserScope.account(document) : null;
const chatCommandClient=ScriptNekoChatCommands.createClient({
    request:(...args)=>window.scriptNekoApi.result(...args),
    storage:(()=>{try{return sessionStorage;}catch{return null;}})(), scope:chatAccountScope,
    key:chatAccountScope ? ScriptNekoBrowserScope.key(chatAccountScope,'chat-commands',1) : null,
    id:()=>scriptNekoApi.operationId()});
const chat = ScriptNekoEditorChat.create({
    document, createLifetime: createEditorLifetime, projectId: editorConfig.PROJECT_ID,
    actorId: IS_LOGGED_IN ? USER_ID : null,
    readSoundPreference() {
        try { return chatAccountScope ? localStorage.getItem(ScriptNekoBrowserScope.key(chatAccountScope,'chat-sound',1)) : '0'; }
        catch { return null; }
    },
    writeSoundPreference(value) {
        if (!chatAccountScope) return;
        try { localStorage.setItem(ScriptNekoBrowserScope.key(chatAccountScope,'chat-sound',1),value); }
        catch { /* This tab still owns the chosen setting when storage is unavailable. */ }
    },
    commandClient: chatCommandClient, projectApi, accountApi: path => scriptNekoApi.result(path),
    closeNotifications: () => notificationPanel.closeNotifDropdown(), navigateReference: jumpToDialogueByKey,
    t, esc, linkDialogueRefs, fmtChatTime, toast, confirm: message => ScriptNekoDialogs.confirm(message)
});
// Current theme API 4 actions; they migrate with all theme bindings in R6.
async function openChat(id, name) { if (!GUEST_LINK_ONLY && moduleAllowed('chat')) return chat.open(id, name); }
function closeChat() { chat.close(); }
function closeActiveChat() { chat.closeActive(); }
function chatShowList() { chat.showList(); }
function selectChatUser(id, name) { return chat.selectUser(id, name); }
function selectChatGroup(id, name) { return chat.selectGroup(id, name); }
function sendChatMessage() { return chat.send(); }
function openNewGroupForm() { chat.newGroup(); }
function submitNewGroup() { return chat.createGroup(); }
function openManageGroup() { return chat.manageGroup(); }
function saveManageGroup() { return chat.saveGroup(); }
function deleteCurrentGroup() { return chat.deleteGroup(); }
function toggleChatEmoji(event) { chat.toggleEmoji(event); }
function insertChatEmoji(emoji) { chat.insertEmoji(emoji); }

// Save when navigating away
editorPageBoundary.listen(window, 'beforeunload', () => {if(moduleAllowed('dialogues'))flushSave();else captureDraft();});
editorPageBoundary.listen(document, 'visibilitychange', () => {
    if (moduleAllowed('dialogues') && editorBackground.current() && document.visibilityState === 'hidden') flushSave();
});
editorPageBoundary.listen(window, 'pagehide', event => {
    if (document.documentElement.dataset.editorReady !== 'true' && startupSelectionGeneration !== null
        && dialogue.generation !== startupSelectionGeneration) startupSelectionSuperseded = true;
    captureDraft(); if(moduleAllowed('dialogues'))flushSave();
    dialogue.dispose();
    if (event.persisted) {
        initialFileRefresh = null;
        editorBackground.suspend();
        notificationPanel.suspend();
        imports.suspend();
        media.suspend();
        activity.suspend();
        projectSettings.suspend();
        statistics.suspend();
        personalNotes.suspend();
        glossary.suspend();
        downloads.suspend();
        batch.suspend();
        tasks.suspend();
        dialogueTags?.suspend();
        hook.suspend();
        devices.suspend();
        preferences.suspend();
        suggestions.suspend();
        mobile.suspend();
        overlay.suspend();
        editing.suspend();
        entryView.suspend();
        fileGroups.suspend();
        workflow.suspend();
        search.suspend();
        fileCatalogue.suspend();
        commentPanel.suspend();
        chat.suspend();
        editorRealtime?.suspend();
        presenceView.suspend();
    } else {
        editorBackground.dispose();
        notificationPanel.dispose();
        imports.dispose();
        media.dispose();
        activity.dispose();
        projectSettings.dispose();
        statistics.dispose();
        personalNotes.dispose();
        glossary.dispose();
        downloads.dispose();
        batch.dispose();
        tasks.dispose();
        dialogueTags?.dispose();
        hook.dispose();
        devices.dispose();
        preferences.dispose();
        suggestions.dispose();
        mobile.dispose();
        overlay.dispose();
        editing.dispose();
        entryView.dispose();
        fileGroups.dispose();
        workflow.dispose();
        search.dispose();
        fileCatalogue.dispose();
        commentPanel.dispose();
        chat.dispose();
        editorRealtime?.dispose();
        presenceView.dispose();
        editorPageBoundary.dispose();
    }
});
editorPageBoundary.listen(window, 'pageshow', event => {
    if (event.persisted && !moduleAccessStale) {
        editorBackground.resume();
        const unfinishedStartup = document.documentElement.dataset.editorReady !== 'true';
        if (unfinishedStartup && foregroundStartupOwner) foregroundStartup = new Promise(resolve => { finishForegroundStartup = resolve; });
        notificationPanel.resume();
        if(moduleAllowed('dialogues')){
            fileCatalogue.resume();imports.resume();media.resume();activity.resume();batch.resume();
            entryView.resume();fileGroups.resume();workflow.resume();search.resume();commentPanel.resume();
            editing.resume();overlay.resume();devices.resume();suggestions.resume();
            if(!GUEST_LINK_ONLY)hook.resume();
        }
        projectSettings.resume();
        if(moduleAllowed('statistics'))statistics.resume();
        if(moduleAllowed('notes'))personalNotes.resume();
        if(moduleAllowed('glossary'))glossary.resume();
        downloads.resume();
        if(moduleAllowed('tasks'))tasks.resume();
        dialogueTags?.resume();
        if (!GUEST_LINK_ONLY && moduleAllowed('chat')) chat.resume();
        presenceView.resume();
        if (pollingTransport) editorRealtime?.resume();
        mountEditorBackground();
        preferences.resume();
        mobile.resume();
        // An unfinished startup belongs to the resumed epoch, not its old Promise.
        if (unfinishedStartup) {
            initializeCurrentEditor();
            if (startupSelectionSuperseded && moduleAllowed('dialogues')) void refreshRestoredEditor();
        }
        else if(moduleAllowed('dialogues'))void refreshRestoredEditor();
        const current = editorBackground.ticket();
        const pending = [...editDrafts.pending.values()];
        if (pending.length) void Promise.allSettled(pending).then(() => {
            if (current() && moduleAllowed('dialogues')) void refreshRestoredEditor();
        });
    }
});

// Read current canonical rows after BFCache without reselecting a file or clearing a queue.
// Pending commands still settle in Drafts; this new view observes their outcome separately.
async function refreshRestoredEditor() {
    if(!moduleAllowed('dialogues'))return;
    const current = editorBackground.ticket(), owner = dialogue.task('resume-refresh');
    const selectedId = dialogue.current?.id;
    const files = queueMode
        ? [...new Map(dialogue.entries.map(entry => [entry.document_id, {document_id: entry.document_id}])).values()]
        : dialogue.file ? [dialogue.file] : [];
    const rows = [];
    for (const file of files) {
        const result = await readFileDialogues(file, () => current() && owner.isCurrent());
        if (!current() || !owner.isCurrent()) return;
        if (!result.success) { toast(result.error || t('editor.fileRefreshFailed'), 'err'); return; }
        if (selectedId === undefined && !queueMode) {
            // Finish the retained manual file through the normal selection commit.
            // Reuse these accepted rows; no second read or old startup intent.
            await selectFile(file, {loaded: result});
            return;
        }
        rows.push(...result.dialogues);
    }
    if (!current() || !owner.isCurrent()) return;
    captureDraft();
    const previous = new Map(dialogue.entries.map(entry => [entry.id, entry]));
    editing.accept(rows);
    const refreshed = rows.map(entry => previous.get(entry.id) || entry);
    if (!queueMode) dialogue.entries = refreshed;
    const index = dialogue.entries.findIndex(entry => entry.id === selectedId);
    if (index >= 0) {
        const field = document.getElementById('tgt-ta');
        const value = field.value, selection = [field.selectionStart, field.selectionEnd, field.selectionDirection];
        showDialogue(index, {restored: true});
        if (field.value === value) field.setSelectionRange(...selection);
        const draft = editDrafts.get(selectedId);
        if (draft && !draft.remote && !draft.request && !editDrafts.pending.has(selectedId)) {
            dialogue.input(dialogue.current, draft.content, flushSave);
        }
    }
    void loadFiles();
}

// ===== Browser-local personal notes =====
const personalNotes = moduleAllowed('notes') ? ScriptNekoPersonalNotes({
    document, window, confirm:message=>ScriptNekoDialogs.confirm(message), account:editorDraftScope[1] === 'account', isAdmin:IS_ADMIN,
    key:ScriptNekoBrowserScope.key(editorDraftScope,'notes',1), createLifetime:createEditorLifetime,
    createStore:(storage,journal) => ScriptNekoPersonalNoteStore.create({storage,journal,scope:editorDraftScope,
        key:ScriptNekoBrowserScope.key(editorDraftScope,'notes',1),
        lock:browserStorageLock}),
    historical:storages => ScriptNekoPersonalNoteStore.historical(storages),
    openRecovery:(sources,translate,apply) => ScriptNekoDraftRecovery.open({document,sources,destination:FOLDER,t:translate,apply}),
    t, navigate:jumpToDialogueByKey}) : Object.freeze({toggle(){},maximize(){},restore(){},suspend(){},resume(){},dispose(){}});
function toggleStickyNotes() { if(moduleAllowed('notes'))personalNotes.toggle(); }
function toggleStickyMaximize() { if(moduleAllowed('notes'))personalNotes.maximize(); }
function closeStickyMaximize() { personalNotes.restore(); }

// Transport and rendering have separate owners; the protocol remains PresenceClient.
const presenceView = ScriptNekoEditorPresenceView.create({
    document, window, loggedIn: editorConfig.isLoggedIn, createLifetime: createEditorLifetime,
    t, esc, toast, entryId: () => dialogue.current?.id ?? null, fileKey: () => dialogue.file?.file_key ?? null,
    connected: () => editorRealtime?.connected() ?? false,
    wave: participantId => editorRealtime?.wave(participantId) ?? Promise.resolve(false),
    openChat: (userId, name) => openChat(userId, name)
});
const editorRealtime = typeof io === 'function' ? ScriptNekoEditorRealtime.create({
    projectId: editorConfig.PROJECT_ID, userId: editorConfig.isLoggedIn ? USER_ID : null,
    createSocket: () => io({autoConnect: false, transports: [pollingTransport], withCredentials: true, upgrade: false}),
    createPresence: ScriptNekoPresence.create,
    releaseTransport: socket => { ScriptNekoEditorRealtime.releasePollingTransport(socket, {
        origin: window.location.origin, fetch: (url, options) => fetch(url, options)}); },
    onCleanupError: () => console.error('Editor transport cleanup failed'),
    onError: message => toast(message, 'err'),
    onJoined() {
        const file = dialogue.file;
        if (dialogue.current && dialogue.current.file_key === file?.file_key) emitEntrySelection(dialogue.current.id);
        else if (file) emitFileSelection(file.file_key);
    },
    onSnapshot(users, self) {
        presenceView.update(users, self);
        if (editorBackground.current() && moduleAllowed('dialogues')) {
            search.onPresenceChanged();
        }
    },
    onConnection(connected) {
        if (!connected) { hook.clearIndex({preserveText:true}); presenceView.close(); return; }
        if (!GUEST_LINK_ONLY && moduleAllowed('dialogues')) hook.refreshIndex();
        if (IS_LOGGED_IN && !GUEST_LINK_ONLY) { void loadNotifications(); if(moduleAllowed('chat'))chat.onReconnect(); }
    },
    onAccountStatus: data => {if(moduleAllowed('chat'))chat.onAccountStatus(data);},
    onNotificationsChanged: () => { if (IS_LOGGED_IN && !GUEST_LINK_ONLY) notificationPanel.invalidate(); },
    onDirectMessage: data => {if(moduleAllowed('chat'))chat.onDirectMessage(data);},
    onGroupMessage: data => {if(moduleAllowed('chat'))chat.onGroupMessage(data);},
    onGroupCreated: data => {if(moduleAllowed('chat'))chat.onGroupCreated(data);},
    onGroupRemoved: data => {if(moduleAllowed('chat'))chat.onGroupRemoved(data);},
    onGroupRenamed: data => { if(moduleAllowed('chat'))void chat.onGroupRenamed(data); },
    onTask: (event, data) => { if(moduleAllowed('tasks'))void tasks.onEvent(event, data); },
    onModulesChanged: () => suspendForModuleChange(),
    onWave: name => presenceView.animate(name),
    onEntryUpdated(data) {
        if(!moduleAllowed('dialogues'))return;
        if (!GUEST_LINK_ONLY) hook.refreshIndex();
        search.invalidateFilterCounts();
        if (_hasAdvFilter()) void search.refreshFilters();
        editing.remote(data);
    },
    onAttachmentChanged(data) {
        if(!moduleAllowed('dialogues'))return;
        search.invalidateFilterCounts();
        if (_hasAdvFilter()) void search.refreshFilters();
        if (typeof loadFiles === 'function') loadFiles();
        const shown = dialogue.entries[dialogue.index];
        if (shown && shown.id === data.entry_id && typeof loadAttachments === 'function') {
            loadAttachments(data.entry_id);
        }
    }
}) : null;

function suspendForModuleChange() {
    if(moduleAccessStale)return;
    captureDraft();moduleAccessStale=true;dialogue.dispose();
    for(const owner of [notificationPanel,imports,media,activity,projectSettings,statistics,personalNotes,glossary,downloads,batch,tasks,dialogueTags,hook,devices,preferences,suggestions,mobile,overlay,editing,entryView,fileGroups,workflow,search,fileCatalogue,commentPanel,chat,presenceView])owner?.suspend();
    editorBackground.suspend();editorRealtime?.suspend();
    const main=document.querySelector('main.v3-main') || document.querySelector('main');if(main)main.inert=true;
    const notice=document.createElement('aside');notice.id='module-access-reload-notice';notice.className='sn-module-access-reload-notice';notice.setAttribute('role','status');
    const message=document.createElement('p');message.textContent=t('moduleAccess.changed');
    const reload=document.createElement('button');reload.type='button';reload.className='btn btn-primary';reload.textContent=t('moduleAccess.refresh');reload.addEventListener('click',()=>window.location.reload());
    notice.append(message,reload);document.body.prepend(notice);
    editorPageBoundary.listen(document,'click',event=>{if(!(event.target instanceof Element)||notice.contains(event.target))return;const target=event.target.closest('button,a,input,select,textarea');if(target){event.preventDefault();event.stopImmediatePropagation();}},true);
    document.dispatchEvent(new CustomEvent('module-access:stale',{detail:{project_id:editorConfig.PROJECT_ID}}));
}
editorPageBoundary.listen(window,'module-access:changed',event=>{
    if((event.detail?.kind==='project' && event.detail.subject_id===editorConfig.PROJECT_ID) || (event.detail?.kind==='account' && event.detail.subject_id===USER_ID))suspendForModuleChange();
});

// Internal read-only invalidation port. The editor remains the sole socket owner.
Object.defineProperty(window, 'ScriptNekoTranslationLive', {value: Object.freeze({
    projectId: editorConfig.PROJECT_ID,
    subscribe: (/** @type {(signal: Readonly<import('../docs/editor-realtime').TranslationSignal>) => void} */ listener) => {
        if (editorRealtime) return editorRealtime.subscribeTranslation(listener);
        listener(Object.freeze({ready: false}));
        return () => {};
    }
})});

// Current theme API 4 actions. Their bindings migrate with the theme contract.
function closePresenceMenu(restoreFocus = true) { presenceView.close(restoreFocus); }
function presenceMenuWave() { return presenceView.wave(); }
function presenceMenuChat() { presenceView.chat(); }

function switchV2Tab(name){
    if (!moduleAllowed('dialogues') || ((GUEST_LINK_ONLY || !moduleAllowed('translation')) && name === 'ai') || (name==='glossary' && !moduleAllowed('glossary'))) return;
    preferences.switchTab(name);
    if(name==='history'&&dialogue.current)void loadHistory(dialogue.current.id);
}
function _tagHighlightEnabled(){return preferences.tagHighlightEnabled();}
function setTagHighlight(enabled){preferences.setTagHighlight(enabled);}
function renderTagPills(html){return preferences.renderTagPills(html);}

const fileCatalogue = ScriptNekoEditorFiles.create({
    document, isAdmin: IS_ADMIN, createLifetime: createEditorLifetime,
    readCatalog: () => projectApi('/files'), selectedFileKey: () => dialogue.file?.file_key ?? null,
    assignmentControlId: fileAssignmentTriggerId, assignmentTriggerId: () => workflow.assignmentTriggerId(),
    assign: showAssignDropdown, select: file => selectFile(file),
    acceptSelectedWorkflow: file => {
        if (dialogue.file && !workflow.writingFile(dialogue.file.file_key)) adoptWorkflowFile(dialogue.file, file);
    },
    advancedFileKeys: () => search.fileKeys(), currentUserName: () => _currentUserName,
    refreshPresence: () => presenceView.files(),
    resumeStartup: async () => { if (resumeFileStartup) await resumeFileStartup(); },
    t, esc
});

const statistics = ScriptNekoEditorStatistics.create({
    document, projectId:editorConfig.PROJECT_ID, readLanguage:()=>I18N.getLang(), t:(key,values)=>I18N.t(key,values), createLifetime:createEditorLifetime,
    request:signal=>projectApi('/statistics/summary','GET',null,{signal}), esc,
    requestPage:signal=>projectApi('/statistics/page','GET',null,{signal})
});

const projectSettings = ScriptNekoEditorProjectSettings.create({
    document, window, folder:FOLDER, projectId:editorConfig.PROJECT_ID, isAdmin:IS_ADMIN, createLifetime:createEditorLifetime, request:projectApi,
    canUseNotes:()=>moduleAllowed('notes'),
    tunnel:requestEditorTunnel, prepareBatch:()=>{if(moduleAllowed('dialogues'))restoreBatchCommands();}, closeBatch:invalidateBatchPreviews,
    invalidateGroups:invalidateGroupsSettings, loadGroups:()=>moduleAllowed('dialogues')?loadGroupsSettings():Promise.resolve(),
    readPreference:lsGet, writePreference:lsSet, t, format:(key,values)=>t(key,values), confirm:message=>ScriptNekoDialogs.confirm(message,{tone:'warning'}), toast
});

const activity = ScriptNekoEditorActivity.create({
    document, isAdmin:IS_ADMIN, createLifetime:createEditorLifetime, request:projectApi,
    prepare:() => {captureDraft(); flushSave(); closeSearch(true);},
    restoreView:() => {
        if (dialogue.entries.length && (dialogue.file || queueMode)) document.getElementById('dialogue-view').style.display = 'flex';
        else document.getElementById('placeholder-area').style.display = 'block';
    },
    navigationToken:() => `${dialogue.generation}:${dialogue.current?.id}:${tasks.generation}`,
    navigate:navigateHistory, t, esc, fmtDate
});
if(moduleAllowed('dialogues'))activity.start();

const downloads = ScriptNekoEditorDownload.create({document,window,projectId:editorConfig.PROJECT_ID,folder:FOLDER,
    hasOcrFiles:()=>fileCatalogue.snapshot().some(file=>/\.ocr\.json$/i.test(file.file_key)),
    createLifetime:createEditorLifetime,request:(path,options)=>scriptNekoApi.raw(path,options),t,toast});

const media = ScriptNekoEditorMedia.create({
    document, window, projectId:editorConfig.PROJECT_ID, isAdmin:IS_ADMIN, placeholderAvatar:PLACEHOLDER_AVATAR,
    createLifetime:createEditorLifetime, request:projectApi,
    selection:() => ({entryId:dialogue.current?.id ?? null, speaker:dialogue.current?.speaker || '',
        token:`${dialogue.generation}:${dialogue.index}:${dialogue.current?.id}`}),
    refreshFiles:loadFiles, operationId:scriptNekoOperationId, t, esc, toast, confirm:message => ScriptNekoDialogs.confirm(message)
});

const imports = ScriptNekoEditorImports.create({
    document, createLifetime:createEditorLifetime, request:projectApi, files:() => fileCatalogue.snapshot(),
    selectedFileKey:() => dialogue.file?.file_key ?? null,
    navigationToken:() => `${dialogue.generation}:${dialogue.file?.file_key}:${dialogue.current?.id}`,
    selectionKey:() => JSON.stringify([dialogue.file?.document_id ?? null,dialogue.current?.id ?? null]),
    // Sync runs in parallel, but its reload must not interrupt the foreground
    // default/deep-link selection. Readiness never waits for the sync receipt.
    refreshSelection:async () => {
        const current = editorBackground.ticket();
        await foregroundStartup;
        if (current()) await refreshFilesAfterSync();
    },
    toast, t, confirm:message => ScriptNekoDialogs.confirm(message)
});

const fileGroups = ScriptNekoEditorFileGroups.create({
    document, createLifetime:createEditorLifetime, request:projectApi,
    readFiles: () => projectApi('/files'), selectFile, operationId:scriptNekoOperationId, t, toast
});

const workflow = ScriptNekoEditorWorkflow.create({
    document, createLifetime: createEditorLifetime, request: projectApi,
    selection: () => ({generation:dialogue.generation, file:dialogue.file ? {...dialogue.file} : null,
        entry:dialogue.current ? {id:dialogue.current.id, unit_id:dialogue.current.unit_id, entry_status:dialogue.current.entry_status} : null}),
    isSelected: selected => selected.generation === dialogue.generation && selected.entry?.id === dialogue.current?.id && selected.file?.file_key === dialogue.file?.file_key,
    findFile: fileKey => fileCatalogue.find(fileKey), refreshFiles: loadFiles,
    applyWorkflow: snapshot => {
        if (dialogue.file?.file_key === snapshot.file_key) adoptWorkflowFile(dialogue.file,
            {...snapshot, workflow_revision:snapshot.revision});
    },
    writeEntryStatus: (entryId, status) => {
        const entry = dialogue.entries.find(row => row.id === entryId);
        return entry ? writeEntryMetadata(entry, {entry_status:status}, 'status') : Promise.resolve({success:false, code:'cancelled'});
    },
    nextEntry: nextDialogue, maxStage: maxPipelineIdx, operationId: scriptNekoOperationId, t, toast
});
if(moduleAllowed('dialogues'))workflow.start();

const search = ScriptNekoEditorSearch.create({
    document, userId: USER_ID, createLifetime: createEditorLifetime,
    request: path => projectApi(path),
    collectMatches: (params, current) => ScriptNekoDialogueQueries.collect(projectApi, '/dialogue-matches', 'matches', params, current),
    collectQueue: (query, scope, current) => ScriptNekoDialogueQueries.collect(projectApi, '/dialogue-search', 'results', {q:query, scope}, current),
    participants: () => editorRealtime?.snapshot() || [], participantId: () => editorRealtime?.participantId() ?? null,
    userNames: () => workflow.users().map(user => user.username), entries: () => dialogue.entries.map(entry => ({id:entry.id})),
    filterFiles: applyFileFilter, mineOnly: () => fileCatalogue.mineOnly(), toggleMine: toggleMineFiles,
    closeHistory: () => closeHistoryPanel(true), restoreView: () => {
        if (dialogue.entries.length && (dialogue.file || queueMode)) document.getElementById('dialogue-view').style.display = 'flex';
        else document.getElementById('placeholder-area').style.display = 'block';
    },
    navigateResult: gotoSearchResult, activateQueue: activateSearchQueue, t, toast
});
if(moduleAllowed('dialogues'))search.start();

const mobile=ScriptNekoEditorMobile.create({document,window,t,createLifetime:createEditorLifetime,
    actions:{closeStickyMaximize,toggleStickyNotes,toggleNotifDropdown,closeUserMenu,closePresenceMenu,
        closeAssignDropdown,closeLockModal,closeChat},
    searchMore:()=>search.loadMore(),searchHasMore:()=>search.hasMore(),
    historyMore:()=>activity.loadMore(),historyHasMore:()=>activity.hasMore()});

async function openFile(fileKey){
    if(!moduleAllowed('dialogues'))return false;
    let file=fileCatalogue.find(fileKey);
    if(!file){
        const current=editorBackground.ticket();
        const generation=dialogue.generation, index=dialogue.index, entryId=dialogue.current?.id;
        // Other workspace panels can see a newly imported document before the
        // editor's catalogue. Refresh through its sole owner before selecting it.
        let result;
        do{
            result=await loadFiles();
            if(!current() || generation!==dialogue.generation || index!==dialogue.index || entryId!==dialogue.current?.id)return false;
        }while(result===null);
        if(!result.success)return false;
        file=fileCatalogue.find(fileKey);
    }
    return file ? (await selectFile(file))===true : false;
}
function navigateToEntry(fileKey,entryId){
    if(!moduleAllowed('dialogues'))return Promise.resolve(false);
    const index=queueMode?dialogue.entries.findIndex(row=>row.file_key===fileKey&&row.id===entryId):-1;
    if(index>=0){_warnTagsOnNav();flushSave();showDialogue(index);return Promise.resolve(true);}
    return gotoEntryById(fileKey,entryId,editorBackground.ticket());
}

// Only the project editor owns presentation changes. The assistant supplies a
// server-revalidated typed identity, never an address or executable action.
editorPageBoundary.listen(document,'editor:assistant-navigation-request',event=>{
    const request=event.detail;
    if(!(event instanceof CustomEvent)||request?.project_id!==editorConfig.PROJECT_ID||typeof request.respond!=='function')return;
    request.respond((async()=>{
        const target=request.navigation;
        if(!window.ScriptNekoAiAssistant?.navigation(target)||target.project_id!==editorConfig.PROJECT_ID||!request.current()||moduleAccessStale||GUEST_LINK_ONLY)return {success:false,code:'unavailable'};
        const module=target.kind==='module'?target.module:target.kind==='graphic'?'graphics':target.kind==='task'?'tasks':'dialogues';
        if(!moduleAllowed(module))return {success:false,code:'unavailable'};
        captureDraft();
        const entry=dialogue.current,field=document.getElementById('tgt-ta'),graphics=window.ScriptNekoProjectGraphics?.init();
        if(entry&&(editDrafts.get(entry.id)||field instanceof HTMLTextAreaElement&&field.value!==(entry.target_text||''))||!tasks.navigationReady()||graphics&&!graphics.navigationReady())return {success:false,code:'unsaved'};
        if(document.querySelector('dialog[open]'))return {success:false,code:'unavailable'};
        const workspace=window.ScriptNekoWorkspace?.init(),tab=module==='dialogues'?'editor':module==='translation'?'translator':module;
        if(!workspace||!request.current())return {success:false,code:'unavailable'};
        workspace.select(tab);
        if(workspace.current()!==tab||!request.current())return {success:false,code:'unavailable'};
        let success=false;
        if(target.kind==='module')success=true;
        else if(target.kind==='dialogue')success=await navigateToEntry(target.file_key,target.entry_id)===true&&dialogue.current?.id===target.entry_id&&dialogue.current?.document_id===target.document_id;
        else if(target.kind==='document')success=await openFile(target.file_key)===true&&dialogue.file?.document_id===target.document_id;
        else if(target.kind==='task')success=await openTaskDetail(target.task_id)===true&&tasks.currentId===target.task_id;
        else if(target.kind==='graphic'){if(graphics&&!graphics.navigationReady())return {success:false,code:'unsaved'};success=await graphics?.navigate(target.graphic_id)===true;}
        return {success:success&&request.current(),...(!success?{code:'unavailable'}:{})};
    })());
});

// Keep theme actions under the same module ceiling as navigation and startup.
const moduleActions={
    tasks:new Set(['setTasksSearch','setTasksCategoryFilter','gotoTasksPage','goToTasksPage','setTasksStatusFilter','openTasks','closeTasks','showTasksListView','loadTasks','refreshTasks','openNewTaskForm','closeNewTaskForm','submitNewTask','openTaskDetail','openTask','closeTaskDetail','deleteCurrentTask','postTaskComment','openTaskFromEntry']),
    glossary:new Set(['openGlossary','closeGlossary','loadGlossary','refreshGlossary','cancelEditGlossaryTerm','submitGlossaryTerm']),
    statistics:new Set(['openStatsModal','closeStatsModal']),
    chat:new Set(['openChat','closeChat','closeActiveChat','chatShowList','selectChatUser','selectChatGroup','sendChatMessage','openNewGroupForm','submitNewGroup','openManageGroup','saveManageGroup','deleteCurrentGroup','toggleChatEmoji','insertChatEmoji','presenceMenuChat']),
    notes:new Set(['toggleStickyNotes','toggleStickyMaximize','closeStickyMaximize','saveProjectInfo','toggleSidebarInfo'])
};
const workspaceActions=new Set(['openSettingsModal','closeSettingsModal','switchEditorSettingsTab','toggleStatsPublic','toggleUserUploads','toggleChatEnabled','toggleDownloadAccess','toggleGuestEdit','setGuestPassword','clearGuestPassword','toggleTunnel','copyTunnelLink','downloadEditorFiles','toggleUserMenu','closeUserMenu','toggleNotifDropdown','closeNotifDropdown','markAllNotifsRead','refreshNotifications','openNotification','refreshProjectUsers','presenceMenuWave']);
function actionAllowed(name){
    if(moduleAccessStale)return false;
    if(workspaceActions.has(name))return true;
    for(const [module,names] of Object.entries(moduleActions))if(names.has(name))return moduleAllowed(module);
    if(['aiTranslate','useAiTranslation'].includes(name))return moduleAllowed('dialogues') && moduleAllowed('translation');
    return moduleAllowed('dialogues');
}
for(const [module,selectors] of Object.entries({tasks:'.sn-editor-task,#entry-tasks',glossary:'#v2-tab-glossary,#v2-pane-glossary',translation:'#v2-tab-ai,#v2-pane-ai,#btn-ai-translate',notes:'#sticky-notes-panel,#sticky-backdrop,#mobile-notes-toggle',chat:'#chat-toggle,#chat-widget,#chat-dock'})){
    if(!moduleAllowed(module))document.querySelectorAll(selectors).forEach(node=>node.setAttribute('hidden',''));
}

// Theme API 4 exposes actions only; selection, drafts and command clients stay private.
Object.defineProperty(window,'ScriptNekoEditor',{value:Object.freeze({version:4,actions:Object.freeze(Object.fromEntries(Object.entries({
    advancePipeline,aiTranslate,applyAdvFilters,applyBulkReplace,attachGalleryStep,
    cancelDraw,cancelEditGlossaryTerm,cancelGroupEdit,changeFontSize,chooseLunaFolder,
    chatShowList,clearGuestPassword,closeAttachmentGallery,closeChat,closeActiveChat,closeGlossary,
    closeHistoryPanel,closeHookSettings,closeOverlaySettings,closeLockModal,closeNewTaskForm,closeSearch,
    closeSettingsModal,closeStatsModal,closeStickyMaximize,closeTaskDetail,closeTasks,
    closeUserMenu,confirmLock,copySourceToTarget,copyTunnelLink,createGroup,
    deleteCurrentGalleryAttachment,deleteCurrentGroup,deleteCurrentTask,downloadEditorFiles,downloadGameLauncher,
    downloadSelfbuildSnippet,drawPointerDown,drawPointerMove,drawPointerUp,exitQueue,
    groupSelectAll,launchNativeOverlay,markAllNotifsRead,markCommentsSeen,nextDialogue,
    onSearchInput,onTargetInput,openAttachmentGallery,openChat,openGlossary,
    openHistoryPanel,openHookSettings,openOverlaySettings,openImportReview,openManageGroup,openNewGroupForm,
    openNewTaskForm,openSearchAsQueue,openSelectedOverlay,openSettingsModal,openStandaloneOverlayWindow,
    openTaskFromEntry,openTasks,postComment,postTaskComment,presenceMenuChat,
    presenceMenuWave,prevDialogue,previewBulkReplace,revokeLocalCredentials,saveDrawing,
    saveLunaHookSettings,saveManageGroup,saveProjectInfo,sendChatMessage,setDrawTool,
    setGuestPassword,setHookMatchField,setLauncherOverlayMode,setFileStatusFilter,setPipelineStatus,
    setTagHighlight,setTasksCategoryFilter,setTasksSearch,setTasksStatusFilter,submitGlossaryTerm,
    submitNewGroup,submitNewTask,switchEditorSettingsTab,switchV2Tab,syncAll,
    syncTagBackdrop,toggleChatEmoji,toggleChatEnabled,toggleDownloadAccess,toggleFilterPanel,
    toggleFocusMode,toggleGuestEdit,toggleLock,toggleLunaHook,toggleNotifDropdown,
    toggleSidebarInfo,toggleSpellcheck,toggleStatsPublic,toggleStickyMaximize,toggleStickyNotes,
    toggleTunnel,toggleUserMenu,toggleUserUploads,undoDraw,updateCharCounters,
    uploadAttachment,useAiTranslation,setCharacterLimit,
    selectChatGroup,selectChatUser,insertChatEmoji,closeNotifDropdown,openStatsModal,toggleOverlay,navigateToEntry,openFile,
    refreshFiles:loadFiles,
    refreshAttachments:loadAttachments,
    refreshProjectUsers:loadProjectUsers,
    refreshFileGroups:loadGroupsSidebar,
    refreshNotifications:loadNotifications,
    openNotification:openNotif,
    loadMoreHistory:loadMoreRecentEdits,
    searchDialogues:runSearch,
    loadMoreSearch:loadMoreSearchResults,
    openFileAssignment:showAssignDropdown,
    closeFileAssignment:closeAssignDropdown,
    refreshComments:loadComments,
    refreshEntryHistory:loadHistory,
    refreshTM:fetchTM,
    clearTM:resetTM,
    openTask:openTaskDetail,
    refreshTasks:loadTasks,
    goToTasksPage:gotoTasksPage,
    refreshGlossary:loadGlossary
}).map(([name,action])=>[name,(...args)=>editorBackground.current() && actionAllowed(name)?action(...args):undefined])))})});

// Language readiness is shared; every foreground startup still claims its own page ticket.
function initializeCurrentEditor() {
    if (!editorLanguageReady || !editorPageBoundary.current() || !editorBackground.current() || moduleAccessStale) return;
    if (!editorCoreInitialized) {
        editorCoreInitialized = true;
        preferences.start();
        if((!moduleAllowed('translation') && document.getElementById('v2-tab-ai')?.getAttribute('aria-selected')==='true') || (!moduleAllowed('glossary') && document.getElementById('v2-tab-glossary')?.getAttribute('aria-selected')==='true'))preferences.switchTab('tm');
        projectSettings.start();
        mountEditorBackground();
        if (editorConfig.isLoggedIn && !GUEST_LINK_ONLY && moduleAllowed('chat')) chat.start();
        if (!GUEST_LINK_ONLY && moduleAllowed('dialogues')) hook.start();
    }
    if (document.documentElement.dataset.editorReady !== 'true' && !foregroundStartupOwner?.()) void startEditor();
}
void I18N.ready.then(() => { editorLanguageReady = true; initializeCurrentEditor(); });
// A damaged optional connection asset must not block local editing or saving.
void Promise.all([I18N.ready, editorTransportReady]).then(([, Fetch]) => {
    pollingTransport = Fetch;
    if (editorPageBoundary.current() && editorBackground.current() && !moduleAccessStale) editorRealtime?.start();
}).catch(error => {
    console.error('Editor connection startup failed', error);
    // A fast module failure can arrive before the selected language is ready.
    void I18N.ready.then(() => {
        if (editorPageBoundary.current()) toast(t('editor.connectionUnavailable'), 'err');
    }, () => {});
});
})();
