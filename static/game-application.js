/** @param {typeof globalThis & {ScriptNekoGameApplication?:import('../docs/game-application').GameApplicationFactory}} root @param {()=>import('../docs/game-application').GameApplicationFactory} factory */
(function (root, factory) {
    'use strict';
    const api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.ScriptNekoGameApplication = api;
})(/** @type {typeof globalThis & {ScriptNekoGameApplication?:import('../docs/game-application').GameApplicationFactory}} */ (globalThis), function () {
    'use strict';
    /** @typedef {import('../docs/game-application').GameApplicationPlan} Plan */
    /** @typedef {import('../docs/game-application').GameApplicationSource} Source */
    /** @typedef {import('../docs/game-application').GameApplicationOutput} Output */
    /** @typedef {import('../docs/game-application').GameApplicationDigest} Digest */
    /** @typedef {import('../docs/game-application').GameApplicationProgress} Progress */
    /** @typedef {NonNullable<Parameters<import('../docs/game-application').GameApplicationClient['apply']>[1]['onProgress']>} OnProgress */
    /** @typedef {{schema_version:1,project_id:string,source_import_id:string,fingerprint:string,files:Array<{name:string,path:string,original:Digest,applied:Digest}>}} State */
    /** @typedef {{index:number,name:string,path:string,before:Digest,after:Digest,status:'pending'|'applying'|'applied'|'restored'}} Entry */
    /** @typedef {'prepared'|'applying'|'rolling_back'|'recovery_required'|'completed'} JournalPhase */
    /** @typedef {{schema_version:1,project_id:string,source_import_id:string,fingerprint:string,operation_id:string,backup:boolean,phase:JournalPhase,entries:Entry[],previous_state:State|null,next_state:State}} Journal */
    /** @typedef {{operations:FileSystemDirectoryHandle,operation:FileSystemDirectoryHandle,stage:FileSystemDirectoryHandle|null,originals:FileSystemDirectoryHandle|null}} Store */
    const MAX_FILES = 8192, MAX_BYTES = 16 * 1024 ** 3, MAX_JSON = 32 * 1024 ** 2;
    const CHUNK = 1024 ** 2, META = '.scriptneko', LOCK = 'scriptneko-game-application';
    /** @type {FileSystemCreateWritableOptions & {mode:'exclusive'}} */
    const WRITABLE_OPTIONS = {mode: 'exclusive', keepExistingData: false};
    const HASH = /^[a-f0-9]{64}$/, ID = /^[a-f0-9]{32}$/;
    const PHASES = new Set(['prepared', 'applying', 'rolling_back', 'recovery_required', 'completed']);
    /** @param {unknown} value @returns {value is Record<string,unknown>} */
    const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
    /** @param {Digest} a @param {Digest} b */
    const equal = (a, b) => a.size === b.size && a.sha256 === b.sha256;
    /** @param {string} value */
    const bytes = value => new TextEncoder().encode(value);
    /** @param {unknown} value @returns {string} */
    const json = value => JSON.stringify(value);
    /** @param {string} code @param {unknown} [cause] */
    function failure(code, cause) { return Object.assign(new Error(code, cause ? {cause} : undefined), {code}); }
    /** @param {unknown} condition @param {string} code @returns {asserts condition} */
    function requireValue(condition, code) { if (!condition) throw failure(code); }
    /** @param {unknown} error @returns {Error & {code:string}} */
    function classify(error) {
        if (error instanceof Error && 'code' in error && typeof error.code === 'string') return /** @type {Error & {code:string}} */ (error);
        /** @type {Record<string,string>} */
        const codes = {AbortError: 'aborted', NotAllowedError: 'permission_denied', SecurityError: 'permission_denied', QuotaExceededError: 'storage_full', NoModificationAllowedError: 'busy'};
        return failure((error instanceof Error && codes[error.name]) || 'filesystem_error', error);
    }
    /** @param {unknown} value @returns {string} */
    function safePart(value) {
        requireValue(typeof value === 'string' && value.length > 0 && value.length <= 255 && value.normalize('NFC') === value, 'invalid_plan');
        requireValue(!/[<>:"/\\|?*\x00-\x1f\x7f]/.test(value) && !/[. ]$/.test(value) && value !== '.' && value !== '..', 'invalid_plan');
        requireValue(!/^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/i.test(value), 'invalid_plan');
        requireValue(!Array.from(value).some(char => char.length === 1 && /[\ud800-\udfff]/.test(char)), 'invalid_plan');
        return value;
    }
    /** @param {unknown} value @param {string} [code] @returns {Digest} */
    function descriptor(value, code = 'invalid_plan') {
        requireValue(plain(value) && typeof value.size === 'number' && Number.isSafeInteger(value.size) && value.size >= 0 && value.size <= MAX_BYTES && typeof value.sha256 === 'string' && value.sha256.length === 64 && HASH.test(value.sha256), code);
        return {size: value.size, sha256: value.sha256};
    }
    /** @param {unknown} value @returns {string[]} */
    function safePath(value) {
        requireValue(typeof value === 'string' && value.length <= 4096, 'invalid_plan');
        const parts = value.split('/').map(safePart);
        requireValue(!parts.some(part => part.toLowerCase().startsWith(META)), 'invalid_plan');
        return parts;
    }
    /** @param {Map<string,string[]>} paths */
    function validateTree(paths) {
        /** @type {Map<string,string>} */ const directories = new Map();
        for (const parts of paths.values()) {
            for (let i = 1; i < parts.length; i++) {
                const prefix = parts.slice(0, i).join('/'), key = prefix.toLowerCase();
                requireValue(!paths.has(key), 'invalid_plan');
                const existing = directories.get(key);
                requireValue(existing === undefined || existing === prefix, 'invalid_plan');
                directories.set(key, prefix);
            }
        }
    }
    /** @param {unknown} value @returns {Plan} */
    function validatePlan(value) {
        requireValue(plain(value) && value.schema_version === 1 && typeof value.project_id === 'string' && value.project_id.length === 32 && ID.test(value.project_id) && typeof value.source_import_id === 'string' && value.source_import_id.length === 32 && ID.test(value.source_import_id) && typeof value.fingerprint === 'string' && value.fingerprint.length === 64 && HASH.test(value.fingerprint), 'invalid_plan');
        requireValue(Array.isArray(value.files) && value.files.length > 0 && value.files.length <= MAX_FILES, 'invalid_plan');
        /** @type {Map<string,string[]>} */ const paths = new Map();
        /** @type {Map<string,string[]>} */ const names = new Map();
        let total = 0;
        const files = value.files.map(file => {
            requireValue(plain(file), 'invalid_plan');
            const name = safePath(file.name).join('/'), parts = safePath(file.path);
            const key = parts.join('/').toLowerCase(), nameKey = name.toLowerCase();
            requireValue(!paths.has(key) && !names.has(nameKey), 'invalid_plan');
            paths.set(key, parts); names.set(nameKey, name.split('/'));
            const digest = descriptor(file); total += digest.size;
            requireValue(total <= MAX_BYTES, 'invalid_plan');
            return {name, path: parts.join('/'), ...digest};
        });
        // Files may not also be parents; case-only directory aliases are ambiguous.
        validateTree(paths); validateTree(names);
        return {schema_version: 1, project_id: value.project_id, source_import_id: value.source_import_id, fingerprint: value.fingerprint, files};
    }
    /** @param {unknown} value @param {Plan} plan @returns {Map<string,Output>} */
    function validateOutputs(value, plan) {
        requireValue(Array.isArray(value) && value.length === plan.files.length, 'invalid_outputs');
        const result = new Map(); let total = 0;
        for (const output of value) {
            requireValue(plain(output), 'invalid_outputs');
            const name = safePath(output.name).join('/'), digest = descriptor(output, 'invalid_outputs');
            requireValue(!result.has(name) && plan.files.some(file => file.name === name), 'invalid_outputs');
            result.set(name, {name, ...digest}); total += digest.size;
            requireValue(total <= MAX_BYTES, 'invalid_outputs');
        }
        return result;
    }
    /** @param {unknown} value @param {Plan} plan @param {string} code @returns {asserts value is Record<string,unknown>} */
    function identity(value, plan, code) {
        requireValue(plain(value) && value.schema_version === 1 && value.project_id === plan.project_id && value.source_import_id === plan.source_import_id && value.fingerprint === plan.fingerprint, code);
    }
    /** @param {unknown} value @param {Plan} plan @returns {State} */
    function validateState(value, plan) {
        identity(value, plan, 'invalid_state');
        requireValue(Array.isArray(value.files) && value.files.length === plan.files.length, 'invalid_state');
        let appliedTotal = 0;
        const files = value.files.map((file, index) => {
            const source = plan.files[index];
            requireValue(plain(file) && file.name === source.name && file.path === source.path && equal(descriptor(file.original, 'invalid_state'), source), 'invalid_state');
            const applied = descriptor(file.applied, 'invalid_state'); appliedTotal += applied.size;
            requireValue(appliedTotal <= MAX_BYTES, 'invalid_state');
            return {name: source.name, path: source.path, original: descriptor(file.original, 'invalid_state'), applied};
        });
        return {...base(plan), files};
    }
    /** @param {Pick<Plan,'project_id'|'source_import_id'|'fingerprint'>} plan @returns {Omit<State,'files'>} */
    function base(plan) { return {schema_version: 1, project_id: plan.project_id, source_import_id: plan.source_import_id, fingerprint: plan.fingerprint}; }
    /** @param {unknown} value @param {Plan} plan @returns {Journal} */
    function validateJournal(value, plan) {
        identity(value, plan, 'invalid_journal');
        requireValue(typeof value.operation_id === 'string' && value.operation_id.length === 32 && ID.test(value.operation_id) && typeof value.backup === 'boolean' && typeof value.phase === 'string' && PHASES.has(value.phase), 'invalid_journal');
        requireValue(Array.isArray(value.entries) && value.entries.length > 0 && value.entries.length <= plan.files.length, 'invalid_journal');
        const seen = new Set();
        /** @type {Entry[]} */ const entries = value.entries.map((entry, index) => {
            requireValue(plain(entry) && entry.index === index && typeof entry.name === 'string' && !seen.has(entry.name), 'invalid_journal');
            const source = plan.files.find(file => file.name === entry.name); seen.add(entry.name);
            requireValue(source && entry.path === source.path && typeof entry.status === 'string' && ['pending', 'applying', 'applied', 'restored'].includes(entry.status), 'invalid_journal');
            return {index, name: source.name, path: source.path, before: descriptor(entry.before, 'invalid_journal'), after: descriptor(entry.after, 'invalid_journal'), status: /** @type {Entry['status']} */ (entry.status)};
        });
        const previous_state = value.previous_state === null ? null : validateState(value.previous_state, plan);
        const next_state = validateState(value.next_state, plan);
        for (const entry of entries) {
            const i = plan.files.findIndex(file => file.name === entry.name);
            const before = previous_state ? previous_state.files[i].applied : plan.files[i];
            requireValue(equal(entry.before, before) && equal(entry.after, next_state.files[i].applied) && !equal(entry.before, entry.after), 'invalid_journal');
        }
        for (let i = 0; i < plan.files.length; i++) {
            if (!seen.has(plan.files[i].name)) requireValue(equal(next_state.files[i].applied, previous_state ? previous_state.files[i].applied : plan.files[i]), 'invalid_journal');
        }
        return {...base(plan), operation_id: value.operation_id, backup: value.backup, phase: /** @type {JournalPhase} */ (value.phase), entries, previous_state, next_state};
    }
    /** @template T @param {()=>Promise<T>} getter @returns {Promise<T|null>} */
    async function optional(getter) { try { return await getter(); } catch (error) { if (error instanceof Error && error.name === 'NotFoundError') return null; throw error; } }
    /** @param {FileSystemDirectoryHandle} directory @param {string} path @returns {Promise<FileSystemFileHandle>} */
    async function fileAt(directory, path) {
        const parts = path.split('/'); let parent = directory;
        for (const part of parts.slice(0, -1)) parent = await parent.getDirectoryHandle(part);
        return parent.getFileHandle(/** @type {string} */ (parts.at(-1)));
    }
    /** @param {FileSystemDirectoryHandle} directory @param {string} name @returns {Promise<unknown>} */
    async function readJson(directory, name) {
        const handle = await optional(() => directory.getFileHandle(name)); if (!handle) return null;
        const file = await handle.getFile(); requireValue(file.size <= MAX_JSON, 'invalid_metadata');
        try { return JSON.parse(await file.text()); } catch (error) { throw failure('invalid_metadata', error); }
    }
    /** @param {FileSystemFileHandle} handle @param {Uint8Array<ArrayBuffer>} data */
    async function writeBytes(handle, data) {
        /** @type {FileSystemWritableFileStream|undefined} */ let writer;
        try { writer = await handle.createWritable(WRITABLE_OPTIONS); await writer.write(data); await writer.close(); }
        catch (error) { if (writer) { try { await writer.abort(); } catch (_) { /* A closed writer cannot be aborted. */ } } throw error; }
    }
    /** @param {FileSystemDirectoryHandle} directory @param {string} name @param {unknown} value */
    async function writeJson(directory, name, value) {
        const data = bytes(json(value)); requireValue(data.byteLength <= MAX_JSON, 'invalid_metadata');
        const existing = await optional(() => directory.getFileHandle(name));
        const handle = existing || await directory.getFileHandle(name, {create: true});
        try { await writeBytes(handle, data); }
        catch (error) {
            // File System Access creates the empty directory entry before opening a
            // writable stream. Remove only our still-empty new placeholder on failure.
            if (!existing) { try { if ((await handle.getFile()).size === 0) await directory.removeEntry(name); } catch (_) { /* Explicit recovery also recognizes verified empty placeholders. */ } }
            throw error;
        }
    }
    /** @param {AbortSignal|undefined} signal */
    function abort(signal) { if (signal && signal.aborted) throw failure('aborted'); }
    /** @param {OnProgress|undefined} callback @param {Progress['phase']} phase @param {number} done @param {number} total @param {string} [file] */
    function progress(callback, phase, done, total, file) { if (callback) { try { callback({phase, done, total, ...(file ? {file} : {})}); } catch (_) { /* A view callback must not break a durable transaction. */ } } }
    /** @param {Parameters<import('../docs/game-application').GameApplicationFactory['create']>[0]} options @returns {import('../docs/game-application').GameApplicationClient} */
    function create(options) {
        const {createHash, fetchOutput, locks} = options || {};
        requireValue(typeof createHash === 'function' && typeof fetchOutput === 'function', 'invalid_configuration');
        const lockManager = locks === undefined ? (typeof navigator === 'object' && navigator.locks) : locks;
        let running = false;
        /** @template T @param {()=>Promise<T>} action @returns {Promise<T>} */
        async function locked(action) {
            requireValue(lockManager && typeof lockManager.request === 'function', 'locking_unavailable');
            requireValue(!running, 'busy'); running = true;
            try {
                return await lockManager.request(LOCK, {mode: 'exclusive', ifAvailable: true}, lock => {
                    requireValue(lock, 'busy'); return action();
                });
            } catch (error) { throw classify(error); } finally { running = false; }
        }
        /** @param {ReadableStream<Uint8Array>} stream @param {{handle?:FileSystemFileHandle,expected?:Digest,signal?:AbortSignal,onChunk?:(count:number)=>void}} [options] @returns {Promise<Digest>} */
        async function transfer(stream, {handle, expected, signal, onChunk} = {}) {
            requireValue(stream && typeof stream.getReader === 'function', 'invalid_stream');
            const reader = stream.getReader(), hash = createHash(); let size = 0;
            // Cancelling the reader also settles a pending read when an output
            // stream has stopped delivering bytes. Do not wait for the source's
            // optional cancellation work before unwinding our own transaction.
            const cancelRead = () => { void reader.cancel(failure('aborted')).catch(() => {}); };
            /** @type {FileSystemWritableFileStream|undefined} */ let writer;
            if (signal) {
                signal.addEventListener('abort', cancelRead, {once: true});
                if (signal.aborted) cancelRead();
            }
            try {
                abort(signal);
                if (handle) writer = await handle.createWritable(WRITABLE_OPTIONS);
                while (true) {
                    abort(signal); const {done, value} = await reader.read(); abort(signal); if (done) break;
                    requireValue(value instanceof Uint8Array, 'invalid_stream');
                    for (let offset = 0; offset < value.byteLength; offset += CHUNK) {
                        abort(signal); const chunk = value.subarray(offset, offset + CHUNK); size += chunk.byteLength;
                        requireValue(size <= (expected ? expected.size : MAX_BYTES), 'output_mismatch');
                        hash.update(chunk); if (writer) await writer.write(/** @type {Uint8Array<ArrayBuffer>} */ (chunk)); if (onChunk) onChunk(chunk.byteLength);
                    }
                }
                const result = {size, sha256: hash.hex()};
                requireValue(!expected || equal(result, expected), 'output_mismatch');
                abort(signal);
                if (writer) await writer.close();
                return result;
            } catch (error) {
                if (!signal || !signal.aborted) { try { await reader.cancel(error); } catch (_) { /* Stream may already be closed. */ } }
                if (writer) { try { await writer.abort(); } catch (_) { /* close() can fail after the atomic replacement. */ } }
                throw error;
            } finally { if (signal) signal.removeEventListener('abort', cancelRead); reader.releaseLock(); }
        }
        // Hashing a source must not compare with an expected digest until it has read all bytes.
        /** @param {FileSystemFileHandle} handle @param {AbortSignal} [signal] @returns {Promise<Digest>} */
        async function hashHandle(handle, signal) { const file = await handle.getFile(); requireValue(file.size <= MAX_BYTES, 'source_changed'); return transfer(file.stream(), {signal}); }
        /** @param {FileSystemDirectoryHandle} meta @param {string} name @param {Journal|null} journal @returns {Promise<unknown>} */
        async function stateJson(meta, name, journal) {
            try { return await readJson(meta, name); }
            catch (error) {
                // An initial state publication can be interrupted after the game has
                // changed. Its validated journal proves that no previous state existed.
                const handle = await optional(() => meta.getFileHandle(name));
                if (journal && journal.previous_state === null && handle && (await handle.getFile()).size === 0) return null;
                throw error;
            }
        }
        /** @param {FileSystemDirectoryHandle} directory @param {Plan} plan @returns {Promise<{meta:FileSystemDirectoryHandle|null,journal:Journal|null,state:State|null,emptyJournal:boolean}>} */
        async function metadata(directory, plan) {
            const meta = await optional(() => directory.getDirectoryHandle(META));
            if (!meta) return {meta: null, journal: null, state: null, emptyJournal: false};
            let raw, emptyJournal = false;
            try { raw = await readJson(meta, 'application.json'); }
            catch (error) {
                const handle = await optional(() => meta.getFileHandle('application.json'));
                if (!handle || (await handle.getFile()).size !== 0) throw error;
                raw = null; emptyJournal = true;
            }
            const journal = raw === null ? null : validateJournal(raw, plan);
            const rawState = await stateJson(meta, `state-${plan.project_id}.json`, journal);
            return {meta, journal, state: rawState === null ? null : validateState(rawState, plan), emptyJournal};
        }
        /** @param {FileSystemDirectoryHandle} directory @param {FileSystemDirectoryHandle} meta @param {Journal} journal @returns {Promise<boolean>} */
        async function completedMatches(directory, meta, journal) {
            if (json(await readJson(meta, `state-${journal.project_id}.json`)) !== json(journal.next_state)) return false;
            for (const file of journal.next_state.files) {
                try { if (!equal(await hashHandle(await fileAt(directory, file.path)), file.applied)) return false; }
                catch (error) { if (error instanceof Error && error.name === 'NotFoundError') return false; throw error; }
            }
            return true;
        }
        /** @type {import('../docs/game-application').GameApplicationClient['inspect']} */
        async function inspect(directory, {plan: rawPlan}) {
            const plan = validatePlan(rawPlan);
            return locked(async () => {
                const {meta, journal, emptyJournal} = await metadata(directory, plan);
                if (emptyJournal) return {pending: true, phase: 'recovery_required'};
                if (!journal) return {pending: false};
                requireValue(meta, 'invalid_journal');
                const pending = journal.phase !== 'completed' || !await completedMatches(directory, meta, journal);
                return {pending, operationId: journal.operation_id, phase: pending && journal.phase === 'completed' ? 'recovery_required' : journal.phase};
            });
        }
        /** @param {FileSystemDirectoryHandle} meta @param {Journal} journal @returns {Promise<Store>} */
        async function operationAt(meta, journal) {
            const operations = await meta.getDirectoryHandle('operations');
            const operation = await operations.getDirectoryHandle(journal.operation_id);
            const marker = await readJson(operation, 'owner.json');
            requireValue(json(marker) === json({...base(journal), operation_id: journal.operation_id}), 'invalid_journal');
            return {operations, operation, stage: await optional(() => operation.getDirectoryHandle('stage')), originals: await optional(() => operation.getDirectoryHandle('originals'))};
        }
        /** @param {FileSystemDirectoryHandle|null} directory @param {string} name @param {Digest} expected */
        async function removeMatching(directory, name, expected) {
            if (!directory) return;
            const handle = await optional(() => directory.getFileHandle(name)); if (!handle) return;
            requireValue(equal(await hashHandle(handle), expected), 'recovery_required'); await directory.removeEntry(name);
        }
        /** @param {FileSystemDirectoryHandle} directory @param {string} name @param {unknown} expected */
        async function removeJsonMatching(directory, name, expected) {
            const value = await readJson(directory, name); if (value === null) return;
            requireValue(json(value) === json(expected), 'recovery_required'); await directory.removeEntry(name);
        }
        /** @param {FileSystemDirectoryHandle} meta @param {Journal} journal @param {Store} store @param {boolean} keepBackup */
        async function cleanup(meta, journal, store, keepBackup) {
            // Retire the active journal before deleting its recovery material. A failure
            // after this point can leave private temporary files, never a broken recovery.
            if (keepBackup) await writeJson(store.operation, 'receipt.json', journal);
            await removeJsonMatching(meta, 'application.json', journal);
            for (const entry of journal.entries) await removeMatching(store.stage, `${entry.index}.bin`, entry.after);
            if (store.stage) await store.operation.removeEntry('stage');
            if (!keepBackup) {
                for (const entry of journal.entries) await removeMatching(store.originals, `${entry.index}.bin`, entry.before);
                if (store.originals) await store.operation.removeEntry('originals');
                await removeJsonMatching(store.operation, 'owner.json', {...base(journal), operation_id: journal.operation_id});
                await store.operations.removeEntry(journal.operation_id);
            }
        }
        /** @param {FileSystemDirectoryHandle} directory @param {Plan} plan @param {FileSystemDirectoryHandle} meta @param {Journal} journal @param {Store} store @param {OnProgress|undefined} onProgress */
        async function rollback(directory, plan, meta, journal, store, onProgress) {
            journal.phase = 'rolling_back';
            try { await writeJson(meta, 'application.json', journal); }
            catch (error) {
                let durable;
                try { const raw = await readJson(meta, 'application.json'); durable = raw === null ? null : validateJournal(raw, plan); }
                catch (readError) { progress(onProgress, 'recovery_required', 0, journal.entries.length); throw failure('recovery_required', readError); }
                // A completed decision must be durably revoked before restoring any
                // game bytes. Otherwise a later recovery could mistake a partial
                // rollback for a completed application and discard its originals.
                if (durable && (durable.phase === 'completed' || durable.operation_id !== journal.operation_id)) {
                    progress(onProgress, 'recovery_required', 0, journal.entries.length); throw failure('recovery_required', error);
                }
                if (!durable) {
                    for (const entry of journal.entries) requireValue(equal(await hashHandle(await fileAt(directory, entry.path)), entry.before), 'recovery_required');
                    try { await cleanup(meta, journal, store, false); } catch (_) { /* No game replacement was published. */ }
                    return;
                }
                // A prepared/applying journal already describes every intended
                // before/after pair, so restoration remains recoverable without an
                // additional status write when storage is temporarily unavailable.
            }
            let restored = 0; /** @type {Array<Error & {code:string}>} */ const failures = [];
            for (const entry of [...journal.entries].reverse()) {
                progress(onProgress, 'rolling_back', restored, journal.entries.length, entry.path);
                try {
                    const target = await fileAt(directory, entry.path), current = await hashHandle(target);
                    if (!equal(current, entry.before)) {
                        requireValue(equal(current, entry.after), 'source_changed');
                        requireValue(store.originals, 'invalid_backup');
                        const original = await store.originals.getFileHandle(`${entry.index}.bin`);
                        requireValue(equal(await hashHandle(original), entry.before), 'invalid_backup');
                        // Recheck immediately before opening the atomic destination stream.
                        requireValue(equal(await hashHandle(target), current), 'source_changed');
                        await transfer((await original.getFile()).stream(), {handle: target, expected: entry.before});
                        requireValue(equal(await hashHandle(target), entry.before), 'source_changed');
                    }
                    entry.status = 'restored'; restored++;
                } catch (error) { failures.push(classify(error)); }
            }
            if (!failures.length) {
                try {
                    const stateName = `state-${plan.project_id}.json`, current = await stateJson(meta, stateName, journal);
                    requireValue(current === null || json(current) === json(journal.previous_state) || json(current) === json(journal.next_state), 'invalid_state');
                    if (journal.previous_state) await writeJson(meta, stateName, journal.previous_state);
                    else {
                        const stateFile = await optional(() => meta.getFileHandle(stateName));
                        if (stateFile) { requireValue(current !== null || (await stateFile.getFile()).size === 0, 'invalid_state'); await meta.removeEntry(stateName); }
                    }
                    // Save the restored statuses before deleting journal and temporary material.
                    await writeJson(meta, 'application.json', journal);
                    await removeJsonMatching(meta, 'application.json', journal);
                    try { await cleanup(meta, journal, store, false); } catch (_) { /* Originals are restored; private cleanup must not recreate a pending transaction. */ }
                    return;
                } catch (error) { failures.push(classify(error)); }
            }
            journal.phase = 'recovery_required';
            try { await writeJson(meta, 'application.json', journal); } catch (_) { /* Preserve the last durable journal and originals. */ }
            progress(onProgress, 'recovery_required', restored, journal.entries.length);
            throw failure('recovery_required', failures[0]);
        }
        /** @type {import('../docs/game-application').GameApplicationClient['recover']} */
        async function recover(directory, {plan: rawPlan, onProgress}) {
            const plan = validatePlan(rawPlan);
            return locked(async () => {
                const {meta, journal, state, emptyJournal} = await metadata(directory, plan);
                if (emptyJournal) {
                    requireValue(meta, 'invalid_journal');
                    // An empty first journal cannot authorize a game replacement.
                    // Explicit recovery only removes it after every source matches
                    // the original or the last successful verified baseline.
                    for (let i = 0; i < plan.files.length; i++) {
                        const file = plan.files[i], expected = state ? state.files[i].applied : file;
                        requireValue(equal(await hashHandle(await fileAt(directory, file.path)), expected), 'recovery_required');
                    }
                    const placeholder = await meta.getFileHandle('application.json');
                    requireValue((await placeholder.getFile()).size === 0, 'invalid_journal'); await meta.removeEntry('application.json');
                    return {status: 'recovered'};
                }
                if (!journal) return {status: 'none'};
                requireValue(meta, 'invalid_journal'); const store = await operationAt(meta, journal);
                if (journal.phase === 'completed' && await completedMatches(directory, meta, journal)) {
                    try { await cleanup(meta, journal, store, journal.backup); } catch (_) { /* Application succeeded; retry cleanup on the next recovery. */ }
                    return {status: 'completed', operationId: journal.operation_id};
                }
                await rollback(directory, plan, meta, journal, store, onProgress);
                return {status: 'recovered', operationId: journal.operation_id};
            });
        }
        /** @type {import('../docs/game-application').GameApplicationClient['apply']} */
        async function apply(directory, {plan: rawPlan, outputs: rawOutputs, operationId, backup = true, onProgress, signal}) {
            const plan = validatePlan(rawPlan), outputs = validateOutputs(rawOutputs, plan);
            requireValue(typeof operationId === 'string' && operationId.length === 32 && ID.test(operationId) && typeof backup === 'boolean', 'invalid_operation');
            return locked(async () => {
                abort(signal); let {meta, journal, state, emptyJournal} = await metadata(directory, plan);
                requireValue(!emptyJournal, 'recovery_required');
                requireValue(!journal || journal.phase === 'completed', 'recovery_required');
                if (journal) {
                    requireValue(meta, 'invalid_journal');
                    requireValue(await completedMatches(directory, meta, journal), 'recovery_required');
                    try { await cleanup(meta, journal, await operationAt(meta, journal), journal.backup); }
                    catch (error) { throw failure('recovery_required', error); }
                }
                /** @type {Entry[]} */ const entries = []; let checked = 0;
                const checkTotal = plan.files.reduce((sum, file, i) => sum + (state ? state.files[i].applied.size : file.size), 0);
                progress(onProgress, 'checking', 0, checkTotal);
                for (let i = 0; i < plan.files.length; i++) {
                    const source = plan.files[i], expected = state ? state.files[i].applied : source;
                    let target;
                    try { target = await fileAt(directory, source.path); }
                    catch (error) { if (error instanceof Error && (error.name === 'NotFoundError' || error.name === 'TypeMismatchError')) throw failure('wrong_folder', error); throw error; }
                    const original = await target.getFile();
                    requireValue(original.size === expected.size, state ? 'source_changed' : 'wrong_folder');
                    const current = await transfer(original.stream(), {signal, onChunk: count => {
                        checked += count; progress(onProgress, 'checking', checked, checkTotal, source.path);
                    }});
                    requireValue(equal(current, expected), state ? 'source_changed' : 'wrong_folder');
                    progress(onProgress, 'checking', checked, checkTotal, source.path);
                    const output = outputs.get(source.name); requireValue(output, 'invalid_outputs');
                    if (!equal(current, output)) entries.push({index: entries.length, name: source.name, path: source.path, before: current, after: descriptor(output), status: 'pending'});
                }
                abort(signal);
                if (!entries.length) { progress(onProgress, 'completed', 0, 0); return {status: 'completed', operationId, changed: 0, backup}; }
                /** @type {State} */ const next_state = {...base(plan), files: plan.files.map(file => ({name: file.name, path: file.path, original: descriptor(file), applied: descriptor(outputs.get(file.name))}))};
                journal = {...base(plan), operation_id: operationId, backup, phase: 'prepared', entries, previous_state: state, next_state};
                // Reject oversized recovery metadata before creating private files or
                // fetching multi-gigabyte outputs that could not be safely committed.
                requireValue(bytes(json(journal)).byteLength <= MAX_JSON, 'invalid_plan');
                meta = meta || await directory.getDirectoryHandle(META, {create: true});
                const operations = await meta.getDirectoryHandle('operations', {create: true});
                requireValue(!await optional(() => operations.getDirectoryHandle(operationId)), 'operation_exists');
                const operation = await operations.getDirectoryHandle(operationId, {create: true});
                const marker = {...base(plan), operation_id: operationId};
                await writeJson(operation, 'owner.json', marker);
                const store = {operations, operation, stage: await operation.getDirectoryHandle('stage', {create: true}), originals: await operation.getDirectoryHandle('originals', {create: true})};
                let journalAttempted = false, completed = false;
                try {
                    const stageTotal = entries.reduce((sum, entry) => sum + entry.after.size, 0); let staged = 0;
                    for (const entry of entries) {
                        abort(signal); const output = outputs.get(entry.name); requireValue(output, 'invalid_outputs');
                        await transfer(await fetchOutput(output, {signal}), {handle: await store.stage.getFileHandle(`${entry.index}.bin`, {create: true}), expected: entry.after, signal, onChunk: count => { staged += count; progress(onProgress, 'staging', staged, stageTotal, entry.path); }});
                        requireValue(equal(await hashHandle(await store.stage.getFileHandle(`${entry.index}.bin`), signal), entry.after), 'output_mismatch');
                    }
                    const backupTotal = entries.reduce((sum, entry) => sum + entry.before.size, 0); let copied = 0;
                    for (const entry of entries) {
                        const target = await fileAt(directory, entry.path);
                        requireValue(equal(await hashHandle(target, signal), entry.before), 'source_changed');
                        await transfer((await target.getFile()).stream(), {handle: await store.originals.getFileHandle(`${entry.index}.bin`, {create: true}), expected: entry.before, signal, onChunk: count => { copied += count; progress(onProgress, 'backup', copied, backupTotal, entry.path); }});
                        requireValue(equal(await hashHandle(await store.originals.getFileHandle(`${entry.index}.bin`), signal), entry.before), 'invalid_backup');
                    }
                    abort(signal); journalAttempted = true; await writeJson(meta, 'application.json', journal);
                    journal.phase = 'applying'; let applied = 0;
                    for (const entry of entries) {
                        abort(signal); entry.status = 'applying'; await writeJson(meta, 'application.json', journal);
                        const target = await fileAt(directory, entry.path);
                        requireValue(equal(await hashHandle(target, signal), entry.before), 'source_changed');
                        const staged = await store.stage.getFileHandle(`${entry.index}.bin`);
                        await transfer((await staged.getFile()).stream(), {handle: target, expected: entry.after, signal});
                        requireValue(equal(await hashHandle(target), entry.after), 'source_changed');
                        entry.status = 'applied'; await writeJson(meta, 'application.json', journal);
                        applied += entry.after.size; progress(onProgress, 'applying', applied, stageTotal, entry.path);
                    }
                    for (const file of next_state.files) requireValue(equal(await hashHandle(await fileAt(directory, file.path), signal), file.applied), 'source_changed');
                    abort(signal);
                    // This is the cancellation cutoff. From state publication
                    // through the durable completed decision and cleanup, finish
                    // or recover the transaction without accepting a new abort.
                    progress(onProgress, 'committing', stageTotal, stageTotal);
                    await writeJson(meta, `state-${plan.project_id}.json`, next_state);
                    journal.phase = 'completed';
                    try { await writeJson(meta, 'application.json', journal); }
                    catch (error) {
                        // close() may report an error after its atomic swap. Honor a
                        // fully verified durable completed decision in that case.
                        let published = false;
                        try { published = json(await readJson(meta, 'application.json')) === json(journal) && await completedMatches(directory, meta, journal); } catch (_) { /* Rollback must first durably revoke a completed decision. */ }
                        if (!published) throw error;
                    }
                    completed = true;
                    let cleanupPending = false;
                    try { await cleanup(meta, journal, store, backup); } catch (_) { cleanupPending = true; }
                    progress(onProgress, 'completed', stageTotal, stageTotal);
                    return {status: 'completed', operationId, changed: entries.length, backup, cleanupPending};
                } catch (error) {
                    if (completed) throw error;
                    if (journalAttempted) await rollback(directory, plan, meta, journal, store, onProgress);
                    else {
                        // No game file has been touched. Keep partial staging files if they cannot be safely verified and removed.
                        try { await cleanup(meta, journal, store, false); } catch (_) { /* Private partial staging can be cleaned by its owner later. */ }
                    }
                    throw error;
                }
            });
        }
        return Object.freeze({apply, inspect, recover});
    }
    return Object.freeze({create});
});
