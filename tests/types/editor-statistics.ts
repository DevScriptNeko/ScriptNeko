import type {StatisticsPorts, StatisticsController, StatisticsPage, StatisticsSummary} from '../../docs/editor-statistics';
declare const ports: StatisticsPorts;
const controller: StatisticsController = ScriptNekoEditorStatistics.create(ports);
void controller.refresh();controller.open();controller.close();controller.suspend();controller.resume();controller.dispose();
declare const signal: AbortSignal;
void ports.request(signal);void ports.requestPage(signal);
// @ts-expect-error No folder aliases in statistics transport.
ports.folder;
// @ts-expect-error The shared factory export is read-only.
ScriptNekoEditorStatistics.create = () => controller;
// @ts-expect-error Full-page analytics require a canonical ID and both read ports.
ScriptNekoEditorStatistics.create({document:ports.document,createLifetime:ports.createLifetime,request:ports.request,esc:ports.esc});
declare const page: StatisticsPage;
declare const summary: StatisticsSummary;
const fileCount: number = page.project.total_files;
const contentCount: number = summary.overview.translated;
void fileCount;void contentCount;
// @ts-expect-error Distinct metrics cannot be confused with a nonexistent old aggregate.
page.overview.translated;
