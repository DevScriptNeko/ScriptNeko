/* File catalogue, filters and list resources have one owner. Selection consumes immutable snapshots. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-files.d.ts').EditorFile} File */
    /** @param {import('../docs/editor-files.d.ts').FilePorts} ports
     * @returns {import('../docs/editor-files.d.ts').FileController} */
    function create(ports) {
        const {document, t, esc} = ports;
        const lifetime = ports.createLifetime();
        const list = (() => {
            const control = document.getElementById('file-list');
            if (!control) throw new Error('Missing file catalogue control');
            return control;
        })();
        /** @type {ReadonlyArray<Readonly<File>>} */
        let _allFiles = [];
        /** @type {ReadonlyArray<Readonly<File>>} */
        let renderedFiles = [];
        let filesRequest = 0, fileCatalogAvailable = false;
        /** @type {Promise<import('../docs/editor-files.d.ts').FileResult|null>|null} */
        let latestRead = null;
        /** @type {import('../docs/editor-files.d.ts').FileStatusFilter} */
        let _statusFilter = 'all';
        let _mineOnly = false;
        const statusLabels = {all:'editor.psAll', untranslated:'editor.psUntranslated',
            translated:'editor.psTranslated', edited:'editor.psEdited', approved:'editor.psApproved'};
        const search = /** @type {HTMLInputElement|null} */(document.getElementById('editor-file-search'));
        const statusSelect = /** @type {HTMLSelectElement|null} */(document.getElementById('editor-file-status'));
        let controlsMounted = false;
        function mountControls() {
            if (controlsMounted || !lifetime.current()) return;
            controlsMounted = true; lifetime.own(() => { controlsMounted = false; });
            if (search) lifetime.listen(search, 'input', applyFileFilter);
            if (statusSelect) lifetime.listen(statusSelect, 'change', () => setStatusFilter(statusSelect.value));
            lifetime.listen(document, 'i18n:changed', () => {
                updateStatusCounts(_allFiles);
                // A locale change also affects progress and accessible labels.
                renderedFiles = [];
                if (fileCatalogAvailable) applyFileFilter();
            });
            updateStatusCounts(_allFiles);
        }
        mountControls();

        function loadFiles() {
            latestRead=readFiles();
            return latestRead;
        }
        /** @returns {Promise<import('../docs/editor-files.d.ts').FileResult|null>} */
        async function readFiles() {
            if (!lifetime.current()) return {success:false, code:'cancelled'};
            const current = lifetime.ticket();
            const request = ++filesRequest;
            let r = await ports.readCatalog();
            if (!current()) return {success:false, code:'cancelled'};
            // Callers must observe the already-newest read. Returning null made
            // concurrent startup/retry loops supersede one another indefinitely.
            if (request !== filesRequest) return latestRead;
            if (r.success && !Array.isArray(r.files)) r = {success:false, error:t('editor.invalidFileCatalogue')};
            fileCatalogAvailable = r.success && Array.isArray(r.files);
            let status = document.getElementById('file-list-status');
            if (!status) {
                status = document.createElement('div'); status.id = 'file-list-status'; status.setAttribute('role','status');
                status.tabIndex = -1; status.setAttribute('aria-label', t('editor.files'));
                list.before(status);
            }
            // A background refresh may replace the retry button too. Preserve focus
            // only when it is still inside the status, never after the user moved away.
            if (status.contains(document.activeElement)) status.focus({preventScroll:true});
            list.removeAttribute('aria-busy');
            status.replaceChildren();
            if (!r.success) {
                if (!_allFiles.length) list.replaceChildren();
                status.append(document.createTextNode(t('editor.filesLoadFailed')));
                const retry = document.createElement('button'); retry.className = 'btn-editor'; retry.textContent = t('editor.groupRetry');
                retry.onclick = async () => {
                    if (!current()) return;
                    status.focus({preventScroll:true});
                    retry.disabled = true;
                    let result;
                    do { result = await loadFiles(); } while (result === null);
                    if (result?.success && current()) await ports.resumeStartup();
                };
                status.append(retry);
                if (r.error && r.error !== t('editor.filesLoadFailed')) {
                    const details = document.createElement('details');
                    const summary = document.createElement('summary');
                    summary.textContent = t('editor.fileFailureDetails');
                    details.append(summary, document.createTextNode(r.error));
                    status.append(details);
                }
                return r;
            }
            _allFiles = Object.freeze((r.files || []).map(file => Object.freeze({...file,
                assigned_to:file.assigned_to ? Object.freeze({...file.assigned_to}) : null})));
            ports.acceptSelectedWorkflow(_allFiles.find(file => file.file_key === ports.selectedFileKey()));
            updateStatusCounts(_allFiles);
            applyFileFilter();
            return r;
        }

        /** @param {ReadonlyArray<Readonly<File>>} files */
        function updateStatusCounts(files) {
            /** @type {Record<string, number>} */
            const counts = {all:files.length, untranslated:0, translated:0, edited:0, approved:0};
            files.forEach(f => { const ps = f.pipeline_status || 'untranslated'; if (counts[ps] !== undefined) counts[ps]++; });
            const total = document.getElementById('editor-file-total');
            if (total) total.textContent = String(files.length);
            if (!statusSelect) return;
            for (const option of statusSelect.options) {
                const status = /** @type {import('../docs/editor-files.d.ts').FileStatusFilter} */(option.value);
                if (!Object.hasOwn(statusLabels, status)) continue;
                const label = t(statusLabels[status]);
                option.textContent = status === 'all' ? label : `${label} (${counts[status]})`;
                option.title = `${label} (${counts[status]})`;
            }
            syncStatusSelect();
        }

        function syncStatusSelect() {
            if (!statusSelect) return;
            statusSelect.value = _statusFilter;
            statusSelect.title = statusSelect.selectedOptions[0]?.title || t(statusLabels[_statusFilter]);
        }

        function applyFileFilter() {
            if (!lifetime.current()) return;
            let files = _allFiles;
            if (_statusFilter !== 'all') files = files.filter(f => (f.pipeline_status || 'untranslated') === _statusFilter);
            if (_mineOnly && ports.currentUserName()) files = files.filter(f => f.assigned_to?.username === ports.currentUserName());
            if (ports.advancedFileKeys() !== null) files = files.filter(f => ports.advancedFileKeys()?.has(f.file_key));
            const query=search?.value.trim().toLocaleLowerCase() || '';
            if(query)files=files.filter(file=>file.file_key.toLocaleLowerCase().includes(query));
            renderFileList(files);
        }

        /** @param {string} status */
        function setStatusFilter(status) {
            if (!lifetime.current() || !Object.hasOwn(statusLabels, status)) return;
            _statusFilter = /** @type {import('../docs/editor-files.d.ts').FileStatusFilter} */(status);
            syncStatusSelect();
            applyFileFilter();
        }

        function toggleMine() {
            if (!lifetime.current()) return;
            _mineOnly = !_mineOnly;
            applyFileFilter();
        }

        // Selection is already known locally. Preserve the rows and focus instead
        // of waiting for a catalogue request or rebuilding the entire list.
        function selectionChanged() {
            if (!lifetime.current()) return;
            const selected = ports.selectedFileKey();
            for (const row of document.querySelectorAll('#editor-files .file-item[data-file-key]')) {
                const active = row.getAttribute('data-file-key') === selected;
                row.classList.toggle('active', active);
                if (row.getAttribute('aria-pressed') !== String(active)) row.setAttribute('aria-pressed', String(active));
            }
            ports.refreshPresence();
        }

        /** @param {ReadonlyArray<Readonly<File>>} files */
        function renderFileList(files) {
            if (!lifetime.current()) return;
            const current = lifetime.ticket();
            const el = list;
            const focusedControl = el.contains(document.activeElement) && document.activeElement?.matches('.file-item, .fl-menu-btn')
                ? document.activeElement?.id : null;
            if (!files.length) {
                renderedFiles = [];
                el.innerHTML = `<div class="ed-empty" style="padding:16px 10px;color:var(--muted);font-size:12px">${esc(t(fileCatalogAvailable && !_allFiles.length ? 'v3.translator.empty' : 'editor.noMatchingFiles'))}</div>`;
                return;
            }
            // Replacing a button between pointerdown and pointerup loses the
            // click. Reuse an unchanged list, but never retarget an existing
            // button to a different document. Always bind the new revision.
            const sameRows = files.length === renderedFiles.length && el.childElementCount === files.length &&
                files.every((file, index) => {
                    const old = renderedFiles[index];
                    return old.file_key === file.file_key && old.document_id === file.document_id &&
                        old.entry_count === file.entry_count && old.translated_count === file.translated_count &&
                        old.pipeline_status === file.pipeline_status && old.missing === file.missing &&
                        old.has_attachment === file.has_attachment && old.assigned_to?.username === file.assigned_to?.username;
                });
            if (!sameRows) el.innerHTML = files.map(f => {
                const pct = f.entry_count > 0 ? Math.round(f.translated_count / f.entry_count * 100) : 0;
                const isActive = ports.selectedFileKey() === f.file_key;
                const name = f.file_key.split('/').pop() || f.file_key;
                const ps = ['untranslated','translated','edited','approved'].includes(f.pipeline_status) ? f.pipeline_status : 'untranslated';
                const progress = `${t(statusLabels[ps])}: ${f.translated_count}/${f.entry_count} (${pct}%)`
                    + (f.entry_count > 0 ? '' : `, ${t('editor.notSynced')}`);
                const missing = f.missing ? ' style="opacity:.5"' : '';
                const assignee = f.assigned_to ? `<span class="fl-assignee" title="${esc(f.assigned_to.username)}">${esc(f.assigned_to.username.slice(0,3).toUpperCase())}</span>` : '';
                const triggerId = ports.assignmentControlId(f.file_key);
                const menuBtn = ports.isAdmin ? `<button type="button" class="fl-menu-btn" id="${esc(triggerId)}"
                    aria-label="${esc(t('editor.fileAssignment') + ': ' + f.file_key)}" aria-controls="assign-dropdown"
                    aria-expanded="${triggerId === ports.assignmentTriggerId()}">⋯</button>` : '';
                const attachIcon = f.has_attachment ? `<span class="fl-attach-icon" title="${esc(t('editor.hasAttachments'))}">🖼️</span>` : '';
                return `<div class="file-item ${isActive ? 'active' : ''}"${missing}
                     id="${esc('file-select-' + encodeURIComponent(f.file_key))}" role="button" tabindex="0"
                     aria-label="${esc(f.file_key)}" aria-description="${esc(progress)}" aria-pressed="${isActive}"
                     title="${esc(f.file_key + '\n' + progress)}"
                     data-file-key="${esc(f.file_key)}">
                    <div class="file-name">
                        <span class="fl-done-dot ps-${ps}" aria-hidden="true"></span>
                        <svg class="fl-file-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" aria-hidden="true" focusable="false"><path d="M9.5 1.75H4.25a1 1 0 0 0-1 1v10.5a1 1 0 0 0 1 1h7.5a1 1 0 0 0 1-1v-8.5L9.5 1.75Z"/><path d="M9.25 1.75v3.5h3.5M5.5 8h5M5.5 10.5h3.5"/></svg>
                        <span class="fl-file-label">${esc(name)}</span>
                        ${assignee}
                        ${attachIcon}
                        <span class="fl-presence"></span>
                        <span class="fl-entry-count">${f.entry_count}</span>
                        ${menuBtn}
                    </div>
                </div>`;
            }).join('');
            renderedFiles = files;
            el.querySelectorAll('.file-item').forEach((row, index) => {
                if (!(row instanceof HTMLElement)) return;
                const file = files[index];
                row.onclick = () => { if (current()) void ports.select(file); };
                const menu = row.querySelector('.fl-menu-btn');
                if (menu instanceof HTMLElement) menu.onclick = event => { if (current()) ports.assign(event, file.file_key); };
            });
            if (sameRows) {
                selectionChanged();
                return;
            }
            ports.refreshPresence();
            if (focusedControl) document.getElementById(focusedControl)?.focus({preventScroll:true});
        }

        return Object.freeze({refresh: loadFiles, filter: applyFileFilter, selectionChanged, setStatus: setStatusFilter,
            toggleMine, mineOnly: () => _mineOnly, available: () => fileCatalogAvailable,
            snapshot: () => _allFiles,
            /** @param {string} fileKey */
            find: fileKey => _allFiles.find(file => file.file_key === fileKey),
            suspend() { ++filesRequest; renderedFiles = []; lifetime.suspend(); },
            resume() { lifetime.resume(); mountControls(); if (fileCatalogAvailable) applyFileFilter(); },
            dispose() { ++filesRequest; renderedFiles = []; lifetime.dispose(); }});
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorFiles: api});
})(globalThis);
