/* Account notifications: cursor pages, one read queue and bounded read intentions. */
(function(root) {
    'use strict';
    /** @typedef {import('../docs/editor-notifications.d.ts').Notification} Notification */
    /** @typedef {import('../docs/editor-notifications.d.ts').Feed} Feed */
    /** @typedef {import('../docs/editor-notifications.d.ts').Failure} Failure */
    /** @typedef {import('../docs/editor-notifications.d.ts').Position} Position */
    /** @param {import('../docs/editor-notifications.d.ts').Ports} ports */
    root.ScriptNekoNotifications = function({document, api, t, fmtDate, toast, navigate, navigationToken, createLifetime}) {
        const lifetime = createLifetime();
        const panel = document.getElementById('notif-dropdown');
        const list = document.getElementById('notif-list');
        const badge = document.getElementById('notif-badge');
        let open = false, generation = 0, request = 0, pending = false;
        /** @type {string | null} */ let snapshot = null;
        /** @type {{snapshot: string} | null} */ let allIntent = null;
        /** @type {string | null} */ let nextCursor = null;
        /** @type {Notification[]} */ let acceptedNotifications = [];
        let reading = false, queued = false;
        /** @type {number | null} */ let olderIntent = null;
        /** @type {(() => void) | null} */ let schedule = null;
        let readPromise = Promise.resolve();
        /** @type {string | null} */ let pageError = null;
        /** @template {keyof HTMLElementTagNameMap} K
         * @param {K} tag @param {string} className @param {string} [text] */
        function node(tag, className, text) {
            const el = document.createElement(tag); el.className = className;
            if (text !== undefined) el.textContent = text;
            return el;
        }
        function busy() {
            panel?.setAttribute('aria-busy', String(pending || reading));
            panel?.querySelectorAll('.notif-item, .notif-mark-all, .notif-more').forEach(el => {
                if (!(el instanceof HTMLElement)) return;
                const disabled = pending || (el.classList.contains('notif-more') && reading) ||
                    (el.classList.contains('notif-mark-all') && !snapshot && !allIntent);
                el.setAttribute('aria-disabled', String(disabled));
                if (el instanceof HTMLButtonElement) el.disabled = disabled;
                if (el.classList.contains('notif-mark-all')) {
                    el.hidden = !acceptedNotifications.length && !allIntent;
                    el.dataset.i18n = allIntent && !pending ? 'editor.retryMarkAllRead' : 'editor.markAllRead';
                    el.textContent = t(el.dataset.i18n);
                }
            });
        }
        /** @param {number} unread */
        function updateBadge(unread) {
            if (!badge) return;
            badge.textContent = unread > 99 ? '99+' : String(unread);
            badge.style.display = unread > 0 ? 'flex' : 'none';
        }
        /** @returns {HTMLElement[]} */
        function renderedRows() {
            return [...list?.querySelectorAll('.notif-item') || []].filter(row => row instanceof HTMLElement);
        }
        function position() {
            if (!list) return {focused: null, id: undefined, offset: 0, top: 0};
            const focused = document.activeElement instanceof HTMLElement && list?.contains(document.activeElement) ? document.activeElement.dataset.notificationId : null;
            const anchor = renderedRows().find(row => row.offsetTop >= list.scrollTop);
            return {focused, id: anchor?.dataset.notificationId, offset: anchor ? anchor.offsetTop - list.scrollTop : 0,
                top: list?.scrollTop || 0};
        }
        /** @param {Notification[]} notifications @param {Position} [saved] */
        function renderNotifList(notifications, saved = position()) {
            if (!lifetime.current() || !list) return;
            acceptedNotifications = notifications || [];
            list.replaceChildren();
            if (!acceptedNotifications.length) list.append(node('p','notif-empty',t('editor.noNotifications')));
            for (const notification of acceptedNotifications) {
                const row = node('div','notif-item' + (notification.is_read ? '' : ' unread'));
                row.setAttribute('role','button'); row.tabIndex = 0;
                row.dataset.notificationId = String(notification.id);
                const heading = node('div','');
                heading.append(node('span','notif-from','@' + (notification.from_username || '?')),
                    node('span','notif-time',' · ' + fmtDate(notification.created_at)));
                row.append(heading, node('div','notif-msg',(notification.message || '').slice(0,160)),
                    node('div','notif-project',(notification.project_label || '') + (notification.file_key ? ' / ' + notification.file_key : '')));
                row.onclick = event => { event.stopPropagation(); void openNotif(notification); };
                row.onkeydown = event => {
                    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); event.stopPropagation(); row.click(); }
                };
                list.append(row);
                if (saved.focused === String(notification.id)) row.focus({preventScroll:true});
            }
            const footer = node('div', 'notif-page-status');
            footer.setAttribute('role', 'status');
            if (pageError) footer.append(node('span', '', pageError));
            if (nextCursor) {
                const more = node('button', 'btn-editor notif-more', t(pageError ? 'editor.groupRetry' : 'editor.notificationsLoadOlder'));
                more.type = 'button';
                more.onclick = event => { event.stopPropagation(); void loadOlder(); };
                footer.append(more);
            } else if (acceptedNotifications.length) footer.textContent = t('editor.notificationsEnd');
            if (footer.childNodes.length) list.append(footer);
            const anchor = saved.id && renderedRows().find(row => row.dataset.notificationId === saved.id);
            list.scrollTop = anchor && saved.top > 0 ? anchor.offsetTop - saved.offset : saved.top;
            busy();
        }
        /** @param {unknown} value @returns {value is Feed} */
        function validFeed(value) {
            const result = /** @type {Feed | undefined} */(value);
            return result?.success === true && Array.isArray(result.notifications) && result.notifications.length <= 10 &&
                Number.isSafeInteger(result.unread) && result.unread >= 0 &&
                typeof result.snapshot === 'string' && result.snapshot.length > 0 && result.snapshot.length <= 2048 &&
                (result.next_cursor === null || typeof result.next_cursor === 'string' && result.next_cursor.length > 0 && result.next_cursor.length <= 2048) &&
                result.notifications.every(row => row !== null && typeof row === 'object' && Number.isSafeInteger(row.id) && row.id > 0 &&
                    (row.is_read === 0 || row.is_read === 1) && typeof row.message === 'string' && typeof row.created_at === 'string') &&
                new Set(result.notifications.map(row => row.id)).size === result.notifications.length;
        }
        /** @param {string | null} [cursor] @returns {Promise<Feed | Failure>} */
        async function readPage(cursor = null) {
            let result;
            try { result = await api('/api/v1/notifications' + (cursor ? '?cursor=' + encodeURIComponent(cursor) : '')); }
            catch { result = {success:false, error:t('editor.notificationsUnavailable')}; }
            if (validFeed(result)) return result;
            if (result && typeof result === 'object' && 'success' in result && result.success === false) return /** @type {Failure} */(result);
            return {success:false, error:t('editor.notificationsInvalidResponse')};
        }
        function drain() {
            if (!lifetime.current() || pending || reading || schedule) return;
            if (olderIntent !== null && (olderIntent !== generation || !canReadOlder())) olderIntent = null;
            if (!queued && olderIntent === null) return;
            schedule = lifetime.timeout(() => {
                schedule = null;
                if (queued) void loadNotifications();
                else if (olderIntent === generation) {
                    olderIntent = null;
                    if (canReadOlder()) void loadOlder();
                }
            }, 100);
        }
        function canReadOlder() {
            return open && !pageError && !!nextCursor && !!list &&
                list.scrollHeight - list.scrollTop - list.clientHeight < 80;
        }
        function invalidate() { queued = true; drain(); }
        function loadNotifications() {
            if (!lifetime.current()) return Promise.resolve();
            if (pending || reading) { queued = true; return readPromise; }
            schedule?.(); schedule = null; queued = false; reading = true; busy();
            const currentView = lifetime.ticket(), id = ++request, owner = generation;
            const current = () => currentView() && id === request && owner === generation && !pending;
            const desired = open ? Math.max(10, acceptedNotifications.length) : 10;
            readPromise = (async () => {
                const first = await readPage();
                if (!current()) return;
                if (!first.success) {
                    snapshot = null;
                    if (open && list) {
                        acceptedNotifications = []; nextCursor = null;
                        const error = node('p','notif-empty',first.error || t('editor.notificationsUnavailable'));
                        error.setAttribute('role','status');
                        const retry = node('button','btn-editor',t('editor.groupRetry'));
                        retry.onclick = event => { event.stopPropagation(); void loadNotifications(); };
                        list.replaceChildren(error,retry);
                    }
                    return;
                }
                let rows = first.notifications, cursor = first.next_cursor;
                // Reconcile the already opened range using current authority and fresh read states.
                // No stale cached rows survive grant changes or read-all in another browser.
                while (open && cursor && rows.length < desired) {
                    const page = await readPage(cursor);
                    if (!current()) return;
                    if (!page.success) { queued = page.code === 'conflict'; break; }
                    rows = rows.concat(page.notifications); cursor = page.next_cursor;
                }
                if (!current()) return;
                snapshot = first.snapshot; nextCursor = cursor; pageError = null;
                updateBadge(first.unread);
                if (open) renderNotifList(rows);
            })().finally(() => { reading = false; if (lifetime.current()) { busy(); drain(); } });
            return readPromise;
        }
        function loadOlder() {
            if (!lifetime.current() || !open || !nextCursor) return Promise.resolve();
            // Reaching the end while another read/write owns the queue is one
            // view-scoped intention, not a reason to silently drop the scroll.
            if (pending || reading) { olderIntent = generation; return readPromise; }
            olderIntent = null;
            reading = true; pageError = null; busy();
            const currentView = lifetime.ticket(), id = ++request, owner = generation, cursor = nextCursor;
            readPromise = (async () => {
                const result = await readPage(cursor);
                if (!currentView() || id !== request || owner !== generation || pending || cursor !== nextCursor) return;
                if (!result.success) {
                    if (result.code === 'conflict' || result.code === 'invalid') {
                        snapshot = null; acceptedNotifications = []; nextCursor = null; queued = true;
                    } else pageError = result.error || t('editor.notificationsUnavailable');
                } else {
                    const ids = new Set(acceptedNotifications.map(row => row.id));
                    acceptedNotifications = acceptedNotifications.concat(result.notifications.filter(row => !ids.has(row.id)));
                    nextCursor = result.next_cursor; updateBadge(result.unread);
                }
                renderNotifList(acceptedNotifications);
            })().finally(() => { reading = false; if (lifetime.current()) { busy(); drain(); } });
            return readPromise;
        }
        function closeNotifDropdown() {
            open = false; olderIntent = null; ++generation; ++request;
            if (panel) panel.style.display = 'none';
            document.getElementById('notif-bell')?.setAttribute('aria-expanded','false');
        }
        async function toggleNotifDropdown() {
            if (!lifetime.current()) return;
            if (open) { closeNotifDropdown(); return; }
            if (!panel || !list) return;
            open = true; snapshot = null; nextCursor = null; olderIntent = null; acceptedNotifications = []; pageError = null; ++generation;
            panel.style.display = 'flex';
            document.getElementById('notif-bell')?.setAttribute('aria-expanded','true');
            list.scrollTop = 0;
            list.replaceChildren(node('p','notif-empty',t('chat.loading')));
            busy(); await loadNotifications();
        }
        /** @param {Notification | null} notification */
        async function markRead(notification) {
            if (!lifetime.current() || pending) return false;
            const currentView = lifetime.ticket();
            if (!notification && !allIntent && !snapshot) return false;
            const owner = generation, location = navigationToken();
            if (!notification && snapshot) allIntent ||= {snapshot};
            const path = notification ? `/api/v1/notifications/${notification.id}/read-state` : '/api/v1/notifications/read-state';
            const body = notification ? {read:true} : allIntent;
            pending = true; ++request; busy();
            let result = /** @type {{success: true} | Failure | null} */(await api(path,{method:'PUT',json:body}));
            if (!result || (result.success !== true && result.success !== false)) {
                result = {success:false, uncertain:true, error:t('editor.notificationsInvalidReceipt')};
            }
            if (!notification && (result.success || !result.uncertain)) allIntent = null;
            pending = false;
            if (lifetime.current()) busy();
            const current = currentView() && owner === generation && location === navigationToken();
            if (!lifetime.current()) return false;
            if (!result.success) {
                if (current) toast(result.error || t('editor.notificationsSaveFailed'),'err');
                if (result.code === 'conflict' || result.code === 'invalid') { snapshot = null; invalidate(); }
                else if (owner !== generation) invalidate();
                drain();
                return false;
            }
            if (current) closeNotifDropdown();
            invalidate();
            return current;
        }
        /** @param {Notification} notification */
        async function openNotif(notification) {
            if (!lifetime.current() || pending) return;
            const currentView = lifetime.ticket();
            if (!notification.is_read) {
                if (!await markRead(notification)) return;
            } else closeNotifDropdown();
            if (!notification.target_available || !notification.editor_url) {
                toast(t('editor.notificationTargetUnavailable'),'err');
                return;
            }
            if (await navigate(notification) === false && currentView()) toast(t('editor.notificationTargetUnavailable'),'err');
        }
        async function markAllNotifsRead() { await markRead(null); }
        /** @param {Event} event */
        const outsideClick = event => {
            if (open && !document.getElementById('notif-wrap')?.contains(event.target instanceof Node ? event.target : null)) closeNotifDropdown();
        };
        const mount = () => {
            lifetime.listen(document, 'click', outsideClick);
            lifetime.listen(document,'i18n:changed',()=>{if(open)renderNotifList(acceptedNotifications);busy();});
            if (list) lifetime.listen(list, 'scroll', () => {
                if (canReadOlder()) void loadOlder();
            }, {passive:true});
        };
        mount();
        function suspend() { ++generation; ++request; olderIntent = null; schedule = null; lifetime.suspend(); }
        function resume() {
            if (lifetime.current()) return;
            lifetime.resume(); mount(); invalidate();
        }
        function dispose() { ++generation; ++request; olderIntent = null; schedule = null; lifetime.dispose(); }
        return {loadNotifications,renderNotifList,toggleNotifDropdown,closeNotifDropdown,openNotif,markAllNotifsRead,
            invalidate,suspend,resume,dispose};
    };
})(globalThis);
