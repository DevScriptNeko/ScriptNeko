const {test}=require('node:test');
const assert=require('node:assert/strict');
const Papa=require('../static/papaparse.min.js');
require('../static/glossary-csv.js');
const csv=globalThis.ScriptNekoGlossaryCsv;
const parse=text=>csv.parse(Buffer.from(text),Papa);

test('CSV round trip retains literal Unicode, empty translation, quotes, delimiters and multiline values',()=>{
    const rows=[{term:'Zażółć 😀; "imię"',trans:'Line 1\nLine 2, <literal>'},{term:' spaced ',trans:''}];
    assert.deepEqual(parse(csv.serialize(rows)),rows);
    assert.deepEqual(parse('\ufeff"A;B";"Line 1\r\nLine 2"\r\n'),[{term:'A;B',trans:'Line 1\nLine 2'}]);
});
test('spreadsheet export neutralizes formulas without altering the project values',()=>{
    for(const payload of ['=HYPERLINK("https://example.invalid")','+SUM(1,2)','-1+2','@SUM(1,2)',' \t=1+2','\r\n+1','\u0000=1']) {
        const rows=[{term:payload,trans:payload}];
        assert.deepEqual(parse(csv.serialize(rows)),[{term:"'"+payload.replace(/\r\n?/g,'\n'),trans:"'"+payload.replace(/\r\n?/g,'\n')}]);
        assert.deepEqual(rows,[{term:payload,trans:payload}]);
    }
    // Raw CSV imports remain literal data; importing never executes formulas.
    assert.deepEqual(parse('"=literal","+text"'),[{term:'=literal',trans:'+text'}]);
});
test('malformed, ambiguous, duplicate, empty and non-UTF8 files fail as a whole',()=>{
    for(const [text,code] of [['One column','format'],['a,b,c','format'],['"a,b','format'],['a,b\na,c','duplicate'],[',b','term'],[' \n','empty'],['a,b;c','ambiguous']]) {
        assert.throws(()=>parse(text),error=>error.code===code,text);
    }
    assert.throws(()=>csv.parse(Buffer.from([0xff]),Papa),error=>error.code==='encoding');
    assert.throws(()=>csv.validate([{term:'\ud800',trans:''}]),error=>error.code==='encoding');
});
test('documented row, field and byte bounds apply to import, combined draft and export',()=>{
    const rows=Array.from({length:10000},(_,i)=>({term:'Term '+i,trans:'Translation '+i}));
    assert.deepEqual(parse(csv.serialize(rows)),rows);
    assert.throws(()=>csv.validate([...rows,{term:'extra',trans:''}]),error=>error.code==='limit');
    assert.throws(()=>parse('a,'+'b'.repeat(100001)),error=>error.code==='limit');
    assert.throws(()=>csv.parse(new Uint8Array(csv.MAX_BYTES+1),Papa),error=>error.code==='limit');
    assert.throws(()=>csv.validate(Array.from({length:50},(_,i)=>({term:String(i),trans:'a'.repeat(100000)}))),error=>error.code==='limit');
    assert.throws(()=>csv.validate([{term:'Existing',trans:'a'},{term:'Existing',trans:'b'}]),error=>error.code==='duplicate'&&error.row===2);
    // CSV quoting adds bytes too: an otherwise legal aggregate can exceed file size.
    assert.throws(()=>csv.serialize(Array.from({length:30},(_,i)=>({term:String(i),trans:'"'.repeat(100000)}))),error=>error.code==='limit');
});
