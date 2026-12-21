/** Project Package HTTP v1. Session/CSRF authorization is required.
 * IDs are new per import; a package never grants project access. */
type PackageOperationId = string;
type PackageStatus = 'queued' | 'exporting' | 'uploading' | 'validating'
    | 'preview' | 'importing' | 'completed' | 'failed' | 'expired';
interface PackagePreview {
    format:'scriptneko-project';version:4;
    digest: string;
    project: {name:string;source_locale:string;target_locale:string;engine:string;status:string;prompt_mode:string};
    source: {project_id:string;folder:string;created_at:string;schema_version:number};
    counts: Record<string,number>;
    character_count:number;
    glossary_counts:Record<string,{terms:number;conflicts:number}>;
    participants:ReadonlyArray<{id:string;label:string}>;
    recipes:ReadonlyArray<{name:string;template_type:string;file_extension:string;schema_version:number}>;
    extensions:ReadonlyArray<{plugin_id:string;plugin_version:string;data_version:number}>;
    files:number;bytes:number;ai_history:number;
    options:{chat:boolean;ai_history:boolean};
    native_game_assets:{profile_id:string;profile_version:string;sources:number;bytes:number}|null;
    warnings:ReadonlyArray<{code:string;name:string}>;
}
interface PackageOperation {
    id:PackageOperationId;kind:'export'|'import';status:PackageStatus;
    revision:number;phase:string;progress:number;error_code:string|null;
    summary:PackagePreview|{counts:Record<string,number>}|null;
    result:PackageExportResult|PackageImportResult|null;
}
interface PackageExportResult {
    filename:string;sha256:string;size:number;project_id:string;
    project_name?:string;created_at?:string;options?:{chat:boolean;ai_history:boolean};
}
interface PackageExtensionWarning {code:string;plugin_id:string}
interface PackageImportResult {project_id:string;folder:string;name:string;url:string;counts:Record<string,number>;warnings:PackageExtensionWarning[]}
interface PackageOperationResponse {success:true;operation:PackageOperation}
interface PackageExportCommand {operation_id:PackageOperationId;include_chat?:boolean;include_ai_history?:boolean}
interface PackageUploadCommand {operation_id:PackageOperationId;filename:string;size:number}
interface PackageApplyCommand {name?:string|null;actor_map?:Record<string,number>}
interface PackageRetainedExtension {
    plugin_id:string;plugin_version:string;data_version:number;
    status:'inactive'|'pending'|'active';
}
interface PackageAIJob {
    file_key:string;provider:string;state:string;created_at:number;updated_at:number;error_code:string|null;
}
interface PackageAIList {
    success:true;items:ReadonlyArray<{position:number;job:PackageAIJob;attempts:number}>;
    total:number;limit:number;offset:number;
}
interface PackageAISent {
    system:string;user:string;source_locale:string;target_locale:string;
    timeout:number;model:string|null;surface:string;
}
interface PackageAIAttempt {
    position:number;batch_number:number|null;number:number;state:string;
    started_at:number;finished_at:number|null;error_code:string|null;
    response_text:string|null;response_tokens:number|null;sent:PackageAISent|null;
    rows:ReadonlyArray<{unit_id:string;speaker:string|null;character_name:string|null;source:string;target:string|null}>|null;
}
interface PackageAIHistory {
    version:1;job:PackageAIJob;participant:string|null;attempts:PackageAIAttempt[];
}
interface PackageAIDetail {success:true;history:PackageAIHistory;username:string|null}
