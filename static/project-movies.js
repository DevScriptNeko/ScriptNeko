/* SPDX-License-Identifier: GPL-3.0-only */
/* Local video playback, project-scoped manual subtitles. Only the track is sent. */
(() => {
    'use strict';
    const panel = document.getElementById('movies-workspace');
    if (!panel) return;
    const config = JSON.parse(document.getElementById('scriptneko-editor-bootstrap').textContent);
    if (!config.isLoggedIn || config.guestLinkOnly || config.MODULE_ACCESS?.movies !== true) return;
    const base = '/api/v1/projects/' + config.PROJECT_ID + '/video-subtitles';
    const el = key => document.getElementById('movies-' + key);
    const t = key => window.I18N.t(key);
    const video = el('video'), stage = el('stage'), seek = el('seek'), preview = el('preview');
    const list = el('list'), dialog = el('confirm'), catalog = el('catalog');
    const initialStyle = {fontSize:48,color:'#ffffff',outlineColor:'#000000',outline:2,bold:false,alignment:2};
    const request = (suffix = '', options = {}) => window.scriptNekoApi.request(base + suffix, options);
    const same = (a,b) => a && b && a.fingerprint === b.fingerprint && a.size === b.size && a.name === b.name;
    const fileKey = ({name,size,fingerprint}) => ({name,size,fingerprint});
    const stamp = ms => {
        const part = (unit,mod,width = 2) => String(Math.floor(ms / unit) % mod).padStart(width,'0');
        return [part(3600000,100),part(60000,60),part(1000,60)].join(':') + '.' + part(1,1000,3);
    };
    const timecode = value => {
        const v = /^(\d{1,2}):([0-5]\d):([0-5]\d)[.,](\d{3})$/.exec(value);
        return v ? ((Number(v[1])*60 + Number(v[2]))*60 + Number(v[3]))*1000 + Number(v[4]) : NaN;
    };
    const fail = key => {throw Object.assign(new Error(key),{ui:key});};
    let entries = [], track = null, selected = null, dirty = false, initialized = false;
    let recoverOnOpen = true, recovered = false, suspended = false;
    const scope = window.ScriptNekoBrowserScope;
    const draftKey = scope.key(scope.editor(document,config.PROJECT_ID),'subtitle-reload',1);
    let position = 0, permission = false, busy = false, revoked = false, reconnect = false;
    const folderFiles = new Map();
    // Local FFmpeg previews are available only through the verified installation.
    const profileURL = document.currentScript.dataset.profiles;
    let profiles = [], profileLoad;
    function loadProfiles() {
        if (profileLoad || !('webkitdirectory' in el('directory'))) return;
        const ready = () => {
            profiles = (window.ScriptNekoMovieProfiles || []).filter(row => !row.preview && !row.container);
            el('folder').hidden = revoked || !profiles.length;
        };
        if (window.ScriptNekoMovieProfiles) return ready();
        profileLoad = document.createElement('script');
        profileLoad.src = profileURL;
        profileLoad.onload = ready;
        profileLoad.onerror = () => {profileLoad.remove(); profileLoad = null;};
        document.head.append(profileLoad);
    }
    const keyOf = item => item.id || item.url || identity(item);
    let objectURL = '', worker, frame = 0, notice = '', failed = false;
    let starts = [], maxEnd = [], showing = [];
    const editing = () => !!track && permission && !revoked && !suspended && !busy;
    const active = () => !panel.hidden && !revoked && !suspended;
    const detached = () => !!track && !video.hasAttribute('src');
    const motion = window.ScriptNekoMotionEditor.create({
        el,t,read:() => ({track,selected,position,editable:editing(),busy:busy || revoked}),
        select,jump,changed,status,stamp,confirmAction
    });
    function status(key = '', error = false) {
        notice = key;
        failed = error;
        el('status').toggleAttribute('data-error', error);
        el('status').dataset.state=error?'error':key==='common.saved'||key==='movies.exportStarted'?'done':dirty?'dirty':'idle';
        el('status').textContent = key ? t(key) : dirty ? t('native.unsavedChanges') :
            initialized && !permission ? t('mcp.settings.readAccess') : '';
    }
    function controls() {
        for (const id of ['open','browse','refresh','folder']) el(id).disabled = busy || revoked;
        catalog.disabled = busy || !entries.length;
        el('style').disabled = el('edit').disabled = !editing();
        const timingError = el('timing-warning')?.hidden===false;
        el('save').disabled = !editing() || !dirty || timingError;
        el('import').disabled = !editing();
        el('export').disabled = busy || !track?.cues.length || timingError;
        el('add').disabled = !editing() || position >= track.duration_ms || track.cues.length >= 10000;
        el('remove').hidden = !permission || !track?.id;
        el('remove').disabled = busy;
        seek.disabled = busy || !track;
        splitState();
        motion.sync();
    }
    function splitState() {
        el('split').disabled = !selected || !editing() || track.cues.length >= 10000 ||
            position <= selected.start_ms || position >= selected.end_ms;
    }
    async function run(action) {
        if (busy || revoked) return;
        busy = true;
        controls();
        status('common.loading');
        try {
            await action();
            if (!revoked && notice === 'common.loading') status();
        } catch (error) {
            if (error.status === 401 || error.status === 403) revoke();
            else if (!revoked) status(error.ui || (error.status === 409 ? 'graphics.conflict' :
                [400,413,422].includes(error.status) ? 'movies.invalid' : 'common.error'), true);
        } finally {
            busy = false;
            if (!revoked) controls();
        }
    }
    function confirmAction(key) {
        video.pause();
        if (document.fullscreenElement === stage) document.exitFullscreen().catch(() => {});
        el('question').textContent = t(key);
        dialog.returnValue = 'cancel';
        return new Promise(resolve => {
            dialog.addEventListener('close', () => resolve(!revoked && dialog.returnValue === 'yes'), {once:true});
            dialog.showModal();
        });
    }
    function changed() {
        dirty = true;
        status();
        controls();
    }
    function invalidateRows() {
        starts = [];
        maxEnd = [];
        let end = 0;
        for (const cue of track?.cues || []) {
            starts.push(cue.start_ms);
            maxEnd.push(end = Math.max(end, cue.end_ms));
        }
        showing = [];
        motion.reset();
    }
    // Binary search skips completed intervals even when captions overlap.
    function at(ms) {
        let lo = 0, hi = starts.length;
        while (lo < hi) {
            const middle = (lo + hi) >> 1;
            if (maxEnd[middle] <= ms) lo = middle + 1;
            else hi = middle;
        }
        const result = [];
        for (let i=lo; i < starts.length && starts[i] <= ms; i++) {
            if (track.cues[i].end_ms > ms) result.push(i);
        }
        return result;
    }
    function paintTime(ms, force = false) {
        position = Math.max(0, Math.min(track?.duration_ms || 0, Math.round(ms)));
        const label = stamp(position);
        el('clock').value = label;
        seek.value = position;
        seek.setAttribute('aria-valuetext', label);
        el('head').style.left = (position / (track?.duration_ms || 1) * 100) + '%';
        const now = at(position);
        if (force || showing.length !== now.length || showing.some((n,i) => n !== now[i])) {
            for (const n of showing) list.children[n]?.removeAttribute('data-playing');
            for (const n of now) list.children[n]?.setAttribute('data-playing','');
            showing = now;
        }
        motion.render(now,force);
        el('add').disabled = !editing() || position >= track.duration_ms || track.cues.length >= 10000;
        splitState();
    }
    function jump(ms) {
        if (!track) return;
        paintTime(ms);
        if (!detached() && video.readyState) video.currentTime = position / 1000;
    }
    function tick() {
        cancelAnimationFrame(frame);
        if (!active() || !track || detached()) return;
        if (motion.stopAtEnd(video.currentTime * 1000)) return;
        paintTime(video.currentTime * 1000);
        if (!video.paused && !video.ended) frame = requestAnimationFrame(tick);
    }
    video.addEventListener('play', tick);
    video.addEventListener('pause', tick);
    video.addEventListener('seeked', tick);
    seek.addEventListener('input', () => jump(Number(seek.value)));
    function draw() {
        if (!active()) return;
        const canvas = el('blocks');
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const w = canvas.width = Math.round(canvas.clientWidth * ratio);
        const h = canvas.height = Math.round(canvas.clientHeight * ratio);
        if (!track || !w) return;
        const ctx = canvas.getContext('2d');
        const scale = w / track.duration_ms;
        ctx.fillStyle = getComputedStyle(panel).getPropertyValue('--primary').trim();
        function block(cue) {
            ctx.fillRect(Math.floor(cue.start_ms * scale),h/5,Math.max(1,(cue.end_ms-cue.start_ms)*scale-ratio),h*.6);
        }
        ctx.globalAlpha = .38;
        for (const cue of track.cues) block(cue);
        ctx.globalAlpha = 1;
        if (selected) block(selected);
    }
    function applyStyle() {
        if (!track) return;
        const s = track.style;
        const scale = motion.fit();
        preview.style.color = s.color;
        preview.style.fontSize = Math.max(14,s.fontSize * scale) + 'px';
        preview.style.fontWeight = s.bold ? 700 : 400;
        preview.style.webkitTextStroke = (s.outline * 2 * scale) + 'px ' + s.outlineColor;
        preview.dataset.pos = String(s.alignment);
        motion.render(showing);
    }
    new ResizeObserver(() => {applyStyle();draw();}).observe(stage);
    new MutationObserver(draw).observe(document.documentElement, {attributes:true,attributeFilter:['data-theme']});
    el('style').addEventListener('input', event => {
        if (!editing()) return;
        const input = event.target;
        if (input.value === '' || !input.validity.valid) return;
        track.style[input.name] = input.type === 'checkbox' ? input.checked :
            input.type === 'color' ? input.value : Number(input.value);
        changed();
        applyStyle();
    });
    el('style').addEventListener('change', event => {
        const input = event.target;
        if (!input.validity.valid || input.value === '') input.value = track.style[input.name];
    });
    el('full').onclick = () => {
        const action = document.fullscreenElement ? document.exitFullscreen() : stage.requestFullscreen();
        action.catch(() => status('common.error',true));
    };
    function rowContent(row,cue) {
        row.toggleAttribute('data-motion',!!cue.motion);
        row.toggleAttribute('data-draft', !cue.text.trim());
        row.lastChild.textContent = cue.text || cue.source_text || '…';
    }
    function refreshRows() {
        const rows = document.createDocumentFragment();
        for (const cue of track?.cues || []) {
            const row = document.createElement('button');
            row.className = 'mv-row';
            row.type = 'button';
            const time = document.createElement('time'), text = document.createElement('span');
            time.dir = 'ltr';
            text.dir = 'auto';
            time.textContent = stamp(cue.start_ms);
            row.append(time,text);
            rowContent(row,cue);
            row.onclick = () => {
                if (busy) return;
                video.pause();
                select(cue);
                jump(cue.start_ms);
            };
            rows.append(row);
        }
        list.replaceChildren(rows);
        el('count').textContent = list.childElementCount;
        el('empty').hidden = !!list.childElementCount;
        invalidateRows();
        paintTime(position,true);
    }
    function select(cue) {
        selected = cue || null;
        list.querySelector('[aria-current]')?.removeAttribute('aria-current');
        el('edit').hidden = !selected;
        el('text').value = cue?.text || '';
        el('original').hidden = !cue?.source_text;
        el('source').value = cue?.source_text || '';
        for (const side of ['start','end']) {
            if(el('timing-warning'))el('timing-warning').hidden = true;
            el(side).removeAttribute('aria-invalid');
            el(side).value = cue ? stamp(cue[side + '_ms']) : '';
        }
        if (cue) {
            const row = list.children[track.cues.indexOf(cue)];
            row.setAttribute('aria-current','true');
            if (row.offsetTop < list.offsetTop + list.scrollTop ||
                row.offsetTop + row.offsetHeight > list.offsetTop + list.scrollTop + list.clientHeight) {
                list.scrollTop = row.offsetTop - list.offsetTop - 8;
            }
        }
        draw();
        controls();
        motion.render(showing);
    }
    function reorder() {
        track.cues.sort((a,b) => a.start_ms-b.start_ms);
        refreshRows();
        select(selected);
    }
    el('text').addEventListener('input', () => {
        if (!editing() || !selected) return;
        selected.text = el('text').value;
        rowContent(list.children[track.cues.indexOf(selected)],selected);
        paintTime(position,true);
        changed();
    });
    function updateTiming(side,ms) {
        if (!editing() || !selected) return;
        const key = side + '_ms';
        const start = side === 'start' ? ms : selected.start_ms;
        const end = side === 'end' ? ms : selected.end_ms;
        if (!(start >= 0 && start < end && end <= track.duration_ms)) {
            el(side).setAttribute('aria-invalid','true');
            if(el('timing-warning'))el('timing-warning').hidden = false;
            status('movies.badTiming',true);
            controls();
            return;
        }
        selected[key] = ms;
        changed();
        reorder();
    }
    for (const side of ['start','end']) {
        el(side).onchange = () => updateTiming(side,timecode(el(side).value));
        el(side + '-now').onclick = () => {if(editing()) {el(side).value=stamp(position);updateTiming(side,position);}};
    }
    el('add').onclick = () => {
        if (!editing() || position >= track.duration_ms || track.cues.length >= 10000) return;
        video.pause();
        const next = starts.find(ms => ms > position);
        selected = {start_ms:position,end_ms:Math.min(position+2500,next || track.duration_ms),text:''};
        track.cues.push(selected);
        changed();
        reorder();
        el('text').focus({preventScroll:true});
    };
    el('delete').onclick = () => {
        if (!editing() || !selected) return;
        const index = track.cues.indexOf(selected);
        track.cues.splice(index,1);
        selected = track.cues[index] || track.cues[index-1];
        changed();
        reorder();
    };
    el('split').onclick = () => {
        if (el('split').disabled || !editing()) return;
        video.pause();
        const part = {...selected,start_ms:position};
        motion.split(selected,part,position);
        selected.end_ms = position;
        const where = el('text').selectionStart;
        if (where > 0 && where < selected.text.length && !/[\uDC00-\uDFFF]/.test(selected.text[where]) &&
                selected.text.slice(0,where).trim() && selected.text.slice(where).trim()) {
            part.text = selected.text.slice(where).trimStart();
            selected.text = selected.text.slice(0,where).trimEnd();
        }
        track.cues.push(part);
        selected = part;
        changed();
        reorder();
    };
    function unload() {
        cancelAnimationFrame(frame);
        video.pause();
        video.removeAttribute('src');
        video.load();
        if (objectURL) URL.revokeObjectURL(objectURL);
        objectURL = '';
        video.hidden = true;
        el('full').hidden = true;
        el('intro').hidden = false;
    }
    function present() {
        const missing = detached();
        stage.toggleAttribute('data-detached',missing);
        const label = el('browse').querySelector('span'), hint = el('intro').querySelector('p');
        label.dataset.i18n = missing ? 'movies.link' : 'movies.open';
        hint.dataset.i18n = missing ? 'movies.missing' : 'movies.local';
        label.textContent = t(label.dataset.i18n);
        hint.textContent = t(hint.dataset.i18n);
        el('name').textContent = track?.name || '';
        seek.max = track?.duration_ms || 1;
        el('duration').textContent = track ? '/ ' + stamp(track.duration_ms) : '';
        for (const input of el('style').elements) {
            const value = (track?.style || initialStyle)[input.name];
            if (input.type === 'checkbox') input.checked = value;
            else input.value = value;
        }
        applyStyle();
        refreshRows();
        select(selected);
        renderCatalog();
    }
    function renderCatalog() {
        const options = [new Option(t('movies.tracks'),'')];
        options[0].disabled = true;
        let current = '';
        const names = new Set(), duplicate = new Set();
        for (const item of entries) {
            if (names.has(item.name)) duplicate.add(item.name);
            names.add(item.name);
        }
        for (const item of entries) {
            const extra = duplicate.has(item.name) ? '  ·  ' + item.fingerprint.slice(0,8) : '';
            const label = item.name + extra + (item.id ? '  ·  ' + item.cue_count : '');
            const app = folderFiles.get(identity(item))?.app;
            options.push(new Option((app ? 'Steam ' + app + ' · ' : '') + label,keyOf(item)));
            if (same(track,item)) current = keyOf(item);
        }
        catalog.replaceChildren(...options);
        catalog.value = current;
    }
    async function inventory() {
        const data = await request();
        if (revoked) return;
        // Wait for the authorized inventory before touching this account's
        // local selection. Storage restrictions must not block saved tracks.
        const local = await window.ScriptNekoWizardVideos?.load(config.PROJECT_ID).catch(() => null);
        if (revoked) return;
        permission = data.can_edit;
        if (!permission && dirty) return revoke();
        const native = local?.enabled === false ? [] : data.videos;
        const remaining = new Map(native.map(item => [identity(item),item]));
        for (const [key,record] of folderFiles) {
            if (record.wizard) folderFiles.delete(key);
        }
        for (const {info,file} of local?.items || []) {
            // A selected folder may include a parent above the profile root.
            const source = native.find(item => item.size === info.size && item.fingerprint === info.fingerprint &&
                (item.name === info.name || info.name.endsWith('/' + item.name)));
            const key = identity(source || info);
            if (!folderFiles.has(key)) folderFiles.set(key,{info:source || info,file,wizard:true});
        }
        for (const [key,record] of folderFiles) {
            if (!remaining.has(key)) remaining.set(key,record.info);
        }
        const saved = data.tracks.map(item => {
            const key = identity(item);
            const url = remaining.get(key)?.url;
            remaining.delete(key);
            return {...item,url};
        });
        entries = [...saved,...remaining.values()];
        initialized = true;
        if (!suspended) {
            panel.inert = false;
            panel.style.visibility = '';
        }
        renderCatalog();
        if (recoverOnOpen) {
            recoverOnOpen = false;
            restoreDraft(saved);
        }
    }
    const snapshot = () => JSON.stringify({track,index:track.cues.indexOf(selected)});
    function forgetDraft() {
        recovered = false;
        try { sessionStorage.removeItem(draftKey); } catch { /* Storage is optional. */ }
    }
    // Only hand off subtitle data within this tab. The media and local file
    // handles never enter storage. Recheck edit access on both sides of reload.
    function restoreDraft(saved) {
        let draft;
        try {
            const raw = sessionStorage.getItem(draftKey);
            if (!raw) return;
            if (!permission || revoked) return forgetDraft();
            draft = JSON.parse(raw);
        } catch { return; }
        const value = draft?.track;
        if (!value || !Array.isArray(value.cues) || value.cues.length > 10000 || !value.style ||
            typeof value.name !== 'string' || typeof value.fingerprint !== 'string' ||
            !Number.isSafeInteger(value.duration_ms) || !Number.isSafeInteger(value.size) ||
            !Number.isSafeInteger(value.revision) || value.revision < 0 ||
            !value.cues.every(cue => typeof cue?.text === 'string' &&
                Number.isSafeInteger(cue.start_ms) && Number.isSafeInteger(cue.end_ms) &&
                (!cue.motion || window.ScriptNekoMotion.valid(cue.motion)))) return;
        const remote = saved.find(item => same(value,item));
        track = value;
        selected = value.cues[draft.index] || value.cues[0];
        position = selected?.start_ms || 0;
        dirty = true;
        present();
        recovered = true;
        // Never attach the remote revision to text the translator hasn't seen.
        if ((remote?.revision ?? 0) !== value.revision || remote?.id !== value.id)
            status('graphics.conflict',true);
    }
    const identity = item => JSON.stringify([item.name,item.size,item.fingerprint]);
    function fingerprint(file) {
        return new Promise((resolve,reject) => {
            const job = worker = new Worker(panel.dataset.hashWorker);
            const finish = result => {
                job.terminate();
                worker = null;
                if (result) resolve(result);
                else reject(new Error('File hash failed'));
            };
            job.onerror = () => finish();
            job.onmessage = ({data}) => {
                if (data.done) el('status').textContent = t('common.loading') + ' ' + Math.floor(data.done/file.size*100) + '%';
                else finish(data.sha256);
            };
            job.postMessage({id:1,file});
        });
    }
    // Probe separately so an unplayable file cannot replace an open draft.
    function duration(url) {
        return new Promise((resolve,reject) => {
            const probe = document.createElement('video');
            // Allow the server's 300 s Bink conversion and a previous queued preview.
            const timeout = setTimeout(() => finish(),url.startsWith(base + '/media/') ? 630000 : 30000);
            function finish(ms) {
                clearTimeout(timeout);
                probe.onloadedmetadata = probe.onerror = null;
                probe.removeAttribute('src');
                probe.load();
                if (ms > 0 && ms < 360000000) resolve(ms);
                else reject({ui:'movies.unsupported'});
            }
            probe.preload = 'metadata';
            probe.onloadedmetadata = () => finish(Math.round(probe.duration * 1000));
            probe.onerror = () => finish();
            probe.src = url;
        });
    }
    async function openItem(item, file, relink = false) {
        if (relink && (!track || file.size !== track.size || item.fingerprint !== track.fingerprint)) fail('movies.wrong');
        const attach = relink || (same(track,item) && !!file);
        if (!attach && dirty && !await confirmAction('movies.discard')) return;
        let next = attach ? track : null;
        if (!attach && item.id) {
            const data = await request('/' + item.id);
            if (revoked) return;
            permission = data.can_edit;
            next = data.track;
        }
        let blob = '';
        try {
            blob = file ? URL.createObjectURL(file) : '';
            let url = blob || item.url;
            let unsupported = false;
            if (url) {
                if (!blob && !url.startsWith(base + '/media/')) fail('movies.wrong');
                try {
                    const ms = await duration(url);
                    if (next && Math.abs(next.duration_ms - ms) > 250) fail('movies.wrong');
                    if (!next) next = {...fileKey(item),duration_ms:ms,revision:0,style:{...initialStyle},cues:[]};
                } catch (error) {
                    // A previously saved track remains editable if this
                    // browser can no longer decode its cached wizard clip.
                    if (!next || file && (relink || error.ui !== 'movies.unsupported' ||
                        !folderFiles.get(identity(item))?.wizard)) throw error;
                    url = null;
                    unsupported = true;
                }
            }
            if (revoked || !next) return;
            unload();
            if (!attach) {
                if (recovered) forgetDraft();
                track = next;
                dirty = false;
                selected = next.cues[0];
                position = url ? 0 : selected?.start_ms || 0;
            }
            if (url) {
                objectURL = blob;
                blob = '';
                video.hidden = false;
                el('intro').hidden = true;
                el('full').hidden = !document.fullscreenEnabled;
                video.src = url;
            }
            present();
            if (unsupported) status('movies.unsupported',true);
        } finally {
            if (blob) URL.revokeObjectURL(blob);
        }
    }
    video.addEventListener('loadedmetadata', () => {
        applyStyle();
        if (track && !detached()) video.currentTime = position/1000;
    });
    video.addEventListener('error', () => {
        if (!revoked && video.error && track && !detached()) {
            unload();
            present();
            status('movies.unsupported',true);
        }
    });
    catalog.onchange = () => {
        const item = entries.find(entry => keyOf(entry) === catalog.value);
        if (item) run(() => openItem(item,folderFiles.get(identity(item))?.file)).finally(renderCatalog);
    };
    el('refresh').onclick = () => run(async () => {
        await inventory();
        if (revoked || !track) return;
        const entry = entries.find(item => item.id && same(item,track));
        if (!entry) {
            if (track.id) fail('graphics.conflict');
            return;
        }
        if (entry.revision === track.revision || (dirty && !await confirmAction('movies.discard'))) return;
        const data = await request('/' + entry.id);
        if (revoked) return;
        if (recovered) forgetDraft();
        track = data.track;
        dirty = false;
        selected = track.cues[0];
        present();
    });
    // Only sizes and hashes from qualified editions are eligible. No directory
    // paths or file bytes are sent to the server. Keep handles in memory only.
    el('folder').hidden = true;
    el('folder').onclick = () => el('directory').click();
    el('directory').onchange = () => {
        const files = Array.from(el('directory').files);
        el('directory').value = '';
        if (!files.length) return;
        run(async () => {
            const found = new Map();
            const sizes = new Set(profiles.map(row => row.size));
            for (const file of files) {
                if (revoked) return;
                if (!sizes.has(file.size)) continue;
                const name = file.webkitRelativePath.split('/').slice(1).join('/');
                const path = '/' + name.toLowerCase();
                const matches = profiles.filter(row => row.size === file.size &&
                    (path.endsWith('/' + row.name.toLowerCase()) || ('/' + row.name.toLowerCase()).endsWith(path)));
                if (!matches.length) continue;
                const digest = await fingerprint(file);
                const row = matches.find(item => item.fingerprint === digest);
                if (!row) continue;
                const info = fileKey(row);
                found.set(identity(info),{info,app:row.app,file:file.slice(0,file.size,row.type)});
            }
            if (!found.size) fail('tpl.noMatchingFiles');
            if (revoked) return;
            for (const [key,record] of found) folderFiles.set(key,record);
            await inventory();
            if (revoked) return;
            const item = entries.find(entry => found.has(identity(entry)));
            if (!track && item) await openItem(item,found.get(identity(item)).file);
            status();
            el('status').textContent = t('moduleAccess.module.movies') + ' · ' + found.size;
        });
    };
    function choose(attach) {
        reconnect = attach;
        el('media').click();
    }
    el('open').onclick = () => choose(false);
    el('browse').onclick = () => choose(detached());
    el('media').onchange = () => {
        const file = el('media').files[0];
        el('media').value = '';
        const attach = reconnect;
        reconnect = false;
        if (!file) return;
        run(async () => {
            if (!initialized) await inventory();
            if (revoked) return;
            if (!file.size || file.name.length > 512 || /[\\:\x00-\x1f]/.test(file.name)) fail('movies.unsupported');
            const info = {name:file.name,size:file.size,fingerprint:await fingerprint(file)};
            if (revoked) return;
            await openItem(entries.find(entry => same(entry,info)) || info,file,attach);
        });
    };
    function payload() {
        return {...fileKey(track),duration_ms:track.duration_ms,expected_revision:track.revision,
            cues:track.cues,style:track.style};
    }
    function acceptable(data) {
        if (data.cues.some(cue => cue.end_ms > data.duration_ms || (!cue.text.trim() && !cue.source_text?.trim()))
            || new Blob([JSON.stringify(data)]).size > 4*1024*1024) fail('movies.invalid');
    }
    el('save').onclick = () => run(async () => {
        const json = payload();
        acceptable(json);
        const data = await request('',{method:'PUT',json});
        if (revoked) return;
        const index = track.cues.indexOf(selected);
        if (recovered || suspended) forgetDraft();
        track = data.track;
        selected = track.cues[index];
        dirty = false;
        const {cues,style,...summary} = track;
        const url = entries.find(item => same(item,track))?.url;
        entries = [{...summary,url}, ...entries.filter(item => !same(item,track))];
        present();
        status('common.saved');
    });
    el('remove').onclick = () => run(async () => {
        if (!await confirmAction('movies.remove')) return;
        await request('/' + track.id,{method:'DELETE',json:{expected_revision:track.revision}});
        if (revoked) return;
        if (recovered || suspended) forgetDraft();
        unload();
        entries = entries.flatMap(item => item.id !== track.id ? [item] :
            item.url || folderFiles.has(identity(item)) ? [{...fileKey(item),url:item.url}] : []);
        dirty = false;
        track = selected = null;
        position = 0;
        present();
    });
    el('import').onclick = () => el('file').click();
    el('file').onchange = () => {
        const file = el('file').files[0];
        el('file').value = '';
        if (!file || !editing()) return;
        run(async () => {
            // A single animated cue may expand into many standard ASS events.
            const format = file.name.split('.').pop().toLowerCase();
            if (!['srt','vtt','ass'].includes(format) ||
                file.size > window.ScriptNekoSubtitles.maxBytes(format)) fail('movies.invalid');
            let cues;
            try {
                const text = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
                cues = window.ScriptNekoSubtitles.parse(text,format)
                    .map(({text,...row}) => ({...row,source_text:text,text:''}));
            } catch (error) {
                if (revoked) return;
                status('movies.invalid',true);
                if (error.line) el('status').textContent += ' · #' + error.line;
                return;
            }
            if (revoked) return;
            if (!cues.length) fail('movies.invalid');
            acceptable({...payload(),cues});
            if (track.cues.length && !await confirmAction('movies.replace')) return;
            video.pause();
            track.cues = cues;
            selected = cues[0];
            changed();
            refreshRows();
            select(selected);
            jump(selected.start_ms);
        });
    };
    el('export').onclick = () => {
        if (!track?.cues.length || busy || revoked) return;
        const format = el('format').value.toLowerCase();
        if (track.cues.some(cue => !cue.text.trim())) return status('movies.incomplete',true);
        try {
            const subtitles = window.ScriptNekoSubtitles.serialize(track.cues,format,track.style);
            const url = URL.createObjectURL(new Blob([subtitles],{type:'text/plain;charset=utf-8'}));
            const anchor = document.createElement('a');
            anchor.href = url;
            anchor.download = track.name.split('/').pop().replace(/\.[^.]*$/,'') + '.' + format;
            anchor.click();
            setTimeout(() => URL.revokeObjectURL(url),30000);
            status('movies.exportStarted');
            el('status').textContent += ' · ' + format.toUpperCase() + (dirty?' · '+t('native.unsavedChanges'):'');
        } catch (error) {
            status('movies.invalid',true);
            if (error.bytes > error.limit) {
                el('status').textContent += ' · ' + format.toUpperCase() + ' ≥ ' +
                    error.bytes.toLocaleString() + ' B > ' + error.limit / 1048576 + ' MiB';
            }
        }
    };
    function revoke() {
        revoked = true;
        forgetDraft();
        document.getElementById('movies-rescue')?.remove();
        dirty = permission = false;
        worker?.terminate();
        if (dialog.open) dialog.close('cancel');
        unload();
        track = selected = null;
        entries = [];
        folderFiles.clear();
        position = 0;
        present();
        controls();
        status('common.error',true);
        document.querySelector('#v3-sidebar [data-v3-tab="movies"]')?.setAttribute('hidden','');
    }
    function sync() {
        if (!active()) return video.pause();
        loadProfiles();
        if (!initialized) run(inventory);
        else {draw();applyStyle();}
    }
    function offerRecovery(notice,reload) {
        // A valid track may exceed the remaining storage quota. Provide a
        // readable backup even for incomplete tracks that cannot be exported.
        const rescue = document.createElement('button');
        rescue.id = 'movies-rescue';
        rescue.type = 'button';
        rescue.className = 'btn';
        rescue.textContent = t('gameAssets.download') + ' · ' + t('native.unsavedChanges') + ' (.json)';
        rescue.onclick = async () => {
            rescue.disabled = true;
            try {
                if (!(await request()).can_edit || revoked) return revoke();
                if (!track || !dirty) return;
                const link = document.createElement('a');
                link.download = 'ScriptNeko-subtitles.json';
                link.href = URL.createObjectURL(new Blob([snapshot()],{type:'application/json'}));
                notice.append(link);
                link.click();
                link.remove();
                setTimeout(() => URL.revokeObjectURL(link.href),30000);
                reload.textContent = t('moduleAccess.refresh');
                reload.removeEventListener('click',retrySave,true);
            } catch (error) {
                if ([401,403,404].includes(error.status)) revoke();
                else notice.querySelector('p').textContent = t('common.networkError');
            } finally { rescue.disabled = false; }
        };
        notice.append(rescue);
    }
    function retrySave(event) {
        event.stopImmediatePropagation();
        void prepareReload();
    }
    async function prepareReload() {
        if (!dirty || !track) return revoke();
        suspended = true;
        const notice = document.getElementById('module-access-reload-notice');
        const reload = notice?.querySelector('button');
        document.getElementById('movies-rescue')?.remove();
        if (reload) reload.disabled = true;
        video.pause();
        if (dialog.open) dialog.close('cancel');
        panel.inert = true;
        panel.style.visibility = 'hidden';
        let authorized = false;
        try {
            const access = await request();
            if (!access.can_edit || revoked) return revoke();
            if (!dirty || !track) return;
            authorized = true;
            sessionStorage.setItem(draftKey,snapshot());
            dirty = false; // The refresh button may now navigate without dropping the draft.
            if (reload) reload.textContent = t('moduleAccess.refresh');
            if (notice) notice.querySelector('p').textContent = t('moduleAccess.changed');
        } catch (error) {
            if ([401,403,404].includes(error.status)) return revoke();
            // A network or quota error is not proof of revocation. Keep the
            // unsaved-changes guard and give the user a way to retry.
            if (notice && reload) {
                notice.querySelector('p').textContent = t(authorized ? 'review.storageUnavailable' : 'common.networkError');
                reload.textContent = t('common.retry');
                if (authorized) offerRecovery(notice,reload);
                reload.addEventListener('click',retrySave,{once:true,capture:true});
            }
        } finally {
            if (reload) reload.disabled = false;
        }
    }
    document.addEventListener('module-access:stale',event => {
        if (event.detail?.project_id === config.PROJECT_ID && !suspended) void prepareReload();
    });
    document.addEventListener('i18n:changed', () => {renderCatalog();status(notice,failed);});
    document.addEventListener('v3:tab-changed',sync);
    window.addEventListener('beforeunload',event => {
        if (!dirty) return;
        if (recovered && !suspended && permission && track) {
            try { sessionStorage.setItem(draftKey,snapshot()); } catch { /* Preserve the previous copy. */ }
        }
        event.preventDefault();
        event.returnValue = true;
    });
    window.addEventListener('pagehide',event => {
        video.pause();
        // An unopened tab owns no video state. Leave its visibility and
        // accessibility untouched when the dialogue editor is suspended.
        if (event.persisted && (initialized || track || busy)) {
            initialized = false;
            panel.inert = true;
            panel.style.visibility = 'hidden';
        }
        if (!event.persisted) {worker?.terminate();unload();}
    });
    window.addEventListener('pageshow', event => {if (event.persisted) sync();});
    sync();
})();
