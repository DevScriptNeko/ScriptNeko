/* Project activity owns its feed; the coordinator alone accepts a navigation. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-activity.d.ts').ActivityPorts} ports
     * @returns {import('../docs/editor-activity.d.ts').ActivityController} */
    function create(ports) {
        const {document,t,esc,fmtDate} = ports, lifetime = ports.createLifetime();
        let offset = 0, total = 0, generation = 0, request = 0, open = false, loading = false, navigation = false, mounted = false;
        const seen = new Set();
        /** @type {Array<() => void>} */ const rowListeners = [];
        /** @type {Array<() => void>} */ const messageListeners = [];
        /** @param {Array<() => void>} releases */ const release = releases => {for (const cleanup of releases.splice(0)) cleanup();};
        /** @param {string} id */
        function element(id) {const node = document.getElementById(id); if (!node) throw new Error('Missing activity control: '+id); return node;}
        /** @param {string} [text] @param {() => Promise<void>} [retry] */
        function message(text, retry) {
            if (!lifetime.current()) return;
            release(messageListeners); const list = element('history-edits-list'); list.querySelector('.history-message')?.remove();
            if (!text) return;
            const row = document.createElement('div'); row.className = 'ed-empty history-message'; row.setAttribute('role','status');
            const paragraph = document.createElement('p'); paragraph.textContent = text; row.append(paragraph);
            if (retry) {
                const button = document.createElement('button'); button.className = 'btn-editor'; button.textContent = t('editor.groupRetry');
                const current = lifetime.ticket(); messageListeners.push(lifetime.listen(button,'click',() => {if (current() && open) void retry();})); row.append(button);
            }
            list.append(row);
        }
        async function openPanel() {
            if (!lifetime.current() || !ports.isAdmin) return;
            ports.prepare(); open = true; ++generation; navigation = false;
            element('dialogue-view').style.display = 'none'; element('placeholder-area').style.display = 'none'; element('search-panel').style.display = 'none';
            element('history-panel').style.display = 'block'; element('history-panel').scrollTop = 0;
            await refresh();
        }
        /** @param {boolean} [keepCurrentView] */
        function close(keepCurrentView) {
            open = false; ++generation; ++request; loading = false; navigation = false; release(rowListeners); release(messageListeners);
            if (!lifetime.current()) return;
            const panel = document.getElementById('history-panel'); if (!panel) return;
            panel.style.display = 'none'; element('history-loading-indicator').style.display = 'none';
            if (!keepCurrentView) ports.restoreView();
        }
        async function refresh() {
            offset = 0; total = 0; seen.clear(); release(rowListeners);
            element('history-edits-list').replaceChildren(); element('history-panel-title').textContent = t('editor.recentActivity'); await readPage(true);
        }
        /** @param {boolean} first */
        async function readPage(first) {
            if (!lifetime.current() || !open) return;
            const current = lifetime.ticket(), owner = generation, sequence = ++request, pageOffset = first ? 0 : offset;
            loading = true; message(); element('history-loading-indicator').style.display = 'block';
            const response = await ports.request(`/activity?limit=30&offset=${pageOffset}`);
            if (!current() || !open || owner !== generation || sequence !== request) return;
            loading = false; element('history-loading-indicator').style.display = 'none';
            if (!response.success || !Array.isArray(response.edits) || !Number.isSafeInteger(response.total) || /** @type {number} */ (response.total) < 0) {
                message(response.error || t('editor.activityUnavailable'),() => readPage(first)); return;
            }
            total = response.total || 0; offset = pageOffset + response.edits.length;
            if (!response.edits.length) offset = total;
            element('history-panel-title').textContent = `${t('editor.recentActivity')} (${total})`;
            append(response.edits); if (!seen.size) message(t('editor.noEditsYet'));
        }
        /** @param {import('../docs/editor-activity.d.ts').ActivityRow[]} edits */
        function append(edits) {
            const list = element('history-edits-list'), current = lifetime.ticket(), owner = generation;
            for (const edit of edits) {
                const key = `${edit.kind}:${edit.id}`; if (seen.has(key)) continue; seen.add(key);
                const card = document.createElement('div'); card.className = 'edit-card';
                const who = edit.username || (edit.ip_address ? t('editor.guest') : '?'), ip = edit.kind !== 'comment' && edit.ip_address ? ` (${edit.ip_address})` : '';
                card.innerHTML = `<div class="edit-card-meta"><span>${edit.kind === 'comment' ? '💬' : '📅'} <strong>${esc(fmtDate(edit.event_at || edit.edited_at))}</strong></span><span>👤 <strong${!edit.username&&edit.ip_address?' data-i18n="editor.guest"':''}>${esc(who)}</strong>${esc(ip)}</span></div>`;
                const button = document.createElement('button'); button.className = 'edit-card-file'; button.textContent = `${edit.file_key} · ${edit.unit_id}`;
                rowListeners.push(lifetime.listen(button,'click',() => {if (current() && owner === generation) void navigate({file_key:edit.file_key,entry_id:edit.entry_id});}));
                card.firstElementChild?.append(button);
                /** @param {string} className @param {string} value @param {string} prefix */
                const text = (className,value,prefix) => {const node = document.createElement('div'); node.className = className; node.textContent = prefix+value; card.append(node);};
                if (edit.kind === 'comment') text('bulk-match-new',(edit.comment_text || '').slice(0,300),'');
                else {text('bulk-match-old',(edit.old_text || '').slice(0,200),'− '); text('bulk-match-new',(edit.new_text || '').slice(0,200),'+ ');}
                list.append(card);
            }
        }
        function hasMore() {return !loading && offset < total;}
        async function loadMore() {if (hasMore()) await readPage(false);}
        /** @param {Readonly<{file_key:string,entry_id:number}>} target */
        async function navigate(target) {
            if (!lifetime.current() || !open || navigation) return;
            const ticket = lifetime.ticket(), owner = generation, token = ports.navigationToken();
            const current = () => ticket() && open && owner === generation && token === ports.navigationToken();
            navigation = true;
            const response = await ports.navigate(target,current);
            if (!current()) return;
            navigation = false;
            if (!response.success) message(response.error || t('editor.dialogueUnavailable'),() => navigate(target));
        }
        function start() {
            if (mounted || !lifetime.current()) return;
            mounted = true; lifetime.own(() => {mounted = false;});
            const panel = document.getElementById('history-panel'), current = lifetime.ticket();
            lifetime.listen(document,'i18n:changed',()=>{if(open)element('history-panel-title').textContent=`${t('editor.recentActivity')} (${total})`;});
            if (panel) lifetime.listen(panel,'scroll',() => {if (current() && panel.scrollTop+panel.clientHeight >= panel.scrollHeight-150) void loadMore();});
        }
        function suspend() {++generation; ++request; loading = false; navigation = false; lifetime.suspend();}
        function resume() {if (lifetime.current()) return; lifetime.resume(); start(); if (open) void refresh();}
        function dispose() {++generation; ++request; open = false; loading = false; navigation = false; lifetime.dispose(); release(rowListeners); release(messageListeners); seen.clear();}
        return Object.freeze({start,open:openPanel,close,loadMore,hasMore,suspend,resume,dispose});
    }
    Object.assign(root,{ScriptNekoEditorActivity:Object.freeze({create})});
})(globalThis);
