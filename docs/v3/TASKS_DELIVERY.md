# V3 tasks implementation and acceptance

Historical English summary prepared on 26 October 2026. Original `docs/v3/TASKS_DELIVERY.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `868a0ccd4305e1be39aabc1a2df82fd40a7ef8538411068f017cf5136155f842`. This records its dated implementation and evidence, not current release acceptance.

The task vertical expanded existing canonical services with compact list/board, filters/sorting/pagination, priority/due/labels/checklists/assignees, detail discussion/history/files, and entry-linked deep links. Revisions/receipts/current ACLs/exact retry remained authoritative. Native/file attachments used bounded storage/policy rather than untrusted inline content.

Recorded backend: 11 task V3, six attachment, 48 existing task/page/reply cases, across local/team and atomic V31→32/33. Intermediate UI/type/catalog problems and obsolete member fixtures were retained, corrected and rerun; an initial 10/11 was not claimed a complete pass. Locale-only CRLF checks passed 2/2. Later targeted 5/5 read/barrier checks protected newer selection/drafts from delayed snapshots.

The 6 October fresh integrated task matrix passed 10 flows×three engines=30 cases, including two accounts, literal labels/checklists, full attachment lifecycle and the read-identity barrier. Another focused batch combined task lifecycle/CAS plus existing stale-notification/read-state cases. These were task-scope results, not full app acceptance. [Current tasks](../development/TASKS.md), [full V3 report](ACCEPTANCE.md).
