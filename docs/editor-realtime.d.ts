/** Internal transport ports; the existing PresenceClient is the sole presence protocol implementation. */
export interface Participant {
    participant_id: string; name: string; color: string; is_admin: boolean;
    user_id: number | null; file_key: string | null; document_id: string | null; entry_id: number | null;
    kind?: 'ai'; role?: 'translator' | 'proofreader' | 'lore' | 'coordinator' | 'graphic_detector' | 'graphic_editor' | 'graphic_quality'; entry_ids?: number[];
    resource_kind?: 'dialogues' | 'graphics';graphic_id?:string|null;graphic_ids?:string[];
}
export interface Socket {
    connected: boolean;
    readonly io?: {readonly engine?: {
        readonly id?: string;
        readonly transport?: {readonly name: string; close?(): void};
        readonly opts?: {readonly hostname: string; readonly port: string | number;
            readonly secure: boolean; readonly path: string};
    }};
    on(event: string, callback: (data: unknown) => void): void;
    off(event: string, callback: (data: unknown) => void): void;
    connect(): void;
    disconnect(): void;
    timeout(ms: number): {emit(event: string, body: unknown,
        callback: (error: unknown, result: unknown) => void): void};
}
export interface PollingReleasePorts {
    origin: string;
    fetch(url: string, options: RequestInit): Promise<unknown>;
}
export interface PollingTransport {
    readonly opts: {extraHeaders?: HeadersInit; withCredentials?: boolean};
    readonly readyState: string;
    uri(): string;
    onData(body: string): void;
    onError(message: string, reason: unknown): void;
}
export type PollingTransportConstructor = new (options: unknown) => PollingTransport;
export interface PollingModule {
    io(options?: Record<string, unknown>): Socket;
    Fetch: PollingTransportConstructor;
}
export type PollingEngine = NonNullable<NonNullable<Socket['io']>['engine']>;
export interface PollingLoaderPorts extends PollingReleasePorts {
    fetch(url: string, options: RequestInit): Promise<Response>;
    scriptUrl: string;
    importModule(url: string): Promise<unknown>;
    installIo(factory: PollingModule['io']): void;
}
export interface Presence {
    connect(): Promise<boolean>;
    disconnect(): void;
    accept(data: unknown): void;
    select(documentId: string, entryId: number | null): Promise<void>;
    wave(participantId: string): Promise<boolean>;
    scope(data: unknown): boolean;
    projectEvent(data: unknown): boolean;
    readonly participantId: string | null;
}
export interface PresenceOptions {
    socket: Socket; projectId: string;
    onSnapshot(users: Participant[]): void;
    onJoined(): void;
    onError(message: string): void;
}
export interface Ports {
    projectId: string;
    userId: number | null;
    createSocket(): Socket;
    /** Best-effort release of this exact transport, before local disconnect. */
    releaseTransport?(socket: Socket): void;
    createPresence(options: PresenceOptions): Presence;
    onSnapshot(users: ReadonlyArray<Readonly<Participant>>, self: string | null): void;
    onJoined(): void;
    onError(message: string): void;
    onCleanupError(): void;
    onConnection(connected: boolean): void;
    onDirectMessage(data: unknown): void;
    onAccountStatus(data: unknown): void;
    onNotificationsChanged(): void;
    /** Post-commit metadata only. Reload is explicit so an open draft is not lost. */
    onModulesChanged?(hint:Readonly<{kind:'account'|'project';subject_id:number|string}>): void;
    onWave(name: string): void;
    onGroupMessage(data: unknown): void;
    onGroupCreated(data: unknown): void;
    onGroupRemoved(data: unknown): void;
    onGroupRenamed(data: unknown): void;
    onEntryUpdated(data: unknown): void;
    onAttachmentChanged(data: unknown): void;
    onTask(event: 'task_created' | 'task_updated' | 'task_deleted' | 'task_comment_added', data: unknown): void;
}
export interface Session {
    socket: Socket; active: boolean; presence: Presence | null;
    translationReady: boolean;
    handlers: Map<string, (data: unknown) => void>;
    accountVersions: Map<number, number>;
    accountStream: string | null; accountSubscription: string | null; accountGeneration: number;
    notificationRevision: number;
}

/** A post-commit invalidation hint; payloads are fetched from canonical readers. */
export interface TranslationChange {
    project_id: string; job_id: string; batch_id: string | null; area: 'logs' | 'workspace';
}
export interface TranslationSignal {readonly ready: boolean; readonly change?: Readonly<TranslationChange>;}
export interface TranslationLive {
    readonly projectId: string;
    subscribe(listener: (signal: Readonly<TranslationSignal>) => void): () => void;
}

export interface RealtimeController {
    start(): void;
    suspend(): void;
    resume(): void;
    dispose(): void;
    select(documentId: string | null | undefined, entryId?: number | null): Promise<void> | undefined;
    wave(participantId: string): Promise<boolean>;
    connected(): boolean;
    participantId(): string | null;
    snapshot(): ReadonlyArray<Readonly<Participant>>;
    subscribeTranslation(listener: (signal: Readonly<TranslationSignal>) => void): () => void;
}

declare global {
    const ScriptNekoEditorRealtime: Readonly<{
        create(ports: Ports): RealtimeController;
        releasePollingTransport(socket: Socket, ports: PollingReleasePorts): boolean;
        loadPollingTransport(ports: PollingLoaderPorts): Promise<PollingTransportConstructor>;
    }>;
    const ScriptNekoTranslationLive: Readonly<TranslationLive>;
}
