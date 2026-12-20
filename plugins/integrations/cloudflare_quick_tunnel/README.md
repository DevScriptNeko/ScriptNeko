# Cloudflare Quick Tunnel

This API 2 plugin exposes the local server at a temporary https://*.trycloudflare.com address through cloudflared. It is independent of Turnstile. A tunnel alone is neither CAPTCHA nor a new permission system.

## Usage

Global Settings → Plugins → Cloudflare Quick Tunnel. Enabling exposes actions but does not create a tunnel automatically. Start public tunnel creates a public address. The tab refreshes status and shows a clickable link. Stop tunnel, disabling the plugin, restarting through the application and orderly server shutdown stop the process. Only administrators can use actions. Tunnels do not start automatically after restart.

Project wizard → Access → **People with the link** offers a tunnel checkbox
when the plugin is enabled. It first finalizes the project and creates a revocable link,
then starts the tunnel. The result combines HTTPS address with a restricted dialogue-editing
link. Tunnel failure does not repeat project/key creation;
the administrator can explicitly retry only the tunnel. Revoking a link in project
settings removes its guests' permissions but does not stop the shared tunnel.
Changing the temporary address requires sharing the new address with visitors.
Key, expiry and HTTPS details: [GuestLinks](../../../docs/development/GUEST_LINKS.md).

The host supplies the running server's port. Browser payloads cannot select
arbitrary ports/hosts. On first manual start, the plugin downloads
pinned release **2026.9.1** into `plugin_data/cloudflare_quick_tunnel/`.
`binaries.json` contains exact URLs/SHA-256 for four official Windows/Linux builds
from [Cloudflare release metadata](https://github.com/cloudflare/cloudflared/releases/tag/2026.9.1).
The host checks hashes before atomic publication and every cache
use. It does not use `latest`; the process has `--no-autoupdate`. Damaged/older
cache yields an explicit error; delete only this plugin's cache to download again.
Neither old `bin/` nor arbitrary PATH versions are selected automatically.
Unsupported platforms require an explicit lock update by the plugin maintainer.
Enabling alone neither downloads nor starts a tunnel. Tests use
synthetic bytes/transport and do not execute downloaded programs.

## Implementation and limitations

plugin.py registers global start/status/stop actions and on_shutdown. tunnel.py owns the process, operation locks, binary download and address parser. Repeat-start deadlock and start/stop serialization were fixed. The Windows process opens no window. It uses neither Turnstile secrets nor a Cloudflare account.

Each setup creates its own TunnelManager, shared only
by callbacks of that instance. The module exposes no global manager.
Old `public_tunnel.tunnel_manager` import was removed. Host tools use
POST `/api/v1/plugins/cloudflare_quick_tunnel/actions/start`, `status`, `stop`
with administrator session, CSRF and JSON `{"payload": {}}`. Public extensions
should not import private process-management code.

Dependencies: python -m pip install -r plugins/integrations/cloudflare_quick_tunnel/requirements.txt. Code changes require restart. Disable the plugin before deleting its directory. Forced server termination by the OS may skip shutdown callbacks; inspect cloudflared processes then.

Quick Tunnel is for temporary sharing/testing; it guarantees neither stable addresses nor availability. Cloudflare documents 200 concurrent requests and no SSE support. This does not implement named tunnels/Zero Trust. The public address exposes the whole application with its existing login protection, not only one project.

Offline tests: python tests/test_cloudflare_plugins.py. Process/network are simulated; tests create no public address.

[Host API](../../../docs/PLUGINS.md) · [Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)
