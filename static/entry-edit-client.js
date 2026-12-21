/* Canonical edit transport and durable attempts for status/lock commands. */
(function (root) {
    'use strict';
    const Store = typeof module !== 'undefined' ? require('./scoped-draft-store.js') : root.ScriptNekoDraftStore;
    const Receipts = typeof module !== 'undefined' ? require('./edit-receipts.js') : root.ScriptNekoEditReceipts;
    function validChanges(kind, changes) {
        if (!Store.object(changes)) return false;
        if (kind === 'status') return Object.keys(changes).length === 1
            && ['untranslated','translated','edited','approved'].includes(changes.entry_status);
        return kind === 'lock' && Object.keys(changes).length === 2
            && typeof changes.is_locked === 'boolean' && typeof changes.lock_note === 'string';
    }
    function createClient({request, storage, key, scope, id}) {
        const store = scope ? Store.create({storage,key,scope,validate:records=> Store.object(records)
            && Object.entries(records).every(([slot,attempt]) => {
                const [project,document,entry,kind,...rest] = slot.split(':');
                return !rest.length && project === scope[scope.length-1] && Store.text(document) && /^[1-9][0-9]*$/.test(entry)
                    && Store.object(attempt) && validChanges(kind,attempt.changes)
                    && Store.revision(attempt.expected_revision) && Receipts.operation(attempt.operation_id);
            })}) : null;
        const attempts = store?.records || {};
        const pending = new Map();
        const persist = () => store?.write(attempts);
        const failure = () => store?.failure() || {success:false,code:'invalid_identity',error:'Missing command owner'};
        const identity = entry => `${entry.project_id}:${entry.document_id}:${entry.id}`;
        async function send(entry, body) {
            if (!entry.project_id || !entry.document_id || !Number.isSafeInteger(entry.id))
                return {success:false, code:'invalid_identity', error:'Reload the entry before saving'};
            const url = `/api/v1/projects/${encodeURIComponent(entry.project_id)}/documents/${encodeURIComponent(entry.document_id)}/entries/${entry.id}`;
            const result = await request(url, {method:'PATCH', json:body,
                keepalive:new TextEncoder().encode(JSON.stringify(body)).length < 60000});
            return Receipts.check(result,body.operation_id,[{...entry,expected_revision:body.expected_revision,changes:body.changes}]);
        }
        function run(entry, kind) {
            const slot = identity(entry) + ':' + kind;
            if (pending.has(slot)) return pending.get(slot);
            const attempt = attempts[slot];
            if (!attempt) return Promise.resolve({success:false, code:'no_attempt', error:'No pending command'});
            if (!persist()) return Promise.resolve(failure());
            const promise = (async () => {
                let result;
                try { result = await send(entry, JSON.parse(JSON.stringify(attempt))); }
                catch (error) { result = {success:false, uncertain:true, error:String(error)}; }
                if (result.success || Receipts.rejected(result,[{...entry,...attempt}],attempt.operation_id)) {
                    const next = {...attempts}; delete next[slot];
                    if (store.write(next)) delete attempts[slot];
                    else result = {...failure(),uncertain:true};
                }
                pending.delete(slot); return result;
            })();
            pending.set(slot, promise); return promise;
        }
        function update(entry, changes, kind) {
            if (!store || entry.project_id !== scope[scope.length-1]) return Promise.resolve(failure());
            const slot = identity(entry) + ':' + kind;
            if (attempts[slot] && JSON.stringify(attempts[slot].changes) !== JSON.stringify(changes))
                return Promise.resolve({success:false, code:'pending_command', error:'Confirm the previous command before submitting a different change'});
            attempts[slot] ||= {changes:JSON.parse(JSON.stringify(changes)), expected_revision:entry.revision, operation_id:id()};
            return run(entry, kind);
        }
        return {send, update, retry:run,
            saveDraft: draft => send({id:draft.id, project_id:draft.project_id, document_id:draft.document_id},
                {changes:{target_text:draft.content}, expected_revision:draft.expected_revision, operation_id:draft.operation_id})};
    }
    if (typeof module !== 'undefined' && module.exports) module.exports = {createClient};
    else root.ScriptNekoEntryEdits = Object.freeze({createClient});
})(globalThis);
