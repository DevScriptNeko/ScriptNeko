'use strict';
// Actual pinned browser distribution in an isolated VM; no network or app server.
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const assert = require('node:assert/strict');
const {releasePollingTransport, loadPollingTransport} = require('../static/editor-realtime.js');
async function flush() { for (let i = 0; i < 12; ++i) await Promise.resolve(); }
async function main() {
    const requests = [], owned = [], listeners = new Map(), timers = new Map(); let sequence = 0, xhrOpens = 0, ownedReject;
    const scenario = process.argv[2];
    const earlyError = scenario === 'early-error' || scenario === 'body-error';
    const sendOwned = (...args) => { owned.push(args); return new Promise((resolve, reject) => { ownedReject = reject; }); };
    const sandbox = {Headers, onpagehide: null, document: {}, navigator: {},
        location: {protocol: 'http:', hostname: 'localhost', port: '20300', host: 'localhost:20300'},
        XMLHttpRequest: class { constructor() { this.withCredentials = false; }
            open() { ++xhrOpens; throw new Error('Unexpected XHR transport'); } },
        fetch(url, options) { let resolve, reject;
            const promise = new Promise((success, failure) => { resolve = success; reject = failure; });
            requests.push({url, options, reject, headersOnly(text) {
                resolve({ok: true, status: 200, text, headers: {}});
            }, complete(body) {
                resolve({ok: true, status: 200, text: () => Promise.resolve(body), headers: {}});
            }}); return promise; },
        setTimeout(callback, delay) { const id = ++sequence; timers.set(id, {callback, delay}); return id; },
        clearTimeout(id) { timers.delete(id); },
        addEventListener(name, handler) { if (!listeners.has(name)) listeners.set(name, new Set()); listeners.get(name).add(handler); },
        removeEventListener(name, handler) { listeners.get(name)?.delete(handler); }};
    const context = vm.createContext(sandbox);
    const module = new vm.SourceTextModule(fs.readFileSync(path.join(__dirname, '../static/socket.io.esm.min.js'), 'utf8'), {context});
    await module.link(() => { throw new Error('Unexpected external import'); }); await module.evaluate();
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/socket.io.min.js'), 'utf8'), context);
    assert.deepEqual(Object.keys(module.namespace.io).sort(), Object.keys(sandbox.io).sort());
    assert.equal(module.namespace.io.Manager, module.namespace.Manager);
    assert.equal(module.namespace.io.Socket, module.namespace.Socket);
    assert.equal(module.namespace.io.io, module.namespace.io);
    assert.equal(module.namespace.io.connect, module.namespace.io);
    let io;
    const Fetch = await loadPollingTransport({origin: 'http://localhost:20300',
        scriptUrl: 'http://localhost:20300/static/dialogue-editor.js', importModule: async () => module.namespace,
        installIo: factory => { io = factory; },
        fetch: (url, options) => options.method === 'GET' ? sandbox.fetch(url, options) : sendOwned(url, options)});
    const client = io('http://localhost:20300', {autoConnect: false,
        transports: [Fetch], withCredentials: true, upgrade: false, reconnection: false, forceNew: true});
    client.connect(); await flush();
    const initial = requests.find(row => row.options.method === 'GET'); assert.ok(initial);
    assert.equal(initial.options.credentials, 'include');
    initial.complete('0' + JSON.stringify({sid: 'fetch_probe_sid', upgrades: [], pingInterval: 25000,
        pingTimeout: 20000, maxPayload: 65536})); await flush();
    requests.find(row => row.options.method === 'POST').complete('ok'); await flush();
    requests.filter(row => row.options.method === 'GET').at(-1).complete('40' + JSON.stringify({sid: 'namespace_sid'}));
    await flush(); assert.equal(client.connected, true);
    const engine = client.io.engine; client.emit('presence.v1.select', {project_id: 'a'.repeat(32)}); await flush();
    const pending = requests.filter(row => row.options.method === 'POST').at(-1);
    assert.match(pending.options.body, /^42/); assert.equal(engine.transport.writable, false);
    let abortBody;
    if (scenario === 'body-error' || scenario === 'late-body-error') {
        // The headers are available, but page navigation can still interrupt
        // the stream. Exercise the real transport on either side of close.
        const poll = requests.filter(row => row.options.method === 'GET').at(-1);
        poll.headersOnly(() => new Promise((resolve, reject) => {
            abortBody = () => reject(new DOMException('The operation was aborted.', 'AbortError'));
        }));
        await flush();
        assert.equal(typeof abortBody, 'function');
        if (earlyError) {
            abortBody(); await flush();
            assert.equal(engine.readyState, 'closed');
        }
    } else if (earlyError) {
        requests.filter(row => row.options.method === 'GET').at(-1).reject(new TypeError('Synthetic navigation read failure'));
        await flush();
    }
    for (const handler of listeners.get('pagehide') || []) handler({persisted: false});
    const releaseResult = releasePollingTransport(client, {origin: 'http://localhost:20300', fetch: sendOwned});
    assert.equal(releaseResult, !earlyError);
    client.disconnect(); await flush();
    if (scenario === 'late-body-error') {
        const count = requests.length;
        abortBody(); await flush();
        assert.equal(requests.length, count);
    }
    assert.equal(engine.readyState, 'closed'); assert.equal(engine.writeBuffer.length, 0); assert.equal(timers.size, 0);
    assert.equal(owned.length, 1); assert.equal(owned[0][1].body, '1'); assert.equal(owned[0][1].keepalive, true);
    assert.equal(owned[0][1].credentials, 'same-origin'); assert.equal(owned[0][1].mode, 'same-origin');
    const closeRequests = requests.filter(row => row.options.body === '1'); assert.equal(closeRequests.length, 0);
    assert.equal(xhrOpens, 0);
    pending.complete('ok'); ownedReject(new Error('Synthetic navigation cancellation')); await flush();
    assert.equal(engine.readyState, 'closed'); assert.equal(engine.writeBuffer.length, 0); assert.equal(timers.size, 0);
    console.log(JSON.stringify({withCredentials: true, actualTransport: engine.transport.name,
        handshakeCredentials: initial.options.credentials, closeCredentials: owned[0][1].credentials,
        engineState: engine.readyState, bufferedPackets: engine.writeBuffer.length, timers: timers.size, xhrOpens,
        independentKeepaliveRequests: owned.length, ordinaryFetchCloses: closeRequests.length, handledCancelledFetchClose: true,
        matchedPublicFactoryKeys: Object.keys(module.namespace.io).sort()}));
}
main().catch(error => { console.error(error); process.exitCode = 1; });
