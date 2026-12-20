export type TeamRole = 'translator' | 'proofreader' | 'lore' | 'coordinator';
export type TeamKind = 'dialogues' | 'graphics';
export interface RoleSettings {enabled:boolean;provider:string;model:string;prompts:Record<TeamKind,string>}
export interface TeamSettings {enabled:boolean;preset:'fast_translation'|'review_existing'|'full_localization';roles:Record<TeamRole,RoleSettings>;max_rounds:number;max_calls:number;token_budget:number}
export interface TeamConfiguration {success:true;project_id:string;revision:string;settings:TeamSettings;presets:Array<{id:TeamSettings['preset'];settings:TeamSettings}>;providers:Array<{id:string;name?:string;model_editable?:boolean;model_default?:string;model_suggestions?:string[]}>;can_configure:boolean;can_start:boolean;graphics_available?:boolean}
export interface TeamRun {id:string;kind:TeamKind;state:string;revision:number;document_id:string|null;entry_keys:string[];calls_used:number;settings:TeamSettings;tokens_used:number;tokens_reserved:number;usage_known:boolean;error_code?:string|null;created_at:number;updated_at:number;roles?:Partial<Record<TeamRole,{provider:string;model:string}>>;actor_username?:string|null;demo?:boolean;graphic_ids?:string[];item_count?:number}
export interface GraphicsWorkflowRun extends Omit<TeamRun,'kind'|'settings'|'roles'> {kind:'graphics';workflow:'graphics_localization';mode:'detect_only'|'localize';settings:import('./graphics-ai-workspace').GraphicsAISettings;roles?:Partial<Record<'graphic_detector'|'graphic_editor'|'graphic_quality',{provider:string;model:string}>>;}
export type AnyTeamRun=TeamRun|GraphicsWorkflowRun;
export interface GraphicsAnalysisSummary {has_text:boolean|null;languages:Array<{code:string;confidence:number}>;confidence:number;scope_coverage:number;truncated:boolean;uncertainties:string[];quality:Record<string,boolean|null>|null;}
export interface GraphicsWorkflowItem {graphic_id:string;position:number;source_version_id:string;stage:'detect'|'edit'|'quality'|'publish'|'done';state:'pending'|'running'|'waiting'|'completed'|'skipped'|'failed';analysis_cache_key:string|null;quality_cache_key:string|null;image_job_id:string|null;result:{detect?:GraphicsAnalysisSummary;quality?:GraphicsAnalysisSummary;cache_hit?:boolean;detected_text?:string;image_tokens?:number;localized_version_id?:string;reason?:string;[key:string]:unknown};error_code:string|null;revision:number;name:string;}
/** Languages belong to the frozen run context, including historical/imported runs. */
export interface GraphicsWorkflowDetail {mode:'detect_only'|'localize';source_locale:string;target_locale:string;items:GraphicsWorkflowItem[];}
export interface TeamExecutionResult {action:string;resource:'graphic'|'comment'|'tag'|'task'|'version';id:string|number|null;revision:number|null}
export interface TeamExecution {decision:'accept'|'revise'|'escalate';outcome:'applied'|'unchanged'|'skipped';reason:string|null;role:string;operation_id:string|null;result_revision:number|null;results:TeamExecutionResult[]}
export interface ProposalCommon {id:string;run_id:string;rationale:string;diagnostics:unknown[];state:string;revision:number;base_revision:number;role:string;stale:boolean;execution:TeamExecution|null;task_id?:number|null}
export interface DialogueProposal extends ProposalCommon {kind:'dialogues';entry_id:number;document_id:string;unit_id:string;speaker:string|null;source_text:string;target_before:string;proposed_text:string;current_entry_revision:number|null;current_text:string|null}
export interface GraphicAction {name:string;arguments:Record<string,unknown>}
export interface GraphicProposal extends ProposalCommon {kind:'graphics';graphic_id:string;graphic_name:string;actions:GraphicAction[];evidence:Record<string,unknown>;prepared_upload?:{upload_id:string;filename:string}|null}
export type TeamProposal = DialogueProposal | GraphicProposal;
export interface TeamDetail {success:true;run:AnyTeamRun;entries:TeamEntry[];proposals:TeamProposal[];attempts:Record<string,unknown>[];graphics_workflow?:GraphicsWorkflowDetail}
export interface TeamDemoRun extends TeamRun {display_name:string;summary:string;demo:true}
export interface TeamDemoSample {readonly document_id:string;readonly file_key:string;readonly entries:readonly TeamEntry[]}
export interface TeamDemoSourceLabel {readonly file_key:string;readonly speaker:string|null;readonly unit_id:string}
export interface TeamDemoDetail extends TeamDetail {run:TeamDemoRun;readonly source_labels:Readonly<Record<string,TeamDemoSourceLabel>>}
export interface TeamDemoRuntime {ScriptNekoAiTeamDemo:Readonly<{create(t:TeamPorts['t'],samples:readonly TeamDemoSample[]):TeamDemoDetail[]}>}
export interface TeamEntry {id:number;revision:number;source_text:string;target_text:string;speaker:string|null;unit_id:string}
export interface TeamGraphic {id:string;revision:number;name:string;source_text:string;current_source_version_id:string|null}
export interface TeamCommand {path:string;method:'POST'|'PATCH';payload:Record<string,unknown>}
export interface TeamAPI {operationId():string;request(path:string,options?:{method?:string;json?:unknown;body?:FormData;signal?:AbortSignal}):Promise<unknown>}
export interface TeamCommandClient {pending():TeamCommand|null;busy():boolean;run(command?:TeamCommand):Promise<unknown>}
export interface TeamPorts {document:Document;window:Window & typeof globalThis;projectId:string;isAdmin:boolean;api:TeamAPI;storage:Pick<Storage,'getItem'|'setItem'|'removeItem'>;storageKey:string;t(key:string,values?:Record<string,string|number>):string;live?:import('./editor-realtime').TranslationLive}
export interface TeamPresenter {open(options?:{historyKind?:TeamKind;runId?:string}):Promise<void>;refresh():Promise<void>;suspend():void;dispose():void}
export interface TeamRuntime extends TeamDemoRuntime {scriptNekoApi:TeamAPI;ScriptNekoBrowserScope:{account(document:Document):readonly[string,string];key(scope:readonly string[],feature:string,version:number):string};I18N:{t:TeamPorts['t']};ScriptNekoDialogs:{confirm(message:string,options?:{tone?:string}):Promise<boolean>};ScriptNekoTranslationLive?:import('./editor-realtime').TranslationLive;ScriptNekoGraphicsAI?:import('./graphics-ai-workspace').GraphicsAIModule}
declare global {const ScriptNekoAiTeam:Readonly<{createCommandClient(options:{api:TeamAPI;storage:TeamPorts['storage'];key:string;scope:string}):TeamCommandClient;create(ports:TeamPorts):TeamPresenter;init():TeamPresenter|null;contract:Readonly<{analysis(value:unknown):value is GraphicsAnalysisSummary;run(value:unknown):value is AnyTeamRun;detail(value:unknown):value is TeamDetail}>}>}
