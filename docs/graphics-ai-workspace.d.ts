export type GraphicsAIMode='detect_only'|'localize';
export type GraphicsAIRole='detector'|'editor'|'quality';
export interface GraphicsAIRoleSettings {provider:string;model:string;instruction:string;}
export interface GraphicsAISettings {
 enabled:boolean;mode:GraphicsAIMode;
 detector:GraphicsAIRoleSettings;editor:GraphicsAIRoleSettings;quality:GraphicsAIRoleSettings;
 tag_name:string;min_confidence:number;max_assets:number;max_calls:number;token_budget:number;max_image_jobs:number;preserve_dimensions:true;
}
export interface GraphicsAIProvider {id:string;name:string;model_default:string;model_suggestions?:string[];model_editable?:boolean;}
export interface GraphicsAIConfiguration {
 /** Derived from the project language pair; never part of mutable workflow settings. */
 success:true;project_id:string;revision:string;settings:GraphicsAISettings;source_locale:string;target_locale:string;
 can_configure:boolean;can_start:boolean;providers:GraphicsAIProvider[];image_editors:GraphicsAIProvider[];operation_id?:string;
}
export interface GraphicsAIFilters {q?:string;status?:string;tag_id?:string;assigned_to?:string;sort?:string;archived?:string;}
export interface GraphicsAIScopeSnapshot {graphic_ids:string[];filters:GraphicsAIFilters;}
export type GraphicsAIScope={kind:'selected';graphic_ids:string[]}|{kind:'filtered';filters:GraphicsAIFilters}|{kind:'all'};
export interface GraphicsAICommand {path:string;method:'PATCH'|'POST';payload:Record<string,unknown>;}
export interface GraphicsAIReceipt {success:true;operation_id?:string;run?:{id:string;kind:'graphics'};}
export interface GraphicsAIAPI {operationId():string;request(path:string,options?:{method?:string;json?:unknown;signal?:AbortSignal}):Promise<unknown>;}
export type GraphicsAIStorage=Pick<Storage,'getItem'|'setItem'|'removeItem'>;
export interface GraphicsAICommandClient {pending():GraphicsAICommand|null;busy():boolean;run(command?:GraphicsAICommand):Promise<GraphicsAIConfiguration|GraphicsAIReceipt>;}
export interface GraphicsAIPorts {
 document:Document;window:Window & typeof globalThis;projectId:string;api:GraphicsAIAPI;storage:GraphicsAIStorage;storageKey:string;
 t(key:string,values?:Record<string,string|number>):string;readScope():GraphicsAIScopeSnapshot;
}
export interface GraphicsAIPresenter {open():Promise<void>;refresh():Promise<void>;suspend():void;dispose():void;}
export interface GraphicsAIRuntime {
 ScriptNekoGraphicsAI:Readonly<GraphicsAIModule>;
 scriptNekoApi:GraphicsAIAPI;I18N:{t:GraphicsAIPorts['t']};
 ScriptNekoBrowserScope:{editor(document:Document,projectId:string):readonly string[];key(scope:readonly string[],feature:string,version:number):string};
 ScriptNekoProjectGraphics:{init():{scopeSnapshot():GraphicsAIScopeSnapshot}|null};
}
export interface GraphicsAIModule {
 settings(value:unknown):value is GraphicsAISettings;
 configuration(value:unknown):value is GraphicsAIConfiguration;
 createCommandClient(ports:{api:GraphicsAIAPI;storage:GraphicsAIStorage;key:string;scope:string}):GraphicsAICommandClient;
 create(ports:GraphicsAIPorts):GraphicsAIPresenter;init():GraphicsAIPresenter|null;
}
declare global {const ScriptNekoGraphicsAI:Readonly<GraphicsAIModule>;}
