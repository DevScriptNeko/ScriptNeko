import type {EditorLifetime} from './editor-runtime';
import type {I18nOwner} from './workspace-i18n';
export interface StatisticsStages {untranslated: number; translated: number; edited: number; approved: number}
export interface StatisticsOverview {
    total: number; translated: number; file_count: number; speaker_count: number;
    source_chars: number; target_chars: number; last_modified: string | null;
}
export interface StatisticsSummary {
    success: true; project_id: string; overview: StatisticsOverview;
    files: Array<{file_key: string; total: number; translated: number; last_modified: string | null}>;
    speakers: Array<{speaker: string; total: number; translated: number}>;
}
export interface StatisticsPage {
    success: true; project_id: string;
    project: {total_files: number; completed_files: number; total_dialogues: number;
        total_edits: number; total_chars: number; total_words: number;
        pipeline_dialogues: StatisticsStages; pipeline_files: StatisticsStages};
    leaderboard: Array<{username: string; edits: number}>;
    user: {edits: number; comments: number} | null;
    username: string | null;
    activity: Array<{day: string; cnt: number}>;
    /** Calendar boundary from the server's UTC statistics snapshot. */
    activity_today: string;
}
export interface StatisticsFailure {success: false; error?: string; code?: string}
export type StatisticsResult = StatisticsSummary | StatisticsFailure;
export type StatisticsPageResult = StatisticsPage | StatisticsFailure;
export interface StatisticsPorts {
    document: Document; projectId: string; createLifetime(): EditorLifetime;
    request(signal?: AbortSignal): Promise<StatisticsResult>;
    requestPage(signal?: AbortSignal): Promise<StatisticsPageResult>;
    esc(text?: string): string;
    t(key: string, values?: Readonly<Record<string,string|number>>): string;
    readLanguage(): string;
    /** A standalone page shares this owner but has no dialog surface or dock routing. */
    pageMode?: boolean; surfaceId?: string; bodyId?: string;
}
export interface StatisticsController {
    open(): void; close(): void; refresh(): Promise<void>;
    suspend(): void; resume(): void; dispose(): void;
}
export interface StatisticsModule {create(ports: StatisticsPorts): StatisticsController}
export interface StatisticsRuntime extends Window {
    I18N: Readonly<I18nOwner>;
    ScriptNekoEditorStatistics: Readonly<StatisticsModule>;
    ScriptNekoEditorLifetime: typeof ScriptNekoEditorLifetime;
}
export interface StatisticsHelpers {
    validPage(value: unknown, projectId: string): value is StatisticsPage;
    validSummary(value: unknown, projectId: string): value is StatisticsSummary;
    activitySeries(rows: ReadonlyArray<Readonly<{day: string; cnt: number}>>, today: string, days: 7 | 30): Array<{day: string; cnt: number}>;
    rank(edits: number): {icon: string; key: 'legend' | 'expert' | 'veteran' | 'translator' | 'beginner' | 'new'};
}
declare global {const ScriptNekoEditorStatistics: Readonly<StatisticsModule>;}
