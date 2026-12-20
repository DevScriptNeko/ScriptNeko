/** Internal editor composition ports; these are not the plugin SDK. */
/** Project presentation capability. This never changes account identity or replaces server authorization. */
export interface EditorWorkspaceAccess {
    guestLinkOnly: boolean;
    /** Absent only in earlier theme fixtures. A supplied map is authoritative. */
    MODULE_ACCESS?: Partial<import('./module-access-settings').Modules>;
    GRAPHICS_ENABLED?: boolean;
}
export interface EditorClock {
    setTimeout(callback: () => void, ms: number): number;
    clearTimeout(id: number): void;
    setInterval(callback: () => void, ms: number): number;
    clearInterval(id: number): void;
}
export interface EditorLifetime {
    own(cleanup: () => void): () => void;
    listen(target: EventTarget, type: string, handler: EventListenerOrEventListenerObject,
        options?: boolean | AddEventListenerOptions): () => void;
    timeout(callback: () => void, delay: number): () => void;
    interval(callback: () => void, delay: number): () => void;
    /** Abort a read-only transport on suspension/disposal; never wrap a durable mutation. */
    read<T>(request: (signal: AbortSignal) => Promise<T>, controller: AbortController,
        signal?: AbortSignal): Promise<T>;
    current(): boolean;
    ticket(): () => boolean;
    suspend(): void;
    resume(): void;
    dispose(): void;
}

export interface PresenceViewPorts {
    document: Document;
    window: Window & typeof globalThis;
    loggedIn: boolean;
    createLifetime(): EditorLifetime;
    entryId(): number | null;
    fileKey(): string | null;
    connected(): boolean;
    wave(participantId: string): Promise<boolean>;
    openChat(userId: number, name: string): Promise<void>;
    t(key: string): string;
    esc(text: string): string;
    toast(message: string, kind: 'ok' | 'err'): void;
}

export interface PresenceView {
    files(): void;
    entry(): void;
    close(restoreFocus?: boolean): void;
    wave(): Promise<void>;
    chat(): void;
    animate(name: string): void;
    update(users: ReadonlyArray<Readonly<import('./editor-realtime.d.ts').Participant>>, self: string | null): void;
    suspend(): void;
    resume(): void;
    dispose(): void;
}
declare global {
    /** The conditional CommonJS branch is used by Node tests, never by the browser. */
    const module: {exports: unknown};
    const ScriptNekoEditorLifetime: Readonly<{
        create(clock: EditorClock, onCleanupError?: () => void): EditorLifetime;
    }>;
    const ScriptNekoEditorPresenceView: Readonly<{create(ports: PresenceViewPorts): PresenceView}>;
}
