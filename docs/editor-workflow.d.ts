import type {EditorLifetime} from './editor-runtime';
import type {EditorFile, PipelineStatus} from './editor-files';
export interface WorkflowSnapshot {
    document_id: string; file_key: string; revision: number; pipeline_status: PipelineStatus;
    assigned_to: Readonly<{user_id: number; username: string}> | null;
}
export interface WorkflowUser {
    id: number; username: string; role: string; is_active: boolean | number;
    roles?: ReadonlyArray<string>; effective_roles?: ReadonlyArray<string>;
}
export interface WorkflowResult {
    success: boolean; code?: string; error?: string;
    workflow?: WorkflowSnapshot; users?: WorkflowUser[];
}
export interface WorkflowSelection {
    generation: number; file: Readonly<EditorFile> | null;
    entry: Readonly<{id: number; unit_id?: string | null; entry_status: PipelineStatus}> | null;
}
export interface WorkflowPorts {
    document: Document; createLifetime(): EditorLifetime;
    request(path: string, method?: string, body?: Readonly<Record<string, unknown>>): Promise<WorkflowResult>;
    selection(): WorkflowSelection;
    isSelected(selection: WorkflowSelection): boolean;
    findFile(fileKey: string): Readonly<EditorFile> | undefined;
    refreshFiles(): Promise<unknown>;
    applyWorkflow(snapshot: Readonly<WorkflowSnapshot>): void;
    writeEntryStatus(entryId: number, status: PipelineStatus): Promise<WorkflowResult>;
    nextEntry(): void;
    maxStage(): number;
    operationId(): string;
    t(key: string, values?: Readonly<Record<string,string|number>>): string; toast(message: string, type: string): void;
}
export interface WorkflowController {
    start(): void;
    read(file: Readonly<{file_key: string; document_id?: string | null}>): Promise<WorkflowResult>;
    loadUsers(): Promise<void>;
    users(): ReadonlyArray<Readonly<WorkflowUser>>;
    render(): void;
    setStatus(value: string): Promise<boolean>;
    advance(): Promise<void>;
    openAssignment(event: Event, fileKey: string): Promise<void>;
    closeAssignment(restoreFocus?: boolean): void;
    assignmentTriggerId(): string | null;
    assignmentControlId(fileKey: string): string;
    writingFile(fileKey: string): boolean;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorWorkflow: Readonly<{create(ports: WorkflowPorts): WorkflowController}>;}
