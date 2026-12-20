/** Global web decoration; project media never enter this public namespace. */
export type AppearanceColorToken = 'primary' | 'bg' | 'surface' | 'sidebar' | 'text' | 'text-soft' | 'border';
export type AppearanceMode = 'light' | 'dark';
export type AppearanceImageSlot = 'sidebar' | 'topbar';
/** Trusted package asset URLs resolved from default_images by the host. */
export type AppearanceDefaultImages = Record<AppearanceMode, Record<AppearanceImageSlot, string | null>>;
/** Validated at the service boundary as six-digit hexadecimal colors. */
export type AppearanceColor = `#${string}`;
/** Server-generated SHA-256 identity, validated as 64 lowercase hex digits. */
export type AppearanceImageId = string;
export interface AppearanceCustomization {
    palettes: Record<AppearanceMode, Partial<Record<AppearanceColorToken, AppearanceColor>>>;
    images: Record<AppearanceImageSlot, AppearanceImageId | null>;
}
/** Unsaved global appearance draft; the same value is exported and staged by import. */
export interface AppearanceDraft {
    template: string;
    customization: AppearanceCustomization;
}
/** appearance.json in the data-only ZIP, never executable theme files. */
export interface AppearanceArchiveManifest extends AppearanceDraft {
    format: 'scriptneko.appearance';
    /** v1: JPEG only; v2: JPEG and lossless RGBA PNG decoration images. */
    version: 1 | 2;
}
/** Import stages local rasters and a draft; ordinary conditional Save activates it. */
export interface AppearanceImportReceipt {
    success: true;
    values: AppearanceDraft;
}
export interface AppearanceImageReceipt {
    success: true;
    id: AppearanceImageId;
    width: number;
    height: number;
}
export interface AppearanceCustomizer {
    readonly busy: boolean;
    value(): AppearanceCustomization;
    load(value?: AppearanceCustomization): void;
    /** Preview an imported draft without replacing the persisted reset baseline. */
    stage(value: AppearanceCustomization): void;
    lock(disabled: boolean): void;
    commit(value?: AppearanceCustomization): void;
}
export interface AppearanceCustomizationRuntime {
    mount(container: HTMLElement | null, onChanged?: () => void): AppearanceCustomizer | null;
    accept(value: AppearanceCustomization): void;
    apply(): void;
    isCustomization(value: unknown): value is AppearanceCustomization;
}
