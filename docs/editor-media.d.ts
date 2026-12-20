import type {EditorLifetime} from './editor-runtime';
import type {Character} from './project-configuration';
export interface Attachment {id: number; entry_id: number}
export interface Portrait {revision:string;mime:string;size:number;sha256:string}
export interface CharacterPortrait extends Character {portrait:Portrait|null}
export interface Speaker {id:string;speaker:string;has_avatar:boolean;character_id:string|null;portrait:Portrait|null}
/** Presentation events carry speaker identities without modifying configuration records. */
export interface CharactersSelection {id:string|null;name:string|null}
/** Replayed from the existing cache on the v3:characters-speakers-request event. */
export interface CharactersSpeakers {names:string[];avatars?:Record<string,string>}
export interface MediaResult {
    success: boolean; uncertain?: boolean; error?: string;
    attachments?: Attachment[]; speakers?: Speaker[];
    operation_id?:string;attachment_id?:number;character_id?:string;revision?:string;portrait?:Portrait|null;characters?:CharacterPortrait[];
}
export interface MediaPorts {
    document: Document; window: Window & typeof globalThis;
    projectId: string; isAdmin: boolean; placeholderAvatar: string;
    createLifetime(): EditorLifetime;
    request(path: string, method?: string, body?: Readonly<Record<string, unknown>> | null,
        options?: {body?: FormData; timeoutMs?: number}): Promise<MediaResult>;
    selection(): Readonly<{entryId: number | null; speaker: string; token: string}>;
    refreshFiles(): Promise<unknown>;
    operationId(): string;
    t(key: string,values?:Record<string,string|number>): string; esc(text: string): string;
    toast(message: string, kind: string): void;
    confirm(message: string): boolean | Promise<boolean>;
}
export interface MediaController {
    loadAttachments(entryId: number): Promise<void>;
    upload(input: HTMLInputElement): void;
    openDrawing(file: File): void;
    setTool(tool: 'pen' | 'text'): void;
    pointerDown(event: PointerEvent): void; pointerMove(event: PointerEvent): void; pointerUp(): void;
    undo(): void; cancelDrawing(): Promise<void>; saveDrawing(): Promise<void>;
    openGallery(index?: number): void; closeGallery(): void; stepGallery(delta: number): void;
    deleteCurrent(): Promise<void>;
    loadAvatarCache(): Promise<void>;
    /** Render the mapped portrait, accessible cached description and known M/F
     * gender from a unique canonical speaker binding. Neutral, narrator and
     * unbound/ambiguous speakers have no badge. No metadata read on hover;
     * the larger profile portrait reuses its revisioned thumbnail and the
     * same confirmed gender annotation. */
    renderAvatar(speaker: string): void;
    suspend(): void; resume(): void; dispose(): void;
}
declare global {const ScriptNekoEditorMedia: Readonly<{create(ports: MediaPorts): MediaController}>;}
