# Local collaboration demo

`tools/seed_collaboration_demo.py` creates three clearly fictional contacts
(`demo_aya`, `demo_ren`, `demo_mika`), one private test message from each to an
existing administrator, and exactly 100 test notifications. It is an explicit
development tool and is never run by application startup.

Preview an existing installation without modifying it:

```powershell
& ./.venv/Scripts/python.exe -X utf8 tools/seed_collaboration_demo.py `
  --data-dir C:/path/to/data --project-id PROJECT_ID --recipient ADMIN_USERNAME
```

Review the output, stop the server/native clients, and repeat with `--apply`.
The apply operation acquires the same installation lease as the server and
offline maintenance tools. It refuses to run while that installation is open.
It never migrates the database or creates a project/task. If necessary, select
an existing target task explicitly with `--task-id TASK_ID` on the first run.

Accounts are ordinary translators with access only to the selected project and
no project workflow roles. Their passwords are random, generated independently,
and neither saved nor printed. An administrator can reset them through account
settings if interactive login as a demo account is needed. Existing accounts
with reserved demo names are not adopted unless the tool's own recovery
manifest proves the intended account creation batch.

Private messages use the normal chat command service and deterministic receipts.
The notification batch uses the existing task notification repository to create
valid task targets and source attribution. It does not add comments, edit task
content, assign tasks, send email, or contact an external service. Every demo
message/notification says it is test data. Chat unread counts are separate from
the notification bell; 100 refers to the bell notification batch. The feed's
feed starts with the latest 10 entries and loads older entries on scrolling,
while its badge counts all unread notifications. Existing real notifications are not modified; their unread count
is added to the 100 demo notifications.

A credential-free `demo-collaboration-BATCH.json` manifest lives in the selected
data directory. It records the created account/message/notification IDs. Repeating
the same command resumes the batch without duplicate contacts, chat messages or
notifications, and does not mark already-read demo notifications unread again.
The entire notification insertion phase commits atomically; an interruption
rolls back that phase while replaying the existing chat receipts on the next run.
Do not delete the manifest while its demo accounts still exist.

After testing, deactivate the three demo accounts in global account settings
and remove their access in the selected project's member settings. Mark the demo
notifications read through the usual notification UI. Deactivation retains chat
history and its source attribution; the application deliberately provides no
unsafe delete-user or delete-chat workaround here. The manifest's ID lists allow
an administrator to identify this batch without touching unrelated records.

Focused checks:

```powershell
& ./.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -p test_collaboration_demo_seed.py -v
```
