import type {ApiClient} from './frontend-sdk';

export interface CoverDescriptor {revision:string;mime:string;size:number;sha256:string;}
export interface CoverState {success:true;project_id:string;revision:string;cover:CoverDescriptor|null;operation_id?:string;}
export interface CoverAttempt {file:File|null;revision:string;operation_id:string;digest:string|null;}
export interface CoverPorts {
    document:Document;window:Window & typeof globalThis;api:ApiClient;projectId:string;isAdmin:boolean;t(key:string):string;
}
export interface CoverController {open():void;suspend():void;dispose():void;}
export interface CoverRuntime {scriptNekoApi:ApiClient;I18N:{t(key:string):string};}
