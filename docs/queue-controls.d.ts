import type {QueueClientOptions, QueueUIOptions} from './queue-starts';

export interface QueuePauseCommand { operation_id: string; revision: string; project_id?: string; }
export interface QueuePauseScope {
    success: true; project_id: string | null; revision: string; count: number; pending_starts: number;
}
export interface QueuePauseReceipt {
    success: true; operation_id: string; project_id: string | null; revision: string;
    affected: number; paused: number; pause_requested: number; interrupted_starts: number; replayed: boolean;
}
export interface QueuePauseClient {
    run(projectId?: string): Promise<QueuePauseReceipt>;
    pending(): {kind: 'queue_pause'; command: QueuePauseCommand; expected: {count: number; pending_starts: number}} | null;
    busy(): boolean; discard(): void;
}
export interface QueuePauseUI {
    run(projectId?: string): Promise<QueuePauseReceipt | null>;
    hasPending(projectId?: string): boolean; busy(): boolean; panel(): void;
}
declare global {
    var ScriptNekoQueueControls: {
        createClient(options: QueueClientOptions): QueuePauseClient;
        createUI(options: QueueUIOptions): QueuePauseUI;
    };
}
