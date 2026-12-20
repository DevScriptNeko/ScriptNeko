/* Browser session commands. Passwords stay in the form and are never retried. */
(() => {
    document.addEventListener('submit', async event => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement) || !form.matches('[data-session-command]')) return;
        event.preventDefault();
        if (form.dataset.pending === 'true') return;
        form.dataset.pending = 'true';
        const button = form.querySelector('button[type=submit]');
        const login = form.dataset.sessionCommand === 'login';
        let feedback = form.querySelector('[role=alert]');
        if (!feedback) {
            feedback = document.createElement('p'); feedback.role = 'alert'; feedback.className = 'error-msg';
            form.insertBefore(feedback, button);
        }
        feedback.removeAttribute('data-i18n');
        feedback.textContent = '';
        if (button) button.disabled = true;
        const fields = new FormData(form);
        const json = login ? {username: fields.get('username'), password: fields.get('password'),
            challenges: Object.fromEntries([...fields].filter(([key]) => key.startsWith('challenge_'))
                .map(([key,value]) => [key.slice(10),value])), next: fields.get('next')} : {};
        try {
            const result = await scriptNekoApi.request(form.action, {json});
            if (result?.success !== true || typeof result.redirect !== 'string' ||
                !result.redirect.startsWith('/') || result.redirect.startsWith('//') || result.redirect.includes('\\')) {
                throw new Error(I18N.t('session.invalidResponse'));
            }
            if (login) {
                const state = await scriptNekoApi.request('/api/v1/session');
                if (state?.authenticated !== true) {
                    location.assign('/login');
                    return;
                }
            }
            location.assign(result.redirect);
        } catch (error) {
            const key = error.uncertain ? 'session.interrupted'
                : login && error.code === 'unauthenticated' ? 'login.invalidCredentials' : null;
            if (key) feedback.setAttribute('data-i18n', key);
            feedback.textContent = key ? I18N.t(key) : error.message;
        } finally {
            // Never retain the secret following a completed or uncertain command.
            if (login) form.querySelector('[name=password]').value = '';
            form.dataset.pending = 'false';
            if (button) button.disabled = false;
        }
    });
})();
