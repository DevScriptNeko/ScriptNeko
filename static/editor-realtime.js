/* One editor transport owner; panel state and command receipts belong to their controllers. */
(function (root) {
    'use strict';
/** @typedef {import('../docs/editor-realtime.d.ts').Ports} Ports */
/** @typedef {import('../docs/editor-realtime.d.ts').Session} Session */
/** @typedef {import('../docs/editor-realtime.d.ts').Participant} Participant */
/** @typedef {import('../docs/editor-realtime.d.ts').TranslationSignal} TranslationSignal */

/** @param {unknown} value @returns {value is Record<string, unknown>} */
function record(value) { return value !== null && typeof value === 'object' && !Array.isArray(value); }

/** Load the matched public factory/Fetch transport from the pinned sibling asset.
 * Do not combine transports from independently minified Socket.IO bundles.
 * @param {import('../docs/editor-realtime.d.ts').PollingLoaderPorts} ports
 * @returns {Promise<import('../docs/editor-realtime.d.ts').PollingTransportConstructor>}
 */
async function loadPollingTransport(ports) {
    const origin = new URL(ports.origin), script = new URL(ports.scriptUrl);
    if (!['http:', 'https:'].includes(origin.protocol) || origin.origin !== ports.origin ||
        script.origin !== origin.origin || script.username || script.password) {
        throw new Error('Invalid polling module origin');
    }
    const url = new URL('socket.io.esm.min.js', script);
    const loaded = await ports.importModule(url.href);
    if (!record(loaded) || typeof loaded.io !== 'function' || typeof loaded.Fetch !== 'function') {
        throw new Error('Invalid polling module exports');
    }
    const paired = /** @type {import('../docs/editor-realtime.d.ts').PollingModule} */(/** @type {unknown} */(loaded));
    // Keep the paired transport's URI, packet decoder and ordinary POSTs.
    // Only CLOSE uses keepalive.
    class OwnedFetch extends paired.Fetch {
        /** @type {import('../docs/editor-realtime.d.ts').PollingEngine | undefined} */
        #ownedEngine;
        /** @param {unknown} options */
        constructor(options) {
            super(options);
            this.#ownedEngine = record(options) && record(options.socket)
                ? /** @type {import('../docs/editor-realtime.d.ts').PollingEngine} */(options.socket) : undefined;
        }
        async doPoll() {
            // Fetch in the pinned browser bundle catches a rejected request,
            // but leaves response.text() detached. The stream can still fail
            // after HTTP 200, including when a page closes during a long poll.
            let body;
            try {
                const response = await ports.fetch(this.uri(), {
                    method: 'GET', headers: new Headers(this.opts.extraHeaders),
                    credentials: this.opts.withCredentials ? 'include' : 'omit',
                    mode: 'same-origin'
                });
                if (!response.ok) throw response.status;
                body = await response.text();
            } catch (error) {
                if (this.readyState !== 'closed') this.onError('fetch read error', error);
                return;
            }
            if (this.readyState !== 'closed') this.onData(body);
        }
        doClose() {
            try { sendPollingClose(this.#ownedEngine, ports); } catch { /* Local close must still finish. */ }
        }
    }
    ports.installIo(paired.io);
    return OwnedFetch;
}

/** @type {WeakMap<object, string>} */
const releasedTransports = new WeakMap();
/** @param {import('../docs/editor-realtime.d.ts').PollingEngine | undefined} engine
 * @param {string} ownOrigin */
function pollingCloseRequest(engine, ownOrigin) {
    const options = engine?.opts, sid = engine?.id;
    if (!engine || engine.transport?.name !== 'polling' || typeof sid !== 'string' ||
        !/^[A-Za-z0-9_-]{1,128}$/.test(sid) || !options || typeof options.secure !== 'boolean' ||
        typeof options.hostname !== 'string' || !options.hostname ||
        !['string', 'number'].includes(typeof options.port) ||
        !['/socket.io', '/socket.io/'].includes(options.path)) return null;
    const origin = new URL(ownOrigin);
    if (!['http:', 'https:'].includes(origin.protocol) || origin.origin !== ownOrigin) return null;
    const hostname = options.hostname.includes(':') && !options.hostname.startsWith('[')
        ? '[' + options.hostname + ']' : options.hostname;
    const target = new URL((options.secure ? 'https://' : 'http://') + hostname + ':' + options.port);
    if (target.username || target.password || target.origin !== origin.origin) return null;
    const url = new URL('/socket.io/', origin);
    url.search = new URLSearchParams({EIO: '4', transport: 'polling', sid}).toString();
    return {url: url.href, sid};
}
/** Network-only existing authenticated CLOSE; never invokes local cleanup.
 * @param {import('../docs/editor-realtime.d.ts').PollingEngine | undefined} engine
 * @param {import('../docs/editor-realtime.d.ts').PollingReleasePorts} ports */
function sendPollingClose(engine, ports) {
    const request = pollingCloseRequest(engine, ports.origin);
    if (!engine || !request || releasedTransports.get(engine) === request.sid) return false;
    releasedTransports.set(engine, request.sid);
    void Promise.resolve(ports.fetch(request.url, {method: 'POST', credentials: 'same-origin',
        mode: 'same-origin', cache: 'no-store', keepalive: true,
        headers: {'Content-Type': 'text/plain;charset=UTF-8'}, body: '1'})).catch(() => {});
    return true;
}
/** Release an owned polling connection independently of its XHR drain queue.
 * Socket.IO's pagehide cleanup detaches pending XHR callbacks; ordinary close
 * can then wait forever for a drain that will never be delivered.
 * @param {import('../docs/editor-realtime.d.ts').Socket} socket
 * @param {import('../docs/editor-realtime.d.ts').PollingReleasePorts} ports
 */
function releasePollingTransport(socket, ports) {
    try {
        const engine = socket?.io?.engine;
        if (!engine || !pollingCloseRequest(engine, ports.origin) || releasedTransports.get(engine) === engine.id) return false;
        try { return sendPollingClose(engine, ports); } finally {
            // Public transport close bypasses the abandoned engine drain queue
            // and synchronously releases this old engine's ping timer/listeners.
            engine.transport?.close?.();
        }
    } catch { return false; }
}

/** One physical socket and the current subscription, independent of panel state.
 * @param {Ports} ports */
function create(ports) {
    /** @type {Session | null} */
    let session = null;
    let disposed = false;
    /** @type {ReadonlyArray<Readonly<Participant>>} */
    let users = Object.freeze([]);
    /** @type {Set<(signal: Readonly<TranslationSignal>) => void>} */
    const translationListeners = new Set();
    const reportCleanup = () => { try { ports.onCleanupError(); } catch {} };
    /** @param {() => void} action */
    const cleanup = action => { try { action(); } catch { reportCleanup(); } };
    /** @param {Session} own */
    const current = own => session === own && own.active && !disposed;
    /** @param {Readonly<TranslationSignal>} signal */
    const notifyTranslation = signal => {
        const frozen = Object.freeze(signal);
        for (const listener of translationListeners) cleanup(() => listener(frozen));
    };
    /** @param {Session} own @param {boolean} ready */
    const translationReady = (own, ready) => {
        if (own.translationReady === ready) return;
        own.translationReady = ready;
        notifyTranslation({ready});
    };

    function start() {
        if (disposed) throw new Error('Realtime owner is disposed');
        if (session) return;
        const socket = ports.createSocket();
        /** @type {Session} */
        const own = {socket, active: true, presence: null, translationReady: false, handlers: new Map(),
            accountVersions: new Map(), accountStream: null, accountSubscription: null,
            accountGeneration: 0, notificationRevision: -1};
        session = own;
        /** @param {string} event @param {(data: unknown) => void} callback */
        const bind = (event, callback) => {
            /** @param {unknown} data */
            const handler = data => { if (current(own)) callback(data); };
            own.handlers.set(event, handler);
            socket.on(event, handler);
        };
        const invalidateAccount = () => {
            ++own.accountGeneration;
            own.accountStream = own.accountSubscription = null;
            own.accountVersions.clear();
            own.notificationRevision = -1;
        };
        try {
            own.presence = ports.createPresence({socket, projectId: ports.projectId,
                onSnapshot: snapshot => {
                    if (!current(own)) return;
                    users = Object.freeze(snapshot.map(user => Object.freeze({...user})));
                    ports.onSnapshot(users, own.presence?.participantId ?? null);
                },
                onJoined: () => { if (current(own) && socket.connected) { translationReady(own, true); ports.onJoined(); } },
                onError: message => { if (current(own)) ports.onError(message); }});
            const connected = () => {
                translationReady(own, false);
                invalidateAccount();
                void own.presence?.connect();
                const attempt = own.accountGeneration;
                if (ports.userId !== null) socket.timeout(5000).emit('account.v1.subscribe', {}, (error, result) => {
                    if (current(own) && socket.connected && attempt === own.accountGeneration &&
                        !error && record(result) && result.success === true && result.user_id === ports.userId &&
                        typeof result.stream_id === 'string' && typeof result.subscription_id === 'string') {
                        own.accountStream = result.stream_id;
                        own.accountSubscription = result.subscription_id;
                        ports.onNotificationsChanged();
                    }
                });
                ports.onConnection(true);
            };
            bind('connect', connected);
            bind('disconnect', () => {
                translationReady(own, false);
                invalidateAccount();
                own.presence?.disconnect();
                ports.onConnection(false);
            });
            // Direct messages are account-wide. Never apply the project filter here.
            bind('chat_message', data => { if (socket.connected) ports.onDirectMessage(data); });
            /** @type {Record<string, (data: unknown) => void>} */
            const projectEvents = {
                chat_group_message: ports.onGroupMessage,
                chat_group_created: ports.onGroupCreated,
                chat_group_removed: ports.onGroupRemoved,
                chat_group_renamed: ports.onGroupRenamed,
                entry_updated: ports.onEntryUpdated,
                attachment_changed: ports.onAttachmentChanged,
                task_created: data => ports.onTask('task_created', data),
                task_updated: data => ports.onTask('task_updated', data),
                task_deleted: data => ports.onTask('task_deleted', data),
                task_comment_added: data => ports.onTask('task_comment_added', data)
            };
            for (const [event, callback] of Object.entries(projectEvents)) {
                bind(event, data => { if (own.presence?.projectEvent(data)) callback(data); });
            }
            bind('translation_changed', data => {
                if (!own.translationReady || !own.presence?.projectEvent(data) || !record(data) ||
                    data.project_id !== ports.projectId || typeof data.job_id !== 'string' || !/^[a-f0-9]{32}$/.test(data.job_id) ||
                    !(data.batch_id === null || typeof data.batch_id === 'string' && /^[a-f0-9]{32}$/.test(data.batch_id)) ||
                    !(data.area === 'logs' || data.area === 'workspace')) return;
                notifyTranslation({ready: true, change: Object.freeze({project_id: ports.projectId,
                    job_id: data.job_id, batch_id: data.batch_id, area: data.area})});
            });
            bind('ai_team_changed', data => {
                if (!own.translationReady || !own.presence?.projectEvent(data) || !record(data) ||
                    data.project_id !== ports.projectId || typeof data.run_id !== 'string' || !/^[a-f0-9]{32}$/.test(data.run_id)) return;
                root.dispatchEvent(new CustomEvent('ai-team:changed', {detail: Object.freeze({
                    project_id: ports.projectId, run_id: data.run_id})}));
            });
            bind('dialogue_tags_changed', data => {
                if (!own.translationReady || !own.presence?.projectEvent(data) || !record(data) ||
                    data.project_id !== ports.projectId || !(data.entry_id === null ||
                    typeof data.entry_id === 'number' && Number.isSafeInteger(data.entry_id) && data.entry_id > 0)) return;
                root.dispatchEvent(new CustomEvent('dialogue-tags:changed', {detail: Object.freeze({
                    project_id: ports.projectId, entry_id: data.entry_id})}));
            });
            bind('project_graphics_changed', data => {
                if (!own.translationReady || !own.presence?.projectEvent(data) || !record(data) ||
                    data.project_id !== ports.projectId || typeof data.graphic_id !== 'string' || !/^[a-f0-9]{32}$/.test(data.graphic_id)) return;
                root.dispatchEvent(new CustomEvent('graphics:changed', {detail: Object.freeze({
                    project_id: ports.projectId, graphic_id: data.graphic_id})}));
            });
            bind('account.v1.status', data => {
                if (!socket.connected || own.accountStream === null || own.accountSubscription === null || !record(data) ||
                    data.stream_id !== own.accountStream || data.subscription_id !== own.accountSubscription ||
                    typeof data.user_id !== 'number' || !Number.isSafeInteger(data.user_id) ||
                    typeof data.revision !== 'number' || !Number.isSafeInteger(data.revision) ||
                    data.revision <= (own.accountVersions.get(data.user_id) ?? -1)) return;
                own.accountVersions.set(data.user_id, data.revision);
                ports.onAccountStatus(data);
            });
            bind('notifications.v1.changed', data => {
                if (!socket.connected || own.accountStream === null || own.accountSubscription === null || !record(data) ||
                    data.stream_id !== own.accountStream || data.subscription_id !== own.accountSubscription ||
                    data.user_id !== ports.userId || typeof data.revision !== 'number' ||
                    !Number.isSafeInteger(data.revision) || data.revision < 0 || data.revision <= own.notificationRevision) return;
                own.notificationRevision = data.revision;
                ports.onNotificationsChanged();
            });
            bind('modules.v1.changed', data => {
                if(!socket.connected || !record(data))return;
                if(data.kind==='account' && ports.userId!==null && data.subject_id===ports.userId && own.accountSubscription!==null && data.subscription_id===own.accountSubscription){
                    ports.onModulesChanged?.(Object.freeze({kind:'account',subject_id:ports.userId}));
                }else if(data.kind==='project' && data.subject_id===ports.projectId && data.project_id===ports.projectId && own.presence?.projectEvent(data)){
                    ports.onModulesChanged?.(Object.freeze({kind:'project',subject_id:ports.projectId}));
                }
            });
            bind('presence.v1.snapshot', data => own.presence?.accept(data));
            bind('presence.v1.wave', data => {
                if (record(data) && own.presence?.scope(data) && data.to_participant_id === own.presence.participantId &&
                    typeof data.from_name === 'string')
                    ports.onWave(data.from_name);
            });
            if (socket.connected) connected();
            else socket.connect();
        } catch (error) {
            stop();
            throw error;
        }
    }

    function stop() {
        const own = session;
        if (!own) return;
        // Invalidate before cleanup: a queued ACK/event belongs to the old session.
        session = null;
        own.active = false;
        translationReady(own, false);
        ++own.accountGeneration;
        own.accountStream = own.accountSubscription = null;
        own.accountVersions.clear();
        users = Object.freeze([]);
        cleanup(() => ports.onSnapshot(users, null));
        cleanup(() => ports.onConnection(false));
        for (const [event, handler] of own.handlers) cleanup(() => own.socket.off(event, handler));
        own.handlers.clear();
        cleanup(() => own.presence?.disconnect());
        cleanup(() => ports.releaseTransport?.(own.socket));
        cleanup(() => own.socket.disconnect());
    }

    return Object.freeze({start, suspend: stop, resume: start,
        dispose() { if (!disposed) { disposed = true; stop(); translationListeners.clear(); } },
        /** @param {(signal: Readonly<TranslationSignal>) => void} listener */
        subscribeTranslation(listener) {
            if (disposed) { cleanup(() => listener(Object.freeze({ready: false}))); return () => {}; }
            translationListeners.add(listener);
            cleanup(() => listener(Object.freeze({ready: !!session?.translationReady})));
            return () => { translationListeners.delete(listener); };
        },
        /** @param {string | null | undefined} documentId @param {number | null} [entryId] */
        select(documentId, entryId = null) { if (typeof documentId === 'string') return session?.presence?.select(documentId, entryId); },
        /** @param {string} participantId */
        async wave(participantId) { return await session?.presence?.wave(participantId) ?? false; },
        connected: () => !!session?.socket.connected,
        participantId: () => session?.presence?.participantId ?? null,
        snapshot: () => users});
}

    const api = Object.freeze({create, releasePollingTransport, loadPollingTransport});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorRealtime: api});
})(globalThis);
