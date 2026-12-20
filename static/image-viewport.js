/* A fitted image has one interaction owner, shared by dialogue and task previews. */
(function (root) {
    'use strict';
    /** @param {import('../docs/image-viewport.d.ts').ImageViewportPorts} ports
     * @returns {import('../docs/image-viewport.d.ts').ImageViewport} */
    function create({document,window,viewport,image,toolbar,t}) {
        let alive=true,zoom=1,x=0,y=0,width=0,height=0;
        /** @type {Array<() => void>} */ const listeners=[];
        /** @type {Map<number,{x:number,y:number}>} */ const pointers=new Map();
        /** @param {EventTarget} node @param {string} type @param {(event:Event)=>void} action @param {AddEventListenerOptions} [options] */
        function listen(node,type,action,options){node.addEventListener(type,action,options);listeners.push(()=>node.removeEventListener(type,action,options));}
        /** @param {string} action @param {string} label @param {string} path */
        function control(action,label,path){
            const button=document.createElement('button');button.type='button';button.className='btn-editor sn-image-control';button.dataset.imageAction=action;
            button.setAttribute('aria-label',t(label));button.title=t(label);
            const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
            svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
            const line=document.createElementNS(svg.namespaceURI,'path');line.setAttribute('d',path);svg.append(line);button.append(svg);return button;
        }
        const minus=control('out','media.zoomOut','M5 12h14'),plus=control('in','media.zoomIn','M5 12h14M12 5v14'),fit=control('fit','media.fitImage','M9 3H3v6m12-6h6v6M3 15v6h6m6 0h6v-6');
        const level=document.createElement('output');level.className='sn-image-zoom-level';level.setAttribute('aria-label',t('media.zoomLevel'));
        toolbar.classList.add('sn-image-controls');toolbar.setAttribute('role','group');toolbar.setAttribute('aria-label',t('media.imageControls'));toolbar.replaceChildren(minus,level,plus,fit);
        viewport.classList.add('sn-image-viewport');viewport.tabIndex=0;viewport.setAttribute('role','group');viewport.setAttribute('aria-label',t('media.imageView'));viewport.setAttribute('aria-description',t('media.imageShortcuts'));
        image.draggable=false;
        function localize(){
            for(const [button,key] of /** @type {Array<[HTMLButtonElement,string]>} */([[minus,'media.zoomOut'],[plus,'media.zoomIn'],[fit,'media.fitImage']])){button.setAttribute('aria-label',t(key));button.title=t(key);}
            level.setAttribute('aria-label',t('media.zoomLevel'));toolbar.setAttribute('aria-label',t('media.imageControls'));
            viewport.setAttribute('aria-label',t('media.imageView'));viewport.setAttribute('aria-description',t('media.imageShortcuts'));paint();
        }
        const ready=()=>alive&&image.complete&&image.naturalWidth>0&&image.naturalHeight>0&&width>0&&height>0;
        function paint(){
            const usable=ready(),limitX=Math.max(0,(width*zoom-viewport.clientWidth)/2),limitY=Math.max(0,(height*zoom-viewport.clientHeight)/2);
            x=Math.max(-limitX,Math.min(limitX,x));y=Math.max(-limitY,Math.min(limitY,y));
            image.style.width=width+'px';image.style.height=height+'px';image.style.transform=`translate(calc(-50% + ${x}px),calc(-50% + ${y}px)) scale(${zoom})`;
            viewport.classList.toggle('is-zoomed',usable&&zoom>1);viewport.classList.toggle('is-panning',pointers.size>0);
            level.value=new Intl.NumberFormat(document.documentElement.lang||'en',{style:'percent',maximumFractionDigits:0}).format(zoom);
            minus.disabled=!usable||zoom<=1;plus.disabled=!usable||zoom>=8;fit.disabled=!usable;
        }
        function measure(){
            if(!alive)return;
            const scale=image.naturalWidth&&image.naturalHeight?Math.min(viewport.clientWidth/image.naturalWidth,viewport.clientHeight/image.naturalHeight,1):0;
            width=image.naturalWidth*scale;height=image.naturalHeight*scale;paint();
        }
        function reset(){zoom=1;x=y=0;measure();}
        /** @param {number} value @param {{x:number,y:number}} [anchor] */
        function setZoom(value,anchor){
            if(!ready())return;
            const next=Math.max(1,Math.min(8,value)),ratio=next/zoom;
            if(anchor){const rect=viewport.getBoundingClientRect(),ax=anchor.x-rect.left-rect.width/2,ay=anchor.y-rect.top-rect.height/2;
                x=ax-(ax-x)*ratio;y=ay-(ay-y)*ratio;
            }else{x*=ratio;y*=ratio;}
            zoom=next;paint();
        }
        /** @param {Array<{x:number,y:number}>} values */
        const midpoint=values=>({x:(values[0].x+values[1].x)/2,y:(values[0].y+values[1].y)/2});
        /** @param {Array<{x:number,y:number}>} values */
        const distance=values=>Math.hypot(values[0].x-values[1].x,values[0].y-values[1].y);
        listen(minus,'click',()=>setZoom(zoom/1.5));listen(plus,'click',()=>setZoom(zoom*1.5));listen(fit,'click',reset);
        listen(image,'load',reset);listen(image,'error',()=>{width=height=0;paint();});
        listen(viewport,'wheel',event=>{
            const wheel=/** @type {WheelEvent} */(event);if(!ready()||!wheel.deltaY)return;wheel.preventDefault();
            const delta=wheel.deltaY*(wheel.deltaMode===1?16:wheel.deltaMode===2?viewport.clientHeight:1);
            setZoom(zoom*Math.exp(-Math.max(-300,Math.min(300,delta))*.002),{x:wheel.clientX,y:wheel.clientY});
        },{passive:false});
        listen(viewport,'dblclick',event=>{const mouse=/** @type {MouseEvent} */(event);event.preventDefault();if(zoom>1)reset();else setZoom(2,{x:mouse.clientX,y:mouse.clientY});});
        listen(viewport,'keydown',event=>{
            const key=/** @type {KeyboardEvent} */(event);if(key.target!==viewport||key.ctrlKey||key.metaKey||key.altKey)return;
            if(key.key==='+'||key.key==='='){key.preventDefault();key.stopPropagation();setZoom(zoom*1.5);}else if(key.key==='-'){key.preventDefault();key.stopPropagation();setZoom(zoom/1.5);}else if(key.key==='0'){key.preventDefault();key.stopPropagation();reset();}
        });
        listen(viewport,'pointerdown',event=>{
            const pointer=/** @type {PointerEvent} */(event);if(!ready()||pointer.button!==0||pointers.size>=2)return;
            pointers.set(pointer.pointerId,{x:pointer.clientX,y:pointer.clientY});viewport.setPointerCapture(pointer.pointerId);event.preventDefault();viewport.focus({preventScroll:true});paint();
        });
        listen(viewport,'pointermove',event=>{
            const pointer=/** @type {PointerEvent} */(event),previous=pointers.get(pointer.pointerId);if(!previous)return;
            const before=Array.from(pointers.values());pointers.set(pointer.pointerId,{x:pointer.clientX,y:pointer.clientY});
            const after=Array.from(pointers.values());
            if(before.length>=2){const previousDistance=distance(before),a=midpoint(before),b=midpoint(after);
                if(previousDistance>0)setZoom(zoom*distance(after)/previousDistance,a);x+=b.x-a.x;y+=b.y-a.y;
            }else if(zoom>1){x+=pointer.clientX-previous.x;y+=pointer.clientY-previous.y;}
            paint();
        });
        /** @param {Event} event */
        function releasePointer(event){const pointer=/** @type {PointerEvent} */(event);pointers.delete(pointer.pointerId);if(viewport.hasPointerCapture(pointer.pointerId))viewport.releasePointerCapture(pointer.pointerId);paint();}
        for(const type of ['pointerup','pointercancel','lostpointercapture'])listen(viewport,type,releasePointer);
        listen(document,'i18n:changed',localize);
        const observer=new window.ResizeObserver(measure);observer.observe(viewport);measure();
        function dispose(){
            if(!alive)return;alive=false;observer.disconnect();for(const id of pointers.keys())if(viewport.hasPointerCapture(id))viewport.releasePointerCapture(id);pointers.clear();
            for(const release of listeners.splice(0))release();viewport.classList.remove('is-zoomed','is-panning');
        }
        return Object.freeze({reset,dispose});
    }
    Object.assign(root,{ScriptNekoImageViewport:Object.freeze({create})});
})(globalThis);
