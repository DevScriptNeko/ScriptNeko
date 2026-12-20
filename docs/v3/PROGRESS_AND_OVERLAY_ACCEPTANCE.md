# Progress, controls and native overlay — 7 October 2026

Historical English summary prepared on 26 October 2026. Original `docs/v3/PROGRESS_AND_OVERLAY_ACCEPTANCE.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `67faaa072c3e96cc188c69b1028c254ee40988a48c558ee2de1702612ce1e62d`. This records its dated implementation and evidence, not current release acceptance.

Home/Translator began measuring saved nonempty targets differing from source over all imported entries, rather than AI jobs. One translation_content.TRANSLATED_ENTRY_SQL predicate and authorized aggregate query avoided per-file reads/content transfer. Card pause/jobs still controlled operational state, not stored-text percentage. Obsolete card menus/hidden home file DOM were removed; existing export ACLs remained. Hook/navigation heights were 32 px desktop/44 px mobile.

A distinct one-time V3 import defect had omitted explicit statuses. After a consistent 215,871,488-byte backup, the normal revision/history/outbox writer restored 43,525 translated and 193 untranslated using five idempotent receipts. All 43,718 IDs/source/targets and 271 documents/TM/review history remained unchanged. Existing 43,525 editor-history rows were retained and 43,525 status audits added (total 87,050). SQLite/FKs passed. This was an explicitly executed historical repair, not merely a proposed plan.

41,566 targets differed from source and 1,959 nonempty targets equaled source, so explicit statuses and content progress correctly differed: 41,566/43,718≈95%, review 0. Source V2 had no edited/approved states; no correction status/history was invented. See [audit](PROGRESS_MIGRATION_AUDIT.md).

Native initialization/layer geometry had separate real-Tk acceptance. Early smoke's five-second ready assumption and obsolete-menu/cache/language test expectations failed and remained recorded; corrected checks waited for actual readiness. An inactive export popup intercepting clicks and project-refresh focus restoration were fixed. No paid translation ran; synthetic startup/raster counts were not game FPS measurements.
