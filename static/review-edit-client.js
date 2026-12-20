/* Review drafts and exact pending commands, independent of the active popup. */
(function(root) {
    'use strict';
    const clone = value => JSON.parse(JSON.stringify(value));
    const identity = row => JSON.stringify([row.project_id, row.document_id]);
    const Store = typeof module !== 'undefined' ? require('./scoped-draft-store.js') : root.ScriptNekoDraftStore;
    const Receipts = typeof module !== 'undefined' ? require('./edit-receipts.js') : root.ScriptNekoEditReceipts;
    function valid(records) {
        return Store.object(records) && Object.entries(records).every(([slot,record]) =>
            Store.object(record) && Store.text(record.project_id) && Store.text(record.document_id) && identity(record) === slot
            && Store.object(record.drafts) && Object.entries(record.drafts).every(([id,draft]) => Number.isSafeInteger(Number(id)) && Number(id)>0
                && Store.object(draft) && typeof draft.target === 'string' && Store.revision(draft.revision))
            && (!record.command || Store.object(record.command) && Receipts.operation(record.command.operation_id)
                && Array.isArray(record.command.edits) && record.command.edits.length > 0
                && record.command.edits.every(edit => Store.object(edit) && Number.isSafeInteger(edit.id) && edit.id>0
                    && Store.revision(edit.expected_revision) && typeof edit.target_text === 'string')));
    }
    function createClient({request, storage, key, scope, id}) {
        const store = Store.create({storage,key,scope,validate:valid});
        let records = store.records;
        const servers = new Map(), pending = new Map();
        const get = row => records[identity(row)] ||= {project_id:row.project_id, document_id:row.document_id, drafts:{}};
        function persist(next = records) {
            const saved = Object.fromEntries(Object.entries(next).filter(([, record]) => record.command || Object.keys(record.drafts).length));
            return store.write(saved);
        }
        function observe(row) {
            const slot = identity(row), entries = servers.get(slot) || new Map();
            const previous = entries.get(row.entry_id);
            if (!previous || row.revision >= previous.revision) entries.set(row.entry_id, {...row});
            servers.set(slot, entries);
        }
        function view(row) {
            const server = servers.get(identity(row))?.get(row.entry_id) || row;
            const draft = get(row).drafts[row.entry_id];
            return draft ? {...server, target:draft.target, revision:draft.revision, modified:true} : {...server, modified:false};
        }
        function edit(row, target) {
            get(row).drafts[row.entry_id] = {target, revision:row.revision}; persist();
        }
        function save(row) {
            const slot = identity(row), record = get(row);
            if (pending.has(slot)) return pending.get(slot);
            if (!record.command) {
                const edits = Object.entries(record.drafts).map(([entryId, draft]) => ({id:Number(entryId), expected_revision:draft.revision, target_text:draft.target}));
                if (!edits.length) return Promise.resolve({success:true, entries:[], empty:true});
                record.command = {edits, operation_id:id()};
            }
            if (!persist()) return Promise.resolve(store.failure());
            const command = clone(record.command);
            const task = (async () => {
                let result;
                try {
                    result = await request(`/api/v1/projects/${encodeURIComponent(row.project_id)}/documents/${encodeURIComponent(row.document_id)}/review-edits`, {method:'POST', json:clone(command)});
                } catch(error) { result = {success:false, uncertain:true, error:String(error)}; }
                const edits = command.edits.map(edit=>({...edit,project_id:record.project_id,document_id:record.document_id,changes:{target_text:edit.target_text}}));
                result = Receipts.check(result,command.operation_id,edits);
                if (result.success || Receipts.rejected(result,edits)) {
                    const next = clone(records), updated = next[slot];
                    if (result.success) {
                        const sentEdits = new Map(command.edits.map(edit=>[edit.id,edit]));
                        for (const saved of result.entries) {
                            const sent = sentEdits.get(saved.id), draft = updated.drafts[saved.id];
                            if (draft && draft.revision <= saved.revision) {
                                if (draft.target === sent.target_text) delete updated.drafts[saved.id];
                                else draft.revision = saved.revision;
                            }
                        }
                    }
                    delete updated.command;
                    if (persist(next)) {
                        records = next;
                        if (result.success) for (const saved of result.entries) {
                            const previous = servers.get(slot)?.get(saved.id);
                            observe({...previous,project_id:record.project_id,document_id:record.document_id,
                                entry_id:saved.id,revision:saved.revision,target:saved.target_text});
                        }
                    } else result = {...store.failure(),uncertain:true};
                }
                pending.delete(slot); return result;
            })();
            pending.set(slot, task); return task;
        }
        function resolve(row, current, choice) {
            if (get(row).command || current.id !== row.entry_id || current.project_id !== row.project_id || current.document_id !== row.document_id) return false;
            const server = servers.get(identity(row))?.get(row.entry_id);
            if (server && server.revision > current.revision) return false;
            const next = clone(records),record = next[identity(row)];
            if (choice === 'remote') delete record.drafts[row.entry_id];
            else record.drafts[row.entry_id] = {target:view(row).target,revision:current.revision};
            if (!persist(next)) return false;
            records = next; observe({...row,revision:current.revision,target:current.target_text || ''}); return true;
        }
        return {observe, view, edit, save, resolve, durable:store.durable,
            hasCommand:row=>!!get(row).command, busy:row=>pending.has(identity(row))};
    }
    if (typeof module !== 'undefined') module.exports = {createClient};
    else root.ScriptNekoReviewEdits = Object.freeze({createClient});
})(globalThis);
