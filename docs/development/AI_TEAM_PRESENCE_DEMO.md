# AI role avatars, live presence and offline demonstration

AI roles use host-owned SVG illustrations from `static/ai-role-avatar.js`.
They describe responsibilities, independently of the currently installed model
provider. The translation plugins still supply the provider/model catalog.

`AiTeamPresence` reads canonical `ai_team_runs` and `ai_team_attempts` through
its own read-only persistence boundary. It publishes an AI participant only
while a real run has a valid, owned lease and a dispatching/received attempt.
The owner must still be an active administrator, the project must exist, and
all snapshotted dialogue identities must still belong to that document.

`presence.v1.snapshot` distinguishes an AI participant with `kind: "ai"`.
The identity is `ai:<run_id>:<role>`; `user_id` is null and `is_admin` is false.
For a batch, `entry_id` is null and `entry_ids` contains the actual selected
dialogues. The editor says that the agent is analyzing a batch containing the
current dialogue. It never claims to have selected an arbitrary single row.
AI presence does not take edit locks, create accounts, receive messages/waves
or grant any authentication/project authority.

Current member authority is checked before every snapshot delivery. Anonymous
and signed-in guest/link authorities receive human presence only. No source
texts, prompts, model replies or credentials occur in this presence protocol.
Pause/cancel requests immediately hide the AI participant. Completion, failure,
restart recovery and expired leases remove it; the existing owned worker tick
also invalidates an expired avatar when nobody moves their editor selection.

## Layout demonstration

Run the following only with the existing server stopped:

```powershell
.venv/Scripts/python.exe tools/seed_ai_team_demo.py --data-dir "C:/path/to/data" --project-id <existing_project_id> --recipient admin
.venv/Scripts/python.exe tools/seed_ai_team_demo.py --data-dir "C:/path/to/data" --project-id <existing_project_id> --recipient admin --apply
```

The first command previews changes without writing. The second takes the same
exclusive data-directory lease as the server. It creates `Demo — Zespół AI`
in `ai-team-demo-v2`, with 20 synthetic dialogues and four scenarios:
completed with an unresolved item, completed with automatic results, failed, and uncertain.
Requests, replies, usage and proposal/task links use the existing durable
AI-team, edit and task commands with a tool-only fake provider plan. No
production plugin is loaded, no API key is read, and no network call is made.
The queue adapter cannot claim paid work from another project.

The source project ID is recorded only as provenance. Its dialogue contents,
tasks, translations, members and files are never copied or edited. Repeating
the command reuses the owned demo and never overwrites existing user text.
The demo is visibly marked and leaves no queued/running fake work. Its test
provider is not installed in production, so retrying a demo failed call cannot
silently start a real paid provider call. To run a real workflow, explicitly
select an installed provider and save the normal workflow configuration.

The completed scenario records real canonical edit history; the waiting
scenario includes a task created from a proposal. Users can inspect/accept
pending proposals or delete the demonstration project through normal project
settings. Avatars in a completed run show roles, not ongoing presence.
