import type {GraphicsApi,GraphicsStorage} from './project-graphics';

export interface LocalImageSelection {graphic_id:string;version_id:string;expected_graphic_revision:number;expected_source_version_id:string;name:string;}
export type LocalImageKind='selection'|'open'|'import'|'discard';
export type LocalImageState='selecting'|'opening'|'opened'|'importing'|'imported'|'discarding'|'discarded'|'selected'|'cancelled'|'failed'|'uncertain';
export interface LocalImageReceipt {success:true;operation_id:string;kind:LocalImageKind;state:LocalImageState;revision:number;program:{filename:string}|null;error:{code:string;message:string}|null;session_id:string|null;version_id:string|null;}
export interface LocalImageCommand {operation_id:string;kind:LocalImageKind;graphic_id:string;path:string;body:Record<string,unknown>;}
export interface LocalImageRecord {pending:LocalImageCommand|null;sessions:Record<string,string>;}
export interface GraphicLocalEditorPorts {document:Document;window:Window & typeof globalThis;api:GraphicsApi;projectId:string;storage:GraphicsStorage;storageKey:string;t(key:string,values?:Record<string,string|number>):string;changed():void;}
export interface GraphicLocalEditorController {open(selection:LocalImageSelection):void;close():void;dispose():void;}
export interface GraphicLocalEditorModule {create(ports:GraphicLocalEditorPorts):GraphicLocalEditorController;}
