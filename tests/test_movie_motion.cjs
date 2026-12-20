// SPDX-License-Identifier: GPL-3.0-only
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {END, MAX, initial, valid, sample, frame, put, remove, preset, split} =
  require('../static/movie-motion.js');

const a = Object.freeze({x:0, y:10000, scale:10, rotation:-360, opacity:0});
const b = Object.freeze({x:10000, y:0, scale:500, rotation:360, opacity:100});
const track = (keys, easing='linear') => Object.freeze({
  layer:99, easing, keys:Object.freeze(keys.map(Object.freeze))
});
const line = track([frame(0,a),frame(END,b)]);

test('the offline browser script exposes the same frozen API without a DOM', () => {
  const sandbox = {window:{}};
  vm.runInNewContext(fs.readFileSync(require.resolve('../static/movie-motion.js'),'utf8'),sandbox);
  const api = sandbox.window.ScriptNekoMotion;
  assert.ok(Object.isFrozen(api));
  assert.ok(api.valid(line));
  assert.equal(api.sample(line,5000).x,5000);
});

test('default placement follows subtitle alignment and does not share state', () => {
  assert.deepEqual(initial(),{x:5000,y:8200,scale:100,rotation:0,opacity:100});
  assert.deepEqual(initial(2),initial());
  assert.equal(initial(5).y,5000);
  assert.equal(initial(8).y,1000);
  assert.notStrictEqual(initial(5),initial(5));
});

test('motion contract rejects invalid shapes, unknown fields, wrong order and bounds', () => {
  assert.equal(END,10000);
  assert.equal(MAX,64);
  assert.ok(valid(line));
  assert.ok(valid(track([frame(5000,initial())],'smooth')));
  const first = line.keys[0];
  const bad = [
    null, undefined, [], {}, {...line,extra:1}, {...line,layer:-1}, {...line,layer:100},
    {...line,layer:false}, {...line,easing:'cubic'}, {...line,keys:{}}, {...line,keys:[]},
    {...line,keys:[null]}, {...line,keys:[first,first]}, {...line,keys:line.keys.toReversed()},
    {...line,keys:Array.from({length:65},(_,i)=>frame(i,a))}
  ];
  for (const value of bad) assert.equal(valid(value),false);
  for (const changes of [
    {t:-1}, {t:10001}, {t:0.1}, {x:-1}, {x:10001}, {y:-1}, {y:10001},
    {scale:9}, {scale:501}, {opacity:-1}, {opacity:101}, {rotation:-361},
    {rotation:361}, {rotation:Infinity}, {opacity:null}, {x:'1'}, {y:NaN},
    {scale:true}, {x:undefined}, {extra:42}
  ]) assert.equal(valid(track([{...first,...changes}])),false);
});

test('linear interpolation acts on every field and holds the outer poses', () => {
  const m = track([frame(1000,a),frame(9000,b)]);
  for (const t of [0,500,1000]) assert.deepEqual(sample(m,t),a);
  for (const t of [9000,9500,END]) assert.deepEqual(sample(m,t),b);
  assert.deepEqual(sample(m,3000),{x:2500,y:7500,scale:132.5,rotation:-180,opacity:25});
  assert.deepEqual(frame(3000,sample(m,3000)),{t:3000,x:2500,y:7500,scale:133,rotation:-180,opacity:25});
  const still = track([frame(2700,b)]);
  for (const t of [0,2700,END]) assert.deepEqual(sample(still,t),b);
});

test('smoothstep restarts at each key and is independent of cue start and duration', () => {
  const m = track([frame(0,a),frame(4000,b),frame(END,a)],'smooth');
  assert.equal(sample(m,1000).opacity,15.625);
  assert.equal(sample(m,3000).opacity,84.375);
  assert.deepEqual(sample(m,4000),b);
  assert.equal(sample(m,5500).opacity,84.375);
  const pose = (ms, start, duration) => sample(m, (ms-start)*END/duration);
  assert.deepEqual(pose(1025,1000,250),pose(3150,2000,11500));
});

test('adding a first change anchors the base, an explicit key alone holds its pose', () => {
  const base = initial(8);
  const still = put(null,2500,{},base);
  assert.deepEqual(still.keys,[frame(2500,base)]);
  const move = put(null,2500,{x:300},base);
  assert.deepEqual(move.keys,[frame(0,base),frame(2500,{...base,x:300})]);
  assert.ok(valid(move));
  assert.equal(move.layer,0);
  assert.equal(move.easing,'linear');
  assert.equal(put(null,0,{x:300}).keys.length,1);
});

test('undo snapshots remain intact across insert, replace and delete gestures', () => {
  const before = structuredClone(line);
  const added = put(line,5000,{rotation:45});
  assert.deepEqual(added.keys.map(k=>k.t),[0,5000,END]);
  const key = {t:5000,x:5000,y:5000,scale:255,rotation:45,opacity:50};
  assert.deepEqual(added.keys[1],key);
  const replaced = put(added,5000,{opacity:80});
  assert.deepEqual(replaced.keys[1],{...key,opacity:80});
  assert.deepEqual(added.keys[1],key);
  assert.deepEqual(remove(replaced,5000),line);
  assert.equal(replaced.keys.length,3);
  assert.deepEqual(line,before);
  assert.equal(remove(remove(line,0),END),null);
});

test('at the key limit, replacing a key works and inserting another fails cleanly', () => {
  const full = track(Array.from({length:64},(_,i)=>frame(i+1,a)));
  assert.ok(valid(full));
  assert.equal(put(full,500,{x:50}),null);
  assert.ok(valid(put(full,1,{x:1000})));
  assert.equal(full.keys[0].x,0);
  for (const cut of [1,32,64,65]) assert.ok(split(full,cut).every(valid));
});

test('presets keep the layer, clamp values and converge on the intended base', () => {
  const base = Object.freeze({...initial(5),x:50,scale:10,opacity:70,rotation:15});
  for (const name of ['slide','zoom','fade']) {
    const m = preset(name,base,12);
    assert.ok(valid(m));
    assert.equal(m.layer,12);
    assert.equal(m.easing,'smooth');
    assert.equal(sample(m,0).opacity,0);
    assert.deepEqual(sample(m,5000),base);
    assert.equal(sample(m,END).opacity,name==='fade'?0:70);
  }
  assert.equal(sample(preset('slide',base),0).x,0);
  assert.equal(sample(preset('zoom',base),0).scale,10);
  assert.equal(sample(preset('slide',initial()),0).x,3000);
  assert.equal(sample(preset('zoom',initial()),0).scale,60);
  assert.throws(()=>preset('unknown',base),TypeError);
});

test('split retimes both halves and keeps the original poses at the join and endpoints', () => {
  const [left,right] = split(line,4000);
  assert.deepEqual(sample(left,END),sample(line,4000));
  for (const [half,t] of [[left,2000],[right,7000]]) {
    const actual = sample(half,5000), expected = sample(line,t);
    for (const field of Object.keys(expected)) {
      assert.ok(Math.abs(actual[field]-expected[field]) < 1e-10,field);
    }
  }
  assert.deepEqual(sample(right,0),sample(left,END));
  assert.deepEqual(sample(left,0),a);
  assert.deepEqual(sample(right,END),b);
  assert.equal(line.keys.length,2);
  for (const cut of [-1,0,5000.1,END,END+1,NaN]) assert.throws(()=>split(line,cut),RangeError);
});

test('cuts before, at and after keys retain a continuous rounded seam and valid times', () => {
  const m = track([frame(2000,a),frame(4000,b),frame(8000,a)],'smooth');
  for (const cut of [1,1999,2000,2001,2500,4000,4444,8000,9000,9999]) {
    const [left,right] = split(m,cut);
    for (const half of [left,right]) {
      assert.ok(valid(half));
      assert.equal(half.layer,m.layer);
      assert.equal(half.easing,m.easing);
    }
    assert.deepEqual(sample(left,END),sample(right,0));
    assert.deepEqual(frame(cut,sample(left,END)),frame(cut,sample(m,cut)));
    assert.deepEqual(sample(left,0),a);
    assert.deepEqual(sample(right,END),a);
  }
});
