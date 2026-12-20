import type {EditorLifetime} from './editor-runtime';
export type PipelineStatus = 'untranslated' | 'translated' | 'edited' | 'approved';
export type FileStatusFilter = 'all' | PipelineStatus;
export interface EditorFile {
    file_key: string; filename?: string; document_id: string | null;
    entry_count: number; translated_count: number; pipeline_status: PipelineStatus;
    workflow_revision: number; missing?: boolean; has_attachment?: boolean;
    assigned_to: Readonly<{user_id: number | null; username: string}> | null;
}
export interface FileResult {success: boolean; files?: EditorFile[]; code?: string; error?: string}
export interface FilePorts {
    document: Document; isAdmin: boolean;
    createLifetime(): EditorLifetime;
    readCatalog(): Promise<FileResult>;
    selectedFileKey(): string | null;
    assignmentTriggerId(): string | null;
    assignmentControlId(fileKey: string): string;
    assign(event: Event, fileKey: string): void;
    select(file: Readonly<EditorFile>): Promise<boolean | undefined>;
    acceptSelectedWorkflow(file: Readonly<EditorFile> | undefined): void;
    advancedFileKeys(): ReadonlySet<string> | null;
    currentUserName(): string;
    refreshPresence(): void;
    resumeStartup(): Promise<void>;
    t(key: string): string; esc(text: string): string;
}
export interface FileController {
    refresh(): Promise<FileResult | null>;
    snapshot(): ReadonlyArray<Readonly<EditorFile>>;
    find(fileKey: string): Readonly<EditorFile> | undefined;
    available(): boolean;
    filter(): void;
    selectionChanged(): void;
    setStatus(status: FileStatusFilter): void;
    mineOnly(): boolean;
    toggleMine(): void;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorFiles: Readonly<{create(ports: FilePorts): FileController}>;}
