/* Per-entry optimistic drafts. One request in flight per entry; retry reuses ID. */
(function (root) {
    const Store = typeof module !== 'undefined' ? require('./scoped-draft-store.js') : root.ScriptNekoDraftStore;
    const Receipts = typeof module !== 'undefined' ? require('./edit-receipts.js') : root.ScriptNekoEditReceipts;
    function valid(records) {
        return Store.object(records) && Object.entries(records).every(([id,d]) =>
            Store.entry({...d,id:Number(id)}) && typeof d.content === 'string' && Store.revision(d.revision)
            && (!d.remote || Store.entry(d.remote) && d.remote.id === Number(id) && d.remote.project_id === d.project_id && d.remote.document_id === d.document_id && Store.revision(d.remote.revision))
            && (!d.request || Store.entry(d.request) && d.request.id === Number(id) && d.request.project_id === d.project_id && d.request.document_id === d.document_id
                && typeof d.request.content === 'string' && Store.revision(d.request.expected_revision) && Receipts.operation(d.request.operation_id)));
    }
    class EditDrafts {
        static storageForWindow(window, standalone = false) {
            let own;
            try { own = window.sessionStorage; } catch { own = null; }
            if (!standalone) return own;
            // One authority for this popup: its opener's session when available.
            // The separate namespace also avoids adopting cloned parent drafts.
            let storage = own;
            try {
                const parent = window.opener;
                if (parent && !parent.closed && parent.location.origin === window.location.origin) {
                    storage = parent.sessionStorage;
                }
            } catch { /* A detached popup owns its own tab session. */ }
            if (!storage) return null;
            return {getItem:key=>storage.getItem('scriptneko-overlay-recovery:' + key),
                setItem:(key,value)=>storage.setItem('scriptneko-overlay-recovery:' + key,value)};
        }
        constructor({storage, key, scope, id = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('')}) {
            this.id = id; this.projectId = scope[scope.length - 1];
            this.pending = new Map();
            this.store = Store.create({storage,key,scope,validate:records => valid(records)
                && Object.values(records).every(d => d.project_id === this.projectId)});
            this.records = this.store.records;
        }
        persist() { return this.store.write(this.records); }
        durable() { return this.store.durable(); }
        owns(entry) {
            const draft = this.get(entry.id);
            return Store.entry(entry) && entry.project_id === this.projectId
                && (!draft || draft.project_id === entry.project_id && draft.document_id === entry.document_id);
        }
        get(id) { return this.records[id]; }
        edit(entry, text) {
            if (!this.owns(entry)) return null;
            const draft = this.records[entry.id] ||= {content:text, revision:entry.revision, project_id:entry.project_id, document_id:entry.document_id};
            draft.content = text; this.persist(); return draft;
        }
        remote(entry) {
            if (!this.owns(entry)) return;
            const draft = this.get(entry.id);
            if (draft && entry.revision > draft.revision) {
                draft.remote = entry; this.persist();
            }
        }
        // The metadata client has already correlated this historical receipt
        // with its immutable command. It may advance a text draft only when
        // the command's exact base and unchanged text are still known here.
        // Remote events alone never have this authority.
        confirmMetadata(before, result) {
            if (result?.success !== true || result.uncertain || !Receipts.operation(result.operation_id)
                || !Array.isArray(result.entries) || result.entries.length !== 1 || !this.owns(before)) return null;
            const after = result.entries[0], draft = this.get(before.id);
            if (!draft || !Store.entry(after) || after.id !== before.id
                || after.project_id !== before.project_id || after.document_id !== before.document_id
                || !Store.revision(before.revision) || !Store.revision(after.revision)
                || draft.revision !== before.revision
                || after.revision !== before.revision && after.revision !== before.revision + 1
                || !(typeof before.target_text === 'string' || before.target_text === null)
                || before.target_text !== after.target_text || draft.request || this.pending.has(before.id)) return null;
            const remote = draft.remote;
            if (remote && (remote.revision > after.revision || remote.revision === after.revision
                && (remote.target_text !== after.target_text || remote.entry_status !== after.entry_status
                    || Boolean(remote.is_locked) !== Boolean(after.is_locked)
                    || (remote.lock_note ?? null) !== (after.lock_note ?? null)))) return null;
            const next = JSON.parse(JSON.stringify(this.records));
            next[before.id].revision = after.revision;
            delete next[before.id].remote;
            if (!this.store.write(next)) return this.store.failure();
            this.records = next;
            return {success:true};
        }
        resolve(id, useLocal) {
            const draft = this.get(id);
            if (!draft?.remote || draft.request) return;
            const remote = draft.remote;
            const next = JSON.parse(JSON.stringify(this.records));
            if (useLocal) {
                next[id].revision = remote.revision;
                delete next[id].remote;
            } else delete next[id];
            if (!this.store.write(next)) return;
            this.records = next; return remote;
        }
        save(entry, text, send) {
            const draft = this.edit(entry, text);
            if (!draft) return Promise.resolve({success:false, code:'invalid_identity', error:'Draft belongs to a different project or document'});
            if (this.pending.has(entry.id)) return this.pending.get(entry.id);
            // A remote event may be our own committed write whose HTTP ACK was
            // lost. Resolve the existing attempt before proposing a new edit.
            if (draft.remote && !draft.request) return Promise.resolve({success: false, code: 'conflict', current: draft.remote});
            draft.request ||= {id:entry.id, project_id:entry.project_id, document_id:entry.document_id,
                content:text, expected_revision:draft.revision, operation_id:this.id()};
            const request = Object.freeze({...draft.request});
            if (!this.persist()) return Promise.resolve(this.store.failure());
            const promise = (async () => {
                let result;
                try { result = await send(request); }
                catch (error) { result = {success: false, error: String(error)}; }
                const edits = [{...request,changes:{target_text:request.content}}];
                result = Receipts.check(result,request.operation_id,edits);
                if (result.success || Receipts.rejected(result,edits,request.operation_id)) {
                    const next = JSON.parse(JSON.stringify(this.records)), updated = next[entry.id];
                    if (result.success) {
                        const saved = result.entries[0];
                        updated.revision = Math.max(updated.revision,saved.revision);
                        if (updated.remote && updated.remote.revision <= saved.revision) delete updated.remote;
                        delete updated.request;
                        if (updated.content === request.content && !updated.remote) delete next[entry.id];
                    } else {
                        if (result.current && (!updated.remote || updated.remote.revision <= result.current.revision)) updated.remote = result.current;
                        delete updated.request;
                    }
                    if (this.store.write(next)) {
                        this.records = next;
                        const saved = result.entries?.[0];
                        if (saved && (entry.revision ?? -1) <= saved.revision) Object.assign(entry,saved);
                    } else result = {...this.store.failure(),uncertain:true};
                }
                this.pending.delete(entry.id); return result;
            })();
            this.pending.set(entry.id, promise); return promise;
        }
    }
    if (typeof module !== 'undefined') module.exports = EditDrafts;
    else root.ScriptNekoDrafts = EditDrafts;
})(globalThis);
