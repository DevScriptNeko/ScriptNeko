# V3 statistics

`static/editor-statistics.js` is the single controller for the project tab and separate public page. `static/editor-stats.js` initializes it with `pageMode:true`, not a second model/private globals. `docs/editor-statistics.d.ts` covers the complete checked JavaScript composition.

It receives project ID and two reads: `/api/v1/projects/{id}/statistics/page` and `/statistics/summary`. Responses are validated/correlated to identity. Independent errors/retry controls keep delayed analytics from hiding detail errors. Leaving/suspending/disposing aborts transport and invalidates late results. Section retry does not reload the other section; full refresh reads both.

The main view shows completed files, dialogue/edit/word/character counts, stages by dialogue/file,7/30-day activity, translator/current-user activity. Activity level is neither a role nor permission. Details retain content/file/character translation progress; file completion and target differing from source are separate metrics. Chart dates use server UTC `activity_today`, filling empty days; client clock does not alter scope. A data table accompanies the chart. Escape user/character/file names.

The tab retains `stats-modal`/`stats-modal-body`; the shell owns page presentation and `v3:show-tab`. Controller lifecycle is open/close/refresh/suspend/resume/dispose. Standalone page uses `bodyId:'sp-body-wrap'`, with lifetime→factory→bootstrap. Backend `stats_public` still controls page/API access; frontend grants no extra permission or user identity.

Focused checks: `node --test tests/test_editor_statistics_client.cjs`, `pnpm test:types`, `test_statistics_http.py`, `test_statistics_service.py`. Browser acceptance uses synthetic V3 data and `[data-stats-refresh]`, `[data-stats-retry="page"]`, `[data-stats-retry="summary"]`.
