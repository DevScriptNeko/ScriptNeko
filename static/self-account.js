/* Own-account UI. Secrets are transient; only GET may resolve an uncertain write. */
(() => {
    let dialog, form, status, retry, login, submit, view, pending = false, opener;
    const t = key => window.I18N.t('account.' + key);
    const current = token => view === token && dialog.open;
    function message(key) { status.textContent = t(key); }
    function lock(value) {
        form.querySelector('fieldset').disabled = value;
        submit.disabled = value;
        form.setAttribute('aria-busy', String(pending));
    }
    function signedOut(key = 'signInRequired') {
        lock(true); retry.hidden = true; login.hidden = false; message(key);
    }
    async function read(token, uncertain = false) {
        lock(true); retry.hidden = true; login.hidden = true; message('loading');
        try {
            const account = await scriptNekoApi.request('/api/v1/account');
            if (!current(token)) return;
            if (!Number.isInteger(account?.id) || typeof account.username !== 'string') throw new Error('Invalid account');
            if (token.id !== undefined && token.id !== account.id) { signedOut(); return; }
            token.id = account.id;
            form.elements.username.value = account.username;
            lock(false); message(uncertain ? 'uncertainActive' : 'hint');
        } catch (error) {
            if (!current(token)) return;
            if (error.status === 401) signedOut(uncertain ? 'uncertainSignedOut' : 'signInRequired');
            else { message('readFailed'); retry.hidden = false; }
        }
    }
    function build() {
        dialog = document.createElement('dialog');
        dialog.id = 'self-account-dialog'; dialog.className = 'self-account-dialog';
        dialog.setAttribute('aria-labelledby', 'self-account-title');
        dialog.innerHTML = `<header><h2 id="self-account-title" data-account-text="title"></h2>
            <button type="button" class="sn-account-dialog-close" data-account-close data-account-label="close"><svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg></button></header>
            <form id="self-account-form">
                <input type="text" name="username" autocomplete="username" hidden>
                <fieldset disabled>
                    <label for="self-current" data-account-text="current"></label>
                    <input id="self-current" name="current_password" type="password" autocomplete="current-password" required maxlength="1024">
                    <label for="self-new" data-account-text="new"></label>
                    <input id="self-new" aria-describedby="self-account-status" name="new_password" type="password" autocomplete="new-password" required minlength="15" maxlength="1024">
                    <p id="self-account-status" role="status" aria-live="polite"></p>
                    <label for="self-confirm" data-account-text="confirm"></label>
                    <input id="self-confirm" name="confirmation" type="password" autocomplete="new-password" required minlength="15" maxlength="1024">
                </fieldset>
                <footer><button type="button" class="sn-account-cancel" data-account-close data-account-text="close"></button><button type="submit" data-account-text="save" disabled></button>
                    <button type="button" data-account-retry data-account-text="check" hidden></button>
                    <a href="/login" data-account-login data-account-text="signIn" hidden></a></footer>
            </form>`;
        document.body.append(dialog);
        form = dialog.querySelector('form'); status = dialog.querySelector('[role=status]');
        retry = dialog.querySelector('[data-account-retry]'); login = dialog.querySelector('[data-account-login]');
        submit = form.querySelector('[type=submit]');
        dialog.querySelectorAll('[data-account-close]').forEach(button => button.onclick = () => dialog.close());
        dialog.addEventListener('close', () => {
            if (dialog.open) return;
            view = null; form.reset();
            const alternatives = opener?.dataset.accountReturnFocus;
            const target = [opener, ...(alternatives ? document.querySelectorAll(alternatives) : [])]
                .find(element => element?.getClientRects().length);
            target?.focus({preventScroll:true});
        });
        retry.onclick = () => read(view, true);
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (pending || submit.disabled || !view || !form.reportValidity()) return;
            if (form.elements.new_password.value !== form.elements.confirmation.value) {
                message('mismatch'); form.elements.confirmation.focus(); return;
            }
            const token = view;
            const json = {current_password:form.elements.current_password.value, new_password:form.elements.new_password.value};
            pending = true; lock(true); message('saving');
            form.querySelectorAll('[type=password]').forEach(input => input.value = '');
            try {
                const result = await scriptNekoApi.request('/api/v1/account/password', {json});
                if (!current(token)) return;
                if (result?.success !== true || result.requires_login !== true) { await read(token, true); return; }
                signedOut('saved');
            } catch (error) {
                if (!current(token)) return;
                if (error.uncertain) await read(token, true);
                else if (error.status === 401) signedOut();
                else { lock(false); message(error.status === 403 ? 'rejected' : error.status === 429 ? 'rateLimit' : 'failed'); }
            } finally {
                json.current_password = ''; json.new_password = ''; pending = false;
                form.setAttribute('aria-busy', 'false');
                // A new opening never inherits an older command's feedback or fields.
                if (view && view !== token && dialog.open) void read(view, true);
            }
        });
    }
    document.addEventListener('click', async event => {
        const button = event.target.closest('[data-account-open]');
        if (!button) return;
        event.preventDefault();
        if (!dialog) build();
        if (dialog.open) return;
        opener = button;
        const accountMenu=button.closest('.v3-account-menu');
        if (accountMenu) {accountMenu.open=false;opener=accountMenu.querySelector('summary');}
        // Release the editor's custom mobile sheet before entering the native top layer.
        window.closeUserMenu?.();
        button.closest('[data-ui-slot="project-tools"]')?.querySelector('[data-mobile-close]')?.click();
        await Promise.resolve();
        form.reset();
        dialog.querySelectorAll('[data-account-text]').forEach(el => el.textContent = t(el.dataset.accountText));
        dialog.querySelectorAll('[data-account-label]').forEach(el => el.setAttribute('aria-label',t(el.dataset.accountLabel)));
        const token = {}; view = token;
        lock(true); retry.hidden = true; login.hidden = true;
        dialog.showModal();
        if (pending) message('saving'); else void read(token);
    });
})();
