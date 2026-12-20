'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {pluginCategory,pluginPage,profileMetadata,createCommands,PAGE_SIZE}=require('../static/plugin-settings.js');
const fs=require('node:fs'),path=require('node:path');

test('release metadata uses declared fields and localized unknowns without guessing from the title',()=>{
    for(const language of ['pl','en','ko']){
        const messages=JSON.parse(fs.readFileSync(path.join(__dirname,'../locales',language+'.json'),'utf8')).messages;
        const translate=key=>{assert.equal(typeof messages[key],'string',key);return messages[key];};
        const steam=profileMetadata({platform:'pc',distribution:'steam'},translate);
        assert.deepEqual(steam.map(item=>item.label),['PC','Steam']);
        assert.deepEqual(profileMetadata({platform:'windows',distribution:'gog'},translate).map(item=>item.label),['Windows','GOG']);
        for(const value of [{name:'Steam PC game',edition:'GOG Windows'},{platform:'<img src=x onerror=alert(1)>',distribution:'__proto__'}]){
            const details=profileMetadata(value,translate);assert.deepEqual(details.map(item=>item.code),['unknown','unknown']);
            assert.ok(details.every(item=>!item.label.includes('<img')));
        }
    }
});

const fixture=Array.from({length:300},(_,index)=>({
    id:'engine_'+String(index).padStart(3,'0'),name:'Engine '+String(index).padStart(3,'0'),
    capabilities:['formats','game_profiles'],enabled:index%3!==0,error:index%17===0?'Unavailable':null,
    description:'Community game codec',registrations:{formats:['codec:'+index],game_profiles:['game:'+index]}
}));

test('categories are capability based and an AI engine has both canonical destinations',()=>{
    for(const capability of ['formats','archive_codecs','package_codecs','image_codecs','game_profiles'])
        assert.equal(pluginCategory({capabilities:[capability]},'engines'),true);
    for(const capability of ['translation','vision','image_edit']){
        const plugin={capabilities:[capability,'archive_codecs']};
        assert.equal(pluginCategory(plugin,'providers'),true);assert.equal(pluginCategory(plugin,'engines'),true);
        assert.equal(pluginCategory(plugin,'utilities'),false);
        assert.equal(pluginCategory({capabilities:[capability]},'utilities'),false);
    }
    assert.equal(pluginCategory({id:'arbitrary_new_integration',capabilities:['actions','ui']},'utilities'),true);
});

test('hundreds of codecs are paginated with no object mutation or duplicate rows',()=>{
    const before=structuredClone(fixture),ids=[];
    for(let page=0;page<25;page++){
        const result=pluginPage(fixture,{kind:'engines',page});
        assert.equal(result.total,300);assert.equal(result.items.length,PAGE_SIZE);ids.push(...result.items.map(plugin=>plugin.id));
    }
    assert.equal(new Set(ids).size,300);assert.deepEqual(fixture,before);
    const clamped=pluginPage(fixture,{kind:'engines',page:900});
    assert.equal(clamped.page,24);assert.equal(clamped.items.at(-1).id,'engine_299');
});

test('filters search IDs, translated names, descriptions and advertised registrations',()=>{
    assert.equal(pluginPage(fixture,{kind:'engines',query:'CODEC:214'}).items[0].id,'engine_214');
    assert.equal(pluginPage(fixture,{kind:'engines',query:'engine_213',state:'disabled'}).total,1);
    assert.equal(pluginPage(fixture,{kind:'engines',query:'engine_213',state:'enabled'}).total,0);
    assert.equal(pluginPage(fixture,{kind:'engines',state:'error'}).total,18);
    assert.equal(pluginPage(fixture,{kind:'engines',query:'community game'}).total,300);
    assert.equal(pluginPage(fixture,{kind:'engines',query:'Żółty'},plugin=>plugin.id==='engine_012'?'Żółty kot':plugin.name).items[0].id,'engine_012');
    assert.deepEqual(pluginPage(fixture,{kind:'utilities',page:99}),{items:[],total:0,page:0,limit:12});
});

test('filtering and page changes preserve immutable uncertain commands and independent drafts',async()=>{
    const calls=[];let lost=true;
    const commands=createCommands({request:async(url,{json})=>{
        calls.push(structuredClone(json));if(lost)throw new Error('Lost ACK');
        return {success:true,operation_id:json.operation_id,revision:'b'.repeat(64),replayed:true,warnings:[]};
    }},()=> 'plugin-catalog-fixture-command');
    const draft={settings:{model:'A',api_key:'synthetic-secret'}};
    await assert.rejects(commands.send('engine_214','/fixture','a'.repeat(64),draft));
    for(const state of ['all','enabled','disabled','error'])for(const page of [0,1,24])pluginPage(fixture,{kind:'engines',state,page});
    draft.settings.model='Later draft';lost=false;
    await commands.send('engine_214','/fixture','c'.repeat(64),draft);
    assert.deepEqual(calls[0],calls[1]);assert.equal(draft.settings.model,'Later draft');
});
