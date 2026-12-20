/* Link management shares the editor's lifecycle and the canonical link client. */
(function(root) {
    'use strict';
    /** @param {import('../docs/project-link-settings.d.ts').SharingPorts} ports */
    function create(ports) {
        const {document,window,t,client,projectId} = ports, life = ports.createLifetime();
        const card = document.getElementById('project-link-card');
        /** @type {Readonly<import('../docs/project-link-client.d.ts').ProjectLinkState>|null} */ let snapshot = null;
        /** @type {Readonly<import('../docs/project-link-client.d.ts').CreatedProjectLink>|null} */ let acknowledgement = null;
        /** @type {AbortController|null} */ let reading = null;
        let opened = false, generation = 0, pending = false, bound = false, targetOrigin = window.location.origin;
        /** @param {string} id */ const node = id => document.getElementById(id);
        /** @param {string} id */ const input = id => /** @type {HTMLInputElement} */ (node(id));
        function clearSecret() {acknowledgement = null; if (node('project-link-value')) input('project-link-value').value = ''; node('project-link-result')?.setAttribute('hidden','');}
        function busy() {
            if (!card || !life.current()) return;
            card.setAttribute('aria-busy',String(pending || !!reading));
            card.querySelectorAll('button,select').forEach(element => {
                if (element instanceof window.HTMLButtonElement || element instanceof window.HTMLSelectElement) {
                    element.disabled = pending || !!reading || (!snapshot && element.id !== 'project-link-reload');
                }
            });
        }
        /** @param {string} value */ function message(value) {const status=node('project-link-status');if(status)status.textContent=value;}
        function render() {
            if (!snapshot || !card || !life.current() || !opened) return;
            const create = node('project-link-create'), revoke = node('project-link-revoke');
            if (create) {const key=snapshot.expires_at ? 'v3.sharing.rotate' : 'v3.sharing.create';create.textContent=t(key);create.setAttribute('data-i18n',key);}
            if (revoke) revoke.hidden = !snapshot.expires_at;
            const date = snapshot.expires_at ? new Intl.DateTimeFormat(document.documentElement.lang || 'en',{dateStyle:'medium',timeStyle:'short'}).format(new Date(snapshot.expires_at)) : '';
            message(snapshot.enabled ? ports.format('v3.sharing.active',{date}) : t(snapshot.expires_at ? 'v3.sharing.expired' : 'v3.sharing.disabled'));
            const field = node('project-link-value');
            if (acknowledgement && field instanceof window.HTMLInputElement) {
                try {field.value = client.url(acknowledgement,targetOrigin);node('project-link-result')?.removeAttribute('hidden');}
                catch (error) {message(error instanceof Error ? error.message : t('common.networkError'));}
            }
            busy();
        }
        async function refresh() {
            if (!card || !life.current() || !opened || pending) return;
            reading?.abort();
            const controller = new window.AbortController(), owner = ++generation, current = life.ticket();
            reading = controller; busy();
            try {
                const result = await life.read(signal=>client.read(projectId,{signal}),controller);
                if (!current() || !opened || owner !== generation) return;
                if (acknowledgement && result.revision !== acknowledgement.revision) clearSecret();
                snapshot = result; render();
            } catch (error) {
                if (current() && opened && owner === generation && !controller.signal.aborted) {
                    snapshot = null; message(error instanceof Error ? error.message : t('common.networkError'));
                }
            } finally {if (reading === controller) {reading = null;busy();}}
        }
        /** @param {'create'|'revoke'} action */ async function mutate(action) {
            if (!snapshot || !card || !life.current() || !opened || pending || reading) return;
            const before = snapshot, current = life.ticket(), owner = generation;
            pending = true; busy();
            try {
                if (before.expires_at && !await ports.confirm(t(action === 'create' ? 'v3.sharing.rotateConfirm' : 'v3.sharing.revokeConfirm'))) return;
                if (!current() || !opened || owner !== generation) return;
                clearSecret(); message(t('common.loading'));
                if (action === 'create') {
                    const days = Number(/** @type {HTMLSelectElement} */ (node('project-link-days')).value);
                    if (days !== 7 && days !== 30 && days !== 90) return;
                    const created = await client.create(projectId,before.revision,days);
                    if (current() && opened && owner === generation) {snapshot = created;acknowledgement = created;render();}
                } else {
                    const revoked = await client.revoke(projectId,before.revision);
                    if (current() && opened && owner === generation) {snapshot = revoked;render();message(t('v3.sharing.revoked'));}
                }
                ports.policyChanged();
            } catch (error) {
                // Reload is read-only. A replacement requires a new explicit command.
                snapshot = null;
                if (current() && opened && owner === generation) message(error instanceof Error ? error.message : t('common.networkError'));
            } finally {pending = false; if (current() && opened) busy();}
        }
        async function copy() {
            if (!life.current() || !opened || !acknowledgement) return;
            const field = input('project-link-value'), current = life.ticket();
            try {await window.navigator.clipboard.writeText(field.value);}
            catch {if (current() && opened) {field.focus();field.select();document.execCommand('copy');}}
        }
        function start() {
            if (!card || !life.current() || bound) return;
            bound = true; life.own(()=>{bound=false;});
            for (const [id,action] of /** @type {Array<[string,()=>void]>} */ ([['project-link-create',()=>void mutate('create')],['project-link-revoke',()=>void mutate('revoke')],['project-link-reload',()=>void refresh()],['project-link-copy',()=>void copy()]])) {
                const button = node(id); if (button) life.listen(button,'click',action);
            }
        }
        /** @param {{status:string,url?:string|null}} state */
        function tunnelChanged(state) {
            targetOrigin = window.location.origin;
            if (state.status === 'running' && state.url) {
                try {
                    const parsed = new URL(state.url);
                    if (parsed.protocol === 'https:' && /^[a-z0-9-]+\.trycloudflare\.com$/.test(parsed.hostname)
                        && !parsed.port && !parsed.username && !parsed.password && parsed.pathname === '/' && !parsed.search && !parsed.hash) targetOrigin = parsed.origin;
                } catch { /* An invalid plugin address cannot replace the host origin. */ }
            }
            render();
        }
        function open() {if (!card) return;opened = true;start();void refresh();}
        function close() {opened = false;++generation;reading?.abort();reading = null;snapshot = null;clearSecret();}
        function suspend() {++generation;reading?.abort();reading = null;clearSecret();life.suspend();}
        function resume() {life.resume();start();if(opened)void refresh();}
        function dispose() {close();life.dispose();}
        return Object.freeze({start,open,close,refresh,tunnelChanged,suspend,resume,dispose});
    }
    Object.assign(root,{ScriptNekoProjectLinkSettings:Object.freeze({create})});
})(globalThis);
