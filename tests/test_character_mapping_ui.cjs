'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('@playwright/test');
const base = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(base, 'static/character-mapping.js'), 'utf8');
const css = fs.readFileSync(path.join(base, 'appearance/neko/theme.css'), 'utf8');
const english = JSON.parse(fs.readFileSync(path.join(base, 'locales/en.json'), 'utf8')).messages;
const polish = JSON.parse(fs.readFileSync(path.join(base, 'locales/pl.json'), 'utf8')).messages;
const characters = [
    {id:'a'.repeat(32), name:'Alice', gender:'F', desc:'Preserve context', aliases:['Arisu','アリス','Shared'], speakers:['retained-label'], external_refs:[{namespace:'vndb',id:'c1'}]},
    {id:'b'.repeat(32), name:'Bob', gender:'M', desc:'', aliases:['Bobby','Shared'], speakers:[], external_refs:[{namespace:'vndb',id:'c2'}]},
];
const speakers = [
    {name:'Alice',count:30,samples:['Hello from a cached fixture.']},
    {name:'Arisu',count:20,samples:['An alias from a dialogue file.']},
    {name:'アリス',count:12,samples:['ねえ、聞いている？']},
    {name:'Shared',count:8,samples:[]},
    {name:'Alice Jr',count:5,samples:[]},
    {name:'',count:9,samples:['The wind rustled through the trees.']},
    {name:null,count:4,samples:['A missing field is different from an explicit narrator.']},
];

async function fixture(browser, {width=1000,dark=false,customCharacters=characters,customSpeakers=speakers,instrument=false}={}) {
    const page = await browser.newPage({viewport:{width,height:850}});
    const requests = [];
    await page.route('**/*', async route => {
        requests.push(route.request().url());
        if (route.request().url() === 'http://127.0.0.1:20889/fixture') return route.fulfill({contentType:'text/html',body:'<!doctype html><html><body><main id="mapping"></main></body></html>'});
        return route.abort();
    });
    await page.goto('http://127.0.0.1:20889/fixture');
    await page.addStyleTag({content:':root{--text:#25243d;--text-soft:#747188;--muted:#747188;--border:#e5e2ee;--surface:#fff;--surface-2:#f8f7fb;--primary:#8068e8;--primary-soft:#f1edfc}html[data-theme=dark]{--text:#f3f1fc;--text-soft:#b3afc3;--muted:#b3afc3;--border:#383446;--surface:#252231;--surface-2:#201e2b;--primary:#ac91ff;--primary-soft:#302a46}*{box-sizing:border-box}body{font:14px system-ui;margin:0;padding:16px;color:var(--text);background:var(--surface-2)}main{max-width:820px;margin:auto}button,input{font:inherit}'+css});
    await page.addScriptTag({content:instrument ? source.replace('function mount(host, initial) {','window.testMappingNameParts = nameParts; window.testMappingSimilarity = nameSimilarity; function mount(host, initial) {') : source});
    await page.evaluate(({characters,speakers,english,polish,dark}) => {
        document.documentElement.dataset.theme = dark ? 'dark' : 'light';
        window.testMappingChanges = [];
        window.testLanguage = 'pl';
        const t = (key,values={}) => ((window.testLanguage === 'pl' ? polish[key] : english[key]) || english[key] || key).replace(/\{(\w+)\}/g, (_,name) => String(values[name] ?? ''));
        window.mapping = window.ScriptNekoCharacterMapping.mount(document.getElementById('mapping'), {characters,speakers,t,onChange:value=>window.testMappingChanges.push(value)});
    },{characters:customCharacters,speakers:customSpeakers,english,polish,dark});
    return {page,requests};
}
const char = (page,name) => page.getByRole('button',{name:'Wybierz postać '+name,exact:true});
const speaker = (page,name) => page.getByRole('button',{name:'Połącz mówcę '+name,exact:true});
const auto = async page => {
    await page.locator('[data-mapping-action="auto"]').click();
    await page.waitForFunction(()=>!document.querySelector('.sn-cm-review').hasAttribute('aria-busy'));
};

test('speaker links are explicit, many-to-one, reassignable and preserve canonical character context',async()=>{
    const browser = await chromium.launch();
    try {
        const {page,requests} = await fixture(browser);
        assert.equal(await page.evaluate(()=>window.testMappingChanges.length),0);
        await char(page,'Alice').click();
        await speaker(page,'Alice').click();
        await speaker(page,'Arisu').click();
        let result = await page.evaluate(()=>window.mapping.getValue());
        assert.deepEqual(result[0].speakers,['retained-label','Alice','Arisu']);
        assert.equal(result[0].desc,'Preserve context');
        assert.deepEqual(result[0].external_refs,characters[0].external_refs);
        await char(page,'Bob').click();
        await speaker(page,'Alice').click();
        result = await page.evaluate(()=>window.mapping.getValue());
        assert.deepEqual(result[0].speakers,['retained-label','Arisu']);
        assert.deepEqual(result[1].speakers,['Alice']);
        await page.getByRole('button',{name:'Odłącz mówcę Alice',exact:true}).click();
        result = await page.evaluate(()=>window.mapping.getValue());
        assert.deepEqual(result[1].speakers,[]);
        assert.equal(await page.locator('.sn-cm-summary').textContent(),'Połączono: 1 / 6');
        assert.ok(requests.every(url=>url.startsWith('http://127.0.0.1:20889/')));
        await page.close();
    } finally { await browser.close(); }
});

test('exact normalized names and unique aliases match only on request; ambiguous names and narrator stay unlinked',async()=>{
    const browser = await chromium.launch();
    try {
        const {page} = await fixture(browser,{customSpeakers:[...speakers,{name:' ＡＬＩＣＥ ',count:1,samples:[]}]});
        await page.getByRole('button',{name:'Dopasuj po nazwach',exact:true}).click();
        let result = await page.evaluate(()=>window.mapping.getValue());
        assert.deepEqual(result[0].speakers,['retained-label','Alice','Arisu','アリス',' ＡＬＩＣＥ ']);
        assert.deepEqual(result[1].speakers,[]);
        assert.equal(result.some(character=>character.speakers.includes('Shared')),false);
        assert.equal(result.some(character=>character.speakers.includes('Alice Jr')),false);
        assert.equal(result.some(character=>character.speakers.includes('')),false);
        await char(page,'Bob').click();
        await speaker(page,'Narrator').click();
        result = await page.evaluate(()=>window.mapping.getValue());
        assert.deepEqual(result[1].speakers,['']);
        assert.equal(await page.locator('.sn-cm-narrator .sn-cm-assignment').textContent(),'Bob');
        assert.equal(await page.locator('.sn-cm-unknown').textContent(),polish['wizard.characterMapping.unknownSpeakers'].replace('{count}','4'));
        await page.close();
    } finally { await browser.close(); }
});

test('connections work in either endpoint order with keyboard controls and respect the host busy state',async()=>{
    const browser = await chromium.launch();
    try {
        const {page} = await fixture(browser,{width:390});
        await speaker(page,'Arisu').focus();
        await page.keyboard.press('Enter');
        await char(page,'Alice').focus();
        await page.keyboard.press('Enter');
        assert.deepEqual((await page.evaluate(()=>window.mapping.getValue()))[0].speakers,['retained-label','Arisu']);
        const unlink = page.getByRole('button',{name:'Odłącz mówcę Arisu',exact:true});
        assert.ok((await unlink.boundingBox()).height>=44);
        await page.evaluate(()=>window.mapping.update({disabled:true}));
        assert.equal(await char(page,'Alice').isDisabled(),true);
        assert.equal(await speaker(page,'Arisu').isDisabled(),true);
        assert.equal(await unlink.isDisabled(),true);
        await page.evaluate(()=>window.mapping.update({disabled:false}));
        await page.waitForFunction(()=>document.querySelectorAll('.sn-cm-threads path').length===1);
        await unlink.focus();
        await page.keyboard.press('Enter');
        assert.deepEqual((await page.evaluate(()=>window.mapping.getValue()))[0].speakers,['retained-label']);
        await page.close();
    } finally { await browser.close(); }
});

test('light and dark layouts fit 320, 390 and desktop widths, render threads, filter labels and clean up',async()=>{
    const browser = await chromium.launch();
    try {
        for (const width of [320,390,1280]) for (const dark of [false,true]) {
            const {page} = await fixture(browser,{width,dark});
            await page.getByRole('button',{name:'Dopasuj po nazwach',exact:true}).click();
            await page.waitForFunction(()=>document.querySelectorAll('.sn-cm-threads path').length>=2);
            assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
            assert.equal(await page.locator('.sn-cm-character').first().evaluate(node=>node.scrollWidth<=node.clientWidth),true);
            await page.getByRole('searchbox',{name:'Szukaj postaci…',exact:true}).fill('nobody');
            assert.equal(await page.locator('.sn-cm-character').count(),0);
            await page.waitForFunction(()=>document.querySelectorAll('.sn-cm-threads path').length===0);
            await page.getByRole('searchbox',{name:'Szukaj postaci…',exact:true}).fill('アリス');
            assert.equal(await page.locator('.sn-cm-character').count(),1);
            await page.evaluate(()=>{window.testLanguage='en';document.dispatchEvent(new CustomEvent('i18n:changed'));});
            assert.equal(await page.getByRole('button',{name:'Match by name',exact:true}).count(),1);
            const folder = path.join(base,'.artifacts/character-mapping');
            fs.mkdirSync(folder,{recursive:true});
            await page.getByRole('searchbox',{name:'Search characters…',exact:true}).fill('');
            await page.screenshot({path:path.join(folder,`mapping-${width}-${dark?'dark':'light'}.png`),fullPage:true});
            await page.evaluate(()=>{window.mapping.destroy();document.dispatchEvent(new CustomEvent('i18n:changed'));});
            assert.equal(await page.locator('.sn-character-mapping').count(),0);
            await page.close();
        }
    } finally { await browser.close(); }
});

test('untrusted names and external portraits remain inert, and UI-only portrait data never enters canonical output',async()=>{
    const browser = await chromium.launch();
    try {
        const customCharacters = [{...characters[0],name:'<img src=x onerror=alert(1)>',portraitUrl:'https://untrusted.invalid/alice.jpg'}];
        const {page,requests} = await fixture(browser,{customCharacters});
        assert.equal(await page.locator('.sn-cm-character-copy img').count(),0);
        assert.equal(await page.locator('.sn-cm-avatar img').count(),0);
        const result = await page.evaluate(()=>window.mapping.getValue());
        assert.equal('portraitUrl' in result[0],false);
        assert.equal(result[0].name,customCharacters[0].name);
        assert.equal(requests.some(url=>url.includes('untrusted.invalid')),false);
        await page.evaluate(()=>{const changed=window.mapping.getValue();changed[0].speakers.push('mutated outside');});
        assert.equal((await page.evaluate(()=>window.mapping.getValue()))[0].speakers.includes('mutated outside'),false);
        await page.close();
    } finally { await browser.close(); }
});

test('10,000 labels remain paginated and searchable without losing links on other pages',async()=>{
    const browser = await chromium.launch();
    try {
        const labels = Array.from({length:10000},(_,index)=>({name:'speaker-'+String(index).padStart(5,'0'),count:1,samples:['A cached dialogue.']}));
        const {page} = await fixture(browser,{width:390,customSpeakers:labels});
        assert.equal(await page.locator('.sn-cm-speaker').count(),100);
        assert.equal(await page.locator('.sn-cm-column').nth(1).locator('.sn-cm-page-range').textContent(),'1–100 z 10000');
        await char(page,'Alice').click();
        await speaker(page,'speaker-00000').click();
        await page.getByRole('button',{name:'Następni mówcy',exact:true}).click();
        assert.equal(await page.locator('.sn-cm-speaker').count(),100);
        assert.equal(await page.locator('.sn-cm-column').nth(1).locator('.sn-cm-page-range').textContent(),'101–200 z 10000');
        await speaker(page,'speaker-00100').click();
        await page.getByRole('searchbox',{name:'Szukaj mówców…',exact:true}).fill('speaker-09999');
        assert.equal(await page.locator('.sn-cm-speaker').count(),1);
        await speaker(page,'speaker-09999').click();
        assert.deepEqual((await page.evaluate(()=>window.mapping.getValue()))[0].speakers,['retained-label','speaker-00000','speaker-00100','speaker-09999']);
        assert.equal(await page.locator('.sn-cm-summary').textContent(),'Połączono: 3 / 10000');
        await page.getByRole('searchbox',{name:'Szukaj mówców…',exact:true}).fill('');
        await page.evaluate(()=>{window.mapping.update({disabled:true});window.mapping.update({disabled:false});});
        assert.equal(await page.getByRole('button',{name:'Poprzedni mówcy',exact:true}).isDisabled(),true);
        assert.equal(await page.getByRole('button',{name:'Następni mówcy',exact:true}).isDisabled(),false);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
        await page.close();
    } finally { await browser.close(); }
});

test('invalid updates leave the visible and canonical state intact',async()=>{
    const browser = await chromium.launch();
    try {
        const {page} = await fixture(browser);
        const result = await page.evaluate(()=>{
            const before=window.mapping.getValue();let rejected=false;
            try { window.mapping.update({characters:[],speakers:[{name:'bad',count:-1}]}); } catch (_) { rejected=true; }
            return {rejected,before,after:window.mapping.getValue()};
        });
        assert.equal(result.rejected,true);
        assert.deepEqual(result.before,result.after);
        assert.equal(await page.locator('.sn-cm-character').count(),2);
        await page.close();
    } finally { await browser.close(); }
});

test('unnamed canonical characters have readable labels without changing the stored name',async()=>{
    const browser = await chromium.launch();
    try {
        const {page} = await fixture(browser,{customCharacters:[{...characters[0],name:'',speakers:['']}]});
        assert.equal(await page.getByRole('button',{name:'Wybierz postać Postać bez nazwy',exact:true}).count(),1);
        assert.equal(await page.locator('.sn-cm-narrator .sn-cm-assignment').textContent(),'Postać bez nazwy');
        assert.equal((await page.evaluate(()=>window.mapping.getValue()))[0].name,'');
        await page.getByRole('button',{name:'Odłącz mówcę Narrator',exact:true}).click();
        assert.equal((await page.evaluate(()=>window.mapping.getValue()))[0].name,'');
        await page.close();
    } finally { await browser.close(); }
});

test('automatic similarity proposals are reviewed before draft changes and preserve literal labels and existing links',async()=>{
    const browser = await chromium.launch();
    try {
        const customCharacters = [
            {...characters[0],name:'Kawamura Rinne',aliases:['Rinne','リンネ'],speakers:['Already linked']},
            {...characters[1],name:'Ohara Setsuna',aliases:['Setsuna'],speakers:[]},
            {id:'c'.repeat(32),name:'Mikami Karen',gender:'F',desc:'Keep author context',aliases:['Karen'],speakers:[]},
        ];
        const customSpeakers = ['Already linked','Kawamura Rinne','Rinne Kawamura',' ＲＩＮＮＥ ','Mikami','Ohara Setsunna','Nobody',''].map(name=>({name,count:1,samples:[]}));
        const {page,requests} = await fixture(browser,{customCharacters,customSpeakers});
        const before = await page.evaluate(()=>window.mapping.getValue());
        await auto(page);
        assert.deepEqual(await page.evaluate(()=>window.mapping.getValue()),before);
        assert.equal(await page.evaluate(()=>window.testMappingChanges.length),0);
        assert.equal(await page.locator('.sn-cm-proposal').count(),5);
        assert.deepEqual(await page.locator('.sn-cm-confidence').allTextContents(),['100% podobieństwa','96% podobieństwa','100% podobieństwa','92% podobieństwa','88% podobieństwa']);
        await page.locator('.sn-cm-proposal').filter({hasText:'Ohara Setsunna'}).getByRole('checkbox').uncheck();
        await page.locator('[data-mapping-action="applyProposals"]').click();
        const result = await page.evaluate(()=>window.mapping.getValue());
        assert.deepEqual(result[0].speakers,['Already linked','Kawamura Rinne','Rinne Kawamura',' ＲＩＮＮＥ ']);
        assert.deepEqual(result[1].speakers,[]);
        assert.deepEqual(result[2].speakers,['Mikami']);
        assert.equal(result[0].desc,'Preserve context');
        assert.deepEqual(result[0].external_refs,characters[0].external_refs);
        assert.equal(result.some(character=>character.speakers.includes('')),false);
        assert.equal(await page.evaluate(()=>window.testMappingChanges.length),1);
        assert.equal(await page.locator('.sn-cm-review').isVisible(),false);
        assert.ok(requests.every(url=>url.startsWith('http://127.0.0.1:20889/')));
        await page.close();
    } finally { await browser.close(); }
});

test('automatic matching omits ambiguous aliases, similar characters, short guesses and unnamed narration',async()=>{
    const browser = await chromium.launch();
    try {
        const customCharacters = [
            {...characters[0],name:'Kawamura Rinne',aliases:['Shared','Anne'],speakers:[]},
            {...characters[1],name:'Kawamura Rina',aliases:['Shared','Annie'],speakers:[]},
        ];
        const customSpeakers = ['Shared','Kawamura','Kawamura Rinn','Ann','Unknown','',null].map(name=>({name,count:1,samples:[]}));
        const {page} = await fixture(browser,{customCharacters,customSpeakers});
        await auto(page);
        assert.equal(await page.locator('.sn-cm-proposal').count(),0);
        assert.equal(await page.locator('[data-mapping-action="applyProposals"]').isDisabled(),true);
        assert.deepEqual((await page.evaluate(()=>window.mapping.getValue())).map(character=>character.speakers),[[],[]]);
        assert.equal(await page.evaluate(()=>window.testMappingChanges.length),0);
        await page.locator('[data-mapping-action="cancelProposals"]').click();
        assert.equal(await page.locator('.sn-cm-review').isVisible(),false);
        await page.close();
    } finally { await browser.close(); }
});

test('automatic matching handles Latin diacritics and transposed letters without erasing Japanese voicing marks',async()=>{
    const browser = await chromium.launch();
    try {
        const customCharacters = [
            {...characters[0],name:'José Alvarez',aliases:['Rinne'],speakers:[]},
            {...characters[1],name:'がく',aliases:[],speakers:[]},
        ];
        const customSpeakers = ['Jose Alvarez','Rin ne','Rinne','Rinen','かく'].map(name=>({name,count:1,samples:[]}));
        const {page} = await fixture(browser,{customCharacters,customSpeakers});
        await auto(page);
        const labels = await page.locator('.sn-cm-proposal-copy strong').allTextContents();
        assert.ok(labels.includes('Jose Alvarez → José Alvarez'));
        assert.ok(labels.includes('Rinen → José Alvarez'));
        assert.equal(labels.some(label=>label.startsWith('かく →')),false);
        await page.locator('[data-mapping-action="applyProposals"]').click();
        const result = await page.evaluate(()=>window.mapping.getValue());
        assert.ok(result[0].speakers.includes('Jose Alvarez'));
        assert.ok(result[0].speakers.includes('Rinen'));
        assert.deepEqual(result[1].speakers,[]);
        await page.close();
    } finally { await browser.close(); }
});

test('proposal review obeys busy and read-only states and invalidates when host or manual mappings change',async()=>{
    const browser = await chromium.launch();
    try {
        const {page} = await fixture(browser);
        await auto(page);
        await page.evaluate(()=>window.mapping.update({disabled:true}));
        assert.equal(await page.locator('[data-mapping-action="applyProposals"]').isDisabled(),true);
        assert.equal(await page.locator('.sn-cm-proposal input').first().isDisabled(),true);
        await page.evaluate(()=>window.mapping.update({disabled:false}));
        assert.equal(await page.locator('[data-mapping-action="applyProposals"]').isDisabled(),false);
        await char(page,'Bob').click();
        await speaker(page,'Alice').click();
        assert.equal(await page.locator('.sn-cm-review').isVisible(),false);
        await auto(page);
        await page.evaluate(()=>window.mapping.update({characters:window.mapping.getValue()}));
        assert.equal(await page.locator('.sn-cm-review').isVisible(),false);
        await auto(page);
        await page.evaluate(()=>window.mapping.update({readOnly:true}));
        assert.equal(await page.locator('.sn-cm-review').isVisible(),false);
        assert.equal(await page.locator('[data-mapping-action="auto"]').isDisabled(),true);
        assert.deepEqual((await page.evaluate(()=>window.mapping.getValue()))[1].speakers,['Alice']);
        await page.close();
    } finally { await browser.close(); }
});

test('proposal pagination retains selections and review stays readable on desktop and mobile in both themes',async()=>{
    const browser = await chromium.launch();
    try {
        for (const width of [320,390,1280]) for (const dark of [false,true]) {
            const labels = Array.from({length:105},(_,index)=>'Full Character Name '+String(index).padStart(3,'0'));
            const customCharacters = [{...characters[0],name:'A database character',aliases:labels,speakers:[]}];
            const customSpeakers = labels.map(name=>({name,count:1,samples:[]}));
            const {page} = await fixture(browser,{width,dark,customCharacters,customSpeakers});
            await auto(page);
            assert.equal(await page.locator('.sn-cm-proposal').count(),100);
            await page.locator('.sn-cm-proposal').first().getByRole('checkbox').uncheck();
            await page.locator('[data-mapping-action="proposalNext"]').click();
            assert.equal(await page.locator('.sn-cm-proposal').count(),5);
            await page.locator('.sn-cm-proposal').first().getByRole('checkbox').uncheck();
            await page.locator('[data-mapping-action="proposalPrevious"]').click();
            assert.equal(await page.locator('.sn-cm-proposal').first().getByRole('checkbox').isChecked(),false);
            assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
            assert.equal(await page.locator('.sn-cm-proposal').first().evaluate(node=>node.scrollWidth<=node.clientWidth),true);
            const folder = path.join(base,'.artifacts/character-mapping');
            fs.mkdirSync(folder,{recursive:true});
            await page.screenshot({path:path.join(folder,`mapping-auto-${width}-${dark?'dark':'light'}.png`),fullPage:true});
            await page.locator('[data-mapping-action="applyProposals"]').click();
            const result = await page.evaluate(()=>window.mapping.getValue());
            assert.equal(result[0].speakers.length,103);
            assert.equal(result[0].speakers.includes(labels[0]),false);
            assert.equal(result[0].speakers.includes(labels[100]),false);
            await page.close();
        }
    } finally { await browser.close(); }
});

test('large automatic searches yield to the browser and cancellation or host updates discard unfinished generations',async()=>{
    const browser = await chromium.launch();
    try {
        const customCharacters = Array.from({length:1000},(_,index)=>({id:String(index).padStart(32,'0'),name:'Commonprefix Firstname'+String(index).padStart(5,'0')+' Lastname'+String(index).padStart(5,'0'),aliases:[],speakers:[]}));
        const customSpeakers = Array.from({length:10000},(_,index)=>({name:'Commonprefix Firstname'+String(index+50000).padStart(5,'0')+' Lastname'+String(index+50000).padStart(5,'0'),count:1,samples:[]}));
        const {page} = await fixture(browser,{customCharacters,customSpeakers});
        const errors = [];
        page.on('pageerror',error=>errors.push(error.message));
        await page.evaluate(()=>{
            window.mappingHeartbeats=0;
            window.mappingHeartbeat=setInterval(()=>window.mappingHeartbeats++,4);
            document.querySelector('[data-mapping-action="auto"]').click();
        });
        await page.waitForFunction(()=>window.mappingHeartbeats>=3 && document.querySelector('.sn-cm-review').getAttribute('aria-busy')==='true');
        assert.equal(await page.locator('[data-mapping-action="applyProposals"]').isDisabled(),true);
        await page.locator('[data-mapping-action="cancelProposals"]').click();
        assert.equal(await page.locator('.sn-cm-review').isVisible(),false);
        assert.equal(await page.evaluate(()=>window.testMappingChanges.length),0);
        await page.evaluate(()=>{
            document.querySelector('[data-mapping-action="auto"]').click();
            window.mapping.update({characters:[{id:'f'.repeat(32),name:'New character',aliases:[],speakers:[]}],speakers:[{name:'New character',count:1}]});
            document.querySelector('[data-mapping-action="auto"]').click();
        });
        await page.waitForFunction(()=>!document.querySelector('.sn-cm-review').hasAttribute('aria-busy'));
        assert.equal(await page.locator('.sn-cm-proposal').count(),1);
        assert.equal(await page.locator('.sn-cm-proposal-copy strong').textContent(),'New character → New character');
        await page.locator('[data-mapping-action="applyProposals"]').click();
        assert.deepEqual((await page.evaluate(()=>window.mapping.getValue()))[0].speakers,['New character']);
        assert.equal(await page.evaluate(()=>window.testMappingChanges.length),1);
        await page.evaluate(()=>{clearInterval(window.mappingHeartbeat);window.mapping.destroy();});
        await page.waitForTimeout(25);
        assert.deepEqual(errors,[]);
        await page.close();
    } finally { await browser.close(); }
});

test('bounded spelling distance agrees with the full distance for substitutions, deletions and transpositions',async()=>{
    const browser = await chromium.launch();
    try {
        const page = await browser.newPage();
        await page.setContent('<main></main>');
        await page.addScriptTag({content:source.replace('function mount(host, initial) {','window.testMappingDistance = editDistance; function mount(host, initial) {')});
        const mismatches = await page.evaluate(()=>{
            const full = (left,right)=>{
                const table=Array.from({length:left.length+1},(_,i)=>Array.from({length:right.length+1},(_,j)=>i===0?j:j===0?i:0));
                for(let i=1;i<=left.length;i++)for(let j=1;j<=right.length;j++){
                    table[i][j]=Math.min(table[i-1][j]+1,table[i][j-1]+1,table[i-1][j-1]+Number(left[i-1]!==right[j-1]));
                    if(i>1&&j>1&&left[i-1]===right[j-2]&&left[i-2]===right[j-1])table[i][j]=Math.min(table[i][j],table[i-2][j-2]+1);
                }
                return table[left.length][right.length];
            };
            let seed=37;
            const random=limit=>{seed=(seed*1664525+1013904223)>>>0;return seed%limit;};
            const word=()=>Array.from({length:5+random(9)},()=>String.fromCharCode(97+random(6))).join('');
            const failures=[];
            for(let index=0;index<500;index++){
                const left=word();let right=index%2?word():left;
                if(index%2===0){const position=random(right.length);right=right.slice(0,position)+(index%4===0?'x':'')+right.slice(position+1);}
                if(index%3===0){const position=random(right.length-1);right=right.slice(0,position)+right[position+1]+right[position]+right.slice(position+2);}
                for(const limit of [1,2])if(Math.min(window.testMappingDistance(left,right,limit),limit+1)!==Math.min(full(left,right),limit+1))failures.push({left,right,limit});
            }
            return failures;
        });
        assert.deepEqual(mismatches,[]);
        await page.close();
    } finally { await browser.close(); }
});

test('candidate indexes agree with a complete name scan, including token subsets, aliases, ties and 481-character names',async()=>{
    const browser = await chromium.launch();
    try {
        const firstNames=['Rinne','Setsuna','Karen','Annette','Alice','Charlotte'];
        const surnames=['Kawamura','Ohara','Mikami','Smith','Hasegawa','Alvarez'];
        const customCharacters=Array.from({length:36},(_,index)=>({id:String(index).padStart(32,'0'),name:firstNames[index%6]+' '+surnames[Math.floor(index/6)],aliases:['Uniquealias'+String(index).padStart(3,'0'),index%2?'Sharedalias':'Žofia'+index],speakers:[]}));
        const labels=[];
        for(const character of customCharacters){
            labels.push(character.name,character.name.toUpperCase(),character.name.split(' ').reverse().join(' '),character.name.split(' ')[0],...character.aliases);
            const position=character.name.length-2;
            labels.push(character.name.slice(0,position)+'x'+character.name.slice(position+1));
            labels.push(character.name.slice(0,position)+character.name.slice(position+1));
            labels.push(character.name.slice(0,position)+character.name[position+1]+character.name[position]+character.name.slice(position+2));
        }
        const longName='a'.repeat(240)+' '+'b'.repeat(240);
        customCharacters.push({id:'f'.repeat(32),name:longName,aliases:[],speakers:[]});
        labels.push(longName,longName.split(' ').reverse().join(' '),'a'.repeat(240),'Unknown','');
        const customSpeakers=[...new Set(labels)].map(name=>({name,count:1,samples:[]}));
        const {page}=await fixture(browser,{customCharacters,customSpeakers,instrument:true});
        const expected=await page.evaluate(({characters,speakers})=>{
            const matches=characters.map(character=>({...character,speakers:[]}));
            for(const speaker of speakers){
                const label=window.testMappingNameParts(speaker.name);
                if(!label)continue;
                const candidates=[];
                for(const character of characters){
                    let best=null;
                    for(const name of [character.name,...character.aliases]){
                        const parts=window.testMappingNameParts(name);
                        if(!parts)continue;
                        const score=window.testMappingSimilarity(label,parts);
                        if(score&&(!best||score.score>best.score))best=score;
                    }
                    if(best)candidates.push({id:character.id,...best});
                }
                candidates.sort((left,right)=>right.score-left.score||left.id.localeCompare(right.id));
                if(candidates[0]&&candidates[0].score>=84&&(!candidates[1]||candidates[0].score-candidates[1].score>=8))matches.find(character=>character.id===candidates[0].id).speakers.push(speaker.name);
            }
            return matches.map(character=>({id:character.id,speakers:character.speakers}));
        },{characters:customCharacters,speakers:customSpeakers});
        await auto(page);
        await page.locator('[data-mapping-action="applyProposals"]').click();
        const actual=await page.evaluate(()=>window.mapping.getValue().map(character=>({id:character.id,speakers:character.speakers})));
        assert.deepEqual(actual,expected);
        assert.ok(actual.at(-1).speakers.includes(longName));
        assert.ok(actual.at(-1).speakers.includes(longName.split(' ').reverse().join(' ')));
        assert.ok(actual.at(-1).speakers.includes('a'.repeat(240)));
        assert.ok(actual.slice(0,-1).some(character=>character.speakers.some(name=>name.startsWith('Uniquealias'))));
        assert.equal(actual.some(character=>character.speakers.includes('Sharedalias')),false);
        await page.close();
    } finally { await browser.close(); }
});
