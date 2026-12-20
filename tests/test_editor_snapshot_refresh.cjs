'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const Editing = require('../static/editor-editing.js');
const Drafts = require('../static/edit-drafts.js');
const Metadata = require('../static/entry-edit-client.js');
const Lifetime = require('../static/editor-lifetime.js');

const scope = ['installation', 'account', '1', 'project'];
const initial = {
    id: 1, project_id: 'project', document_id: 'document', unit_id: '54.660',
    revision: 3, source_text: 'Source text', target_text: 'Saved translation',
    entry_status: 'translated', is_locked: 0, lock_note: null,
};

function fixture({sendText, sendMetadata} = {}) {
    const disk = new Map();
    const storage = {getItem: key => disk.get(key) ?? null, setItem: (key, value) => disk.set(key, value)};
    const rows = [ {...initial}, {...initial, id: 2, unit_id: '54.661', target_text: 'Next translation'} ];
    const calls = {remote: [], accepted: [], overlay: 0, refreshView: 0, saved: 0, failed: 0, changed: 0, cancelAutosave: 0};
    const classes = new Set(['saved']);
    const target = {
        value: initial.target_text, selectionStart: 4, selectionEnd: 9, focused: true,
        classList: {contains: value => classes.has(value), add: value => classes.add(value), remove: value => classes.delete(value)},
    };
    const elements = new Map([['tgt-ta', target]]);
    function node() {
        return Object.assign(new EventTarget(), {
            children: [], removed: false, append(child) {this.children.push(child);}, setAttribute() {},
            remove() {this.removed = true; if (elements.get(this.id) === this) elements.delete(this.id);},
        });
    }
    elements.set('dialogue-view', {before(element) {elements.set(element.id, element);}});
    const document = {getElementById: id => elements.get(id) ?? null, createElement: node};
    const textRequests = [], metadataRequests = [];
    let next = 0;
    const drafts = new Drafts({storage, key: 'drafts', scope, id: () => `text-operation-${++next}`});
    const metadata = Metadata.createClient({storage, key: 'metadata', scope, id: () => `metadata-operation-${++next}`,
        request: async (url, {json}) => {
            metadataRequests.push({url, body: structuredClone(json)});
            return sendMetadata ? sendMetadata(json) : {success: false, uncertain: true, error: 'Lost metadata ACK'};
        }});
    const owner = Editing.create({document, drafts, metadata, canEdit:true, createLifetime: () => Lifetime.create(globalThis),
        selected: () => Object.freeze({...rows[0]}),
        findEntry: id => {const row = rows.find(entry => entry.id === id); return row ? Object.freeze({...row}) : null;},
        accept: entry => {
            const row = rows.find(candidate => candidate.id === entry.id);
            if (row && row.revision <= entry.revision) {calls.accepted.push(entry.id); Object.assign(row, entry);}
        },
        input: (entry, text) => drafts.edit(entry, text), cancelAutosave: () => calls.cancelAutosave++,
        save: (entry, content) => drafts.save({...entry}, content, async request => {
            textRequests.push(structuredClone(request));
            return sendText ? sendText(request) : {success: false, uncertain: true, error: 'Lost text ACK'};
        }),
        view: {
            remote(entry, preserveText = false) {
                calls.remote.push({entry: {...entry}, preserveText});
                if (!preserveText) target.value = entry.target_text;
            },
            input(content) {if (content !== undefined) target.value = content; classes.add('dirty');},
            saved() {calls.saved++; classes.delete('dirty');}, failed() {calls.failed++;}, warnTags: () => true,
        },
        refreshView: () => calls.refreshView++, changed: () => calls.changed++,
        overlayTarget: () => null, refreshOverlay: () => calls.overlay++, t: key => key, toast() {},
    });
    owner.bind(rows[0]);
    return {owner, rows, calls, drafts, storage, disk, classes, target, elements, textRequests, metadataRequests};
}

test('equal and older snapshots preserve saved presentation and the exact uncertain metadata recovery', async () => {
    const f = fixture();
    try {
        await f.owner.writeMetadata({...f.rows[0]}, {entry_status: 'approved'}, 'status');
        const error = f.elements.get('entry-write-error');
        assert.ok(error);
        const command = f.storage.getItem('metadata');
        const identity = f.rows[0];
        f.owner.refresh([{...initial}, {...initial, revision: 2, target_text: 'Stale translation'}]);
        assert.equal(f.rows[0], identity);
        assert.equal(f.rows[0].target_text, initial.target_text);
        assert.equal(f.elements.get('entry-write-error'), error);
        assert.equal(error.removed, false);
        assert.equal(f.storage.getItem('metadata'), command);
        assert.deepEqual(f.calls.remote, []);
        assert.equal(f.calls.overlay, 0);
        assert.equal(f.calls.refreshView, 0);
        assert.equal(f.calls.saved, 0);
        assert.deepEqual([...f.classes], ['saved']);
        assert.equal(f.target.focused, true);
        assert.deepEqual([f.target.selectionStart, f.target.selectionEnd], [4, 9]);
        // A background read cannot settle an unacknowledged user command.
        await f.owner.writeMetadata({...f.rows[0]}, {entry_status: 'approved'}, 'status', true);
        assert.deepEqual(f.metadataRequests[1].body, f.metadataRequests[0].body);
    } finally {f.owner.dispose();}
});

test('a newer snapshot merges into canonical objects and updates only the selected remote presentation', () => {
    const f = fixture();
    try {
        const identities = [...f.rows];
        const updated = {...initial, revision: 5, target_text: 'New server translation', entry_status: 'approved'};
        f.owner.refresh([updated, {...f.rows[1], revision: 4, target_text: 'New next translation'}]);
        assert.equal(f.rows[0], identities[0]);
        assert.equal(f.rows[1], identities[1]);
        assert.equal(f.rows[0].target_text, updated.target_text);
        assert.equal(f.rows[1].target_text, 'New next translation');
        assert.deepEqual(f.calls.remote, [{entry: updated, preserveText: false}]);
        assert.equal(f.calls.overlay, 1);
        assert.equal(f.calls.refreshView, 0);
        assert.equal(f.target.value, updated.target_text);
        f.owner.refresh([{...initial, revision: 4, target_text: 'Older held response'}]);
        assert.equal(f.rows[0].revision, 5);
        assert.equal(f.rows[0].target_text, updated.target_text);
        assert.equal(f.calls.remote.length, 1);
        assert.equal(f.calls.overlay, 1);
        assert.equal(f.drafts.get(1), undefined);
    } finally {f.owner.dispose();}
});

test('refresh captures local typing without rebasing, replacing its field or clearing the saved and dirty markers', () => {
    const f = fixture();
    try {
        f.target.value = 'Unsaved local typing';
        f.classes.add('dirty');
        f.owner.refresh([{...initial, revision: 4, target_text: 'Foreign translation'}]);
        const draft = f.drafts.get(1);
        assert.equal(draft.content, 'Unsaved local typing');
        assert.equal(draft.revision, 3);
        assert.equal(draft.remote.revision, 4);
        assert.equal(draft.remote.target_text, 'Foreign translation');
        assert.equal(f.rows[0].target_text, 'Foreign translation');
        assert.equal(f.target.value, 'Unsaved local typing');
        assert.deepEqual(f.calls.remote.map(call => call.preserveText), [true]);
        assert.deepEqual([...f.classes], ['saved', 'dirty']);
        assert.deepEqual([f.target.selectionStart, f.target.selectionEnd], [4, 9]);
        assert.equal(f.calls.cancelAutosave, 0);
        assert.equal(f.textRequests.length, 0);
    } finally {f.owner.dispose();}
});

test('newer metadata observed by a snapshot preserves local text and its unacknowledged status recovery', async () => {
    const f = fixture();
    try {
        await f.owner.writeMetadata({...f.rows[0]}, {entry_status: 'approved'}, 'status');
        const command = f.storage.getItem('metadata');
        const error = f.elements.get('entry-write-error');
        f.target.value = 'Local text written after uncertain status';
        f.classes.add('dirty');
        f.owner.refresh([{...initial, revision: 4, entry_status: 'approved'}]);
        assert.equal(f.rows[0].entry_status, 'approved');
        assert.equal(f.elements.get('entry-write-error'), error);
        assert.equal(error.removed, false);
        assert.equal(f.storage.getItem('metadata'), command);
        assert.equal(f.drafts.get(1).content, f.target.value);
        assert.equal(f.drafts.get(1).revision, 3);
        assert.equal(f.drafts.get(1).remote.revision, 4);
        assert.deepEqual(f.calls.remote.map(call => call.preserveText), [true]);
        assert.equal(f.calls.refreshView, 0);
        await f.owner.writeMetadata({...f.rows[0]}, {entry_status: 'approved'}, 'status', true);
        assert.deepEqual(f.metadataRequests[1].body, f.metadataRequests[0].body);
    } finally {f.owner.dispose();}
});

test('a snapshot received during a pending text command preserves its immutable request and newer typing', async () => {
    let release;
    const f = fixture({sendText: () => new Promise(resolve => {release = resolve;})});
    try {
        f.target.value = 'Submitted text';
        f.classes.add('dirty');
        const saving = f.owner.save(1, f.target.value);
        const pending = f.drafts.pending.get(1);
        const request = {...f.drafts.get(1).request};
        f.target.value = 'Typed while waiting for ACK';
        f.owner.refresh([{...initial, revision: 4, target_text: 'Submitted text'}]);
        assert.equal(f.drafts.pending.get(1), pending);
        assert.deepEqual(f.drafts.get(1).request, request);
        assert.equal(f.drafts.get(1).revision, 3);
        assert.equal(f.drafts.get(1).content, 'Typed while waiting for ACK');
        assert.equal(f.drafts.get(1).remote.revision, 4);
        assert.equal(f.target.value, 'Typed while waiting for ACK');
        assert.deepEqual(f.calls.remote.map(call => call.preserveText), [true]);
        assert.equal(f.calls.saved, 0);
        release({success: false, uncertain: true, error: 'ACK unavailable'});
        assert.equal(await saving, false);
        assert.deepEqual(f.drafts.get(1).request, request);
        assert.equal(f.textRequests.length, 1);
    } finally {f.owner.dispose();}
});

test('a snapshot cannot acknowledge an uncertain text command, and its retry retains the original request', async () => {
    const f = fixture();
    try {
        f.target.value = 'Submitted before lost ACK';
        f.classes.add('dirty');
        assert.equal(await f.owner.save(1, f.target.value), false);
        const request = {...f.drafts.get(1).request};
        f.target.value = 'Newer text after lost ACK';
        f.owner.refresh([{...initial, revision: 4, target_text: request.content}]);
        assert.deepEqual(f.drafts.get(1).request, request);
        assert.equal(f.drafts.get(1).content, f.target.value);
        assert.equal(f.drafts.get(1).revision, 3);
        assert.deepEqual(f.calls.remote.map(call => call.preserveText), [true]);
        assert.equal(f.calls.saved, 0);
        assert.equal(await f.owner.save(1, f.target.value), false);
        assert.deepEqual(f.textRequests[1], f.textRequests[0]);
        assert.deepEqual(f.drafts.get(1).request, request);
    } finally {f.owner.dispose();}
});

test('suspended and disposed owners cannot adopt or publish a background snapshot', () => {
    const f = fixture();
    try {
        f.target.value = 'Typing retained across suspension';
        f.classes.add('dirty');
        f.owner.suspend();
        const stored = [...f.disk];
        f.owner.refresh([{...initial, revision: 4, target_text: 'Inactive response'}]);
        assert.equal(f.rows[0].revision, 3);
        assert.deepEqual(f.calls.accepted, []);
        assert.deepEqual(f.calls.remote, []);
        assert.equal(f.calls.overlay, 0);
        assert.deepEqual([...f.disk], stored);
        f.owner.resume();
        f.owner.refresh([{...initial, revision: 5, target_text: 'Fresh resumed response'}]);
        assert.equal(f.rows[0].revision, 5);
        assert.equal(f.drafts.get(1).content, 'Typing retained across suspension');
        assert.equal(f.target.value, 'Typing retained across suspension');
        assert.deepEqual(f.calls.remote.map(call => call.preserveText), [true]);
        f.owner.dispose();
        f.owner.refresh([{...initial, revision: 6, target_text: 'Disposed response'}]);
        assert.equal(f.rows[0].revision, 5);
        assert.equal(f.calls.remote.length, 1);
        assert.equal(f.calls.overlay, 1);
    } finally {f.owner.dispose();}
});
