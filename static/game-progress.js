/** Estimate a single phase, in its own units, on progress events only.
 * @param {string} [language] @param {()=>number} [clock] */
function createGameProgress(language,clock=()=>performance.now()){
    let stage='',size=0,base=0,start=0,last=0;
    const format=new Intl.NumberFormat(language || 'en',{maximumFractionDigits:0});
    /** @param {string} phase @param {number} done @param {number} total */
    return function describe(phase,done,total){
        if(!phase || !Number.isSafeInteger(done) || !Number.isSafeInteger(total) || total<=0 || done<0 || done>=total){
            stage='';return '';
        }
        const now=clock();
        if(stage!==phase || size!==total || done<last || now<start){
            stage=phase;size=total;base=done;start=now;
        }
        last=done;
        const fraction=done/total;
        const percent=done && fraction<0.01?'<1%':format.format(Math.floor(fraction*100))+'%';
        const ms=now-start;
        if(ms<3000 || done<=base)return percent;
        const seconds=Math.ceil((total-done)*ms/((done-base)*1000));
        if(!Number.isFinite(seconds) || seconds<1 || seconds>86400)return percent;
        const unit=seconds>=3600?'hour':seconds>=60?'minute':'second';
        const amount=seconds/(unit==='hour'?3600:unit==='minute'?60:1);
        const eta=new Intl.NumberFormat(language || 'en',{style:'unit',unit,unitDisplay:'short',maximumFractionDigits:unit==='second'?0:1});
        return percent+' · ≈ '+eta.format(amount);
    };
}
