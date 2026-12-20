export interface BudgetScope {limits:{daily_tokens:number;daily_calls:number;monthly_tokens:number};used:{daily_tokens:number;daily_calls:number;monthly_tokens:number;retained_tokens:number}}
export interface AssistantBudget {installation:BudgetScope & {unreconciled_calls:number};account:BudgetScope;membership:BudgetScope|null;reset_timezone:'UTC'}
export interface AppliedChanges {proposal_indexes:number[];entries:Array<{id:number;document_id:string;revision:number;target_text:string}>}
export interface TranslationSuggestion { entry_id:number;expected_revision:number;target_text:string;rationale:string; }
export interface GraphicAction {name:string;arguments:Record<string,unknown>;rationale:string;}
export interface GraphicsApplied {action_indexes:number[];results:Array<{action_index:number;result:Record<string,unknown>}>;retired_indexes?:number[];retired_reason?:string;}
export interface GraphicUpload {success:true;upload_id:string;state:'receiving'|'ready'|'consumed'|'cancelled';received_bytes:number;total_bytes:number;sha256:string;expires_at:number;chunk_bytes:number;}
export interface SelectedGraphicUpload {id:string;filename:string;size:number;sha256:string;expiresAt:number;}
export interface GraphicImageEditJob {id:string;project_id:string;graphic_id:string;version_id:string;state:string;revision:number;provider:string;model:string;instruction:string;reserved_tokens:number;tokens_used:number;usage_known:boolean;applied_version_id:string|null;output:Record<string,unknown>|null;warnings:string[];error_code:string|null;}
export interface GraphicsCapabilities {can_edit:boolean;can_review:boolean;can_comment:boolean;can_purge:boolean;}
export interface ImageInputCapability {max_images:number;max_bytes:number;max_edge:number;input_token_bound:number;mime_types:string[];}
export interface SelectedGraphicImage {graphicId:string;versionId:string;name:string;}
export interface SelectedDialogue {document_id:string;entry_id:number;}
export interface AssistantSelectionRequest {project_id:string;respond(selection:SelectedDialogue|null|Promise<SelectedDialogue|null>):void;}
export interface TagSuggestion { document_id:string;entry_id:number;expected_tag_revision:number;tag_ids:string[]; }
export interface ReviewItem { state:'created'|'applied'|'conflict';entry_id?:number;document_id?:string;run_id?:string;code?:string; }
export type AssistantNavigation = {project_id:string} & (
 {kind:'dialogue';document_id:string;file_key:string;entry_id:number} |
 {kind:'document';document_id:string;file_key:string} |
 {kind:'graphic';graphic_id:string} | {kind:'task';task_id:number} |
 {kind:'module';module:'dialogues'|'tasks'|'translation'|'characters'|'glossary'|'statistics'|'graphics'});
export interface AssistantNavigationResult {success:boolean;code?:'unsaved'|'unavailable';}
export interface AssistantNavigationRequest {project_id:string;navigation:AssistantNavigation;current():boolean;respond(value:AssistantNavigationResult|Promise<AssistantNavigationResult>):void;}
export interface AssistantNavigationGate {
 admit(turnId:string):void; clear():void;
 observe(turn:AssistantTurn,current:()=>boolean):Promise<boolean>;
}
export interface AssistantTurn {
 id:string;project_id:string;message:string;state:'queued'|'running'|'uncertain'|'failed'|'completed'|'cancelled';answer:string|null;
 proposals:TranslationSuggestion[];graphics_actions:GraphicAction[];tag_suggestions:TagSuggestion[];calls_used:number;tokens_used:number;usage_known:boolean;
 error_code:string|null;review_result:null|{proposals?:ReviewItem[];tags?:ReviewItem[];changes?:AppliedChanges;graphics_actions?:GraphicsApplied;image_edits?:Record<string,{version_id:string;operation_id:string}>};created_at:number;updated_at:number;
 provider:string;model:string;facts:Record<string,unknown>;
 navigation?:AssistantNavigation|null;
}
export interface AssistantProvider {id:string;name:string;model_default:string;model_suggestions?:string[];model_editable:boolean;output_token_limit:boolean;image_input:ImageInputCapability|null;}
export interface AssistantConfiguration {enabled:boolean;can_chat:boolean;cost_approved:boolean;providers:AssistantProvider[];defaults?:{provider:string;model:string};supports_tags:boolean;supports_apply:boolean;can_apply:boolean;supports_graphics:boolean;can_apply_graphics:boolean;graphics_capabilities:GraphicsCapabilities;can_start_image_edits:boolean;budget:AssistantBudget;}
export interface AssistantCommand {path:string;body:Record<string,unknown>&{operation_id:string};}
export interface AssistantShortcut {id:string;name:string;prompt:string;quickAction?:'recent_dialogues'|'weekly_progress';}
export interface AssistantApi {request(path:string,options?:{method?:string;json?:unknown;body?:FormData;signal?:AbortSignal}):Promise<unknown>;}
export interface AssistantCommandClient {pending():AssistantCommand|null;run(command?:AssistantCommand):Promise<Record<string,unknown>>;busy():boolean;}
export interface AssistantController {open():Promise<void>;close():void;toggle():void;refresh():Promise<void>;dispose():void;}
export interface AssistantRuntime {
 ScriptNekoDialogs:{confirm(message:string,options:{tone:string}):Promise<boolean>};
 ScriptNekoBrowserScope:{account(document:Document):unknown;key(scope:unknown,name:string,version:number):string};
 scriptNekoApi:AssistantApi;I18N:{t(key:string,values?:Record<string,string|number>):string};
 ScriptNekoAiAssistant?:{init():AssistantController|null;navigation(value:unknown):value is AssistantNavigation};
}
export interface AssistantPorts {
 document:Document;window:Window & typeof globalThis & AssistantRuntime;api:AssistantApi;projectId:string;canAccess:boolean;
 storage:Pick<Storage,'getItem'|'setItem'|'removeItem'>;storageKey:string;t:(key:string,values?:Record<string,string|number>)=>string;
 shortcutsStorage?:Pick<Storage,'getItem'|'setItem'>;shortcutsKey?:string;
 selectedDialogue?:()=>SelectedDialogue|null|Promise<SelectedDialogue|null>;
 navigate?:(target:AssistantNavigation,current:()=>boolean)=>Promise<AssistantNavigationResult>;
}
declare global {interface DocumentEventMap {'editor:assistant-navigation-request':CustomEvent<AssistantNavigationRequest>;}}
