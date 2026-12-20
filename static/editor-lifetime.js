/* Resource ownership and epochs for one editor owner; commands live in their existing stores. */
(function (root) {
    'use strict';
    /** @typedef {import('../docs/editor-runtime.d.ts').EditorClock} Clock */

    /** @param {Clock} clock @param {() => void} [onCleanupError] */
    function create(clock, onCleanupError = () => {}) {
        /** @type {Set<() => void>} */
        const cleanup = new Set();
        let state = 'active', generation = 0;
        const active = () => { if (state !== 'active') throw new Error('Editor lifetime is ' + state); };
        const ticket = () => {
            const own = generation;
            return () => state === 'active' && generation === own;
        };
        const report = () => { try { onCleanupError(); } catch {} };

        /** @param {() => void} callback */
        function own(callback) {
            active();
            let pending = true;
            const release = () => {
                if (!pending) return;
                pending = false;
                cleanup.delete(release);
                try { callback(); } catch { report(); }
            };
            cleanup.add(release);
            return release;
        }

        /** @param {EventTarget} target @param {string} type
         * @param {EventListenerOrEventListenerObject} handler
         * @param {boolean | AddEventListenerOptions} [options] */
        function listen(target, type, handler, options) {
            active();
            const capture = typeof options === 'boolean' ? options : !!options?.capture;
            const release = own(() => target.removeEventListener(type, handler, {capture}));
            try { target.addEventListener(type, handler, options); }
            catch (error) { release(); throw error; }
            return release;
        }

        /** @param {() => void} callback @param {number} delay */
        function timeout(callback, delay) {
            active();
            const current = ticket();
            const id = clock.setTimeout(() => {
                release();
                if (current()) callback();
            }, delay);
            const release = own(() => clock.clearTimeout(id));
            return release;
        }

        /** @param {() => void} callback @param {number} delay */
        function interval(callback, delay) {
            active();
            const current = ticket();
            const id = clock.setInterval(() => { if (current()) callback(); }, delay);
            return own(() => clock.clearInterval(id));
        }

        /** Read-only transport belongs to this epoch; durable writes never use it.
         * @template T
         * @param {(signal: AbortSignal) => Promise<T>} request
         * @param {AbortController} controller
         * @param {AbortSignal} [signal]
         * @returns {Promise<T>} */
        async function read(request, controller, signal) {
            active();
            const release = own(() => controller.abort());
            const abort = () => controller.abort(signal?.reason);
            if (signal?.aborted) abort();
            else signal?.addEventListener('abort', abort, {once: true});
            try { return await request(controller.signal); }
            finally {
                signal?.removeEventListener('abort', abort);
                release();
            }
        }

        function drain() {
            for (const release of [...cleanup].reverse()) release();
        }
        function suspend() {
            if (state !== 'active') return;
            state = 'suspended'; ++generation; drain();
        }
        function resume() {
            if (state === 'disposed') throw new Error('Editor lifetime is disposed');
            if (state === 'active') return;
            state = 'active'; ++generation;
        }
        function dispose() {
            if (state === 'disposed') return;
            state = 'disposed'; ++generation; drain();
        }
        return Object.freeze({own, listen, timeout, interval, read, suspend, resume, dispose,
            current: () => state === 'active', ticket});
    }
    if (typeof module !== 'undefined') module.exports = {create};
    else Object.assign(root, {ScriptNekoEditorLifetime: Object.freeze({create})});
})(globalThis);
