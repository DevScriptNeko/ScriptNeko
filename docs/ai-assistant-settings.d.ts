export interface AiChatDefaults {provider:string;model:string}
export interface AiChatLimits {daily_tokens:number;daily_calls:number;monthly_tokens:number;max_output_tokens:number;account_daily_tokens:number;account_daily_calls:number;account_monthly_tokens:number}
export interface Snapshot {revision:string;values:{AI_CHAT_ENABLED:boolean;AI_CHAT_LIMITS:AiChatLimits;AI_CHAT_DEFAULTS:AiChatDefaults}}
export interface Command {revision:string;operation_id:string;values:{AI_CHAT_ENABLED:boolean;AI_CHAT_LIMITS:AiChatLimits;AI_CHAT_DEFAULTS:AiChatDefaults}}
export interface Ports {
    api:{operationId():string;request(path:string,options?:{method?:string;json?:Command}):Promise<unknown>};
    storage:Pick<Storage,'getItem'|'setItem'|'removeItem'>;
    key:string;
}
export interface Client {pending():Command|null;load():Promise<Snapshot>;save(snapshot:Snapshot,enabled:boolean,limits:AiChatLimits,defaults?:AiChatDefaults):Promise<Snapshot>}
export interface Host {
    openTranslationSettings?():void;
    I18N?:{t(key:string):string};
    scriptNekoApi:Ports['api'];
    ScriptNekoBrowserScope:{account(document:Document):readonly unknown[]|null;key(scope:readonly unknown[],name:string,version:number):string};
    ScriptNekoAiAssistantSettings:{load():Promise<void>;createClient(ports:Ports):Client};
}
