/* Chat owns contacts, threads, form generations and view resources; ChatCommands owns receipts. */
(function (root) {
    'use strict';
    /** @typedef {import('../docs/editor-chat.d.ts').ChatMessage} Message */
    /** @typedef {import('../docs/editor-chat.d.ts').Thread} Thread */
    /** @typedef {import('../docs/editor-chat.d.ts').ChatWindow} ChatWindow */
    /** @param {unknown} value @returns {value is Record<string, unknown>} */
    function record(value) { return value !== null && typeof value === 'object' && !Array.isArray(value); }
    /** @param {unknown} value @returns {value is Message} */
    function message(value) {
        return record(value) && typeof value.id === 'number' && Number.isSafeInteger(value.id) && value.id > 0 &&
            typeof value.from_user_id === 'number' && Number.isSafeInteger(value.from_user_id) &&
            typeof value.body === 'string' && typeof value.created_at === 'string';
    }
    /** @param {import('../docs/editor-chat.d.ts').ChatPorts} ports
     * @returns {import('../docs/editor-chat.d.ts').ChatController} */
    function create({document, createLifetime, projectId, actorId, readSoundPreference, writeSoundPreference, commandClient, projectApi, accountApi,
        closeNotifications, navigateReference, t, esc, linkDialogueRefs, fmtChatTime, toast, confirm}) {
        const lifetime = createLifetime();
        const chatCommandClient = commandClient;
        /** @type {Map<Promise<import('../docs/editor-chat.d.ts').ChatResult | null>, string>} */
        const inFlight = new Map();
        let mounted = false;

        /** @param {string} id */
        function element(id) {
            const found = document.getElementById(id);
            if (!found) throw new Error('Missing chat control: ' + id);
            return found;
        }
        /** @param {string} id */
        function field(id) {
            const found = element(id);
            if (!(found instanceof HTMLInputElement) && !(found instanceof HTMLTextAreaElement)) throw new Error('Invalid chat field: ' + id);
            return found;
        }
        /** @param {string} selector @param {Document | HTMLElement} [parent] */
        function requireButton(selector, parent = document) {
            const found = parent.querySelector(selector);
            if (!(found instanceof HTMLButtonElement)) throw new Error('Missing chat button: ' + selector);
            return found;
        }


        let chatUnreadGeneration = 0, chatContactsGeneration = 0, chatOpenGeneration = 0;
        /** @type {Map<string, string>} */
        const chatDrafts = new Map();
        /** @type {Map<string, ChatWindow>} */
        const windows = new Map();
        /** Most recently selected first. Automatic overflow does not discard a conversation. @type {string[]} */
        let windowOrder = [];
        let activeKey = '';
        const chatCommands = chatCommandClient.commands;
        /** Group form target; conversations have their own identity. @type {number|null} */
        let chatOtherId = null;
        let chatOtherName = '';
        /** @type {import('../docs/editor-chat.d.ts').ChatKind} */
        let chatOtherKind = 'user';
        /** @type {number|null} */
        let chatMeId = actorId;
        /** @type {import('../docs/editor-chat.d.ts').ChatContact[]} */
        let chatUsersCache = [];
        /** @type {import('../docs/editor-chat.d.ts').ChatGroup[]} */
        let chatGroupsCache = [];
        /** @type {Set<number>} */
        let newGroupSelectedMembers = new Set();
        let newGroupFormGeneration = 0;
        const viewWindow = document.defaultView;
        let soundEnabled = readSoundPreference() !== '0', soundQuiet = false, reconnectGeneration = 0;
        /** @type {AudioContext|null} */
        let audioContext = null;
        /** Highest observed message per conversation; reconnect/history never produce a tone. @type {Map<string,number>} */
        const observedMessages = new Map();
        let lastToneAt = -Infinity;
        function paintSoundButtons() {
            for (const button of document.querySelectorAll('[data-chat-action="sound"]')) {
                if (!(button instanceof HTMLButtonElement)) continue;
                button.setAttribute('aria-pressed', String(soundEnabled));
                const key = soundEnabled ? 'chat.soundEnabled' : 'chat.soundDisabled';
                button.dataset.i18nAriaLabel = key;
                button.setAttribute('aria-label', t(key));
                button.title = button.getAttribute('aria-label') || '';
                button.innerHTML = soundEnabled ? icon.sound : icon.muted;
            }
        }
        function releaseAudio() { const context = audioContext; audioContext = null; lastToneAt = -Infinity; if (context) void context.close().catch(() => {}); }
        /** Audio must be unlocked by a real user gesture; synthetic events never unlock it. @param {Event} event */
        function unlockAudio(event) {
            if (!event.isTrusted || !soundEnabled || typeof AudioContext === 'undefined') return;
            if (!audioContext) { try { audioContext = new AudioContext(); } catch { return; } }
            if (audioContext.state === 'suspended') void audioContext.resume().catch(() => {});
        }
        /** One shared preference for all windows in this account. @param {Event} event */
        function toggleSound(event) {
            soundEnabled = !soundEnabled; writeSoundPreference(soundEnabled ? '1' : '0');
            if (soundEnabled) unlockAudio(event); else releaseAudio();
            paintSoundButtons();
        }
        /** @param {string} key @param {number} id */
        function observeMessage(key, id) {
            const previous = observedMessages.get(key) || 0;
            if (id <= previous) return false;
            observedMessages.delete(key); observedMessages.set(key, id);
            return true;
        }
        /** @param {string} key @param {Message} row */
        function playMessageSound(key, row) {
            const fresh = observeMessage(key, row.id), context = audioContext;
            if (!fresh || row.from_user_id === chatMeId || !soundEnabled || soundQuiet || !context || context.state !== 'running') return;
            // Coalesce a burst of several incoming messages into one unobtrusive tone.
            if (context.currentTime - lastToneAt < 0.4) return;
            lastToneAt = context.currentTime;
            const oscillator = context.createOscillator(), gain = context.createGain(), start = context.currentTime;
            oscillator.type = 'sine'; oscillator.frequency.setValueAtTime(880, start); oscillator.frequency.setValueAtTime(1174.66, start + 0.085);
            gain.gain.setValueAtTime(0, start); gain.gain.linearRampToValueAtTime(0.065, start + 0.015); gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.23);
            oscillator.connect(gain); gain.connect(context.destination);
            oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
            oscillator.start(start); oscillator.stop(start + 0.24);
        }
        const isMobile = () => (viewWindow?.innerWidth || 1024) <= 760;
        function chatCreateGroupKey() { return 'create-group:' + projectId; }
        /** @param {import('../docs/editor-chat.d.ts').ChatKind} kind @param {number} id */
        function chatPath(kind, id) { return `/chat/${kind === 'group' ? 'groups' : 'users'}/${id}`; }
        /** @param {import('../docs/editor-chat.d.ts').ChatKind} kind @param {number} id */
        function chatDraftKey(kind, id) { return `${kind}:${id}`; }
        function captureChatDraft() {
            for (const thread of windows.values()) chatDrafts.set(thread.key, thread.input.value);
        }
        /** @param {'contacts'|'new-group'|'manage-group'} view */
        function present(view) { element('chat-widget').dataset.chatView = view; paintHeading(); paintDock(); }
        function paintHeading() {
            const view = element('chat-widget').dataset.chatView;
            element('chatw-title').textContent = t(view === 'new-group' ? 'chat.newGroup' : view === 'manage-group' ? 'chat.manageGroup' : 'chat.title');
        }
        /** @param {string} name */
        function initials(name) { return name.trim().split(/\s+/).filter(Boolean).slice(0, 2).map(word => Array.from(word)[0]).join('').toUpperCase(); }
        function chatWidgetOpen() { return element('chat-widget').style.display === 'flex'; }
        /** @param {string} id */
        function hideOptional(id) { const node = document.getElementById(id); if (node) node.style.display = 'none'; }
        function showContactsPanel() { document.dispatchEvent(new CustomEvent('editor:chat-opened')); element('chat-widget').style.display = 'flex'; closeNotifications(); paintDock(); }
        /** @param {ChatWindow} thread */
        function windowVisible(thread) { return !thread.minimized && !thread.node.hidden && thread.node.isConnected && thread.node.getClientRects().length > 0; }
        /** Reading is meaningful only while the conversation can actually be viewed. */
        function modalBlocksChat() {
            for (const node of document.querySelectorAll('dialog:modal, [aria-modal="true"], .modal-overlay, #lock-note-modal')) {
                if (!(node instanceof HTMLElement) || node.hidden || !node.getClientRects().length) continue;
                const style = viewWindow?.getComputedStyle(node);
                if (style?.display !== 'none' && style?.visibility !== 'hidden') return true;
            }
            return false;
        }
        /** @param {ChatWindow} thread */
        function scrollChatToEnd(thread) {
            thread.wasAtEnd = true;
            if (windowVisible(thread)) { thread.messages.scrollTop = thread.messages.scrollHeight; thread.scrollToEndOnShow = false; }
            else thread.scrollToEndOnShow = true;
        }

        const icon = {
            send: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13"/></svg>',
            retry: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 7a8 8 0 1 0 1 8M20 3v5h-5"/></svg>',
            close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg>',
            minimize: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/></svg>',
            contacts: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20v-2a5 5 0 0 1 10 0v2M17 20v-2a5 5 0 0 0-2-4"/><circle cx="9" cy="7" r="4"/><path d="M16 3a4 4 0 0 1 0 8"/></svg>',
            manage: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="m9 3-1 3-3 1-2 3 2 3 1 3 3 1 1 4h4l1-4 3-1 1-3 2-3-2-3-3-1-1-3Z"/></svg>',
            emoji: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 14a4 4 0 0 0 8 0M8 9h.01M16 9h.01"/></svg>',
            sound: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m11 5-6 4H2v6h3l6 4V5Zm4 3a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/></svg>',
            muted: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m11 5-6 4H2v6h3l6 4V5Zm5 4 5 6m0-6-5 6"/></svg>'
        };
        /** @param {ChatWindow} thread */
        function paintWindow(thread) {
            const title = thread.node.querySelector('.sn-chat-window-name');
            if (title) title.textContent = thread.name || t('chat.title');
            thread.node.setAttribute('aria-label', t('chat.conversationWith', {name: thread.name || t('chat.title')}));
            thread.input.placeholder = t('chat.inputPlaceholder');
            thread.input.setAttribute('aria-label', t('chat.inputPlaceholder'));
            for (const [action, key] of [['contacts', 'chat.title'], ['manage', 'chat.manageGroup'], ['minimize', 'chat.minimize'], ['close', 'common.close'], ['emoji', 'chat.emoji']]) {
                const button = thread.node.querySelector(`[data-chat-action="${action}"]`);
                if (button instanceof HTMLButtonElement) { button.title = t(key); button.setAttribute('aria-label', t(key)); }
            }
            chatInputState(thread);
            paintSoundButtons();
        }
        function paintDock() {
            if (!lifetime.current()) return;
            const dock = element('chat-dock');
            dock.dataset.contactsOpen = String(chatWidgetOpen());
            const expanded = windowOrder.filter(key => !windows.get(key)?.minimized);
            const capacity = isMobile() ? (chatWidgetOpen() ? 0 : 1) : Math.max(1, Math.min(3, Math.floor(((viewWindow?.innerWidth || 1024) - (chatWidgetOpen() ? 316 : 0) - 24) / 332)));
            const visible = new Set(expanded.slice(0, capacity));
            if (isMobile() && activeKey && capacity) { visible.clear(); if (!windows.get(activeKey)?.minimized) visible.add(activeKey); }
            for (const thread of windows.values()) {
                const wasVisible = !thread.node.hidden;
                if (wasVisible && !visible.has(thread.key)) thread.wasAtEnd = thread.messages.scrollHeight - thread.messages.scrollTop - thread.messages.clientHeight < 48;
                thread.node.hidden = !visible.has(thread.key);
                if (visible.has(thread.key) && thread.scrollToEndOnShow) scrollChatToEnd(thread);
                thread.node.dataset.active = String(thread.key === activeKey);
                const unread = thread.node.querySelector('.sn-chat-window-unread');
                if (unread instanceof HTMLElement) { unread.hidden = !thread.unread; unread.textContent = thread.unread > 99 ? '99+' : String(thread.unread); }
                if (!wasVisible && windowVisible(thread) && thread.load?.ready) markChatRead(thread, chatReadBoundary(thread.load));
            }
            let switcher = dock.querySelector('.sn-chat-switcher');
            if (!switcher) { switcher = document.createElement('div'); switcher.className = 'sn-chat-switcher'; dock.append(switcher); }
            const oldFocus = switcher.contains(document.activeElement) && document.activeElement instanceof HTMLElement ? document.activeElement.dataset.chatKey : null;
            switcher.replaceChildren();
            switcher.setAttribute('aria-label', t('chat.openConversations'));
            for (const key of windowOrder) {
                const thread = windows.get(key);
                if (!thread || visible.has(key)) continue;
                const button = document.createElement('button'); button.type = 'button'; button.className = 'sn-chat-switcher-item';
                button.dataset.chatAction = 'restore'; button.dataset.chatKey = key;
                button.title = t('chat.restoreConversation', {name: thread.name});
                button.setAttribute('aria-label', button.title);
                button.innerHTML = `<span class="sn-chat-avatar" aria-hidden="true">${esc(initials(thread.name))}</span><span>${esc(thread.name)}</span>${thread.unread ? `<b class="chat-user-unread">${thread.unread > 99 ? '99+' : thread.unread}</b>` : ''}`;
                switcher.append(button);
                if (oldFocus === key) button.focus({preventScroll: true});
            }
            switcher.toggleAttribute('hidden', !switcher.childElementCount);
            dock.toggleAttribute('hidden', !windows.size);
        }
        /** @param {ChatWindow} thread */
        function chatInputState(thread) {
            if (!lifetime.current() || windows.get(thread.key) !== thread) return;
            const command = chatCommands.get(thread.key), button = requireButton('.chatw-send', thread.node);
            thread.input.readOnly = !!command;
            button.disabled = !!command?.pending || !thread.load?.ready;
            button.innerHTML = command && !command.pending ? icon.retry : icon.send;
            button.title = t(command ? 'chat.retryMessage' : 'chat.send'); button.setAttribute('aria-label', button.title);
            if(!command || command.pending)thread.node.querySelector('.sn-chat-send-error')?.remove();
            chatDiscardControl(thread.node, thread.key, () => chatInputState(thread));
        }
        /** @param {HTMLElement} box @param {string} key @param {() => void} after */
        function chatDiscardControl(box, key, after) {
            box.querySelector('.chat-discard')?.remove();
            const command = chatCommands.get(key);
            if (!command) return;
            const discard = document.createElement('button'); discard.type = 'button'; discard.className = 'btn-editor chat-discard';
            discard.textContent = t('commands.discard'); discard.disabled = command.pending;
            discard.onclick = async () => {
                const current = lifetime.ticket(), captured = chatCommands.get(key);
                if (!lifetime.current() || !await confirm(t('commands.discardConfirm')) || !current() || !samePendingCommand(key, captured)) return;
                if (chatCommandClient.discard(key).success) { discard.remove(); after(); }
                else toast(t('commands.storageBlocked'), 'err');
            };
            box.append(discard);
        }
        /** @param {string} key @param {import('../docs/editor-chat.d.ts').ChatCommand|undefined} captured */
        function samePendingCommand(key, captured) { const latest = chatCommands.get(key); return latest?.body.operation_id === captured?.body.operation_id && !latest?.pending; }
        /** @param {string} key @param {string} path @param {import('../docs/editor-chat.d.ts').ChatMethod} method @param {Record<string, unknown>} body */
        function chatCommand(key, path, method, body) {
            if (!lifetime.current()) return Promise.resolve(null);
            const current = lifetime.ticket(), target = path.startsWith('/api/v1/') ? path : `/api/v1/projects/${projectId}${path}`;
            const attempt = chatCommandClient.run(key, target, method, body).then(result => {
                if (current() && chatWidgetOpen() && element('chat-users').style.display !== 'none') void loadChatUsers();
                return result?.code?.startsWith('draft_') ? {...result, error: t('commands.storageBlocked')} : result;
            });
            inFlight.set(attempt, key); void attempt.finally(() => inFlight.delete(attempt)); return attempt;
        }
        async function loadChatUnread() {
            if (!lifetime.current()) return;
            const badge = document.getElementById('chat-badge'); if (!badge) return;
            const current = lifetime.ticket(), generation = ++chatUnreadGeneration;
            try {
                const result = await accountApi('/api/v1/chat/unread');
                if (!current() || generation !== chatUnreadGeneration || !result.success || !Number.isSafeInteger(result.count) || typeof result.count !== 'number' || result.count < 0) return;
                badge.textContent = result.count > 99 ? '99+' : String(result.count); badge.style.display = result.count ? 'flex' : 'none';
            } catch {}
        }
        /** @param {number} [preselectId] @param {string} [preselectName] */
        async function openChat(preselectId, preselectName) {
            if (!lifetime.current()) return;
            const current = lifetime.ticket(), generation = ++chatOpenGeneration;
            showContactsPanel(); chatShowList(false, false); await loadChatUsers();
            if (!current() || generation !== chatOpenGeneration || !chatWidgetOpen()) return;
            if (preselectId) await selectChatUser(preselectId, preselectName || chatUsersCache.find(user => user.id === preselectId)?.username || '');
        }
        /** Close the contacts/form panel; independent conversations remain available. */
        function closeChat() {
            captureChatDraft(); ++newGroupFormGeneration; ++chatOpenGeneration; ++chatContactsGeneration; ++manageGroupLoadGeneration;
            element('chat-widget').style.display = 'none'; paintDock();
        }
        /** @param {string} key */
        function closeWindow(key) {
            const thread = windows.get(key); if (!thread) return;
            chatDrafts.set(key, thread.input.value); thread.load = null; thread.node.remove(); windows.delete(key);
            windowOrder = windowOrder.filter(candidate => candidate !== key);
            if (activeKey === key) activeKey = windowOrder.find(candidate => !windows.get(candidate)?.minimized) || '';
            paintDock();
        }
        function closeActive() { if (activeKey) closeWindow(activeKey); }
        /** @param {boolean} [reload] @param {boolean} [focus] */
        function chatShowList(reload = true, focus = true) {
            if (!lifetime.current()) return;
            const previousView = element('chat-widget').dataset.chatView;
            ++manageGroupLoadGeneration; ++newGroupFormGeneration;
            showContactsPanel(); present('contacts'); element('chat-users').style.display = 'block';
            hideOptional('chatw-newgroup'); hideOptional('chatw-managegroup');
            element('chatw-back').style.display = 'none';
            if (focus) {
                const thread = windows.get(activeKey), target = previousView === 'new-group' ? document.getElementById('chatw-newgroup-btn') : thread ? document.getElementById(`chat-contact-${thread.kind}-${thread.id}`) : null;
                if (target instanceof HTMLElement) target.focus({preventScroll: true});
            }
            if (reload) { ++chatOpenGeneration; void loadChatUsers(); }
        }
        async function loadChatUsers() {
            if (!lifetime.current()) return;
            const current = lifetime.ticket(), generation = ++chatContactsGeneration;
            try {
                const data = await projectApi('/chat/contacts');
                if (!current() || generation !== chatContactsGeneration) return;
                const box = element('chat-users');
                if (!data.success) { box.innerHTML = `<p class="chat-empty">${esc(data.error || t('common.error'))}</p>`; return; }
                chatUsersCache = data.users || []; chatGroupsCache = data.groups || [];
                // A contacts snapshot may have started before this window's read ACK.
                // Do not restore an old unread badge after the newer boundary settled.
                /** @type {[import('../docs/editor-chat.d.ts').ChatKind, (import('../docs/editor-chat.d.ts').ChatContact|import('../docs/editor-chat.d.ts').ChatGroup)[]][]} */
                const projections = [['user', chatUsersCache], ['group', chatGroupsCache]];
                for (const [kind, contacts] of projections) {
                    for (const contact of contacts) {
                        const owner = windows.get(chatDraftKey(kind, contact.id));
                        if (contact.last_message && owner && contact.last_message.id <= owner.readThrough) contact.unread = 0;
                    }
                }
                for (const user of chatUsersCache) if (user.last_message) observeMessage(chatDraftKey('user', user.id), user.last_message.id);
                for (const group of chatGroupsCache) if (group.last_message) observeMessage(chatDraftKey('group', group.id), group.last_message.id);
                let html = chatGroupsCache.length ? `<div class="chat-group-label">${esc(t('chat.groupsLabel'))}</div>` : '';
                html += chatGroupsCache.map(group => `<button type="button" id="chat-contact-group-${group.id}" class="chat-user ${windows.has('group:' + group.id) ? 'active' : ''}" data-chat-kind="group" data-chat-id="${group.id}"><span class="chat-user-left"><span class="sn-chat-avatar" aria-hidden="true">${esc(initials(group.name))}</span><span class="sn-chat-contact-copy"><span class="chat-user-name">${esc(group.name)}</span>${previewMarkup(group.last_message)}</span></span>${group.unread ? `<span class="chat-user-unread">${group.unread}</span>` : ''}</button>`).join('');
                if (chatGroupsCache.length) html += `<div class="chat-group-label">${esc(t('chat.peopleLabel'))}</div>`;
                html += chatUsersCache.map(user => `<button type="button" id="chat-contact-user-${user.id}" class="chat-user ${windows.has('user:' + user.id) ? 'active' : ''}" data-chat-kind="user" data-chat-id="${user.id}"><span class="chat-user-left"><span class="sn-chat-avatar" aria-hidden="true">${esc(initials(user.username))}<i class="chat-status-dot ${user.online ? 'online' : ''}"></i></span><span class="sn-chat-contact-copy"><span class="chat-user-name">${esc(user.username)}</span>${previewMarkup(user.last_message) || `<small class="sn-chat-presence">${esc(t(user.online ? 'chat.online' : 'chat.offline'))}</small>`}</span></span>${user.unread ? `<span class="chat-user-unread">${user.unread}</span>` : ''}</button>`).join('');
                if (!html) html = `<p class="chat-empty">${esc(t('chat.noUsers'))}</p>`;
                const focused = box.contains(document.activeElement) && document.activeElement instanceof HTMLElement ? document.activeElement.closest('.chat-user')?.id : null;
                // A message or a reconnect can refresh the list between
                // pointerdown and click. Preserve a matching contact button,
                // never reuse the press for another user or group.
                const next = document.createElement('template');
                next.innerHTML = html;
                const rows = Array.from(next.content.children);
                if (!box.childElementCount) box.textContent = '';
                for (const [index, row] of rows.entries()) {
                    const current = box.children[index];
                    if (!current) box.append(row);
                    else if (row.id && current.id === row.id) {
                        if (!current.isEqualNode(row)) {
                            current.className = row.className;
                            current.replaceChildren(...Array.from(row.childNodes));
                        }
                    } else current.replaceWith(row);
                }
                while (box.children.length > rows.length) box.lastElementChild?.remove();
                if (focused && document.activeElement?.id !== focused) document.getElementById(focused)?.focus({preventScroll: true});
                for (const [key, command] of chatCommands) {
                    if (key !== chatCreateGroupKey() && !key.startsWith('manage-group:')) continue;
                    const button = document.createElement('button'); button.type = 'button'; button.className = 'btn-editor'; button.disabled = command.pending;
                    button.textContent = t(command.method === 'DELETE' ? 'chat.retryGroupRemoval' : 'chat.retryGroupCommand', {name: String(command.body.name || '')});
                    button.onclick = async () => { const ticket = lifetime.ticket(); button.disabled = true; const result = await chatCommand(key, command.path, command.method, command.body); if (!ticket()) return; if (result && !result.success) toast(result.error || t('chat.saveFailed'), 'err'); void loadChatUsers(); };
                    box.append(button); const actions = document.createElement('div'); box.append(actions); chatDiscardControl(actions, key, () => void loadChatUsers());
                }
                for (const thread of windows.values()) {
                    const contact = thread.kind === 'group' ? chatGroupsCache.find(group => group.id === thread.id) : chatUsersCache.find(user => user.id === thread.id);
                    if (contact) { thread.name = 'name' in contact ? contact.name : contact.username; thread.unread = contact.unread || 0; paintWindow(thread); }
                }
                paintDock();
            } catch { if (current() && generation === chatContactsGeneration) element('chat-users').textContent = t('chat.unavailable'); }
        }
        /** @param {import('../docs/editor-chat.d.ts').ChatPreview|null|undefined} preview */
        function previewMarkup(preview) {
            if (!preview) return '';
            const sender = preview.from_user_id === chatMeId ? t('chat.you') : preview.from_username;
            const text = `${sender ? sender + ': ' : ''}${preview.excerpt}`;
            return `<small class="sn-chat-last-message">${esc(text)}</small>`;
        }
        /** @param {import('../docs/editor-chat.d.ts').ChatKind} kind @param {number} id @param {string} name */
        async function selectConversation(kind, id, name) {
            if (!lifetime.current() || !Number.isSafeInteger(id) || id <= 0) return;
            const key = chatDraftKey(kind, id); let thread = windows.get(key);
            document.dispatchEvent(new CustomEvent('editor:chat-opened'));
            if (!thread) {
                const node = document.createElement('section'); node.className = 'sn-chat-window'; node.dataset.chatKey = key; node.setAttribute('role', 'dialog'); node.setAttribute('aria-modal', 'false');
                const manage = kind === 'group' && element('chat-dock').dataset.chatAdmin === 'true' ? `<button type="button" class="chatw-icon" data-chat-action="manage">${icon.manage}</button>` : '';
                node.innerHTML = `<header class="chatw-hd"><button type="button" class="chatw-icon sn-chat-mobile-contacts" data-chat-action="contacts">${icon.contacts}</button><span class="sn-chat-avatar" aria-hidden="true">${esc(initials(name))}</span><strong class="sn-chat-window-name"></strong><span class="sn-chat-window-unread chat-user-unread" hidden></span>${manage}<button type="button" class="chatw-icon" data-chat-action="sound"></button><button type="button" class="chatw-icon" data-chat-action="minimize">${icon.minimize}</button><button type="button" class="chatw-icon" data-chat-action="close">${icon.close}</button></header><div class="chat-messages" role="log" aria-live="polite" aria-relevant="additions"></div><div class="chat-input-row"><div class="chatw-emoji-panel" hidden></div><button type="button" class="chatw-emoji-btn" data-chat-action="emoji">${icon.emoji}</button><textarea rows="1"></textarea><button type="button" class="chatw-send" data-chat-action="send">${icon.send}</button></div>`;
                const input = node.querySelector('textarea'), messages = node.querySelector('.chat-messages'), emoji = node.querySelector('.chatw-emoji-panel');
                if (!(input instanceof HTMLTextAreaElement) || !(messages instanceof HTMLElement) || !(emoji instanceof HTMLElement)) throw new Error('Invalid chat window');
                const command = chatCommands.get(key); input.value = chatDrafts.get(key) ?? command?.body.body ?? '';
                thread = {key, kind, id, name, node, input, messages, emoji, load: null, minimized: false, unread: 0, readThrough: 0, reading: false, readWanted: 0, readGeneration: 0, wasAtEnd: true, scrollToEndOnShow: false};
                windows.set(key, thread); element('chat-dock').prepend(node);
            } else if (name) thread.name = name;
            activeKey = key; thread.minimized = false; windowOrder = [key, ...windowOrder.filter(candidate => candidate !== key)];
            element('chat-dock').prepend(thread.node); if (isMobile()) closeChat(); paintWindow(thread); paintDock();
            thread.input.focus({preventScroll: true});
            if (!thread.load?.ready) await loadChatThread(thread);
            else markChatRead(thread, chatReadBoundary(thread.load));
        }
        /** @param {number} id @param {string} name */
        async function selectChatUser(id, name) { await selectConversation('user', id, name); }
        /** @param {number} id @param {string} name */
        async function selectChatGroup(id, name) { await selectConversation('group', id, name); }
        /** @param {ChatWindow} thread */
        async function loadChatThread(thread) {
            if (!lifetime.current() || windows.get(thread.key) !== thread) return;
            const current = lifetime.ticket();
            /** @type {Thread} */
            const load = {kind: thread.kind, id: thread.id, ready: false, incoming: [], messages: new Map(), nextBefore: null};
            thread.load = load; thread.messages.innerHTML = `<p class="chat-empty">${esc(t('chat.loading'))}</p>`; chatInputState(thread);
            const isCurrent = () => current() && windows.get(thread.key) === thread && thread.load === load;
            try {
                const data = await projectApi(chatPath(thread.kind, thread.id) + '/messages');
                if (!isCurrent()) return;
                if (!data.success || !Array.isArray(data.messages) || !data.messages.every(message) || data.me !== actorId) throw new Error(data.error || t('chat.unavailable'));
                chatMeId = data.me; load.messages = new Map(data.messages.map(row => [row.id, row]));
                for (const row of data.messages) observeMessage(thread.key, row.id);
                for (const incoming of load.incoming) load.messages.set(incoming.id, incoming);
                load.nextBefore = data.next_before ?? null; load.ready = true; load.incoming = [];
                renderChatThread(thread); chatInputState(thread); markChatRead(thread, chatReadBoundary(load));
            } catch (error) {
                if (!isCurrent()) return;
                thread.messages.textContent = error instanceof Error ? error.message : t('chat.unavailable');
                const retry = document.createElement('button'); retry.type = 'button'; retry.className = 'btn-editor'; retry.dataset.chatAction = 'reload'; retry.textContent = t('editor.groupRetry'); thread.messages.append(retry);
            }
        }
        /** @param {Thread} load */
        function chatReadBoundary(load) { let boundary = 0; for (const id of load.messages.keys()) boundary = Math.max(boundary, id); return boundary; }
        /** Serial, monotonic read markers, coalesced while a request is in flight. @param {ChatWindow} thread @param {number} through */
        function markChatRead(thread, through) {
            if (!through || through <= thread.readThrough || !thread.load?.ready || !windowVisible(thread) || document.visibilityState !== 'visible' || !lifetime.current() || thread.node.closest('[inert],[aria-hidden="true"]') || modalBlocksChat() || thread.messages.scrollHeight - thread.messages.scrollTop - thread.messages.clientHeight >= 48) return;
            thread.readWanted = Math.max(thread.readWanted, through);
            if (thread.reading || thread.readWanted <= thread.readThrough) return;
            const current = lifetime.ticket(), target = thread.readWanted, generation = ++thread.readGeneration; thread.reading = true;
            const isCurrent = () => current() && windows.get(thread.key) === thread && thread.readGeneration === generation;
            void projectApi(chatPath(thread.kind, thread.id) + '/read-state', 'PUT', {through_id: target}).then(result => {
                if (!isCurrent()) return;
                if (result.success) { thread.readThrough = Math.max(thread.readThrough, target); thread.unread = 0; void loadChatUnread(); paintDock(); }
            }).catch(() => {}).finally(() => { if (!isCurrent()) return; thread.reading = false; if (thread.readThrough >= target && thread.readWanted > target) markChatRead(thread, thread.readWanted); });
        }
        /** @param {ChatWindow} thread @param {Message} row */
        function receiveChatMessage(thread, row) {
            if (!lifetime.current() || !thread.load) return;
            const load = thread.load;
            if (!load.ready) { load.incoming.push(row); return; }
            if (load.messages.has(row.id)) return;
            const previous = chatReadBoundary(load), atBottom = windowVisible(thread) ? thread.messages.scrollHeight - thread.messages.scrollTop - thread.messages.clientHeight < 48 : thread.wasAtEnd;
            load.messages.set(row.id, row);
            if (row.id > previous) {
                thread.messages.querySelector('.chat-empty')?.remove(); thread.messages.insertAdjacentHTML('beforeend', chatMessageMarkup(thread, row));
                if (atBottom || row.from_user_id === chatMeId) scrollChatToEnd(thread);
            } else renderChatThread(thread);
            if (windowVisible(thread) && atBottom) markChatRead(thread, row.id);
            else if (row.id > previous && row.from_user_id !== chatMeId) { ++thread.unread; paintDock(); }
        }
        /** @param {ChatWindow} thread @param {Message} row */
        function chatMessageMarkup(thread, row) {
            const mine = row.from_user_id === chatMeId, sender = thread.kind === 'group' && !mine && row.from_username ? `<div class="chat-msg-sender">${esc(row.from_username)}</div>` : '';
            return `<div class="chat-msg ${mine ? 'mine' : 'theirs'}" data-chat-message="${row.id}">${sender}<div class="chat-msg-body">${linkDialogueRefs(row.body)}</div><div class="chat-msg-time">${fmtChatTime(row.created_at)}</div></div>`;
        }
        /** @param {ChatWindow} thread */
        function renderChatThread(thread) {
            const load = thread.load; if (!load) return;
            const rows = [...load.messages.values()].sort((a, b) => a.id - b.id);
            thread.messages.innerHTML = rows.length ? rows.map(row => chatMessageMarkup(thread, row)).join('') : `<p class="chat-empty">${esc(t('chat.threadEmpty'))}</p>`;
            if (load.nextBefore) { const button = document.createElement('button'); button.type = 'button'; button.className = 'btn-editor sn-chat-older'; button.dataset.chatAction = 'older'; button.textContent = t('chat.olderMessages'); thread.messages.prepend(button); }
            scrollChatToEnd(thread);
        }
        /** @param {ChatWindow} thread @param {HTMLButtonElement} button */
        async function loadOlder(thread, button) {
            const load = thread.load; if (!load?.nextBefore || button.disabled) return;
            const current = lifetime.ticket(); button.disabled = true;
            const result = await projectApi(chatPath(thread.kind, thread.id) + `/messages?before_id=${load.nextBefore}`);
            if (!current() || windows.get(thread.key) !== thread || thread.load !== load) return;
            if (!result.success || !Array.isArray(result.messages) || !result.messages.every(message)) { button.disabled = false; toast(result.error || t('chat.historyFailed'), 'err'); return; }
            const height = thread.messages.scrollHeight, top = thread.messages.scrollTop;
            for (const row of result.messages) load.messages.set(row.id, row);
            load.nextBefore = result.next_before ?? null; renderChatThread(thread); thread.messages.scrollTop = thread.messages.scrollHeight - height + top;
        }
        /** @param {ChatWindow} [thread] */
        async function sendChatMessage(thread = windows.get(activeKey)) {
            if (!thread || !lifetime.current() || !thread.load?.ready) return;
            const current = lifetime.ticket(), key = thread.key, body = chatCommands.get(key)?.body.body ?? thread.input.value.trim();
            if (!body) return;
            chatDrafts.set(key, thread.input.value);
            if (document.activeElement === requireButton('.chatw-send', thread.node)) thread.input.focus({preventScroll: true});
            const saving = chatCommand(key, chatPath(thread.kind, thread.id) + '/messages', 'POST', {body}); chatInputState(thread);
            const result = await saving; if (!result) return;
            if (result.success && chatDrafts.get(key)?.trim() === body.trim()) chatDrafts.delete(key);
            if (!current()) return;
            const owner = windows.get(key);
            if (owner) {
                if (result.success) { if (owner.input.value.trim() === body.trim()) owner.input.value = ''; if (result.message) receiveChatMessage(owner, result.message); }
                chatInputState(owner);
            }
            if (!result.success) {
                const message=result.error && !/^(?:Request failed|Could not reach)/i.test(result.error)?result.error:t('chat.sendFailed');
                if(!owner){toast(message,'err');return;}
                owner.node.querySelector('.sn-chat-send-error')?.remove();
                const error=document.createElement('p');error.className='sn-chat-send-error';
                error.setAttribute('role','alert');error.textContent=message;
                owner.node.insertBefore(error,owner.node.querySelector(':scope > .chat-discard'));
            }
        }
        // ---- Grupy czatu (tworzenie — tylko admin) ----

        function openNewGroupForm() {
            if (!lifetime.current()) return;
            showContactsPanel(); present('new-group');
            const box = document.getElementById('chatw-newgroup');
            if (!box) return;
            ++newGroupFormGeneration; ++chatOpenGeneration;
            captureChatDraft();
            element('chat-users').style.display = 'none';
            hideOptional('chatw-managegroup');
            box.style.display = 'flex';
            element('chatw-back').style.display = '';
            element('chatw-title').textContent = t('chat.newGroup');
            const command=chatCommands.get(chatCreateGroupKey());
            field('newgroup-name').value = command?.body.name || '';
            newGroupSelectedMembers = new Set(command?.body.member_ids || []);
            const currentForm = lifetime.ticket();
            queueMicrotask(()=>{
                if (!currentForm()) return;
                chatFormBusy('chatw-newgroup',chatCommands.get(chatCreateGroupKey()));
                if (chatWidgetOpen() && element('chatw-newgroup').style.display !== 'none') {
                    const input = field('newgroup-name');
                    const target = input.disabled ? document.querySelector('#chatw-newgroup button:not(:disabled)') : input;
                    if (target instanceof HTMLElement) target.focus({preventScroll:true});
                }
            });
            const list = element('newgroup-member-list');
            if (!chatUsersCache.length) {
                list.innerHTML = `<p class="chat-empty">${esc(t('chat.noUsers'))}</p>`;
                return;
            }
            list.innerHTML = chatUsersCache.map(u => `
                <label class="newgroup-member-row">
                    <input type="checkbox" value="${u.id}" ${newGroupSelectedMembers.has(u.id)?'checked':''}>
                    <span>${esc(u.username)}</span>
                </label>`).join('');
        }

        /** @param {string} id @param {import('../docs/editor-chat.d.ts').ChatCommand | null | undefined} command */
        function chatFormBusy(id,command) {
            if (!lifetime.current()) return;
            const box=element(id);
            box.querySelectorAll('input,button').forEach(node=>{
                if (node instanceof HTMLInputElement || node instanceof HTMLButtonElement) {
                    node.disabled=node.dataset.requiredMember==='true' || !!command?.pending || (!!command && node.tagName==='INPUT');
                }
            });
            box.setAttribute('aria-busy',String(!!command?.pending));
            const key=id==='chatw-newgroup'?chatCreateGroupKey():'manage-group:'+chatOtherId;
            chatDiscardControl(box,key,()=>id==='chatw-newgroup'?chatFormBusy(id,null):openManageGroup());
        }
        async function submitNewGroup() {
            if (!lifetime.current()) return;
            const currentView = lifetime.ticket();
            const formGeneration = newGroupFormGeneration;
            const name=field('newgroup-name').value.trim();
            if (!name) {toast(t('chat.groupNameRequired'),'err');return;}
            const saving=chatCommand(chatCreateGroupKey(),'/chat/groups','POST',{name,member_ids:[...newGroupSelectedMembers]});
            chatFormBusy('chatw-newgroup',chatCommands.get(chatCreateGroupKey()));
            const result=await saving;
            if (!currentView() || formGeneration !== newGroupFormGeneration) return;
            chatFormBusy('chatw-newgroup',chatCommands.get(chatCreateGroupKey()));
            if (!result) return;
            if(result.success) {
                toast(t('chat.groupCreated'),'ok');
                if(chatWidgetOpen() && element('chatw-newgroup').style.display!=='none')chatShowList(true, false);
            } else toast(result.error||t('chat.saveFailed'),'err');
        }

        // ---- Grupy czatu (zarządzanie: usuwanie członków / kasowanie grupy — tylko admin) ----

        /** @type {Set<number>} */
        let manageGroupSelectedMembers = new Set();
        let manageGroupLoadGeneration = 0;
        /** @type {number | null} */
        let manageGroupLoadedId = null;
        /** @type {number | null} */
        let manageGroupRevision = null;

        async function openManageGroup({preserveInput = false} = {}) {
            if (!lifetime.current()) return;
            if (!preserveInput && element('chat-widget').dataset.chatView !== 'manage-group') {
                const thread = windows.get(activeKey);
                if (thread?.kind !== 'group') return;
                chatOtherId = thread.id; chatOtherKind = thread.kind; chatOtherName = thread.name;
            }
            showContactsPanel(); present('manage-group');
            const box = document.getElementById('chatw-managegroup');
            if (!box) return;
            ++chatOpenGeneration; ++newGroupFormGeneration;
            const currentView = lifetime.ticket();
            if (chatOtherKind !== 'group' || !chatOtherId) return;
            const groupId = chatOtherId;
            const generation = ++manageGroupLoadGeneration;
            manageGroupLoadedId = null;
            element('chat-users').style.display = 'none';
            hideOptional('chatw-newgroup');
            box.style.display = 'flex';
            element('chatw-back').style.display = '';
            element('chatw-title').textContent = t('chat.manageGroup');

            const nameInput = field('managegroup-name');
            const initialName = preserveInput ? nameInput.value : chatOtherName || '';
            nameInput.value = initialName;
            nameInput.disabled = !!chatCommands.get('manage-group:'+groupId);
            if (!nameInput.disabled) nameInput.focus({preventScroll:true});
            const saveButton = requireButton('[onclick="ScriptNekoEditor.actions.saveManageGroup()"]', box);
            saveButton.disabled = true;
            requireButton('#managegroup-delete-btn').disabled = true;
            const isCurrent = () => currentView() && generation === manageGroupLoadGeneration &&
                chatOtherKind === 'group' && chatOtherId === groupId &&
                box.style.display !== 'none' && chatWidgetOpen();
            const list = element('managegroup-member-list');
            list.innerHTML = `<p class="chat-empty">${esc(t('chat.loading'))}</p>`;
            try {
                const data = await projectApi('/chat/groups');
                if (!isCurrent()) return;
                const group = data.success ? (data.groups || []).find(g => g.id === groupId) : null;
                if (!group || !Array.isArray(group.members) || typeof group.revision !== 'number') { list.textContent = data.error || t('chat.groupUnavailable'); return; }
                // The form is editable while loading. Keep text already typed by the user.
                if (!preserveInput && nameInput.value === initialName) nameInput.value = group.name;
                const currentMemberIds = new Set(group.members.map(m => m.id));
                manageGroupSelectedMembers = new Set(currentMemberIds);
                manageGroupLoadedId = groupId;manageGroupRevision=group.revision;
                const command=chatCommands.get('manage-group:'+groupId);
                if(command?.method==='PATCH') {nameInput.value=command.body.name ?? '';manageGroupSelectedMembers=new Set(command.body.member_ids);}
                queueMicrotask(()=>{if (isCurrent()) chatFormBusy('chatw-managegroup',command);});
                saveButton.disabled = false;
                const memberOptions=new Map(chatUsersCache.map(user=>[user.id,user]));
                for(const member of group.members) memberOptions.set(member.id,member);
                list.innerHTML = [...memberOptions.values()].map(u => `
                    <label class="newgroup-member-row">
                        <input type="checkbox" value="${u.id}" ${u.id===group.created_by?'disabled':''} data-required-member="${u.id===group.created_by}" ${manageGroupSelectedMembers.has(u.id) ? 'checked' : ''}
                               >
                        <span>${esc(u.username)}</span>
                    </label>`).join('');
            } catch (e) {
                if (!isCurrent()) return;
                list.innerHTML = `<p class="chat-empty">${esc(t('common.error'))}</p>`;
            }
        }

        /** @param {import('../docs/editor-chat.d.ts').ChatMethod} method @param {Record<string, unknown>} body */
        async function manageGroupCommand(method,body) {
            if (!lifetime.current()) return;
            const currentView = lifetime.ticket();
            const target=chatOtherId,generation=manageGroupLoadGeneration;
            if(chatOtherKind!=='group' || target!==manageGroupLoadedId || manageGroupRevision === null) return;
            const key='manage-group:'+target;
            const saving=chatCommand(key,'/chat/groups/'+target,method,{...body,expected_revision:manageGroupRevision});
            chatFormBusy('chatw-managegroup',chatCommands.get(key));
            const result=await saving;
            if (!currentView()) return;
            if(generation===manageGroupLoadGeneration && target===chatOtherId) {
                chatFormBusy('chatw-managegroup',chatCommands.get(key));
                if(result?.success) { if (method === 'DELETE' && target) closeWindow(chatDraftKey('group', target)); chatShowList(true, false); }
                else if(result?.code==='conflict') {
                    const list=element('managegroup-member-list');
                    list.querySelector('.chat-reload')?.remove();
                    const retry=document.createElement('button');retry.className='chat-reload btn-editor';retry.textContent=t('chat.reloadGroup');retry.dataset.i18n='chat.reloadGroup';
                    retry.onclick=async()=>{
                        const current=lifetime.ticket(),command=chatCommands.get(key);
                        if(command && !await confirm(t('commands.discardConfirm')) || !current() || !samePendingCommand(key,command))return;
                        const discarded=chatCommands.get(key)?chatCommandClient.discard(key):{success:true};
                        if(discarded.success)openManageGroup();else toast(t('commands.storageBlocked'),'err');
                    };list.append(retry);
                }
            }
            if(result && !result.success)toast(result.error||t('chat.saveFailed'),'err');
        }
        async function saveManageGroup() {
            if (!lifetime.current()) return;
            const name=field('managegroup-name').value.trim();
            if (!name) {toast(t('chat.groupNameRequired'),'err');return;}
            await manageGroupCommand('PATCH',{name,member_ids:[...manageGroupSelectedMembers]});
        }
        async function deleteCurrentGroup() {
            if (!lifetime.current()) return;
            const target=chatOtherId,current=lifetime.ticket();
            if(chatOtherKind!=='group' || target!==manageGroupLoadedId || !await confirm(t('chat.deleteGroupConfirm')) || !current() || chatOtherKind!=='group' || chatOtherId!==target || manageGroupLoadedId!==target)return;
            await manageGroupCommand('DELETE',{});
        }


        const CHAT_EMOJIS = ['😀','😁','😂','🤣','😊','😍','😘','😉','😎','🤔','😐','😴','😢','😭','😡','😱','🥳','😅','🙄','😬','👍','👎','👏','🙏','🔥','❤️','🎉','✅','❌','👀','💪','🤝','🙌','💯','😇','🤗'];
        /** @param {Event} [event] @param {ChatWindow} [thread] */
        function toggleChatEmoji(event, thread = windows.get(activeKey)) {
            if (!thread || !lifetime.current()) return;
            event?.stopPropagation();
            if (!thread.emoji.dataset.filled) { thread.emoji.innerHTML = CHAT_EMOJIS.map(ch => `<button type="button" class="chatw-emoji" data-chat-emoji="${ch}">${ch}</button>`).join(''); thread.emoji.dataset.filled = '1'; }
            thread.emoji.hidden = !thread.emoji.hidden;
        }
        /** @param {string} ch @param {ChatWindow} [thread] */
        function insertChatEmoji(ch, thread = windows.get(activeKey)) {
            if (!thread || !lifetime.current() || thread.input.readOnly || !CHAT_EMOJIS.includes(ch)) return;
            const input = thread.input, start = input.selectionStart, end = input.selectionEnd;
            input.value = input.value.slice(0, start) + ch + input.value.slice(end); chatDrafts.set(thread.key, input.value);
            input.setSelectionRange(start + ch.length, start + ch.length); input.focus({preventScroll: true});
        }
        /** @param {Element} target */
        function targetWindow(target) { const key = target.closest('[data-chat-key]')?.getAttribute('data-chat-key'); return key ? windows.get(key) : undefined; }
        function mount() {
            if (mounted) return; mounted = true; lifetime.own(() => { mounted = false; });
            lifetime.own(releaseAudio);
            /** @param {Event} event */
            const audioGesture = event => { if (event.target instanceof Element && event.target.closest('#chat-widget,.sn-chat-window,#chat-bell')) unlockAudio(event); };
            lifetime.listen(document, 'pointerdown', audioGesture, true);
            lifetime.listen(document, 'keydown', audioGesture, true);
            lifetime.listen(document, 'i18n:changed', () => { paintHeading(); paintSoundButtons(); for (const thread of windows.values()) paintWindow(thread); if (chatWidgetOpen()) void loadChatUsers(); paintDock(); });
            if (viewWindow) lifetime.listen(viewWindow, 'resize', paintDock);
            lifetime.listen(document, 'visibilitychange', () => { for (const thread of windows.values()) if (thread.load?.ready) markChatRead(thread, chatReadBoundary(thread.load)); });
            const visibilityObserver = new MutationObserver(() => { for (const thread of windows.values()) if (thread.load?.ready) markChatRead(thread, chatReadBoundary(thread.load)); });
            visibilityObserver.observe(document.documentElement, {subtree: true, childList: true, attributes: true, attributeFilter: ['class','style','open','hidden','inert','aria-modal','aria-hidden']});
            lifetime.own(() => visibilityObserver.disconnect());
            lifetime.listen(document, 'click', event => { if (!(event.target instanceof Element)) return; for (const thread of windows.values()) if (!event.target.closest('.chat-input-row')) thread.emoji.hidden = true; });
            const dock = element('chat-dock');
            lifetime.listen(dock, 'focusin', event => { if (event.target instanceof Element) { const thread = targetWindow(event.target); if (thread) { activeKey = thread.key; for (const owner of windows.values()) owner.node.dataset.active = String(owner === thread); if (thread.load?.ready) markChatRead(thread, chatReadBoundary(thread.load)); } } });
            lifetime.listen(dock, 'scroll', event => { if (event.target instanceof Element) { const thread = targetWindow(event.target); if (thread?.load?.ready && event.target === thread.messages) markChatRead(thread, chatReadBoundary(thread.load)); } }, true);
            lifetime.listen(dock, 'input', event => { if (event.target instanceof HTMLTextAreaElement) { const thread = targetWindow(event.target); if (thread) chatDrafts.set(thread.key, thread.input.value); } });
            lifetime.listen(dock, 'keydown', event => {
                if (!(event instanceof KeyboardEvent) || !(event.target instanceof Element)) return;
                const thread = targetWindow(event.target); if (!thread) return;
                if (event.key === 'Escape') {
                    event.stopPropagation();
                    if (!thread.emoji.hidden) thread.emoji.hidden = true;
                    else {
                        closeWindow(thread.key);
                        const next = windows.get(activeKey), launcher = document.getElementById('chat-bell');
                        const target = next && windowVisible(next) ? next.input : launcher?.getClientRects().length ? launcher : document.getElementById('mobile-tools-toggle');
                        if (target instanceof HTMLElement) target.focus({preventScroll: true});
                    }
                }
                else if (event.target === thread.input && event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); void sendChatMessage(thread); }
            });
            lifetime.listen(dock, 'click', event => {
                if (!(event.target instanceof Element)) return;
                const thread = targetWindow(event.target); if (!thread) return;
                const reference = event.target.closest('[data-dialogue-ref]');
                if (reference instanceof HTMLElement && reference.dataset.dialogueRef) { navigateReference(reference.dataset.dialogueRef); return; }
                const emoji = event.target.closest('[data-chat-emoji]');
                if (emoji instanceof HTMLElement && emoji.dataset.chatEmoji) { insertChatEmoji(emoji.dataset.chatEmoji, thread); return; }
                const button = event.target.closest('[data-chat-action]'); if (!(button instanceof HTMLButtonElement)) return;
                activeKey = thread.key;
                switch (button.dataset.chatAction) {
                    case 'restore': void selectConversation(thread.kind, thread.id, thread.name); break;
                    case 'close': closeWindow(thread.key); break;
                    case 'minimize': thread.minimized = true; paintDock(); break;
                    case 'contacts': chatShowList(); break;
                    case 'manage': chatOtherId = thread.id; chatOtherKind = 'group'; chatOtherName = thread.name; void openManageGroup(); break;
                    case 'sound': toggleSound(event); break;
                    case 'send': void sendChatMessage(thread); break;
                    case 'emoji': toggleChatEmoji(event, thread); break;
                    case 'older': void loadOlder(thread, button); break;
                    case 'reload': void loadChatThread(thread); break;
                }
            });
            const contacts = element('chat-users');
            lifetime.listen(contacts, 'click', event => {
                if (!(event.target instanceof Element)) return;
                const button = event.target.closest('[data-chat-id]'); if (!(button instanceof HTMLElement)) return;
                const id = Number(button.dataset.chatId);
                if (button.dataset.chatKind === 'group') { const group = chatGroupsCache.find(row => row.id === id); if (group) void selectChatGroup(id, group.name); }
                else { const user = chatUsersCache.find(row => row.id === id); if (user) void selectChatUser(id, user.username); }
            });
            lifetime.listen(element('chat-widget'), 'keydown', event => { if (event instanceof KeyboardEvent && event.key === 'Escape') { event.stopPropagation(); closeChat(); } });
            lifetime.listen(element('chat-widget'), 'click', event => { if (event.target instanceof Element && event.target.closest('[data-chat-action="sound"]')) toggleSound(event); });
            /** @type {[string, () => Set<number>][]} */
            const memberLists = [['newgroup-member-list', () => newGroupSelectedMembers], ['managegroup-member-list', () => manageGroupSelectedMembers]];
            for (const [id, selected] of memberLists) { const list = document.getElementById(id); if (list) lifetime.listen(list, 'change', event => { if (!(event.target instanceof HTMLInputElement) || event.target.type !== 'checkbox' || event.target.disabled) return; const id = Number(event.target.value); if (event.target.checked) selected().add(id); else selected().delete(id); }); }
            if (document.getElementById('chat-badge')) { void loadChatUnread(); lifetime.interval(() => void loadChatUnread(), 30000); }
            paintHeading(); paintSoundButtons(); paintDock();
        }
        function onReconnect({capture = true} = {}) {
            if (!lifetime.current()) return;
            if (capture) captureChatDraft(); void loadChatUnread();
            soundQuiet = true;
            const current = lifetime.ticket(), generation = ++reconnectGeneration, refreshes = [loadChatUsers()];
            for (const thread of windows.values()) { ++thread.readGeneration; thread.reading = false; refreshes.push(loadChatThread(thread)); }
            void Promise.allSettled(refreshes).then(() => { if (current() && generation === reconnectGeneration) soundQuiet = false; });
        }
        function invalidateView() {
            captureChatDraft(); ++chatUnreadGeneration; ++chatContactsGeneration; ++manageGroupLoadGeneration; ++chatOpenGeneration; ++reconnectGeneration;
            soundQuiet = true;
            for (const thread of windows.values()) { thread.load = null; ++thread.readGeneration; thread.reading = false; }
        }
        return Object.freeze({start: mount, open: openChat, close: closeChat, closeActive, showList: chatShowList,
            selectUser: selectChatUser, selectGroup: selectChatGroup, send: sendChatMessage,
            newGroup: openNewGroupForm, createGroup: submitNewGroup, manageGroup: openManageGroup,
            saveGroup: saveManageGroup, deleteGroup: deleteCurrentGroup, toggleEmoji: toggleChatEmoji,
            insertEmoji: insertChatEmoji, onReconnect,
            /** @param {unknown} data */
            onDirectMessage(data) {
                if (!lifetime.current() || !record(data) || !message(data.message) || typeof data.from_user_id !== 'number') return;
                playMessageSound(chatDraftKey('user', data.from_user_id), data.message);
                const thread = windows.get(chatDraftKey('user', data.from_user_id)); if (thread) receiveChatMessage(thread, data.message);
                if (chatWidgetOpen()) void loadChatUsers(); void loadChatUnread();
            },
            /** @param {unknown} data */
            onGroupMessage(data) {
                if (!lifetime.current() || !record(data) || !message(data.message) || typeof data.group_id !== 'number') return;
                playMessageSound(chatDraftKey('group', data.group_id), data.message);
                const thread = windows.get(chatDraftKey('group', data.group_id)); if (thread) receiveChatMessage(thread, data.message);
                if (chatWidgetOpen()) void loadChatUsers(); void loadChatUnread();
            },
            onGroupCreated() { if (lifetime.current() && chatWidgetOpen()) void loadChatUsers(); },
            /** @param {unknown} data */
            onGroupRemoved(data) {
                if (!lifetime.current() || !record(data) || typeof data.id !== 'number') return;
                closeWindow(chatDraftKey('group', data.id)); if (chatOtherKind === 'group' && chatOtherId === data.id) chatShowList();
                else if (chatWidgetOpen()) void loadChatUsers();
            },
            /** @param {unknown} data */
            async onGroupRenamed(data) {
                if (!lifetime.current() || !record(data)) return;
                const current = lifetime.ticket(); await loadChatUsers(); if (!current()) return;
                const group = chatGroupsCache.find(row => row.id === data.id); if (!group) return;
                const thread = windows.get(chatDraftKey('group', group.id)); if (thread) { thread.name = group.name; paintWindow(thread); paintDock(); }
                if (chatOtherKind === 'group' && chatOtherId === group.id) chatOtherName = group.name;
            },
            /** @param {unknown} data */
            onAccountStatus(data) { if (!lifetime.current() || !record(data) || typeof data.online !== 'boolean') return; const user = chatUsersCache.find(row => row.id === data.user_id); if (user) user.online = data.online; if (chatWidgetOpen()) void loadChatUsers(); },
            suspend() { invalidateView(); lifetime.suspend(); },
            resume() {
                lifetime.resume();
                for (const thread of windows.values()) thread.input.value = chatCommands.get(thread.key)?.body.body ?? chatDrafts.get(thread.key) ?? '';
                mount(); onReconnect({capture: false});
                if (chatWidgetOpen() && chatOtherKind === 'group' && manageGroupLoadedId === null && document.getElementById('chatw-managegroup')?.style.display === 'flex') void openManageGroup({preserveInput: true});
                const current = lifetime.ticket(), createGeneration = newGroupFormGeneration, manageGeneration = manageGroupLoadGeneration;
                for (const [attempt, key] of inFlight) void attempt.then(result => {
                    if (!current()) return;
                    if (key === chatCreateGroupKey() && createGeneration === newGroupFormGeneration && document.getElementById('chatw-newgroup')?.style.display === 'flex') { if (result?.success) chatShowList(); else chatFormBusy('chatw-newgroup', chatCommands.get(key)); }
                    else if (key === 'manage-group:' + chatOtherId && manageGeneration === manageGroupLoadGeneration && document.getElementById('chatw-managegroup')?.style.display === 'flex') { if (result?.success) chatShowList(); else chatFormBusy('chatw-managegroup', chatCommands.get(key)); }
                });
                if (inFlight.size) void Promise.allSettled([...inFlight.keys()]).then(() => { if (current()) { for (const thread of windows.values()) { const body = chatCommands.get(thread.key)?.body.body; if (body !== undefined) thread.input.value = body; else if (!chatDrafts.has(thread.key)) thread.input.value = ''; } onReconnect({capture: false}); } });
            },
            dispose() { invalidateView(); lifetime.dispose(); for (const thread of windows.values()) thread.node.remove(); windows.clear(); windowOrder = []; element('chat-dock').replaceChildren(); element('chat-widget').style.display = 'none'; }
        });
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorChat: api});
})(globalThis);
