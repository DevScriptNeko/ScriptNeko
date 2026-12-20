/** Internal panel ports. Command persistence and receipt validation remain in ChatCommands. */
import type {EditorLifetime} from './editor-runtime';
export type ChatKind = 'user' | 'group';
export type ChatMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
export interface ChatMessage {
    id: number; from_user_id: number; from_username?: string; body: string; created_at: string;
}
export interface ChatPreview {
    id: number; from_user_id: number|null; from_username: string|null; excerpt: string; created_at: string;
}
export interface ChatContact {id: number; username: string; online?: boolean; unread?: number; last_message?: ChatPreview|null}
export interface ChatGroup {
    id: number; name: string; unread?: number; last_message?: ChatPreview|null;
    revision?: number; created_by?: number; members?: ChatContact[];
}
export interface ChatResult {
    success: boolean; code?: string; error?: string;
    count?: number; users?: ChatContact[]; groups?: ChatGroup[];
    messages?: ChatMessage[]; me?: number; next_before?: number | null;
    message?: ChatMessage; group_id?: number;
}
export interface ChatCommand {
    path: string; method: ChatMethod; pending: boolean;
    body: Readonly<Record<string, unknown> & {
        operation_id: string; name?: string; member_ids?: number[]; body?: string;
    }>;
}
export interface ChatCommands extends Iterable<[string, ChatCommand]> {
    get(key: string): ChatCommand | undefined;
    keys(): IterableIterator<string>;
}
export interface ChatCommandClient {
    readonly commands: ChatCommands;
    run(key: string, path: string, method: ChatMethod, body: Record<string, unknown>): Promise<ChatResult | null>;
    discard(key: string): ChatResult;
}
export interface Thread {
    kind: ChatKind; id: number; ready: boolean; incoming: ChatMessage[];
    messages: Map<number, ChatMessage>; nextBefore: number | null;
}
/** One independent conversation. The dock owns ordering; each window owns its reads and draft. */
export interface ChatWindow {
    key: string; kind: ChatKind; id: number; name: string; node: HTMLElement;
    input: HTMLTextAreaElement; messages: HTMLElement; emoji: HTMLElement;
    load: Thread | null; minimized: boolean; unread: number;
    readThrough: number; reading: boolean; readWanted: number; readGeneration: number;
    wasAtEnd: boolean; scrollToEndOnShow: boolean;
}
export interface ChatPorts {
    document: Document;
    createLifetime(): EditorLifetime;
    projectId: string;
    actorId: number|null;
    readSoundPreference(): string|null;
    writeSoundPreference(value: '1'|'0'): void;
    commandClient: ChatCommandClient;
    projectApi(path: string, method?: ChatMethod, body?: Record<string, unknown>): Promise<ChatResult>;
    accountApi(path: string): Promise<ChatResult>;
    closeNotifications(): void;
    navigateReference(reference: string): void;
    t(key: string, values?: Readonly<Record<string,string|number>>): string;
    esc(text: string): string;
    linkDialogueRefs(text: string): string;
    fmtChatTime(timestamp: string): string;
    toast(message: string, kind: 'ok' | 'err'): void;
    confirm(message: string): boolean | Promise<boolean>;
}
export interface ChatController {
    start(): void; open(id?: number, name?: string): Promise<void>; close(): void; closeActive(): void; showList(): void;
    selectUser(id: number, name: string): Promise<void>; selectGroup(id: number, name: string): Promise<void>;
    send(): Promise<void>; newGroup(): void; createGroup(): Promise<void>;
    manageGroup(options?: {preserveInput?: boolean}): Promise<void>;
    saveGroup(): Promise<void>; deleteGroup(): Promise<void>;
    toggleEmoji(event?: Event): void; insertEmoji(emoji: string): void;
    onReconnect(options?: {capture?: boolean}): void;
    onDirectMessage(data: unknown): void; onGroupMessage(data: unknown): void;
    onGroupCreated(data?: unknown): void; onGroupRemoved(data: unknown): void;
    onGroupRenamed(data: unknown): Promise<void>; onAccountStatus(data: unknown): void;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorChat: Readonly<{create(ports: ChatPorts): ChatController}>;}
