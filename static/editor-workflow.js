/* Workflow owns revisions and command attempts. Selection and catalogue own their data. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-workflow.d.ts').WorkflowSnapshot} Snapshot */
    /** @typedef {import('../docs/editor-workflow.d.ts').WorkflowResult} Result */
    /** @typedef {import('../docs/editor-files.d.ts').PipelineStatus} Status */
    /** @typedef {{documentId:string|null, body:{status:Status,revision:number,operation_id:string}}} StatusAttempt */
    /** @typedef {{user_id:number|null,revision:number,operation_id:string}} AssignmentAttempt */
    /** @param {import('../docs/editor-workflow.d.ts').WorkflowPorts} ports
     * @returns {import('../docs/editor-workflow.d.ts').WorkflowController} */
    function create(ports) {
        const {document, t, toast} = ports;
        const lifetime = ports.createLifetime();
        /** @type {ReadonlyArray<Readonly<import('../docs/editor-workflow.d.ts').WorkflowUser>>} */
        let users = [];
        /** @type {Status[]} */
        const order = ['untranslated', 'translated', 'edited', 'approved'];
        const labelKeys = {untranslated:'editor.psUntranslated', translated:'editor.psTranslated',
            edited:'editor.psEdited', approved:'editor.psApproved'};
        /** @param {Status} status */const statusLabel=status=>t(labelKeys[status]);
        /** @type {Set<string>} */ const writes = new Set();
        /** @type {Map<string, StatusAttempt>} */ const statusAttempts = new Map();
        /** @type {Map<string, AssignmentAttempt>} */ const assignments = new Map();
        /** @type {Set<Promise<Result>>} */ const inFlight = new Set();
        /** @type {{fileKey:string,workflow:Snapshot} | null} */ let menu = null;
        /** @type {string | null} */ let triggerId = null;
        /** @type {(() => void) | null} */ let outside = null;
        let menuGeneration = 0, usersGeneration = 0, mounted = false;
        /** @param {string} id */
        function element(id) { const found = document.getElementById(id); if (!found) throw new Error('Missing workflow control: ' + id); return found; }
        /** @param {string} className @param {string} text @param {string} [tag] */
        function node(className, text, tag = 'div') { const el = document.createElement(tag); el.className = className; el.textContent = text; return el; }
        /** @param {string} fileKey */
        function controlId(fileKey) { return 'file-assign-' + encodeURIComponent(fileKey); }
        /** @param {Readonly<{file_key:string,document_id?:string|null}>} file */
        function read(file) { return file.document_id ? ports.request(`/documents/${encodeURIComponent(file.document_id)}/workflow`) : ports.request('/workflow/resolve', 'POST', {file_key:file.file_key}); }
        async function loadUsers() {
            if (!lifetime.current()) return;
            const current = lifetime.ticket(), generation = ++usersGeneration;
            const result = await ports.request('/workflow/members');
            if (!current() || generation !== usersGeneration || !result.success || !Array.isArray(result.users)) return;
            users = Object.freeze(result.users.map(user => Object.freeze({...user,
                roles:user.roles ? Object.freeze([...user.roles]) : undefined,
                effective_roles:user.effective_roles ? Object.freeze([...user.effective_roles]) : undefined})));
        }
        function render() {
            if (!lifetime.current()) return;
            const {file, entry} = ports.selection();
            if (!file) return;
            const select = element('pipeline-select');
            if (!(select instanceof HTMLSelectElement)) throw new Error('Invalid pipeline select');
            const forward = element('btn-forward');
            if (!(forward instanceof HTMLButtonElement)) throw new Error('Invalid pipeline button');
            const busy = writes.has('file:' + file.file_key) || writes.has('entry:' + entry?.id);
            select.disabled = busy; forward.disabled = busy;
            const status = entry?.entry_status || 'untranslated';
            select.value = status; select.className = 'pipeline-select ps-' + status;
            const index = order.indexOf(status);
            forward.style.display = index < order.length - 1 && index + 1 <= ports.maxStage() ? '' : 'none';
        }
        /** @param {Promise<Result>} promise */
        function track(promise) {
            inFlight.add(promise);
            void promise.then(() => inFlight.delete(promise), () => inFlight.delete(promise));
            return promise;
        }
        /** @param {Readonly<import('../docs/editor-files.d.ts').EditorFile>} file @param {Status} status */
        async function writeStatus(file, status) {
            let attempt = statusAttempts.get(file.file_key);
            if (!attempt || attempt.body.status !== status) {
                attempt = {documentId:file.document_id || null, body:{status, revision:file.workflow_revision || 0, operation_id:ports.operationId()}};
                statusAttempts.set(file.file_key, attempt);
            }
            if (!attempt.documentId) {
                const resolved = await read(file);
                if (!resolved.success || !resolved.workflow) return resolved;
                attempt.documentId = resolved.workflow.document_id;
            }
            const result = await ports.request(`/documents/${encodeURIComponent(attempt.documentId)}/workflow`, 'PATCH', attempt.body);
            if (result.success) {
                if (statusAttempts.get(file.file_key) === attempt) statusAttempts.delete(file.file_key);
                if (result.workflow) ports.applyWorkflow(result.workflow);
                if (lifetime.current()) await ports.refreshFiles();
            }
            return result;
        }
        /** @param {string} value */
        async function setStatus(value) {
            if (!lifetime.current()) return false;
            const selected = ports.selection(), current = lifetime.ticket();
            const {file, entry} = selected;
            if (!file || !entry) return false;
            const wholeFile = value.startsWith('file:'), raw = wholeFile ? value.slice(5) : value;
            const status = order.find(item => item === raw);
            if (!status) return false;
            const key = wholeFile ? 'file:' + file.file_key : 'entry:' + entry.id;
            if (writes.has(key)) return false;
            writes.add(key); render();
            let result;
            try { result = await track(wholeFile ? writeStatus(file, status) : ports.writeEntryStatus(entry.id, status)); }
            finally { writes.delete(key); if (lifetime.current()) render(); }
            if (!current() || !ports.isSelected(selected)) return false;
            if (!result.success) {
                toast(result.error || t('common.error'), 'err');
                if (wholeFile) showStatusError(file, result.error || t('common.error'));
                return false;
            }
            if (wholeFile) document.getElementById('workflow-status-error')?.remove();
            toast(wholeFile ? t('editor.fileStageChanged',{status:statusLabel(status)}) :
                (entry.unit_id || entry.id) + ' · ' + t('editor.entryStageChanged',{status:statusLabel(status)}), 'ok');
            return true;
        }
        async function advance() {
            if (!lifetime.current()) return;
            const selected = ports.selection(), current = lifetime.ticket();
            const index = order.indexOf(selected.entry?.entry_status || 'untranslated');
            if (index >= order.length - 1) return;
            if (index + 1 > ports.maxStage()) { toast(t('editor.rankLimit'), 'err'); return; }
            if (await setStatus(order[index + 1]) && current() && ports.isSelected(selected)) ports.nextEntry();
        }
        /** @param {Readonly<import('../docs/editor-files.d.ts').EditorFile>} file @param {string} message */
        function showStatusError(file, message) {
            document.getElementById('workflow-status-error')?.remove();
            const status = node('', message); status.id = 'workflow-status-error'; status.setAttribute('role', 'status');
            const selected = ports.selection(), current = lifetime.ticket();
            const reload = node('btn-editor', t('editor.workflowReload'), 'button');
            reload.onclick = async () => {
                if (!current() || !ports.isSelected(selected)) return;
                const key = 'file:' + file.file_key;
                if (writes.has(key)) return;
                writes.add(key); render(); reload.setAttribute('disabled', '');
                try {
                    const result = await read(file);
                    if (!current() || !ports.isSelected(selected)) return;
                    if (result.success && result.workflow) {
                        statusAttempts.delete(file.file_key); ports.applyWorkflow(result.workflow); status.remove();
                        await ports.refreshFiles();
                    } else { reload.removeAttribute('disabled'); toast(result.error || t('common.error'), 'err'); }
                } finally { writes.delete(key); if (lifetime.current()) render(); }
            };
            status.append(reload); element('pipeline-controls').append(status);
        }
        function mount() {
            if (mounted) return; mounted = true; lifetime.own(() => {mounted = false;});
            const dropdown = element('assign-dropdown');
            lifetime.listen(dropdown, 'keydown', event => {
                if (event instanceof KeyboardEvent && event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); closeAssignment(); }
            });
        }
        function closeAssignment(restoreFocus = true) {
            ++menuGeneration; menu = null;
            const dropdown = element('assign-dropdown');
            const trigger = triggerId ? document.getElementById(triggerId) : null;
            const hadFocus = dropdown.contains(document.activeElement);
            dropdown.classList.remove('show'); trigger?.setAttribute('aria-expanded', 'false'); triggerId = null;
            if (restoreFocus && hadFocus) trigger?.focus({preventScroll:true});
            outside?.(); outside = null;
        }
        /** @param {Event} event @param {string} fileKey */
        async function openAssignment(event, fileKey) {
            if (!lifetime.current()) return;
            event.stopPropagation(); closeAssignment(false);
            const current = lifetime.ticket(), generation = menuGeneration;
            const dropdown = element('assign-dropdown');
            triggerId = controlId(fileKey); document.getElementById(triggerId)?.setAttribute('aria-expanded', 'true');
            dropdown.tabIndex = -1; dropdown.setAttribute('aria-label', t('editor.fileAssignment'));
            dropdown.removeAttribute('aria-busy'); delete dropdown.dataset.pending;
            dropdown.textContent = t('editor.assignmentLoading'); dropdown.classList.add('show');
            if (!dropdown.parentElement?.closest('[aria-modal="true"]')) dropdown.focus({preventScroll:true});
            lifetime.timeout(() => {
                if (generation !== menuGeneration) return;
                outside = lifetime.listen(document, 'click', click => { if (click.target instanceof Node && !dropdown.contains(click.target)) closeAssignment(); });
            }, 0);
            const file = ports.findFile(fileKey);
            const result = file ? await read(file) : {success:false, error:t('editor.groupLoadError')};
            if (!current() || generation !== menuGeneration) return;
            if (!result.success || !result.workflow || !Array.isArray(result.users)) {
                dropdown.textContent = result.error || t('editor.assignmentLoadFailed');
                const retry = node('btn-editor', t('editor.groupRetry'), 'button'); retry.onclick = click => { if (current()) void openAssignment(click, fileKey); };
                dropdown.append(retry); if (document.activeElement === dropdown) retry.focus({preventScroll:true}); return;
            }
            menu = {fileKey, workflow:result.workflow};
            const status = result.workflow.pipeline_status;
            const requiredRole = {untranslated:'translator', translated:'proofreader', edited:'editor', approved:null}[status];
            const eligible = result.users.filter(user => user.is_active && (!requiredRole || user.role === 'admin' || (user.effective_roles || user.roles || ['translator']).includes(requiredRole)));
            dropdown.replaceChildren(node('assign-file', fileKey), node('assign-heading', t('editor.assignmentHeading',{status:statusLabel(status)})));
            const assignedId = result.workflow.assigned_to?.user_id;
            /** @param {string} label @param {number|null} userId @param {string} [badge] */
            const addOption = (label, userId, badge) => {
                const option = node('assign-opt', ''); option.setAttribute('role', 'button'); option.tabIndex = 0;
                if (badge) option.append(node('ao-badge', badge)); option.append(document.createTextNode(label));
                option.onclick = () => { if (current()) void assign(fileKey, userId, generation); }; dropdown.append(option);
            };
            eligible.forEach(user => addOption(user.username + (user.id === assignedId ? ' ✓' : ''), user.id, user.username.slice(0,2).toUpperCase()));
            if (!eligible.length) dropdown.append(node('assign-heading', t('editor.assignmentNoEligible')));
            if (assignedId) addOption(t('editor.assignmentRemove'), null);
            if (writes.has('assign:' + fileKey)) {
                dropdown.setAttribute('aria-busy', 'true');
                dropdown.querySelectorAll('.assign-opt').forEach(option => option.setAttribute('aria-disabled', 'true'));
            }
            const first = dropdown.querySelector('.assign-opt');
            if (document.activeElement === dropdown && first instanceof HTMLElement) first.focus({preventScroll:true});
        }
        /** @param {string} fileKey @param {number|null} userId @param {number} generation */
        async function assign(fileKey, userId, generation) {
            if (!lifetime.current()) return;
            const current = lifetime.ticket(), snapshot = menu, dropdown = element('assign-dropdown');
            if (generation !== menuGeneration || !snapshot || snapshot.fileKey !== fileKey || writes.has('assign:' + fileKey)) return;
            writes.add('assign:' + fileKey); dropdown.dataset.pending = String(generation); dropdown.setAttribute('aria-busy','true');
            dropdown.querySelectorAll('.assign-opt').forEach(option => option.setAttribute('aria-disabled','true'));
            let attempt = assignments.get(fileKey);
            if (!attempt || attempt.user_id !== userId) { attempt = {user_id:userId, revision:snapshot.workflow.revision, operation_id:ports.operationId()}; assignments.set(fileKey, attempt); }
            let result;
            try {
                result = await track(ports.request(`/documents/${encodeURIComponent(snapshot.workflow.document_id)}/workflow`, 'PATCH', attempt));
                if (result.success) {
                    if (assignments.get(fileKey) === attempt) assignments.delete(fileKey);
                    if (result.workflow) ports.applyWorkflow(result.workflow);
                    if (lifetime.current()) void ports.refreshFiles();
                }
            } finally { writes.delete('assign:' + fileKey); }
            if (!current() || generation !== menuGeneration) return;
            delete dropdown.dataset.pending; dropdown.removeAttribute('aria-busy');
            dropdown.querySelectorAll('.assign-opt').forEach(option => option.removeAttribute('aria-disabled'));
            if (result.success) { closeAssignment(); toast(t(userId ? 'editor.assignmentSaved' : 'editor.assignmentRemoved'), 'ok'); }
            else {
                toast(result.error || t('common.error'), 'err'); dropdown.querySelector('.workflow-error')?.remove();
                const error = node('workflow-error', result.error || t('common.error')); error.setAttribute('role','status');
                const reload = node('btn-editor', t('editor.workflowReload'), 'button');
                reload.onclick = event => { if (current()) { assignments.delete(fileKey); void openAssignment(event, fileKey); } };
                error.append(reload); dropdown.append(error);
            }
        }
        /** @type {string|null} */ let restoreMenu = null;
        function invalidate() { ++menuGeneration; ++usersGeneration; outside?.(); outside = null; }
        return Object.freeze({start:mount, read, loadUsers, users:() => users, render, setStatus, advance,
            openAssignment, closeAssignment, assignmentTriggerId:() => triggerId, assignmentControlId:controlId,
            /** @param {string} fileKey */
            writingFile: fileKey => writes.has('file:' + fileKey),
            suspend() { restoreMenu = menu?.fileKey || (triggerId ? ports.findFile(decodeURIComponent(triggerId.slice('file-assign-'.length)))?.file_key || null : null); invalidate(); lifetime.suspend(); },
            resume() {
                lifetime.resume(); mount(); render(); void loadUsers();
                const current = lifetime.ticket(), fileKey = restoreMenu; restoreMenu = null;
                if (fileKey) void openAssignment(new Event('resume'), fileKey);
                if (inFlight.size) void Promise.allSettled([...inFlight]).then(() => {
                    if (!current()) return; render(); void ports.refreshFiles();
                    if (fileKey && menu?.fileKey === fileKey) void openAssignment(new Event('receipt'), fileKey);
                });
            },
            dispose() { invalidate(); closeAssignment(false); lifetime.dispose(); }});
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorWorkflow:api});
})(globalThis);
