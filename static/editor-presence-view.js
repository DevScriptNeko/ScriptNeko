/* Presence rendering owns its menu, listeners and transient effects, never the socket. */
(function (root) {
    'use strict';
    /** @typedef {import('../docs/editor-realtime.d.ts').Participant} Participant */
    /** @typedef {import('../docs/editor-runtime.d.ts').PresenceViewPorts} Ports */

    /** @param {Ports} ports */
    function create(ports) {
        const {document, window, t, esc, toast} = ports;
        const lifetime = ports.createLifetime();
        /** @type {ReadonlyArray<Readonly<Participant>>} */
        let users = [];
        /** @type {string | null} */
        let self = null;
        /** @type {Readonly<Participant> | null} */
        let menuTarget = null;
        let mounted = false;
        const aiName = (/** @type {Readonly<Participant>} */ user) => user.kind === 'ai' ? 'AI · '+t('aiTeam.role.'+user.role) : user.name;
        const avatarId = (/** @type {string} */ id) => 'presence-avatar-' + encodeURIComponent(id);
        const initials = (/** @type {string} */ name) => {
            const clean = name.replace(/^Guest-/, 'Guest ');
            const parts = clean.trim().split(/\s+/).filter(Boolean);
            return parts.length >= 2 ? (parts[0][0] + parts[1][0]).toUpperCase() : clean.slice(0, 2).toUpperCase();
        };

        function renderAvatars() {
            const wrap = document.getElementById('presence-avatars');
            if (!wrap) return;
            const focused = wrap.contains(document.activeElement) ? document.activeElement?.id : null;
            const max = 3;
            // The account control already identifies us; this strip represents peers.
            const peers = users.filter(user => user.participant_id !== self);
            for (const [index, user] of peers.slice(0, max).entries()) {
                const isSelf = user.participant_id === self;
                const clickable = ports.loggedIn && !isSelf && user.kind !== 'ai';
                // A peer can change files between pointer down and click.
                // Keep that same control attached, but never retarget a press
                // to a different participant who took the same slot.
                const current = wrap.children[index];
                const avatar = clickable && current instanceof window.HTMLElement && current.id === avatarId(user.participant_id)
                    ? current : document.createElement('div');
                avatar.className = 'presence-avatar' + (user.kind === 'ai' ? ' presence-avatar-ai' : '') + (isSelf ? ' presence-avatar-self' : '') + (clickable ? ' presence-avatar-clickable' : '');
                avatar.style.background = user.color;
                avatar.title = isSelf ? user.name + t('presence.you') : aiName(user);
                if(user.kind === 'ai'){avatar.setAttribute('role','img');avatar.setAttribute('aria-label',aiName(user));avatar.append(ScriptNekoAiRoleAvatar.create(document,user.role||'coordinator'));}
                else if (avatar.textContent !== initials(user.name)) avatar.textContent = initials(user.name);
                if (clickable) {
                    avatar.id = avatarId(user.participant_id);
                    avatar.setAttribute('role', 'button'); avatar.tabIndex = 0;
                    avatar.setAttribute('aria-label', user.name);
                    avatar.setAttribute('aria-controls', 'presence-menu');
                    avatar.setAttribute('aria-haspopup', 'dialog');
                    avatar.setAttribute('aria-expanded', String(menuTarget?.participant_id === user.participant_id));
                }
                if (!current) wrap.append(avatar);
                else if (current !== avatar) current.replaceWith(avatar);
            }
            while (wrap.children.length > Math.min(peers.length, max)) wrap.lastElementChild?.remove();
            if (peers.length > max) {
                const more = document.createElement('div');
                more.className = 'presence-avatar presence-avatar-more';
                more.title = peers.slice(max).map(aiName).join(', ');
                more.textContent = '+' + (peers.length - max); wrap.append(more);
            }
            if (focused) document.getElementById(focused)?.focus({preventScroll: true});
        }

        function files() {
            if (!lifetime.current()) return;
            /** @type {Map<string, Readonly<Participant>[]>} */
            const byFile = new Map();
            for (const user of users) {
                // Only our own location is already known before the next server
                // snapshot. Other participants keep their confirmed locations.
                const fileKey = user.participant_id === self ? ports.fileKey() : user.file_key;
                if (!fileKey) continue;
                const fileUsers = byFile.get(fileKey) || [];
                fileUsers.push(user); byFile.set(fileKey, fileUsers);
            }
            for (const row of document.querySelectorAll('.file-item[data-file-key]')) {
                const dots = row.querySelector('.fl-presence');
                if (!dots) continue;
                const here = byFile.get(row.getAttribute('data-file-key') || '') || [];
                const first = here.slice(0, 3).map(user => `<span class="fl-presence-dot${user.kind==='ai'?' fl-presence-dot-ai':''}" style="background:${user.color}" title="${esc(aiName(user))}">${user.kind==='ai'?'AI':''}</span>`).join('');
                const rest = here.slice(3);
                const html = first + (rest.length ? `<span class="fl-presence-more" title="${esc(rest.map(aiName).join(', '))}">+${rest.length}</span>` : '');
                if (dots.innerHTML !== html) dots.innerHTML = html;
            }
        }

        function entry() {
            if (!lifetime.current()) return;
            const badge = document.getElementById('entry-editing-badge');
            if (!badge) return;
            const entryId = ports.entryId();
            const others = entryId === null ? [] : users.filter(user => (user.entry_id === entryId || user.kind==='ai'&&user.entry_ids?.includes(entryId)) && user.participant_id !== self);
            if (!others.length) { badge.style.display = 'none'; return; }
            const humans=others.filter(user=>user.kind!=='ai'),agents=others.filter(user=>user.kind==='ai');
            badge.replaceChildren();
            if(humans.length){const dot=document.createElement('span');dot.className='eeb-dot';dot.style.background=humans[0].color;badge.append(dot,document.createTextNode(t('editor.currentlyEditing')+' '+humans.map(aiName).join(', ')));}
            for(const user of agents){const active=document.createElement('span');active.className='eeb-ai-agent';active.append(ScriptNekoAiRoleAvatar.create(document,user.role||'coordinator'),document.createTextNode(aiName(user)+' · '+t((user.entry_ids?.length||0)>1?'aiTeam.presence.batch':'aiTeam.presence.dialogue')));badge.append(active);}
            badge.title = others.map(aiName).join(', '); badge.style.display = 'inline-flex';
        }

        /** @param {boolean} [restoreFocus] */
        function close(restoreFocus = true) {
            const menu = document.getElementById('presence-menu');
            const trigger = menuTarget && document.getElementById(avatarId(menuTarget.participant_id));
            const hadFocus = menu?.contains(document.activeElement);
            if (menu) menu.style.display = 'none';
            trigger?.setAttribute('aria-expanded', 'false'); menuTarget = null;
            if (restoreFocus && hadFocus) trigger?.focus({preventScroll: true});
        }

        /** @param {Event} event @param {HTMLElement} control @param {Readonly<Participant>} user */
        function open(event, control, user) {
            event.stopPropagation(); close(false);
            const menu = document.getElementById('presence-menu');
            if (!menu) return;
            menuTarget = user; control.setAttribute('aria-expanded', 'true');
            const name=document.getElementById('presence-menu-name'),location=document.getElementById('presence-menu-location');
            if(name)name.textContent=user.name;
            if(location){location.textContent=user.file_key || '';location.hidden=!user.file_key;}

            menu.setAttribute('role', 'dialog'); menu.setAttribute('aria-label', user.name);
            const chat = document.getElementById('presence-menu-chat');
            if (chat) chat.style.display = user.user_id ? '' : 'none';
            const rect = control.getBoundingClientRect(); menu.style.display = 'block';
            menu.style.left = Math.max(4, Math.min(rect.left, window.innerWidth - (menu.offsetWidth || 170) - 4)) + 'px';
            menu.style.top = Math.max(8,Math.min(rect.bottom + 6,window.innerHeight-menu.offsetHeight-8)) + 'px';
            if (!control.closest('[aria-modal="true"]')) menu.querySelector('button')?.focus({preventScroll: true});
        }

        function mount() {
            if (mounted) return;
            mounted = true; lifetime.own(() => { mounted = false; });
            lifetime.listen(document,'i18n:changed',()=>{renderAvatars();files();entry();});
            const wrap = document.getElementById('presence-avatars');
            if (wrap) {
                lifetime.listen(wrap, 'click', event => {
                    const target = event.target;
                    if (!(target instanceof window.Element)) return;
                    const control = target.closest('.presence-avatar-clickable');
                    if (!(control instanceof window.HTMLElement) || !wrap.contains(control)) return;
                    const user = users.find(item => avatarId(item.participant_id) === control.id);
                    if (user) open(event, control, user);
                });
                lifetime.listen(wrap, 'keydown', event => {
                    if (!(event instanceof window.KeyboardEvent) || !['Enter', ' '].includes(event.key)) return;
                    const target = event.target;
                    if (!(target instanceof window.HTMLElement) || !target.matches('.presence-avatar-clickable')) return;
                    event.preventDefault(); event.stopPropagation(); target.click();
                });
            }
            const menu = document.getElementById('presence-menu');
            lifetime.listen(window,'resize',()=>{
                if(!menuTarget || !menu || menu.style.display==='none')return;
                menu.style.left=Math.max(8,Math.min(parseFloat(menu.style.left)||8,window.innerWidth-menu.offsetWidth-8))+'px';
                menu.style.top=Math.max(8,Math.min(parseFloat(menu.style.top)||8,window.innerHeight-menu.offsetHeight-8))+'px';
            });
            if (menu) lifetime.listen(menu, 'keydown', event => {
                if (event instanceof window.KeyboardEvent && event.key === 'Escape') {
                    event.preventDefault(); event.stopPropagation(); close();
                }
            });
            lifetime.listen(document, 'click', event => {
                if (event.target instanceof window.Node && menu?.style.display !== 'none' && !menu?.contains(event.target)) close();
            });
        }

        async function wave() {
            if (!lifetime.current()) return;
            const target = menuTarget; close();
            if (!target) return;
            if (!ports.connected()) { toast(t('presence.disconnected'), 'err'); return; }
            const current = lifetime.ticket();
            const sent = await ports.wave(target.participant_id);
            if (!current()) return;
            if (sent) toast(t('presence.waveSent').replace('{name}', target.name), 'ok');
            else toast(t('presence.waveFailed'), 'err');
        }

        function chat() {
            if (!lifetime.current()) return;
            const target = menuTarget; close(false);
            if (target?.user_id) void ports.openChat(target.user_id, target.name);
        }

        /** @param {string} name */
        function animate(name) {
            if (!lifetime.current()) return;
            const layer = document.getElementById('wave-fx-layer');
            if (layer) for (let index = 0; index < 5; ++index) lifetime.timeout(() => {
                const span = document.createElement('span'); span.textContent = '👋'; span.className = 'wave-fly-emoji';
                span.style.right = (16 + Math.random() * 50) + 'px';
                span.style.fontSize = (26 + Math.random() * 18) + 'px';
                span.style.animationDuration = (1.8 + Math.random() * 0.7) + 's'; layer.append(span);
                const remove = lifetime.own(() => span.remove());
                const unlisten = lifetime.listen(span, 'animationend', () => { unlisten(); remove(); }, {once: true});
                lifetime.timeout(() => { unlisten(); remove(); }, 3000);
            }, index * 130);
            toast(t('presence.waveReceived').replace('{name}', name), 'ok');
        }

        mount();
        return Object.freeze({files, entry, close, wave, chat, animate,
            /** @param {ReadonlyArray<Readonly<Participant>>} snapshot @param {string | null} participantId */
            update(snapshot, participantId) {
                if (!lifetime.current()) return;
                users = snapshot; self = participantId;
                if (menuTarget && !users.some(user => user.participant_id === menuTarget?.participant_id)) close();
                renderAvatars(); files(); entry();
            },
            suspend() { close(false); lifetime.suspend(); },
            resume() { lifetime.resume(); mount(); },
            dispose() { close(false); lifetime.dispose(); }});
    }
    const api = Object.freeze({create});
    if (typeof module !== 'undefined') module.exports = api;
    else Object.assign(root, {ScriptNekoEditorPresenceView: api});
})(globalThis);
