# Discord

Enable deliberately in Global Settings → Plugins. Disabled by default.
The secret is stored in `PLUGINS.discord.settings.webhook_url`.
The one-time [configuration migration](../../../docs/development/CONFIGURATION_SCHEMA.md)
moves old `DISCORD_WEBHOOK_URL`, preserving an explicitly empty plugin value. It does not send queued events that the host
finished before enabling the receiver. Notifications contain dialogue ID/revision
and event ID, without source, translation, project name or mentions.

The receiver uses a durable outbox. Failure does not undo translation; the host retries
delivery with backoff. The last 500 IDs are remembered per project. A process crash
after HTTP success but before local acknowledgement can duplicate delivery. We do not promise
exactly-once Discord delivery. Tests substitute transport and never use a webhook.
