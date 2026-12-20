// SPDX-License-Identifier: GPL-3.0-only
// Per-cue editing and preview. The player owns the only clock, including while seeking.
(function (root) {
    'use strict';
    function create({el,t,read,select,jump,changed,status,stamp,confirmAction}) {
        const M = root.ScriptNekoMotion, end = M.END;
        const video = el('video'), stage = el('stage'), preview = el('preview');
        const panel = el('motion'), timeline = el('key-time'), marks = el('key-marks');
        const fields = el('transform'), toggle = el('key-toggle');
        const history = new WeakMap();
        const clamp = value => Math.round(Math.max(0, Math.min(end,value)));
        const msAt = (cue,tick) => cue.start_ms + Math.round((cue.end_ms-cue.start_ms)*tick/end);
        let pin, playing, gesture, displayCue, displayMotion, lastFocus;
        const motionOf = cue => gesture?.cue === cue && gesture.draft || cue.motion;
        let onscreen = [];
        const base = () => M.initial(read().track?.style.alignment);
        function cursor(cue,position) {
            if (pin && pin.cue === cue && pin.ms === position && video.paused) return pin.tick;
            return clamp(end*(position-cue.start_ms)/(cue.end_ms-cue.start_ms));
        }
        function go(tick) {
            const cue = read().selected;
            if (!cue || read().busy) return;
            playing = null;
            video.pause();
            const ms = msAt(cue,tick);
            pin = {cue,ms,tick};
            jump(ms);
        }
        function warning() {
            const animated = !!read().track?.cues.some(cue => cue.motion);
            el('motion-plain').hidden = !animated || el('format').value === 'ASS';
        }
        el('format').addEventListener('change', warning);
        function remember(cue,original) {
            const stack = history.get(cue) || [];
            stack.push(original);
            if (stack.length > 40) stack.shift();
            history.set(cue,stack);
        }
        function commit(cue,motion,record = true) {
            const state = read();
            if (!state.editable || cue !== state.selected) return;
            if (record) remember(cue,cue.motion);
            if (motion) cue.motion = motion;
            else delete cue.motion;
            changed();
            warning();
            render(onscreen);
        }
        function newKey(cue,tick,patch) {
            const result = M.put(cue.motion,tick,patch,gesture?.pose || base());
            if (!result) status('movies.motion.limit',true);
            return result;
        }
        function edit(patch) {
            const {selected:cue,position,editable} = read();
            if (!editable || !cue) return;
            const tick = cursor(cue,position);
            const next = newKey(cue,tick,patch);
            if (next) {
                go(tick);
                commit(cue,next);
            }
        }
        function markStrip(cue,keys) {
            while (marks.childElementCount > keys.length) marks.lastChild.remove();
            for (const [i,key] of keys.entries()) {
                const mark = marks.children[i] || document.createElement('button');
                if (!mark.parentNode) {
                    mark.type = 'button';
                    mark.className = 'mv-diamond';
                    marks.append(mark);
                }
                const title = stamp(msAt(cue,key.t));
                if (mark.title === title && mark.dataset.tick === String(key.t)) continue;
                mark.style.left = key.t/100 + '%';
                mark.dataset.tick = key.t;
                mark.title = title;
                mark.setAttribute('aria-label',title);
            }
        }
        function inputs(cue,tick,force) {
            const motion = motionOf(cue);
            const pose = motion ? M.sample(motion,tick) : base();
            const values = {...M.frame(tick,pose),layer:motion?.layer || 0};
            for (const input of fields.elements) {
                if (!force && document.activeElement === input && video.paused) continue;
                const divisor = ['x','y'].includes(input.name) ? 100 : 1;
                const value = String(values[input.name]/divisor);
                if (input.value !== value) input.value = value;
            }
        }
        function buttonLabel(button,key) {
            button.dataset.i18nTitle = button.dataset.i18nAriaLabel = key;
            button.title = t(key);
            button.setAttribute('aria-label',button.title);
        }
        function syncStrip(force = false) {
            const {selected:cue,position,editable,busy} = read();
            panel.hidden = !cue;
            if (!cue) {
                marks.replaceChildren();
                displayCue = displayMotion = pin = playing = null;
                return;
            }
            const tick = cursor(cue,position);
            const play = el('motion-play');
            if (play.hasAttribute('data-playing') !== !!playing) {
                play.toggleAttribute('data-playing',!!playing);
                buttonLabel(play, playing ? 'jobControl.pause' : 'movies.motion.preview');
            }
            const motion = motionOf(cue), keys = motion?.keys || [];
            const rebuild = cue !== displayCue || motion !== displayMotion;
            if (rebuild) {
                displayCue = cue;
                displayMotion = motion;
                markStrip(cue,keys);
                el('key-count').textContent = String(keys.length);
                el('easing').value = motion?.easing || 'linear';
                el('motion-hint').hidden = !!keys.length;
                const index = read().track.cues.indexOf(cue);
                el('list').children[index]?.toggleAttribute('data-motion',!!motion);
            }
            if (force || rebuild) {
                fields.disabled = el('easing').disabled = el('preset').disabled = !editable;
                el('motion-reset').disabled = !editable || !motion;
                el('motion-undo').disabled = !editable || !history.get(cue)?.length;
                el('motion-play').disabled = busy || !video.hasAttribute('src');
                timeline.disabled = busy;
            }
            const hit = keys.findIndex(k => k.t === tick);
            if (force || rebuild || lastFocus !== hit) {
                for (const [i,mark] of Array.from(marks.children).entries()) {
                    if (hit === i) mark.setAttribute('aria-current','true');
                    else mark.removeAttribute('aria-current');
                    mark.disabled = busy;
                }
                toggle.setAttribute('aria-pressed',String(hit >= 0));
                const key = hit >= 0 ? 'movies.motion.remove' : 'movies.motion.add';
                buttonLabel(toggle,key);
                toggle.disabled = !editable;
                lastFocus = hit;
            }
            el('key-prev').disabled = busy || !keys.length || keys[0].t >= tick;
            el('key-next').disabled = busy || !keys.length || keys.at(-1).t <= tick;
            timeline.value = tick;
            timeline.setAttribute('aria-valuetext',stamp(msAt(cue,tick)));
            el('key-cursor').style.left = tick/100 + '%';
            inputs(cue,tick,!video.paused);
        }
        function fit() {
            // Video uses object-fit:contain. Measure its decoded image, excluding both bars.
            const width = stage.clientWidth;
            // Reserve the native transport area for preview only. Export coordinates stay unchanged.
            const controlsSpace=video.hidden?0:64;
            const height = Math.max(1,stage.clientHeight-controlsSpace);
            const aspect = video.videoWidth && !video.hidden ? video.videoWidth / video.videoHeight : 16/9;
            const w = Math.min(width,height*aspect), h = Math.min(height,width/aspect);
            preview.style.width = w+'px';
            preview.style.height = h+'px';
            preview.style.left = (width-w)/2+'px';
            preview.style.top = (height-h)/2+'px';
            // Match the visible video to the subtitle canvas, including while dragging a keyframe.
            video.style.width = preview.style.width;
            video.style.left = preview.style.left;
            video.style.top = preview.style.top;
            video.style.height = h+controlsSpace+'px';
            return Math.min(w/1920,h/1080);
        }
        function render(indices,force = false) {
            const {track,selected,position,editable} = read();
            if (!track) {
                onscreen = [];
                preview.replaceChildren();
                syncStrip();
                return;
            }
            if (pin && (pin.cue !== selected || pin.ms !== position || !video.paused)) pin = null;
            // Editing the last key at the exclusive end must still show that key.
            if (pin && selected && position === selected.end_ms && !indices.includes(track.cues.indexOf(selected))) {
                indices = [...indices,track.cues.indexOf(selected)];
            }
            if (force || indices.length !== onscreen.length || indices.some((n,i)=>n !== onscreen[i])) {
                onscreen = indices.slice();
                const fragment = document.createDocumentFragment();
                for (const n of indices) {
                    const caption = document.createElement('span');
                    caption.className = 'mv-caption';
                    caption.dataset.index = n;
                    const text = document.createElement('span');
                    text.dir = 'auto';
                    caption.append(text);
                    fragment.append(caption);
                }
                preview.replaceChildren(fragment);
            }
            preview.toggleAttribute('data-edit',editable && video.paused && !playing);
            let staticCount = 0;
            const statics = [];
            for (let i=0; i<onscreen.length; i++) {
                const cue = track.cues[onscreen[i]], caption = preview.children[i];
                if (!cue || !caption) continue;
                const text = cue.text || cue.source_text || '';
                if (caption.firstChild.textContent !== text) caption.firstChild.textContent = text;
                const motion = motionOf(cue), moving = !!motion;
                caption.toggleAttribute('data-selected',cue === selected);
                caption.toggleAttribute('data-moving',moving);
                if (!moving) {
                    statics.push(caption);
                    staticCount++;
                    continue;
                }
                const pose = M.sample(motion, cursor(cue,position));
                caption.style.left = (pose.x/100)+'%';
                caption.style.top = (pose.y/100)+'%';
                caption.style.zIndex = motion.layer;
                caption.style.transform = 'translate(-50%,-50%) rotate('+pose.rotation+'deg) scale('+pose.scale/100+')';
                caption.firstChild.style.opacity = pose.opacity/100;
            }
            // Ordinary captions stack automatically until individually positioned.
            if (staticCount) {
                const align = track.style.alignment;
                const height = staticCount > 1 ? statics.reduce((sum,node)=>sum+node.offsetHeight,0) : 0;
                let offset = align === 8 ? 0 : align === 5 ? -height/2 : -height;
                for (const node of statics) {
                    node.style.left = '50%';
                    node.style.top = base().y/100+'%';
                    node.style.zIndex = 0;
                    node.firstChild.style.opacity = 1;
                    node.style.transform = staticCount === 1 ? 'translate(-50%,-50%)' :
                        'translate(-50%,'+offset+'px)';
                    if (staticCount > 1) offset += node.offsetHeight;
                }
            }
            syncStrip();
        }
        function sync() {
            if (playing && (playing !== read().selected || read().busy)) playing = null;
            if (gesture && (!read().editable || gesture.cue !== read().selected)) {
                gesture = null;
                render(onscreen);
            }
            syncStrip(true);
            preview.toggleAttribute('data-edit',read().editable && video.paused && !playing);
            warning();
        }
        function reset() {
            pin = gesture = playing = displayCue = displayMotion = null;
            onscreen = [];
            preview.replaceChildren();
            marks.replaceChildren();
        }
        function split(cue,part,ms) {
            if (cue.motion) {
                const cut = Math.max(1,Math.min(end-1,cursor(cue,ms)));
                [cue.motion,part.motion] = M.split(cue.motion,cut);
                history.delete(cue);
            }
        }

        function changeOption(name,value) {
            const {selected:cue,editable} = read();
            if (!cue || !editable) return;
            const current = cue.motion || M.put(null,0,{},base());
            commit(cue,{...current,[name]:value});
        }
        fields.addEventListener('focusin',() => video.pause());
        fields.addEventListener('change',event => {
            const input = event.target;
            const {selected:cue,editable} = read();
            if (!cue || !editable) return;
            if (input.validity.valid && input.value !== '') {
                if (input.name === 'layer') changeOption('layer',input.valueAsNumber);
                else edit({[input.name]: Math.round(input.valueAsNumber * (['x','y'].includes(input.name) ? 100 : 1))});
            }
            inputs(cue,cursor(cue,read().position),true);
        });
        fields.addEventListener('focusout',() => {
            const {selected:cue,position} = read();
            if (cue) inputs(cue,cursor(cue,position),true);
        });
        el('easing').onchange = event => changeOption('easing',event.target.value);
        timeline.oninput = () => go(Number(timeline.value));
        toggle.onclick = () => {
            const {selected:cue,position,editable} = read();
            if (!cue || !editable) return;
            const tick = cursor(cue,position);
            if (cue.motion?.keys.some(key => key.t === tick)) {
                go(tick);
                commit(cue,M.remove(cue.motion,tick));
            } else edit({});
        };
        function step(direction) {
            const {selected:cue,position} = read();
            if (!cue?.motion) return;
            const tick = cursor(cue,position);
            const next = direction > 0 ? cue.motion.keys.find(key => key.t > tick)
                : cue.motion.keys.findLast(key => key.t < tick);
            if (next) go(next.t);
        }
        el('key-prev').onclick = () => step(-1);
        el('key-next').onclick = () => step(1);
        el('motion-undo').onclick = () => {
            const {selected:cue,editable} = read();
            const stack = history.get(cue);
            if (editable && stack?.length) commit(cue,stack.pop(),false);
        };
        el('motion-reset').onclick = () => {
            const cue = read().selected;
            if (cue?.motion) commit(cue,null);
        };
        el('preset').onchange = async event => {
            const type = event.target.value;
            event.target.value = '';
            const {selected:cue,editable} = read();
            if (!cue || !editable || !type) return;
            const current = cue.motion;
            if (current && !await confirmAction('movies.motion.replace')) return;
            if (read().selected !== cue || !read().editable || cue.motion !== current) return;
            const pose = current ? M.sample(current,end/2) : base();
            if (!pose.opacity) pose.opacity = 100;
            commit(cue,M.preset(type,pose,current?.layer));
            go(end/2);
        };

        // A gesture previews a draft. Only release commits a change to the saved payload.
        preview.addEventListener('pointerdown',event => {
            const caption = event.target.closest('.mv-caption');
            const {track,selected,position,editable} = read();
            if (!editable || gesture || !video.paused || !caption || event.button || !event.isPrimary) return;
            const cue = track.cues[Number(caption.dataset.index)];
            if (!cue) return;
            event.preventDefault();
            if (cue !== selected) select(cue);
            const tick = cursor(cue,position);
            const {width,height,left,top} = preview.getBoundingClientRect();
            if (!width || !height) return;
            // A plain line can be offset by other lines stacked at the same time.
            const bounds = caption.getBoundingClientRect();
            const pose = cue.motion ? M.sample(cue.motion,tick) : {
                ...base(), x:clamp(end*(bounds.left+bounds.width/2-left)/width),
                y:clamp(end*(bounds.top+bounds.height/2-top)/height)
            };
            gesture = {id:event.pointerId,cue,tick,pose,width,height,x:event.clientX,y:event.clientY};
            preview.setPointerCapture(event.pointerId);
        });
        preview.addEventListener('pointermove',event => {
            const g = gesture;
            if (!g?.pose || event.pointerId !== g.id) return;
            const dx = event.clientX-g.x, dy = event.clientY-g.y;
            if (!g.draft && Math.hypot(dx,dy) < 2) return;
            g.draft = newKey(g.cue,g.tick,{
                x:clamp(g.pose.x + end*dx/g.width),y:clamp(g.pose.y + end*dy/g.height)
            });
            if (!g.draft) gesture = null;
            render(onscreen);
        });
        marks.addEventListener('click',event => {
            const mark = event.target.closest('.mv-diamond');
            if (mark && !event.detail) go(Number(mark.dataset.tick));
        });
        marks.addEventListener('pointerdown',event => {
            const mark = event.target.closest('.mv-diamond');
            const {selected:cue,editable} = read();
            if (!cue?.motion || gesture || !mark || event.button || !event.isPrimary) return;
            const tick = Number(mark.dataset.tick);
            go(tick);
            if (!editable) return;
            const keys = cue.motion.keys;
            const index = keys.findIndex(k => k.t === tick);
            gesture = {id:event.pointerId,cue,tick,index,x:event.clientX,width:marks.getBoundingClientRect().width,
                min:index ? keys[index-1].t+1 : 0,max:keys[index+1] ? keys[index+1].t-1 : end};
            marks.setPointerCapture(event.pointerId);
        });
        marks.addEventListener('pointermove',event => {
            const g = gesture;
            if (!g || g.pose || event.pointerId !== g.id || !g.width) return;
            const dx = event.clientX-g.x;
            if (!g.draft && Math.abs(dx) < 2) return;
            const tick = Math.max(g.min,Math.min(g.max,clamp(g.tick+end*dx/g.width)));
            const motion = g.cue.motion;
            const keys = motion.keys.map((key,i) => i === g.index ? {...key,t:tick} : key);
            g.draft = {...motion,keys};
            go(tick);
        });
        function finish(event) {
            if (!gesture || event.pointerId !== gesture.id) return;
            const {cue,draft,tick,pose} = gesture;
            gesture = null;
            if (draft && event.type === 'pointerup') commit(cue,draft);
            else if (draft) {
                if (!pose) go(tick);
                render(onscreen);
            }
        }
        for (const host of [preview,marks]) {
            for (const type of ['pointerup','pointercancel','lostpointercapture']) host.addEventListener(type,finish);
        }
        el('motion-play').onclick = async () => {
            const {selected:cue,busy} = read();
            if (!cue || busy || !video.hasAttribute('src')) return;
            if (playing && !video.paused) {
                playing = null;
                video.pause();
                return;
            }
            pin = null;
            playing = cue;
            jump(cue.start_ms);
            try { await video.play(); }
            catch (error) {
                playing = null;
                syncStrip();
                if (error.name !== 'AbortError') status('movies.unsupported',true);
            }
        };
        function stopAtEnd(ms) {
            if (!playing) return false;
            if (ms >= playing.end_ms || video.ended) {
                go(end);
                return true;
            }
            if (video.paused || ms < playing.start_ms - 1) playing = null;
            return false;
        }
        return {sync,render,fit,reset,split,stopAtEnd};
    }
    root.ScriptNekoMotionEditor = Object.freeze({create});
})(window);
