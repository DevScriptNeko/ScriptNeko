const test = require('node:test');
const assert = require('node:assert/strict');
const Presence = require('../static/presence-client.js');
const project = 'a'.repeat(32), stream = 'b'.repeat(32), subscription = 'c'.repeat(32);
const user = {participant_id: 'user:1', name: 'QA', color: '#aa2211', is_admin: false,
    user_id: 1, file_key: null, document_id: null, entry_id: null};

function socket() {
    const handlers = new Map(), requests = [], removed = [];
    return {connected: false, handlers, requests, removed, closed: 0,
        on(name, handler) { if (!handlers.has(name)) handlers.set(name, new Set()); handlers.get(name).add(handler); },
        off(name, handler) { removed.push([name, handler]); handlers.get(name)?.delete(handler); },
        dispatch(name, data) { for (const handler of [...(handlers.get(name) || [])]) handler(data); },
        connect() { this.connected = true; this.dispatch('connect'); },
        disconnect() { ++this.closed; this.connected = false; this.dispatch('disconnect'); },
        timeout() { return {emit: (name, body, ack) => requests.push({name, body, ack})}; }
    };
}
async function fixture(overrides = {}) {
    const {create: createRealtime} = require('../static/editor-realtime.js');
    const sockets = [], events = [];
    const record = name => data => events.push([name, data]);
    const owner = createRealtime({projectId: project, userId: 1,
        createSocket: () => { const made = socket(); sockets.push(made); return made; },
        createPresence: Presence.create,
        onSnapshot: (users, self) => events.push(['snapshot', users, self]),
        onJoined: record('joined'), onError: record('error'), onCleanupError: record('cleanup'),
        onConnection: record('connection'), onDirectMessage: record('direct'), onWave: record('wave'),
        onAccountStatus: record('status'), onNotificationsChanged: record('notifications'), onModulesChanged:record('modules'), onGroupMessage: record('group-message'),
        onGroupCreated: record('group-created'), onGroupRemoved: record('group-removed'),
        onGroupRenamed: record('group-renamed'), onEntryUpdated: record('entry'),
        onAttachmentChanged: record('attachment'), onTask: (event, data) => events.push([event, data]),
        ...overrides});
    return {owner, sockets, events};
}

test('suspend releases only its captured transport before local disconnect, once per session', async () => {
    const released = [];
    const {owner, sockets} = await fixture({releaseTransport: client => {
        assert.equal(client.closed, 0); released.push(client);
    }});
    owner.start(); owner.suspend(); owner.suspend();
    assert.deepEqual(released, [sockets[0]]); assert.equal(sockets[0].closed, 1);
    owner.resume(); owner.dispose(); owner.dispose();
    assert.deepEqual(released, sockets); assert.equal(sockets[1].closed, 1);
});

test('a release failure still removes handlers and disconnects the local socket', async () => {
    const {owner, sockets, events} = await fixture({releaseTransport: () => { throw new Error('Synthetic close failure'); }});
    owner.start(); const old = sockets[0]; owner.suspend();
    assert.equal(old.closed, 1);
    for (const handlers of old.handlers.values()) assert.equal(handlers.size, 0);
    assert.equal(events.filter(row => row[0] === 'cleanup').length, 1);
    owner.resume(); assert.equal(sockets[1].connected, true); owner.dispose();
});

function pollingSocket(sid = 'old_engine_sid') {
    return {io: {engine: {id: sid, transport: {name: 'polling', closes: 0, close() { ++this.closes; }},
        opts: {hostname: 'localhost', port: '20300', secure: false, path: '/socket.io/'}}}};
}

test('polling loader installs the matched module before startup and uses only the captured same-origin sibling', async () => {
    const {loadPollingTransport} = require('../static/editor-realtime.js');
    const calls = []; let finish;
    const io = () => { throw new Error('The loader must not create a socket'); }, Fetch = class {};
    const ready = loadPollingTransport({origin: 'http://localhost:20300',
        scriptUrl: 'http://localhost:20300/static/dialogue-editor.js?v=123',
        importModule: url => { calls.push(['import', url]); return new Promise(resolve => { finish = resolve; }); },
        installIo: value => calls.push(['install', value])});
    assert.deepEqual(calls, [['import', 'http://localhost:20300/static/socket.io.esm.min.js']]);
    finish({io, Fetch}); const ownedFetch = await ready;
    assert.equal(Object.getPrototypeOf(ownedFetch), Fetch);
    assert.deepEqual(calls, [['import', 'http://localhost:20300/static/socket.io.esm.min.js'], ['install', io]]);
});

test('polling loader rejects invalid origins, unavailable modules and mismatched exports without an XHR fallback', async () => {
    const {loadPollingTransport} = require('../static/editor-realtime.js');
    const imported = [], installed = [];
    const ports = {origin: 'http://localhost:20300', scriptUrl: 'http://localhost:20300/static/dialogue-editor.js',
        importModule: async url => { imported.push(url); throw new Error('Synthetic missing module'); },
        installIo: value => installed.push(value)};
    await assert.rejects(loadPollingTransport({...ports, scriptUrl: 'https://foreign.invalid/dialogue-editor.js'}), /origin/);
    assert.equal(imported.length, 0);
    await assert.rejects(loadPollingTransport(ports), /Synthetic missing module/);
    for (const exports of [{io() {}}, {Fetch: class {}}, {io: {}, Fetch: class {}}]) {
        await assert.rejects(loadPollingTransport({...ports, importModule: async () => exports}), /exports/);
    }
    assert.equal(installed.length, 0);
});

test('actual matched pinned ESM polling uses credentials and disposes held-POST connections without creating an XHR', () => {
    const {spawnSync} = require('node:child_process'), path = require('node:path');
    const result = spawnSync(process.execPath, ['--experimental-vm-modules',
        path.join(__dirname, 'editor_fetch_transport_vm.cjs')], {encoding: 'utf8', timeout: 15000});
    assert.equal(result.status, 0, result.stderr || result.stdout);
    const proof = JSON.parse(result.stdout);
    assert.equal(proof.withCredentials, true); assert.equal(proof.handshakeCredentials, 'include');
    assert.equal(proof.closeCredentials, 'same-origin'); assert.equal(proof.xhrOpens, 0);
    assert.equal(proof.engineState, 'closed'); assert.equal(proof.bufferedPackets, 0); assert.equal(proof.timers, 0);
    assert.equal(proof.independentKeepaliveRequests, 1); assert.equal(proof.handledCancelledFetchClose, true);
    assert.equal(proof.ordinaryFetchCloses, 0);
});

test('actual matched polling releases an errored connection before pagehide with one authenticated keepalive CLOSE', () => {
    const {spawnSync} = require('node:child_process'), path = require('node:path');
    const result = spawnSync(process.execPath, ['--experimental-vm-modules',
        path.join(__dirname, 'editor_fetch_transport_vm.cjs'), 'early-error'], {encoding: 'utf8', timeout: 15000});
    assert.equal(result.status, 0, result.stderr || result.stdout);
    const proof = JSON.parse(result.stdout);
    assert.equal(proof.engineState, 'closed'); assert.equal(proof.timers, 0); assert.equal(proof.bufferedPackets, 0);
    assert.equal(proof.independentKeepaliveRequests, 1); assert.equal(proof.ordinaryFetchCloses, 0);
    assert.equal(proof.xhrOpens, 0);
});

for (const scenario of ['body-error', 'late-body-error']) {
    test('polling handles a rejected response body without a leaked promise: ' + scenario, () => {
        const {spawnSync} = require('node:child_process'), path = require('node:path');
        const result = spawnSync(process.execPath, ['--unhandled-rejections=strict', '--experimental-vm-modules',
            path.join(__dirname, 'editor_fetch_transport_vm.cjs'), scenario], {encoding: 'utf8', timeout: 15000});
        assert.equal(result.status, 0, result.stderr || result.stdout);
        const proof = JSON.parse(result.stdout);
        assert.equal(proof.engineState, 'closed');
        assert.equal(proof.timers, 0);
        assert.equal(proof.independentKeepaliveRequests, 1);
    });
}

test('polling release sends only an authenticated same-origin keepalive CLOSE for the captured SID', async () => {
    const {releasePollingTransport} = require('../static/editor-realtime.js');
    const calls = [], client = pollingSocket(); let reject;
    const ports = {origin: 'http://localhost:20300', fetch: (...args) => {
        calls.push(args); return new Promise((resolve, failure) => { reject = failure; });
    }};
    assert.equal(releasePollingTransport(client, ports), true);
    assert.equal(releasePollingTransport(client, ports), false);
    assert.deepEqual(calls, [['http://localhost:20300/socket.io/?EIO=4&transport=polling&sid=old_engine_sid', {
        method: 'POST', credentials: 'same-origin', mode: 'same-origin', cache: 'no-store', keepalive: true,
        headers: {'Content-Type': 'text/plain;charset=UTF-8'}, body: '1'
    }]]);
    client.io.engine = pollingSocket('replacement_sid').io.engine;
    reject(new Error('Synthetic network failure')); await Promise.resolve(); await Promise.resolve();
    assert.equal(calls.length, 1); assert.equal(client.io.engine.id, 'replacement_sid');
    assert.equal(releasePollingTransport(client, ports), true);
    assert.equal(calls[1][0].endsWith('sid=replacement_sid'), true);
    reject(new Error('Synthetic replacement failure')); await Promise.resolve();
});

test('a synchronous keepalive failure still finalizes the captured public local transport', () => {
    const {releasePollingTransport} = require('../static/editor-realtime.js'), client = pollingSocket();
    assert.equal(releasePollingTransport(client, {origin: 'http://localhost:20300',
        fetch: () => { throw new TypeError('Synthetic keepalive unavailable'); }}), false);
    assert.equal(client.io.engine.transport.closes, 1);
});

test('polling release refuses foreign origin/path, nonpolling and invalid identities without a request', () => {
    const {releasePollingTransport} = require('../static/editor-realtime.js');
    const calls = [], ports = {origin: 'http://localhost:20300', fetch: (...args) => calls.push(args)};
    const variants = [null, {}, {io: {}}, pollingSocket(''), pollingSocket('bad&id'), pollingSocket('x'.repeat(129))];
    for (const patch of [{hostname: 'attacker.invalid'}, {port: '20301'}, {secure: true},
        {hostname: 'user@localhost'}, {path: '/api/v1/projects'}, {path: '/socket.io/?other=1'}]) {
        const client = pollingSocket(); Object.assign(client.io.engine.opts, patch); variants.push(client);
    }
    const websocket = pollingSocket(); websocket.io.engine.transport.name = 'websocket'; variants.push(websocket);
    for (const client of variants) assert.equal(releasePollingTransport(client, ports), false);
    assert.equal(releasePollingTransport(pollingSocket(), {...ports, origin: 'http://localhost:20300/extra'}), false);
    assert.equal(calls.length, 0);
});

test('polling release preserves canonical default-port and IPv6 loopback origins', async () => {
    const {releasePollingTransport} = require('../static/editor-realtime.js');
    for (const [origin, hostname, port, secure] of [['https://localhost', 'localhost', '443', true],
        ['http://[::1]:20300', '::1', '20300', false], ['http://[::1]:20300', '[::1]', '20300', false]]) {
        const client = pollingSocket(), calls = [];
        Object.assign(client.io.engine.opts, {hostname, port, secure});
        assert.equal(releasePollingTransport(client, {origin, fetch: (...args) => {
            calls.push(args); return Promise.resolve(); }}), true);
        assert.equal(new URL(calls[0][0]).origin, origin);
    }
    await Promise.resolve();
});

function vendoredPolling(origin = 'http://localhost:20300') {
    const fs = require('node:fs'), vm = require('node:vm');
    const listeners = new Map(), requests = [], timers = new Map(); let sequence = 0;
    class Xhr {
        constructor() { this.withCredentials = false; this.readyState = 0; }
        open(method, url) { this.method = method; this.url = url; }
        setRequestHeader() {}
        send(body) { this.body = body; requests.push(this); }
        complete(body) { this.status = 200; this.responseText = body; this.readyState = 4; this.onreadystatechange?.(); }
        abort() {}
        getResponseHeader() { return 'text/plain'; }
    }
    const url = new URL(origin);
    const sandbox = {XMLHttpRequest: Xhr, document: {}, navigator: {}, onpagehide: null,
        location: {protocol: url.protocol, hostname: url.hostname, port: url.port, host: url.host},
        setTimeout(callback, delay) { const timer = {id: ++sequence, unref() {}};
            timers.set(timer.id, {callback, delay}); return timer; },
        clearTimeout(timer) { timers.delete(timer?.id); },
        addEventListener(name, handler) { if (!listeners.has(name)) listeners.set(name, []); listeners.get(name).push(handler); },
        removeEventListener() {}};
    vm.runInNewContext(fs.readFileSync(require.resolve('../static/socket.io.min.js'), 'utf8'), sandbox);
    return {io: sandbox.io, requests, listeners, timers};
}

test('actual vendored constructors retain same-origin IPv6 and HTTP/HTTPS default-port close support', async t => {
    const {releasePollingTransport} = require('../static/editor-realtime.js');
    for (const origin of ['http://localhost', 'https://localhost', 'http://[::1]', 'https://[::1]',
        'http://[::1]:20300', 'https://[::1]:20300']) {
        const {io, requests} = vendoredPolling(origin), calls = [];
        const client = io(origin, {autoConnect: false, transports: ['polling'], upgrade: false, reconnection: false});
        client.connect();
        requests[0].complete('0' + JSON.stringify({sid: 'actual_origin_sid', upgrades: [], pingInterval: 25000,
            pingTimeout: 20000, maxPayload: 65536}));
        assert.equal(releasePollingTransport(client, {origin, fetch: (...args) => {
            calls.push(args); return Promise.resolve(); }}), true);
        assert.equal(new URL(calls[0][0]).origin, origin);
        t.diagnostic(JSON.stringify({origin, actualHostname: client.io.engine.opts.hostname,
            actualPort: client.io.engine.opts.port, actualSecure: client.io.engine.opts.secure}));
    }
    await Promise.resolve();
});

test('actual vendored polling pagehide detaches POST drain, but owned keepalive release still reaches its old SID', async () => {
    const {io, requests, listeners, timers} = vendoredPolling();
    const client = io('http://localhost:20300', {autoConnect: false, transports: ['polling'],
        upgrade: false, reconnection: false});
    client.connect();
    requests[0].complete('0' + JSON.stringify({sid: 'held_post_engine', upgrades: [], pingInterval: 25000,
        pingTimeout: 20000, maxPayload: 65536}));
    requests.find(row => row.method === 'POST').complete('ok');
    requests.filter(row => row.method === 'GET').at(-1).complete('40' + JSON.stringify({sid: 'namespace_sid'}));
    await Promise.resolve(); assert.equal(client.connected, true);
    client.emit('presence.v1.select', {project_id: project});
    const pending = requests.filter(row => row.method === 'POST').at(-1);
    assert.match(pending.body, /^42/);
    assert.deepEqual([...timers.values()].map(timer => timer.delay), [45000]);
    for (const handler of listeners.get('pagehide')) handler({persisted: true});
    const {releasePollingTransport} = require('../static/editor-realtime.js'), released = [];
    assert.equal(releasePollingTransport(client, {origin: 'http://localhost:20300',
        fetch: (...args) => { released.push(args); return Promise.resolve(); }}), true);
    client.disconnect(); pending.complete('ok'); await Promise.resolve();
    assert.equal(client.io.engine.readyState, 'closed');
    assert.equal(client.io.engine.writeBuffer.length, 0); assert.equal(timers.size, 0);
    assert.equal(requests.some(row => row.body === '41'), false);
    assert.equal(released.length, 1); assert.match(released[0][0], /sid=held_post_engine$/);
    assert.equal(released[0][1].body, '1'); assert.equal(released[0][1].keepalive, true);
});
async function join(client, revision = 0) {
    const request = client.requests.filter(row => row.name === 'presence.v1.join').at(-1);
    request.ack(null, {success: true, project_id: project, stream_id: stream, subscription_id: subscription,
        participant_id: 'user:1', snapshot: {project_id: project, stream_id: stream,
            subscription_id: subscription, revision, users: [user]}});
    await Promise.resolve(); await Promise.resolve();
}
function subscribe(client, accountStream = 'account-stream', accountSubscription = 'account-subscription') {
    client.requests.filter(row => row.name === 'account.v1.subscribe').at(-1).ack(null,
        {success: true, user_id: 1, stream_id: accountStream, subscription_id: accountSubscription});
}

test('20 mounted owners each use one socket, remove exact handlers, and reject queued callbacks after dispose', async () => {
    for (let cycle = 0; cycle < 20; ++cycle) {
        const {owner, sockets, events} = await fixture();
        owner.start(); owner.start();
        assert.equal(sockets.length, 1);
        const client = sockets[0];
        await join(client); subscribe(client);
        for (const handlers of client.handlers.values()) assert.equal(handlers.size, 1);
        const queued = [...client.handlers.get('chat_message')][0];
        client.dispatch('chat_message', {message: {id: cycle + 1}});
        assert.equal(events.filter(row => row[0] === 'direct').length, 1);
        owner.dispose(); owner.dispose();
        assert.equal(client.closed, 1);
        for (const handlers of client.handlers.values()) assert.equal(handlers.size, 0);
        const previous = events.length;
        queued({message: {id: 999}});
        await join(client, 10);
        assert.equal(events.length, previous);
        assert.equal(owner.snapshot().length, 0);
        assert.equal(await owner.wave('user:2'), false);
        assert.throws(() => owner.start(), /disposed/);
    }
});

test('account-wide direct messages and project-scoped events retain different boundaries', async () => {
    const {owner, sockets, events} = await fixture(); owner.start();
    const client = sockets[0]; await join(client);
    client.dispatch('chat_message', {project_id: 'other', from_user_id: 2});
    const scoped = ['chat_group_message', 'chat_group_created', 'chat_group_removed', 'chat_group_renamed',
        'entry_updated', 'attachment_changed', 'task_created', 'task_updated', 'task_deleted', 'task_comment_added'];
    const previous = events.length;
    for (const name of scoped) client.dispatch(name, {project_id: 'other'});
    assert.equal(events.length, previous);
    assert.equal(events.filter(row => row[0] === 'direct').length, 1);
    for (const name of scoped) client.dispatch(name, {project_id: project});
    assert.equal(events.length, previous + scoped.length);
    client.connected = false; client.dispatch('chat_message', {});
    assert.equal(events.filter(row => row[0] === 'direct').length, 1);
    owner.dispose();
});

test('module invalidation hints require the current account subscription or matching project scope',async()=>{
    const {owner,sockets,events}=await fixture();owner.start();const client=sockets[0];
    const account={kind:'account',subject_id:1,subscription_id:'account-subscription'};
    const ownProject={kind:'project',subject_id:project,project_id:project};
    client.dispatch('modules.v1.changed',account);client.dispatch('modules.v1.changed',{...ownProject,project_id:'other'});
    assert.equal(events.filter(row=>row[0]==='modules').length,0);
    subscribe(client);await join(client);
    for(const data of [{...account,subject_id:2},{...account,subscription_id:'old'},{...account,kind:'other'},{...ownProject,subject_id:'other'},{...ownProject,project_id:'other'},null])client.dispatch('modules.v1.changed',data);
    assert.equal(events.filter(row=>row[0]==='modules').length,0);
    client.dispatch('modules.v1.changed',account);client.dispatch('modules.v1.changed',ownProject);
    assert.deepEqual(events.filter(row=>row[0]==='modules').map(row=>row[1]),[{kind:'account',subject_id:1},{kind:'project',subject_id:project}]);
    const queued=[...client.handlers.get('modules.v1.changed')][0];owner.suspend();queued(account);assert.equal(events.filter(row=>row[0]==='modules').length,2);owner.dispose();
});

test('reconnect ignores delayed account ACK and noncurrent subscription/revision', async () => {
    const {owner, sockets, events} = await fixture(); owner.start();
    const client = sockets[0], firstAck = client.requests.find(row => row.name === 'account.v1.subscribe').ack;
    client.disconnect(); client.connect();
    firstAck(null, {success: true, user_id: 1, stream_id: 'old', subscription_id: 'old'});
    client.dispatch('account.v1.status', {stream_id: 'old', subscription_id: 'old', user_id: 2, revision: 1});
    assert.equal(events.filter(row => row[0] === 'status').length, 0);
    subscribe(client);
    const status = {stream_id: 'account-stream', subscription_id: 'account-subscription', user_id: 2, revision: 3};
    client.dispatch('account.v1.status', status);
    client.dispatch('account.v1.status', {...status, revision: 2});
    client.dispatch('account.v1.status', status);
    client.dispatch('account.v1.status', {...status, revision: 4, subscription_id: 'old'});
    assert.equal(events.filter(row => row[0] === 'status').length, 1);
    client.disconnect(); client.connect(); subscribe(client);
    client.dispatch('account.v1.status', {...status, revision: 1});
    assert.equal(events.filter(row => row[0] === 'status').length, 2);
    owner.dispose();
});

test('notification invalidations require this account subscription and increasing revisions; reconnect reconciles once', async () => {
    const {owner, sockets, events} = await fixture(); owner.start();
    const client = sockets[0];
    const hint = {stream_id: 'account-stream', subscription_id: 'account-subscription', user_id: 1, revision: 10};
    client.dispatch('notifications.v1.changed', hint);
    assert.equal(events.filter(row => row[0] === 'notifications').length, 0);
    subscribe(client);
    assert.equal(events.filter(row => row[0] === 'notifications').length, 1);
    for (const data of [{...hint, user_id: 2}, {...hint, subscription_id: 'old'}, {...hint, stream_id: 'old'},
        {...hint, revision: -1}, {...hint, revision: 1.5}, null]) client.dispatch('notifications.v1.changed', data);
    assert.equal(events.filter(row => row[0] === 'notifications').length, 1);
    client.dispatch('notifications.v1.changed', hint);
    client.dispatch('notifications.v1.changed', hint);
    client.dispatch('notifications.v1.changed', {...hint, revision: 9});
    assert.equal(events.filter(row => row[0] === 'notifications').length, 2);
    const queued = [...client.handlers.get('notifications.v1.changed')][0];
    client.disconnect(); client.dispatch('notifications.v1.changed', {...hint, revision: 11});
    client.connect(); subscribe(client); client.dispatch('notifications.v1.changed', {...hint, revision: 1});
    assert.equal(events.filter(row => row[0] === 'notifications').length, 4);
    owner.suspend(); owner.resume(); queued({...hint, revision: 99});
    assert.equal(events.filter(row => row[0] === 'notifications').length, 4);
    owner.dispose();
});

test('suspend/resume replaces session once; late join cannot populate the new view', async () => {
    const {owner, sockets, events} = await fixture(); owner.start();
    const old = sockets[0]; owner.suspend(); owner.resume(); owner.resume();
    assert.equal(sockets.length, 2); assert.equal(old.closed, 1);
    const count = events.length;
    await join(old);
    assert.equal(events.length, count);
    await join(sockets[1]);
    assert.equal(owner.participantId(), 'user:1');
    const snapshot = owner.snapshot();
    assert.equal(snapshot[0].name, 'QA');
    assert.equal(Object.isFrozen(snapshot), true); assert.equal(Object.isFrozen(snapshot[0]), true);
    assert.equal(events.filter(row => row[0] === 'joined').length, 1);
    owner.dispose();
});

test('wave only reaches the addressee in the current presence subscription', async () => {
    const {owner, sockets, events} = await fixture(); owner.start(); await join(sockets[0]);
    const wave = {project_id: project, stream_id: stream, subscription_id: subscription,
        to_participant_id: 'user:1', from_name: 'QA 2'};
    sockets[0].dispatch('presence.v1.wave', {...wave, to_participant_id: 'user:2'});
    sockets[0].dispatch('presence.v1.wave', {...wave, subscription_id: 'd'.repeat(32)});
    sockets[0].dispatch('presence.v1.wave', wave);
    assert.deepEqual(events.filter(row => row[0] === 'wave'), [['wave', 'QA 2']]); owner.dispose();
});

test('cleanup failure still removes remaining handlers, invalidates presence, and closes the socket', async () => {
    const {owner, sockets, events} = await fixture(); owner.start(); await join(sockets[0]);
    const client = sockets[0], off = client.off;
    let failed = false;
    client.off = function(name, handler) { if (!failed) { failed = true; throw new Error('fixture'); } off.call(this, name, handler); };
    const count = client.handlers.size;
    owner.dispose();
    assert.equal(client.removed.length, count - 1);
    assert.equal(client.closed, 1); assert.equal(owner.participantId(), null);
    assert.equal(events.filter(row => row[0] === 'cleanup').length, 1);
    const previous = events.length;
    client.dispatch('connect');
    assert.equal(events.length, previous);
});

test('translation listeners share the socket and become ready only after the current presence join ACK', async () => {
    const {owner, sockets} = await fixture(), signals = [];
    const release = owner.subscribeTranslation(signal => signals.push(signal));
    assert.deepEqual(signals, [{ready: false}]);
    owner.start(); assert.equal(sockets.length, 1);
    const client = sockets[0], hint = {project_id: project, job_id: 'e'.repeat(32), batch_id: 'f'.repeat(32), area: 'logs'};
    client.dispatch('translation_changed', hint); assert.equal(signals.length, 1);
    await join(client); assert.deepEqual(signals[1], {ready: true});
    client.dispatch('translation_changed', hint);
    assert.deepEqual(signals[2], {ready: true, change: hint});
    assert.equal(Object.isFrozen(signals[2]), true); assert.equal(Object.isFrozen(signals[2].change), true);
    for (const invalid of [{...hint, project_id: 'other'}, {...hint, job_id: 'bad'}, {...hint, batch_id: ''},
        {...hint, area: 'other'}, {...hint, batch_id: 2}, null]) client.dispatch('translation_changed', invalid);
    assert.equal(signals.length, 3);
    const joined = []; owner.subscribeTranslation(signal => joined.push(signal));
    assert.deepEqual(joined, [{ready: true}]); assert.equal(sockets.length, 1);
    release(); client.dispatch('translation_changed', {...hint, batch_id: null, area: 'workspace'});
    assert.equal(signals.length, 3); assert.equal(joined.length, 2);
    owner.dispose(); assert.equal(joined.at(-1).ready, false);
});

test('translation readiness resets on reconnect and suspend, rejecting late events and old join ACKs', async () => {
    const {owner, sockets} = await fixture(), signals = [];
    owner.subscribeTranslation(signal => signals.push(signal)); owner.start(); await join(sockets[0]);
    const client = sockets[0], hint = {project_id: project, job_id: 'e'.repeat(32), batch_id: null, area: 'workspace'};
    client.disconnect(); assert.equal(signals.at(-1).ready, false);
    client.dispatch('translation_changed', hint); client.connect(); client.dispatch('translation_changed', hint);
    assert.equal(signals.length, 3); await join(client); assert.equal(signals.at(-1).ready, true);
    const late = [...client.handlers.get('translation_changed')][0];
    owner.suspend(); assert.equal(signals.at(-1).ready, false); owner.resume();
    const count = signals.length; late(hint); await join(client); assert.equal(signals.length, count);
    await join(sockets[1]); sockets[1].dispatch('translation_changed', hint);
    assert.deepEqual(signals.at(-1), {ready: true, change: hint}); owner.dispose();
});

test('a failed presence join does not enable translation hints', async () => {
    const {owner, sockets} = await fixture(), signals = [];
    owner.subscribeTranslation(signal => signals.push(signal)); owner.start();
    sockets[0].requests.find(row => row.name === 'presence.v1.join').ack(null, {success: false, error: 'fixture denied'});
    await Promise.resolve(); await Promise.resolve();
    sockets[0].dispatch('translation_changed', {project_id: project, job_id: 'e'.repeat(32), batch_id: null, area: 'logs'});
    assert.deepEqual(signals, [{ready: false}]); owner.dispose();
});

test('AI workflow hints require the current project join and reject stale sockets', async () => {
    const {owner,sockets}=await fixture(), events=[];
    const previousDispatch=global.dispatchEvent, previousEvent=global.CustomEvent;
    global.CustomEvent=class {constructor(type,options){this.type=type;this.detail=options.detail;}};
    global.dispatchEvent=event=>{events.push(event);return true;};
    try {
        owner.start();const client=sockets[0], valid={project_id:project,run_id:'f'.repeat(32)};
        client.dispatch('ai_team_changed',valid);assert.equal(events.length,0);
        await join(client);
        client.dispatch('ai_team_changed',{...valid,project_id:'d'.repeat(32)});
        client.dispatch('ai_team_changed',{...valid,run_id:'bad'});assert.equal(events.length,0);
        client.dispatch('ai_team_changed',valid);
        assert.equal(events.length,1);assert.equal(events[0].type,'ai-team:changed');
        assert.deepEqual(events[0].detail,valid);assert.ok(Object.isFrozen(events[0].detail));
        const late=[...client.handlers.get('ai_team_changed')][0];
        owner.suspend();late(valid);assert.equal(events.length,1);
    } finally {owner.dispose();global.dispatchEvent=previousDispatch;global.CustomEvent=previousEvent;}
});

test('tag invalidations require a joined project, a bounded entry ID and the current socket', async () => {
    const {owner,sockets}=await fixture(),events=[];
    const previousDispatch=global.dispatchEvent,previousEvent=global.CustomEvent;
    global.CustomEvent=class {constructor(type,options){this.type=type;this.detail=options.detail;}};
    global.dispatchEvent=event=>events.push(event);
    try {
        owner.start();const client=sockets[0],valid={project_id:project,entry_id:1};
        client.dispatch('dialogue_tags_changed',valid);assert.equal(events.length,0);
        await join(client);
        for(const entry_id of [0,-1,'1',Number.MAX_SAFE_INTEGER+1])client.dispatch('dialogue_tags_changed',{...valid,entry_id});
        client.dispatch('dialogue_tags_changed',{...valid,project_id:'d'.repeat(32)});assert.equal(events.length,0);
        client.dispatch('dialogue_tags_changed',valid);
        client.dispatch('dialogue_tags_changed',{...valid,entry_id:null});
        assert.equal(events.length,2);assert.equal(events[0].type,'dialogue-tags:changed');
        assert.ok(Object.isFrozen(events[0].detail));
        const late=[...client.handlers.get('dialogue_tags_changed')][0];
        owner.suspend();late(valid);assert.equal(events.length,2);
    } finally {owner.dispose();global.dispatchEvent=previousDispatch;global.CustomEvent=previousEvent;}
});
