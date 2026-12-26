// File-format workspace: sample mapping, parser previews and versioned saves.

// --- STAN EDYTORA ---
// Używamy "var" zamiast "let", aby uniknąć błędów o podwójnej deklaracji
var editorState = {
    currentStep: 1,
    fileType: null,         // built-in or plugin format identifier
    rawData: null,          // sparsowany obiekt
    structure: null,        // przeanalizowana struktura
    activeMappingField: null, 
    sampleIndex: 0,
    maxSamples: 0,
    originalContent: null,
    detectedNamespace: null, // Przechowuje URL namespace
    loadedRecipe: null,
    loadedConfig: null,
    fallbackFieldCounter: 0,
    targetFieldCounter: 0
};

// A response belongs to one opening and one source selection.
let recipeReadVersion = 0;
const recipeWorkbookTypes = ['xlsx', 'xls', 'ods'];
function recipeIsWorkbook(type = editorState.fileType) {return recipeWorkbookTypes.includes(type);}
function recipeIsTabular(type = editorState.fileType) {return type === 'csv' || recipeIsWorkbook(type);}
function recipeUsesMappingPreview(type = editorState.fileType) {return ['json','xml','csv',...recipeWorkbookTypes].includes(type);}
function recipeReadCurrent(version) {
    return version === recipeReadVersion && document.getElementById('template-editor-modal').classList.contains('active');
}

// --- STEROWANIE MODALEM ---

function openTemplateEditor() {
    // A recipe dialog retains the full Settings page and its visible launcher.
    // Standalone settings dialogs still hand their focus owner to this dialog.
    if(typeof closeSettings === 'function' && !document.getElementById('settings-modal')?.dataset.v3Panel) closeSettings();
    const dialog=document.getElementById('template-editor-modal');
    dialog.classList.add('active');
    dialog.addEventListener('toggle',revealRecipeDetails,true);
    
    resetTemplateEditor();
    const files = document.getElementById('editor-file-list');
    if (files) files.onchange = () => { invalidateRecipeSource(); showRecipeSourcePath(); };
    const paneTabs = document.getElementById('recipe-pane-tabs');
    if (paneTabs) paneTabs.onkeydown = event => {
        if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
        const tabs = [...paneTabs.querySelectorAll('button')], index = tabs.indexOf(event.target);
        if (index < 0) return;
        event.preventDefault();
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
        tabs[next].click();tabs[next].focus();
    };
    editorState.projectListingPromise = fetchServerProjectsForEditor();
}

function closeTemplateEditor() {
    invalidateRecipeSource();
    document.getElementById('template-editor-modal').classList.remove('active');
}

function navigateRecipeStep(step) {
    if (editorState.saving || editorState.pendingCommand) return;
    if (step === 1) {switchStep(1); return;}
    if (!editorState.fileType || !document.getElementById('template-recipe-form')?.children.length) return;
    if (step === 2) switchStep(2);
    else if (step === 3) void goToStep3();
}

function resetTemplateEditor() {
    setRecipeSaving(editorState, false);
    invalidateRecipeSource();
    editorState = { 
        currentStep: 1, fileType: null, rawData: null, structure: null, 
        activeMappingField: null, sampleIndex: 0, maxSamples: 0,
        originalContent: null, detectedNamespace: null, loadedConfig: null, loadedRecipe: null,
        fallbackFieldCounter: 0, targetFieldCounter: 0
    };
    
    const ids = ['sample-file-input', 'recipe-name', 'recipe-description', 'recipe-extension', 'generated-recipe-json'];
    ids.forEach(id => {
        const el = document.getElementById(id);
        if(el) el.value = '';
    });
    
    const alertBox = document.getElementById('template-editor-alert');
    if(alertBox) alertBox.innerHTML = '';

    const tree = document.getElementById('file-structure-tree');
    if(tree) tree.innerHTML = '';
    const tabular = document.getElementById('recipe-tabular-settings');
    if (tabular) {tabular.replaceChildren();tabular.hidden = true;}
    document.getElementById('template-recipe-form')?.replaceChildren();
    
    ['json', 'xml', 'csv'].forEach(type => {
        const el = document.getElementById(`mapping-container-${type}`);
        if(el) el.style.display = 'none';
    });

    const mainSection = document.getElementById('editor-server-selector');
    if(mainSection) mainSection.style.display = 'block';

    const fileList = document.getElementById('editor-file-list');
    resetRecipeFilePicker();
    recipeListRetry('projects').hidden=true;
    if(fileList) {
        fileList.innerHTML = `<option value="">${escapeHtml(window.t('tpl.projectFirst'))}</option>`;
        fileList.disabled = true;
    }
    const projectList = document.getElementById('editor-project-list');
    if(projectList) projectList.value = "";

    const encoding = document.getElementById('recipe-source-encoding');
    if (encoding) encoding.value = 'utf-8';
    document.getElementById('sample-navigation')?.remove();
    selectRecipePane('fields');
    updateRecipePickingStatus();
    resetPreviewValues();
    switchStep(1);
}

function switchStep(stepNumber) {
    const previousStep = editorState.currentStep;
    editorState.currentStep = stepNumber;
    const modal = document.getElementById('template-editor-modal');
    if (!modal) return;
    const focusedStep = document.activeElement.closest('.editor-step');
    const focusedFooter = document.activeElement.closest('#editor-footer');

    modal.querySelectorAll('.wizard-progress .step').forEach((el, idx) => {
        el.classList.toggle('active', idx + 1 === stepNumber);
        el.setAttribute('aria-selected', String(idx + 1 === stepNumber));
        el.disabled = !!editorState.saving || !!editorState.pendingCommand || (idx > 0 && !editorState.fileType);
    });
    if (stepNumber === 3) {
        for (const [source, target] of [['preview-dialog-id','recipe-summary-id'], ['preview-speaker','recipe-summary-speaker'], ['preview-dialog','recipe-summary-source'], ['preview-target','recipe-summary-target']]) {
            const destination = document.getElementById(target);
            if (destination) destination.textContent = document.getElementById(source)?.textContent || '—';
        }
        renderRecipeReview();
    }

    const steps = modal.querySelectorAll('.editor-step');
    steps.forEach((el, idx) => {
        if (idx + 1 === stepNumber) {
            el.style.display = (stepNumber === 2) ? 'flex' : 'block';
            el.classList.add('active');
        } else {
            el.style.display = 'none';
            el.classList.remove('active');
        }
    });
    if (stepNumber === 2) selectRecipePane('fields');
    updateRecipeWorkspace();
    const leavingStep = focusedStep && modal.contains(focusedStep) && focusedStep !== steps[stepNumber - 1];
    const leavingFooter = previousStep !== stepNumber && focusedFooter && modal.contains(focusedFooter);
    if (leavingStep || leavingFooter) {
        const controls = [...steps[stepNumber - 1].querySelectorAll('input:not([type=hidden]), select, textarea, button')]
            .filter(el => !el.disabled && el.getClientRects().length);
        const target = (stepNumber===2 ? controls.find(el=>el.closest('#recipe-fields-pane')&&el.matches('input,select,textarea')) : null)
            || controls.find(el=>el.matches('input,select,textarea')) || controls[0];
        target?.focus();
    }
}

function selectRecipePane(pane, focus = false) {
    if (!['source','fields','preview'].includes(pane)) return;
    const columns = document.querySelector('#template-editor-modal .sn-format-columns');
    if (!columns) return;
    columns.dataset.activePane = pane;
    document.querySelectorAll('#recipe-pane-tabs button').forEach(button => {
        const selected = button.id === 'recipe-pane-tab-' + pane;
        button.setAttribute('aria-selected',String(selected));button.tabIndex = selected ? 0 : -1;
    });
    if (focus) {
        const panel = document.getElementById('recipe-' + pane + '-pane');
        const target = pane === 'source' ? panel.querySelector('.tree-node[tabindex]')
            : pane === 'fields' ? document.getElementById(editorState.activeMappingField) : null;
        if (target) target.focus();else {panel.tabIndex = -1;panel.focus();}
    }
}

function recipeEditorText(key, values = {}) {
    return window.I18N.t('v3.formatEditor.' + key,values);
}

function updateRecipeWorkspace() {
    const step = editorState.currentStep, loaded = !!editorState.fileType;
    const bar = document.getElementById('recipe-sample-bar');if (bar) bar.hidden = !loaded;
    const name = document.getElementById('recipe-sample-name');if (name) {name.textContent = editorState.loadedRecipe?.name ? window.t('wizard.feedback.editing',{name:editorState.loadedRecipe.name}) : editorState.sampleName || '';name.title = name.textContent;}
    const type = document.getElementById('structure-type-badge');if (type) type.textContent = editorState.fileType?.toUpperCase() || '';
    const encoding = document.getElementById('recipe-sample-encoding');if (encoding) {encoding.hidden = recipeIsWorkbook();encoding.textContent = editorState.sourceEncoding || editorState.loadedConfig?.encoding || 'UTF-8';}
    const sourceTitle = document.getElementById('recipe-source-title');if(sourceTitle)sourceTitle.textContent = recipeIsTabular() ? recipeEditorText(editorState.fileType === 'csv' ? 'csvSource' : 'workbookSource') : window.t('v3.settingsDesign.sourceStructure');
    const sourceHint = sourceTitle?.parentElement.querySelector('p');if(sourceHint)sourceHint.textContent = recipeEditorText(recipeIsTabular() ? 'tabularHint' : 'structureHint');
    document.getElementById('recipe-source-pane')?.classList.toggle('sn-format-tabular-source',recipeIsTabular());
    for (const [id,visible] of [['recipe-back',step>1],['recipe-continue-map',step===1],['recipe-validate',step===2],['recipe-review',step===2],['recipe-save',step===3]]) {
        const button = document.getElementById(id);if (button) button.hidden = !visible;
    }
    const next = document.getElementById('recipe-continue-map');if (next) next.disabled = !loaded || !!editorState.saving || !!editorState.pendingCommand;
    const hint = document.getElementById('recipe-footer-hint');if (hint) hint.textContent = recipeEditorText(step === 1 ? 'sourceFooter' : step === 2 ? 'mappingFooter' : 'saveFooter');
    document.getElementById('recipe-preview-write-field')?.toggleAttribute('hidden',!recipeUsesMappingPreview());
}

function updateRecipePickingStatus() {
    const status = document.getElementById('recipe-pick-status');if (!status) return;
    status.hidden = recipeIsTabular();
    const input = document.getElementById(editorState.activeMappingField);
    const field = input?.closest('.mapping-field,.fallback-mapping-section');
    const label = input && document.querySelector('label[for="' + input.id + '"]');
    status.textContent = input ? recipeEditorText('pickingField',{field:label?.firstChild?.textContent || field?.querySelector('.fallback-mapping-title')?.textContent || input.placeholder}) : recipeEditorText('pickHint');
    status.dataset.picking = input ? 'true' : 'false';
}

function activateRecipeMappingField(row, input, pick = false) {
    document.querySelectorAll('#template-editor-modal .mapping-field,#template-editor-modal .fallback-mapping-row').forEach(el=>el.classList.remove('active'));
    row.classList.add('active');editorState.activeMappingField = input.id;updateRecipePickingStatus();
    if (pick && matchMedia('(max-width: 760px)').matches) selectRecipePane('source',true);else input.focus();
}

function setRecipePreviewStatus(kind, message = '') {
    const status = document.getElementById('recipe-preview-status');if (!status) return;
    status.dataset.state = kind;
    status.textContent = message || recipeEditorText(kind === 'ready' ? 'previewReady' : kind === 'loading' ? 'previewLoading' : kind === 'error' ? 'previewError' : 'previewWaiting');
}

function renderRecipeReview() {
    const summary = document.getElementById('recipe-review-mapping');
    if (summary) {
        summary.replaceChildren();
        document.querySelectorAll('#template-recipe-form input:not([type=hidden]),#template-recipe-form select,#template-recipe-form textarea,#recipe-tabular-settings input:not([type=hidden]),#recipe-tabular-settings select').forEach(input=>{
            const label = document.querySelector('label[for="' + input.id + '"]');
            const value = input.type === 'checkbox' ? recipeEditorText(input.checked ? 'enabled' : 'disabled') : input.tagName === 'SELECT' && input.value ? input.selectedOptions[0]?.textContent : input.value;
            if (!value || !label) return;
            const row=document.createElement('div'), title=document.createElement('dt'), detail=document.createElement('dd');
            title.textContent=label.textContent;detail.textContent=value;row.append(title,detail);summary.append(row);
        });
        for (const [key,values] of [['tpl.fallbackTextFields',getFallbackTextFields()],['tpl.targetTextFields',getTargetTextFields()]]) {
            if (!values.length) continue;
            const row=document.createElement('div'), title=document.createElement('dt'), detail=document.createElement('dd');
            title.textContent=window.t(key);detail.textContent=values.join(', ');row.append(title,detail);summary.append(row);
        }
    }
    const sample=document.getElementById('recipe-review-sample');
    if (sample) sample.textContent=[editorState.sampleName,editorState.fileType?.toUpperCase(),recipeIsWorkbook() ? editorState.tabularSettings?.sheet_name || editorState.loadedConfig?.sheet_name : editorState.sourceEncoding || editorState.loadedConfig?.encoding].filter(Boolean).join(' · ');
    const name=document.getElementById('recipe-name');if(name)name.oninput=updateRecipeSaveBehavior;
    updateRecipeSaveBehavior();
}

function updateRecipeSaveBehavior() {
    const status=document.getElementById('recipe-save-behavior');
    const name=document.getElementById('recipe-name');if(name?.value.trim())name.removeAttribute('aria-invalid');
    if(status)status.textContent=recipeEditorText(editorState.loadedRecipe ? (document.getElementById('recipe-name').value.trim()===editorState.loadedRecipe.name ? 'saveUpdates' : 'saveCopy') : 'saveCreates');
}

function setAlert(msg, type='info') {
    const el = document.getElementById('template-editor-alert');
    if (!el) {
        if (msg && type === 'error') {
            if (document.getElementById('new-project-wizard')?.classList.contains('active')) wizardFeedback(msg);
            else formatListFeedback(msg);
        }
        return;
    }
    if (!msg) {el.replaceChildren();return;}
    if (el) {
        const alert = document.createElement('div');
        alert.className = `alert alert-${type}`;
        alert.textContent = msg;
        el.replaceChildren(alert);
    }
}

// --- SERWER I PLIKI ---

function recipeListRetry(kind) {
    let button=document.getElementById('recipe-retry-'+kind);
    if(!button) {
        button=document.createElement('button');button.type='button';button.id='recipe-retry-'+kind;
        button.className='btn btn-secondary';button.hidden=true;
        const select=document.getElementById(kind==='projects'?'editor-project-list':'editor-file-list');
        select.parentElement.append(button);
        button.onclick=()=>kind==='projects'?fetchServerProjectsForEditor():onEditorProjectChange(document.getElementById('editor-project-list').value);
    }
    button.textContent=window.t(kind==='projects'?'tpl.retryProjects':'tpl.retryFiles');
    return button;
}

function resetRecipeFilePicker() {
    const select = document.getElementById('editor-file-list');
    if (!select) return;
    let search = document.getElementById('recipe-file-search');
    if (!search) {
        search = document.createElement('input');
        search.id = 'recipe-file-search'; search.type = 'search'; search.className = 'form-input recipe-file-search';
        search.autocomplete = 'off'; search.autocapitalize = 'none'; search.spellcheck = false;
        search.oninput = () => { invalidateRecipeSource(); renderRecipeSourceFiles(); };
        select.before(search);
        const path = document.createElement('p');
        path.id = 'recipe-file-path'; path.className = 'recipe-file-path';
        path.setAttribute('role', 'status');
        select.after(path);
    }
    search.placeholder = window.t('tpl.filterFiles');
    search.setAttribute('aria-label', window.t('tpl.filterFiles'));
    select.setAttribute('aria-label', window.t('tpl.file'));
    select.setAttribute('aria-describedby', 'recipe-file-path');
    search.value = ''; search.disabled = true;
    recipeListRetry('files').hidden=true;
    editorState.serverFiles = [];
    document.getElementById('recipe-file-path').textContent = '';
}

function showRecipeSourcePath(message = '') {
    document.getElementById('recipe-file-path').textContent = document.getElementById('editor-file-list').value || message;
}

function renderRecipeSourceFiles() {
    const select = document.getElementById('editor-file-list');
    const previous = select.value;
    const files = editorState.serverFiles;
    const query = document.getElementById('recipe-file-search').value.trim().toLowerCase();
    const matches = files.map((path, index) => ({path, index})).filter(item => item.path.toLowerCase().includes(query));
    const empty = files.length ? window.t('tpl.noMatchingFiles') : window.t('wizard.noFiles');
    select.replaceChildren(new Option(matches.length ? window.t('tpl.selectFile') : empty, ''));
    for (const {path, index} of matches) {
        // Bound native popup labels, without making identical basenames ambiguous.
        // The stable ordinal disambiguates shortened labels; search and the status
        // below always use the entire path, including on touch devices.
        const prefix = `${index + 1}. `, chars = Array.from(path), room = 32 - prefix.length;
        const label = chars.length <= room ? path : chars.slice(0, 10).join('') + '…' + chars.slice(-(room - 11)).join('');
        select.append(new Option(prefix + label, path));
    }
    select.value = matches.some(item => item.path === previous) ? previous : '';
    select.disabled = !matches.length;
    showRecipeSourcePath(matches.length ? '' : empty);
}

function finishRecipeDownload(request) {
    if (!request || editorState.download !== request) return;
    request.button.textContent = request.label;
    request.button.disabled = request.disabled;
    editorState.download = null;
    request.restore(()=>request.button);
}

function invalidateRecipeSource() {
    recipeReadVersion++;
    finishRecipeDownload(editorState.download);
}


function fetchServerProjectsForEditor() {
    const select = document.getElementById('editor-project-list');
    if(!select || select.offsetParent === null) return;

    const state = editorState;
    const retry=recipeListRetry('projects');
    const restore=ScriptNekoUI.holdActionFocus(document.activeElement===select?select:retry,document.getElementById('editor-step-1'));
    retry.disabled=true;select.disabled=true;
    const request = {};
    state.projectListRequest = request;
    const current = () => state === editorState && state.projectListRequest === request
        && document.getElementById('template-editor-modal').classList.contains('active');
    select.innerHTML = `<option value="">${escapeHtml(window.t('common.loading'))}</option>`;
    return listAccessProjects()
        .then(projects => {
            if (!current()) return;
            retry.hidden=true;select.disabled=false;
            select.innerHTML = `<option value="">${escapeHtml(window.t('tpl.selectProject'))}</option>`;
            projects.forEach(project => {
                const opt = document.createElement('option');
                opt.value = project.id; opt.textContent = project.name || project.folder; select.appendChild(opt);
            });
        })
        .catch(e => { if (current()) {console.error(e); select.replaceChildren(new Option(window.t('common.error'), ''));retry.hidden=false;} })
        .finally(()=>{if(current())retry.disabled=false;restore(()=>current()?(retry.hidden?select:retry):null);});
}

function onEditorProjectChange(projectId) {
    const retry=recipeListRetry('files'),wasRetry=!retry.hidden;
    const restore=ScriptNekoUI.holdActionFocus(retry,document.getElementById('editor-step-1'));
    invalidateRecipeSource();
    resetRecipeFilePicker();retry.hidden=!wasRetry;retry.disabled=true;
    editorState.sourceMode = 'server';
    const state = editorState, request = {};
    state.fileListRequest = request;
    const current = () => state === editorState && state.fileListRequest === request
        && document.getElementById('template-editor-modal').classList.contains('active');
    const fileSelect = document.getElementById('editor-file-list');
    if (!projectId) {
        fileSelect.innerHTML = `<option value="">${escapeHtml(window.t('tpl.projectFirst'))}</option>`;
        fileSelect.disabled = true;retry.hidden=true;retry.disabled=false;restore(()=>document.getElementById('editor-project-list'));
        return;
    }
    fileSelect.innerHTML = `<option value="">${escapeHtml(window.t('common.loading'))}</option>`;
    fileSelect.disabled = true;

    return scriptNekoApi.request(`/api/v1/projects/${encodeURIComponent(projectId)}/recipe-sources`)
    .then(data => {
        if (!current()) return;
        if (data.project_id === projectId && Array.isArray(data.files) && data.files.every(f => typeof f === 'string')) {
            retry.hidden=true;state.serverFiles = data.files;
            document.getElementById('recipe-file-search').disabled = !data.files.length;
            renderRecipeSourceFiles();
        } else throw new Error(window.t('common.error'));
    })
    .catch(e => { if (current()) {console.error(e); fileSelect.replaceChildren(new Option(window.t('common.networkError'), ''));retry.hidden=false;} })
    .finally(()=>{if(current())retry.disabled=false;restore(()=>current()?(!retry.hidden?retry:fileSelect.disabled?document.getElementById('editor-project-list'):fileSelect):null);});
}

async function loadSelectedServerFileInternal() {
    if (editorState.download) return;
    const projectId = document.getElementById('editor-project-list').value;
    const file = document.getElementById('editor-file-list').value;
    
    if (!projectId || !file) {
        setAlert(window.t('tpl.selectProjectAndFile'), "error");
        return; 
    }

    editorState.sourceMode = 'server';
    editorState.sourceFile = null;
    editorState.sourceProjectId = projectId;
    editorState.sourceKey = file;
    const version = ++recipeReadVersion;
    const btn = document.getElementById('recipe-load-source');
    const request = {button:btn, label:btn.textContent, disabled:btn.disabled,
        restore:ScriptNekoUI.holdActionFocus(btn,document.getElementById('editor-step-1'))};
    editorState.download = request;
    btn.textContent = window.t('tpl.downloading');
    btn.disabled = true;

    try {
        const kind = file.split('.').pop().toLowerCase();
        const binary = recipeIsWorkbook(kind);
        const query = new URLSearchParams({source_key:file});
        if (!binary) query.set('encoding',recipeSourceEncoding());
        const data = await scriptNekoApi.request(`/api/v1/projects/${encodeURIComponent(projectId)}/recipe-sources/content?${query}`);
        if (!recipeReadCurrent(version)) return;
        if(typeof data.content === 'string' && data.project_id === projectId && data.source_key === file) {
            if (!data.content || data.content.trim() === '' || data.content.trim() === '{}') {
                setAlert(window.t('tpl.fileEmpty'), "warning");
            }
            if ((binary && data.encoding !== null) || (!binary && typeof data.encoding !== 'string')) throw new Error(window.t('common.error'));
            editorState.sourceEncoding = data.encoding;
            await loadEditorWithContent(file, data.content);
        } else {
            setAlert(window.t('tpl.readErrorPrefix') + data.error, 'error');
        }
    } catch(e) { 
        console.error(e);
        if (recipeReadCurrent(version)) setAlert(window.t('tpl.readErrorPrefix') + e.message, 'error');
    } finally {
        finishRecipeDownload(request);
    }
}

async function prepareEditorWithFiles(projectId) {
    openTemplateEditor();
    const state = editorState, version = recipeReadVersion;
    const opening = state.projectListingPromise;
    await opening;
    if (state !== editorState || !recipeReadCurrent(version)) return;
    const select = document.getElementById('editor-project-list');
    select.value = projectId;
    if (select.value !== projectId) {setAlert(window.t('common.error'), 'error');return;}
    await onEditorProjectChange(projectId);
}

function recipeSourceEncoding() {
    return document.getElementById('recipe-source-encoding')?.value || 'utf-8';
}

function changeRecipeSourceEncoding() {
    invalidateRecipeSource();
    if (editorState.sourceMode === 'local') analyzeSampleFile();
}

async function analyzeSampleFile() {
    const input = document.getElementById('sample-file-input');
    if (!input || !input.files.length) return;
    const file = input.files[0];
    invalidateRecipeSource();
    const version = recipeReadVersion;
    editorState.sourceMode = 'local';
    editorState.sourceFile = file;
    if (file.size > 8 * 1024 * 1024) {setAlert(window.t('tpl.sampleTooLarge'), 'error');return;}
    setAlert(window.t('common.loading'));
    const kind = file.name.split('.').pop().toLowerCase();
    const binary = recipeIsWorkbook(kind);
    const query = new URLSearchParams(binary ? {template_type:kind} : {encoding:recipeSourceEncoding()});
    try {
        const result = await scriptNekoApi.request(`/api/v1/recipes/samples/decode?${query}`, {
            method:'POST', body:file, headers:{'Content-Type':'application/octet-stream'}
        });
        if (!recipeReadCurrent(version)) return;
        if (typeof result.content !== 'string' || (binary ? result.encoding !== null : typeof result.encoding !== 'string') || result.size !== file.size) {
            throw new Error(window.t('common.error'));
        }
        editorState.sourceEncoding = result.encoding;
        await loadEditorWithContent(file.name, result.content);
    } catch (error) {
        if (recipeReadCurrent(version)) setAlert(window.t('tpl.readErrorPrefix') + error.message, 'error');
    }
}

// --- PARSOWANIE I DETEKCJA ---

async function loadEditorWithContent(filename, content, format = null) {
    const version = ++recipeReadVersion;
    editorState.originalContent = content;
    editorState.sampleName = filename;
    editorState.activeMappingField = null;
    editorState.tabularInspection = null;
    editorState.tabularInspectionCache = new Map();
    editorState.tabularMappings = new Map();
    editorState.tabularRestoreMapping = null;
    editorState.tabularSettings = null;
    const tabularHost = document.getElementById('recipe-tabular-settings');
    if(tabularHost){tabularHost.replaceChildren();tabularHost.hidden=true;}
    document.getElementById('file-structure-tree')?.classList.remove('sn-format-grid-container');
    document.getElementById('sample-navigation')?.remove();
    const ext = filename.split('.').pop().toLowerCase();
    const kind = format || (['json', 'xml', 'xliff', 'csv', 'sc',...recipeWorkbookTypes].includes(ext) ? ext
        : content.includes('1 string text =') ? 'unity' : ext);
    const extInput = document.getElementById('recipe-extension');
    if(extInput) extInput.value = '.' + ext;
    
    try {
        if (kind === 'json') {
            editorState.fileType = 'json';
            try {editorState.rawData = JSON.parse(content);}
            catch (_) {if (recipeReadCurrent(version)) setAlert(window.t('wizard.feedback.incomplete'),'error');return false;}
            processJsonStructure(editorState.rawData);
            
        } else if (kind === 'sc' || kind === 'unity') {
            setAlert(window.t('common.loading'));
            const data = await scriptNekoApi.request('/api/v1/recipes/preview', {json:{
                schema_version:2, name:'preview', file_extension:'.' + ext, template_type:kind,
                config:{...(editorState.loadedConfig || {}), encoding:editorState.sourceEncoding || editorState.loadedConfig?.encoding || 'utf-8'},
                sample_content:content
            }});
            if (!recipeReadCurrent(version)) return false;
            if (!data.units.length) throw new Error(window.t('tpl.fileEmpty'));
            editorState.fileType = kind;
            editorState.structure = {samples:data.units.map(unit=>({ID:unit.key, 'Mówca':unit.speaker || '-', Tekst:unit.source}))};
            editorState.maxSamples = data.units.length;
            initializeMappingUI();
            switchStep(2);
            setAlert(window.t('tpl.loaded').replace('{file}', filename), 'success');
            return true;
        } else if (kind === 'xml' || kind === 'xliff' || kind === 'txt') {
            editorState.fileType = 'xml';
            const parser = new DOMParser();
            const xmlDoc = parser.parseFromString(content, "text/xml");
            if (xmlDoc.getElementsByTagName("parsererror").length > 0) throw new Error(window.t('tpl.xmlParseError'));
            
            const ns = xmlDoc.documentElement.namespaceURI;
            if (ns) {
                editorState.detectedNamespace = ns;
                console.log("🧠 Wykryto Namespace:", ns);
            } else {
                editorState.detectedNamespace = null;
            }

            editorState.rawData = xmlDoc;
            processXmlStructure(xmlDoc);
            
        } else if (recipeIsWorkbook(kind)) {
            editorState.fileType = kind;
            editorState.sourceEncoding = null;
            editorState.tabularSettings = {...(editorState.loadedConfig || {}),has_header:editorState.loadedConfig?.has_header ?? true};
            if (!(await inspectRecipeTabularSource(0))) return false;
            if (!recipeReadCurrent(version)) return false;
            initializeMappingUI();switchStep(2);
            setAlert(window.t('tpl.loaded').replace('{file}',filename),'success');return true;
        } else if (kind === 'csv') {
            editorState.fileType = 'csv';
            if(typeof Papa === 'undefined') throw new Error(window.t('tpl.noPapa'));
            processCsvStructure(content, editorState.loadedConfig
                ? (editorState.loadedConfig.has_header ?? false) : true,
                editorState.loadedConfig ? (editorState.loadedConfig.delimiter ?? ';') : '');
            return true;
            
        } else {
            throw new Error(window.t('tpl.unsupportedFormatPrefix') + ext);
        }
        
        // JSON has already built the mapping form in finalizeJsonSuccess.
        // Replacing it again would discard the newly focused first field.
        if(kind!=='json') {initializeMappingUI();switchStep(2);}
        
        let msg = window.t('tpl.loaded').replace('{file}', filename);
        if (editorState.detectedNamespace) {
            msg += ' ' + window.t('tpl.namespaceDetected');
        }
        setAlert(msg, 'success');

    } catch (err) {
        if (recipeReadCurrent(version)) setAlert(window.t('tpl.analyzeErrorPrefix') + err.message, 'error');
        return false;
    }
    return true;
}

function jsonPointerPart(value) {return String(value).replaceAll('~','~0').replaceAll('/','~1');}
function jsonRecipeError() {return new Error(recipeEditorText('jsonMappingError'));}
function jsonRecipeValue(id, fallback) {
    const input=document.getElementById(id),text=input?.value.trim();
    try {return text ? JSON.parse(text) : fallback;} catch (_) {throw jsonRecipeError();}
}
function jsonRecipeRef(value) {
    if (value.trim().startsWith('{')) {
        let ref;try {ref=JSON.parse(value);} catch (_) {throw jsonRecipeError();}
        if (!ref || typeof ref!=='object' || Array.isArray(ref) || typeof ref.pointer!=='string') throw jsonRecipeError();
        return ref;
    }
    return {pointer:jsonRecipePointerValue(value)};
}
function jsonRecipeRefText(ref) {
    return ref && (ref.scope && ref.scope!=='record' || ref.levels!==undefined || /[\r\n]/.test(ref.pointer))
        ? JSON.stringify(ref) : ref?.pointer ?? '';
}
function jsonRecipePointerText(pointer) {return /[\r\n]/.test(pointer)?JSON.stringify(pointer):pointer;}
function jsonRecipePointerValue(value) {
    if(!value.trim().startsWith('"'))return value;
    let pointer;try {pointer=JSON.parse(value);} catch(_){throw jsonRecipeError();}
    if(typeof pointer!=='string')throw jsonRecipeError();return pointer;
}

// This tree is an authoring hint only. The host parser validates all selected
// records and every destination; browser sampling cannot authorize an import.
function selectJsonRecords(data, tokens) {
    if (!Array.isArray(tokens)) throw jsonRecipeError();
    let nodes=[data],visited=0;
    for (const token of tokens) {
        const next=[];
        for (const value of nodes) {
            if (++visited>10000) break;
            if (token && typeof token==='object' && !Array.isArray(token)) {
                if (token.each===true && Object.keys(token).length===1) {
                    if (value!==null && typeof value==='object') next.push(...Object.values(value).slice(0,1000));
                } else if (token.descendants===true && Object.keys(token).length===1) {
                    const pending=[value];
                    while (pending.length && visited++<10000) {
                        const node=pending.pop();next.push(node);
                        if (node!==null && typeof node==='object') pending.push(...Object.values(node).slice(0,1000).reverse());
                    }
                } else throw jsonRecipeError();
            } else if ((typeof token==='string' || Number.isSafeInteger(token) && token>=0)
                && value!==null && typeof value==='object' && Object.hasOwn(value,token)) next.push(value[token]);
            else if (typeof token!=='string' && !(Number.isSafeInteger(token) && token>=0)) throw jsonRecipeError();
            if (next.length>=10000) break;
        }
        nodes=next.slice(0,10000);
    }
    editorState.structure={records:tokens,samples:nodes.slice(0,5)};
    editorState.sampleIndex=0;editorState.maxSamples=Math.min(nodes.length,5);
}

function updateJsonContainer() {
    editorState.mappingPreview=null;
    if (editorState.originalContent===null) return true;
    try {
        selectJsonRecords(editorState.rawData,jsonRecipeValue('recipe-records',[]));
        resetPreviewValues();renderTreeForSample(0);setAlert('');return true;
    } catch (error) {
        editorState.structure=null;editorState.maxSamples=0;editorState.sampleIndex=0;
        document.getElementById('sample-navigation')?.setAttribute('hidden','');
        document.getElementById('file-structure-tree').replaceChildren();
        resetPreviewValues('error');setAlert(error.message,'error');return false;
    }
}

function jsonRecipeCandidates(data) {
    const candidates=new Map(),pending=[{value:data,tokens:[],depth:0}],preferred=/^(text|dialogue|dialog|source|message|line|original|content|msg)(?:[._/\-]|$)/i;
    const containsText=(value,depth=0)=>typeof value==='string' || depth<3 && value!==null && typeof value==='object'
        && Object.values(value).slice(0,16).some(item=>containsText(item,depth+1));
    let visited=0;
    const score=value=>{
        if(typeof value==='string')return 3;
        if(!value || typeof value!=='object')return 0;
        const entries=Object.entries(value);return entries.some(([key,item])=>preferred.test(key)&&containsText(item))?12
            :entries.some(([,item])=>typeof item==='string')?2:0;
    };
    const add=(tokens,values)=>{
        const scores=values.slice(0,8).map(score),positive=scores.filter(value=>value>0);
        if(!positive.length)return;
        const key=JSON.stringify(tokens),rank=positive.reduce((a,b)=>a+b,0)/scores.length+(tokens.length?1:0);
        if(!candidates.has(key)||candidates.get(key).score<rank)candidates.set(key,{tokens,score:rank});
    };
    add([], [data]);
    while(pending.length && visited++<1000) {
        const {value,tokens,depth}=pending.shift();if(!value || typeof value!=='object' || depth>=16)continue;
        const entries=Object.entries(value).slice(0,8);
        add([...tokens,{each:true}],entries.map(([,item])=>item));
        for(const [key,item]of entries)if(item!==null&&typeof item==='object')pending.push({value:item,
            tokens:Array.isArray(value)?[...tokens,{each:true}]:[...tokens,key],depth:depth+1});
    }
    if(!candidates.size)candidates.set('[]',{tokens:[],score:0});
    return [...candidates.values()].sort((a,b)=>b.score-a.score||a.tokens.length-b.tokens.length).slice(0,20);
}

function processJsonStructure(data) {
    editorState.jsonCandidates=jsonRecipeCandidates(data);
    const records=editorState.loadedConfig?.mapping?.records ?? editorState.jsonCandidates[0].tokens;
    selectJsonRecords(data,records);finalizeJsonSuccess();
}

function finalizeJsonSuccess() {
    editorState.fileType = 'json';
    const badge = document.getElementById('structure-type-badge');
    if(badge) badge.textContent = 'JSON';
    initializeMappingUI();
    switchStep(2);
}

function processXmlStructure(xmlDoc) {
    const allElements = xmlDoc.getElementsByTagName('*');
    const tagCounts = {};
    for(let el of allElements) { tagCounts[el.localName] = (tagCounts[el.localName] || 0) + 1; }
    
    const sortedTags = Object.entries(tagCounts).sort((a,b) => b[1] - a[1]);
    const unitTag = sortedTags[0][0]; 
    
    const units = [];
    for(let el of allElements) { if(el.localName === unitTag) units.push(el); }

    editorState.structure = { unitTag: unitTag, samples: units };
    editorState.maxSamples = units.length;
    const badge = document.getElementById('structure-type-badge');
    if(badge) badge.textContent = 'XML';
}

function readXmlConfig() {
    const original = editorState.loadedConfig || {};
    const mapField = document.getElementById('recipe-namespace_map');
    let namespaceMap;
    try {
        namespaceMap = JSON.parse(mapField.value);
        if (!namespaceMap || typeof namespaceMap !== 'object' || Array.isArray(namespaceMap) ||
            Object.values(namespaceMap).some(uri=>typeof uri!=='string')) throw new Error();
        mapField.removeAttribute('aria-invalid');
    } catch (_) {
        mapField.setAttribute('aria-invalid','true');
        throw Object.assign(new Error(window.t('wizard.feedback.xmlMap',{sample:'{"x":"urn:workspace"}'})),{field:mapField});
    }
    if (!namespaceMap || Array.isArray(namespaceMap) || typeof namespaceMap !== 'object'
        || Object.values(namespaceMap).some(value => typeof value !== 'string')) {
        throw new Error(window.t('tpl.xmlNamespacesError'));
    }
    return {...original, encoding:editorState.sourceEncoding || original.encoding || 'utf-8',
        base_unit_xpath:document.getElementById('recipe-base_unit_xpath').value,
        id_source:document.getElementById('recipe-id_source').value,
        source_path:document.getElementById('recipe-source_path').value,
        target_path:document.getElementById('recipe-target_path').value,
        write_target:document.getElementById('recipe-write_target').checked,
        gender_path:document.getElementById('recipe-gender_path').value || undefined,
        speaker_path:document.getElementById('recipe-speaker_path').value || undefined,
        namespace_map:namespaceMap, gender_map:original.gender_map || {}};
}

function readJsonConfig() {
    const idMode=document.getElementById('recipe-json-id-mode').value;
    const mapping={records:jsonRecipeValue('recipe-records',[]),id:{mode:idMode},
        sources:[jsonRecipeRef(document.getElementById('recipe-text_field').value),
            ...getFallbackTextFields().map(jsonRecipeRef)]};
    if(idMode==='field')mapping.id.value=jsonRecipeRef(document.getElementById('recipe-id_field').value);
    for(const [field,key]of [['speaker_field','speaker'],['gender_field','gender']]) {
        const value=document.getElementById('recipe-'+field).value;
        if(value.trim())mapping[key]=jsonRecipeRef(value);
    }
    const targets=getTargetTextFields();if(targets.length){mapping.targets=targets;mapping.target_mode=document.getElementById('recipe-json-target-mode').value;}
    for(const [id,key,fallback]of [['recipe-required_fields','required',[]],['recipe-json-filters','filters',[]],['recipe-json-characters','characters',null]]) {
        const value=jsonRecipeValue(id,fallback);
        if(key==='characters'?value!==null:Array.isArray(value)&&value.length)mapping[key]=value;
        else if(key!=='characters' && !Array.isArray(value))throw jsonRecipeError();
    }
    const config={encoding:editorState.sourceEncoding || editorState.loadedConfig?.encoding || 'utf-8',mapping};
    const genderMap=jsonRecipeValue('recipe-json-gender-map',{});
    if(!genderMap || typeof genderMap!=='object' || Array.isArray(genderMap))throw jsonRecipeError();
    if(Object.keys(genderMap).length)config.gender_map=genderMap;
    return config;
}

function readTabularConfig() {
    const original = editorState.loadedConfig || {};
    const column = (field, optional = false) => {
        const value = document.getElementById(`recipe-${field}`).value;
        if (value === '' && optional) return null;
        if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value))) throw new Error(window.t('tpl.csvColumnError'));
        return Number(value);
    };
    const idMode = document.getElementById('recipe-id_mode').value;
    const config = {...original, ...readRecipeTabularSourceConfig(),
        id_mode:idMode,
        id_column:idMode === 'row' && document.getElementById('recipe-id_column').value === '' ? 0 : column('id_column'), text_column:column('text_column'),
        gender_column:column('gender_column', true), speaker_column:column('speaker_column', true)};
    if (recipeIsWorkbook()) {delete config.encoding;delete config.delimiter;}
    const target = column('target_column', true);
    if (target === null) delete config.target_column;
    else config.target_column = target;
    return config;
}

function setTabularFieldValue(field, value) {
    const input = document.getElementById(`recipe-${field}`);
    const text = value === null || value === undefined ? '' : String(value);
    if (input.tagName === 'SELECT' && !Array.from(input.options).some(option => option.value === text)) {
        input.add(new Option(text, text));
    }
    input.value = text;
}

function scheduleMappingPreview() {
    clearTimeout(editorState.mappingPreviewTimer);
    editorState.mappingPreview = null;
    resetPreviewValues();
    const state = editorState;
    state.mappingPreviewTimer = setTimeout(() => {
        if (state === editorState && document.getElementById('template-editor-modal').classList.contains('active')) updateMappingPreview();
    }, 200);
}

function revealRecipeDetails(event) {
    const details=event.target;
    if(details.open && details.matches('details') && details.contains(document.activeElement)){
        requestAnimationFrame(()=>{if(details.isConnected && details.open)details.scrollIntoView({block:'start'});});
    }
}

function showMappingPreview(units) {
    const unit = units[editorState.sampleIndex];
    for (const [id, value] of [['preview-dialog', unit?.source], ['preview-dialog-id', unit?.key], ['preview-speaker', unit?.speaker]]) {
        const el = document.getElementById(id);
        if (el) el.textContent = value ?? '---';
    }
    const gender=document.getElementById('preview-gender');
    if(gender)gender.textContent=unit?recipeEditorText('gender'+(unit.gender==='M'?'Male':unit.gender==='F'?'Female':'Unknown')):'—';
    const target = document.getElementById('preview-target');
    if (target && unit) {
        if (Object.hasOwn(unit,'target')) {
            target.dataset.targetState = unit.target === null ? 'missing' : unit.target === '' ? 'empty' : 'value';
            target.textContent = unit.target === null ? window.t('tpl.jsonTargetMissing') : unit.target === '' ? window.t('tpl.jsonTargetEmpty') : unit.target;
        } else {delete target.dataset.targetState;target.textContent = '—';}
        const field = document.getElementById('preview-target-field');
        if (field) field.textContent = unit.target_field === '' ? recipeEditorText('jsonRecordValue') : unit.target_field ?? '—';
    }
    renderRecipePreviewRows(units);
    setRecipePreviewStatus('ready', Number.isSafeInteger(editorState.previewTotal)
        ? recipeEditorText('previewMatched',{index:editorState.sampleIndex+1,visible:units.length,total:editorState.previewTotal})
        : recipeEditorText('previewPosition',{index:editorState.sampleIndex + 1,total:editorState.maxSamples}));
}

// Reuse the parser's preview projection; selecting a row never reparses the file.
function renderRecipePreviewRows(units) {
    const body = document.getElementById('recipe-preview-rows');
    if (!body) return;
    body.replaceChildren();
    const state = editorState, version = recipeReadVersion;
    const start = Math.floor(state.sampleIndex / 5) * 5;
    const fragment = document.createDocumentFragment();
    for (let index = start; index < Math.min(start + 5,units.length); index++) {
        const unit = units[index], selected = index === state.sampleIndex;
        const row = document.createElement('tr');row.dataset.active = String(selected);
        const position = document.createElement('td'), button = document.createElement('button');
        button.type = 'button';button.dataset.recipePreviewIndex = String(index);
        button.textContent = String(index + 1);button.setAttribute('aria-pressed',String(selected));
        button.setAttribute('aria-label',recipeEditorText('previewPosition',{index:index + 1,total:units.length}));
        button.disabled = !!state.saving || !!state.pendingCommand;
        button.onclick = () => {
            if (state !== editorState || !recipeReadCurrent(version) || state.saving || state.pendingCommand) return;
            const restoreFocus = document.activeElement === button;
            state.sampleIndex = index;renderTreeForSample(index);
            if (restoreFocus) body.querySelector('[data-recipe-preview-index="' + index + '"]')?.focus({preventScroll:true});
        };
        position.append(button);row.append(position);
        for (const value of [unit.key,unit.speaker,unit.source,
            recipeEditorText('gender'+(unit.gender==='M'?'Male':unit.gender==='F'?'Female':'Unknown'))]) {
            const cell = document.createElement('td');cell.textContent = value ?? '—';cell.title = cell.textContent;row.append(cell);
        }
        fragment.append(row);
    }
    body.append(fragment);
}

function refreshRecipePreview() {
    if (editorState.saving || editorState.pendingCommand) return;
    if (recipeUsesMappingPreview() || document.getElementById('recipe-plugin-config')) void updateMappingPreview(true);
    else updatePreview();
}

async function updateMappingPreview(retry = false) {
    const state = editorState;
    const version = recipeReadVersion;
    clearTimeout(state.mappingPreviewTimer);
    if (document.getElementById('recipe-plugin-config')) return updatePluginMappingPreview(retry);
    const json = state.fileType === 'json';
    const tabular = recipeIsTabular(state.fileType);
    if (!document.getElementById(tabular ? 'recipe-id_mode' : json ? 'recipe-records' : 'recipe-namespace_map') || state.originalContent === null) return true;
    if(tabular && !retry && (!document.getElementById('recipe-text_column').value ||
       (document.getElementById('recipe-id_mode').value!=='row' && !document.getElementById('recipe-id_column').value))){
        state.mappingPreview=null;
        resetPreviewValues();
        setAlert(window.t('wizard.feedback.beforeMap'),'info');
        return false;
    }
    let config;
    try {config = tabular ? readTabularConfig() : json ? readJsonConfig() : readXmlConfig();} catch (error) {
        state.mappingPreview = null;
        resetPreviewValues('error');
        if (error.field && retry) {
            const details=error.field.closest('details');
            if(details)details.open=true;
            selectRecipePane('fields');
            error.field.focus();
            error.field.scrollIntoView({block:'nearest'});
        }
        setAlert(error.message, 'error');return false;
    }
    // An empty JSON pointer can identify a scalar record, but not an object.
    // Wait while the user fills the ID field. Explicit validation still runs.
    if (json && !retry && config.mapping.id.mode === 'field'
        && !document.getElementById('recipe-id_field').value
        && state.structure?.samples?.some(record => record !== null && typeof record === 'object')) {
        state.mappingPreview = null;
        resetPreviewValues();
        setAlert('');
        return false;
    }
    if (!tabular && !json && (!config.base_unit_xpath || !config.id_source || !config.source_path)) {
        state.mappingPreview = null;resetPreviewValues();return false;
    }
    const key = JSON.stringify(config);
    if (state.mappingPreview?.key === key && !(retry && state.mappingPreview.failed)) {
        if (state.mappingPreview.units) showMappingPreview(state.mappingPreview.units);
        return state.mappingPreview.promise;
    }
    const preview = {key};
    state.mappingPreview = preview;
    resetPreviewValues();
    setRecipePreviewStatus('loading');
    preview.promise = (async () => {
        try {
            const result = await scriptNekoApi.request('/api/v1/recipes/preview', {json:{
                schema_version:2, name:'preview', template_type:state.fileType, file_extension:'.'+state.fileType,
                config, sample_content:state.originalContent
            }});
            if (state !== editorState || state.mappingPreview !== preview || !recipeReadCurrent(version)) return false;
            validateRecipePreviewResponse(result);
            if (!result.units.length) throw new Error(window.t(tabular ? state.fileType === 'csv' ? 'tpl.csvNoUnits' : 'v3.formatEditor.workbookNoUnits' : json ? 'tpl.jsonNoUnits' : 'tpl.xmlNoUnits'));
            const samples = result.units.map(unit => {
                if (tabular) return state.fileType === 'csv' ? unit.sample_csv : unit.sample_spreadsheet;
                if (json) return unit.sample_json;
                const document = new DOMParser().parseFromString(unit.sample_xml, 'text/xml');
                if (document.getElementsByTagName('parsererror').length) throw new Error(window.t('tpl.xmlParseError'));
                return document.documentElement;
            });
            preview.units = result.units;
            state.previewTotal=result.total;
            state.structure = {...state.structure, samples};state.sampleIndex = 0;state.maxSamples = samples.length;
            renderTreeForSample(0);
            showMappingPreview(result.units);
            setAlert('');return true;
        } catch (error) {
            if (state === editorState && state.mappingPreview === preview && recipeReadCurrent(version)) {
                preview.failed = true;
                resetPreviewValues('error');setAlert(error.message, 'error');
            }
            return false;
        }
    })();
    return preview.promise;
}

function readPluginRecipeConfig() {
    let config;
    try {config = JSON.parse(document.getElementById('recipe-plugin-config').value);}
    catch (_) {throw new Error(window.t('tpl.invalidConfig'));}
    if (!config || Array.isArray(config) || typeof config !== 'object') throw new Error(window.t('tpl.invalidConfig'));
    return config;
}

async function updatePluginMappingPreview(retry = false) {
    const state = editorState, version = recipeReadVersion;
    let config;
    try {config = readPluginRecipeConfig();} catch (error) {
        state.mappingPreview = null;resetPreviewValues('error');setAlert(error.message,'error');return false;
    }
    if (state.originalContent === null) {setRecipePreviewStatus('waiting',window.t('tpl.previewUnavailable'));return true;}
    const key = JSON.stringify(config);
    if (state.mappingPreview?.key === key && !(retry && state.mappingPreview.failed)) {
        if (state.mappingPreview.units) showMappingPreview(state.mappingPreview.units);
        return state.mappingPreview.promise;
    }
    const preview = {key};state.mappingPreview = preview;resetPreviewValues();setRecipePreviewStatus('loading');
    preview.promise = (async()=>{
        try {
            const result = await scriptNekoApi.request('/api/v1/recipes/preview',{json:{schema_version:2,name:'preview',template_type:state.fileType,
                file_extension:document.getElementById('recipe-extension').value || '.json',config,sample_content:state.originalContent}});
            if (state !== editorState || state.mappingPreview !== preview || !recipeReadCurrent(version)) return false;
            validateRecipePreviewResponse(result);
            if (!result.units.length) throw new Error(window.t('tpl.fileEmpty'));
            preview.units = result.units;state.structure = {samples:result.units};state.maxSamples = result.units.length;state.sampleIndex = 0;
            renderTreeForSample(0);showMappingPreview(result.units);setAlert('');return true;
        } catch (error) {
            if (state === editorState && state.mappingPreview === preview && recipeReadCurrent(version)) {
                preview.failed = true;resetPreviewValues('error');setAlert(error.message,'error');
            }
            return false;
        }
    })();
    return preview.promise;
}

function validateRecipePreviewResponse(result) {
    if(!result || result.success!==true || !Number.isSafeInteger(result.total) || result.total<0 || result.total>100000
        || !Array.isArray(result.units) || result.units.length>5 || result.units.length>result.total
        || result.units.some(unit=>!unit || typeof unit.key!=='string' || typeof unit.source!=='string'
            || !(unit.speaker===null || typeof unit.speaker==='string') || !['M','F','unknown'].includes(unit.gender)
            || Object.hasOwn(unit,'target') && !(unit.target===null || typeof unit.target==='string')
            || Object.hasOwn(unit,'record_pointer') && typeof unit.record_pointer!=='string'))throw new Error(window.t('tpl.invalidResponse'));
}

function processCsvStructure(content, hasHeader, delimiter) {
    const parsed = Papa.parse(content, {header:false, delimiter, skipEmptyLines:false, preview:6});
    const error = parsed.errors.find(error => error.code !== 'UndetectableDelimiter');
    if (error) throw new Error(error.message);
    const rows = parsed.data;
    const width = Math.max(0, ...rows.map(row => row.length));
    // Keep numeric column identity even when headers are repeated or empty.
    editorState.structure = {
        headers: Array.from({length:width}, (_, index) => hasHeader ? (rows[0]?.[index] || '') : ''),
        delimiter: parsed.meta.delimiter, hasHeader,
        samples: (hasHeader ? rows.slice(1) : rows).filter(row => row.length !== 1 || row[0] !== '').slice(0, 5)
    };
    editorState.sampleIndex = 0;
    editorState.maxSamples = editorState.structure.samples.length;
    editorState.tabularSettings = {has_header:hasHeader,delimiter:parsed.meta.delimiter,encoding:editorState.sourceEncoding || 'utf-8'};
    const badge = document.getElementById('structure-type-badge');
    if(badge) badge.textContent = 'CSV';
    resetPreviewValues();
    initializeMappingUI();
    switchStep(2);
    void inspectRecipeTabularSource(0);
}

function readRecipeTabularSourceConfig() {
    const settings = editorState.tabularSettings || editorState.loadedConfig || {};
    const hasHeader = document.getElementById('recipe-has_header')?.checked ?? settings.has_header ?? true;
    if (recipeIsWorkbook()) {
        const integer = (field, fallback) => {
            const value = document.getElementById('recipe-' + field)?.value ?? settings[field] ?? fallback;
            if (!/^\d+$/.test(String(value)) || !Number.isSafeInteger(Number(value)) || Number(value) < 1) throw new Error(recipeEditorText('rowNumberError'));
            return Number(value);
        };
        const headerRow = integer('header_row',1);
        return {...(settings.sheet_name ? {sheet_name:settings.sheet_name} : {}),has_header:hasHeader,header_row:headerRow,start_row:integer('start_row',hasHeader ? headerRow + 1 : 1)};
    }
    const delimiter = document.getElementById('recipe-delimiter')?.value ?? settings.delimiter ?? ';';
    if (delimiter.length !== 1 || /[\r\n]/.test(delimiter)) throw new Error(window.t('tpl.csvDelimiterError'));
    return {has_header:hasHeader,delimiter,encoding:editorState.sourceEncoding || settings.encoding || 'utf-8'};
}

// Source inspection is independent of dialogue mapping. Responses belong to one
// source, one options snapshot and one requested page; paging never polls.
async function inspectRecipeTabularSource(offset = 0) {
    const state = editorState, version = recipeReadVersion;
    if (!recipeIsTabular(state.fileType) || state.originalContent === null) return true;
    let config;
    try {config = readRecipeTabularSourceConfig();} catch (error) {setAlert(error.message,'error');return false;}
    const key = JSON.stringify({config,offset});
    const request = {key};state.tabularInspectionRequest = request;
    const current = () => state === editorState && state.tabularInspectionRequest === request && recipeReadCurrent(version);
    state.tabularInspectionLoading = true;renderRecipeTabularSource({inspection:true});
    try {
        let result = state.tabularInspectionCache?.get(key);
        if (!result) {
            result = await scriptNekoApi.request('/api/v1/recipes/samples/inspect',{json:{sample_content:state.originalContent,template_type:state.fileType,config,offset,limit:10}});
            if (!current()) return false;
            if (!Array.isArray(result.columns) || !Array.isArray(result.rows) || !Array.isArray(result.sheets)
                || !Number.isSafeInteger(result.total_rows) || !Number.isSafeInteger(result.offset) || !Number.isSafeInteger(result.limit)
                || result.rows.some(row => !Number.isSafeInteger(row.row_number) || !Array.isArray(row.cells) || row.cells.some(cell => typeof cell !== 'string'))
                || result.columns.some(column => !Number.isSafeInteger(column.index) || typeof column.label !== 'string' || typeof column.letter !== 'string')) throw new Error(window.t('common.error'));
            state.tabularInspectionCache ||= new Map();state.tabularInspectionCache.set(key,result);
            if (state.tabularInspectionCache.size > 12) state.tabularInspectionCache.delete(state.tabularInspectionCache.keys().next().value);
        }
        if (!current()) return false;
        state.tabularInspection = result;
        state.tabularSettings = {...config,...(recipeIsWorkbook(state.fileType) ? {sheet_name:result.selected_sheet} : {})};
        state.structure = {...state.structure,headers:result.columns.map(column=>column.label),columns:result.columns};
        state.tabularInspectionLoading = false;renderRecipeTabularSource({inspection:true});refreshRecipeColumnChoices(state.tabularRestoreMapping);
        if(state.tabularRestoreMapping){for(const field of ['target_column','id_mode'])setTabularFieldValue(field,state.tabularRestoreMapping[field]);state.tabularRestoreMapping=null;updateRecipeIdMode();}
        setAlert('');return true;
    } catch (error) {
        if (current()) {state.tabularInspectionLoading = false;renderRecipeTabularSource({inspection:true});setAlert(window.t('tpl.analyzeErrorPrefix') + error.message,'error');}
        return false;
    }
}

async function updateRecipeTabularOptions() {
    if (editorState.saving || editorState.pendingCommand) return false;
    editorState.mappingPreview = null;resetPreviewValues();
    try {
        editorState.tabularSettings = readRecipeTabularSourceConfig();
        if (editorState.originalContent !== null && !(await inspectRecipeTabularSource(0))) return false;
        updatePreview();return true;
    } catch (error) {setAlert(window.t('tpl.analyzeErrorPrefix') + error.message,'error');return false;}
}

function recipeColumnLetter(index) {let result='';for(let number=index+1;number>0;number=Math.floor((number-1)/26))result=String.fromCharCode(65+(number-1)%26)+result;return result;}
function recipeColumnLabel(column) {return column.index + ' — ' + column.letter + ' · ' + (column.label || window.t('tpl.csvColumn'));}
function updateRecipeIdMode() {
    const mode = document.getElementById('recipe-id_mode'), input = document.getElementById('recipe-id_column');
    if(!mode || !input)return;
    const positions = mode.value === 'row';input.disabled=positions || !!editorState.saving || !!editorState.pendingCommand;input.required=!positions;
    const row=input.closest('.mapping-field');row?.querySelector('.sn-format-required')?.toggleAttribute('hidden',positions);
    const pick=row?.querySelector('.btn-pick');if(pick)pick.disabled=input.disabled;
}
function refreshRecipeColumnChoices(restored = null) {
    const columns = editorState.structure?.columns || [];
    for (const field of ['id_column','text_column','speaker_column','gender_column']) {
        const control = document.getElementById('recipe-' + field);
        if (control?.tagName !== 'SELECT') continue;
        const previous = restored ? restored[field] ?? '' : control.value;
        control.replaceChildren(new Option(window.t('common.choose'),''),...columns.map(column=>new Option(recipeColumnLabel(column),String(column.index))));
        control.value = columns.some(column=>String(column.index) === previous) ? previous : '';
        updateRecipeColumnExamples(control);
    }
}

function selectRecipeSheet(name) {
    const state=editorState;
    if(state.saving || state.pendingCommand || state.tabularInspectionLoading)return;
    const fields=['id_column','text_column','speaker_column','gender_column','target_column','id_mode'];
    const current=Object.fromEntries(fields.map(field=>[field,document.getElementById('recipe-'+field)?.value??'']));
    state.tabularMappings ||= new Map();
    if(state.tabularSettings?.sheet_name)state.tabularMappings.set(state.tabularSettings.sheet_name,current);
    state.tabularRestoreMapping=state.tabularMappings.get(name) || current;
    state.tabularSettings={...readRecipeTabularSourceConfig(),sheet_name:name};
    state.mappingPreview=null;resetPreviewValues();
    void inspectRecipeTabularSource(0).then(ok=>{if(ok && state===editorState)updatePreview();});
}

function updateRecipeColumnExamples(control) {
    const examples = control.closest('.mapping-field')?.querySelector('.sn-format-column-examples');
    if (!examples) return;
    examples.replaceChildren();
    if (control.value === '') return;
    const rows = editorState.tabularInspection?.rows || editorState.structure?.samples?.map(cells=>({cells})) || [];
    const values = [...new Set(rows.map(row=>row.cells[Number(control.value)] || '').filter(Boolean))].slice(0,3);
    for (const value of values) {const chip=document.createElement('span');chip.textContent=value;chip.title=value;examples.append(chip);}
}

function renderRecipeTabularControls(host, state, snapshot, workbook, settings) {
    const optionsOpen = document.getElementById('recipe-sheet-options')?.open || false;
    const focusedId = host.contains(document.activeElement) ? document.activeElement.id : '';
    host.replaceChildren();
    const controls = document.createElement('div');controls.className = 'sn-format-source-options';
    const header = document.createElement('input');header.type='checkbox';header.id='recipe-has_header';header.checked=settings.has_header ?? true;
    header.onchange = () => {
        if (workbook) {
            const headerRow = Number(document.getElementById('recipe-header_row').value), start = document.getElementById('recipe-start_row');
            if (Number(start.value) === (header.checked ? 1 : headerRow + 1)) start.value = header.checked ? String(headerRow + 1) : '1';
        }
        void updateRecipeTabularOptions();
    };
    if (workbook) {
        const sheetList = document.createElement('div');sheetList.className='sn-format-sheet-list';sheetList.setAttribute('aria-label',recipeEditorText('sheets'));
        for (const sheet of snapshot?.sheets || []) {
            const button=document.createElement('button');button.type='button';button.dataset.recipeSheet=sheet.name;button.setAttribute('aria-pressed',String(sheet.name===settings.sheet_name));
            button.disabled=!!state.tabularInspectionLoading || !!state.saving || !!state.pendingCommand;
            const name=document.createElement('span');name.textContent=sheet.name;name.title=sheet.name;
            const count=document.createElement('small');count.textContent=recipeEditorText('rowCount',{count:sheet.row_count});button.append(name,count);
            button.onclick=()=>selectRecipeSheet(sheet.name);
            sheetList.append(button);
        }
        host.append(sheetList);
        const options=document.createElement('details');options.id='recipe-sheet-options';options.className='sn-format-sheet-options';options.open=optionsOpen;
        const summary=document.createElement('summary');summary.textContent=recipeEditorText('sheetOptions');options.append(summary,controls);host.append(options);
        appendRecipeControl(controls,header,window.t('tpl.csvHasHeader')).classList.add('sn-format-checkbox');
        for (const [field,key,fallback] of [['header_row','headerRow',1],['start_row','startRow',settings.has_header===false?1:(settings.header_row||1)+1]]) {
            const input=document.createElement('input');input.id='recipe-'+field;input.type='number';input.min='1';input.step='1';input.className='form-input';input.value=String(settings[field]??fallback);input.onchange=()=>void updateRecipeTabularOptions();
            appendRecipeControl(controls,input,recipeEditorText(key));
        }
    } else {
        const delimiter=document.createElement('input');delimiter.id='recipe-delimiter';delimiter.className='form-input';delimiter.maxLength=1;delimiter.value=settings.delimiter??';';delimiter.onchange=()=>void updateRecipeTabularOptions();
        const separator=appendRecipeControl(controls,delimiter,window.t('tpl.csvDelimiter'));
        const preset=document.createElement('select');preset.id='recipe-delimiter-preset';preset.className='form-input';preset.setAttribute('aria-label',window.t('tpl.csvDelimiter'));
        for (const [value,key] of [[',','separatorComma'],[';','separatorSemicolon'],['\t','separatorTab'],['|','separatorPipe'],['','separatorCustom']]) preset.add(new Option(recipeEditorText(key),value));
        preset.value=[',',';','\t','|'].includes(delimiter.value)?delimiter.value:'';
        delimiter.hidden=preset.value!=='';
        preset.onchange=()=>{delimiter.hidden=preset.value!=='';if(preset.value){delimiter.value=preset.value;void updateRecipeTabularOptions();}else delimiter.focus();};
        separator.insertBefore(preset,delimiter);separator.classList.add('sn-format-separator-control');
        appendRecipeControl(controls,header,window.t('tpl.csvHasHeader')).classList.add('sn-format-checkbox');
        const encoding=document.getElementById('recipe-source-encoding').cloneNode(true);encoding.id='recipe-csv-encoding';encoding.removeAttribute('onchange');encoding.className='form-input';encoding.value=state.sourceEncoding || settings.encoding || 'utf-8';
        encoding.onchange=()=>void reloadRecipeCsvEncoding(encoding.value);
        appendRecipeControl(controls,encoding,window.t('tpl.encoding'));host.append(controls);
    }
    if(focusedId)document.getElementById(focusedId)?.focus({preventScroll:true});
}

function renderRecipeTabularSource({inspection=false} = {}) {
    const host = document.getElementById('recipe-tabular-settings'), tree = document.getElementById('file-structure-tree');
    if (!host || !tree) return;
    const tabular = recipeIsTabular();host.hidden = !tabular;
    if (!tabular) {host.replaceChildren();tree.classList.remove('sn-format-grid-container');return;}
    const state = editorState, snapshot = state.tabularInspection, workbook = recipeIsWorkbook();
    const settings = state.tabularSettings || state.loadedConfig || {};
    // CSV inspection only changes the grid. Replacing the controls here would
    // discard a custom delimiter, focus or selection entered during the request.
    // Workbook controls also display sheet names returned by inspection.
    if (!inspection || workbook || !host.querySelector('#recipe-delimiter-preset')) {
        renderRecipeTabularControls(host,state,snapshot,workbook,settings);
    }
    tree.replaceChildren();tree.classList.add('sn-format-grid-container');
    const heading=document.createElement('div');heading.className='sn-format-grid-heading';
    const title=document.createElement('h4');title.textContent=workbook?recipeEditorText('sheetPreview',{name:settings.sheet_name || ''}):recipeEditorText('dataPreview');
    const count=document.createElement('span');count.textContent=state.tabularInspectionLoading?window.t('common.loading'):recipeEditorText('rowCount',{count:snapshot?.total_rows??0});heading.append(title,count);tree.append(heading);
    const wrap=document.createElement('div');wrap.className='sn-format-source-grid-wrap';wrap.setAttribute('aria-busy',String(!!state.tabularInspectionLoading));
    const table=document.createElement('table');table.id='recipe-source-grid';table.setAttribute('aria-label',title.textContent);
    const thead=document.createElement('thead'), headRow=document.createElement('tr'), first=document.createElement('th');first.scope='col';first.textContent='#';headRow.append(first);
    for (const column of snapshot?.columns || []) {
        const th=document.createElement('th');th.scope='col';const button=document.createElement('button');button.type='button';button.dataset.recipeColumn=String(column.index);button.textContent=column.letter + ' · ' + column.label;button.title=recipeColumnLabel(column);
        button.disabled=!!state.tabularInspectionLoading || !!state.saving || !!state.pendingCommand;
        button.onclick=()=>{const input=document.getElementById(state.activeMappingField);if(!input || !input.matches('[id$="_column"]')){selectRecipePane('fields');setAlert(recipeEditorText('chooseColumnField'),'info');return;}input.value=String(column.index);updateRecipeColumnExamples(input);selectRecipePane('fields');input.focus();updatePreview();};th.append(button);headRow.append(th);
    }
    thead.append(headRow);const tbody=document.createElement('tbody');
    for (const row of snapshot?.rows || []) {const tr=document.createElement('tr'), index=document.createElement('td');index.textContent=String(row.row_number);tr.append(index);for(const column of snapshot.columns){const td=document.createElement('td');td.textContent=row.cells[column.index]??'';td.title=td.textContent;tr.append(td);}tbody.append(tr);}
    table.append(thead,tbody);wrap.append(table);tree.append(wrap);
    const pager=document.createElement('div');pager.className='sn-format-grid-pager';const range=document.createElement('span');range.id='recipe-source-range';
    range.textContent=recipeEditorText('rowRange',{start:snapshot?.rows.length?(snapshot.offset+1):0,end:(snapshot?.offset||0)+(snapshot?.rows.length||0),total:snapshot?.total_rows||0});pager.append(range);
    for (const [direction,key] of [[-1,'previousPage'],[1,'nextPage']]) {
        const button=document.createElement('button');button.type='button';button.id=direction<0?'recipe-source-prev':'recipe-source-next';button.className='btn sn-settings-ghost';button.textContent=direction<0?'‹':'›';button.setAttribute('aria-label',recipeEditorText(key));
        button.disabled=!!state.tabularInspectionLoading || !snapshot || !!state.saving || !!state.pendingCommand || (direction<0?snapshot.offset===0:snapshot.offset+snapshot.rows.length>=snapshot.total_rows);
        button.onclick=()=>void inspectRecipeTabularSource(Math.max(0,snapshot.offset+direction*snapshot.limit));pager.append(button);
    }
    tree.append(pager);document.getElementById('sample-navigation')?.remove();
}

async function reloadRecipeCsvEncoding(encoding) {
    const state=editorState;
    if (state.saving || state.pendingCommand) return;
    const version=++recipeReadVersion;
    state.mappingPreview=null;resetPreviewValues();setAlert(window.t('common.loading'));
    try {
        const result=state.sourceFile
            ? await scriptNekoApi.request('/api/v1/recipes/samples/decode?'+new URLSearchParams({encoding}),{method:'POST',body:state.sourceFile,headers:{'Content-Type':'application/octet-stream'}})
            : state.sourceProjectId && state.sourceKey
                ? await scriptNekoApi.request('/api/v1/projects/'+encodeURIComponent(state.sourceProjectId)+'/recipe-sources/content?'+new URLSearchParams({source_key:state.sourceKey,encoding}))
                : null;
        if(state!==editorState || !recipeReadCurrent(version))return;
        if(!result || typeof result.content!=='string' || typeof result.encoding!=='string')throw new Error(recipeEditorText('encodingNeedsSample'));
        state.originalContent=result.content;state.sourceEncoding=result.encoding;state.mappingPreview=null;resetPreviewValues();state.tabularSettings={...readRecipeTabularSourceConfig(),encoding:result.encoding};state.tabularInspectionCache=new Map();
        if(await inspectRecipeTabularSource(0)){updatePreview();updateRecipeWorkspace();}
    }catch(error){if(state===editorState && recipeReadCurrent(version))setAlert(error.message,'error');}
}

function createTargetPreview(container) {
    if (document.getElementById('preview-target')) return;
    const targetLabel = document.createElement('p');targetLabel.textContent = window.t('tpl.jsonTargetPreview');
    const target = document.createElement('div');target.id = 'preview-target';target.className = 'preview-val';
    const fieldLabel = document.createElement('p');fieldLabel.textContent = window.t('tpl.jsonWriteField');
    const field = document.createElement('div');field.id = 'preview-target-field';field.className = 'preview-val';
    const preview = document.createElement('section');preview.className = 'live-preview-box';
    if (editorState.fileType === 'csv' && !document.getElementById('preview-dialog-id')) {
        const label = document.createElement('p');label.textContent = window.t('tpl.csvPreviewId');
        const id = document.createElement('div');id.id = 'preview-dialog-id';id.className = 'preview-val';preview.append(label, id);
    }
    preview.append(targetLabel, target, fieldLabel, field);container.append(preview);
}

// --- UI MAPOWANIA ---

function createRecipeFieldGroup(container, name, titleKey, helpKey, collapsible = false) {
    const group = document.createElement(collapsible ? 'details' : 'section');
    group.className = 'sn-format-field-group' + (collapsible ? ' sn-format-disclosure' : '');
    group.id = 'recipe-group-' + name;
    const heading = document.createElement(collapsible ? 'summary' : 'h4');
    heading.textContent = recipeEditorText(titleKey);
    group.append(heading);
    if (helpKey) {
        const help = document.createElement('p');help.className = 'sn-format-group-help';help.textContent = recipeEditorText(helpKey);group.append(help);
    }
    const body = document.createElement('div');body.className = 'sn-format-group-fields';group.append(body);container.append(group);
    return body;
}

function appendRecipeControl(container, control, labelText, helpText = '') {
    const wrapper = document.createElement('div');wrapper.className = 'sn-settings-field sn-format-control';
    const label = document.createElement('label');label.htmlFor = control.id;label.textContent = labelText;
    wrapper.append(label,control);
    if (helpText) {
        const help = document.createElement('p');help.className = 'fallback-mapping-help';help.id = control.id + '-hint';help.textContent = helpText;control.setAttribute('aria-describedby',help.id);wrapper.append(help);
    }
    container.append(wrapper);
    return wrapper;
}

function initializeMappingUI() {
    const type = editorState.fileType;
    const form = document.getElementById('template-recipe-form');
    if (!form) return;
    const previousView = {advanced:document.getElementById('recipe-group-advanced')?.open,writing:document.getElementById('recipe-group-writing')?.open,scrollTop:form.scrollTop};
    form.replaceChildren();
    const container = document.createElement('div');
    container.id = `mapping-container-${type}`;
    container.className = 'recipe-fields-container sn-settings-stack';
    form.append(container);
    const tree = document.getElementById('file-structure-tree');
    if (recipeIsTabular(type)) renderRecipeTabularSource();
    else if (editorState.structure?.samples?.length) {renderRecipeTabularSource();renderTreeForSample(0);}
    else if (tree) tree.textContent = window.t(type === 'csv' ? 'tpl.previewCsvUnavailable' : 'tpl.previewUnavailable');
    document.getElementById('sample-navigation')?.toggleAttribute('hidden',!editorState.structure?.samples?.length);

    if (type === 'json') {
        const mapping=editorState.loadedConfig?.mapping || {};
        const basic = createRecipeFieldGroup(container,'required','requiredFields','jsonFieldHint');
        const idMode=document.createElement('select');idMode.id='recipe-json-id-mode';idMode.className='form-input';
        for(const mode of ['path','key','field'])idMode.add(new Option(recipeEditorText('jsonId'+mode[0].toUpperCase()+mode.slice(1)),mode));
        idMode.value=mapping.id?.mode || 'path';
        idMode.onchange=()=>{updateJsonIdMode();updatePreview();};
        createMappingField(basic,'id_field',recipeEditorText('jsonIdMode'),false,'/id');
        const idRow=document.getElementById('recipe-id_field').closest('.mapping-field');
        idRow.querySelector('.mapping-input-wrapper').prepend(idMode);
        idMode.setAttribute('aria-label',recipeEditorText('jsonIdMode'));
        idRow.onclick=event=>{if(event.target!==idMode && idMode.value==='field')activateRecipeMappingField(idRow,document.getElementById('recipe-id_field'));};
        document.getElementById('recipe-id_field').value=jsonRecipeRefText(mapping.id?.value);
        createMappingField(basic,'text_field',window.t('tpl.fieldText'),false,'/text');
        document.getElementById('recipe-text_field').value=mapping.sources?.length?jsonRecipeRefText(mapping.sources[0])
            :jsonRecipeRefText({pointer:suggestJsonSource(editorState.structure?.samples?.[0])});
        if(typeof editorState.structure?.samples?.[0]==='string')document.getElementById('recipe-text_field').placeholder=recipeEditorText('jsonRecordValue');
        updateJsonIdMode();
        const optional = createRecipeFieldGroup(container,'optional','optionalFields','optionalHint');
        createMappingField(optional,'speaker_field',window.t('tpl.fieldSpeaker'),false,'/speaker');
        createMappingField(optional,'gender_field',window.t('tpl.fieldGender'),false,'/gender');
        document.getElementById('recipe-speaker_field').value=jsonRecipeRefText(mapping.speaker);
        document.getElementById('recipe-gender_field').value=jsonRecipeRefText(mapping.gender);
        const writing = createRecipeFieldGroup(container,'writing','writeFields','writeHint',true);
        createTargetTextFields(writing);
        const advanced = createRecipeFieldGroup(container,'advanced','advanced','advancedHint',true);
        const candidates=document.createElement('select');candidates.id='recipe-json-collection';candidates.className='form-input';
        candidates.add(new Option(recipeEditorText('jsonCustomRecords'),''));
        for(const candidate of editorState.jsonCandidates || []) {
            const value=JSON.stringify(candidate.tokens);
            candidates.add(new Option(candidate.tokens.length?value:recipeEditorText('jsonRootRecord'),value));
        }
        const records=mapping.records ?? editorState.structure?.records ?? [];
        candidates.value=JSON.stringify(records);
        candidates.onchange=()=>{if(!candidates.value)return;document.getElementById('recipe-records').value=candidates.value;updateJsonContainer();updatePreview();};
        const sourceOptions=document.getElementById('recipe-tabular-settings');
        if(sourceOptions && editorState.originalContent!==null) {
            sourceOptions.hidden=false;appendRecipeControl(sourceOptions,candidates,recipeEditorText('jsonCollection'));
        } else appendRecipeControl(advanced,candidates,recipeEditorText('jsonCollection'));
        jsonRecipeJsonControl(advanced,'recipe-records',records,'jsonRecords','jsonRecordsHint',()=>{candidates.value='';updateJsonContainer();updatePreview();});
        jsonRecipeJsonControl(advanced,'recipe-required_fields',mapping.required || [],'jsonRequired','jsonRequiredHint');
        jsonRecipeJsonControl(advanced,'recipe-json-filters',mapping.filters || [],'jsonFilters','jsonFiltersHint');
        jsonRecipeJsonControl(advanced,'recipe-json-characters',mapping.characters ?? null,'jsonCharacters','jsonCharactersHint');
        jsonRecipeJsonControl(advanced,'recipe-json-gender-map',editorState.loadedConfig?.gender_map || {},'jsonGenderMap','jsonGenderMapHint');
        createFallbackTextFields(advanced);
        setFallbackTextFields((mapping.sources || []).slice(1).map(jsonRecipeRefText));
        setTargetTextFields(mapping.targets || []);
    } else if (type === 'xml') {
        const prefix = editorState.detectedNamespace ? 'x:' : '';
        const basic = createRecipeFieldGroup(container,'required','requiredFields','requiredHint');
        createMappingField(basic,'id_source',window.t('tpl.fieldIdXml'),true,`${prefix}id`);
        createMappingField(basic,'source_path',window.t('tpl.fieldSourcePath'),true,`${prefix}source`);
        const optional = createRecipeFieldGroup(container,'optional','optionalFields','optionalHint');
        createMappingField(optional,'speaker_path',window.t('tpl.fieldSpeaker'),false);
        createMappingField(optional,'gender_path',window.t('tpl.fieldGender'),false);
        const writing = createRecipeFieldGroup(container,'writing','writeFields','writeHint',true);
        createMappingField(writing,'target_path',window.t('tpl.xmlTargetPath'),false,'target');
        document.getElementById('recipe-target_path').value = editorState.loadedConfig?.target_path ?? 'target';
        const writeTarget = document.createElement('input');writeTarget.type = 'checkbox';writeTarget.id = 'recipe-write_target';
        writeTarget.checked = editorState.loadedConfig?.write_target ?? false;writeTarget.onchange = updatePreview;
        appendRecipeControl(writing,writeTarget,window.t('tpl.xmlWriteTarget'),window.t('tpl.xmlWriteTargetHelp')).classList.add('sn-format-checkbox');
        const advanced = createRecipeFieldGroup(container,'advanced','advanced','advancedHint',true);
        const xpath = document.createElement('input');xpath.type = 'text';xpath.id = 'recipe-base_unit_xpath';xpath.className = 'form-input';
        xpath.value = editorState.loadedConfig?.base_unit_xpath || (editorState.structure?.unitTag ? `.//${prefix}${editorState.structure.unitTag}` : '');
        const namespaces = document.createElement('textarea');namespaces.id = 'recipe-namespace_map';namespaces.className = 'form-textarea';namespaces.rows = 3;
        namespaces.value = JSON.stringify(editorState.loadedConfig?.namespace_map || (editorState.detectedNamespace ? {x:editorState.detectedNamespace} : {}),null,2);
        xpath.oninput = scheduleMappingPreview;namespaces.oninput = scheduleMappingPreview;xpath.onchange = updatePreview;namespaces.onchange = updatePreview;
        appendRecipeControl(advanced,xpath,recipeEditorText('unitXPath'),recipeEditorText('unitXPathHint'));
        appendRecipeControl(advanced,namespaces,window.t('tpl.xmlNamespaces'));
    } else if (recipeIsTabular(type)) {
        const columns = editorState.structure?.columns || (editorState.structure?.headers || []).map((label,index)=>({index,letter:recipeColumnLetter(index),label}));
        const basic = createRecipeFieldGroup(container,'required','requiredFields','csvColumnsHint');
        const column = (parent,field,key,optional = false) => {
            const row=document.createElement('div');row.className='mapping-field sn-settings-field sn-format-column-field';row.dataset.targetInput='recipe-'+field;
            const label=document.createElement('label');label.htmlFor='recipe-'+field;label.textContent=window.t(key);
            if(!optional){const badge=document.createElement('span');badge.className='sn-format-required';badge.textContent=recipeEditorText('required');label.append(badge);}
            const wrapper=document.createElement('div');wrapper.className='mapping-input-wrapper';
            const control=document.createElement(columns.length?'select':'input');control.className='form-input';control.id='recipe-'+field;control.required=!optional;
            if(columns.length)control.append(new Option(window.t('common.choose'),''),...columns.map(item=>new Option(recipeColumnLabel(item),String(item.index))));
            else{control.type='number';control.min='0';control.step='1';}
            const value=editorState.loadedConfig?.[field];if(value!=null)control.value=String(value);
            control.onchange=()=>{updateRecipeColumnExamples(control);updatePreview();};control.oninput=scheduleMappingPreview;
            control.onfocus=()=>activateRecipeMappingField(row,control);
            const pick=document.createElement('button');pick.type='button';pick.className='btn-pick';pick.innerHTML=recipePickIcon();pick.setAttribute('aria-label',recipeEditorText('pickNamedField',{field:window.t(key)}));
            pick.hidden=editorState.originalContent===null;pick.onclick=()=>activateRecipeMappingField(row,control,true);
            wrapper.append(control,pick);const examples=document.createElement('div');examples.className='sn-format-column-examples';row.append(label,wrapper,examples);parent.append(row);updateRecipeColumnExamples(control);
        };
        column(basic,'id_column','tpl.csvIdSource');column(basic,'text_column','tpl.csvTextSource');
        const optional = createRecipeFieldGroup(container,'optional','optionalFields','optionalHint');
        column(optional,'speaker_column','tpl.csvSpeakerSource',true);column(optional,'gender_column','tpl.csvGenderSource',true);
        const writing = createRecipeFieldGroup(container,'writing','writeFields','writeHint',true);
        const target = document.createElement('input');target.id = 'recipe-target_column';target.type = 'number';target.min = '0';target.step = '1';target.className = 'form-input';
        target.value = editorState.loadedConfig?.target_column ?? '';target.oninput = scheduleMappingPreview;
        appendRecipeControl(writing,target,window.t('tpl.csvTargetColumn'),window.t('tpl.csvTargetHelp'));
        const advanced = createRecipeFieldGroup(container,'advanced','advanced','advancedHint',true);
        const mode = document.createElement('select');mode.id = 'recipe-id_mode';mode.className = 'form-input';
        mode.add(new Option(window.t('tpl.csvIdColumn'),'column'));mode.add(new Option(type === 'csv' ? window.t('tpl.csvIdRow') : recipeEditorText('tabularRowIds'),'row'));
        mode.value = editorState.loadedConfig?.id_mode || 'column';mode.onchange = ()=>{updateRecipeIdMode();updatePreview();};
        appendRecipeControl(advanced,mode,window.t('tpl.csvIdMode'),window.t('tpl.csvIdHelp'));
        updateRecipeIdMode();
    } else if (type === 'sc' || type === 'unity') {
        const info = document.createElement('div');info.className = 'sn-settings-notice';info.textContent = window.t('tpl.autoDetected').replace('{type}',type.toUpperCase());container.append(info);
        const help = document.createElement('p');help.className = 'sn-format-group-help';help.textContent = recipeEditorText('automaticHint');container.append(help);
    } else {
        const input = document.createElement('textarea');input.id = 'recipe-plugin-config';input.className = 'form-textarea';input.rows = 12;
        input.value = JSON.stringify(editorState.loadedConfig || {},null,2);
        input.oninput = scheduleMappingPreview;input.onchange = updatePreview;
        appendRecipeControl(container,input,window.I18N.t('tpl.pluginConfig',{type}));
        if (tree) tree.textContent = editorState.originalContent || window.t('tpl.previewUnavailable');
    }
    // Other themes may still provide their preview slots within the form.
    if (!document.getElementById('recipe-preview-pane')) createTargetPreview(container);
    const advanced = document.getElementById('recipe-group-advanced');if(advanced && previousView.advanced)advanced.open = true;
    const writing = document.getElementById('recipe-group-writing');
    if (writing) writing.open = previousView.writing ?? !!(editorState.loadedConfig?.mapping?.targets?.length
        || (type === 'xml' && editorState.loadedConfig?.target_path)
        || (recipeIsTabular(type) && editorState.loadedConfig?.target_column != null));
    form.scrollTop = previousView.scrollTop;
    selectRecipePane('fields');updateRecipePickingStatus();updateRecipeWorkspace();updatePreview();
    if (editorState.originalContent === null) setRecipePreviewStatus('waiting',window.t('tpl.previewUnavailable'));
}

function jsonRecipeJsonControl(parent,id,value,label,help,onchange=updatePreview) {
    const control=document.createElement('textarea');control.id=id;control.className='form-input';control.rows=2;
    control.value=JSON.stringify(value);control.spellcheck=false;
    control.oninput=scheduleMappingPreview;control.onchange=onchange;
    appendRecipeControl(parent,control,recipeEditorText(label),recipeEditorText(help));
    return control;
}
function updateJsonIdMode() {
    const field=document.getElementById('recipe-id_field'),mapped=document.getElementById('recipe-json-id-mode')?.value==='field';
    if(!field)return;field.hidden=!mapped;field.disabled=!mapped;
    field.closest('.mapping-field').querySelector('.btn-pick').hidden=!mapped || !editorState.structure?.samples?.length;
}
function suggestJsonSource(sample) {
    if(typeof sample==='string')return '';
    if(!sample || typeof sample!=='object' || Array.isArray(sample))return '';
    const preferred=/^(text|dialogue|dialog|source|message|line|original|content|msg)(?:[._/\-]|$)/i,
        metadata=/^(id|uid|key|name|speaker|character|gender|sex|type|kind|status|language|locale|revision)$/i,
        pending=[{value:sample,path:'',depth:0,preferred:false}];
    let first=null,visited=0;
    while(pending.length && visited++<1000) {
        const {value,path,depth,preferred:parentPreferred}=pending.shift();if(!value || typeof value!=='object'||depth>16)continue;
        for(const [key,item]of Object.entries(value).slice(0,100)) {
            const pointer=path+'/'+jsonPointerPart(key);
            if(typeof item==='string'){if(!metadata.test(key))first ??=pointer;if(parentPreferred||preferred.test(key))return pointer;}
            else if(item!==null&&typeof item==='object')pending.push({value:item,path:pointer,depth:depth+1,preferred:parentPreferred||preferred.test(key)});
        }
    }
    return first ?? '';
}

function createMappingField(container, fieldId, label, required, placeholder = '') {
    const div = document.createElement('div');div.className = 'mapping-field sn-settings-field';div.dataset.targetInput = `recipe-${fieldId}`;
    const fieldLabel = document.createElement('label');fieldLabel.htmlFor = `recipe-${fieldId}`;fieldLabel.textContent = label;
    if (required) {const badge = document.createElement('span');badge.className = 'sn-format-required';badge.textContent = recipeEditorText('required');fieldLabel.append(badge);}
    const wrapper = document.createElement('div');wrapper.className = 'mapping-input-wrapper';
    const input = document.createElement('input');input.type = 'text';input.id = `recipe-${fieldId}`;input.className = 'form-input';input.placeholder = placeholder;input.required = required;
    input.addEventListener('input',recipeUsesMappingPreview() ? scheduleMappingPreview : updatePreview);
    const pick = document.createElement('button');pick.type = 'button';pick.className = 'btn-pick';pick.innerHTML = recipePickIcon();
    pick.setAttribute('aria-label',recipeEditorText('pickNamedField',{field:label}));pick.title = recipeEditorText('pickNamedField',{field:label});
    pick.hidden = !editorState.structure?.samples?.length;
    pick.onclick = event => {event.stopPropagation();activateRecipeMappingField(div,input,true);};
    div.onclick = event => {if (event.target !== input) activateRecipeMappingField(div,input);};
    input.onfocus = () => activateRecipeMappingField(div,input);
    wrapper.append(input,pick);div.append(fieldLabel,wrapper);container.append(div);
}
function recipePickIcon() {
    return '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/></svg>';
}

function createFallbackTextFields(container) {
    const section = document.createElement('div');
    section.className = 'fallback-mapping-section';

    const title = document.createElement('label');
    title.className = 'fallback-mapping-title';
    title.textContent = window.t('tpl.fallbackTextFields');

    const help = document.createElement('div');
    help.className = 'fallback-mapping-help';
    help.textContent = recipeEditorText('jsonFallbackHint');

    const rows = document.createElement('div');
    rows.id = 'recipe-fallback_text_fields';
    rows.className = 'fallback-mapping-rows';

    const add = document.createElement('button');
    add.type = 'button';
    add.className = 'btn btn-secondary btn-sm fallback-add-btn';
    add.textContent = window.t('tpl.addFallbackText');
    add.onclick = (event) => {
        event.stopPropagation();
        addFallbackTextField();
    };

    section.append(title, help, rows, add);
    container.appendChild(section);
}

function activateFallbackTextField(row, input) {
    activateRecipeMappingField(row,input);
}

function addFallbackTextField(value = '') {
    const rows = document.getElementById('recipe-fallback_text_fields');
    if (!rows) return;

    const row = document.createElement('div');
    row.className = 'fallback-mapping-row';
    const input = document.createElement('input');
    input.type = 'text';
    input.readOnly = false;
    input.className = 'form-input';
    input.dataset.fallbackTextField = '1';
    input.id = `recipe-fallback_text_field-${editorState.fallbackFieldCounter++}`;
    input.placeholder = '/fallback';
    input.value = jsonRecipePointerText(value || '');
    input.oninput = scheduleMappingPreview;
    input.setAttribute('aria-label',window.t('tpl.fallbackTextFields'));
    input.onfocus = () => activateRecipeMappingField(row,input);

    const pick = document.createElement('button');
    pick.type = 'button';
    pick.className = 'btn-pick';
    pick.innerHTML = recipePickIcon();
    pick.setAttribute('aria-label', window.t('v3.settingsDesign.pickSourceField'));
    pick.hidden = !editorState.structure?.samples?.length;

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'btn-mini-del fallback-remove-btn';
    remove.textContent = '×';
    remove.title = window.t('tpl.removeFallbackText');
    remove.setAttribute('aria-label',remove.title);
    remove.onclick = (event) => {
        event.stopPropagation();
        if (editorState.activeMappingField === input.id) editorState.activeMappingField = null;
        row.remove();
        updatePreview();
    };

    row.onclick = () => activateFallbackTextField(row, input);
    pick.onclick = (event) => {
        event.stopPropagation();
        activateRecipeMappingField(row, input, true);
    };
    row.append(input, pick, remove);
    rows.appendChild(row);
    if (!value) activateFallbackTextField(row, input);
    updatePreview();
}

function getFallbackTextFields() {
    const primary = document.getElementById('recipe-text_field')?.value || '';
    return Array.from(document.querySelectorAll('#recipe-fallback_text_fields input[data-fallback-text-field]'))
        .map(input => input.value)
        .filter((value, index, values) => value && value !== primary && values.indexOf(value) === index);
}

function setFallbackTextFields(values) {
    const rows = document.getElementById('recipe-fallback_text_fields');
    if (!rows) return;
    rows.innerHTML = '';
    (Array.isArray(values) ? values : []).forEach(value => addFallbackTextField(value));
    editorState.activeMappingField = null;
    document.querySelectorAll('.fallback-mapping-row').forEach(row => row.classList.remove('active'));
    updatePreview();
}

function createTargetTextFields(container) {
    const mode=document.createElement('select');mode.id='recipe-json-target-mode';mode.className='form-input';
    mode.add(new Option(recipeEditorText('jsonTargetSeparate'),'separate'));
    mode.add(new Option(recipeEditorText('jsonTargetOverwrite'),'overwrite'));
    editorState.jsonTargetModePreference=editorState.loadedConfig?.mapping?.target_mode ?? null;
    mode.onchange=()=>{editorState.jsonTargetModePreference=mode.value;updatePreview();};
    appendRecipeControl(container,mode,recipeEditorText('jsonTargetMode'),recipeEditorText('jsonTargetModeHint'));
    const section = document.createElement('div');
    section.className = 'fallback-mapping-section';

    const title = document.createElement('label');
    title.className = 'fallback-mapping-title';
    title.textContent = window.t('tpl.targetTextFields');

    const help = document.createElement('div');
    help.className = 'fallback-mapping-help';
    help.textContent = recipeEditorText('jsonTargetsHint');

    const rows = document.createElement('div');
    rows.id = 'recipe-target_text_fields';
    rows.className = 'fallback-mapping-rows';

    const add = document.createElement('button');
    add.type = 'button';
    add.className = 'btn btn-secondary btn-sm fallback-add-btn';
    add.textContent = window.t('tpl.addTargetText');
    add.onclick = (event) => {
        event.stopPropagation();
        addTargetTextField();
    };

    section.append(title, help, rows, add);
    container.appendChild(section);
    updateJsonTargetMode();
}

function updateJsonTargetMode() {
    const mode=document.getElementById('recipe-json-target-mode');if(!mode)return;
    const hasTargets=!!document.querySelector('#recipe-target_text_fields input[data-target-text-field]');
    mode.disabled=!hasTargets;mode.value=hasTargets?(editorState.jsonTargetModePreference || 'separate'):'overwrite';
}

function addTargetTextField(value = '') {
    const rows = document.getElementById('recipe-target_text_fields');
    if (!rows) return;

    const row = document.createElement('div');
    row.className = 'fallback-mapping-row';
    const input = document.createElement('input');
    input.type = 'text';
    input.readOnly = false;
    input.className = 'form-input';
    input.dataset.targetTextField = '1';
    input.id = `recipe-target_text_field-${editorState.targetFieldCounter++}`;
    input.placeholder = recipeEditorText('jsonTargetPlaceholder');
    input.value = jsonRecipePointerText(value || '');
    input.oninput = scheduleMappingPreview;
    input.setAttribute('aria-label',window.t('tpl.targetTextFields'));
    input.onfocus = () => activateRecipeMappingField(row,input);

    const pick = document.createElement('button');
    pick.type = 'button';
    pick.className = 'btn-pick';
    pick.innerHTML = recipePickIcon();
    pick.setAttribute('aria-label', window.t('v3.settingsDesign.pickSourceField'));
    pick.hidden = !editorState.structure?.samples?.length;

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'btn-mini-del fallback-remove-btn';
    remove.textContent = '×';
    remove.title = window.t('tpl.removeTargetText');
    remove.setAttribute('aria-label',remove.title);
    remove.onclick = (event) => {
        event.stopPropagation();
        if (editorState.activeMappingField === input.id) editorState.activeMappingField = null;
        row.remove();
        updateJsonTargetMode();
        updatePreview();
    };

    row.onclick = () => activateFallbackTextField(row, input);
    pick.onclick = (event) => {
        event.stopPropagation();
        activateRecipeMappingField(row, input, true);
    };
    row.append(input, pick, remove);
    rows.appendChild(row);
    updateJsonTargetMode();
    if (!value) activateFallbackTextField(row, input);
    updatePreview();
}

function getTargetTextFields() {
    return Array.from(document.querySelectorAll('#recipe-target_text_fields input[data-target-text-field]'))
        .map(input => jsonRecipePointerValue(input.value))
        .filter((value, index, values) => values.indexOf(value) === index);
}

function setTargetTextFields(values) {
    const rows = document.getElementById('recipe-target_text_fields');
    if (!rows) return;
    rows.innerHTML = '';
    (Array.isArray(values) ? values : []).forEach(value => addTargetTextField(value));
    updateJsonTargetMode();
    editorState.activeMappingField = null;
    document.querySelectorAll('.fallback-mapping-row').forEach(row => row.classList.remove('active'));
    updatePreview();
}

function renderTreeForSample(index) {
    const treeContainer = document.getElementById('file-structure-tree');
    if(!treeContainer) return;
    if (recipeIsTabular()) {if(editorState.mappingPreview?.units)showMappingPreview(editorState.mappingPreview.units);return;}
    treeContainer.innerHTML = '';
    
    if (!editorState.structure?.samples?.length) {document.getElementById('sample-navigation')?.setAttribute('hidden','');return;}
    document.getElementById('sample-navigation')?.removeAttribute('hidden');
    
    if (['json', 'csv'].includes(editorState.fileType)) {
        treeContainer.appendChild(createJsonNode(editorState.structure.samples[index], ''));
    } else if (editorState.fileType === 'xml') {
        treeContainer.appendChild(createXmlNode(editorState.structure.samples[index], ''));
    } else if (editorState.fileType === 'sc' || editorState.fileType === 'unity') {
        treeContainer.appendChild(createJsonNode(editorState.structure.samples[index], ''));
    } else if (document.getElementById('recipe-plugin-config')) {
        treeContainer.textContent = editorState.originalContent || window.t('tpl.previewUnavailable');
    }
    
    let navHtml = document.getElementById('sample-navigation');
    if(!navHtml) {
        navHtml = document.createElement('div');
        navHtml.id = 'sample-navigation';
        navHtml.className = 'sn-settings-sample-navigation';
        navHtml.innerHTML = `
            <button type="button" class="btn-mini" onclick="changeSampleIndex(-1)">${escapeHtml(window.t('tpl.prevSample'))}</button>
            <span id="sample-index-display">${escapeHtml(window.I18N.t('tpl.samplePosition',{index:index+1,total:editorState.maxSamples}))}</span>
            <button type="button" class="btn-mini" onclick="changeSampleIndex(1)">${escapeHtml(window.t('tpl.nextSample'))}</button>
        `;
        treeContainer.parentElement.appendChild(navHtml);
    } else if (navHtml) {
        const disp = document.getElementById('sample-index-display');
        if(disp) disp.textContent = window.I18N.t('tpl.samplePosition',{index:index+1,total:editorState.maxSamples});
    }
    navHtml.querySelectorAll('button').forEach(button => button.disabled = editorState.maxSamples <= 1);
    
    updatePreview(); 
}

// Samples are file contents, never HTML, regardless of the source format.
function fillRecipeTreeNode(node, icon, key, value) {
    for (const [className, text] of [['node-icon', icon], ['node-key', key], ['node-val', value]]) {
        const span = document.createElement('span');
        span.className = className;
        span.textContent = text;
        node.append(span);
    }
}

function makeRecipeTreePickable(node, path, value) {
    node.tabIndex = 0;node.setAttribute('role','button');
    node.setAttribute('aria-label',recipeEditorText('pickValue',{path,value:String(value ?? '')}));
    node.title = String(value ?? '');
    node.onclick = event => {event.stopPropagation();handleNodeClick(path,value,node);};
    node.onkeydown = event => {
        if (event.key === 'Enter' || event.key === ' ') {event.preventDefault();node.click();}
    };
}

function createJsonNode(data, currentPath, budget={remaining:1000}, depth=0) {
    const wrapper = document.createElement('div');
    if (--budget.remaining<0 || depth>32) return wrapper;
    if (typeof data === 'object' && data !== null) {
        for (const key of Object.keys(data)) {
            if(budget.remaining<=0)break;
            const val = data[key];
            const fullPath = `${currentPath}/${jsonPointerPart(key)}`;
            const node = document.createElement('div'); node.className = 'tree-node';
            const isLeaf = (typeof val !== 'object' || val === null);
            fillRecipeTreeNode(node, isLeaf ? '📄' : '📁', key, isLeaf ? ` : ${val}` : '');
            if (isLeaf)makeRecipeTreePickable(node,fullPath,val);
            wrapper.appendChild(node);
            if (!isLeaf) {
                const children = document.createElement('div'); children.style.paddingLeft = '15px';
                children.appendChild(createJsonNode(val, fullPath,budget,depth+1)); wrapper.appendChild(children);
            }
            budget.remaining--;
        }
    } else {
        const node=document.createElement('div');node.className='tree-node';
        fillRecipeTreeNode(node,'📄',recipeEditorText('jsonRecordValue'),String(data));
        makeRecipeTreePickable(node,currentPath,data);wrapper.append(node);
    }
    return wrapper;
}

function createXmlNode(xmlNode, parentPath) {
    const wrapper = document.createElement('div');
    if (!xmlNode) return wrapper;
    let namespaces = editorState.loadedConfig?.namespace_map || (editorState.detectedNamespace ? {x:editorState.detectedNamespace} : {});
    try {namespaces = JSON.parse(document.getElementById('recipe-namespace_map')?.value || JSON.stringify(namespaces));} catch (_) {}
    const qualified = (node, attribute = false) => {
        if (!node.namespaceURI) return node.localName;
        const prefix = Object.keys(namespaces).find(prefix => (!attribute || prefix) && namespaces[prefix] === node.namespaceURI);
        return prefix === undefined ? null : prefix ? `${prefix}:${node.localName}` : node.localName;
    };
    for (const attr of Array.from(xmlNode.attributes || [])) {
        if (attr.name === 'xmlns' || attr.prefix === 'xmlns') continue;
        const name = attr.namespaceURI ? `{${attr.namespaceURI}}${attr.localName}` : attr.localName;
        const node = document.createElement('div');node.className='tree-node';
        fillRecipeTreeNode(node, '🏷️', `@${attr.name}`, `="${attr.value}"`);
        node.querySelector('.node-key').classList.add('node-attr');
        // The adapter supports attributes on the selected unit, not child/@attr.
        if (!parentPath && name) makeRecipeTreePickable(node,'@'+name,attr.value);
        wrapper.appendChild(node);
    }
    for (const child of xmlNode.children) {
        const name = qualified(child);
        const siblings = Array.from(xmlNode.children).filter(node => node.localName === child.localName && node.namespaceURI === child.namespaceURI);
        const segment = name && siblings.length > 1 ? `${name}[${siblings.indexOf(child) + 1}]` : name;
        const path = segment ? (parentPath ? `${parentPath}/${segment}` : segment) : null;
        const node = document.createElement('div');node.className='tree-node';
        const hasChildren = child.children.length > 0;
        fillRecipeTreeNode(node, hasChildren ? '📦' : '📄', `<${name || child.tagName}>`, child.textContent.substring(0,30));
        if (path) makeRecipeTreePickable(node,path,child.textContent);
        wrapper.appendChild(node);
        if (hasChildren && path) {
            const children = document.createElement('div');children.style.paddingLeft='15px';
            children.appendChild(createXmlNode(child,path));wrapper.appendChild(children);
        }
    }
    return wrapper;
}

function handleNodeClick(path, value, domNode) {
    if (!editorState.activeMappingField) {setAlert(window.t('tpl.activateField'),'info');return;}
    const input = document.getElementById(editorState.activeMappingField);
    if(input) {
        input.value = editorState.fileType==='json'
            ? input.dataset.targetTextField ? jsonRecipePointerText(path)
                : path==='' && ['recipe-speaker_field','recipe-gender_field'].includes(input.id)
                    ? JSON.stringify({pointer:''}) : jsonRecipeRefText({pointer:path})
            : path;
        document.querySelectorAll('.tree-node').forEach(n => n.classList.remove('selected'));
        domNode.classList.add('selected');
        input.classList.add('sn-format-picked');
        setTimeout(() => input.classList.remove('sn-format-picked'),500);
        if (matchMedia('(max-width: 760px)').matches) {selectRecipePane('fields');input.focus();}
        updatePreview();
    }
}

function changeSampleIndex(dir) {
    if (!editorState.maxSamples) return;
    let newIdx = editorState.sampleIndex + dir;
    if (newIdx < 0) newIdx = editorState.maxSamples - 1;
    if (newIdx >= editorState.maxSamples) newIdx = 0;
    editorState.sampleIndex = newIdx;
    renderTreeForSample(newIdx);
}

function resetPreviewValues(status = 'waiting') {
    document.getElementById('recipe-preview-rows')?.replaceChildren();
    ['preview-dialog-id', 'preview-dialog', 'preview-speaker', 'preview-gender', 'preview-target', 'preview-target-field'].forEach(id => {
        const el = document.getElementById(id);
        if(el) {el.textContent = '---';delete el.dataset.targetState;}
    });
    setRecipePreviewStatus(status);
}

function updatePreview() {
    if (recipeUsesMappingPreview() || document.getElementById('recipe-plugin-config')) {void updateMappingPreview();return;}
    let idVal = '---', textVal = '---', targetVal = '---', speakerVal = '---';
    
    if (!editorState.structure || !editorState.structure.samples) return;
    const sample = editorState.structure.samples[editorState.sampleIndex];
    if (!sample) return;

    try {
        if (editorState.fileType === 'sc' || editorState.fileType === 'unity') {
            idVal = sample["ID"];
            textVal = sample["Tekst"];
            speakerVal = sample["Mówca"];
        }
    } catch(e) {}

    const eid = document.getElementById('preview-dialog-id'); if(eid) eid.textContent = idVal ?? '---';
    const etxt = document.getElementById('preview-dialog'); if(etxt) etxt.textContent = textVal || '---';
    const espk = document.getElementById('preview-speaker'); if(espk) espk.textContent = speakerVal || '---';
    const etrg = document.getElementById('preview-target'); if(etrg) etrg.textContent = targetVal || window.t('tpl.overwriting');
    renderRecipePreviewRows(editorState.structure.samples.map(sample => ({key:sample.ID,source:sample.Tekst,speaker:sample['Mówca']})));
    setRecipePreviewStatus('ready',recipeEditorText('previewPosition',{index:editorState.sampleIndex+1,total:editorState.maxSamples}));
}

async function validateRecipeMapping(showSuccess = true) {
    if (editorState.saving || editorState.pendingCommand) return false;
    if (editorState.fileType === 'json' && !updateJsonContainer()) return false;
    if (recipeIsTabular() && !(await updateRecipeTabularOptions())) return false;
    const reqMap = {
        csv: ['recipe-id_column', 'recipe-text_column'],
        xlsx: ['recipe-id_column', 'recipe-text_column'],xls: ['recipe-id_column', 'recipe-text_column'],ods: ['recipe-id_column', 'recipe-text_column'],
        xml: ['recipe-id_source', 'recipe-source_path', 'recipe-base_unit_xpath'],
        json: [],
        sc: [], unity: []
    };
    let valid = true;
    if (reqMap[editorState.fileType]) {
        reqMap[editorState.fileType].forEach(id => {
            const el = document.getElementById(id);
            const missing = !el || (!el.value && !(id === 'recipe-id_column' && document.getElementById('recipe-id_mode')?.value === 'row'));
            el?.classList.toggle('sn-settings-invalid',missing);
            el?.setAttribute('aria-invalid',String(missing));
            if (missing) valid = false;
        });
    }
    if (!valid) {
        setAlert(window.t('tpl.fillRequired'),'error');
        const invalid = document.querySelector('#template-recipe-form .sn-settings-invalid');
        if (invalid) {const details=invalid.closest('details');if(details)details.open=true;selectRecipePane('fields');invalid.focus();}
        return false;
    }
    if (recipeUsesMappingPreview() && !(await updateMappingPreview(true))) return false;
    if (document.getElementById('recipe-plugin-config') && !(await updateMappingPreview(true))) return false;
    if (showSuccess) setAlert(recipeEditorText('validMapping'),'success');
    return true;
}

async function goToStep3() {
    if (!(await validateRecipeMapping(false))) return;
    if (generateRecipeJson() !== false) switchStep(3);
}

function generateRecipeJson() {
    const name = document.getElementById('recipe-name').value.trim();
    const desc = document.getElementById('recipe-description').value;
    const ext = document.getElementById('recipe-extension').value;
    if(!name) return;

    const original = editorState.loadedConfig || {};
    const encoding = editorState.sourceEncoding || original.encoding || "utf-8";
    let config = { ...original };
    if (editorState.fileType === 'json') {
        try {config = readJsonConfig();} catch (error) {setAlert(error.message,'error');return false;}
    } else if (editorState.fileType === 'xml') {
        try {config = readXmlConfig();} catch (error) {setAlert(error.message,'error');return false;}
    } else if (recipeIsTabular()) {
        try {config = readTabularConfig();} catch (error) {setAlert(error.message,'error');return false;}
    } else if (editorState.fileType === 'sc' || editorState.fileType === 'unity') {
        config = { ...original, encoding };
    }

    const pluginConfig = document.getElementById('recipe-plugin-config');
    if (pluginConfig) {
        try {
            config = readPluginRecipeConfig();
        } catch (error) {
            setAlert(window.t('common.errorPrefix') + error.message,'error');
            return false;
        }
    }
    const {sample_content, ...originalRecipe} = editorState.loadedRecipe || {};
    const recipe = { ...originalRecipe, schema_version:2, name, description: desc, file_extension: ext, template_type: editorState.fileType, config };
    const jsonStr = JSON.stringify(recipe, null, 2);
    document.getElementById('generated-recipe-json').value = jsonStr;
    
    const blob = new Blob([jsonStr], {type: "application/json"});
    const url = URL.createObjectURL(blob);
    const dlBtn = document.getElementById('download-recipe-btn');
    if(dlBtn) {
        dlBtn.href = url;
        dlBtn.download = `${name.replace(/\s+/g, '_')}.json`;
    }
}

function setRecipeSaving(state, saving) {
    if (state !== editorState) return;
    if (saving) {
        state.saveControls ||= Array.from(document.querySelectorAll('#template-editor-modal .editor-step input, #template-editor-modal .editor-step select, #template-editor-modal .editor-step textarea, #template-editor-modal .editor-step button, #template-editor-modal .wizard-progress button, #editor-footer button, #recipe-sample-bar button'), el => [el, el.disabled]);
        state.saveControls.forEach(([el]) => {el.disabled = true;});
    } else {
        (state.saveControls || []).forEach(([el, disabled]) => {el.disabled = disabled;});
        state.saveControls = null;
    }
    state.saving = saving;
}

async function saveAndCloseEditor() {
    if (editorState.saving) return;
    const name = document.getElementById('recipe-name').value.trim();
    if (!name) {setAlert(window.t('tpl.enterName'),'error');const input=document.getElementById('recipe-name');input.setAttribute('aria-invalid','true');input.focus();return;}
    if (generateRecipeJson() === false) return;
    const jsonStr = document.getElementById('generated-recipe-json').value;
    const state = editorState;
    const version = recipeReadVersion;
    const modal = document.getElementById('template-editor-modal');
    const saveButton = modal.querySelector('[onclick="saveAndCloseEditor()"]');
    const heldFocus = document.activeElement === saveButton;
    if (heldFocus) modal.focus();
    setRecipeSaving(state, true);
    setAlert(window.t('wizard.saving'));
    try {
        const recipeData = JSON.parse(jsonStr);
        if (state.originalContent !== null) recipeData.sample_content = state.originalContent;
        // Renaming creates a copy. A retry keeps the exact original command.
        state.pendingCommand ||= {operation_id:scriptNekoApi.operationId(),
            revision:state.loadedRecipe?.name === recipeData.name ? state.loadedRevision : null,
            recipe:recipeData};
        const result = await scriptNekoApi.request('/api/v1/recipes', {json:state.pendingCommand});
        if (result.success !== true || result.name !== state.pendingCommand.recipe.name || result.deleted !== false ||
                !/^[a-f0-9]{64}$/.test(result.revision || '')) {
            throw Object.assign(new Error(window.t('tpl.invalidReceipt')), {uncertain:true});
        }
        state.pendingCommand = null;
        // Closing the form does not cancel a write already accepted by the server.
        // Its completion must never act on a later opening or source selection.
        if (state !== editorState || !recipeReadCurrent(version)) return;
        if (result.success) {
            closeTemplateEditor();
            if (document.getElementById('new-project-wizard')?.classList.contains('active')) {
                void refreshWizardTemplates(recipeData.name, window.t('tpl.savedOk'));
            } else if (typeof loadTemplateData === 'function') {
                void loadTemplateData();
                formatListFeedback(window.t('tpl.savedOk'), 'success');
            }
        } else setAlert(window.t('common.saveErrorPrefix') + (result.error || window.t('tpl.invalidResponse')), 'error');
    } catch (error) {
        if (!error.uncertain) state.pendingCommand = null;
        if (state === editorState && recipeReadCurrent(version)) setAlert(window.t('common.errorPrefix') + error.message, 'error');
    } finally {
        if (state === editorState && state.pendingCommand) {
            // Until acknowledgment, only exact retry or closing is safe.
            state.saving = false;
            document.querySelector('[onclick="saveAndCloseEditor()"]').disabled = false;
        } else setRecipeSaving(state, false);
        if (heldFocus && state === editorState && recipeReadCurrent(version)
            && document.activeElement === modal && !saveButton.disabled && saveButton.getClientRects().length) saveButton.focus();
    }
}

window.editTemplate = async function(name) {
    openTemplateEditor();
    const version = recipeReadVersion;
    const state = editorState;
    document.getElementById('editor-step-1').style.display = 'none';
    setAlert(window.t('common.loading'));
    try {
        const data = await scriptNekoApi.request(`/api/v1/recipes/item?name=${encodeURIComponent(name)}`);
        if (!recipeReadCurrent(version)) return;
        if (!data.success) {setAlert(data.error, 'error');return;}
        const t = data.template;
        editorState.loadedRecipe = t;
        editorState.loadedRevision = data.revision;
        editorState.loadedConfig = { ...(t.config || {}) };
        const builtIn = ['json', 'xml', 'csv', 'sc', 'unity',...recipeWorkbookTypes].includes(t.template_type);
        if (t.sample_content && builtIn) {
            const dummyFilename = "sample" + t.file_extension;
            if (await loadEditorWithContent(dummyFilename, t.sample_content, t.template_type) === false) return;
            if (state !== editorState) return;
        } else {
            editorState.fileType = t.template_type;
            editorState.originalContent = t.sample_content ?? null;
            initializeMappingUI(); 
            setAlert(window.t('tpl.editingNoPreview').replace('{name}', t.name), 'warning');
        }

        document.getElementById('recipe-name').value = t.name;
        document.getElementById('recipe-description').value = t.description || '';
        document.getElementById('recipe-extension').value = t.file_extension;
        document.getElementById('generated-recipe-json').value = JSON.stringify(t, null, 2);
        
        const cfg = t.config;
        const setVal = (id, val) => {
            const el = document.getElementById('recipe-' + id);
            if (el && val !== undefined && val !== null) el.value = val;
        };

        if (t.template_type === 'json') {
            // initializeMappingUI restored the canonical mapping, including
            // scoped references and primitive destinations, without coercion.
            document.getElementById('recipe-group-writing')?.toggleAttribute('open',!!cfg.mapping?.targets?.length);
        } 
        else if (t.template_type === 'xml') {
            setVal('base_unit_xpath', cfg.base_unit_xpath);
            setVal('id_source', cfg.id_source);
            setVal('source_path', cfg.source_path);
            setVal('gender_path', cfg.gender_path);
            setVal('speaker_path', cfg.speaker_path);
            if (cfg.namespace_map && cfg.namespace_map.x) {
                editorState.detectedNamespace = cfg.namespace_map.x;
                console.log("🧠 Edycja: Przywrócono Namespace:", cfg.namespace_map.x);
            }
        }
        else if (recipeIsTabular(t.template_type)) {
            setVal('delimiter', cfg.delimiter);
            setTabularFieldValue('id_column', cfg.id_column ?? 0);
            setTabularFieldValue('text_column', cfg.text_column ?? 0);
            setTabularFieldValue('gender_column', cfg.gender_column);
            setTabularFieldValue('speaker_column', cfg.speaker_column);
            setTabularFieldValue('target_column', cfg.target_column);
            setTabularFieldValue('id_mode', cfg.id_mode || 'column');
            updateRecipeIdMode();
        }
        updatePreview();
        switchStep(2);
    } catch (e) {if (state === editorState && document.getElementById('template-editor-modal').classList.contains('active')) setAlert(window.t('tpl.loadTemplateErrorPrefix') + e.message, 'error');}
};
