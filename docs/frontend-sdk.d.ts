/** Host browser contracts. Import these types; use the installed window client. */
export interface Entry {
    id: number;
    project_id: string;
    document_id: string;
    unit_id: string;
    source_text: string;
    target_text: string | null;
    revision: number;
    is_locked: boolean | number;
    entry_status: 'untranslated' | 'translated' | 'edited' | 'approved';
}
export interface EditRequest {id: number; content: string; expected_revision: number; operation_id: string;}
export interface EditReceipt {success: true; entries: Entry[]; operation_id: string;}
export interface Suggestion {
    source_text: string; target_text: string; usage_count: number;
    match_type: 'exact' | 'normalized' | 'fuzzy'; similarity: number;
}
export interface ApiFailure {
    success: false; error: string; code: string; current?: unknown;
    request_id: string; uncertain: boolean;
}
export interface EditConflict extends ApiFailure {code: 'conflict'; current: Entry;}
export interface ApiError extends Error {
    name: 'ApiError'; code: string; status: number; requestId: string;
    current?: unknown; uncertain: boolean; data?: unknown;
    toResult(): ApiFailure;
}
export interface ApiOptions extends Omit<RequestInit, 'signal'> {
    json?: unknown;
    responseType?: 'json';
    signal?: AbortSignal;
    /** Defaults to 30s. Zero disables timeout. Aborting does not undo server effects. */
    timeoutMs?: number;
}
export interface EmptyApiOptions extends Omit<ApiOptions, 'responseType'> {
    /** Accept only 204 on success; retain normal JSON error handling. */
    responseType: 'empty';
}
export interface ApiClient {
    request(path: string, options: EmptyApiOptions): Promise<null>;
    request<T>(path: string, options?: ApiOptions): Promise<T>;
    result(path: string, options: EmptyApiOptions): Promise<null | ApiFailure>;
    result<T>(path: string, options?: ApiOptions): Promise<T | ApiFailure>;
    /** Response compatibility, no JSON parsing or automatic retry/timeout. */
    raw(input: RequestInfo | URL, init?: RequestInit): Promise<Response>;
    /** Stable per operation; persist with the exact request until acknowledged. */
    operationId(): string;
}
declare global {
    interface Window {scriptNekoApi: ApiClient; scriptNekoOperationId(): string;}
}
