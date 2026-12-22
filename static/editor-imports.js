/* Imports owns synchronization and review attempts; the coordinator refreshes canonical selection. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-imports.d.ts').ImportResult} Result */
    /** @typedef {{busy:boolean,attempt:Record<string,string>|null,dialog:HTMLDialogElement,fileKey:string,
     * render:()=>void,busyView:()=>void,close:()=>void,pending:Promise<Result>|null}} Session */
    /** @param {import('../docs/editor-imports.d.ts').ImportPorts} ports
     * @returns {import('../docs/editor-imports.d.ts').ImportController} */
    function create(ports) {
        const {document, toast, t} = ports;
        const lifetime = ports.createLifetime();
        /** @param {Element} node @param {string} key @param {Record<string,string|number>} [values] */
        function label(node,key,values={}) {
            node.setAttribute('data-i18n',key);
            if(Object.keys(values).length)node.setAttribute('data-i18n-values',JSON.stringify(values));
            else node.removeAttribute('data-i18n-values');
            node.textContent=t(key,values);
        }
        let languageMounted=false;
        function mountLanguage() {
            if(languageMounted)return;languageMounted=true;
            lifetime.own(()=>{languageMounted=false;});
            lifetime.listen(document,'i18n:changed',()=>{renderSync();updateImportButton();importReviewSession?.busyView();});
        }
        /** @type {Map<HTMLDialogElement, () => void>} */ const cancelListeners = new Map();
        /** @type {{dialog:HTMLDialogElement,cancel:()=>void}|null} */ let recipeDialog = null;
        /** @param {HTMLDialogElement} dialog @param {() => void} close */
        function bindCancel(dialog, close) {
            cancelListeners.get(dialog)?.();
            cancelListeners.set(dialog, lifetime.listen(dialog, 'cancel', event => {event.preventDefault(); close();}));
        }
        /** @param {string} id */
        function removeDialog(id) {
            const dialog = document.getElementById(id);
            if (dialog instanceof HTMLDialogElement) {cancelListeners.get(dialog)?.(); cancelListeners.delete(dialog); dialog.remove();}
        }
        /** @type {string[]} */
        let pendingImportFiles = [];
        let importReviewGeneration = 0;
        /** @type {Session | null} */ let importReviewSession = null;
        /** @type {{stop:boolean,promise:Promise<Result>}|null} */ let syncRun = null;
        /** @type {{recipeName:string|null,fileKey:string,opener:Element|null,selectionKey:string}|null} */ let pendingPreview = null;
        /** @param {string} fileKey */
        function importSelector(fileKey) {
            const file = ports.files().find(row => row.file_key === fileKey);
            return file?.document_id ? {document_id:file.document_id} : {source_key:fileKey};
        }
        /** @param {Result|import('../docs/editor-imports.d.ts').SyncItem} result @param {string} fallback @param {string} [fileName] */
        function importProblem(result, fallback, fileName=t('imports.document')) {
            if(result.code==='ambiguous_recipe')return t('imports.chooseRecipe',{file:fileName});
            const current='current' in result?result.current:null;
            const category=result.import_code||current?.import_code;
            const keys=/** @type {Record<string,string>} */ ({format:'imports.formatMismatch',limit:'imports.formatLimit',
                encoding:'imports.formatEncoding',configuration:'imports.formatConfiguration',storage:'imports.readFailed'});
            return t(typeof category==='string'&&Object.hasOwn(keys,category)?keys[category]:fallback);
        }
        /** @param {Result} result @param {ReadonlyArray<Readonly<import('../docs/editor-files.d.ts').EditorFile>>} [files] */
        function rememberImportPlans(result, files=ports.files()) {
            const pending = new Set(pendingImportFiles);
            for (const item of result.results || []) {
                const documentId=item.source?.document_id;
                const key = item.file_key || item.source?.source_key || (documentId?files.find(file => file.document_id === documentId)?.file_key:null);
                if (!key) continue;
                if (item.status === 'review' || item.code === 'ambiguous_recipe') pending.add(key);
                else if (item.status === 'synchronized') pending.delete(key);
            }
            pendingImportFiles = [...pending];
            const errors = new Set();
            for(const file of result.results || []){
                if(file.status!=='error')continue;
                const documentId=file.source?.document_id;
                const key=file.file_key||file.source?.source_key||(documentId?files.find(row=>row.document_id===documentId)?.file_key:null);
                const caption=key||t('imports.document'),message=importProblem(file,'imports.rejected',caption);
                errors.add(file.code==='ambiguous_recipe'?message:caption+': '+message);
            }
            if (errors.size && lifetime.current()) toast([...errors].slice(0,3).join('\n'), 'err');
            updateImportButton();
        }
        /** @param {ReadonlyArray<import('../docs/editor-imports.d.ts').ImportSource> | null} [sources] @returns {Promise<Result>} */
        function syncDocuments(sources = null) {
            if (!lifetime.current()) return Promise.resolve({success:false,code:'cancelled'});
            if (syncRun) return syncRun.promise;
            const current = lifetime.ticket();
            let catalogueFiles=ports.files();
            const run = {stop:false, promise:Promise.resolve(/** @type {Result} */ ({success:false}))}; syncRun = run;
            const button = document.getElementById('sync-btn');
            if (!button) throw new Error('Missing synchronization control');
            renderSync();
            run.promise = (async () => {
                /** @type {import('../docs/editor-imports.d.ts').SyncItem[]} */
                const results = [];
                if (!sources) {
                    const catalogue = await ports.request('/files','GET');
                    if (!catalogue?.success || !Array.isArray(catalogue.files)) return catalogue || {success:false};
                    catalogueFiles=catalogue.files;
                    sources = catalogue.files.filter(file => !file.missing).map(file => file.document_id ? {document_id:file.document_id} : {source_key:file.file_key});
                }
                for (let index=0; index<sources.length && !run.stop; index+=25) {
                    const batch = sources.slice(index,index+25);
                    const response = await ports.request('/document-sync','POST',{sources:batch},{timeoutMs:120000});
                    if (!response?.success || !Array.isArray(response.results) || response.results.length !== batch.length ||
                        !response.results.every(item => ['synchronized','review','error'].includes(item.status))) {
                        return {success:false,results,uncertain:response?.uncertain ?? true,error:response?.error || t('imports.invalidSync')};
                    }
                    results.push(...response.results);
                }
                return {success:true,results,stopped:run.stop,partial:results.some(item=>item.status==='error')};
            })().then(result => {rememberImportPlans(result,catalogueFiles); return result;}).finally(() => {
                if (syncRun === run) syncRun = null;
                if (current()) renderSync();
            });
            return run.promise;
        }
        /** @param {string} text @param {string} [kind] */
        function importFeedback(text, kind='ok') {
            const status = document.getElementById('project-import-feedback');
            if (status && document.getElementById('import-review-btn')?.getClientRects?.().length) {
                status.textContent = text;
                status.dataset.state = kind;
            } else if (text) toast(text, kind);
        }
        function updateImportButton() {
            const button = document.getElementById('import-review-btn');
            if (!button || !lifetime.current()) return;
            const label=button.querySelector('[data-i18n]');if(label)label.textContent=t('imports.review');
            const badge=document.getElementById('import-review-count');
            if(badge){badge.hidden=!pendingImportFiles.length;badge.textContent=String(pendingImportFiles.length);}
        }
        /** @param {string|null} [recipeName] @param {string|null} [selectedFile] @param {Element|null} [opener] */
        async function openImportReview(recipeName = null, selectedFile = null, opener = document.activeElement) {
            if (!lifetime.current()) return;
            const current = lifetime.ticket(), navigation = ports.navigationToken();
            if (importReviewSession?.busy || importReviewSession?.attempt) {
                toast(t('imports.resolvePrevious'), 'err'); return;
            }
            const generation = ++importReviewGeneration;
            importFeedback('');
            removeDialog('import-review-dialog');
            removeDialog('import-recipe-dialog'); recipeDialog = null;
            importReviewSession = null;
            const fileKey = selectedFile || pendingImportFiles[0] || ports.selectedFileKey();
            if (!fileKey) { importFeedback(t('imports.selectFile'), 'err'); return; }
            /** @param {HTMLDialogElement} dialog */
            const closeDialog = dialog => {
                cancelListeners.get(dialog)?.(); cancelListeners.delete(dialog);
                if (recipeDialog?.dialog === dialog) recipeDialog = null;
                dialog.close(); dialog.remove();
                const target = opener?.isConnected ? opener : opener?.id ? document.getElementById(opener.id) : null;
                if (lifetime.current() && target instanceof HTMLElement) target.focus({preventScroll:true});
            };
            const preview = {recipeName,fileKey,opener,selectionKey:ports.selectionKey()};
            pendingPreview = preview;
            const response = await ports.request('/import-plans', 'POST', {...importSelector(fileKey), recipe_name:recipeName});
            if (!current() || generation !== importReviewGeneration || navigation !== ports.navigationToken()) {
                if (current() && pendingPreview === preview) pendingPreview = null;
                return;
            }
            pendingPreview = null;
            if (!response.success && response.code === 'ambiguous_recipe' && Array.isArray(response.current?.recipes)) {
                document.getElementById('import-recipe-dialog')?.remove();
                const dialog = document.createElement('dialog'); dialog.id = 'import-recipe-dialog'; dialog.className = 'edit-conflict-dialog';
                const heading = document.createElement('h3'); label(heading,'imports.chooseRecipe', {file:fileKey});
                heading.id = 'import-recipe-title'; dialog.setAttribute('aria-labelledby', heading.id);
                const select = document.createElement('select'); select.className = 'gls-in';
                select.setAttribute('aria-labelledby', heading.id);
                for (const name of response.current.recipes) { const option = document.createElement('option'); option.value = name; option.textContent = name; select.append(option); }
                dialog.append(heading,select);
                const choose = document.createElement('button'); label(choose,'imports.showPlan'); choose.onclick = () => {if (!lifetime.current()) return; const name=select.value;closeDialog(dialog);void openImportReview(name,fileKey,opener);};
                const cancel = document.createElement('button'); label(cancel,'imports.cancel');cancel.onclick=()=>{if (!lifetime.current()) return; ++importReviewGeneration;closeDialog(dialog);};
                recipeDialog = {dialog,cancel:() => cancel.click()}; bindCancel(dialog, recipeDialog.cancel);
                dialog.append(choose,cancel); document.body.append(dialog);dialog.showModal(); return;
            }
            if (!response.success) { importFeedback(importProblem(response,'imports.readFailed'), 'err'); return; }
            const candidate = response.plan;
            if (!candidate || !Array.isArray(candidate.changes) || candidate.file_key !== fileKey || !candidate.document_id ||
                (candidate.id !== null && typeof candidate.id !== 'string')) { toast(t('imports.invalidPlan'), 'err'); return; }
            const plan = candidate;
            if (!plan.changes.length && !plan.id) { importFeedback(t('imports.noChanges'), 'ok'); return; }
            if (!plan.id) { toast(t('imports.invalidPlanId'), 'err'); return; }
            const planId = plan.id;
            removeDialog('import-review-dialog');
            const dialog = document.createElement('dialog'); dialog.id = 'import-review-dialog'; dialog.className = 'edit-conflict-dialog';
            dialog.tabIndex = -1;
            /** @type {Session} */
            const session = {busy:false,attempt:null,dialog,fileKey,render:()=>{},busyView:()=>{},close:()=>{},pending:null};
            importReviewSession = session;
            const commitKey = plan.changes.length ? 'imports.commit' : 'imports.confirmRecipe';
            const close = async () => {
                if (!lifetime.current() || session.busy || importReviewSession !== session) return;
                const before=session.attempt;
                if (before && !await ports.confirm(t('imports.discardConfirm'))) return;
                if (!lifetime.current() || session.busy || importReviewSession !== session || session.attempt!==before) return;
                if (importReviewSession === session) importReviewSession = null;
                ++importReviewGeneration; closeDialog(dialog);
            };
            bindCancel(dialog, close);
            const busy = () => {
                dialog.setAttribute('aria-busy',String(session.busy));
                dialog.querySelectorAll('button,select').forEach(node => { if (node instanceof HTMLButtonElement || node instanceof HTMLSelectElement) node.disabled = session.busy || (!!session.attempt && node.tagName === 'SELECT'); });
                const commit = dialog.querySelector('.import-commit');
                if (commit) label(commit,session.attempt && !session.busy ? 'imports.retry' : commitKey);
            };
            const title = document.createElement('h3'); label(title,'imports.title', {file:fileKey}); dialog.append(title);
            title.id = 'import-review-title'; dialog.setAttribute('aria-labelledby', title.id);
            const explanation = document.createElement('p');
            label(explanation,plan.changes.length ? 'imports.changesHint' : 'imports.recipeHint');
            dialog.append(explanation);
            /** @type {Record<string,string>} */
            const choices = Object.fromEntries(plan.changes.map(c => [c.key, c.kind === 'new' ? 'import' : 'keep']));
            const rows = document.createElement('div'); dialog.append(rows);
            let page = 0;
            const count = document.createElement('p'); dialog.append(count);
            function render() {
                rows.replaceChildren();
                for (const change of plan.changes.slice(page*25, (page+1)*25)) {
                    const row = document.createElement('label'); row.className = 'import-choice';
                    const heading = document.createElement('strong'); heading.textContent = change.key + ' · ';
                    const kind=document.createElement('span');label(kind,({new:'imports.kind.new',source_changed:'imports.kind.sourceChanged',target_changed:'imports.kind.targetChanged',missing:'imports.kind.missing'}[change.kind]));heading.append(kind);row.append(heading);
                    const texts=/** @type {Array<[string,string|null|undefined]>} */([['imports.databaseSource',change.current?.source_text],['imports.databaseTarget',change.current?.target_text],['imports.fileSource',change.incoming?.source],['imports.fileTarget',change.incoming?.target]]);
                    for (const [key, value] of texts) {
                        if (value == null) continue;
                        const caption=document.createElement('span');label(caption,key);
                        const text = document.createElement('pre'); text.textContent = value;const version=document.createElement('div');version.className='sn-import-version';version.dataset.side=key.startsWith('imports.file')?'incoming':'current';version.append(caption,text);row.append(version);
                    }
                    const {current,incoming}=change;
                    if (current && incoming) {
                        for (const [key, before, after] of [
                            ['editor.statistics.speaker', current.speaker, incoming.speaker],
                            ['v3.tasks.sortOrder', current.unit_order == null ? null : current.unit_order + 1,
                                incoming.order == null ? null : incoming.order + 1],
                        ]) {
                            if (before === after) continue;
                            const caption=document.createElement('span'); label(caption,String(key));
                            const text=document.createElement('pre');
                            text.textContent=(before ?? '—') + ' → ' + (after ?? '—');
                            const detail=document.createElement('div');detail.className='sn-import-version';
                            detail.append(caption,text);row.append(detail);
                        }
                    }
                    if (change.possible_previous_source) {
                        const warning = document.createElement('strong');
                        label(warning,'imports.possiblePreviousSource');
                        row.append(warning);
                    }
                    const select = document.createElement('select'); select.className = 'gls-in';
                    const options=[['keep','imports.keep']];
                    if (change.kind !== 'missing') options.push(['import','imports.useFile']);
                    if (change.kind === 'source_changed' && incoming?.target != null) {
                        options.push(['source','imports.fileSource'], ['target','imports.fileTarget']);
                    }
                    for (const [value, key] of options) {
                        const option = document.createElement('option'); option.value = value; label(option,key); select.append(option);
                    }
                    select.value = choices[change.key]; select.disabled = session.busy || !!session.attempt;
                    select.onchange = () => { if (lifetime.current() && importReviewSession === session && !session.busy && !session.attempt && options.some(([value]) => value === select.value)) choices[change.key] = select.value; };
                    row.append(select); rows.append(row);
                }
                label(count,'imports.page', {page:page+1,pages:Math.max(1,Math.ceil(plan.changes.length/25)),count:plan.changes.length,recipe:plan.recipe_name});
            }
            /** @type {[string, () => void | Promise<void>][]} */
            const actions = [['imports.previous', () => {page=Math.max(0,page-1);render();}], ['imports.next', () => {page=Math.max(0,Math.min(Math.ceil(plan.changes.length/25)-1,page+1));render();}], ['imports.commit', async () => {
                if (!lifetime.current() || session.busy || importReviewSession !== session) return;
                // Keep focus inside the native modal while all its controls are disabled.
                if (dialog.contains(document.activeElement)) dialog.focus({preventScroll:true});
                session.attempt ||= {...choices}; session.busy = true; busy();
                const currentReceiptView = lifetime.ticket();
                /** @type {Result} */ let saved;
                try {
                    session.pending = ports.request('/import-plans/'+encodeURIComponent(planId)+'/apply','POST',{choices:session.attempt}).then(result => {
                        if (!result || (result.success !== true && result.success !== false) ||
                            (result.success && (result.operation_id !== planId || !Array.isArray(result.entries)))) {
                            return {success:false,uncertain:true,error:t('imports.invalidReceipt')};
                        }
                        return result;
                    }).catch(() => ({success:false,uncertain:true,error:t('imports.uncertain')}));
                    saved = await session.pending;
                } catch { saved = {success:false,uncertain:true,error:t('imports.uncertain')}; }
                session.pending = null; session.busy = false;
                if (saved.success || !saved.uncertain) session.attempt = null;
                if (saved.success) pendingImportFiles = pendingImportFiles.filter(file => file !== fileKey);
                if (!currentReceiptView() || importReviewSession !== session) return;
                busy();
                if (!saved.success) {
                    toast(importProblem(saved,saved.uncertain?'imports.uncertain':'imports.rejected'), 'err');
                    const retry = dialog.querySelector('.import-commit');
                    if (document.activeElement === dialog && retry instanceof HTMLElement) retry.focus({preventScroll:true});
                    return;
                }
                updateImportButton();
                close(); await ports.refreshSelection(); if (currentReceiptView()) toast(t('imports.saved'), 'ok');
            }], ['imports.cancel', close]];
            for (const [key, action] of actions) {
                if (['imports.previous','imports.next'].includes(key) && plan.changes.length <= 25) continue;
                const button=document.createElement('button');label(button,key);button.onclick=() => { if (lifetime.current() && importReviewSession === session) void action(); };
                if (key === 'imports.commit') button.className = 'import-commit';
                dialog.append(button);
            }
            session.render = render; session.busyView = busy; session.close = close;
            render(); busy(); document.body.append(dialog); dialog.showModal();
        }

        function renderSync() {
            if (!lifetime.current()) return;
            const button = document.getElementById('sync-btn');
            if (!button) return;
            button.removeAttribute('data-i18n');
            button.textContent = t(syncRun ? 'imports.stopAfterBatch' : 'imports.scan');
            button.setAttribute('aria-busy', String(!!syncRun));
        }
        async function syncAll() {
            if (!lifetime.current()) return;
            if (syncRun) {syncRun.stop = true; toast(t('imports.stopHint'), 'ok'); return;}
            const current = lifetime.ticket(), result = await syncDocuments();
            if (!current()) return;
            if (result.success) {
                const rows = result.results || [], count = rows.reduce((sum, item) => sum + (item.count || 0), 0);
                importFeedback(t(result.stopped ? 'imports.scanStopped' : 'imports.scanComplete', {files:rows.length,count}) + (result.partial ? ' ' + t('imports.partial') : ''), result.partial ? 'err' : 'ok');
            } else importFeedback(importProblem(result,'imports.scanUncertain'), 'err');
            await ports.refreshSelection();
        }
        async function startupSync() {
            const current = lifetime.ticket(), result = await syncDocuments();
            if (!current()) return result;
            if (!result.success) toast(importProblem(result,'imports.scanFailed'), 'err');
            if (result.results?.some(file => file.status === 'review')) toast(t('imports.differences'), 'err');
            await ports.refreshSelection(); return result;
        }
        function mountSession() {
            const session = importReviewSession;
            if (!session) return;
            bindCancel(session.dialog, session.close);
        }
        function stop() { ++importReviewGeneration; if (syncRun) syncRun.stop = true; }
        mountLanguage();
        return Object.freeze({syncAll, startupSync, openReview:openImportReview,
            suspend() {stop(); lifetime.suspend(); cancelListeners.clear();},
            resume() {
                lifetime.resume(); mountLanguage(); renderSync(); updateImportButton(); mountSession();
                if (recipeDialog) bindCancel(recipeDialog.dialog, recipeDialog.cancel);
                const current = lifetime.ticket(), session = importReviewSession, sync = syncRun?.promise;
                if (sync) void sync.then(() => {if (current()) {renderSync(); void ports.refreshSelection();}});
                const pending = pendingPreview; pendingPreview = null;
                if (pending && !session && pending.selectionKey === ports.selectionKey()) void openImportReview(pending.recipeName, pending.fileKey, pending.opener);
                if (session) {
                    session.render(); session.busyView();
                    if (session.pending) void session.pending.then(result => {
                        if (!current() || importReviewSession !== session) return;
                        if (result.success) {session.attempt = null; session.busy = false; session.close(); updateImportButton(); void ports.refreshSelection();}
                        else {session.busy = false; session.busyView();}
                    });
                }
            },
            dispose() {stop(); lifetime.dispose(); cancelListeners.clear(); importReviewSession?.dialog.remove(); removeDialog('import-recipe-dialog');}
        });
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorImports:api});
})(globalThis);
