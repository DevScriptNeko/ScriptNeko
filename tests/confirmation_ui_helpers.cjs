'use strict';
// The test drives real host dialog buttons. Native alert() events retain their
// browser behavior; no production confirmation function is replaced.
const pages=new WeakMap();
function watchConfirmations() {
    if(window.__scriptNekoConfirmWatcher)return;
    window.__scriptNekoConfirmWatcher=true;
    const observed=new WeakSet();
    function scan() {
        document.querySelectorAll('.sn-confirm-dialog[open]').forEach(dialog=>{
            if(observed.has(dialog))return;observed.add(dialog);
            void window.__scriptNekoConfirmEvent({message:dialog.querySelector('#sn-confirm-message')?.textContent||''});
        });
    }
    new MutationObserver(scan).observe(document,{subtree:true,childList:true,attributes:true,attributeFilter:['open']});
    scan();
}
async function handleDialogs(page,listener,{once=false}={}) {
    let state=pages.get(page);
    if(!state) {
        state={listeners:[]};pages.set(page,state);
        await page.exposeBinding('__scriptNekoConfirmEvent',async(_source,event)=>{
            for(const record of [...state.listeners]) {
                if(record.once) {state.listeners.splice(state.listeners.indexOf(record),1);page.off('dialog',record.native);}
                let settled=false;
                const control={type:()=> 'confirm',message:()=>event.message,
                    accept:async()=>{if(settled)return;settled=true;await page.locator('.sn-confirm-dialog[open] .sn-dialog-actions button').last().click();},
                    dismiss:async()=>{if(settled)return;settled=true;await page.locator('.sn-confirm-dialog[open] .sn-dialog-actions button').first().click();}};
                await record.listener(control);if(settled)break;
            }
        });
        await page.addInitScript(watchConfirmations);
        await page.evaluate(watchConfirmations);
    }
    const record={listener,once,native:null};
    record.native=async dialog=>{if(record.once){state.listeners.splice(state.listeners.indexOf(record),1);page.off('dialog',record.native);}await listener(dialog);};
    state.listeners.push(record);page.on('dialog',record.native);
}
function clearDialogHandlers(page) {
    const state=pages.get(page);if(state)state.listeners.length=0;
    page.removeAllListeners('dialog');
}
module.exports={handleDialogs,clearDialogHandlers};
