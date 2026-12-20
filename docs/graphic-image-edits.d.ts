import type {GraphicsApi,GraphicsStorage} from './project-graphics';
import type {ImageViewport} from './image-viewport';
export interface ImageEditSelection {graphic_id:string;version_id:string;expected_graphic_revision:number;expected_source_version_id:string;name:string;job_id?:string;}
export type ImageEditState='queued'|'running'|'received'|'ready'|'applied'|'failed'|'uncertain'|'cancelled';
export interface ImageEditJob {id:string;project_id:string;graphic_id:string;version_id:string;source_version_id:string;graphic_revision:number;applied_version_id:string|null;output:Record<string,unknown>|null;output_available:boolean;state:ImageEditState;revision:number;reserved_tokens:number;tokens_used:number;usage_known:boolean;error_code:string|null;provider:string;model:string;instruction:string;preserve_dimensions:boolean;warnings:string[];created_at:number;updated_at:number;}
export interface ImageEditorProvider {id:string;name:string;model_default:string;capability:{input_token_bound:number;output_token_bound:number};}
export interface ImageEditBudget {limits:{daily_tokens:number;monthly_tokens:number;daily_calls:number};used:{daily_tokens:number;monthly_tokens:number;daily_calls:number};}
export interface ImageEditConfig {success:true;providers:ImageEditorProvider[];can_start:boolean;can_apply:boolean;budget:Record<string,ImageEditBudget>;}
export interface GraphicImageEditorPorts {document:Document;window:Window & typeof globalThis & {ScriptNekoImageViewport:{create(ports:{document:Document;window:Window & typeof globalThis;viewport:HTMLElement;image:HTMLImageElement;toolbar:HTMLElement;t(key:string):string}):ImageViewport}};api:GraphicsApi;projectId:string;storage:GraphicsStorage;storageKey:string;t(key:string,values?:Record<string,string|number>):string;changed():void;}
export interface GraphicImageEditorController {open(selection:ImageEditSelection):void;close():void;dispose():void;}
export interface GraphicImageEditorModule {create(ports:GraphicImageEditorPorts):GraphicImageEditorController;}
