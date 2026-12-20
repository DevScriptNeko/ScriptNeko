/* Collect bounded query pages atomically; obsolete owners never publish partial data. */
(function (root) {
    'use strict';
    async function collect(request, path, field, params = {}, current = () => true) {
        // One bounded restart tolerates a concurrent save. A busy project gets
        // an explicit conflict instead of an endless retry or a mixed result.
        for (let attempt = 0; attempt < 2; attempt++) {
            const rows = [];
            let offset = 0, snapshot = null, total = null;
            while (current()) {
                const query = new URLSearchParams({...params, limit: '500', offset: String(offset)});
                if (snapshot) query.set('snapshot', snapshot);
                const result = await request(`${path}?${query}`);
                if (!current()) return {success: false, code: 'cancelled'};
                if (!result.success) {
                    if (result.code === 'conflict' && attempt === 0) break;
                    return result;
                }
                const page = result[field];
                if (!Array.isArray(page) || !Number.isSafeInteger(result.total) || result.total < 0 ||
                    !/^[a-f0-9]{64}$/.test(result.snapshot || '') || result.offset !== offset ||
                    (snapshot !== null && (snapshot !== result.snapshot || total !== result.total)) ||
                    page.length > 500 || rows.length + page.length > result.total ||
                    (result.next_offset !== null && (page.length === 0 || result.next_offset !== offset + page.length)) ||
                    (result.next_offset === null && rows.length + page.length !== result.total)) {
                    return {success: false, code: 'invalid_response', error: 'Invalid query page; reload the results'};
                }
                snapshot = result.snapshot; total = result.total; rows.push(...page);
                if (result.next_offset === null) return {...result, [field]: rows, offset: 0};
                offset = result.next_offset;
            }
            if (!current()) return {success: false, code: 'cancelled'};
        }
    }
    if (typeof module !== 'undefined' && module.exports) module.exports = {collect};
    else root.ScriptNekoDialogueQueries = Object.freeze({collect});
})(globalThis);
