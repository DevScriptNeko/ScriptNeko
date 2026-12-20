/* Host-owned confirmation lifecycle; theme owns the presentation. */
(function (root) {
    'use strict';
    function create({document, translate}) {
        const queue = [];
        let active = null;
        function pump() {
            if (active || !queue.length) return;
            const request = queue.shift(), options = request.options;
            const opener = document.activeElement;
            const dialog = document.createElement('dialog');
            dialog.className = 'sn-confirm-dialog';
            const heading = document.createElement('h2');
            heading.id = 'sn-confirm-title';
            heading.textContent = options.title || translate('dialogs.confirmTitle');
            dialog.setAttribute('aria-labelledby', heading.id);
            const symbol = document.createElement('span');
            symbol.className = 'sn-confirm-symbol';
            symbol.setAttribute('aria-hidden', 'true');
            symbol.textContent = options.tone === 'danger' ? '!' : '?';
            dialog.dataset.tone = options.tone || 'default';
            const body = document.createElement('p');
            body.id = 'sn-confirm-message'; body.textContent = request.message;
            dialog.setAttribute('aria-describedby', body.id);
            dialog.append(symbol, heading, body);
            let checkbox = null;
            if (options.option) {
                const label = document.createElement('label'); label.className = 'sn-confirm-option';
                checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = !!options.option.checked;
                const content = document.createElement('span'), title = document.createElement('strong');
                title.textContent = options.option.label; content.append(title);
                if (options.option.help) { const help = document.createElement('small'); help.textContent = options.option.help; content.append(help); }
                label.append(checkbox, content); dialog.append(label);
            }
            const actions = document.createElement('div'); actions.className = 'sn-dialog-actions';
            const cancel = document.createElement('button'); cancel.type = 'button'; cancel.className = 'btn btn-secondary'; cancel.textContent = translate('common.cancel');
            const accept = document.createElement('button'); accept.type = 'button'; accept.className = options.tone === 'danger' ? 'btn btn-danger' : 'btn btn-primary'; accept.textContent = options.confirmLabel || translate('dialogs.confirm');
            actions.append(cancel, accept); dialog.append(actions);
            let settled = false;
            function finish(confirmed) {
                if (settled) return; settled = true;
                const checked = checkbox?.checked || false;
                if (dialog.open) dialog.close(); dialog.remove(); active = null;
                if (opener?.isConnected && typeof opener.focus === 'function') opener.focus({preventScroll:true});
                request.resolve({confirmed, checked}); pump();
            }
            active = {finish};
            cancel.addEventListener('click', () => finish(false));
            accept.addEventListener('click', () => finish(true));
            dialog.addEventListener('cancel', event => {event.preventDefault(); finish(false);});
            dialog.addEventListener('close', () => finish(false));
            document.body.append(dialog); dialog.showModal(); cancel.focus({preventScroll:true});
        }
        function confirmWithOptions(message, options = {}) {
            return new Promise(resolve => { queue.push({message:String(message), options, resolve}); pump(); });
        }
        const confirm = async (message, options) => (await confirmWithOptions(message, options)).confirmed;
        function cancelAll() {
            const waiting = queue.splice(0);
            waiting.forEach(item => item.resolve({confirmed:false, checked:false}));
            active?.finish(false);
        }
        return {confirm, confirmWithOptions, cancelAll};
    }
    if (typeof module !== 'undefined' && module.exports) module.exports = {create};
    else {
        root.ScriptNekoDialogs = create({document:root.document, translate:key => root.I18N ? root.I18N.t(key) : typeof root.t === 'function' ? root.t(key) : key});
        root.addEventListener('pagehide', () => root.ScriptNekoDialogs.cancelAll());
    }
})(globalThis);
