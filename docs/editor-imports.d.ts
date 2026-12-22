import type {EditorLifetime} from './editor-runtime';
import type {EditorFile} from './editor-files';
export type ImportSource = Readonly<{document_id?: string; source_key?: string}>;
export interface ImportChange {
    key: string; kind: 'new' | 'source_changed' | 'target_changed' | 'missing';
    possible_previous_source?: boolean;
    current?: {source_text?: string; target_text?: string|null; speaker?: string|null; unit_order?: number|null}|null;
    incoming?: {source?: string; target?: string|null; speaker?: string|null; order?: number}|null;
}
export interface ImportPlan {id: string | null; file_key: string; document_id: string; recipe_name: string; changes: ImportChange[]}
export type ImportCode = 'format'|'limit'|'encoding'|'configuration'|'storage';
export interface SyncItem {file_key?: string; source?: ImportSource; status: 'synchronized'|'review'|'error'; code?: string; import_code?: ImportCode; error?: string; count?: number}
export interface ImportResult {
    success: boolean; code?: string; import_code?: ImportCode; error?: string; uncertain?: boolean;
    results?: SyncItem[]; stopped?: boolean; partial?: boolean;
    files?: EditorFile[]; plan?: ImportPlan; current?: {recipes?: string[]; import_code?: ImportCode};
    operation_id?: string; entries?: unknown[];
}
export interface ImportPorts {
    document: Document; createLifetime(): EditorLifetime;
    request(path: string, method?: string, body?: Readonly<Record<string, unknown>>, options?: {timeoutMs: number}): Promise<ImportResult>;
    files(): ReadonlyArray<Readonly<EditorFile>>;
    selectedFileKey(): string | null;
    navigationToken(): string;
    selectionKey(): string;
    refreshSelection(): Promise<void>;
    toast(message: string, type: string): void;
    t(key: string, values?: Record<string, string | number>): string;
    confirm(message: string): boolean|Promise<boolean>;
}
export interface ImportController {
    syncAll(): Promise<void>;
    startupSync(): Promise<ImportResult>;
    openReview(recipeName?: string | null, selectedFile?: string | null, opener?: Element | null): Promise<void>;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorImports: Readonly<{create(ports: ImportPorts): ImportController}>;}
