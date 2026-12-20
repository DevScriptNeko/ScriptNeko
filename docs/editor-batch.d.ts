import type {EditorLifetime} from './editor-runtime';
import type {EditorFile} from './editor-files';
import type {Entry} from './frontend-sdk';
export type BatchKind = 'replace'|'copy-source';
export interface BatchOptions {
    only_empty?: boolean; find_text?: string; replace_with_text?: string;
    case_sensitive?: boolean; whole_word?: boolean; use_regex?: boolean;
    document_id?: string; entry_status?: string;
}
export interface BatchResult {success: boolean; code?: string; error?: string; uncertain?: boolean; entries?: Entry[]; count?: number}
export interface BatchRecord {
    options: Readonly<BatchOptions>;
    command?: Readonly<{operation_id: string; edits: ReadonlyArray<Readonly<{id: number; document_id: string; expected_revision: number; new_text: string}>>}>;
    plan?: Readonly<{count: number; preview: ReadonlyArray<Readonly<{file_key: string; unit_id: string; is_locked: boolean; old_text: string; new_text: string}>>}>;
}
export interface BatchClient {
    get(kind: BatchKind): Readonly<BatchRecord>|undefined; busy(kind: BatchKind): boolean;
    durable(): boolean; invalidate(kind: BatchKind): void;
    discard(kind: BatchKind): BatchResult;
    preview(kind: BatchKind, options: Readonly<BatchOptions>): Promise<BatchResult>;
    apply(kind: BatchKind): Promise<BatchResult>;
}
export interface BatchPorts {
    document: Document; window: Window & typeof globalThis; createLifetime(): EditorLifetime;
    client: BatchClient; getFiles(): ReadonlyArray<Readonly<EditorFile>>;
    acceptEntries(entries: ReadonlyArray<Readonly<Entry>>): void;
    refreshEntryView(): void; refreshFiles(): void;
    t(key: string): string; confirm(message: string): boolean|Promise<boolean>;
}
export interface BatchController {
    restoreBatchCommands(): void; invalidateBatchPreviews(): void;
    previewBulkReplace(): Promise<void>; copySourceToTarget(): Promise<void>; applyBulkReplace(): Promise<void>;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoBatchEditor: (ports: BatchPorts) => BatchController;}
