// SPDX-License-Identifier: GPL-3.0-only
// Integer key positions and times in ten-thousandths of the picture and cue.
// Keeping these independent of pixels and milliseconds lets a cue be retimed.
(function (root) {
    'use strict';
    const END = 10000;
    const MAX = 64;
    const bounds = {x:[0,END], y:[0,END], scale:[10,500], rotation:[-360,360], opacity:[0,100]};
    const fields = Object.keys(bounds);
    const int = (value,min,max) => Number.isInteger(value) && value >= min && value <= max;
    const record = (obj,count) => obj && typeof obj === 'object' && !Array.isArray(obj) && Object.keys(obj).length === count;
    function valid(motion) {
        if (!record(motion,3) || !int(motion.layer,0,99) || !['smooth','linear'].includes(motion.easing) ||
            !Array.isArray(motion.keys) || !int(motion.keys.length,1,MAX)) return false;
        let previous = -1;
        for (const key of motion.keys) {
            if (!record(key,6) || !int(key.t,previous+1,END) ||
                !fields.every(field => int(key[field],...bounds[field]))) return false;
            previous = key.t;
        }
        return true;
    }
    function initial(alignment = 2) {
        return {x:5000,y:alignment === 8 ? 1000 : alignment === 5 ? 5000 : 8200,scale:100,rotation:0,opacity:100};
    }
    function sample({keys,easing}, t) {
        let lo = 0, hi = keys.length;
        while (lo < hi) {
            const mid = (lo + hi) >> 1;
            if (keys[mid].t <= t) lo = mid + 1;
            else hi = mid;
        }
        const a = keys[Math.max(0,lo-1)], b = keys[Math.min(lo,keys.length-1)];
        const u = a === b ? 0 : (t-a.t)/(b.t-a.t);
        const ratio = easing === 'smooth' ? u*u*(3-2*u) : u;
        const point = {};
        for (const name of fields) point[name] = a[name] + (b[name]-a[name])*ratio;
        return point;
    }
    function frame(t,pose) {
        const key = {t};
        for (const name of fields) key[name] = Math.round(pose[name]);
        return key;
    }
    // Return a new motion on every edit so one gesture can be undone atomically.
    function put(motion,t,changes,base = initial()) {
        const next = motion || {layer:0,easing:'linear',keys:[]};
        const keys = next.keys.filter(key => key.t !== t);
        if (keys.length >= MAX) return null;
        const pose = motion ? sample(motion,t) : base;
        if (!motion && t > 0 && Object.keys(changes).length) keys.push(frame(0,base));
        keys.push(frame(t,{...pose,...changes}));
        keys.sort((a,b) => a.t-b.t);
        return {...next,keys};
    }
    function remove(motion,t) {
        const keys = motion.keys.filter(key => key.t !== t);
        return keys.length ? {...motion,keys} : null;
    }
    function preset(type,base,layer = 0) {
        const key = (t,change) => frame(t,{...base,...change});
        const motion = {layer,easing:'smooth'};
        switch (type) {
            case 'slide':
                return {...motion,keys:[key(0,{x:Math.max(0,base.x-2000),opacity:0}),key(3000)]};
            case 'zoom':
                return {...motion,keys:[key(0,{scale:Math.max(10,base.scale*.6),opacity:0}),key(3000)]};
            case 'fade':
                return {...motion,keys:[key(0,{opacity:0}),key(2000),key(8000),key(END,{opacity:0})]};
            default: throw new TypeError('Unknown animation');
        }
    }
    function split(motion,cut) {
        if (!int(cut,1,END-1)) throw new RangeError('Outside cue');
        const point = sample(motion,cut);
        function half(left) {
            const keys = motion.keys.filter(k => left ? k.t < cut : k.t > cut)
                .map(k => frame(Math.round(END*(left ? k.t/cut : (k.t-cut)/(END-cut))),k));
            // An unchanging extension at either edge does not need an extra key.
            if (!keys.length || (left ? cut <= motion.keys.at(-1).t : cut >= motion.keys[0].t)) {
                if (left) keys.push(frame(END,point));
                else keys.unshift(frame(0,point));
            }
            return {...motion,keys};
        }
        return [half(true),half(false)];
    }
    const api = Object.freeze({END, MAX, initial, valid, sample, frame, put, remove, preset, split});
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    if (root) root.ScriptNekoMotion = api;
})(typeof window !== 'undefined' ? window : null);
