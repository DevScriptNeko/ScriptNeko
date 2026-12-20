/* Keep Web Storage checkpoints inside the cross-tab lock, including failures. */
(function(root) {
    'use strict';
    /** @returns {Promise<void>} */
    function nextTask() {
        return new Promise((resolve, reject) => {
            const channel = new MessageChannel();
            channel.port1.onmessage = () => {
                channel.port1.close(); channel.port2.close(); resolve();
            };
            try {channel.port2.postMessage(null);}
            catch (error) {channel.port1.close(); channel.port2.close(); reject(error);}
        });
    }
    /**
     * @param {Pick<LockManager, 'request'>|undefined} locks
     * @param {() => Promise<void>} [checkpoint]
     * @returns {import('../docs/browser-storage-lock').StorageLock|undefined}
     */
    function create(locks, checkpoint = nextTask) {
        if (!locks) return undefined;
        return (name, action) => locks.request(name, async () => {
            // A microtask does not end a Firefox Web Storage snapshot. Read from
            // a new task and publish writes before a waiting tab can acquire.
            await checkpoint();
            try {return await action();}
            finally {await checkpoint();}
        });
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoStorageLock: api});
})(globalThis);
