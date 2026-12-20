/* Allowlisted presentation preferences. No user CSS, remote URLs or HTML. */
(function(root) {
    'use strict';
    const tokens=['primary','bg','surface','sidebar','text','text-soft','border'];
    const defaults=()=>({palettes:{light:{},dark:{}},images:{sidebar:null,topbar:null}});
    const clone=value=>JSON.parse(JSON.stringify(value));
    const object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
    const keys=(value,names)=>object(value)&&Object.keys(value).length===names.length&&names.every(key=>Object.hasOwn(value,key));
    const checked=value=>keys(value,['palettes','images'])&&keys(value.palettes,['light','dark'])&&
        ['light','dark'].every(mode=>object(value.palettes[mode])&&Object.entries(value.palettes[mode]).every(([key,color])=>tokens.includes(key)&&typeof color==='string'&&/^#[0-9a-f]{6}$/i.test(color)))&&
        keys(value.images,['sidebar','topbar'])&&['sidebar','topbar'].every(slot=>value.images[slot]===null||typeof value.images[slot]==='string'&&/^[0-9a-f]{64}$/.test(value.images[slot]));
    const imageURL=id=>'/appearance/images/'+id+'.jpg';
    const document=root.document,element=document?.documentElement;
    let saved=defaults(),preview=null,defaultImages={light:{sidebar:null,topbar:null},dark:{sidebar:null,topbar:null}};
    const effectiveImage=(value,slot,mode)=>value.images[slot]?imageURL(value.images[slot]):defaultImages[mode][slot];
    const derived=['primary-soft','primary-line','primary-hover','primary-600','primary-700','brand-grad','action','action-hover','bg-soft','surface-2','surface-3','muted','border-2','border-str','primary-ink'];
    function primaryInk(color){
        const values=[1,3,5].map(at=>parseInt(color.slice(at,at+2),16)/255).map(value=>value<=0.04045?value/12.92:((value+0.055)/1.055)**2.4);
        const luminance=values[0]*0.2126+values[1]*0.7152+values[2]*0.0722;
        return (luminance+0.05)/0.05>=1.05/(luminance+0.05)?'#000000':'#ffffff';
    }
    function apply() {
        if(!element)return;
        [...tokens,...derived].forEach(token=>element.style.removeProperty('--'+token));
        const mode=element.dataset.theme==='dark'?'dark':'light',value=preview||saved,palette=value.palettes[mode];
        Object.entries(palette).forEach(([token,color])=>element.style.setProperty('--'+token,color));
        const set=(token,value)=>element.style.setProperty('--'+token,value);
        if(palette.primary){
            set('primary-ink',primaryInk(palette.primary));
            set('primary-soft','color-mix(in srgb,var(--primary) 14%,transparent)');
            set('primary-line','color-mix(in srgb,var(--primary) 34%,transparent)');
            set('primary-hover','color-mix(in srgb,var(--primary) 85%,var(--text))');
            set('primary-600','color-mix(in srgb,var(--primary) 90%,#000000)');
            set('primary-700','color-mix(in srgb,var(--primary) 80%,#000000)');
            set('brand-grad','linear-gradient(135deg,var(--primary),var(--primary-600))');
            set('action','var(--primary)');set('action-hover','var(--primary-hover)');
        }
        if(palette.bg)set('bg-soft','color-mix(in srgb,var(--bg) 94%,var(--primary))');
        if(palette.surface){
            set('surface-2','color-mix(in srgb,var(--surface) 94%,var(--text))');
            set('surface-3','color-mix(in srgb,var(--surface) 88%,var(--text))');
        }
        if(palette['text-soft'])set('muted','var(--text-soft)');
        if(palette.border){set('border-2','var(--border)');set('border-str','color-mix(in srgb,var(--border) 85%,var(--text))');}
        for(const slot of ['sidebar','topbar']){
            const url=effectiveImage(value,slot,mode);
            if(url)set('sn-'+slot+'-image','url("'+url+'")');else element.style.removeProperty('--sn-'+slot+'-image');
            element.dataset[slot==='sidebar'?'appearanceSidebarSource':'appearanceTopbarSource']=value.images[slot]?'custom':'default';
        }
        element.dataset.appearanceTopbar=String(!!effectiveImage(value,'topbar',mode));
    }
    function accept(value){saved=checked(value)?clone(value):defaults();preview=null;apply();}
    function mount(container,onChanged=()=>{}) {
        if(!container)return null;
        let draft=clone(saved),busy=false,disabled=true;
        const inputs=[...container.querySelectorAll('[data-appearance-color]')];
        const names=new Map();
        const files=[...container.querySelectorAll('[data-appearance-image]')];
        const resets=[...container.querySelectorAll('[data-appearance-reset]')];
        const status=container.querySelector('[data-appearance-upload-status]');
        const text=key=>root.I18N.t('appearance.custom.'+key);
        const mode=()=>container.querySelector('[name=appearance-palette-mode]:checked')?.value||'light';
        const hex=color=>{if(/^#[a-f0-9]{6}$/i.test(color))return color;if(/^#[a-f0-9]{3}$/i.test(color))return '#'+color.slice(1).split('').map(value=>value+value).join('');const values=color.match(/\d+/g);return values?.length>=3?'#'+values.slice(0,3).map(value=>Number(value).toString(16).padStart(2,'0')).join(''):'#808080';};
        function paint(){
            const active=mode();
            const wasTheme=element.dataset.theme;
            // Read unmodified theme defaults without changing the user's display mode.
            const activeDraft=draft.palettes[active];
            preview=clone(draft);preview.palettes[active]={};
            element.dataset.theme=active;apply();
            const computed=root.getComputedStyle(element);
            inputs.forEach(input=>{input.value=activeDraft[input.dataset.appearanceColor]||hex(computed.getPropertyValue('--'+input.dataset.appearanceColor).trim());});
            element.dataset.theme=wasTheme||'light';preview=draft;apply();
            files.forEach(input=>{
                const slot=input.dataset.appearanceImage,image=container.querySelector('[data-appearance-image-preview="'+slot+'"]');
                const url=effectiveImage(draft,slot,element.dataset.theme==='dark'?'dark':'light');
                const note=input.parentElement?.querySelector('.sn-image-selection');
                if(note)note.textContent=draft.images[slot]?(names.get(draft.images[slot])||text('customImage')):text('defaultImage');
                image.dataset.appearanceImageSource=draft.images[slot]?'custom':'default';
                image.hidden=!url;if(url)image.src=url;else image.removeAttribute('src');
            });
            [...inputs,...files,...resets,...container.querySelectorAll('[name=appearance-palette-mode]')].forEach(input=>input.disabled=disabled||busy);
            container.setAttribute('aria-busy',String(busy));
        }
        container.addEventListener('change',async event=>{
            const target=event.target;
            if(target.matches('[name=appearance-palette-mode]')){paint();return;}
            if(!target.matches('[data-appearance-image]'))return;
            const file=target.files?.[0];if(!file||disabled||busy)return;
            if(file.size>8*1024*1024){status.textContent=text('tooLarge');target.value='';return;}
            busy=true;paint();onChanged();status.textContent=text('uploading');
            try{
                const body=new root.FormData();body.append('image',file);
                const result=await root.scriptNekoApi.request('/api/v1/settings/appearance/images',{method:'POST',body});
                if(result?.success!==true||!/^[a-f0-9]{64}$/.test(result.id))throw new Error(text('uploadFailed'));
                names.set(result.id,file.name);draft.images[target.dataset.appearanceImage]=result.id;preview=draft;apply();status.textContent=text('uploaded');
            }catch(error){status.textContent=error.code==='too_large'?text('tooLarge'):text('uploadFailed');}
            finally{target.value='';busy=false;paint();onChanged();}
        });
        inputs.forEach(input=>input.addEventListener('input',()=>{
            if(disabled||busy)return;draft.palettes[mode()][input.dataset.appearanceColor]=input.value;preview=draft;apply();
        }));
        resets.forEach(button=>button.addEventListener('click',()=>{
            const target=button.dataset.appearanceReset;
            if(target==='colors')draft.palettes[mode()]={};else draft.images[target]=null;
            preview=draft;paint();
        }));
        return {
            get busy(){return busy;},value:()=>clone(draft),
            load(value){draft=checked(value)?clone(value):defaults();accept(draft);paint();},
            stage(value){if(!checked(value))throw new TypeError('Invalid appearance customization');draft=clone(value);preview=draft;paint();},
            lock(value){disabled=value;paint();},commit(value){draft=clone(value||draft);accept(draft);paint();}
        };
    }
    if(document){
        const bootstrap=document.getElementById('scriptneko-appearance-customization');
        if(bootstrap){try{const data=JSON.parse(bootstrap.textContent);defaultImages=data.defaults||defaultImages;accept(data.customization);}catch{accept(defaults());}}
        new root.MutationObserver(apply).observe(element,{attributes:true,attributeFilter:['data-theme']});
    }
    const api=Object.freeze({mount,accept,apply,isCustomization:checked});
    root.ScriptNekoAppearanceCustomizer=api;
    if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(globalThis);
