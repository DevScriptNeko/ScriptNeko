export interface Tag {id:string;name:string;color:string;revision:number;entry_count?:number;source?:'browser'|'mcp'|'ai'}
export interface TagState {success:true;revision:number;entry_revision:number;tags:Tag[];can_edit:boolean}
export interface TagEntry {id:number;document_id:string;file_key:string;unit_id:string;source_text:string|null;target_text:string|null;speaker:string|null;source_truncated?:boolean;target_truncated?:boolean}
export interface TagCommand {path:string;method:'POST'|'PATCH'|'PUT';json:Record<string,unknown> & {operation_id:string}}
export interface TagAPI {request(path:string,options?:{method?:string;json?:Record<string,unknown>}):Promise<unknown>}
export interface TagSelection {id:number;document_id:string;is_locked?:boolean|number}
export interface TagPorts {
    document:Document;window:Window & typeof globalThis;projectId:string;
    api:TagAPI;storage:Pick<Storage,'getItem'|'setItem'|'removeItem'>;storageKey:string;
    operationId():string;t(key:string,values?:Readonly<Record<string,string|number>>):string;
    openEntry(entry:TagEntry):void|Promise<void>;
}
export interface TagClient {
    pending():TagCommand|null;
    run(command?:TagCommand):Promise<unknown>;
    busy():boolean;
}
export interface TagController {show(entry:TagSelection|null):Promise<void>;refresh():Promise<void>;browse():Promise<void>;suspend():void;resume():void;dispose():void}
