export interface GraphicReference {id:string;name:string;archived:boolean}
export interface ReferenceApi {request(path:string,options?:{signal?:AbortSignal}):Promise<unknown>}
export interface ReferencePorts {document:Document;window:Window & typeof globalThis;projectId:string;api:ReferenceApi;enabled():boolean;users():ReadonlyArray<Readonly<{id:number;username:string}>>;t(key:string,values?:Readonly<Record<string,string|number>>):string}
export interface ReferenceComposer {close():void;dispose():void}
export interface TextReferences {
    mountComposer(options:{container:HTMLElement;input:HTMLTextAreaElement;mentionTrigger?:HTMLButtonElement;graphicTrigger?:HTMLButtonElement;beforeOpen?:()=>void}):ReferenceComposer;
    /** Enhances canonical $UUID tokens in already safely rendered text. Does not rewrite stored text. */
    enhance(container:HTMLElement,options?:{current?:()=>boolean}):Promise<void>;
    bind(container:HTMLElement):()=>void;
    close():void;dispose():void;
}
export interface TextReferenceModule {create(ports:ReferencePorts):TextReferences;createEditor(ports:{document:Document;window:Window & typeof globalThis;users?:ReferencePorts['users']}):TextReferences;graphicTokens(value:string):ReadonlyArray<Readonly<{id:string;start:number;end:number}>>}
declare global {const ScriptNekoTextReferences:TextReferenceModule;interface Window {ScriptNekoTextReferences:TextReferenceModule}}
