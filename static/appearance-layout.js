/* A theme may declare reference dimensions for its CSS metrics before first paint.
 * Scaling lengths instead of a transformed DOM keeps viewport coordinates native. */
(function(root){
    'use strict';
    function scaleFor(width,height,referenceWidth,referenceHeight,breakpoint){
        if(![width,height,referenceWidth,referenceHeight,breakpoint].every(value=>Number.isFinite(value)&&value>0))return 1;
        return width<=breakpoint?1:Math.min(height/referenceHeight,width/referenceWidth);
    }
    if(typeof module!=='undefined'&&module.exports)module.exports=Object.freeze({scaleFor});
    const document=root.document,config=document?.documentElement?.dataset;
    if(!config)return;
    const width=Number(config.appearanceReferenceWidth),height=Number(config.appearanceReferenceHeight),breakpoint=Number(config.appearanceCompactBreakpoint);
    if(![width,height,breakpoint].every(value=>Number.isFinite(value)&&value>0))return;
    function update(){
        document.documentElement.style.setProperty('--appearance-scale',String(scaleFor(root.innerWidth,root.innerHeight,width,height,breakpoint)));
    }
    update();
    root.addEventListener('resize',update,{passive:true});
    root.addEventListener('pageshow',update,{passive:true});
})(typeof window==='undefined'?globalThis:window);
