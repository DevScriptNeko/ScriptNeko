'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {analyzeSource}=require('../tools/locale_usage_js.cjs');
const analyze=(source,keys=[],file='static/feature.js',dom={})=>analyzeSource(source,file,new Set(keys),dom);
const referenced=result=>new Set(result.references.map(value=>value.key));

test('follows prefixed local wrappers and wrappers calling wrappers',()=>{
    const result=analyze("const t=k=>window.I18N.t('account.'+k);function message(key){return t(key)}message('saved');",['account.saved','account.old']);
    assert(referenced(result).has('account.saved'));assert(!result.families.some(value=>value.pattern==='account.*'));
    assert(!referenced(result).has('account.old'));
});
test('keeps default parameter call overrides and conditional alternatives',()=>{
    const result=analyze("const text=k=>I18N.t('a.'+k);function show(k='default'){return text(k)}show('saved');show();show(flag?'left':'right');");
    for(const key of ['a.saved','a.default','a.left','a.right'])assert(referenced(result).has(key),key);
});
test('resolves arrays, tuple iteration and push-built menu labels',()=>{
    const result=analyze("const options=[['x','first'],['y','last']];options.push(['z','middle']);for(const [id,key] of options)t('pages.'+key);");
    assert.deepEqual([...referenced(result)].sort(),['pages.first','pages.last','pages.middle']);
});
test('resolves inline and named maps without treating unknown keys as unused',()=>{
    const result=analyze("const map={x:'v3.tasks.title',y:'v3.tasks.body'};I18N.t(map[k]);I18N.t(({a:'v3.tasks.author'})[k]);",['v3.tasks.title','v3.tasks.body','v3.tasks.author']);
    for(const key of ['v3.tasks.title','v3.tasks.body','v3.tasks.author'])assert(referenced(result).has(key));
});
test('block scopes distinguish repeated loop variable names',()=>{
    const result=analyze("for(const [value,key]of [['x','a']]){t('label.'+key);for(const [value,key]of [['y','b']])t('label.'+key)}");
    assert.deepEqual([...referenced(result)].sort(),['label.a','label.b']);
});
test('selects the feasible caption branch when helper arguments are known',()=>{
    const result=analyze("function button(key){return t(['first','last'].includes(key)?'pages.'+key:'errors.'+key)}button('first');button('retry');");
    const keys=referenced(result);assert(keys.has('pages.first'));assert(keys.has('errors.retry'));
    assert(!keys.has('errors.first'));assert(!keys.has('pages.retry'));
});
test('recognizes injected workspace t and namespaced SDK t',()=>{
    const result=analyze("function create({t}){const text=k=>t('translator.'+k);text('start')}create({t:root.ScriptNekoWorkspaceI18n.text});");
    assert(referenced(result).has('v3.translator.start'));
    const plugin=analyze("host.t('panel.title')",[],'examples/plugins/workbench/panel.js');
    assert(referenced(plugin).has('plugins.workbench.panel.title'));
});
test('retains unresolved dynamic families and records forwarding boundaries',()=>{
    const result=analyze("t('roles.'+user.role);function relay(key){return I18N.t(key)}relay('known.caption');");
    assert(result.families.some(value=>value.pattern==='roles.*'));
    assert(referenced(result).has('known.caption'));
    assert(result.forwarders.some(value=>value.pattern==='@0@'));
    assert(!result.families.some(value=>value.pattern==='*'));
});
test('retains declarative DOM keys and dynamically assigned dataset values',()=>{
    const result=analyze("node.dataset.mobileText='loadMore';t('mobile.'+el.dataset.mobileText);const html='<span data-i18n-title=\"title.key\"></span>';",[],'static/feature.js',{mobileText:['close']});
    for(const key of ['mobile.loadMore','mobile.close','title.key'])assert(referenced(result).has(key));
});
test('preserves composed error-code keys sent to generic translation later',()=>{
    const result=analyze("const failure=key=>({code:'appearance.'+key});failure('invalidResponse');t(error.code)",['appearance.invalidResponse']);
    assert(referenced(result).has('appearance.invalidResponse'));
});

test('retains anchored composed families passed through an injected callback',()=>{
    const result=analyze("function metadata(profile,translate){return ['platform','distribution'].map(kind=>translate('gameProfileMetadata.'+kind+'.'+profile[kind]))}",
        ['gameProfileMetadata.platform.windows','gameProfileMetadata.distribution.steam','unrelated.old']);
    assert(result.families.some(value=>value.pattern.startsWith('gameProfileMetadata.')&&value.pattern.includes('*')));
    assert(!result.references.some(value=>value.key==='unrelated.old'));
});

test('generic translation forwarders do not retain an entire catalog as composed keys',()=>{
    const result=analyze("function text(key){return I18N.t('v3.'+key)}", 
        ['v3.oldCaption','v3.unrelated']);
    assert(!result.families.some(value=>value.pattern==='v3.*'));
    assert(result.forwarders.some(value=>value.pattern==='v3.@0@'));
});
test('invalid JavaScript is an audit error',()=>{
    assert.equal(analyze('function {').errors.length,1);
});
test('static-domain truncation fails closed instead of allowing deletion',()=>{
    const values=Array.from({length:513},(_,index)=>'key'+index);
    const result=analyze('for(const key of '+JSON.stringify(values)+")t('large.'+key)");
    assert(result.errors.some(value=>value.error.includes('512')));
});
