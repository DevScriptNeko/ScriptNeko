# Diagnostics and troubleshooting

[Manual index](../README.md) · [Server](server.md)

**Can you sign in?** An administrator can [create a report from the dashboard](#generate-a-support-report). If you can open a project but a feature is missing, [check the symptom first](quick-fixes.md). If the application will not start, use the launcher checks below. Only run the [offline diagnosis](#check-a-stopped-installation) with that installation stopped.

## When the browser does not open

1. On Windows, check the notification area for **Open ScriptNeko**. If the
   launcher closed, look at `%LOCALAPPDATA%\ScriptNekoV3\launcher.log`
   for the last startup stage and exit code. This log stays in the same
   location even if you changed the data directory.
2. In the extracted package folder, run `.\ScriptNeko.exe --runtime-info`
   or `sh Start.sh --runtime-info`. If files are missing, extract the entire
   package to a new folder. Use `--verify-package` for a full integrity check.
3. Check `--print-data-dir` using the same options as your usual launch.
   If a second instance already owns that directory, reopen the first
   instance or exit it before restarting.
4. For a new installation, open the [first-run link](../getting-started/installation.md#first-account).
   Visiting the home page alone cannot create an administrator.

## Check a stopped installation

If the interface is unavailable, the offline command prints a short JSON
summary with the platform, package versions, database status and available
job counts. Run it from the package folder with your actual data directory.

```powershell
.\system\runtime\windows-x86_64\python.exe -I -B system\app\tools\installation.py diagnose --data-dir 'D:\ScriptNeko data'
```

```sh
system/runtime/linux-x86_64/bin/python3 -I -B system/app/tools/installation.py diagnose --data-dir /var/lib/scriptneko
```

The offline check cannot observe live workers. Its `not_observed` result
is expected. It does not repair or migrate the database.

For example, if the offline result includes `not_observed` for the workers, start the application normally and check the queue in a live report. Before investigating an empty project list, compare the selected directory with the one used before the update.

## Generate a support report

**Start with the default checks.** Leave **Test a translation provider** off for a local report without a provider request. Enabling that optional test and approving its cost can incur a charge. An occupied port or a missing project does not require a model call.

As an administrator, open **Global settings → Diagnostics**. Select the
checks, choose **Create report** and review the preview. Use **Download ZIP**
to keep a copy. Nothing is sent to support automatically.

Default checks cover versions, migration ledger, bounded database integrity,
worker/queue health, enabled plugin capabilities and a temporary write probe in
the diagnostic area. They do not modify project content.

Optional checks:

| Check | What it establishes |
| --- | --- |
| Local application port | Whether the configured loopback port accepts a connection; no general port scan |
| Synthetic translation | One explicitly cost-approved synthetic provider request; no real game text |

The report ZIP contains `report.json` and `README.txt`. It excludes API keys,
passwords, cookies, raw logs, full paths, database files, game text and private
chat. Plugin identities, versions and queue totals are still installation
metadata. Download the report within an hour. Only the requesting
administrator can retrieve it. If the check is busy, wait for the running
check to finish. The installation limits reports to 20 active and 200
created in the last 24 hours.

### Read the result before sharing

1. Check when the report ran and which checks you selected. **Not requested** means you skipped an optional check. **Needs an external check** means the local report cannot confirm access from another machine. Test the team address from a second device before sharing it.
2. For a stalled queue, compare the live worker and queue results with the specific job in [Files and logs](../features/translation.md#run-and-monitor). Avoid resubmitting a billable request while its outcome is uncertain.
3. Download the ZIP while it is available. Inspect `report.json` and `README.txt`. Share just the necessary details after reviewing plugin names, versions and counts. Keep raw logs and private project files separate.

## Common problems

For a sequence of checks by symptom, start with [Fix a problem](quick-fixes.md).

| Symptom | First checks |
| --- | --- |
| No projects after update | Compare the printed data directory with the old installation |
| Port occupied / another instance | Stop the duplicate process; do not run two writers against one data directory |
| Provider missing | Enable its plugin, install required extras, set keys/model and check capability requirements |
| AI chat unavailable | Check its enable switch, account/project module ceilings, member grant and budgets |
| AI usage uncertain | Inspect attempt state and provider billing; do not resubmit blindly |
| Game recipe unavailable | Select the complete game folder. Check the [automatic setup](../administration/plugins.md#automatic-setup-for-a-matching-game), edition and required resources before using expert mode. |
| Import/export rejected | Read the error details and [check the game edition](../administration/plugins.md#check-a-game-edition). Preserve any existing translation before comparing files with a clean copy. |
| Videos unavailable | Check [supported sources](../features/videos.md#add-videos-when-creating-a-project), clip verification and local administrator access. Some formats need a separate decoder. |
| A saved subtitle track has no picture | Reconnect the original movie in [Videos](../features/videos.md#open-or-reconnect-a-video). A saved track contains no video data. |
| Luna keeps trying to connect | Start Luna’s text service or disable live hook sync in [Luna settings](../features/luna-and-overlay.md). The browser remembers that choice. |
| A module is missing | Check the [installation, project and member permissions](../administration/users-and-sharing.md#permission-layers) with an administrator. |
| Save failed | Copy the draft before refreshing. Check the connection, your editing role and the line lock. Retry and wait for **Saved!**. |
| Save conflict | Copy your text first. Reload the current dialogue, compare both versions and save the merged change. |
| Remote connection fails | Check team profile, HTTPS/proxy/cookies and test from outside the host |
| Native action hidden | It requires the correct Windows/local-loopback permissions; use the web alternative on a server |

Translation exchange history and AI Team attempts provide more detailed model
evidence than a support diagnostic, but can contain source text and prompts.
Review them before sharing. The loopback port test does not prove firewall,
Cloudflare, public DNS or MCP connectivity.
