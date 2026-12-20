(() => {
    'use strict';
    // This first blocking head script runs before themes and challenge plugins.
    // Capabilities never enter redirects, query strings, bootstrap or storage.
    let acceptFragment = null;
    function consumeFragment() {
        const fragment = window.location.hash;
        if (!fragment) return {present: false, token: null};
        const match = /^#token=([A-Za-z0-9_-]{43})$/.exec(fragment);
        try {
            history.replaceState(history.state, '', location.pathname + location.search);
        } catch {
            location.replace(location.pathname + location.search);
            return {present: true, token: null, failed: true};
        }
        return {present: true, token: match ? match[1] : null};
    }
    let initialFragment = consumeFragment();
    if (initialFragment.failed) return;
    // Pasting a replacement link on the same /access page is hash-only browser
    // navigation. Strip it immediately, including while an older POST is pending.
    window.addEventListener('hashchange', event => {
        const fragment = consumeFragment();
        // HashChangeEvent.newURL also contains the original secret: do not hand
        // this credential-bearing event to later theme/plugin event listeners.
        if (fragment.present) event.stopImmediatePropagation();
        if (fragment.failed || !fragment.present) return;
        if (acceptFragment) acceptFragment(fragment);
        else initialFragment = fragment;
    }, {capture: true});

    function initialize() {
        const {editorUrl, loginUrl, projectId, destination} = JSON.parse(document.getElementById('page-bootstrap').textContent);
        const form = document.getElementById('access-form');
        const button = document.getElementById('submit-btn');
        const error = document.getElementById('error-msg');
        const status = document.getElementById('access-status');
        let pending = false;
        let intent = 0;
        let nextToken = null;

        function fail(key, message) {
            if (message) error.removeAttribute('data-i18n');
            else error.setAttribute('data-i18n', key);
            error.textContent = message || t(key);
            error.classList.add('show');
        }

        async function enter(body, isLink = false, version = intent) {
            if (pending) return false;
            pending = true;
            error.classList.remove('show');
            status.hidden = false;
            if (button) button.disabled = true;
            if (form) form.setAttribute('aria-busy', 'true');
            let navigating = false;
            try {
                const result = await window.scriptNekoApi.result(`/api/v1/projects/${encodeURIComponent(projectId)}/guest-session`, {json: body});
                if (version !== intent) {
                    // A replacement link owns navigation now. Finish this request
                    // before the next exchange so an old Set-Cookie cannot win.
                } else if (result.success === true && result.project_id === projectId) {
                    window.location.assign(editorUrl);
                    navigating = true;
                } else {
                    if (result.uncertain || ['network_error', 'timeout', 'aborted'].includes(result.code)) fail('session.interrupted');
                    else if (isLink) fail('guest.linkFailed');
                    else if (result.code === 'unauthenticated') fail('guest.invalidPassword');
                    else fail('guest.failed', result.error);
                }
            } catch {
                if (version === intent) fail(isLink ? 'guest.linkFailed' : 'guest.failed');
            } finally {
                // No automatic retries and no secret survives the attempt.
                if (isLink) body.token = null;
                if (!navigating) {
                    pending = false;
                    status.hidden = true;
                    if (button) button.disabled = false;
                    if (form) form.setAttribute('aria-busy', 'false');
                    document.dispatchEvent(new Event('scriptneko:challenge-reset'));
                    if (nextToken) {
                        const credential = nextToken;
                        nextToken = null;
                        void enter({token: credential}, true, intent);
                    }
                }
            }
            return navigating;
        }

        if (form) form.addEventListener('submit', async event => {
            event.preventDefault();
            if (pending) return;
            const heldFocus = document.activeElement === button;
            if (heldFocus) { form.tabIndex = -1; form.focus(); }
            const challenge_tokens = Object.fromEntries([...new FormData(form)]
                .filter(([key]) => key.startsWith('challenge_'))
                .map(([key, value]) => [key.slice(10), value]));
            const navigating = await enter({password: document.getElementById('password-input').value, challenge_tokens});
            if (!navigating && heldFocus && document.activeElement === form) button.focus();
        });

        acceptFragment = fragment => {
            intent += 1;
            nextToken = fragment.token;
            if (!nextToken) fail('guest.linkFailed');
            else if (!pending) {
                const credential = nextToken;
                nextToken = null;
                void enter({token: credential}, true, intent);
            }
        };
        const fragment = initialFragment;
        initialFragment = null;
        if (fragment.present) {
            acceptFragment(fragment);
        } else if (destination === 'editor') {
            window.location.replace(editorUrl);
        } else if (destination === 'login') {
            window.location.replace(loginUrl);
        } else if (form) {
            // Localization hides the body during startup, which can suppress native autofocus.
            const root = document.documentElement;
            const focusPassword = () => {
                if (!intent && document.activeElement === document.body) {
                    form.querySelector('#password-input[autofocus]')?.focus();
                }
            };
            if (root.hasAttribute('data-i18n-loading')) {
                const observer = new MutationObserver(() => {
                    if (root.hasAttribute('data-i18n-loading')) return;
                    observer.disconnect();
                    focusPassword();
                });
                observer.observe(root, {attributes: true, attributeFilter: ['data-i18n-loading']});
            } else focusPassword();
        }
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize, {once: true});
    else initialize();
})();
