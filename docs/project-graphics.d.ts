import type {LanguagePicker,LanguagePickerApi} from './translation-language-picker';
import type {ImageViewport} from './image-viewport';
import type {TextReferenceModule} from './text-references';
import type {GraphicImageEditorModule} from './graphic-image-edits';
import type {GraphicLocalEditorModule} from './graphic-local-editor';

export type GraphicsStatus = 'not_started'|'todo'|'in_progress'|'in_review'|'approved';
export type GraphicsReview = 'draft'|'in_review'|'approved'|'changes_requested';
export interface GraphicTag {id:string;name:string;color:string;revision:number;}
export interface GraphicVersion {
    id:string;graphic_id:string;project_id:string;kind:'source'|'localized';locale:string;number:number;
    filename:string;mime:'image/png'|'image/jpeg';size:number;sha256:string;width:number;height:number;
    source_version_id:string|null;created_by:number|null;creator_username:string|null;created_at:number;
    review_state:GraphicsReview;review_revision:number;review_reason:string;stale:boolean;purged?:boolean;
}
export interface GraphicLocalization {
    locale:string;target_text:string;notes:string;status:GraphicsStatus;revision:number;
    current_version_id:string|null;approved_version_id:string|null;stale:boolean;
    current_review_state:GraphicsReview|null;current_review_revision:number|null;
}
export interface ProjectGraphic {
    id:string;project_id:string;name:string;game_path:string;description:string;category:string;source_text:string;
    assigned_to:number|null;assignee_username:string|null;archived:boolean;purged?:boolean;revision:number;tag_revision:number;
    current_source_version_id:string|null;created_by:number|null;creator_username:string|null;created_at:number;updated_at:number;
    tags:GraphicTag[];version_count:number;comment_count:number;open_task_count:number;
    source:GraphicVersion|null;localization:GraphicLocalization|null;status:GraphicsStatus;
}
export interface GraphicComment {
    id:string;graphic_id:string;version_id:string|null;body:string;revision:number;user_id:number|null;
    username:string|null;created_at:number;updated_at:number;can_edit:boolean;
}
export interface GraphicTask {id:string;task_id:number;title:string;status:string;version_id:string|null;comment_id:string|null;}
export interface GraphicsTaskChoice {id:number;title:string;status:'todo'|'in_progress'|'resolved';}
export interface GraphicActivity {id:string;graphic_id:string;version_id:string|null;user_id:number|null;username:string|null;action:string;changes:Record<string,unknown>;created_at:number;}
export interface GraphicsCapabilities {can_edit:boolean;can_review:boolean;can_comment:boolean;can_purge:boolean;}
export interface GraphicsMember {id:number;username:string;}
export interface GraphicList {
    success:true;project_id:string;graphics:ProjectGraphic[];total:number;limit:number;offset:number;locale:string;
    capabilities:GraphicsCapabilities;members:GraphicsMember[];
    usage:{bytes:number;files:number;max_bytes:number;max_files:number};
}
export interface GraphicDetail {success:true;project_id:string;locale:string;graphic:ProjectGraphic;localizations:GraphicLocalization[];capabilities:GraphicsCapabilities;members:GraphicsMember[];}
export interface GraphicNeighbors {success:true;project_id:string;graphic_id:string;position:number|null;total:number;previous_id:string|null;next_id:string|null;}
export interface GraphicsApi {
    request(path:string,options?:{method?:string;json?:unknown;body?:FormData;signal?:AbortSignal;timeoutMs?:number;cache?:RequestCache}):Promise<unknown>;
    raw(path:string,options?:RequestInit):Promise<Response>;
    operationId():string;
}
export interface GraphicsFileDescriptor {name:string;size:number;sha256:string;type:string;}
export interface GraphicsCommand {path:string;method:'POST'|'PATCH';data:Record<string,unknown>;file?:GraphicsFileDescriptor;}
/** POST /graphics/{graphic_id}/versions/{version_id}/delete. Originals are never admitted. */
export interface DeleteGraphicVersionCommand {
    operation_id:string;expected_revision:number;expected_review_revision:number;expected_localization_revision:number;
}
export interface GraphicsReceipt extends Record<string,unknown> {success:true;operation_id:string;graphic?:ProjectGraphic;version?:GraphicVersion;comment?:GraphicComment;tag?:GraphicTag;}
export interface GraphicsStorage {getItem(key:string):string|null;setItem(key:string,value:string):void;removeItem(key:string):void;}
export interface GraphicsCommandClient {
    pending():GraphicsCommand|null;
    busy():boolean;
    run(command?:GraphicsCommand,file?:File):Promise<GraphicsReceipt>;
    describeFile(file:File):Promise<GraphicsFileDescriptor>;
}
export interface GraphicsClientPorts {
    api:GraphicsApi;storage:GraphicsStorage;key:string;base:string;
    crypto:Crypto;FormData:typeof FormData;
}
export interface GraphicsPorts {
    document:Document;window:Window & typeof globalThis & GraphicsRuntime;
    api:GraphicsApi;projectId:string;sourceLocale:string;targetLocale:string;enabled:boolean;isAdmin?:boolean;
    storage:GraphicsStorage;storageKey:string;t(key:string,values?:Record<string,string|number>):string;
}
export interface GraphicsController {open():void;suspend():void;refresh():void;dispose():void;scopeSnapshot():{graphic_ids:string[];filters:Record<string,string>};navigationReady():boolean;navigate(graphicId:string):Promise<boolean>;}
export type NativePreviewPorts = Pick<GraphicsPorts,'document'|'window'|'api'|'targetLocale'|'storage'|'storageKey'|'t'> & {
    base:string; changed():void;
};
export interface NativePreviewController {
    update(graphic:ProjectGraphic|undefined,locale:string,available:boolean,selectedVersion:string,locked:boolean):void;
    close():void;
    dispose():void;
}
export interface GraphicsRuntime {
    ScriptNekoNativePreview?:{create(ports:NativePreviewPorts):NativePreviewController|null};
    ScriptNekoGraphicImageEditor?:GraphicImageEditorModule;
    ScriptNekoGraphicLocalEditor?:GraphicLocalEditorModule;
    ScriptNekoPresence?:{snapshot(projectId:string):ReadonlyArray<Readonly<import('./editor-realtime').Participant>>};
    ScriptNekoAiRoleAvatar?:{create(document:Document,role:string):HTMLSpanElement};
    ScriptNekoTextReferences:TextReferenceModule;
    scriptNekoApi:GraphicsApi;
    I18N:{t(key:string,values?:Record<string,string|number>):string};
    ScriptNekoLanguagePicker:LanguagePickerApi;
    ScriptNekoImageViewport:{create(ports:{document:Document;window:Window & typeof globalThis;viewport:HTMLElement;image:HTMLImageElement;toolbar:HTMLElement;t(key:string):string}):ImageViewport};
    ScriptNekoDialogs:{confirm(message:string,options?:{tone?:'warning'|'danger'|'normal'}):Promise<boolean>};
    ScriptNekoBrowserScope:{editor(document:Document,projectId:string):ReadonlyArray<string>;key(scope:ReadonlyArray<string>,feature:string,version:number):string};
    ScriptNekoProjectGraphics:GraphicsModule;
}
export interface GraphicsModule {
    create(ports:GraphicsPorts):GraphicsController;
    createCommandClient(ports:GraphicsClientPorts):GraphicsCommandClient;
    init():GraphicsController|null;
}
export type GraphicsLanguagePicker=LanguagePicker;
