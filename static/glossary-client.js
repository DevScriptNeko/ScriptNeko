/* Locale/revision belong to the snapshot. Keep an uncertain replacement for retry. */
(function(root) {
    'use strict';
    /** @param {(path:string,method?:string,body?:Readonly<{revision:string,terms:ReadonlyArray<Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>}>)=>Promise<unknown>} request
     * @param {string} path @returns {import('../docs/editor-glossary.d.ts').GlossaryClient} */
    function create(request,path) {
        /** @type {Readonly<import('../docs/editor-glossary.d.ts').GlossarySnapshot>|null} */ let state = null;
        /** @type {Readonly<{revision:string,terms:ReadonlyArray<Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>}>|null} */ let pending = null;
        let busy = false, generation = 0;
        /** @param {unknown} value */
        function record(value) {return value && typeof value === 'object' && !Array.isArray(value) ? /** @type {Record<string,unknown>} */ (value) : null;}
        /** @param {unknown} row */
        function validTerm(row) {const value=record(row);return value && typeof value.id === 'string' && !!value.id && typeof value.term === 'string' && typeof value.translation === 'string' && typeof value.notes === 'string';}
        /** @param {unknown} row */
        function validConflict(row) {const value=record(row);return value && typeof value.term === 'string' && typeof value.previous === 'string' && typeof value.selected === 'string';}
        /** @param {unknown} input @returns {import('../docs/editor-glossary.d.ts').GlossaryResult} */
        function validated(input) {
            const result=record(input);
            const invalid = !result || typeof result.success !== 'boolean' || (result.success && (
                typeof result.revision !== 'string' || !/^[a-f0-9]{64}$/.test(result.revision) ||
                !Array.isArray(result.terms) || !result.terms.every(validTerm) ||
                !Array.isArray(result.conflicts) || !result.conflicts.every(validConflict)));
            if (invalid) return {success:false,uncertain:true,error:'Invalid glossary acknowledgement'};
            if (!result || !result.success) return /** @type {import('../docs/editor-glossary.d.ts').GlossaryResult} */ (result);
            const snapshot=/** @type {unknown} */ (result);
            const accepted=/** @type {import('../docs/editor-glossary.d.ts').GlossarySnapshot} */ (snapshot);
            return Object.freeze({...accepted,terms:Object.freeze(accepted.terms.map(row => Object.freeze({...row}))),
                conflicts:Object.freeze((accepted.conflicts || []).map(row => Object.freeze({...row})))});
        }
        return {
            snapshot: () => state,
            async retry() {
                if (!pending || !state) return {success:false,error:'No pending glossary replacement'};
                return this.save(pending.terms,{...state,revision:pending.revision});
            },
            async read({preservePending = false} = {preservePending:false}) {
                if (busy) return {success:false, code:'aborted', error:'Glossary save in progress'};
                const version = ++generation;
                const result = validated(await request(path));
                if (version !== generation) return {success:false, code:'aborted', error:'Outdated glossary read'};
                if (result.success) { state = result; if (!preservePending) pending = null; }
                return result;
            },
            /** @param {ReadonlyArray<Readonly<import('../docs/editor-glossary.d.ts').GlossaryTerm>>} terms
             * @param {Readonly<import('../docs/editor-glossary.d.ts').GlossarySnapshot>|null} [base] */
            async save(terms, base = state) {
                if (busy) return {success:false, error:'Glossary save in progress'};
                if (!base) return {success:false, error:'Load the glossary before saving'};
                const body = {revision:base.revision, terms};
                if (pending && JSON.stringify(pending.terms) !== JSON.stringify(terms)) {
                    return {success:false, error:'Retry the pending glossary save before making another change'};
                }
                pending ||= structuredClone(body);
                busy = true; ++generation;
                try {
                    const result = validated(await request(path, 'PUT', pending));
                    if (result.success) { state = result; pending = null; }
                    else if (!result.uncertain || result.code === 'conflict') pending = null;
                    return result;
                } finally { busy = false; }
            }
        };
    }
    Object.assign(root,{ScriptNekoGlossaryClient:create});
})(globalThis);
