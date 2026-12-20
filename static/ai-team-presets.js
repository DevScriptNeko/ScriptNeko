/* Preset explanations follow the published form selection; they never issue commands. */
(function () {
    'use strict';
    function update() {
        const select=document.getElementById('ai-team-preset');
        if(!(select instanceof HTMLSelectElement))return;
        for(const item of document.querySelectorAll('[data-team-preset-description]')) {
            const active=item.getAttribute('data-team-preset-description')===select.value;
            item.classList.toggle('is-active',active);
            if(active)item.setAttribute('aria-current','true');else item.removeAttribute('aria-current');
        }
    }
    document.addEventListener('DOMContentLoaded',update);
    document.addEventListener('ai-team:configuration-rendered',update);
    document.addEventListener('change',event=>{if(event.target instanceof HTMLSelectElement&&event.target.id==='ai-team-preset')update();});
})();
