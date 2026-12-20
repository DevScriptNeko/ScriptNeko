const {test}=require('node:test');
const assert=require('node:assert/strict');
const Papa=require('../static/papaparse.min.js');
const {parse:parseCharacterCsv}=require('../static/character-csv.js');
const {quote}=require('../static/character-csv.js');
const parse=source=>parseCharacterCsv(source,(text,options)=>Papa.parse(text,options)).map(({name,gender,desc})=>({name,gender,desc}));

test('character spreadsheet export neutralizes executable formulas in every text cell',()=>{
    for(const payload of ['=1+1','+1','-1','@SUM(1)',' \t=1','\u0000=1','\n=1',' =HYPERLINK("https://example.invalid")']) {
        const csv=[quote(payload),quote('F'),quote(payload)].join(',');
        assert.deepEqual(parse(csv),[{name:"'"+payload,gender:'F',desc:"'"+payload}]);
    }
    assert.equal(quote('Ordinary "name"'),'"Ordinary ""name"""');
});

test('comma CSV handles separators in the quoted first row, escaped quotes and multiline Unicode',()=>{
    const source='\uFEFF"Alice;;;;;literal",F,"comma, voice ""calm""\r\nZażółć 你好"\r\nBob,M,Short\r\n';
    assert.deepEqual(parse(source),[
        {name:'Alice;;;;;literal',gender:'F',desc:'comma, voice "calm"\nZażółć 你好'},
        {name:'Bob',gender:'M',desc:'Short'}
    ]);
});

test('semicolon CSV handles quoted commas in its first row and an optional header',()=>{
    assert.deepEqual(parse('"Alice,,,,,";f;"voice; literal"\n'),
        [{name:'Alice,,,,,',gender:'F',desc:'voice; literal'}]);
    assert.deepEqual(parse('name;gender;description\r\nAlice;N;Calm'),
        [{name:'Alice',gender:'N',desc:'Calm'}]);
});

test('ambiguous dialects and malformed CSV are rejected before importing any row',()=>{
    for(const source of ['A,M,N;F;Calm','name,gender,description\nAlice,F',
        'Alice,F,Calm,extra','"Alice,F,Calm','"Alice"oops,F,Calm',''])
        assert.throws(()=>parse(source),{code:'csv_columns'},source);
});

test('unknown genders, invalid Unicode, field and character limits are rejected',()=>{
    assert.throws(()=>parse('Alice,unknown,Calm'),{code:'csv_gender'});
    assert.throws(()=>parse('Alice,F,\ud800'),{code:'csv_columns'});
    assert.throws(()=>parse('Alice,F,'+'x'.repeat(100001)),{code:'csv_invalid'});
    assert.throws(()=>parse('Alice,N,Calm\n'.repeat(10001)),{code:'csv_invalid'});
    assert.throws(()=>parse('Alice,N,'+'x'.repeat(4*1024*1024)),{code:'csv_limit'});
});

test('the host parser is invoked explicitly for both supported dialects',()=>{
    const calls=[];
    const rows=parseCharacterCsv('Alice,F,Calm',(source,options)=>{
        calls.push({...options});return Papa.parse(source,options);
    });
    assert.deepEqual(calls,[{delimiter:',',skipEmptyLines:true},{delimiter:';',skipEmptyLines:true}]);
    assert.deepEqual(rows.map(({name,gender,desc})=>({name,gender,desc})),[{name:'Alice',gender:'F',desc:'Calm'}]);
    assert.match(rows[0].id,/^[a-f0-9]{32}$/);assert.deepEqual(rows[0].aliases,[]);assert.deepEqual(rows[0].speakers,[]);assert.deepEqual(rows[0].external_refs,[]);
});

test('each explicit CSV import creates independent canonical identities',()=>{const first=parseCharacterCsv('Alice,F,Calm',Papa.parse),second=parseCharacterCsv('Alice,F,Calm',Papa.parse);assert.notEqual(first[0].id,second[0].id);assert.match(first[0].id,/^[a-f0-9]{32}$/);});
