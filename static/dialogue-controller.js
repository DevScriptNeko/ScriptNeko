/* DOM-free dialogue state and async ownership. Views own rendering, never receipts. */
(function (root) {
    'use strict';
    class DialogueController {
        constructor({drafts, send, delay = 900, schedule = (...args) => setTimeout(...args), cancel = timer => clearTimeout(timer)}) {
            Object.assign(this, {drafts, send, delay, schedule, cancel});
            this.file = null; this.entries = []; this.index = -1;
            this.generation = 0; this.tasks = new Map(); this.timer = null;
        }
        get current() { return this.entries[this.index] || null; }
        invalidate() {
            for (const task of this.tasks.values()) task.controller.abort();
            this.tasks.clear();
        }
        beginFile(file) {
            this.cancelAutosave(); this.invalidate();
            this.file = file; this.index = -1;
            return ++this.generation;
        }
        acceptFile(generation, entries) {
            if (generation !== this.generation) return false;
            this.entries = entries; this.index = -1; return true;
        }
        select(index) {
            if (!Number.isInteger(index) || index < 0 || index >= this.entries.length) return null;
            this.invalidate(); this.index = index; return this.current;
        }
        adjacent(direction, matches = () => true) {
            for (let i = this.index + direction; i >= 0 && i < this.entries.length; i += direction) {
                if (matches(this.entries[i])) return i;
            }
            return -1;
        }
        task(name) {
            this.tasks.get(name)?.controller.abort();
            const entry = this.current, file = this.file, generation = this.generation;
            const controller = new AbortController();
            const task = {controller, signal: controller.signal,
                isCurrent: () => !controller.signal.aborted && this.tasks.get(name) === task &&
                    this.current === entry && this.file === file && this.generation === generation};
            this.tasks.set(name, task); return task;
        }
        cancelTask(name) { this.tasks.get(name)?.controller.abort(); this.tasks.delete(name); }
        input(entry, text, flush) {
            if (!entry) return;
            this.drafts.edit(entry, text); this.cancelAutosave();
            this.timer = this.schedule(() => { this.timer = null; flush(); }, this.delay);
        }
        cancelAutosave() { if (this.timer !== null) this.cancel(this.timer); this.timer = null; }
        async save(entry, text) {
            const result = await this.drafts.save(entry, text, this.send);
            const current = this.entries.find(item => item.id === entry.id);
            const saved = result.entries?.[0];
            if (result.success && current && saved && current.revision <= saved.revision) Object.assign(current, saved);
            return result;
        }
        dispose() { ++this.generation; this.cancelAutosave(); this.invalidate(); }
    }
    if (typeof module !== 'undefined') module.exports = DialogueController;
    else root.ScriptNekoDialogue = DialogueController;
})(globalThis);
