/* File groups own list/form generations and attempts; files are immutable inputs. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-file-groups.d.ts').GroupPorts} ports
     * @returns {import('../docs/editor-file-groups.d.ts').GroupController} */
    function create(ports) {
        const {document, t, toast} = ports;
        const lifetime = ports.createLifetime();
        /** @type {import('../docs/editor-file-groups.d.ts').FileGroup[]} */ let allGroups = [];
        let groupsSidebarRequest = 0;
        /** @type {{version:number,id:number|null,revision:number|null,pending:{fingerprint:string,body:Record<string,unknown>}|null,busy:boolean}} */
        let groupsForm = {version:0, id:null, revision:null, pending:null, busy:true};
        /** @type {Set<Promise<import('../docs/editor-file-groups.d.ts').GroupResult>>} */ const inFlight = new Set();
        /** @param {string} id */
        function element(id) { const found = document.getElementById(id); if (!found) throw new Error('Missing file group control: ' + id); return found; }
        /** @param {string} id */
        function field(id) { const found = element(id); if (!(found instanceof HTMLInputElement)) throw new Error('Invalid group field: ' + id); return found; }
        /** @param {string} tag @param {string} [className] @param {string} [text] */
        function groupNode(tag, className = '', text = '') { const el = document.createElement(tag); el.className = className; el.textContent = text; return el; }
        function checkedKeys() { return [...document.querySelectorAll('#group-file-selector input:checked')].flatMap(el => el instanceof HTMLInputElement ? [el.value] : []); }
        /** @param {string[]} keys */
        function checkKeys(keys) { document.querySelectorAll('#group-file-selector input[type=checkbox]').forEach(el => { if (el instanceof HTMLInputElement) el.checked = keys.includes(el.value); }); }
        async function loadGroupsSidebar() {
            if (!lifetime.current()) return;
            const current = lifetime.ticket();
            const request = ++groupsSidebarRequest;
            const [rg, rf] = await Promise.all([ports.request('/file-groups'), ports.readFiles()]);
            if (!current() || request !== groupsSidebarRequest || !rg.success || !rf.success || !Array.isArray(rf.files) || !Array.isArray(rg.groups)) return;
            allGroups = rg.groups || [];
            renderGroupsSidebar(Object.fromEntries(rf.files.map(f => [f.file_key, f])));
        }

        /** @param {Record<string, Readonly<import('../docs/editor-files.d.ts').EditorFile>>} fileMap */
        function renderGroupsSidebar(fileMap = {}) {
            const current = lifetime.ticket();
            const el = element('groups-sidebar');
            const expanded = new Set([...el.querySelectorAll('.group-sidebar-hd.open')].map(hd => hd.id));
            const focusedControl = el.contains(document.activeElement) ? document.activeElement?.id : null;
            const statusLabels = {untranslated:'editor.psUntranslated', translated:'editor.psTranslated',
                edited:'editor.psEdited', approved:'editor.psApproved'};
            el.replaceChildren();
            el.style.display = allGroups.length ? 'block' : 'none';
            allGroups.forEach(g => {
                const keys = g.file_keys || [];
                const available = keys.map(key => fileMap[key]).filter(Boolean);
                const total = available.reduce((n, f) => n + (f.entry_count || 0), 0);
                const translated = available.reduce((n, f) => n + (f.translated_count || 0), 0);
                const item = groupNode('div', 'group-sidebar-item');
                const hd = groupNode('div', 'group-sidebar-hd');
                hd.id = `ghd-${g.id}`;
                hd.tabIndex = 0;
                hd.setAttribute('role', 'button');
                hd.setAttribute('aria-controls', `gfiles-${g.id}`);
                hd.setAttribute('aria-expanded', String(expanded.has(hd.id)));
                hd.onclick = () => { if (current()) toggleGroupSidebar(g.id); };
                hd.append(groupNode('span', 'g-chevron', '▶'), groupNode('span', 'g-name', g.group_name),
                    groupNode('span', 'g-count', `${total ? Math.round(translated / total * 100) : 0}%`));
                const files = groupNode('div', 'group-sidebar-files');
                files.id = `gfiles-${g.id}`;
                hd.classList.toggle('open', expanded.has(hd.id));
                files.classList.toggle('open', expanded.has(hd.id));
                keys.forEach(key => {
                    /** @type {Readonly<import('../docs/editor-files.d.ts').EditorFile>} */
                    const file = Object.hasOwn(fileMap, key) ? fileMap[key] : {file_key: key, entry_count: 0,
                        translated_count: 0, document_id:null, workflow_revision:0, assigned_to:null, pipeline_status: 'untranslated', missing: true};
                    const row = groupNode('div', 'file-item');
                    row.id = `group-file-select-${g.id}-${encodeURIComponent(key)}`;
                    row.tabIndex = 0;
                    row.setAttribute('role', 'button');
                    row.setAttribute('aria-label', key);
                    row.setAttribute('data-file-key', key);
                    if (file.missing) row.style.opacity = '.5';
                    row.onclick = () => { if (current()) void ports.selectFile(file); };
                    const name = groupNode('div', 'file-name');
                    const status = ['untranslated','translated','edited','approved'].includes(file.pipeline_status)
                        ? file.pipeline_status : 'untranslated';
                    const pct = file.entry_count > 0 ? Math.round(file.translated_count / file.entry_count * 100) : 0;
                    const progress = `${t(statusLabels[status])}: ${file.translated_count}/${file.entry_count} (${pct}%)`
                        + (file.entry_count > 0 ? '' : `, ${t('editor.notSynced')}`);
                    row.title = `${key}\n${progress}`;
                    row.setAttribute('aria-description', progress);
                    const dot = groupNode('span', `fl-done-dot ps-${status}`);
                    dot.setAttribute('aria-hidden', 'true');
                    const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
                    icon.setAttribute('class', 'fl-file-icon');
                    icon.setAttribute('viewBox', '0 0 16 16');
                    icon.setAttribute('fill', 'none');
                    icon.setAttribute('stroke', 'currentColor');
                    icon.setAttribute('stroke-width', '1.25');
                    icon.setAttribute('aria-hidden', 'true');
                    icon.setAttribute('focusable', 'false');
                    icon.innerHTML = '<path d="M9.5 1.75H4.25a1 1 0 0 0-1 1v10.5a1 1 0 0 0 1 1h7.5a1 1 0 0 0 1-1v-8.5L9.5 1.75Z"/><path d="M9.25 1.75v3.5h3.5M5.5 8h5M5.5 10.5h3.5"/>';
                    name.append(dot, icon, groupNode('span', 'fl-file-label', key.split('/').pop() || key),
                        groupNode('span', 'fl-entry-count', String(file.entry_count)));
                    row.append(name);
                    files.append(row);
                });
                item.append(hd, files);
                el.append(item);
            });
            if (focusedControl) document.getElementById(focusedControl)?.focus({preventScroll:true});
        }

        /** @param {number} id */
        function toggleGroupSidebar(id) {
            const hd = document.getElementById(`ghd-${id}`);
            const files = document.getElementById(`gfiles-${id}`);
            if (!hd || !files) return;
            const open = hd.classList.toggle('open');
            files.classList.toggle('open', open);
            hd.setAttribute('aria-expanded', String(open));
        }

        /** @param {boolean} busy */
        function groupsBusy(busy) {
            groupsForm.busy = busy;
            document.querySelectorAll('#settings-pane-groups input, #settings-pane-groups button').forEach(el => { if (el instanceof HTMLInputElement || el instanceof HTMLButtonElement) el.disabled = busy; });
            element('settings-pane-groups').setAttribute('aria-busy', String(busy));
        }

        /** @param {boolean} editing */
        function groupEditMode(editing) {
            const pane = element('settings-pane-groups');
            // Older compatible themes need no new required DOM IDs.
            let cancel = document.getElementById('group-cancel-edit');
            if (!cancel) {
                cancel = groupNode('button', 'btn-editor', t('common.cancel'));
                cancel.id = 'group-cancel-edit'; cancel.onclick = cancelGroupEdit;
                const save = pane.querySelector('[onclick="ScriptNekoEditor.actions.createGroup()"]');
                if (save) save.after(cancel); else pane.append(cancel);
            }
            cancel.hidden = !editing;
            const title = document.getElementById('group-form-title') || pane.querySelector('.settings-section-title');
            if (title instanceof HTMLElement) {
                title.dataset.i18n = editing ? 'editor.editFileGroup' : 'editor.createGroup';
                title.textContent = t(title.dataset.i18n);
            }
        }

        function invalidateGroupsSettings() {
            if (!lifetime.current() || !document.getElementById('settings-pane-groups')) return;
            groupsForm.version++;
            groupsForm.id = null;
            groupsForm.revision = null;
            groupsForm.pending = null;
            field('new-group-name').value = '';
            groupEditMode(false);
            groupSelectAll(false);
            groupsBusy(true);
        }

        function cancelGroupEdit() {
            if (!lifetime.current()) return;
            if (groupsForm.busy) return;
            groupsForm.id = null;
            groupsForm.revision = null;
            groupsForm.pending = null;
            field('new-group-name').value = '';
            groupEditMode(false);
            groupSelectAll(false);
        }

        async function loadGroupsSettings({preserveInput = false} = {}) {
            if (!lifetime.current() || !document.getElementById('settings-pane-groups')) return;
            const current = lifetime.ticket();
            const form = preserveInput ? {name:field('new-group-name').value, id:groupsForm.id, revision:groupsForm.revision,
                pending:groupsForm.pending, keys:checkedKeys()} : null;
            document.getElementById('group-write-error')?.remove();
            const version = ++groupsForm.version;
            groupsBusy(true);
            const selector = element('group-file-selector');
            const list = element('groups-settings-list');
            list.textContent = t('common.loading');
            /** @type {import('../docs/editor-file-groups.d.ts').FileGroup[]} */ let groups;
            /** @type {Readonly<import('../docs/editor-files.d.ts').EditorFile>[]} */ let files;
            try {
                // Reject as soon as either read fails. A pending paired read must not hide
                // the error; Promise.all still observes its eventual settlement.
                [groups, files] = await Promise.all([
                    ports.request('/file-groups').then(result => {
                        if (!result.success || !Array.isArray(result.groups)) throw new Error(result.error || t('editor.groupLoadError'));
                        return result.groups;
                    }),
                    ports.readFiles().then(result => {
                        if (!result.success || !Array.isArray(result.files)) throw new Error(result.error || t('editor.groupLoadError'));
                        return result.files;
                    })
                ]);
            } catch (error) {
                if (!current() || version !== groupsForm.version) return;
                list.textContent = error instanceof Error ? error.message : t('editor.groupLoadError');
                const retry = groupNode('button', 'btn-editor', t('editor.groupRetry'));
                retry.onclick = () => loadGroupsSettings();
                list.append(retry);
                return;
            }
            if (!current() || version !== groupsForm.version) return;
            // Keep missing members visible: refreshing files must not silently remove assignments.
            const keys = [...new Set([...files.map(f => f.file_key), ...groups.flatMap(g => g.file_keys)])];
            selector.replaceChildren();
            keys.forEach(key => {
                const label = groupNode('label', 'group-file-check');
                const checkbox = document.createElement('input');
                checkbox.type = 'checkbox'; checkbox.value = key;
                label.append(checkbox, groupNode('span', '', key));
                selector.append(label);
            });
            if (!keys.length) selector.textContent = t('editor.groupNoFiles');
            list.replaceChildren();
            groups.forEach(g => {
                const row = groupNode('div', 'group-row');
                row.dataset.groupId = String(g.id);
                const edit = groupNode('button', 'btn-editor', t('common.edit'));
                edit.onclick = () => { if (current()) editGroupPreselect(g.id, g.group_name, g.file_keys, g.revision); };
                const remove = groupNode('button', 'btn-editor', '✕');
                remove.setAttribute('aria-label', `${t('common.delete')}: ${g.group_name}`);
                remove.onclick = () => { if (current()) void deleteGroup(g.id, g.revision); };
                row.append(groupNode('span', 'group-row-name', g.group_name),
                    groupNode('span', 'group-row-count', String(g.file_keys.length)), edit, remove);
                list.append(row);
            });
            if (!groups.length) list.textContent = t('editor.noGroups');
            groupsBusy(false);
            if (form) {
                groupsForm.id = form.id; groupsForm.revision = form.revision; groupsForm.pending = form.pending;
                field('new-group-name').value = form.name; groupEditMode(form.id !== null);
                checkKeys(form.keys); groupsBusy(inFlight.size > 0);
            } else cancelGroupEdit();
        }

        /** @param {boolean} checked */
        function groupSelectAll(checked) {
            if (!lifetime.current()) return;
            if (groupsForm.busy) return;
            document.querySelectorAll('#group-file-selector input[type=checkbox]').forEach(c => { if (c instanceof HTMLInputElement) c.checked = checked; });
        }

        /** @param {number} id @param {string} name @param {string[]} fileKeys @param {number} revision */
        function editGroupPreselect(id, name, fileKeys, revision) {
            if (!lifetime.current()) return;
            if (groupsForm.busy) return;
            groupsForm.id = id;
            groupsForm.revision = revision;
            groupsForm.pending = null;
            field('new-group-name').value = name;
            groupEditMode(true);
            checkKeys(fileKeys);
            field('new-group-name').focus();
        }

        /** @param {string} path @param {string} method @param {Record<string,unknown>} body @param {string} message */
        async function writeFileGroup(path, method, body, message) {
            if (!lifetime.current()) return;
            if (groupsForm.busy) return;
            const current = lifetime.ticket();
            const version = groupsForm.version;
            groupsBusy(true);
            const fingerprint = JSON.stringify([path, method, body]);
            // Keep the exact operation ID when retrying unchanged input after a lost response.
            if (groupsForm.pending?.fingerprint !== fingerprint) {
                groupsForm.pending = {fingerprint, body: {...body, operation_id: ports.operationId()}};
            }
            const command = groupsForm.pending;
            const attempt = ports.request(path, method, command.body);
            inFlight.add(attempt);
            let result;
            try { result = await attempt; }
            finally { inFlight.delete(attempt); }
            if (result.success && groupsForm.pending === command) groupsForm.pending = null;
            // Closing a form doesn't cancel a server write, but its response cannot own a later form.
            if (result.success && lifetime.current()) void loadGroupsSidebar();
            if (!current() || version !== groupsForm.version) return;
            if (result.success) {
                await loadGroupsSettings();
                if (current() && version + 1 === groupsForm.version) toast(message, 'ok');
            } else {
                groupsBusy(false);
                toast(result.error || t('editor.groupLoadError'), 'err');
                document.getElementById('group-write-error')?.remove();
                const status = groupNode('div', '', result.error || t('editor.groupLoadError'));
                status.id = 'group-write-error'; status.setAttribute('role', 'status');
                const reload = groupNode('button', 'btn-editor', t('editor.infoReload'));
                reload.onclick = () => loadGroupsSettings();
                status.append(reload);
                element('groups-settings-list').before(status);
            }
        }

        async function createGroup() {
            if (!lifetime.current()) return;
            if (groupsForm.busy) return;
            const name = field('new-group-name').value.trim();
            if (!name) { toast(t('editor.groupNameRequired'), 'err'); return; }
            const fileKeys = checkedKeys();
            const editing = groupsForm.id !== null;
            await writeFileGroup(editing ? `/file-groups/${groupsForm.id}` : '/file-groups', editing ? 'PUT' : 'POST',
                {name, file_keys: fileKeys, ...(editing ? {revision: groupsForm.revision} : {})}, t('editor.groupSaved'));
        }

        /** @param {number} id @param {number} revision */
        async function deleteGroup(id, revision) {
            if (!lifetime.current()) return;
            await writeFileGroup(`/file-groups/${id}`, 'DELETE', {revision}, t('editor.groupDeleted'));
        }


        return Object.freeze({loadSidebar:loadGroupsSidebar, loadSettings:loadGroupsSettings,
            invalidateSettings:invalidateGroupsSettings, cancelEdit:cancelGroupEdit, selectAll:groupSelectAll, save:createGroup,
            suspend() { ++groupsSidebarRequest; ++groupsForm.version; lifetime.suspend(); },
            resume() {
                lifetime.resume(); void loadGroupsSidebar();
                const pane = document.getElementById('settings-pane-groups');
                if (!pane || !pane.classList.contains('active') || document.getElementById('settings-modal')?.style.display === 'none') return;
                const current = lifetime.ticket();
                void loadGroupsSettings({preserveInput:true});
                const version = groupsForm.version;
                if (inFlight.size) void Promise.allSettled([...inFlight]).then(results => {
                    if (!current() || version !== groupsForm.version) return;
                    const successful = results.every(result => result.status === 'fulfilled' && result.value.success);
                    void loadGroupsSettings({preserveInput:!successful});
                });
            },
            dispose() { ++groupsSidebarRequest; ++groupsForm.version; lifetime.dispose(); }});
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorFileGroups:api});
})(globalThis);
