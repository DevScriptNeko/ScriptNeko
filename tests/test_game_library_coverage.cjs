'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const library=require('../static/game-library.js');
const root=path.resolve(__dirname,'..');
const messages=lang=>JSON.parse(fs.readFileSync(path.join(root,'locales',lang+'.json'),'utf8')).messages;
class Element extends EventTarget {
    constructor(tag){super();this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.value='';}
    append(...items){this.children.push(...items);}
    replaceChildren(...items){this.children=items;}
    setAttribute(key,value){this.attributes[key]=value;}
    removeAttribute(key){delete this.attributes[key];}
    querySelectorAll(tag){return this.children.flatMap(n=>[...(n.tag===tag?[n]:[]),...n.querySelectorAll(tag)]);}
    focus(){}
}
async function scan(items){
    const document=new EventTarget(),nodes=new Map();
    document.createElement=tag=>new Element(tag);
    const get=document.getElementById=id=>{
        if(!nodes.has(id))nodes.set(id,new Element(id));
        return nodes.get(id);
    };
    get('np-game-library').dataset.inline='true';
    get('np-library-store').value='all';
    const calls=[];
    const api={request:async endpoint=>{
        calls.push(endpoint);
        if(endpoint.endsWith('/capabilities'))return {success:true,available:true,stores:['steam','gog','epic']};
        if(endpoint.endsWith('/scan'))return {success:true,items,diagnostics:[]};
        throw Error('A public coverage label must not start a detection or grant');
    }};
    let strings=messages('en');
    const picker=library.mount({document,api,translate:key=>strings[key]});
    await picker.open();
    const rows=()=>get('np-library-list').querySelectorAll('button');
    return {get,rows,calls,picker,lang(code){strings=messages(code);document.dispatchEvent(new Event('i18n:changed'));}};
}
const game=(store,store_id,index,recipe_hint='candidate')=>({
    store,store_id,name:'Same game',directory_name:'Same folder',recipe_hint,
    installation_id:(index+1).toString(16).padStart(32,'0'),
});
test('coverage uses exact Steam IDs only, independently of local recipe hints and file checks',async()=>{
    const source=fs.readFileSync(path.join(root,'static/game-library.js'),'utf8');
    const catalog=JSON.parse(source.match(/const STEAM_COVERAGE=Object\.freeze\((\{[^\n]+\})\)/)[1]);
    for(const [id,code] of Object.entries(catalog)){
        assert.match(id,/^[1-9][0-9]{0,9}$/);
        assert.match(code,/^[YP-]{4}$/);
    }
    const full=Object.keys(catalog).find(id=>catalog[id].startsWith('YYY'));
    const partial=Object.keys(catalog).find(id=>!['YYY','---'].includes(catalog[id].slice(0,3)));
    assert.ok(full);
    const fixtures=[game('steam',full,0),game('epic',full,1),game('gog',full,2),game('steam','0'+full,3),
        game('steam','toString',4),game('steam','9999999999',5)];
    if(partial)fixtures.push(game('steam',partial,6));
    fixtures.push(game('steam',full,7,'none'));
    const ui=await scan(fixtures);
    const badges=()=>ui.rows().map(row=>row.querySelectorAll('span').find(el=>el.className==='sn-game-library-coverage'));
    assert.deepEqual(badges().map(n=>n.dataset.coverage),['full',...Array(5).fill('unverified'),...(partial?['partial']:[]),'full']);
    assert.ok(ui.rows().every(row=>row.dataset.recipeVerified==='false'));
    assert.equal(ui.rows().at(-1).dataset.recipeHint,'none');
    assert.match(ui.rows()[0].title,/Dialogues · Full\nGraphics · Full\nSpeakers · Full\nVideo preview · /);
    assert.equal(ui.rows()[0].title,ui.rows()[0].attributes['aria-description']);
    ui.lang('pl');
    assert.equal(badges()[0].textContent,'Profil · Pełny');
    assert.equal(badges()[1].textContent,'Profil · Niezweryfikowany');
    assert.equal(ui.calls.length,2);
    ui.picker.dispose();
});
test('the 50 interfaces have coverage labels and independently localized preview wording',()=>{
    const names=fs.readdirSync(path.join(root,'locales')).filter(name=>name.endsWith('.json'));
    assert.equal(names.length,50);
    for(const file of names){
        const strings=messages(file.slice(0,-5));
        for(const label of ['Profile','Full','Partial','Unknown','Hint','Preview']){
            const value=strings['gameLibrary.coverage'+label];
            assert.ok(typeof value==='string' && value.trim(),file+' '+label);
        }
    }
});
