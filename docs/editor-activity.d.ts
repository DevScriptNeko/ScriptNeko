import type {EditorLifetime} from './editor-runtime';
export interface ActivityRow {
    id: number; kind: string; entry_id: number; file_key: string; unit_id: string;
    username?: string; ip_address?: string; event_at?: string; edited_at?: string;
    comment_text?: string; old_text?: string; new_text?: string;
}
export interface ActivityResult {success: boolean; total?: number; edits?: ActivityRow[]; error?: string}
export interface ActivityPorts {
    document: Document; isAdmin: boolean; createLifetime(): EditorLifetime;
    request(path: string): Promise<ActivityResult>;
    prepare(): void; restoreView(): void; navigationToken(): string;
    navigate(target: Readonly<{file_key: string; entry_id: number}>, current: () => boolean): Promise<{success: boolean; error?: string}>;
    t(key: string): string; esc(text: string): string; fmtDate(date?: string): string;
}
export interface ActivityController {
    start(): void; open(): Promise<void>; close(keepCurrentView?: boolean): void;
    loadMore(): Promise<void>; hasMore(): boolean;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorActivity: Readonly<{create(ports: ActivityPorts): ActivityController}>;}
