/* Explicit text recovery. Historical identities, revisions and commands are never replayed. */
(function(root) {
    'use strict';
    function collect(storage) {
        const items = [], failures = [];
        try {
            for (let index=0; index<storage.length; index++) {
                const key=storage.key(index);
                if (!/^(?:scriptneko-overlay-recovery:)?scriptneko-(?:drafts:|review-drafts:)/.test(key)) continue;
                try {
                    const saved=JSON.parse(storage.getItem(key));
                    function visit(value, path, depth=0) {
                        if (!value || typeof value !== 'object' || depth>5) return;
                        const text=typeof value.content === 'string' ? value.content : typeof value.target === 'string' ? value.target : null;
                        if (text !== null && Number.isSafeInteger(value.revision)) {
                            items.push({label:key+' / '+path.join(' / '), text}); return;
                        }
                        for (const [name,child] of Object.entries(value)) {
                            if (!['request','command','remote'].includes(name)) visit(child,[...path,name],depth+1);
                        }
                    }
                    visit(saved,[]);
                } catch {failures.push(key);}
            }
        } catch {failures.push('storage');}
        return {items,failures};
    }
    function open({document, storage, sources, destination, apply, t}) {
        document.getElementById('draft-recovery-dialog')?.remove();
        const {items,failures}=sources || collect(storage);
        const dialog=document.createElement('dialog');dialog.id='draft-recovery-dialog';dialog.className='edit-conflict-dialog';
        const title=document.createElement('h3');title.textContent=t('draftRecovery.title');title.id='draft-recovery-title';dialog.setAttribute('aria-labelledby',title.id);
        const explanation=document.createElement('p');explanation.textContent=t('draftRecovery.explanation')+' '+destination;
        const select=document.createElement('select');select.style.maxWidth='100%';select.setAttribute('aria-label',t('draftRecovery.source'));
        items.forEach((item,index)=>select.add(new Option(item.label,String(index))));
        const text=document.createElement('textarea');text.readOnly=true;text.rows=6;text.style.width='100%';text.setAttribute('aria-label',t('draftRecovery.preview'));
        text.value=items[0]?.text || '';select.onchange=()=>{text.value=items[Number(select.value)]?.text || '';};
        const status=document.createElement('p');status.setAttribute('role','status');
        status.textContent=failures.length ? t('draftRecovery.unreadable') : !items.length ? t('draftRecovery.empty') : '';
        const copy=document.createElement('button');copy.type='button';copy.className='btn btn-primary';copy.textContent=t('draftRecovery.copy');copy.disabled=!items.length;
        copy.onclick=()=>{const item=items[Number(select.value)];if (item && apply(item.text)) {dialog.close();dialog.remove();}
            else status.textContent=t('draftRecovery.changed');};
        const close=document.createElement('button');close.type='button';close.className='btn btn-secondary';close.textContent=t('common.cancel');close.onclick=()=>{dialog.close();dialog.remove();};
        const actions=document.createElement('div');actions.className='sn-dialog-actions';actions.append(close,copy);dialog.append(title,explanation,select,text,status,actions);document.body.append(dialog);dialog.showModal();
    }
    const api={collect,open};
    if (typeof module !== 'undefined') module.exports=api;else root.ScriptNekoDraftRecovery=api;
})(globalThis);
