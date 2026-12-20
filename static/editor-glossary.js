/* Glossary CRUD, pagination and source highlighting; state belongs to this view. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-glossary.d.ts').GlossaryPorts} ports
     * @returns {import('../docs/editor-glossary.d.ts').GlossaryController} */
    function create(ports) {
        const {document,window,t,esc,toast,onChanged,client,canWrite} = ports, lifetime = ports.createLifetime();
        /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
        const ui=(key,values)=>window.ScriptNekoWorkspaceI18n.text(key,values);
        /** @param {string} id */ function element(id) {const node = document.getElementById(id); if (!node) throw new Error('Missing glossary control: '+id); return node;}
        /** @param {string} id */ const field = id => /** @type {HTMLInputElement|HTMLTextAreaElement} */ (element(id));
        /** @type {Array<() => void>} */ const viewListeners = [];
        function releaseView() {for (const release of viewListeners.splice(0)) release();}
        /** @param {EventTarget} node @param {() => void} action */
        function click(node,action) {const current=lifetime.ticket();viewListeners.push(lifetime.listen(node,'click',()=>{if(current())action();}));}
        let mounted=false, formGeneration=0;
        /** @typedef {{kind:'submit'|'delete'|'bulk'|'import'|'retry',id:string|null,wasEditing:boolean,form:number,promise:Promise<import('../docs/editor-glossary.d.ts').GlossaryResult>,result?:import('../docs/editor-glossary.d.ts').GlossaryResult}} Write */
        /** @type {Write|null} */ let pendingWrite=null;
        /** @type {Write|null} */ let outcome=null;
        /** @type {Readonly<import('../docs/editor-glossary.d.ts').GlossaryImportIntent>|null} */ let importIntent=null;
        /** @type {import('../docs/editor-glossary.d.ts').GlossaryResult|null} */ let importResult=null;
        /** @type {{base:Readonly<import('../docs/editor-glossary.d.ts').GlossarySnapshot>}|null} */ let pendingDeletion=null;
        let fileGeneration=0, readingFile=false, reloadingImport=false;
        function invalidateFileRead() {pendingDeletion=null;++fileGeneration;readingFile=false;busy(saving);}
        function openGlossary() {
            if (!lifetime.current()) return;
            const panel = element('glossary-modal');
            if (panel.dataset.v3Panel && document.body.dataset.v3Tab !== 'glossary') {
                document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'glossary'}})); return;
            }
            if (panel.style.display==='none' || panel.hidden) invalidateFileRead();
            if (!panel.dataset.v3Panel) glossaryPage = 0;
            loadGlossary(!!panel.dataset.v3Panel);
            element('glossary-modal').style.display = 'flex';
        }
        function closeGlossary() {
            if (!lifetime.current()) return;
            invalidateFileRead();
            const panel = element('glossary-modal');
            if (panel.dataset.v3Panel && document.body.dataset.v3Tab === 'glossary') {
                document.dispatchEvent(new CustomEvent('v3:show-tab',{detail:{tab:'editor'}})); return;
            }
            if (!panel.dataset.v3Panel) cancelEditGlossaryTerm();
            element('glossary-modal').style.display = 'none';
        }


        /** @type {ReadonlyArray<Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>} */ let glossaryTerms = [];
        /** Derived lookup retains snapshot references; it is rebuilt only on publication. */
        /** @type {Map<string,Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>} */ let glossaryTermsById = new Map();
        /** @type {RegExp|null} */ let glossaryRegex = null;
        /** @type {NonNullable<import('../docs/editor-glossary.d.ts').GlossarySnapshot['conflicts']>} */ let conflicts = [];
        let readGeneration = 0, saving = false;
        /** The dialogue resource browser reads the same snapshot as glossary management. */
        const INLINE_PAGE_SIZE = 50;
        let inlineSearch = '', inlinePage = 0, inlineSourceLower = '', inlineDetailLanguage = '';
        /** @type {string|null} */ let inlineSelectedId = null;
        /** @type {Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>|null} */ let inlineDetailTerm = null;
        /** @type {'loading'|'ready'|'error'} */ let inlineReadState = 'loading';
        /** @type {Readonly<import('../docs/editor-glossary.d.ts').GlossarySnapshot>|null} */ let draftBase = null;
        /** @type {string|null} */ let draftId = null;
        /** @param {boolean} [preservePending] */
        async function loadGlossary(preservePending = false) {
            if (!lifetime.current()) return;
            const generation = ++readGeneration, current = lifetime.ticket();
            const retry=element('gls-reload-btn'), launcher=document.activeElement===retry?retry:null;
            element('glossary-list').setAttribute('aria-busy','true');
            window.ScriptNekoWorkspaceI18n.label(element('gls-list-status'),'glossary.loading','text');
            retry.hidden=true;
            inlineReadState='loading';renderInlineStatus();
            /** @type {import('../docs/editor-glossary.d.ts').GlossaryResult} */ let r;
            try {r=await client.read({preservePending:preservePending || !!importIntent});}
            catch(error){r={success:false,error:error instanceof Error?error.message:ui('glossary.loadFailed')};}
            if (!current() || generation !== readGeneration) return;
            element('glossary-list').setAttribute('aria-busy','false');
            if (!r.success) {
                if (r.code !== 'aborted') {
                    inlineReadState='error';renderInlineBrowser();
                    window.ScriptNekoWorkspaceI18n.label(element('gls-list-status'),'glossary.loadFailed','text');
                    element('gls-reload-btn').hidden=false;
                    toast(r.error || ui('glossary.loadFailed'), 'err');
                    if(launcher && (document.activeElement===launcher||document.activeElement===document.body)&&!launcher.closest('[hidden],[inert]'))launcher.focus({preventScroll:true});
                } else {
                    element('gls-list-status').textContent='';element('gls-list-status').removeAttribute('data-i18n');
                    inlineReadState=client.snapshot()?'ready':'error';renderInlineBrowser();
                }
                return;
            }
            element('gls-list-status').textContent='';element('gls-list-status').removeAttribute('data-i18n');
            // Tab activation reads in the background while old rows are usable.
            // Only an identical GET may replace the confirmation's snapshot.
            if(pendingDeletion){
                const before=pendingDeletion.base;
                if(before.revision===r.revision && JSON.stringify(before)===JSON.stringify(r))pendingDeletion.base=r;
                else pendingDeletion=null;
            }
            publish(r);
            if(launcher && (document.activeElement===launcher||document.activeElement===document.body)){
                const target=element('gls-sort');if(target.getClientRects().length&&!target.closest('[hidden],[inert]'))target.focus({preventScroll:true});
            }
            return r;
        }
        /** @param {import('../docs/editor-glossary.d.ts').GlossarySnapshot} r */
        function publish(r) {
            if (!lifetime.current()) return;
            glossaryTerms = r.terms || [];
            glossaryTermsById = new Map(glossaryTerms.map(term=>[term.id,term]));
            conflicts = r.conflicts || [];
            glossaryRegex = buildGlossaryRegex(glossaryTerms);
            renderGlossary(glossaryTerms);
            const source = ports.selectedSource();
            inlineReadState='ready';
            inlineSourceLower=(source || '').toLocaleLowerCase();
            renderInlineBrowser();
            if (source !== null) {
                onChanged();
            }
        }

        const GLOSSARY_PAGE_SIZE = 10;
        let glossaryPage = 0;
        let glossarySearch = '';
        /** @type {import('../docs/editor-glossary.d.ts').GlossarySort} */ let glossarySort='newest';
        /** @type {Set<string>} */ const selectedTerms = new Set();
        /** @type {string|null} */ let editingGlossaryId = null;

        function matchingTerms() {
            return glossaryTerms.filter(term=>[term.term,term.translation,term.notes].some(value=>(value||'').toLocaleLowerCase().includes(glossarySearch)));
        }
        /** @param {ReadonlyArray<Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>} terms */
        function updateSelection(terms=matchingTerms()) {
            const all=/** @type {HTMLInputElement} */(element('gls-select-all'));
            const selected=terms.filter(term=>selectedTerms.has(term.id)).length;
            all.checked=!!terms.length&&selected===terms.length;
            all.indeterminate=selected>0&&selected<terms.length;
            all.disabled=mutationBlocked()||!terms.length;
            const bulk=/** @type {HTMLButtonElement} */(element('gls-bulk-delete-btn'));
            bulk.disabled=mutationBlocked()||!selectedTerms.size;
            const label=bulk.querySelector('span');
            if(label)window.ScriptNekoWorkspaceI18n.label(label,'glossary.deleteSelected','text',{count:selectedTerms.size});
            element('glossary-list').querySelectorAll('.gls-select').forEach(box=>{
                if(box instanceof window.HTMLInputElement){box.checked=selectedTerms.has(box.dataset.selectId||'');box.disabled=mutationBlocked();}
            });
            element('glossary-list').querySelectorAll('button').forEach(button=>{button.disabled=mutationBlocked();});
        }
        function renderFormMode() {
            const button=element('gls-submit-btn');button.dataset.i18n=editingGlossaryId?'common.saveChanges':'editor.addTerm';button.textContent=t(button.dataset.i18n);
            element('gls-cancel-edit-btn').style.display=editingGlossaryId?'':'none';
            window.ScriptNekoWorkspaceI18n.label(element('gls-form-hint'),editingGlossaryId?'glossary.editHint':'glossary.addHint','text');
        }

        /** @param {ReadonlyArray<Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>} terms */
        function renderGlossary(terms) {
            if (!lifetime.current()) return;
            releaseView();
            const el = element('glossary-list');
            const validIds = new Set(terms.map(term=>term.id));
            for (const id of selectedTerms) if (!validIds.has(id)) selectedTerms.delete(id);
            const filtered = matchingTerms();
            updateSelection(filtered);
            window.ScriptNekoWorkspaceI18n.label(element('gls-list-count'),glossarySearch?'glossary.filteredCount':'glossary.termCount','text',{count:filtered.length,total:terms.length});
            const empty=element('gls-empty-state');empty.hidden=!!filtered.length;
            window.ScriptNekoWorkspaceI18n.label(element('gls-empty-title'),glossarySearch?'glossary.noResults':'glossary.emptyTitle','text');
            window.ScriptNekoWorkspaceI18n.label(element('gls-empty-description'),glossarySearch?'glossary.noResultsHint':'glossary.emptyDescription','text');
            element('gls-empty-description').hidden=!canWrite()&&!glossarySearch;
            element('gls-clear-search-btn').hidden=!glossarySearch;
            terms = glossarySort==='newest'?[...filtered].reverse():glossarySort==='stored'?filtered:[...filtered].sort((a,b)=>{
                const compared=a.term.localeCompare(b.term,document.documentElement.lang||'pl',{numeric:true,sensitivity:'base'})||a.term.localeCompare(b.term);
                return glossarySort==='za'?-compared:compared;
            });
            if (!terms.length) {
                el.replaceChildren();
                renderGlossaryPagination(0, 0);
                return;
            }
            const totalPages = Math.max(1, Math.ceil(terms.length / GLOSSARY_PAGE_SIZE));
            if (glossaryPage >= totalPages) glossaryPage = totalPages - 1;
            if (glossaryPage < 0) glossaryPage = 0;
            const start = glossaryPage * GLOSSARY_PAGE_SIZE;
            const pageTerms = terms.slice(start, start + GLOSSARY_PAGE_SIZE);
            el.innerHTML = pageTerms.map(term => `
                <div class="gls-item" ${canWrite()?'':'data-read-only'}>
                    ${canWrite()?`<input type="checkbox" class="gls-select" data-select-id="${esc(term.id)}" aria-label="${esc(term.term)}" ${selectedTerms.has(term.id)?'checked':''}>`:''}
                    <div class="gls-item-main">
                        <div class="gls-term">${esc(term.term)}</div>
                        ${term.notes ? `<div class="gls-notes">${esc(term.notes)}</div>` : ''}
                    </div>
                    <div class="gls-trans">${esc(term.translation || '')}</div>
                    ${canWrite()?`<div class="gls-item-actions">
                        <button type="button" class="gls-action-btn" data-edit-id="${esc(term.id)}" aria-label="${esc(t('common.edit')+': '+term.term)}" title="${esc(t('common.edit'))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16 11-11 4 4L8 20l-5 1 1-5Zm10-10 4 4m-1-7 2-2 4 4-2 2"/></svg></button>
                        <button type="button" class="gls-action-btn gls-action-del" data-delete-id="${esc(term.id)}" aria-label="${esc(t('common.delete')+': '+term.term)}" title="${esc(t('common.delete'))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/></svg></button>
                    </div>`:''}
                </div>
            `).join('');
            el.querySelectorAll('[data-edit-id]').forEach(button => {if (button instanceof window.HTMLElement) click(button, () => startEditGlossaryTerm(button.dataset.editId || ''));});
            el.querySelectorAll('[data-delete-id]').forEach(button => {if (button instanceof window.HTMLElement) click(button, () => void deleteGlossaryTerms(button.dataset.deleteId || ''));});
            el.querySelectorAll('[data-select-id]').forEach(box=>{
                if (!(box instanceof window.HTMLInputElement)) return;
                viewListeners.push(lifetime.listen(box,'change',()=>{if(!lifetime.current()||mutationBlocked())return;const id=box.dataset.selectId||'';if(box.checked)selectedTerms.add(id);else selectedTerms.delete(id);updateSelection();}));
            });
            if (conflicts.length) {
                const notice = document.createElement('details');
                const title = document.createElement('summary'); title.textContent = t('glossary.sourceDifferences'); notice.append(title);
                const explanation = document.createElement('p'); explanation.textContent = t('glossary.sourceSelected'); notice.append(explanation);
                for (const row of conflicts) {
                    const line = document.createElement('p');
                    line.textContent = `${row.term}: ${row.previous} → ${row.selected}`;
                    notice.append(line);
                }
                el.prepend(notice);
            }
            renderGlossaryPagination(totalPages, glossaryPage);
            updateSelection(filtered);
        }

        /** @param {number} totalPages @param {number} current */
        function renderGlossaryPagination(totalPages, current) {
            const el = document.getElementById('glossary-pagination');
            if (!el) return;
            el.replaceChildren();
            if (totalPages <= 1) return;
            // Bound pagination even when an imported glossary has 10,000 terms.
            const pages = new Set([0, totalPages - 1]);
            for (let i = Math.max(0, current - 2); i <= Math.min(totalPages - 1, current + 2); i++) pages.add(i);
            let previous = -1;
            for (const i of [...pages].sort((a, b) => a - b)) {
                if (previous >= 0 && i > previous + 1) {
                    const gap = document.createElement('span'); gap.textContent = '…'; el.append(gap);
                }
                previous = i;
                const button = document.createElement('button'); button.type = 'button';
                button.className = 'gls-page-btn' + (i === current ? ' active' : ''); button.textContent = String(i + 1);
                if (i === current) button.setAttribute('aria-current', 'page');
                click(button, () => goToGlossaryPage(i));
                el.append(button);
            }
        }

        /** @param {number} page */
        function goToGlossaryPage(page) {
            glossaryPage = page;
            renderGlossary(glossaryTerms);
        }

        /** @param {string} id */
        function startEditGlossaryTerm(id) {
            const term = glossaryTerms.find(x => String(x.id) === String(id));
            if (!term) return;
            if (mutationBlocked() || !lifetime.current()) return;
            draftBase = structuredClone(client.snapshot()); draftId = id;
            editingGlossaryId = id;
            ++formGeneration;
            field('gls-term').value = term.term; field('gls-trans').value = term.translation || ''; field('gls-notes').value = term.notes || '';
            renderFormMode();field('gls-term').focus();
        }

        function cancelEditGlossaryTerm() {
            if (saving || !lifetime.current()) return;
            ++formGeneration;
            draftBase = null; draftId = null;
            editingGlossaryId = null;
            ['gls-term', 'gls-trans', 'gls-notes'].forEach(id => field(id).value = '');
            renderFormMode();
        }

        /** @param {boolean} value */
        function busy(value) {
            saving = value;
            if (!lifetime.current()) return;
            ['gls-term','gls-trans','gls-notes','gls-submit-btn','gls-cancel-edit-btn','gls-import-btn','gls-import-file','gls-empty-add-btn','gls-empty-import-btn'].forEach(id => {const control=element(id);if (control instanceof window.HTMLInputElement || control instanceof window.HTMLTextAreaElement || control instanceof window.HTMLButtonElement) control.disabled = mutationBlocked();});
            const transferOpener=document.getElementById('gls-open-import-btn');if(transferOpener instanceof window.HTMLButtonElement)transferOpener.disabled=mutationBlocked();
            updateSelection();
            const retry=document.getElementById('gls-retry-save-btn');if(retry instanceof window.HTMLButtonElement){retry.disabled=!canWrite() || saving || readingFile || reloadingImport;if(importIntent)retry.hidden=!canWrite() || !importResult;}
            const reload=document.getElementById('gls-import-reload-btn');if(reload instanceof window.HTMLButtonElement){reload.hidden=!canWrite() || !importIntent || !importResult;reload.disabled=!canWrite() || saving || reloadingImport;}
            const status=document.getElementById('gls-transfer-status');
            if(status){
                const key=readingFile?'glossary.readingFile':importIntent?(importResult && !importResult.success && importResult.code==='conflict'?'glossary.importConflict':'glossary.importPending'):null;
                if(key)window.ScriptNekoWorkspaceI18n.label(status,key,'text',{count:importIntent?.terms.length || 0});
                else {status.textContent='';status.removeAttribute('data-i18n');status.removeAttribute('data-i18n-values');}
            }
        }
        function mutationBlocked() {return !canWrite() || saving || readingFile || reloadingImport || !!importIntent;}
        async function submitGlossaryTerm() {
            if (mutationBlocked() || !lifetime.current()) return;
            const term = field('gls-term').value.trim(), translation = field('gls-trans').value.trim(), notes = field('gls-notes').value.trim();
            if (!term) { toast(t('editor.termRequired'), 'err'); return; }
            draftBase ||= structuredClone(client.snapshot());
            if (!draftBase) { toast(t('glossary.loadFirst'), 'err'); return; }
            draftId ||= ports.operationId();
            const row = {id:draftId, term, translation, notes};
            const terms = editingGlossaryId ? draftBase.terms.map(item => item.id === editingGlossaryId ? row : item) : [...draftBase.terms, row];
            await write({kind:'submit',id:draftId,wasEditing:!!editingGlossaryId,form:formGeneration,promise:client.save(terms,draftBase)});
        }
        /** @param {Write} command */
        async function write(command) {
            pendingDeletion=null;
            const current=lifetime.ticket();busy(true);++readGeneration;pendingWrite=command;
            // The command supersedes any read; its ignored late response cannot settle view indicators.
            element('glossary-list').setAttribute('aria-busy','false');
            element('gls-list-status').textContent='';element('gls-list-status').removeAttribute('data-i18n');
            element('gls-reload-btn').hidden=true;
            inlineReadState='ready';renderInlineBrowser();
            command.promise=command.promise.catch(()=>/** @type {import('../docs/editor-glossary.d.ts').GlossaryResult} */ ({success:false,uncertain:true,error:t('common.networkError')}))
                .then(result=>{command.result=result;saving=false;pendingWrite=null;outcome=command;return result;});
            const result=await command.promise;
            if(current())finish(command,result);
        }
        /** @param {Write} command @param {import('../docs/editor-glossary.d.ts').GlossaryResult} result */
        function finish(command,result) {
            if(!lifetime.current())return;
            if(outcome===command)outcome=null;
            if(command.kind==='import') {
                importResult=result;
                if(result.success){importIntent=null;importResult=null;}
            }
            busy(false);
            const retry=document.getElementById('gls-retry-save-btn');
            if(retry)retry.hidden=result.success || (!result.uncertain && !(command.kind==='import' && importIntent));
            if (result.success) {
                if (command.kind==='bulk') selectedTerms.clear();
                if(command.form===formGeneration && (command.kind==='submit' || editingGlossaryId===command.id))cancelEditGlossaryTerm();
                publish(result);
                toast(t(command.kind==='delete' || command.kind==='bulk' ? 'editor.termDeleted' : command.wasEditing ? 'editor.termUpdated' : 'editor.termSaved'),'ok');
            } else {
                toast(result.error || t('common.error'), 'err');
                if (result.code === 'conflict' && command.kind!=='import') {
                    // Keep the draft; explicit reopen/reselection is required to rebase it.
                    const reload = document.createElement('button'); reload.type = 'button'; reload.textContent = t('glossary.reloadRetry');
                    const ticket=lifetime.ticket(), form=formGeneration;
                    click(reload, () => {void (async () => {
                        const current = await loadGlossary();
                        if (!ticket() || form!==formGeneration || !current?.success) return;
                        if (editingGlossaryId && !current.terms.some(row => row.id === editingGlossaryId)) {
                            toast(t('glossary.deletedDraft'), 'err'); return;
                        }
                        draftBase = structuredClone(current); reload.remove();
                    })();});
                    element('glossary-list').prepend(reload);
                }
            }
        }

        /** @param {string|null} id */
        async function deleteGlossaryTerms(id) {
            if (pendingDeletion || mutationBlocked() || !lifetime.current()) return;
            const base=client.snapshot(), ids=id===null?new Set(selectedTerms):new Set([id]);
            if (!base || !ids.size || [...ids].some(key=>!glossaryTermsById.has(key))) return;
            const current=lifetime.ticket(), intent={base};
            pendingDeletion=intent;
            try {
                const message=ids.size>1?ui('glossary.deleteConfirm',{count:ids.size}):t('editor.deleteTermConfirm');
                if(!await ports.confirm(message, {tone:'danger',confirmLabel:t('common.delete')}) || !current() || mutationBlocked() || pendingDeletion!==intent || client.snapshot()!==intent.base)return;
                if(id===null && (selectedTerms.size!==ids.size || [...ids].some(key=>!selectedTerms.has(key))))return;
            } finally {
                if(pendingDeletion===intent)pendingDeletion=null;
            }
            await write({kind:id===null?'bulk':'delete',id,wasEditing:false,form:formGeneration,promise:client.save(base.terms.filter(term=>!ids.has(term.id)),base)});
        }
        /** @param {unknown} error @param {string} fallback */
        function transferError(error,fallback) {
            const code=error && typeof error==='object' && 'code' in error?String(error.code):'';
            if(['limit','encoding','empty','format','ambiguous','term','duplicate'].includes(code))return t('glossary.csv.'+code);
            return error instanceof Error?error.message:ui(fallback);
        }
        function exportGlossary() {
            const snapshot=client.snapshot();if(!snapshot){toast(t('glossary.loadFirst'),'err');return;}
            const terms=importIntent?.terms || snapshot.terms;
            const format=element('gls-export-format');
            const csv=format instanceof window.HTMLSelectElement && format.value==='csv';
            try {
                if(csv && !ports.serializeCsv)throw new Error(ui('glossary.csvExportUnavailable'));
                const text=csv && ports.serializeCsv ? ports.serializeCsv(terms.map(row=>({term:row.term,trans:row.translation || ''}))) : JSON.stringify({format:'scriptneko-glossary',version:1,terms},null,2);
                const blob=new Blob([text],{type:csv?'text/csv;charset=utf-8':'application/json;charset=utf-8'});
                const url=window.URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=csv?'glossary.csv':'glossary.json';document.body.append(link);link.click();link.remove();
                const release=lifetime.own(()=>window.URL.revokeObjectURL(url));lifetime.timeout(release,1000);
            } catch(error) {toast(transferError(error,'glossary.exportFailed'),'err');}
        }
        /** @param {File} file */
        async function importGlossary(file) {
            if (!lifetime.current())return;
            if (mutationBlocked()) {toast(ui(importIntent?'glossary.resolveImport':'glossary.importLimit'),'err');return;}
            if (file.size>4*1024*1024) {toast(ui('glossary.importLimit'),'err');return;}
            const snapshot=client.snapshot();if(!snapshot){toast(t('glossary.loadFirst'),'err');return;}
            // The selected mode and original CAS base precede asynchronous file I/O.
            // A concurrent author or a later mode selection cannot change this command.
            const base=structuredClone(snapshot), control=element('gls-import-mode');
            const append=control instanceof window.HTMLSelectElement && control.value==='append';
            const ticket=lifetime.ticket(), generation=++fileGeneration;
            const current=()=>ticket() && generation===fileGeneration;
            readingFile=true;busy(saving);
            try {
                const bytes=await file.arrayBuffer();if(!current())return;
                /** @type {Array<import('../docs/editor-glossary.d.ts').GlossaryTerm>} */ let terms;
                if(file.name.toLocaleLowerCase().endsWith('.csv')) {
                    if(!ports.parseCsv)throw new Error(ui('glossary.csvUnavailable'));
                    terms=ports.parseCsv(bytes).map(row=>({id:ports.operationId(),term:row.term,translation:row.trans,notes:''}));
                } else {
                    const parsed=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
                    if(parsed.format!=='scriptneko-glossary'||parsed.version!==1||!Array.isArray(parsed.terms)||parsed.terms.length>10000)throw new Error(ui('glossary.invalidFile'));
                    terms=parsed.terms.map((/** @type {import('../docs/editor-glossary.d.ts').GlossaryTerm} */ row)=>{
                        if(!row || typeof row.term!=='string'||!row.term.trim()||typeof row.translation!=='string'||typeof row.notes!=='string')throw new Error(ui('glossary.invalidTerm'));
                        return {id:ports.operationId(),term:row.term,translation:row.translation,notes:row.notes};
                    });
                }
                const combined=append?[...base.terms,...terms]:terms;
                if(combined.length>10000)throw new Error(ui('glossary.termLimit'));
                const names=new Set();
                for(const row of combined){if(names.has(row.term))throw new Error(ui('glossary.duplicateTerm'));names.add(row.term);}
                if(!await ports.confirm(ui(append?'glossary.appendConfirm':'glossary.importConfirm',{count:terms.length}))||!current())return;
                closeTransfer('import');
                importIntent=Object.freeze({base:Object.freeze({...base,terms:Object.freeze(base.terms.map(row=>Object.freeze({...row})))}),terms:Object.freeze(combined.map(row=>Object.freeze({...row})))});
                importResult=null;readingFile=false;
                await saveImport();
            } catch(error) {if(current())toast(transferError(error,'glossary.readFailed'),'err');}
            finally {if(current()){readingFile=false;busy(saving);}}
        }
        async function saveImport() {
            if(!importIntent || saving || reloadingImport || !lifetime.current())return;
            await write({kind:'import',id:null,wasEditing:false,form:formGeneration,promise:client.save(importIntent.terms,importIntent.base)});
        }
        async function discardImport() {
            if(!importIntent || saving || reloadingImport || !lifetime.current())return;
            const intent=importIntent, ticket=lifetime.ticket(), generation=fileGeneration;
            if(!await ports.confirm(ui('glossary.discardImportConfirm'))||!ticket()||generation!==fileGeneration||importIntent!==intent||saving||reloadingImport)return;
            reloadingImport=true;busy(false);
            try {
                ++readGeneration;
                const snapshot=await client.read({preservePending:false});
                if(!ticket() || generation!==fileGeneration || importIntent!==intent)return;
                if(!snapshot?.success){toast(ui('glossary.reloadFailed'),'err');return;}
                // The read must succeed before explicitly discarding the original command.
                // A failed/uncertain read leaves its export and exact retry available.
                importIntent=null;importResult=null;
                publish(snapshot);
                const retry=document.getElementById('gls-retry-save-btn');if(retry)retry.hidden=true;
            } finally {reloadingImport=false;busy(saving);}
        }

        // ---- Read-only dialogue resource browser and source highlighting ----

        function inlineMatchingTerms() {
            const search=inlineSearch.trim().toLocaleLowerCase();
            return glossaryTerms.filter(term=>!search || [term.term,term.translation,term.notes]
                .some(value=>(value || '').toLocaleLowerCase().includes(search)));
        }
        /** @param {Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>} term */
        function inlineInDialogue(term) {
            const value=term.term.trim().toLocaleLowerCase();
            return !!value && inlineSourceLower.includes(value);
        }
        function renderInlineStatus() {
            const list=document.getElementById('inline-glossary-list');
            if(list)list.setAttribute('aria-busy',String(inlineReadState==='loading'));
            const status=document.getElementById('inline-glossary-status');
            if(status){
                status.hidden=inlineReadState==='ready';
                if(inlineReadState!=='ready')window.ScriptNekoWorkspaceI18n.label(status,inlineReadState==='error'?'glossary.loadFailed':'glossary.loading','text');
            }
            const retry=document.getElementById('inline-glossary-reload');
            if(retry instanceof window.HTMLButtonElement)retry.hidden=inlineReadState!=='error';
            const empty=document.getElementById('inline-glossary-empty');
            if(empty && inlineReadState!=='ready')empty.hidden=true;
        }
        function renderInlineDetail() {
            const detail=document.getElementById('inline-glossary-detail');
            if(!detail)return;
            const term=glossaryTermsById.get(inlineSelectedId || '');
            detail.hidden=!term;
            if(!term){detail.replaceChildren();delete detail.dataset.inlineGlossaryId;inlineDetailTerm=null;return;}
            const language=document.documentElement.lang;
            if(term===inlineDetailTerm && language===inlineDetailLanguage){
                const marker=detail.querySelector('.igls-match-chip');
                if(marker instanceof window.HTMLElement)marker.hidden=!inlineInDialogue(term);
                return;
            }
            const scroll=detail.dataset.inlineGlossaryId===term.id?detail.scrollTop:0;
            detail.innerHTML=`<header class="igls-detail-header"><h3 class="igls-detail-title">${esc(term.term)}</h3><span class="igls-match-chip" ${inlineInDialogue(term)?'':'hidden'}>${esc(ui('glossary.inlineInDialogue'))}</span></header>
                <dl class="igls-detail-fields">
                    <div><dt>${esc(t('editor.translation'))}</dt><dd>${term.translation?esc(term.translation):`<span class="igls-unset">${esc(t('glossary.translationUnset'))}</span>`}</dd></div>
                    ${term.notes?`<div class="igls-detail-note-field"><dt>${esc(t('editor.notes'))}</dt><dd class="igls-detail-notes">${esc(term.notes)}</dd></div>`:''}
                </dl>`;
            detail.dataset.inlineGlossaryId=term.id;detail.scrollTop=scroll;
            inlineDetailTerm=term;inlineDetailLanguage=language;
        }
        /** Dialogue navigation only updates the current-source markers, never the resource tab or search. */
        function refreshInlineMatches() {
            const list=document.getElementById('inline-glossary-list');
            if(list){
                list.querySelectorAll('[data-inline-glossary-id]').forEach(node=>{
                    if(!(node instanceof window.HTMLElement))return;
                    const term=glossaryTermsById.get(node.dataset.inlineGlossaryId || '');
                    const matched=!!term && inlineInDialogue(term);
                    node.toggleAttribute('data-in-dialogue',matched);
                    const badge=node.querySelector('.igls-match-chip');if(badge instanceof window.HTMLElement)badge.hidden=!matched;
                });
            }
            renderInlineDetail();
        }
        /** @param {boolean} [resetScroll] */
        function renderInlineBrowser(resetScroll=false) {
            if(!lifetime.current())return;
            const list=document.getElementById('inline-glossary-list');if(!list)return;
            const terms=inlineMatchingTerms(), totalPages=Math.ceil(terms.length/INLINE_PAGE_SIZE);
            inlinePage=Math.max(0,Math.min(inlinePage,Math.max(0,totalPages-1)));
            const selectedIndex=terms.findIndex(term=>term.id===inlineSelectedId);
            if(selectedIndex>=0)inlinePage=Math.floor(selectedIndex/INLINE_PAGE_SIZE);
            else inlineSelectedId=terms[inlinePage*INLINE_PAGE_SIZE]?.id || null;
            const scroll=resetScroll?0:list.scrollTop;
            const focused=document.activeElement instanceof window.HTMLElement && list.contains(document.activeElement)?document.activeElement.dataset.inlineGlossaryId:null;
            list.innerHTML=terms.slice(inlinePage*INLINE_PAGE_SIZE,(inlinePage+1)*INLINE_PAGE_SIZE).map(term=>`
                <div class="igls-list-row" role="listitem"><button type="button" class="igls-item" data-inline-glossary-id="${esc(term.id)}" aria-pressed="${term.id===inlineSelectedId}" aria-controls="inline-glossary-detail">
                    <span class="igls-item-copy"><span class="igls-term">${esc(term.term)}</span><span class="igls-trans">${esc(term.translation || t('glossary.translationUnset'))}</span></span>
                    <span class="igls-match-chip" hidden>${esc(ui('glossary.inlineInDialogue'))}</span>
                    <svg class="igls-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
                </button></div>`).join('');
            list.scrollTop=scroll;
            if(focused)list.querySelectorAll('[data-inline-glossary-id]').forEach(node=>{if(node instanceof window.HTMLElement && node.dataset.inlineGlossaryId===focused)node.focus({preventScroll:true});});
            const empty=document.getElementById('inline-glossary-empty');
            if(empty){empty.hidden=!!terms.length || inlineReadState!=='ready';window.ScriptNekoWorkspaceI18n.label(empty,inlineSearch.trim()?'glossary.inlineNoResults':'glossary.inlineEmpty','text');}
            const count=document.getElementById('inline-glossary-summary');
            if(count)window.ScriptNekoWorkspaceI18n.label(count,inlineSearch.trim()?'glossary.inlineFilteredCount':'glossary.inlineCount','text',{count:terms.length,total:glossaryTerms.length});
            const badge=document.getElementById('glossary-count');if(badge){badge.textContent=String(glossaryTerms.length);badge.style.display=glossaryTerms.length?'':'none';}
            const pagination=document.getElementById('inline-glossary-pagination');if(pagination)pagination.hidden=totalPages<=1;
            const previous=document.getElementById('inline-glossary-prev');if(previous instanceof window.HTMLButtonElement)previous.disabled=inlinePage===0;
            const next=document.getElementById('inline-glossary-next');if(next instanceof window.HTMLButtonElement)next.disabled=inlinePage>=totalPages-1;
            const page=document.getElementById('inline-glossary-page');if(page)window.ScriptNekoWorkspaceI18n.label(page,'glossary.inlinePage','text',{page:inlinePage+1,total:Math.max(1,totalPages)});
            renderInlineStatus();refreshInlineMatches();
        }
        /** @param {string} sourceText */
        function renderInlineGlossary(sourceText) {
            if(!lifetime.current())return;
            inlineSourceLower=sourceText.toLocaleLowerCase();
            refreshInlineMatches();
        }

        /** @param {ReadonlyArray<Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>} terms */
        function buildGlossaryRegex(terms) {
            const escaped = terms
                .map(t => (t.term || '').trim())
                .filter(Boolean)
                .sort((a, b) => b.length - a.length)
                .map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
            return escaped.length ? new RegExp('(' + escaped.join('|') + ')', 'gi') : null;
        }

        /** @param {string} text */
        function highlightGlossary(text) {
            if (!text) return '';
            if (!glossaryRegex) return esc(text);
            const byTerm = new Map(glossaryTerms.map(term=>[(term.term || '').toLowerCase(),term]));

            let out = '';
            let lastIndex = 0;
            glossaryRegex.lastIndex = 0;
            let m;
            while ((m = glossaryRegex.exec(text)) !== null) {
                const info = byTerm.get(m[0].toLowerCase());
                if (!info) continue;
                out += esc(text.slice(lastIndex, m.index));
                out += `<span class="gls-hl" data-term="${esc(info.term)}" data-translation="${esc(info.translation || '')}" data-notes="${esc(info.notes || '')}">${esc(m[0])}</span>`;
                lastIndex = m.index + m[0].length;
                if (m[0].length === 0) glossaryRegex.lastIndex++;   // guard against zero-length matches
            }
            out += esc(text.slice(lastIndex));
            return out;
        }

        /** @type {HTMLElement|null} */ let transferLauncher=null;
        /** @param {'import'|'export'} kind */
        function openTransfer(kind){
            if(!canWrite() || !lifetime.current() || (kind==='import' && mutationBlocked()))return;
            const panel=document.getElementById('gls-'+kind+'-dialog');if(!panel)return;
            transferLauncher=document.activeElement instanceof window.HTMLElement?document.activeElement:null;
            panel.style.display='flex';panel.querySelector('select')?.focus({preventScroll:true});
        }
        /** @param {'import'|'export'} kind */
        function closeTransfer(kind){
            const panel=document.getElementById('gls-'+kind+'-dialog');if(!panel)return;
            panel.style.display='none';
            if(transferLauncher?.isConnected)transferLauncher.focus({preventScroll:true});transferLauncher=null;
        }

        function mount() {
            if (mounted || !lifetime.current()) return;
            mounted=true; const current=lifetime.ticket(); lifetime.own(()=>{mounted=false;});
            renderFormMode();
            for(const kind of /** @type {Array<'import'|'export'>} */(['import','export'])){
                const opener=document.getElementById('gls-open-'+kind+'-btn'),panel=document.getElementById('gls-'+kind+'-dialog');
                if(opener)lifetime.listen(opener,'click',()=>openTransfer(kind));
                if(panel){
                    lifetime.listen(panel,'click',event=>{if(event.target===panel || event.target instanceof window.Element && event.target.closest('[data-gls-close-transfer]'))closeTransfer(kind);});
                    lifetime.listen(panel,'keydown',event=>{if(event instanceof window.KeyboardEvent && event.key==='Escape'){event.preventDefault();event.stopPropagation();closeTransfer(kind);}});
                    lifetime.own(()=>{panel.style.display='none';transferLauncher=null;});
                }
            }
            lifetime.listen(document,'i18n:changed',()=>{if(current()){inlineDetailLanguage='';renderFormMode();renderGlossary(glossaryTerms);renderInlineBrowser();busy(saving);}});
            const inlineField=document.getElementById('inline-glossary-search');
            if(inlineField instanceof window.HTMLInputElement){
                inlineField.value=inlineSearch;
                lifetime.listen(inlineField,'input',()=>{if(current()){inlineSearch=inlineField.value;inlinePage=0;inlineSelectedId=null;renderInlineBrowser(true);}});
            }
            const inlineList=document.getElementById('inline-glossary-list');
            if(inlineList)lifetime.listen(inlineList,'click',event=>{
                const target=event.target instanceof window.Element?event.target.closest('[data-inline-glossary-id]'):null;
                if(!current() || !(target instanceof window.HTMLElement) || !inlineList.contains(target))return;
                const id=target.dataset.inlineGlossaryId || '';
                if(!inlineMatchingTerms().some(term=>term.id===id))return;
                inlineSelectedId=id;
                inlineList.querySelectorAll('[data-inline-glossary-id]').forEach(node=>{if(node instanceof window.HTMLElement)node.setAttribute('aria-pressed',String(node.dataset.inlineGlossaryId===id));});
                renderInlineDetail();
            });
            const inlinePrevious=document.getElementById('inline-glossary-prev'), inlineNext=document.getElementById('inline-glossary-next'), inlineRetry=document.getElementById('inline-glossary-reload');
            if(inlinePrevious)lifetime.listen(inlinePrevious,'click',()=>{if(current() && inlinePage>0){inlinePage--;inlineSelectedId=null;renderInlineBrowser(true);}});
            if(inlineNext)lifetime.listen(inlineNext,'click',()=>{if(current() && (inlinePage+1)*INLINE_PAGE_SIZE<inlineMatchingTerms().length){inlinePage++;inlineSelectedId=null;renderInlineBrowser(true);}});
            if(inlineRetry)lifetime.listen(inlineRetry,'click',()=>{if(current())void loadGlossary(true);});
            renderInlineBrowser();
            lifetime.listen(element('gls-form'),'submit',event=>{event.preventDefault();if(current())void submitGlossaryTerm();});
            lifetime.listen(element('gls-cancel-edit-btn'),'click',cancelEditGlossaryTerm);
            lifetime.listen(element('gls-empty-add-btn'),'click',()=>{if(!mutationBlocked())field('gls-term').focus();});
            lifetime.listen(element('gls-clear-search-btn'),'click',()=>{glossarySearch='';field('gls-search').value='';glossaryPage=0;renderGlossary(glossaryTerms);field('gls-search').focus();});
            lifetime.listen(element('gls-reload-btn'),'click',()=>void loadGlossary(true));
            lifetime.listen(element('gls-select-all'),'change',()=>{
                if(!current()||mutationBlocked())return;
                const selected=/** @type {HTMLInputElement} */(element('gls-select-all')).checked;
                for(const term of matchingTerms())if(selected)selectedTerms.add(term.id);else selectedTerms.delete(term.id);
                updateSelection();
            });
            lifetime.listen(element('gls-sort'),'change',()=>{
                const value=/** @type {HTMLSelectElement} */(element('gls-sort')).value;
                if(['newest','stored','az','za'].includes(value)){glossarySort=/** @type {typeof glossarySort} */(value);glossaryPage=0;renderGlossary(glossaryTerms);}
            });
            const search=document.getElementById('gls-search');
            if(search instanceof window.HTMLInputElement)lifetime.listen(search,'input',()=>{glossarySearch=search.value.trim().toLocaleLowerCase();glossaryPage=0;renderGlossary(glossaryTerms);});
            const bulk=document.getElementById('gls-bulk-delete-btn');if(bulk)lifetime.listen(bulk,'click',()=>void deleteGlossaryTerms(null));
            const exportButton=document.getElementById('gls-export-btn');if(exportButton)lifetime.listen(exportButton,'click',()=>{exportGlossary();closeTransfer('export');});
            const retry=document.getElementById('gls-retry-save-btn');if(retry)lifetime.listen(retry,'click',()=>{if(!canWrite() || saving || readingFile || reloadingImport)return;if(importIntent)void saveImport();else if(client.retry)void write({kind:'retry',id:null,wasEditing:false,form:formGeneration,promise:client.retry()});});
            const reload=document.getElementById('gls-import-reload-btn');if(reload)lifetime.listen(reload,'click',()=>void discardImport());
            const importFile=document.getElementById('gls-import-file'),importButton=document.getElementById('gls-import-btn');
            if(importFile instanceof window.HTMLInputElement){
                if(importButton)lifetime.listen(importButton,'click',()=>importFile.click());
                lifetime.listen(element('gls-empty-import-btn'),'click',()=>{if(!mutationBlocked())openTransfer('import');});
                lifetime.listen(importFile,'change',()=>{const file=importFile.files?.[0];importFile.value='';if(file)void importGlossary(file);});
            }
            const src = document.getElementById('src-ta');
            const tip = document.getElementById('gls-tooltip');
            if (!src || !tip) return;
            lifetime.own(()=>{tip.style.display='none';});
            lifetime.listen(src,'mouseover', e => {
                const target=e.target instanceof window.Element ? e.target.closest('.gls-hl') : null;
                if (!current() || !(target instanceof window.HTMLElement)) return;
                const translation = target.dataset.translation, notes = target.dataset.notes;
                tip.innerHTML = `<strong>${esc(target.dataset.term || '')}</strong>${translation ? esc(translation) : `<em>${esc(t('glossary.translationUnset'))}</em>`}${notes ? `<div class="gls-tooltip-notes">${esc(notes)}</div>` : ''}`;
                tip.style.display = 'block';
            });
            lifetime.listen(src,'mousemove', event => {
                if (!current() || tip.style.display !== 'block') return;
                const e=/** @type {MouseEvent} */ (event);
                tip.style.left = Math.min(e.clientX + 14, window.innerWidth - 280) + 'px';tip.style.top = (e.clientY + 14) + 'px';
            });
            lifetime.listen(src,'mouseout', e => {
                if (current() && e.target instanceof window.Element && e.target.closest('.gls-hl')) tip.style.display = 'none';
            });
        }
        function suspend() {++readGeneration;invalidateFileRead();lifetime.suspend();}
        function resume() {
            if(lifetime.current())return;lifetime.resume();mount();busy(saving);renderGlossary(glossaryTerms);
            const current=lifetime.ticket(), command=pendingWrite;
            if(command)void command.promise.then(result=>{if(current()){finish(command,result);void loadGlossary(true);}});
            else {if(outcome?.result)finish(outcome,outcome.result);void loadGlossary(true);}
        }
        function dispose() {++readGeneration;invalidateFileRead();lifetime.dispose();releaseView();}
        mount();
        return Object.freeze({
            openGlossary, closeGlossary, loadGlossary, cancelEditGlossaryTerm,
            submitGlossaryTerm, renderInlineGlossary, highlightGlossary,suspend,resume,dispose
        });
    }
    Object.assign(root,{ScriptNekoGlossary:create});
})(globalThis);
