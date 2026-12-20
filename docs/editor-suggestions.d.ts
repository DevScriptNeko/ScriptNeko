import type {EditorLifetime} from './editor-runtime';
export interface SuggestionRead {readonly signal:AbortSignal;isCurrent():boolean;}
export interface MemorySuggestion {source_text:string;target_text:string;match_type:string;similarity:number;usage_count:number;}
export interface SuggestionPorts {
    document:Document;
    selected(): Readonly<{id:number;source_text:string;speaker?:string|null}>|null;
    beginRead(name:'tm'|'ai'):SuggestionRead;
    cancelRead(name:'tm'|'ai'):void;
    createLifetime():EditorLifetime;
    memoryApi(path:string,method:'POST',body:Readonly<{source:string}>,options:{signal:AbortSignal}):Promise<{success:boolean;suggestions:MemorySuggestion[];error?:string}>;
    aiApi(path:string,method:'POST',body:Readonly<{source:string;provider:string;speaker?:string}>,options:{signal:AbortSignal;timeoutMs:number}):Promise<{success:boolean;translated?:string;error?:string}>;
    t(key:string,values?:Record<string,string|number>):string;
    onInput():void;
    onError(message:string):void;
}
export interface SuggestionController {
    resetTM():void;fetchTM(source:string,target:string):Promise<void>;applyTM(text:string):void;
    sourceChanged(source:string,target:string):void;
    aiTranslate():Promise<void>;useAiTranslation():void;suspend():void;resume():void;dispose():void;
}
declare global{const ScriptNekoSuggestions:(ports:SuggestionPorts)=>SuggestionController;}
