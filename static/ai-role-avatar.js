/* Local vector artwork only. Never accept SVG, URLs or markup from a provider. */
(function(root){
    'use strict';
    const ink='currentColor', paper='var(--ai-paper,white)', tint='var(--ai-tint,currentColor)';
    /** @typedef {[fill:string,d:string,stroke?:string,width?:number]} Layer */
    /** @type {Readonly<Record<string,{color:string,light:string,layers:Layer[]}>>} */
    const profiles=Object.freeze({
        translator:{color:'#6840cf',light:'#b8a1ff',layers:[
            [tint,'M6 3H16a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H9l-5 4v-4a3 3 0 0 1-2-3V7a4 4 0 0 1 4-4Z',ink,2],
            ['none','M6.5 13.5 10 6.4l3.5 7.1M8 11h4',ink,2],
            [ink,'M16 12h10a4 4 0 0 1 4 4v8a3 3 0 0 1-2 3v4l-5-4h-7a4 4 0 0 1-4-4v-7a4 4 0 0 1 4-4Z',paper,1.3],
            ['none','M21 15v2m-5 0h10m-2.7 0c-.5 3.2-3.1 6-6.1 7M18.5 19.5c1.4 2.3 3.3 3.7 6.3 4.5',paper,1.75]
        ]},
        proofreader:{color:'#2267cc',light:'#7fbaff',layers:[
            [tint,'M6 3h13a3 3 0 0 1 3 3v20a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3Z',ink,2],
            ['none','m7.5 10 2.6 2.7L15 7.5M7.5 18H12m-4.5 5h3',ink,2.4],
            [ink,'m13 26 1.7-6.3L25.3 9a2.8 2.8 0 0 1 4 0l.6.7a2.8 2.8 0 0 1 0 4L19.2 24.4Z',paper,1.5],
            ['none','m23 11.6 4.2 4.2m-12.4 4 3.8 3.8',paper,1.8]
        ]},
        lore:{color:'#047d62',light:'#5edcb6',layers:[
            [ink,'M1 7Q9 5 16 9 23 5 31 7v20q-8-2.5-15 1.5Q9 24.5 1 27Z'],
            [paper,'M4 4Q10 3 16 7 22 3 28 4v18q-6-1-12 3-6-4-12-3Z',ink,2],
            [tint,'M17 7.5q5-3 10-2.6v16.2q-5-.2-10 2.7Z'],
            [ink,'M20 5.2q2.5-1.1 5-1v10L22.5 12 20 14.5Z'],
            ['none','M16 7v18M8 10l4 1m-4 4 4 1',ink,2]
        ]},
        coordinator:{color:'#c03870',light:'#ff91b6',layers:[
            ['none','M16 10v12M5 22v-3a2.5 2.5 0 0 1 2.5-2.5h17A2.5 2.5 0 0 1 27 19v3',ink,2.4],
            [ink,'M14.4 1.9a2.3 2.3 0 0 1 3.2 0l4.8 4.8a2.3 2.3 0 0 1 0 3.2l-4.8 4.8a2.3 2.3 0 0 1-3.2 0L9.6 9.9a2.3 2.3 0 0 1 0-3.2Z',paper,1.2],
            [paper,'M16 4.4q.8 3.1 3.9 3.9-3.1.8-3.9 3.9-.8-3.1-3.9-3.9 3.1-.8 3.9-3.9Z'],
            [tint,'M5 22a3.5 3.5 0 1 0 .01 0M27 22a3.5 3.5 0 1 0 .01 0',ink,2],
            [ink,'M16 21a4.5 4.5 0 1 0 .01 0']
        ]},
        qa:{color:'#b55a09',light:'#ffbb5c',layers:[
            [ink,'M16 1.5Q21.7 5.3 29 6.2v6.2q0 12.2-13 18.1Q3 24.6 3 12.4V6.2Q10.3 5.3 16 1.5Z'],
            ['var(--ai-highlight,#f8aa36)','M16 4.6q-5 3-10.4 3.8v4q0 9.9 10.4 15.1Z'],
            ['none','m10 15.7 4.2 4.2L22.6 11',paper,3.3]
        ]},
        graphic_detector:{color:'#03738d',light:'#6addf0',layers:[
            ['none','M3 10V6q0-3 3-3h4m12 0h4q3 0 3 3v4m0 12v4q0 3-3 3h-4m-12 0H6q-3 0-3-3v-4',ink,2.6],
            [tint,'M7 8h18v16H7Z'],
            [ink,'M6 24v-3l6-6 4 4 4.5-5 5.5 6v4ZM12 8a2.5 2.5 0 1 0 .01 0']
        ]},
        graphic_editor:{color:'#7540bd',light:'#c3a0ff',layers:[
            [ink,'M10 19 24.5 3.8Q27 .6 29 3t-1 5L15 23Z'],
            [tint,'M2 28c6-1 1-9 10-9 8 4 2 13-10 9Z',ink,2.2],
            ['none','m12 17 5 5',paper,2],
            [ink,'M8 2q.7 5 6 6-5.3 1-6 6-1-5-6-6 5-1 6-6Zm16 16q.6 4 5 5-4.4 1-5 5-1-4-5-5 4-1 5-5Z']
        ]},
        graphic_quality:{color:'#a9550b',light:'#ffbd6b',layers:[
            [tint,'M6 4h16q3 0 3 3v14q0 3-3 3H6q-3 0-3-3V7q0-3 3-3Z',ink,2],
            [ink,'M4 22v-3l6-6 4 4 4-5 6 7v4H5ZM10 7a2.1 2.1 0 1 0 .01 0'],
            [ink,'M22 13a8.6 8.6 0 1 0 .01 0',paper,1.5],
            ['none','m18.2 21.3 2.7 2.8 5-5.4',paper,2.4]
        ]}
    });
    /** @param {Document} document @param {string} role @returns {HTMLSpanElement} */
    function create(document,role){
        const profile=Object.hasOwn(profiles,role)?profiles[role]:profiles.coordinator;
        const wrap=document.createElement('span');
        wrap.className='sn-ai-avatar';wrap.dataset.aiRole=role;
        wrap.style.setProperty('--ai-avatar-color',profile.color);
        wrap.style.setProperty('--ai-avatar-light',profile.light);
        wrap.setAttribute('aria-hidden','true');
        const ns='http://www.w3.org/2000/svg';
        const svg=document.createElementNS(ns,'svg');
        svg.setAttribute('viewBox','0 0 32 32');
        svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
        for(const [fill,d,stroke,width] of profile.layers){
            const path=document.createElementNS(ns,'path');
            path.setAttribute('d',d);path.setAttribute('fill',fill);
            if(stroke){path.setAttribute('stroke',stroke);path.setAttribute('stroke-width',String(width));}
            svg.append(path);
        }
        wrap.append(svg);
        return wrap;
    }
    const api=Object.freeze({create});if(typeof module!=='undefined')module.exports=api;else Object.assign(root,{ScriptNekoAiRoleAvatar:api});
})(globalThis);
