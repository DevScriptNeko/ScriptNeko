'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../static/editor-access.js'), 'utf8');
const id = 'a'.repeat(32), first = 'A'.repeat(43), second = 'B'.repeat(43);
const editor = '/editor/Fixture/?project_id=' + id;
const tick = () => new Promise(resolve => setImmediate(resolve));

function setup(fragment = '') {
    let url = new URL('http://localhost/editor/Fixture/access?project_id=' + id + fragment);
    const events = {}, listeners = {}, calls = [], navigations = [];
    const error = {textContent: '', setAttribute() {}, classList: {add() {}, remove() {}}};
    const status = {hidden: true};
    const location = {
        get hash() {return url.hash;}, get pathname() {return url.pathname;}, get search() {return url.search;},
        assign(path) {navigations.push(path);}, replace(path) {navigations.push(path);}
    };
    const document = {readyState: 'loading',
        getElementById(key) {return ({'page-bootstrap': {textContent: JSON.stringify({projectId: id, editorUrl: editor, loginUrl: '/login', destination: 'challenge'})}, 'error-msg': error, 'access-status': status})[key] || null;},
        addEventListener(name, fn) {events[name] = fn;}, dispatchEvent() {}
    };
    const window = {location, addEventListener(name, fn) {listeners[name] = fn;}, scriptNekoApi: {
        result(path, {json}) {
            assert.equal(location.hash, '', 'Every POST follows synchronous fragment stripping');
            return new Promise(resolve => calls.push({path, body: json, value: {...json}, resolve}));
        }
    }};
    vm.runInNewContext(source, {window, location, document, history: {state: null,
        replaceState(_state, _title, path) {url = new URL(path, url);}}, t: key => key, Event: class {}});
    return {calls, navigations, location, error, status,
        ready() {events.DOMContentLoaded();},
        hash(value) {url.hash = value; let stopped = false; listeners.hashchange({stopImmediatePropagation() {stopped = true;}}); return stopped;}
    };
}

test('entry script strips a secret before DOM/API readiness and sends it once', async () => {
    const app = setup('#token=' + first);
    assert.equal(app.location.hash, '');
    assert.equal(app.calls.length, 0);
    app.ready();
    assert.equal(app.calls.length, 1);
    assert.deepEqual(app.calls[0].value, {token: first});
    app.calls[0].resolve({success: true, project_id: id});
    await tick();
    assert.deepEqual(app.navigations, [editor]);
    assert.equal(app.calls[0].body.token, null);
});

test('revoked link failure can accept replacement link through hash-only navigation', async () => {
    const app = setup('#token=' + first); app.ready();
    app.calls[0].resolve({success: false, error: first});
    await tick();
    assert.equal(app.error.textContent, 'guest.linkFailed');
    assert.equal(app.calls.length, 1, 'No automatic retry after denial');
    assert.equal(app.hash('#token=' + second), true, 'Secret-bearing event is consumed by host');
    assert.equal(app.location.hash, '');
    assert.equal(app.calls.length, 2);
    app.calls[1].resolve({success: true, project_id: id});
    await tick();
    assert.deepEqual(app.navigations, [editor]);
    assert.equal(app.calls[1].body.token, null);
});

test('replacement while old POST is pending waits so late old ACK cannot win cookie/navigation', async () => {
    const app = setup('#token=' + first); app.ready();
    app.hash('#token=' + second);
    assert.equal(app.calls.length, 1, 'Single flight while old Set-Cookie is unresolved');
    app.calls[0].resolve({success: true, project_id: id});
    await tick();
    assert.deepEqual(app.navigations, []);
    assert.equal(app.calls.length, 2);
    assert.deepEqual(app.calls[1].value, {token: second});
    app.calls[1].resolve({success: true, project_id: id});
    await tick();
    assert.deepEqual(app.navigations, [editor]);
});

test('invalid replacement strips URL and supersedes pending navigation without making a POST', async () => {
    const app = setup('#token=' + first); app.ready();
    app.hash('#token=invalid');
    app.calls[0].resolve({success: true, project_id: id});
    await tick();
    assert.equal(app.location.hash, '');
    assert.equal(app.calls.length, 1);
    assert.deepEqual(app.navigations, []);
    assert.equal(app.error.textContent, 'guest.linkFailed');
    app.hash('#token=' + second);
    assert.equal(app.calls.length, 2);
});

test('an interrupted guest request reports a localized connection error and never resends the link', async () => {
    for (const code of ['network_error', 'timeout', 'aborted', 'http_error']) {
        const app = setup('#token=' + first);
        app.ready();
        app.calls[0].resolve({success: false, code, uncertain: code === 'http_error', error: 'Could not reach the server'});
        await tick();
        assert.equal(app.error.textContent, 'session.interrupted');
        assert.equal(app.status.hidden, true);
        assert.equal(app.calls.length, 1);
        assert.equal(app.calls[0].body.token, null);
        assert.deepEqual(app.navigations, []);
    }
});
