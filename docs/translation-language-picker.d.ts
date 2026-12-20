export interface LanguagePicker {
    setValue(tag: string): void;
    refresh(): void;
    setDisabled(disabled: boolean): void;
    dispose(): void;
}
export interface LanguagePickerApi {
    normalizeTag(value: unknown): string | null;
    isValidTag(value: unknown): boolean;
    mount(select: HTMLSelectElement, options: {role: 'source' | 'target'}): LanguagePicker;
}
declare global {
    interface Window {ScriptNekoLanguagePicker: LanguagePickerApi;}
}
