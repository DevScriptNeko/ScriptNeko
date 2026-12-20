/* Entry comments and history share the selected-entry lifetime. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-comments.d.ts').CommentPorts} ports */
    const create = function({readComments,readHistory,writeComment,operationId,selected,beginRead,document,getUsers,readState,t,esc,fmtDate,linkDialogueRefs,navigateReference,createLifetime,toast,onChanged=()=>{}}) {
        // ---- Comments ----
        /** @type {Set<number>} */ const writes = new Set();
        /** @type {Map<number,{text:string;operation_id:string}>} */ const drafts = new Map();

        const input = /** @type {HTMLTextAreaElement} */(document.getElementById('comment-input'));
        const list = /** @type {HTMLElement} */(document.getElementById('comments-list'));
        const count = /** @type {HTMLElement} */(document.getElementById('comments-count'));
        const resources = createLifetime();
        const window=/** @type {Window & typeof globalThis} */(document.defaultView);
        const references=window.ScriptNekoTextReferences.createEditor({document,window,users:()=>getUsers().filter(user=>user.is_active!==false)});
        let referencesMounted = false;
        function mountReferences() {
            if (referencesMounted) return;
            referencesMounted = true; resources.own(() => { referencesMounted = false; });
            const unbind=references.bind(list);resources.own(unbind);
            const tools=document.createElement('div');tools.className='sn-post-tools';input.after(tools);
            const composer=references.mountComposer({container:tools,input});resources.own(()=>{composer.dispose();tools.remove();});
            resources.listen(list, 'click', event => {
                const reference = /** @type {HTMLElement|null} */(/** @type {Element} */(event.target).closest('[data-dialogue-ref]'));
                if (reference && list.contains(reference)) navigateReference(reference.dataset.dialogueRef || '');
            });
        }
        mountReferences();
        const nav = document.querySelector('.comments-pagination') || document.createElement('nav');
        nav.className = 'tasks-pagination comments-pagination'; nav.replaceChildren(); list.before(nav);
        /** @type {Map<number,string>} */ const textDrafts = new Map();
        /** @type {import('../docs/editor-comments.d.ts').CommentView|null} */ let view = null;
        /** @type {Set<()=>void>} */ const pageBindings=new Set();
        function clearPages(){for(const release of pageBindings)release();pageBindings.clear();}
        function currentView() {
            const entry=selected();
            if (!resources.current() || !entry) return null;
            if (!view?.lifetime.isCurrent()) {
                if (view) textDrafts.set(view.entry.id, input.value);
                clearPages();
                const task=beginRead('comments-view'),current=resources.ticket();
                view = {entry,lifetime:{isCurrent:()=>current()&&task.isCurrent()},selection:{offset:'last'},snapshot:null,readPending:false};
                input.value = textDrafts.get(view.entry.id) || '';
                list.replaceChildren(); nav.replaceChildren(); count.textContent = ''; count.style.display = 'none'; count.classList.remove('badge-unread');
            }
            return view;
        }
        /** @param {import('../docs/editor-comments.d.ts').CommentView} owner */
        function storedSeen(owner) {
            try {return readState.read(owner.entry);}catch{return 0;}
        }
        /** @param {import('../docs/editor-comments.d.ts').CommentView} owner */
        function updateBadge(owner) {
            const data = owner.snapshot;
            if (!data) return;
            const seen = storedSeen(owner);
            count.textContent = data.total ? String(data.total) : ''; count.style.display = data.total ? '' : 'none';
            count.classList.toggle('badge-unread', data.latest_id > (seen ?? 0));
        }
        async function markCommentsSeen() {
            const owner = currentView();
            if (!owner) return;
            if (!owner.snapshot) { owner.readPending = true; return; }
            // A click acknowledges only an observed snapshot, never the local clock or a future reply.
            const latest=owner.snapshot.latest_id;owner.readPending=false;
            try {
                await readState.mark(owner.entry,latest);
                if(owner.lifetime.isCurrent())updateBadge(owner);
            }catch{if(owner.lifetime.isCurrent())toast(t('comments.readFailed'),'err');}
        }
        /** @param {number} id @param {import('../docs/editor-comments.d.ts').CommentSelection} [selection] @param {{scroll?:boolean}} [options] */
        async function loadComments(id, selection, {scroll = false} = {}) {
            if (selected()?.id !== id) return false;
            const owner = currentView();
            if (!owner) return false;
            if (selection) owner.selection = selection;
            selection = owner.selection;
            const task = beginRead('comments'),current=resources.ticket();
            const focused = nav.contains(document.activeElement) ? /** @type {HTMLElement} */(document.activeElement).dataset.commentPage : null;
            list.setAttribute('aria-busy', 'true');
            const status = nav.querySelector('[role="status"]');
            if (status) status.textContent = t('diagnostics.loading');
            nav.querySelectorAll('button').forEach(button => button.disabled = true);
            const query = new URLSearchParams({limit:'20',...Object.fromEntries(Object.entries(selection).map(([key,value])=>[key,String(value)]))});
            const r = await readComments(id,query.toString(),task.signal);
            if (!current()||!task.isCurrent() || !owner.lifetime.isCurrent()) return false;
            list.setAttribute('aria-busy', 'false');
            const restoreFocus = focused && (document.activeElement === document.body || nav.contains(document.activeElement));
            clearPages();nav.replaceChildren(); nav.setAttribute('aria-label', t('comments.pages'));
            /** @param {string} key @param {string} label @param {import('../docs/editor-comments.d.ts').CommentSelection} next @param {boolean} [disabled] */
            const button = (key, label, next, disabled = false) => {
                const el = document.createElement('button'); el.type = 'button'; el.className = 'tasks-page-btn';
                el.dataset.commentPage = key; el.textContent = label; el.disabled = disabled;
                el.title = t(['first','previous','next','last'].includes(key) ? 'tasks.'+key : 'comments.'+key);
                el.setAttribute('aria-label', el.title);
                pageBindings.add(resources.listen(el,'click',()=>{if(owner.lifetime.isCurrent())void loadComments(id,next,{scroll:true});}));nav.append(el);return el;
            };
            if (!r.success) {
                owner.snapshot = null; count.textContent = ''; count.style.display = 'none'; count.classList.remove('badge-unread');
                list.textContent = r.error || t('comments.failed');
                const retry = button('retry', '↻', selection); if (restoreFocus) retry.focus({preventScroll:true});
                return false;
            }
            owner.snapshot = r;
            owner.selection = selection.offset === 'last' ? {offset:'last'} : {offset:r.offset};
            updateBadge(owner); if (owner.readPending) markCommentsSeen();
            const results = document.createElement('span'); results.className = 'tasks-result-count'; results.setAttribute('role', 'status');
            results.textContent = t('comments.results').replace('{start}',String(r.total ? r.offset+1 : 0)).replace('{end}',String(r.offset+r.comments.length)).replace('{total}',String(r.total));
            nav.append(results);
            const last = Math.max(0, Math.floor((r.total-1)/r.limit)*r.limit);
            if (r.total > r.limit) {
                button('first', '«', {offset:0}, r.offset === 0);
                button('previous', '‹', {offset:Math.max(0,r.offset-r.limit)}, r.offset === 0);
                button('next', '›', {offset:Math.min(last,r.offset+r.limit)}, r.offset >= last);
                button('last', '»', {offset:'last'}, r.offset >= last && owner.selection.offset === 'last');
            }
            button('refresh','↻',owner.selection);
            if (!r.comments.length) list.innerHTML = `<p class="comments-empty">${esc(t('editor.noComments'))}</p>`;
            else list.innerHTML = r.comments.map(c => `
                <div class="comment-card" data-comment-id="${c.id}" tabindex="-1">
                    <div><span class="comment-author">${esc(c.username || '?')}</span>
                    <span class="comment-time"> · ${fmtDate(c.created_at)}</span></div>
                    <div class="comment-body" tabindex="0">${linkDialogueRefs(c.comment_text)}</div>
                </div>
            `).join('');
            for(const body of list.querySelectorAll('.comment-body'))if(body instanceof window.HTMLElement)void references.enhance(body,{current:()=>current()&&task.isCurrent()&&owner.lifetime.isCurrent()});
            if (restoreFocus) /** @type {HTMLElement} */(nav.querySelector(`[data-comment-page="${focused}"]:not(:disabled)`) || nav.querySelector('[data-comment-page="refresh"]')).focus({preventScroll:true});
            if (scroll) {
                const target = selection.around ? list.querySelector(`[data-comment-id="${selection.around}"]`) : nav;
                (target || nav).scrollIntoView({block:'nearest'});
                if (selection.around && target) /** @type {HTMLElement} */(target).focus({preventScroll:true});
            }
            return true;
        }

        async function postComment() {
            const owner = currentView();
            if (!owner) return;
            const d = owner.entry, text = input.value.trim();
            if (!text || writes.has(d.id)) return;
            let draft = drafts.get(d.id);
            if (!draft || draft.text !== text) {
                draft = {text, operation_id:operationId()}; drafts.set(d.id, draft);
            }
            writes.add(d.id);
            let r;
            try { r = await writeComment(d.id,draft); }
            finally { writes.delete(d.id); }
            if (r.success) {
                if (drafts.get(d.id) === draft) drafts.delete(d.id);
                if(textDrafts.get(d.id)?.trim()===text)textDrafts.delete(d.id);
                if (resources.current()) onChanged();
                if (!owner.lifetime.isCurrent()) return;
                if (input.value.trim() === text) input.value = '';
                textDrafts.set(d.id, input.value);
                const loaded = await loadComments(d.id, {around:r.comment_id}, {scroll:true});
                if (!owner.lifetime.isCurrent()) return;
                if (loaded) markCommentsSeen();
                toast(t('editor.commentAdded'), 'ok');
            } else if (owner.lifetime.isCurrent()) toast(r.error || t('editor.commentFailed'), 'err');
        }

        // ---- History ----

        /** @param {number} id */
        async function loadHistory(id) {
            if (!resources.current() || selected()?.id !== id) return;
            const task = beginRead('history'),current=resources.ticket();
            const r = await readHistory(id,task.signal);
            if (!current()||!task.isCurrent()) return;
            const el = /** @type {HTMLElement} */(document.getElementById('history-list'));
            const count = /** @type {HTMLElement} */(document.getElementById('history-count'));
            if (!r.success) {
                count.textContent = ''; count.style.display = 'none';
                el.textContent = r.error || t('editor.historyUnavailable');
                return;
            }
            if (!r.success || !r.history.length) {
                count.textContent = '';
                count.style.display = 'none';
                el.innerHTML = `<p style="color:var(--muted);font-size:12px">${esc(t('editor.noEditHistory'))}</p>`;
                return;
            }
            count.textContent = String(r.history.length);
            count.style.display = '';
            el.innerHTML = r.history.map(h => {
                const who = h.username || (h.ip_address ? t('editor.guest') : '?');
                const ipSuffix = h.ip_address ? ` <span class="hist-ip">(${esc(h.ip_address)})</span>` : '';
                return `
                <div class="hist-item">
                    <span class="hist-who"${!h.username&&h.ip_address?' data-i18n="editor.guest"':''}>${esc(who)}</span>${ipSuffix}
                    <span class="hist-when"> · ${fmtDate(h.edited_at)}</span>
                    <div class="hist-body">${esc(h.new_text || '')}</div>
                </div>
            `;
            }).join('');
        }


        return Object.freeze({
            loadComments, markCommentsSeen, postComment, loadHistory,
            suspend() { if(view)textDrafts.set(view.entry.id,input.value);clearPages();references.close();resources.suspend(); },
            resume() { resources.resume(); mountReferences(); },
            dispose() { clearPages();references.dispose();resources.dispose(); }
        });
    };
    Object.assign(root,{ScriptNekoComments:create});
})(globalThis);
