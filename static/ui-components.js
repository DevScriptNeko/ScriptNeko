/* Shared behavior, independent of theme colors and sizing. */
(() => {
    'use strict';
    const focusable = 'button:not(:disabled), a[href], input:not(:disabled):not([type=hidden]), textarea:not(:disabled), select:not(:disabled), [tabindex="0"]';
    const visible = element => !!element?.getClientRects().length && getComputedStyle(element).visibility !== 'hidden';
    const busy = new WeakSet();
    const focusOwners = new WeakMap();
    window.ScriptNekoUI = Object.freeze({
        holdActionFocus(control, host) {
            if (!control || !host || document.activeElement !== control) return () => {};
            const previous = focusOwners.get(host);
            const owner = {tabindex:previous ? previous.tabindex : host.getAttribute('tabindex')};
            focusOwners.set(host, owner);
            host.setAttribute('tabindex', '-1'); host.focus({preventScroll:true});
            return resolve => {
                if (focusOwners.get(host) !== owner) return;
                focusOwners.delete(host);
                const retained = document.activeElement === host;
                if (owner.tabindex === null) host.removeAttribute('tabindex'); else host.setAttribute('tabindex', owner.tabindex);
                const target = retained && resolve();
                if (target?.isConnected && visible(target) && !target.disabled && !target.closest('[inert]')) target.focus({preventScroll:true});
            };
        },
        async submit(form, action) {
            if (busy.has(form)) return;
            busy.add(form);
            const buttons = [...form.querySelectorAll('[type="submit"]')].map(button => [button, button.disabled]);
            buttons.forEach(([button]) => {button.disabled = true;});
            try { return await action(); }
            finally { busy.delete(form); buttons.forEach(([button, disabled]) => {button.disabled = disabled;}); }
        },
        message(element, text, error = false) {
            element.textContent = text; element.setAttribute('role', error ? 'alert' : 'status');
        },
        options(select, items, selected) {
            select.replaceChildren(...items.map(item => new Option(item.label, item.value)));
            if (selected !== undefined) select.value = selected;
        }
    });
    document.addEventListener('DOMContentLoaded', () => {
        const surfaces = [...document.querySelectorAll('.modal-overlay, #lock-note-modal')];
        if (!surfaces.length) return;
        const mobile = matchMedia('(max-width: 1024px)');
        const mobileEditor = !!document.getElementById('editor-files');
        let active = null, opener = null, attributes = [], originalOverflow = '', frame = 0;
        const nestedOpeners = new WeakMap();
        const buttons = () => [...(active?.querySelectorAll(focusable) || [])].filter(visible);
        const release = () => {
            if (!active) return;
            for (const [key, value] of attributes) {
                if (value === null) active.removeAttribute(key); else active.setAttribute(key, value);
            }
            document.body.style.overflow = originalOverflow; active = null;
        };
        function sync() {
            frame = 0;
            // Mobile drawers already share a focus/inert coordinator with menus.
            if (mobileEditor && mobile.matches) {release(); return;}
            const next = surfaces.filter(visible).sort((a,b) => (parseInt(getComputedStyle(a).zIndex,10)||0) - (parseInt(getComputedStyle(b).zIndex,10)||0)).at(-1) || null;
            if (next === active) {
                // A modal may close and reopen before the observer's next frame.
                // Its old focused control then loses focus while active is unchanged.
                if (active && (!active.contains(document.activeElement) || !visible(document.activeElement))) {
                    (buttons()[0] || active).focus({preventScroll:true});
                }
                return;
            }
            const previous = active;
            const returning = previous && nestedOpeners.get(previous);
            if (previous && !visible(previous)) nestedOpeners.delete(previous);
            if (next && previous && visible(previous) && previous.contains(document.activeElement)) {
                nestedOpeners.set(next, {parent:previous, element:document.activeElement});
            }
            release();
            if (next) {
                if (!previous) {
                    // Some owners focus a close control synchronously before
                    // this observer sees the modal. Keep their actual launcher.
                    const launcher = next.dataset.returnFocusId ? document.getElementById(next.dataset.returnFocusId) : null;
                    opener = visible(launcher) ? launcher : document.activeElement;
                }
                active = next; originalOverflow = document.body.style.overflow;
                attributes = ['role','aria-modal','tabindex','aria-label'].map(key=>[key,next.getAttribute(key)]);
                next.setAttribute('role','dialog'); next.setAttribute('aria-modal','true'); next.setAttribute('tabindex','-1');
                if (!next.hasAttribute('aria-label')) next.setAttribute('aria-label',next.querySelector('h3, .modal-title')?.textContent || 'Dialog');
                document.body.style.overflow = 'hidden';
                let returnTarget = returning?.parent === next ? returning.element : null;
                if (returnTarget && !returnTarget.isConnected && returnTarget.id) returnTarget = document.getElementById(returnTarget.id);
                if (returnTarget && next.contains(returnTarget) && visible(returnTarget) && !returnTarget.disabled) {
                    returnTarget.focus({preventScroll:true});
                }
                // A reopened modal can still own focus in its now hidden form.
                // Containment alone would strand focus when the browser blurs it.
                if (!next.contains(document.activeElement) || !visible(document.activeElement)) (buttons()[0] || next).focus({preventScroll:true});
            } else {
                // Lists may replace a modal launcher while its dialog is open.
                if (opener && !opener.isConnected && opener.id) opener = document.getElementById(opener.id);
                if (visible(opener)) opener.focus({preventScroll:true});
                opener = null;
            }
        }
        const schedule = () => {if (!frame) {frame=1;queueMicrotask(sync);}};
        surfaces.forEach(surface => new MutationObserver(schedule).observe(surface,{attributes:true,attributeFilter:['style','class']}));
        mobile.addEventListener('change',schedule);
        document.addEventListener('editor:mobile-overlays-released', () => {release(); schedule();});
        document.addEventListener('keydown', event => {
            if (!active || document.querySelector('dialog[open]:not(.sn-game-library-inline)')) return;
            // Let the inline library dismiss its own pending selection before the wizard.
            if (event.key === 'Escape' && event.target instanceof Element && event.target.closest('.sn-game-library-inline')) return;
            if (event.key === 'Escape') {
                // An expanded combobox owns the first Escape. Its input handler
                // closes the list before the surrounding modal may be closed.
                if (event.target instanceof Element && active.contains(event.target)
                    && event.target.closest('[role="combobox"][aria-expanded="true"]')) return;
                const close = active.querySelector('.modal-close, .btn-lock-cancel');
                if (close) {event.preventDefault();event.stopImmediatePropagation();close.click();schedule();}
            } else if (event.key === 'Tab') {
                const elements=buttons(), first=elements[0], last=elements.at(-1);
                if (!first) {event.preventDefault();active.focus();}
                else if (event.shiftKey && (document.activeElement===first || !active.contains(document.activeElement))) {event.preventDefault();last.focus();}
                else if (!event.shiftKey && (document.activeElement===last || !active.contains(document.activeElement))) {event.preventDefault();first.focus();}
            }
        },true);
        document.addEventListener('focusin', event => {
            if (active && !active.contains(event.target) && !document.querySelector('dialog[open]:not(.sn-game-library-inline)')) (buttons()[0] || active).focus({preventScroll:true});
        });
        schedule();
    });
})();
