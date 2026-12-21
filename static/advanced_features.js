// ==========================================
// MODUŁ 1: DRZEWO PLIKÓW (TREE VIEW)
// ==========================================

/**
 * Renderuje strukturę plików jako drzewo folderów.
 * @param {string} folderName - Nazwa folderu projektu (np. "kuro")
 * @param {object} filesMap - Mapa plików z backendu (klucze to ścieżki, wartości to statusy)
 * @param {string|HTMLElement} containerOrId - ID kontenera LUB sam element DOM (to naprawia błąd renderowania)
 */
function renderProjectAsTree(folderName, filesMap, containerOrId, isUnassigned = false) {
    const container = typeof containerOrId === 'string' ? document.getElementById(containerOrId) : containerOrId;
    if (!container) return;
    container.replaceChildren();
    container.className = 'file-tree-container';

    // Maps keep filenames such as __proto__, constructor and __file__ as data.
    const tree = new Map();
    for (const [path, info] of Object.entries(filesMap)) {
        const parts = path.split('/');
        let parent = tree;
        parts.forEach((part, index) => {
            if (index === parts.length - 1) {
                parent.set(part, {key:isUnassigned ? path : `${folderName}/${path}`, name:part, info});
            } else {
                if (!parent.has(part)) parent.set(part, new Map());
                parent = parent.get(part);
            }
        });
    }
    const list = document.createElement('ul');
    list.className = 'tree-root';
    buildTreeDom(tree, list);
    container.append(list);
}

function buildTreeDom(node, parentElement) {
    const entries = [...node.entries()].sort(([a, left], [b, right]) =>
        Number(!(left instanceof Map)) - Number(!(right instanceof Map)) || a.localeCompare(b));
    for (const [name, item] of entries) {
        const li = document.createElement('li');
        if (item instanceof Map) {
            li.className = 'tree-folder';
            const details = document.createElement('details'); details.open = true;
            const summary = document.createElement('summary');
            const icon = document.createElement('span'); icon.className = 'folder-icon'; icon.textContent = '📁';
            summary.append(icon, document.createTextNode(' ' + name));
            const children = document.createElement('ul');
            buildTreeDom(item, children);
            details.append(summary, children); li.append(details);
        } else {
            li.className = 'tree-file-item';
            li.innerHTML = `<div class="tree-file-row"><span class="tf-icon"></span><span class="tf-name"></span><span class="tf-progress"></span>
                <div class="tf-actions"><button type="button" class="btn-mini-tree btn-mini-run" data-action="run"></button>
                <button type="button" class="btn-mini-tree" data-action="logs">📋</button>
                <button type="button" class="btn-mini-tree" data-action="review">📝</button></div></div>`;
            const row = li.querySelector('.tree-file-row');
            row.dataset.key = item.key;
            row.querySelector('.tf-name').textContent = item.name;
            row.onclick = () => openFileOptions(item.key);
            const reviewDestination = renderedJobDestinations.get(item.key);
            for (const [action, label, run] of [
                ['logs', 'review.logsTitle', () => openLogsModal(item.key)],
                ['review', 'review.editTitle', () => openReviewEditor(item.key,reviewDestination)],
            ]) {
                const button = row.querySelector(`[data-action="${action}"]`);
                button.title = t(label);
                button.onclick = event => { event.stopPropagation(); run(); };
            }
            // Initial render and live updates must use the SAME run-button binding.
            updateTreeRowContent(row, item.key, item.info);
        }
        parentElement.append(li);
    }
}

// Prosta funkcja logująca kliknięcie w wiersz pliku (można tu dodać zaznaczanie)
function openFileOptions(key) {
    console.log("Wybrano plik w drzewie:", key);
}


// ==========================================
// MODUŁ 2: TRYB RECENZJI (REVIEW MODE)
// ==========================================

let currentReviewKey = null;
let currentReviewDocument = null;
let reviewDataCache = [];
let reviewLoadGeneration = 0;
let reviewRevertGeneration = 0;
const reviewScope = ScriptNekoBrowserScope.account(document);
const reviewStorageKey = ScriptNekoBrowserScope.key(reviewScope, 'review-drafts', 1);
let reviewStorage;
try { reviewStorage = sessionStorage; } catch {}
const reviewEdits = ScriptNekoReviewEdits.createClient({
    request:(...args)=>window.scriptNekoApi.result(...args), storage:reviewStorage,
    key:reviewStorageKey, scope:reviewScope, id:()=>scriptNekoOperationId()
});
function reviewNotice(message = '', messageKey = '', saving = false) {
    let notice = document.getElementById('review-save-status');
    if (!notice) {
        notice = document.createElement('p'); notice.id = 'review-save-status';
        notice.className = 'review-save-status'; notice.setAttribute('role', 'status');
        document.getElementById('review-content-body').closest('table').before(notice);
        const recover=document.createElement('button');recover.type='button';recover.id='review-recover-drafts';
        recover.dataset.i18n='draftRecovery.title';recover.textContent=window.t('draftRecovery.title');
        const old=ScriptNekoDraftRecovery.collect(reviewStorage);recover.hidden=!old.items.length && !old.failures.length;
        recover.onclick=()=>{
            const index=Number(window._activeReviewTextarea?.id.replace('target-',''));
            const row=reviewDataCache[index];
            if (!row) {reviewNotice('', 'draftRecovery.chooseEntry');return;}
            const generation=reviewLoadGeneration;
            ScriptNekoDraftRecovery.open({document,storage:reviewStorage,destination:String(row.id),t:window.t,apply:text=>{
                if (generation!==reviewLoadGeneration || !reviewDataCache.includes(row) || row.is_locked || reviewEdits.hasCommand(row)) return false;
                reviewEdits.edit(row,text);refreshReviewRows();reviewNotice('', 'draftRecovery.prepared');return true;
            }});
        };notice.after(recover);
    }
    const pending = !saving && reviewDataCache[0] && reviewEdits.hasCommand(reviewDataCache[0]);
    notice.replaceChildren();
    if(message)notice.append(document.createTextNode(message));
    for(const key of [messageKey,pending?'review.pendingSave':'',!reviewEdits.durable()?'review.storageUnavailable':''].filter(Boolean)){
        if(notice.childNodes.length)notice.append(document.createTextNode(' '));
        const label=document.createElement('span');label.dataset.i18n=key;label.textContent=window.t(key);notice.append(label);
    }
}
function refreshReviewRows(confirmedSave = false) {
    // A verified save rebuilds even untouched rows. Failed saves (including
    // access denials), recovery and conflict resolution invalidate any prompt.
    if (!confirmedSave) reviewRevertGeneration++;
    reviewDataCache = reviewDataCache.map(row => reviewEdits.view(row));
    reviewDataCache.forEach((row, index) => {
        const textarea = document.getElementById('target-' + index);
        if (textarea) {
            if (textarea.value !== row.target) textarea.value = row.target;
            textarea.classList.toggle('modified', !!row.modified);
        }
    });
}

/**
 * Otwiera modal recenzji dla danego pliku.
 */
async function openReviewEditor(fileKey, destination, {recipeName} = {}) {
    // The label is presentation only. Opening and retries retain the target
    // from the rendered row, even when a later dashboard replaces that row.
    const target = destination && Object.freeze({project_id:destination.project_id, file_key:destination.file_key});
    if (typeof resetReviewTM === 'function') resetReviewTM();
    if (typeof resetReviewDiscussion === 'function') resetReviewDiscussion();
    window._activeReviewTextarea = null;
    currentReviewKey = fileKey;
    currentReviewDocument = null;
    reviewDataCache = [];
    document.getElementById('review-conflict-dialog')?.remove();
    const modal = document.getElementById('review-modal');
    const content = document.getElementById('review-content-body');
    const title = document.getElementById('review-filename');
    
    modal.classList.add('active');
    const loadGeneration = ++reviewLoadGeneration;
    title.textContent = fileKey;
    
    // Loader
    content.innerHTML = `<tr><td colspan="4" style="text-align:center; padding:30px;"><div class="spinner"></div> <span data-i18n="review.loading">${escapeHtml(window.t('review.loading'))}</span></td></tr>`;

    try {
        const isCurrent = () => loadGeneration === reviewLoadGeneration && currentReviewKey === fileKey;
        if (!target || !/^[a-f0-9]{32}$/.test(target.project_id) || typeof target.file_key !== 'string' || !target.file_key) throw new Error(window.t('review.invalidIdentity'));
        const prepared = await scriptNekoApi.request(`/api/v1/projects/${encodeURIComponent(target.project_id)}/review-documents`,
            {json:{source_key:target.file_key,...(recipeName ? {recipe_name:recipeName} : {})}});
        if (!isCurrent()) return;
        if (prepared.success !== true || prepared.project_id !== target.project_id || !/^[a-f0-9]{32}$/.test(prepared.document_id)
            || prepared.filename !== target.file_key || !Array.isArray(prepared.conflicts)) throw new Error(window.t('review.invalidPreparation'));
        const json = await readReviewPages(prepared,isCurrent);
        if (!json) return;
        currentReviewDocument = {project_id:prepared.project_id,document_id:prepared.document_id,filename:prepared.filename};
        if (loadGeneration !== reviewLoadGeneration || currentReviewKey !== fileKey) return;
        
        if (!json.success) throw new Error(json.error);
        
        reviewDataCache = json.data.map(row => {reviewEdits.observe(row); return reviewEdits.view(row);});
        reviewNotice();
        if (prepared.conflicts.length) alert(window.t('review.divergence'));
        renderReviewTable(reviewDataCache);

    } catch (e) {
        if (loadGeneration !== reviewLoadGeneration || currentReviewKey !== fileKey) return;
        content.innerHTML = `<tr><td colspan="4" class="error-message"><span data-i18n="review.loadErrorPrefix">${escapeHtml(window.t('review.loadErrorPrefix'))}</span>${escapeHtml(e.message)}</td></tr>`;
        const cell=content.querySelector('td');
        const recipes=e.code === 'ambiguous_recipe' && e.current?.recipes;
        let choice;
        if (Array.isArray(recipes) && recipes.length && recipes.every(name=>typeof name==='string')) {
            choice=document.createElement('select');choice.id='review-recipe-choice';choice.className='form-select';choice.dataset.i18nAriaLabel='review.recipe';choice.setAttribute('aria-label',window.t('review.recipe'));
            choice.style.width='100%';choice.style.minWidth='0';
            for (const name of recipes) {const option=document.createElement('option');option.value=name;option.textContent=name;choice.append(option);}
            cell.append(choice);
        }
        const retry=document.createElement('button');retry.type='button';retry.className='btn';retry.id='review-load-retry';
        retry.dataset.i18n=choice?'review.chooseAndLoad':'review.reload';retry.textContent=window.t(retry.dataset.i18n);
        retry.onclick=()=>openReviewEditor(fileKey,target,{recipeName:choice?.value || recipeName});cell.append(retry);
    }
}

// Only publish a complete, consistently versioned document to the draft controller.
async function readReviewPages(identity, isCurrent = () => true) {
    const data = [], ids = new Set();
    let offset = 0, snapshot = null, total = null;
    while (isCurrent()) {
        const query = new URLSearchParams({limit:'500',offset:String(offset)});
        if (snapshot) query.set('snapshot',snapshot);
        const page = await scriptNekoApi.request(`/api/v1/projects/${encodeURIComponent(identity.project_id)}/documents/${encodeURIComponent(identity.document_id)}/review?${query}`);
        if (!isCurrent()) return null;
        if (page.success !== true || page.project_id !== identity.project_id || page.document_id !== identity.document_id
            || page.filename !== identity.filename || !Array.isArray(page.data) || page.data.length > 500
            || !Number.isSafeInteger(page.total) || page.total < 0 || page.total > 10000
            || !/^[a-f0-9]{64}$/.test(page.snapshot) || (snapshot && page.snapshot !== snapshot)
            || (total !== null && page.total !== total)) throw new Error(window.t('review.invalidPage'));
        snapshot=page.snapshot;total=page.total;
        for (const row of page.data) {
            if (row.project_id !== identity.project_id || row.document_id !== identity.document_id
                || !Number.isSafeInteger(row.entry_id) || row.entry_id < 1 || ids.has(row.entry_id)
                || !Number.isSafeInteger(row.revision) || row.revision < 0
                || !['is_locked','has_target'].every(key=>typeof row[key] === 'boolean')
                || !['id','source','target','speaker'].every(key=>typeof row[key] === 'string')) throw new Error(window.t('review.invalidEntry'));
            ids.add(row.entry_id);data.push(row);
        }
        if (data.length > total) throw new Error(window.t('review.invalidPageSize'));
        if (page.next_offset === null) {
            if (data.length !== total) throw new Error(window.t('review.incompleteDocument'));
            return {success:true,data};
        }
        if (!page.data.length || page.next_offset !== data.length || page.next_offset <= offset || page.next_offset >= total)
            throw new Error(window.t('review.invalidContinuation'));
        offset=page.next_offset;
    }
    return null;
}

/**
 * Rysuje tabelę z danymi do recenzji.
 */
function renderReviewTable(data) {
    if (typeof resetReviewTM === 'function') resetReviewTM();
    window._activeReviewTextarea = null;
    const tbody = document.getElementById('review-content-body');
    tbody.innerHTML = '';

    if (data.length === 0) {
        tbody.innerHTML = `<tr><td colspan="4" data-i18n="review.reviewEmpty" style="text-align:center; padding:20px;">${escapeHtml(window.t('review.reviewEmpty'))}</td></tr>`;
        return;
    }

    data.forEach((row, index) => {
        const tr = document.createElement('tr'); tr.className = 'review-entry-row'; tr.setAttribute('role', 'row');
        // Podświetlenie wierszy, które mają już tłumaczenie (są inne niż oryginał)
        if (row.is_translated) tr.classList.add('row-translated');

        tr.innerHTML = `
            <td class="rev-id" id="review-key-${index}" title="${escapeHtml(row.id)}">${escapeHtml(row.id)}</td>
            <td class="rev-source" data-label="${escapeHtml(window.t('review.original'))}">
                ${escapeHtml(row.source)}
                ${row.speaker ? `<br><small style="color:#a0aec0">🗣️ ${escapeHtml(row.speaker)}</small>` : ''}
            </td>
            <td class="rev-target" data-label="${escapeHtml(window.t('review.translation'))}">
                <textarea class="rev-textarea" id="target-${index}" data-i18n-aria-label="review.translationForEntry" data-i18n-values="${escapeHtml(JSON.stringify({key:row.id}))}" aria-label="${escapeHtml(window.t('review.translationForEntry',{key:row.id}))}" onchange="markModified(${index})">${escapeHtml(row.target)}</textarea>
            </td>
            <td class="rev-actions">
                <button class="btn-revert" data-i18n-title="review.revertTitle" title="${escapeHtml(window.t('review.revertTitle'))}" onclick="revertTranslation(${index})">↺</button>
            </td>
        `;
        tr.querySelectorAll('td').forEach(cell => cell.setAttribute('role', 'cell'));
        tbody.appendChild(tr);

        // Hook extras panel: load per-unit data when translator focuses a row
        const textarea = tr.querySelector('textarea');
        textarea.classList.toggle('modified', !!row.modified);
        if (row.is_locked) {
            textarea.readOnly = true;
            tr.querySelector('.btn-revert').disabled = true;
            const lock = document.createElement('span');
            lock.dataset.i18n = 'editing.locked';
            lock.textContent = window.t('editing.locked');
            textarea.before(lock);
        }
        textarea.addEventListener('input', () => markModified(index));
        textarea.addEventListener('focus', function() {
            // A conflict redraws the table. Use the row shown with this field,
            // never a different document at the same cache index.
            if (!textarea.isConnected) return;
            window._activeReviewTextarea = textarea;
            const ctx = document.getElementById('review-extras-context');
            if (ctx) ctx.textContent = row.id;
            if (typeof loadReviewExtras === 'function') {
                loadReviewExtras(row);
            }
            if (typeof loadGlossary === 'function') loadGlossary(row.project_id);
            if (typeof fetchTMSuggestions === 'function') {
                if (textarea.readOnly || row.is_locked) resetReviewTM();
                else fetchTMSuggestions(row.project_id, row.source);
            }
        });
    });
}

/**
 * Oznacza wiersz jako zmodyfikowany (żółte tło textarea).
 */
function markModified(index) {
    const textarea = document.getElementById(`target-${index}`);
    if (textarea.readOnly) return;
    // Aktualizuj cache lokalny, żeby przy zapisie wziąć nową wartość
    if (reviewDataCache[index]) {
        reviewDataCache[index].target = textarea.value;
        reviewDataCache[index].modified = reviewEdits.edit(reviewDataCache[index], textarea.value);
        textarea.classList.toggle('modified', reviewDataCache[index].modified);
        reviewNotice();
    }
}

/**
 * Przywraca tekst źródłowy do pola tłumaczenia.
 */
async function revertTranslation(index) {
    const row = reviewDataCache[index];
    const textarea = document.getElementById(`target-${index}`);
    if (!row || !textarea || textarea.disabled || textarea.readOnly) return;
    const confirmation = ++reviewRevertGeneration, generation = reviewLoadGeneration;
    const file = currentReviewKey, owner = currentReviewDocument;
    const snapshot = JSON.stringify(row), value = textarea.value;
    if (!await window.ScriptNekoDialogs.confirm(window.t('review.revertConfirm'))) return;
    const current = reviewDataCache[index];
    if (confirmation !== reviewRevertGeneration || generation !== reviewLoadGeneration
        || file !== currentReviewKey || owner !== currentReviewDocument
        || !current || snapshot !== JSON.stringify(current)
        || textarea !== document.getElementById(`target-${index}`)
        || textarea.disabled || textarea.readOnly || textarea.value !== value) return;
    try {
        const [installation, user] = ScriptNekoBrowserScope.account(document);
        if (installation !== reviewScope[0] || user !== reviewScope[1]) return;
    } catch { return; }
    textarea.value = current.source;
    // Oznaczamy jako zmodyfikowany, bo zmieniliśmy stan
    markModified(index);
}

/**
 * Wysyła zmiany do backendu.
 */
async function saveReviewChanges() {
    const first = reviewDataCache[0];
    if (!first || reviewEdits.busy(first)) return;
    const button = document.getElementById('btn-save-review');
    const originalText = button.textContent,originalKey=button.dataset.i18n;
    const generation = reviewLoadGeneration;
    const sentKey = currentReviewKey;
    button.disabled = true;button.dataset.i18n='wizard.saving';button.textContent = window.t('wizard.saving');
    try {
        const saving = reviewEdits.save(first);
        reviewNotice('', 'wizard.saving', true);
        const result = await saving;
        if (generation !== reviewLoadGeneration || sentKey !== currentReviewKey) return;
        refreshReviewRows(result.success && !result.empty);
        if (result.success) {
            if (reviewDataCache.some(row => row.modified && row.is_locked)) {
                reviewNotice(result.empty ? '' : window.t('review.savedReceipt'), 'globalSettings.draftKept');
            } else reviewNotice('', reviewDataCache.some(row => row.modified) ? 'review.remainingDrafts' : 'review.savedReceipt');
            if (!result.empty) document.getElementById('review-discussion-refresh')?.click();
            if (typeof fetchStatusSnapshot === 'function') fetchStatusSnapshot();
        } else {
            reviewNotice(result.error || '',result.error?'':'common.saveErrorPrefix');
            if (!result.uncertain && ['conflict', 'locked'].includes(result.code) && result.current) {
                const row = reviewDataCache.find(row => row.entry_id === result.current.id);
                if (row) showReviewConflict(row, result.current, sentKey);
            }
        }
    } finally {
        button.disabled = false;
        if(originalKey){button.dataset.i18n=originalKey;button.textContent=window.t(originalKey);}
        else{delete button.dataset.i18n;button.textContent=originalText;}
    }
}

function showReviewConflict(row, current, fileKey) {
    document.getElementById('review-conflict-dialog')?.remove();
    const dialog = document.createElement('dialog');
    dialog.id = 'review-conflict-dialog'; dialog.className = 'edit-conflict-dialog';
    const title = document.createElement('h3');title.dataset.i18n='review.conflictTitle';title.dataset.i18nValues=JSON.stringify({key:row.id});title.textContent = window.t('review.conflictTitle',{key:row.id}); dialog.append(title);
    title.id = 'review-conflict-title'; dialog.setAttribute('aria-labelledby', title.id);
    const closeConflict = (redraw = false) => {
        // Close before replacing fields so WebKit can return focus to the
        // original opener, then focus its replacement in the updated row.
        dialog.close(); dialog.remove();
        if (currentReviewKey !== fileKey) return;
        if (redraw) renderReviewTable(reviewDataCache);
        const index = reviewDataCache.findIndex(item => item.entry_id === row.entry_id);
        document.getElementById('target-' + index)?.focus({preventScroll: true});
    };
    dialog.addEventListener('cancel', event => { event.preventDefault(); closeConflict(); });
    const {before, after, changed} = reviewEdits.comparison(row, current);
    if (current.is_locked) {
        const lock = document.createElement('p'); lock.dataset.i18n = 'editing.locked';
        lock.textContent = window.t('editing.locked'); dialog.append(lock);
    }
    const versions=document.createElement('div');versions.className='sn-conflict-versions';dialog.append(versions);
    for (const [key, value, context] of [['review.localDraft', row.target, before], ['review.serverVersion', current.target_text || '', after]]) {
        const heading = document.createElement('p');heading.dataset.i18n=key;heading.textContent = window.t(key);
        const version=document.createElement('section');version.className='sn-conflict-version';version.dataset.version=key==='review.localDraft'?'local':'server';version.append(heading);
        if (changed) {
            const label = document.createElement('strong'); label.textContent = window.t('review.original');
            const original = document.createElement('pre'); original.dataset.reviewSource = '';
            original.textContent = (context.speaker ? context.speaker + '\n' : '') + context.source;
            const translation = document.createElement('strong'); translation.textContent = window.t('review.translation');
            version.append(label,original,translation);
        }
        const text = document.createElement('pre'); text.textContent = value;version.append(text);versions.append(version);
    }
    const footer=document.createElement('div');footer.className='sn-dialog-actions';dialog.append(footer);
    const keep = current.is_locked ? ['imports.keep', 'defer'] : ['review.keepLocal', changed ? 'reviewed' : 'local'];
    for (const [key, choice] of [keep, ['review.loadRemote', 'remote'], ['review.returnToEditing', null]]) {
        const button = document.createElement('button');button.className=choice===keep[1]?'btn btn-primary':'btn btn-secondary';button.dataset.i18n=key;button.textContent = window.t(key);
        button.onclick = () => {
            if (choice && currentReviewKey === fileKey && reviewDataCache.includes(row)) {
                if (reviewEdits.resolve(row, current, choice)) {
                    refreshReviewRows();
                    reviewNotice('', choice === 'defer' ? 'globalSettings.draftKept' : '');
                    return closeConflict(true);
                } else reviewNotice('', reviewEdits.durable() ? 'review.reload' : 'review.storageUnavailable');
            }
            closeConflict();
        };
        footer.append(button);
    }
    document.body.append(dialog); dialog.showModal();
    footer.lastElementChild.focus();
}

function closeReviewModal() {
    reviewLoadGeneration++;
    if (typeof resetReviewTM === 'function') resetReviewTM();
    if (typeof resetReviewDiscussion === 'function') resetReviewDiscussion();
    window._activeReviewTextarea = null;
    document.getElementById('review-conflict-dialog')?.remove();
    document.getElementById('review-modal').classList.remove('active');
}

// Refresh presentation only: rebuilding rows here would replace an active draft
// and its selection, and reopening a review would repeat read requests.
document.addEventListener('i18n:changed',()=>{
    document.querySelectorAll('#review-content-body .rev-source').forEach(cell=>cell.setAttribute('data-label',window.t('review.original')));
    document.querySelectorAll('#review-content-body .rev-target').forEach(cell=>cell.setAttribute('data-label',window.t('review.translation')));
    document.querySelectorAll('.tree-file-row [data-action="logs"]').forEach(button=>button.setAttribute('title',window.t('review.logsTitle')));
    document.querySelectorAll('.tree-file-row [data-action="review"]').forEach(button=>button.setAttribute('title',window.t('review.editTitle')));
});
