/** Internal account notification controller; pagination never grants authority. */
export interface Notification {
    id: number; project_id: string; target_kind: 'task' | 'entry' | 'graphic' | 'none';
    from_user_id: number | null; from_username: string | null; message: string;
    is_read: 0 | 1; created_at: string; project_label: string;
    document_id: string | null; file_key: string | null; entry_id: number | null;
    unit_id: string | null; task_id: number | null; target_available: boolean; editor_url: string | null;
}
export interface Feed {
    success: true; notifications: Notification[]; unread: number; snapshot: string; next_cursor: string | null;
}
export interface Failure { success: false; error?: string; code?: string; uncertain?: boolean; }
export interface Position { focused: string | null | undefined; id: string | undefined; offset: number; top: number; }
export interface Ports {
    document: Document;
    api(path: string, options?: {method?: string; json?: unknown}): Promise<unknown>;
    t(key: string): string;
    fmtDate(value: string): string;
    toast(message: string, kind: string): void;
    navigate(notification: Notification): Promise<boolean | undefined>;
    navigationToken(): unknown;
    createLifetime(): import('./editor-runtime.d.ts').EditorLifetime;
}
export interface Controller {
    loadNotifications(): Promise<void>;
    renderNotifList(rows: Notification[]): void;
    toggleNotifDropdown(): Promise<void>;
    closeNotifDropdown(): void;
    openNotif(notification: Notification): Promise<void>;
    markAllNotifsRead(): Promise<void>;
    invalidate(): void;
    suspend(): void;
    resume(): void;
    dispose(): void;
}
declare global { function ScriptNekoNotifications(ports: Ports): Controller; }
