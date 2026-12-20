/* Shared portable character CSV: name, gender (M/F/N), description. */
/** @param {typeof globalThis & {ScriptNekoCharacterCsv?:import('../docs/project-configuration').CharacterCsvModule}} root */
(function(root) {
    'use strict';
    /** @param {unknown} value @param {number} limit @returns {value is string} */
    const text=(value,limit)=>typeof value==='string' && value.isWellFormed() && Array.from(value).length<=limit;
    /** @param {string} source @param {import('../docs/project-configuration').CharacterCsvParser['parse']} parseCsv
     * @returns {import('../docs/project-configuration').Character[]} */
    function parseCharacterCsv(source, parseCsv) {
        /** @param {string} code @param {string} message @returns {never} */
        const fail = (code,message) => {throw Object.assign(new Error(message),{code});};
        if(!source.isWellFormed())fail('csv_columns','CSV requires valid Unicode.');
        if(new TextEncoder().encode(source).byteLength > 4*1024*1024)fail('csv_limit','CSV exceeds 4 MiB.');
        const normalized=source.replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n');
        const candidates=[',',';'].map(delimiter=>parseCsv(normalized,{delimiter,skipEmptyLines:true}));
        const valid=candidates.filter(result=>Array.isArray(result.errors) && !result.errors.length
            && Array.isArray(result.data) && result.data.length && result.data.every(row=>
                Array.isArray(row) && row.length === 3 && row.every(value=>typeof value === 'string')));
        if(!valid.length || (valid.length > 1 && JSON.stringify(valid[0].data) !== JSON.stringify(valid[1].data)))
            fail('csv_columns','CSV requires three unambiguous columns: name, gender, description.');
        const rows=valid[0].data;
        const first=rows[0];
        const header=['name','imię','imie'].includes(first[0].toLowerCase()) && ['gender','płeć','plec'].includes(first[1].toLowerCase());
        const characters=rows.slice(header?1:0).map(([name,genderValue,desc])=>{
            const gender=genderValue.trim().toUpperCase();
            if(!['M','F','N'].includes(gender))fail('csv_gender','Each character requires gender M, F or N.');
            if(!text(name,100000) || !text(desc,100000))fail('csv_invalid','Character field exceeds its limit.');
            return {id:crypto.randomUUID().replaceAll('-',''),name,gender:/** @type {'M'|'F'|'N'} */(gender),desc,aliases:[],speakers:[],external_refs:[]};
        });
        if(characters.length > 10000)fail('csv_invalid','CSV exceeds 10000 characters.');
        return characters;
    }
    /** Spreadsheet downloads must never interpret a character's text as a formula.
     * @param {string} value @returns {string} */
    function quote(value) {
        return '"'+(/^[\s\x00-\x1f]*[=+\-@]/u.test(value)?"'"+value:value).replace(/"/g,'""')+'"';
    }
    const api=Object.freeze({parse:parseCharacterCsv,quote,MAX_BYTES:4*1024*1024,MAX_ROWS:10000});
    if(typeof module!=='undefined')module.exports=api;
    else root.ScriptNekoCharacterCsv=api;
})(/** @type {typeof globalThis & {ScriptNekoCharacterCsv?:import('../docs/project-configuration').CharacterCsvModule}} */(globalThis));
