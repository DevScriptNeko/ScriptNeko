export interface MemberLimits {daily_tokens:number;daily_calls:number;monthly_tokens:number}
export interface MemberPermission {allow_ai_chat:boolean;ai_chat_revision:number;ai_chat_limits:MemberLimits}
export interface GrantCommand {operation_id:string;revision:number;allow_ai_chat:boolean;limits:MemberLimits}
export interface API {operationId():string;request(path:string,options?:{method?:string;json?:GrantCommand}):Promise<unknown>}
export interface Client {pending():GrantCommand|null;run(command?:GrantCommand):Promise<MemberPermission>}
export interface Ports {document:Document;window:Window & typeof globalThis;api:API;path:string;storage:Pick<Storage,'getItem'|'setItem'|'removeItem'>;key:string;member:MemberPermission;t(key:string):string;onSaved():void|Promise<void>}
export interface Module {create(ports:Ports):HTMLElement;createClient(ports:Pick<Ports,'api'|'path'|'storage'|'key'>):Client}
