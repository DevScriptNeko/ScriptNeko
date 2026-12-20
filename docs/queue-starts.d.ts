/** Public queue presenters. Canonical project IDs are 32 lowercase hex digits.
 * Omitted projectId retries a retained destination, or starts globally if empty.
 * An explicit different destination rejects with code `scope_changed`.
 */
export interface QueueStartCommand { operation_id: string; project_id?: string; }
export interface QueueStartReceipt {
    success: true;
    operation_id: string;
    project_id: string | null;
    state: 'pending' | 'completed' | 'interrupted';
    total: number; pending: number; started: number; skipped: number; rejected: number;
    errors: Array<{project_id: string; folder: string; file_key: string; code: 'input' | 'changed'}>;
}
export interface QueuePreview {
    success: true; project_id: string | null; total: number; units: number;
    files: Array<{project_id: string; folder: string; file_key: string; action: 'create' | 'resume';
        units: number; status: 'ready' | 'empty' | 'rejected'; code: 'input' | 'changed' | null}>;
}
export interface QueueStartClient {
    run(projectId?: string): Promise<QueueStartReceipt>;
    pending(): {kind: 'queue_start'; command: QueueStartCommand} | null;
    busy(): boolean; suspend(): void; discard(): void;
}
export interface QueueStartUI {
    run(projectId?: string): Promise<QueueStartReceipt | null>;
    preview(projectId?: string): Promise<QueuePreview | null>;
    hasPending(projectId?: string): boolean;
    busy(): boolean; panel(): void; suspend(): void;
}
export interface QueueTransport {
    operationId(): string;
    request(path: string, options?: {json?: unknown; timeoutMs?: number}): Promise<unknown>;
}
export interface QueueClientOptions {
    api: QueueTransport; storage: Pick<Storage, 'getItem' | 'setItem'>; key: string;
    scope: readonly [installationId: string, accountId: string];
}
export interface QueueUIOptions extends QueueClientOptions {
    document: Document; t(key: string): string; alert(message: string): void;
    confirm(message: string): boolean; refresh(): Promise<unknown> | void; changed(): void;
}
declare global {
    var ScriptNekoQueueStarts: {
        createClient(options: QueueClientOptions & {progress?(receipt: QueueStartReceipt): void}): QueueStartClient;
        createUI(options: QueueUIOptions): QueueStartUI;
    };
}
