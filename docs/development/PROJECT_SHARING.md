# Project sharing

The administrator's project header contains **Share** beside the existing download
button. The dialog composes the canonical guest-access, private-link and Cloudflare
plugin APIs. It does not create a second access policy or a separate tunnel owner.

Modes:

- **Project members**: the URL requires an account with existing project access.
- **Private link**: creates an expiring capability for 7, 30 or 90 days. The secret
  is shown once and retained only while the dialog remains open. Creating another
  link revokes the previous link and its guest sessions.
- **Password**: uses the existing project password entry and guest policy. Passwords
  must have at least 15 characters. An empty field preserves an existing password.

Changing modes revokes incompatible guest entrances. Download permissions retain
their existing independently configured values; sharing never silently enables
downloads. Private-link guests keep the existing narrow dialogue workspace, rather
than becoming account members or gaining task, graphics or AI permissions.

With the Cloudflare Quick Tunnel plugin enabled, the dialog offers a checked
public-HTTPS option. A tunnel starts only after an explicit save/share command.
Opening the dialog performs reads only. The current tunnel address is verified
before displaying it, and its lifetime remains managed by the plugin. A private
link's validity does not imply that a temporary tunnel remains running.

Without the plugin, sharing uses the current browser origin. A local HTTP address
has an explicit local-only hint. An installation exposed through its own HTTPS
address can share that address without Cloudflare.

All mutations retain current admin authentication, CSRF, optimistic revisions and
canonical guest-policy checks. Transport failures never cause an automatic second
link or tunnel-start command. After an uncertain result the user explicitly reloads
the current policy. Passwords and displayed capability secrets are cleared on close
and page teardown. Tests use disposable installations and mocked tunnel starts;
they do not expose the user's installation to the internet.

Account/project module ceilings are documented in [MODULE_ACCESS.md](MODULE_ACCESS.md)
and `schemas/module-access.openapi.json`. They restrict feature use in addition to
the sharing policy and never grant membership, action roles or paid-AI access.
