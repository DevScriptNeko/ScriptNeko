export interface SpellingSnapshot {
    success: true;
    revision: string;
    values: {enabled: boolean; language: string};
    native: {local: boolean; available: boolean; platform: 'windows'|'other';
        reason: ''|'remote'|'platform'|'unavailable'; dictionaries: {language: string; name: string}[]};
}
export interface SpellingSettings {
    load(): Promise<SpellingSnapshot>;
    state(): SpellingSnapshot|null;
    save(values: Partial<SpellingSnapshot['values']>): Promise<SpellingSnapshot>;
    setEnabled(enabled: boolean): Promise<SpellingSnapshot>;
    subscribe(listener: (snapshot: SpellingSnapshot)=>void): ()=>void;
    bind(): void;
}
declare global {
    const ScriptNekoSpellingSettings: Readonly<{
        get(ports: {api: {request(path:string,options?:object): Promise<unknown>; operationId():string};
            document: Document; t(key:string):string}): SpellingSettings|null;
    }>;
}
