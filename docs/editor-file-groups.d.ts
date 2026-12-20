import type {EditorLifetime} from './editor-runtime';
import type {EditorFile, FileResult} from './editor-files';
export interface FileGroup {id: number; group_name: string; revision: number; file_keys: string[]}
export interface GroupResult {success: boolean; error?: string; code?: string; groups?: FileGroup[]}
export interface GroupPorts {
    document: Document; createLifetime(): EditorLifetime;
    request(path: string, method?: string, body?: Readonly<Record<string, unknown>>): Promise<GroupResult>;
    readFiles(): Promise<FileResult>;
    selectFile(file: Readonly<EditorFile>): Promise<unknown>;
    operationId(): string;
    t(key: string): string; toast(message: string, type: string): void;
}
export interface GroupController {
    loadSidebar(): Promise<void>;
    loadSettings(options?: {preserveInput?: boolean}): Promise<void>;
    invalidateSettings(): void;
    cancelEdit(): void;
    selectAll(checked: boolean): void;
    save(): Promise<void>;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorFileGroups: Readonly<{create(ports: GroupPorts): GroupController}>;}
