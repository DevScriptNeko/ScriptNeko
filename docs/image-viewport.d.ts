export interface ImageViewportPorts {
    document: Document;
    window: Window & typeof globalThis;
    viewport: HTMLElement;
    image: HTMLImageElement;
    toolbar: HTMLElement;
    t(key: string): string;
}
export interface ImageViewport {
    reset(): void;
    dispose(): void;
}
declare global {
    const ScriptNekoImageViewport: Readonly<{create(ports: ImageViewportPorts): ImageViewport}>;
}
