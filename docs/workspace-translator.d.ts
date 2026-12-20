import type {QueueStartClient, QueueTransport} from './queue-starts';
import type {QueuePauseClient} from './queue-controls';
import type {EditorFile} from './editor-files';
import type {TranslationLive} from './editor-realtime';

export interface TranslationJob {
    id:string;project_id:string;file_key:string;
    state:'queued'|'running'|'paused'|'uncertain'|'failed'|'export_pending'|'completed'|'cancelled';
    progress:number;completed_units:number;total_units:number;cancel_requested:boolean;
    error_code:string|null;error_message:string|null;revision:number;
    document_id:string|null;created_at:number;updated_at:number;
}
export interface TranslationAttempt {id:string;job_id:string;file_key:string;batch_position:number;number:number;
    state:'dispatched'|'received'|'failed'|'uncertain';started_at:number;finished_at:number|null;provider:string;error_code:string|null;}
export interface TranslationExchange {
    job_id:string;attempt_id:string;batch_id:string;
    request:null|{system:string;user:string;source_locale:string;target_locale:string;provider:string;model:string|null;
        settings:Readonly<Record<string,unknown>>;timeout:number;attempt:number};
    response:null|{text:string;tokens:number};result:Readonly<Record<string,string>>|null;compacted_at:number|null;
}
export interface TranslationBatch {
    batch_id:string;batch_number:number;batch_position:number;job_id:string;file_key:string;provider:string;
    state:'sent'|'saving'|'translated'|'error'|'uncertain';unit_count:number;attempts_total:number;latest_attempt:TranslationAttempt;
}
export interface TranslationBatchDetail extends TranslationBatch {
    project_id:string;rows:null|ReadonlyArray<{unit_id:string;speaker:string|null;character_name:string|null;source:string;target:string|null}>;
    attempts:ReadonlyArray<TranslationAttempt>;page:number;per_page:number;compacted_at:number|null;
}
export interface BatchPage {project_id:string;file_key:string|null;page:number;per_page:number;filter:'all'|'error'|'success';total:number;items:TranslationBatch[];}
export type FileCommand = {job_id:string;revision:number;operation_id:string;action:'pause'|'resume'|'cancel';confirm_retry:boolean} |
    {project_id:string;file_key:string;previous_job_id:string|null;revision:number|null;operation_id:string;action:'create'|'reset';confirm_retry:boolean};
export interface FileAttempt {kind:'job_control'|'job_submission';destination:{project_id:string;file_key:string};command:FileCommand;label:string;}
export interface FileCommandClient {pending():Record<string,FileAttempt>;run(target:FileAttempt['destination'],command?:FileCommand,label?:string):Promise<unknown>;
    slot(target:FileAttempt['destination']):string;busy(key:string):boolean;discard(key:string):void;}
export interface TranslatorSnapshot {
    files:ReadonlyArray<EditorFile>;jobs:ReadonlyArray<TranslationJob>;
    project:{id:string;name:string;engine:string;status:'active'|'paused'|'draft'}|null;
}
export interface TranslatorPorts {
    document:Document;window:Window & typeof globalThis;projectId:string;isAdmin:boolean;
    live?: Readonly<TranslationLive>;
    api:QueueTransport & {request(path:string,options?:{json?:unknown;method?:string;signal?:AbortSignal;timeoutMs?:number}):Promise<unknown>};
    t(key:string,values?:Readonly<Record<string,string|number>>):string;
}
export interface TranslatorPresenter {
    open():Promise<void>;refresh():Promise<void>;suspend():void;dispose():void;
}
export interface TranslatorRuntime {
    ScriptNekoDialogs:typeof ScriptNekoDialogs;
    scriptNekoApi:TranslatorPorts['api'];
    ScriptNekoBrowserScope:{account(document:Document):readonly [string,string];key(scope:readonly string[],feature:string,version:number):string};
    ScriptNekoWorkspaceI18n:{text:TranslatorPorts['t']};
    ScriptNekoEditor?:{actions:{openFile(fileKey:string):Promise<unknown>|unknown}};
    ScriptNekoTranslationLive?:Readonly<TranslationLive>;
    ScriptNekoQueueStarts:{createClient(options:{api:QueueTransport;storage:Pick<Storage,'getItem'|'setItem'>;key:string;scope:readonly [string,string];progress?():void}):QueueStartClient};
    ScriptNekoQueueControls:{createClient(options:{api:QueueTransport;storage:Pick<Storage,'getItem'|'setItem'>;key:string;scope:readonly [string,string]}):QueuePauseClient};
    ScriptNekoJobControls:{createClient(options:{api:QueueTransport;storage:Pick<Storage,'getItem'|'setItem'>;key:string;scope:readonly [string,string]}):FileCommandClient};
}
declare global {const ScriptNekoWorkspaceTranslator:Readonly<{create(ports:TranslatorPorts):TranslatorPresenter;init():TranslatorPresenter|null}>;}
