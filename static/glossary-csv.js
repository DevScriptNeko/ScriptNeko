/* Portable two-column glossary CSV. Parsing never changes a project draft. */
(function(root) {
    'use strict';
    const MAX_BYTES = 4 * 1024 * 1024, MAX_ROWS = 10000, MAX_FIELD = 100000;
    function fail(code, row = 0, term = '') {
        const error = new Error(code); error.code = code; error.row = row; if (term) error.term = term.slice(0, 100); throw error;
    }
    function validate(rows) {
        if (rows.length > MAX_ROWS) fail('limit');
        const names = new Set(); let bytes = 0;
        rows.forEach((row, index) => {
            for (const key of ['term', 'trans']) {
                const value = row[key];
                if (typeof value !== 'string') fail('format', index + 1);
                let length = 0;
                for (const char of value) {
                    if (++length > MAX_FIELD) fail('limit', index + 1);
                    const point = char.codePointAt(0);
                    if (point >= 0xd800 && point <= 0xdfff) fail('encoding', index + 1);
                }
                bytes += new TextEncoder().encode(value).length;
                if (bytes > MAX_BYTES) fail('limit');
            }
            if (!row.term.trim()) fail('term', index + 1);
            if (names.has(row.term)) fail('duplicate', index + 1, row.term);
            names.add(row.term);
        });
        return rows;
    }
    function parse(buffer, parser) {
        if (buffer.byteLength > MAX_BYTES) fail('limit');
        let text;
        try { text = new TextDecoder('utf-8', {fatal:true}).decode(buffer); }
        catch { fail('encoding'); }
        // Textareas and saved configuration use LF, including within quoted cells.
        text = text.replace(/\r\n?/g, '\n');
        if (!text.trim()) fail('empty');
        const candidates = [',', ';'].map(delimiter => parser.parse(text, {delimiter, skipEmptyLines:true}));
        const valid = candidates.filter(result => !result.errors.length && result.data.length && result.data.every(row => row.length === 2));
        if (!valid.length) fail('format');
        if (valid.length === 2 && JSON.stringify(valid[0].data) !== JSON.stringify(valid[1].data)) fail('ambiguous');
        return validate(valid[0].data.map(row => ({term:row[0], trans:row[1]})));
    }
    function serialize(rows) {
        validate(rows);
        // This download is for spreadsheets. Quoting alone does not disable a
        // formula: prefix dangerous cells, including whitespace/control bypasses.
        const quote = value => '"' + (/^[\s\x00-\x1f]*[=+\-@]/u.test(value) ? "'" + value : value).replace(/"/g, '""') + '"';
        const text = '\ufeff' + rows.map(row => quote(row.term) + ',' + quote(row.trans)).join('\r\n');
        if (new TextEncoder().encode(text).length > MAX_BYTES) fail('limit');
        return text;
    }
    root.ScriptNekoGlossaryCsv = Object.freeze({parse, serialize, validate, MAX_BYTES, MAX_ROWS});
})(globalThis);
