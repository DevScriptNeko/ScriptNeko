'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const file=path.resolve(__dirname,'../static/appearance-layout.js');
const {scaleFor}=require(file);
test('reference scale matches the approved desktop and laptop canvas',()=>{
    assert.equal(scaleFor(1672,941,1440,941,1024),1);
    assert.equal(scaleFor(1534,742,1440,941,1024),742/941);
    assert.equal(scaleFor(1280,800,1440,941,1024),800/941);
    assert.equal(scaleFor(1920,1200,1440,941,1024),1200/941);
});
test('compact and invalid canvases retain native sizing',()=>{
    for(const width of [320,390,960,1024])assert.equal(scaleFor(width,844,1440,941,1024),1);
    for(const value of [0,-1,NaN,Infinity])assert.equal(scaleFor(1534,742,1440,value,1024),1);
});
test('scale is ready before body parsing and updates after resize or BFCache',()=>{
    const values=new Map(),events=new Map();
    const window={innerWidth:1534,innerHeight:742,
        document:{documentElement:{dataset:{appearanceReferenceWidth:'1440',appearanceReferenceHeight:'941',appearanceCompactBreakpoint:'1024'},style:{setProperty:(key,value)=>values.set(key,value)}}},
        addEventListener:(name,handler)=>events.set(name,handler)};
    vm.runInNewContext(fs.readFileSync(file,'utf8'),{window});
    assert.equal(Number(values.get('--appearance-scale')),742/941);
    window.innerWidth=390;events.get('resize')();assert.equal(values.get('--appearance-scale'),'1');
    window.innerWidth=1672;window.innerHeight=941;events.get('pageshow')();assert.equal(values.get('--appearance-scale'),'1');
});

test('themes without reference dimensions remain untouched',()=>{
    vm.runInNewContext(fs.readFileSync(file,'utf8'),{window:{document:{documentElement:{dataset:{},style:{setProperty:()=>assert.fail('unconfigured theme changed')}}},addEventListener:()=>assert.fail('unconfigured theme subscribed')}});
});
