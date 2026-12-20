// Theme toggle — reads/writes localStorage key 'gtr_theme'
// The actual data-theme attribute is applied early (inline script in <head>)
// to avoid flash of wrong theme. This file handles the button UI.
(function () {
    const KEY = 'gtr_theme';
    function storedTheme() { try { return localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light'; } catch { return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light'; } }
    document.documentElement.setAttribute('data-theme', storedTheme());

    function applyTheme(theme) {
        document.documentElement.setAttribute('data-theme', theme);
        try { localStorage.setItem(KEY, theme); } catch { /* Theme selection still works without persistence. */ }
        _updateButtons(theme);
    }

    function _updateButtons(theme) {
        const isDark = theme === 'dark';
        document.querySelectorAll('.btn-theme-toggle').forEach(btn => {
            btn.innerHTML = isDark ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>' : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 13a9 9 0 0 1-10-10 9 9 0 1 0 10 10Z"/></svg>';
            const label = isDark ? 'theme.lightMode' : 'theme.darkMode';
            btn.setAttribute('data-i18n-title', label);
            btn.title = window.I18N.t(label);
            btn.setAttribute('aria-label', btn.title);
            btn.setAttribute('aria-pressed', String(isDark));
        });
    }

    window.toggleTheme = function () {
        const current = document.documentElement.getAttribute('data-theme') || 'light';
        applyTheme(current === 'dark' ? 'light' : 'dark');
    };

    document.addEventListener('DOMContentLoaded', () => {
        const t = storedTheme();
        _updateButtons(t);
    });
    document.addEventListener('i18n:changed', () => _updateButtons(document.documentElement.getAttribute('data-theme') || 'light'));
})();
