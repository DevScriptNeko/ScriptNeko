"use strict";
const {test}=require('node:test');
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');

function runtime() {
 const english={'example.label':'Example'},polish={'example.label':'Przykład'};
 const full={schema_version:1,default_language:'en',revision:'a'.repeat(64),diagnostics:[],
  languages:[{language:'en',name:'English',native_name:'English',direction:'ltr'},
   {language:'pl',name:'Polish',native_name:'Polski',direction:'ltr'}]};
 const wire=language=>({...full,language,catalogs:language==='pl'?{en:english,pl:polish}:{en:english}});
 const deliveries=new Map(),events=[];
 const document={documentElement:{setAttribute(){}},getElementById:id=>id==='scriptneko-localization-bootstrap'?{textContent:JSON.stringify(wire('en'))}:null,
  querySelectorAll:()=>[],addEventListener(){},dispatchEvent:event=>{events.push(event);return true;}};
 const context=vm.createContext({document,addEventListener(){},fetch:url=>new Promise(resolve=>{
  const language=new URL(url,'http://localhost').searchParams.get('language');
  deliveries.set(language,()=>resolve({ok:true,json:async()=>wire(language)}));
 }),localStorage:{getItem:()=>null,setItem(){}},CustomEvent:class{constructor(type,options){this.type=type;this.detail=options.detail;}}});
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/i18n.js'),'utf8'),context);
 return {I18N:context.I18N,deliveries,events};
}

test('discovery started during a pending language selection cannot restore the previous language',async()=>{
 const {I18N,deliveries}=runtime();
 const select=I18N.setLang('pl');
 const refresh=I18N.refresh();
 deliveries.get('pl')();await select;
 assert.equal(I18N.getLang(),'pl');
 deliveries.get('en')();await refresh;
 assert.equal(I18N.getLang(),'pl');
 assert.equal(I18N.t('example.label'),'Przykład');
});

test('discovery resolving first cannot erase the pending selected language',async()=>{
 const {I18N,deliveries}=runtime();
 const select=I18N.setLang('pl');
 const refresh=I18N.refresh();
 deliveries.get('en')();await refresh;
 deliveries.get('pl')();await select;
 assert.equal(I18N.getLang(),'pl');
});
