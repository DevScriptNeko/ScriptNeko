import type {EditorLifetime} from './editor-runtime';
export interface DownloadPorts {
    document: Document; window: Window & typeof globalThis;
    projectId: string; folder: string; createLifetime(): EditorLifetime;
    hasOcrFiles(): boolean;
    request(path: string, options: {redirect: 'error'; signal: AbortSignal}): Promise<Response>;
    t(key: string, values?: Record<string, string>): string; toast(message: string, type: string): void;
}
/** The launcher opens its owned choice. Each selected output/edited/ocr read keeps
 * the canonical project ID and export kind across suspension and resume. */
export interface DownloadController {download(): Promise<void>; suspend(): void; resume(): void; dispose(): void}
declare global {const ScriptNekoEditorDownload: Readonly<{create(ports: DownloadPorts): DownloadController}>;}
