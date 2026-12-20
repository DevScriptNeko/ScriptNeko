'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const Lifetime = require('../static/editor-lifetime.js');
require('../static/editor-tasks.js');

// Keep the real task controller, its listeners and write path. These controls
// only provide the DOM operations needed to paint the task and its file list.
const noop = () => {};
class Control extends EventTarget {
    constructor() {
        super();
        this.value = '';
        this.dataset = {};
        this.style = {setProperty: noop};
        this.classList = {add: noop, remove: noop, toggle: noop, contains: () => false};
    }
    querySelector(selector) { return selector === 'summary' ? new Control() : null; }
    querySelectorAll() { return []; }
    closest(selector) { return selector === '.comment-form' ? new Control() : null; }
    matches() { return false; }
    contains() { return false; }
    focus() {}
    scrollIntoView() { this.scrolls = (this.scrolls || 0) + 1; }
    setAttribute() {}
    removeAttribute() {}
    replaceChildren() {}
    append() {}
    appendChild() {}
}

function fixture(onRequest) {
    const nodes = new Map();
    const files = [], remove = new Map(), access = {allowed: true, attachmentList: true};
    const document = Object.assign(new Control(), {
        body: {dataset: {v3Tab: 'tasks'}}, documentElement: {lang: 'en'},
        createElement: () => new Control(), createElementNS: () => new Control(), createTextNode: String,
        getElementById(id) {
            if (!nodes.has(id)) nodes.set(id, new Control());
            return nodes.get(id);
        },
    });
    document.getElementById('tasks-modal').dataset.v3Panel = 'tasks';
    const composer = {files: [], mount: noop, reset: noop, setBusy: noop, acknowledge: noop, suspend: noop, dispose: noop};
    const window = Object.assign(new EventTarget(), {
        HTMLElement: Control, HTMLDetailsElement: Control, HTMLButtonElement: Control, HTMLTextAreaElement: Control,
        HTMLInputElement: Control, HTMLSelectElement: Control, CustomEvent,
        location: new URL('http://localhost/editor/#tab=tasks'), history: {pushState: noop, replaceState: noop},
        ScriptNekoWorkspaceI18n: {text: key => key},
        ScriptNekoTextReferences: {createEditor: () => ({bind: () => noop, enhance: noop, close: noop, dispose: noop})},
        ScriptNekoTaskPostMedia: () => ({composer: () => composer, release: noop, suspend: noop, dispose: noop,
            attachments(_node, _id, items, group, onDelete) {
                for (const file of items) {
                    if (file.can_delete) remove.set(group, () => onDelete(file.id));
                }
            },
            graphics: noop, reactions: noop}),
    });
    const row = {kind: 'task', poll: null, status: 'resolved', title: 'Review', body: 'Original',
        revision: 1, can_delete: true, category: 'other', checklist: []};
    const deletes = [], confirm = Promise.withResolvers();
    const controller = globalThis.ScriptNekoTasks({
        document, window, createLifetime: () => Lifetime.create(globalThis),
        readPreference: noop, currentUserName: () => 'Reviewer', projectName: () => 'Test', attachmentArchiveUrl: () => '',
        canAccess: () => access.allowed, isLoggedIn: () => true, getUsers: () => [],
        t: key => key, esc: String, fmtDate: String, toast: noop, operationId: () => 'delete-op',
        confirm: () => { confirm.opened = true; return confirm.promise; },
    async api(path, method = 'GET', command) {
      const hold = onRequest?.(path, method, command);
      if (hold) {
          const response = await hold;
          if (response !== undefined) return response;
      }
      if (path === '/tasks/read-state') return {success: true};
      if (path.startsWith('/tasks?')) return {success: true, tasks: [], total: 0, offset: 0,
        counts: {total: 0, open_count: 0, relevant_unread: 0, todo_count: 0, in_progress_count: 0, resolved_count: 0, average_progress: 0}};
            if (method === 'DELETE') {
                deletes.push([path, command.expected_revision]);
                return {success: true, task_id: 7, operation_id: command.operation_id, attachment_id: 42};
            }
            if (path === '/tasks/7/attachments') return {success: access.attachmentList, attachments: structuredClone(files)};
            if (/^\/tasks\/\d+$/.test(path)) {
                const id = Number(path.slice(7));
                const attachments = structuredClone(files.filter(f => f.task_id === id && f.comment_id === null));
                return {success: true, task: {...row, id, attachments}};
            }
            return {success: true, tasks: [], comments: [], attachments: [], activity: [], total: 0, offset: 0};
        },
    });
    return {controller, document, row, deletes, confirm, files, remove, access};
}

function visitAnotherTab(document) {
    for (const tab of ['editor', 'tasks']) {
        document.body.dataset.v3Tab = tab;
        document.dispatchEvent(new Event('v3:tab-changed'));
    }
}

for (const event of ['task_created', 'task_updated']) {
  test(event + ' while opening a task and waiting for its read-state receipt', async t => {
    const reached = Promise.withResolvers(), release = Promise.withResolvers();
    const marked = [];
    let reads = 0;
    const {controller, document, row} = fixture((path, method, command) => {
      if (path === '/tasks/7' && method === 'GET') reads++;
      if (path === '/tasks/read-state' && method === 'PUT') {
        marked.push(command.task_ids);
        if (marked.length === 1) {
          reached.resolve();
          return release.promise;
        }
      }
    });
    t.after(() => { release.resolve(); controller.dispose(); });
    const opening = controller.openTaskDetail(7);
    await reached.promise;
    if (event === 'task_updated') {
      row.revision++;
      row.title = 'Revised review';
    }
    const notification = controller.onEvent(event, {task_id: 7});
    // Let the list refresh finish before releasing the held detail read.
    // A creation notification may join the opening promise itself.
    await new Promise(resolve => setImmediate(resolve));
    release.resolve();
    const [opened] = await Promise.all([opening, notification]);
    if (event === 'task_created') {
      assert.deepEqual({reads, marked}, {reads: 1, marked: [[7]]});
      assert.equal(opened, true);
    } else {
      assert.equal(reads, 2);
    }
    assert.equal(document.getElementById('tasks-detail-title').textContent, row.title);
  });
}

for (const timing of ['before reply read', 'during reply read', 'during reply read then navigate']) {
    test('task comment notification ' + timing, async t => {
        const list = Promise.withResolvers(), around = Promise.withResolvers(), started = Promise.withResolvers();
        const queries = [], own = {id: 21, body: 'Saved reply'}, other = {id: 22, body: 'Later reply'};
        const page = comments => ({success: true, comments, offset: 20, limit: 20, total: 20 + comments.length});
        let holdList = false;
        const {controller, document} = fixture((path, method, command) => {
            if (holdList && path.startsWith('/tasks?')) return list.promise;
            if (path === '/tasks/7/comments' && method === 'POST') {
                return {success: true, operation_id: command.operation_id, task_id: 7, comment_id: own.id};
            }
            if (!path.startsWith('/tasks/7/comments?') || path.endsWith('offset=last')) return;
            queries.push(path.split('?')[1]);
            if (queries.length === 1) {
                started.resolve();
                return around.promise;
            }
            return page([own, other]);
        });
        t.after(() => { list.resolve(); around.resolve(page([own])); controller.dispose(); });
        await controller.openTaskDetail(7);
        const replies = document.getElementById('tasks-comments-list');
        const notify = () => controller.onEvent('task_comment_added', {task_id: 7});
        holdList = timing === 'before reply read';
        const early = holdList && notify();
        document.getElementById('tasks-comment-input').value = own.body;
        const posting = controller.postTaskComment();
        await started.promise;
        const notification = early || notify();
        holdList = false;
        list.resolve();
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(queries, ['limit=20&around=21']);
        const navigate = timing.endsWith('navigate');
        if (navigate) await controller.openTaskDetail(8);
        around.resolve(page([own]));
        await Promise.all([posting, notification]);
        if (navigate) {
            assert.equal(controller.currentId, 8);
            assert.equal(queries.length, 1);
            assert.doesNotMatch(replies.innerHTML || '', /Saved reply/);
            return;
        }
        assert.equal(replies.scrolls, 1);
        assert.match(replies.innerHTML, /Saved reply/);
        if (early) {
            assert.equal(queries.length, 1);
            await notify();
        }
        assert.deepEqual(queries, ['limit=20&around=21', 'limit=20&offset=20']);
        assert.match(replies.innerHTML, /Later reply/);
    });
}

for (const scenario of ['same revision', 'new revision', 'permission lost', 'another task and back', 'another tab and back']) {
    test('task deletion while awaiting confirmation: ' + scenario, async t => {
        const {controller, document, row, deletes, confirm} = fixture();
        t.after(() => controller.dispose());
        assert.equal(await controller.openTaskDetail(7), true);
        const pending = controller.deleteCurrentTask();
        assert.equal(confirm.opened, true);
        if (scenario === 'new revision') row.revision++;
        if (scenario === 'permission lost') row.can_delete = false;
        if (scenario === 'another task and back') await controller.openTaskDetail(8);
        if (scenario === 'another tab and back') {
            visitAnotherTab(document);
        } else {
            assert.equal(await controller.openTaskDetail(7), true);
        }
        assert.deepEqual(deletes, []);
        confirm.resolve(true);
        await pending;
        assert.deepEqual(deletes, scenario === 'same revision' ? [['/tasks/7', 1]] : []);
    });
}

for (const scenario of ['same file', 'reply file', 'file removed', 'permission lost', 'access lost', 'another tab and back',
    'post only', 'post only permission lost']) {
    test('attachment deletion while awaiting confirmation: ' + scenario, async t => {
        const {controller, document, row, deletes, confirm, files, remove, access} = fixture();
        t.after(() => controller.dispose());
        row.can_delete = false; // The file owner need not own the task.
        const reply = scenario === 'reply file';
        access.attachmentList = !scenario.startsWith('post only');
        files.push({id: 42, task_id: 7, comment_id: reply ? 12 : null, filename: 'proof.txt', can_delete: true});
        assert.equal(await controller.openTaskDetail(7), true);
        remove.get(reply ? 'task-attachments' : 'post-root-media')();
        assert.equal(confirm.opened, true);
        if (scenario === 'file removed') files.pop();
        if (scenario.endsWith('permission lost')) files[0].can_delete = false;
        if (scenario === 'another tab and back') visitAnotherTab(document);
        if (scenario === 'access lost') access.allowed = false;
        else await controller.openTaskDetail(7);
        assert.deepEqual(deletes, []);
        confirm.resolve(true);
        // Media click handlers return void. Drain the promise callbacks from this click.
        await new Promise(resolve => setImmediate(resolve));
        const expected = ['same file', 'reply file', 'post only'].includes(scenario) ? [['/tasks/7/attachments/42', undefined]] : [];
        assert.deepEqual(deletes, expected);
    });
}
