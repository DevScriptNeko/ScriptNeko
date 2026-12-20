export type ModuleCode = 'dialogues'|'tasks'|'translation'|'characters'|'glossary'|'statistics'|'graphics'|'movies'|'chat'|'ai_chat'|'notes';
export type Modules = Record<ModuleCode,boolean>;
export type Target = {kind:'account';id:number}|{kind:'project';id:string};
export interface Snapshot {success:true;kind:Target['kind'];subject_id:number|string;revision:number;modules:Modules}
export interface Command {operation_id:string;revision:number;modules:Modules}
export interface Api {operationId():string;request(path:string,options?:{method?:string;json?:Command}):Promise<unknown>}
export interface Ports {api:Api;storage:Pick<Storage,'getItem'|'setItem'|'removeItem'>;key:string;target:Target}
export interface Client {pending():Command|null;load():Promise<Snapshot>;save(snapshot:Snapshot,modules:Modules):Promise<Snapshot>}
export interface Host {I18N?:{t(key:string):string};scriptNekoApi:Api;ScriptNekoBrowserScope:{account(document:Document):readonly unknown[];key(scope:readonly unknown[],name:string,version:number):string};ScriptNekoModuleAccessSettings:{load():Promise<void>;createClient(ports:Ports):Client;MODULES:readonly ModuleCode[]}}
