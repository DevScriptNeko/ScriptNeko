# MCP through Cloudflare Quick Tunnel

In **Global settings → MCP / AI integrations**, administrators see a Quick Tunnel
section below **Public HTTPS origin** when the `cloudflare_quick_tunnel` plugin
is active. The separate Turnstile plugin does not enable this section.

1. Click **Generate HTTPS address**. This reuses an existing tunnel or starts the
   plugin's single tunnel to the application's current local server port.
2. Click **Use for MCP**. The current address is checked again and copied to the
   origin field. Neither MCP nor the plugin is enabled automatically.
3. Choose **Enable remote MCP** if needed and **Save settings**. The existing
   conditional global-settings command preserves its operation identity when
   the result is unconfirmed. Then copy **MCP URL for ChatGPT** (`origin/mcp`).

The public address exposes the application server; its account, project and
OAuth permission checks remain in effect. Generation does not create a guest
editing link or authorize anyone to a project.

Quick Tunnel addresses are temporary. Restarting the application or tunnel
changes the origin. Save the new origin and reconnect external MCP clients:
changing the configured MCP origin invalidates old OAuth connections. A
generated address is not a successful external connectivity test, and the
tunnel may need a moment to become reachable.

The helper rechecks the active plugin before starting, reading or selecting an
address; the canonical host actions recheck administrator and plugin authority
on the server. It never exposes a stop button in MCP settings and never starts
again automatically after a timeout. **Check status** resolves an unconfirmed
result. While a known start is pending, status reads back off from 2 to 15
seconds and stop when the panel or document is hidden.

## Validation

Automated checks mock plugin actions and process creation. They do not contact
Cloudflare, start a public tunnel, change live user configuration or make paid
model calls. Browser checks cover desktop/mobile, plugin availability, address
selection and saving, authorization loss, unknown outcomes and retention of
pending settings commands. Runtime tests verify HTTPS/proxy/host policy and
OAuth issuer rotation separately.

The plugin runs Quick Tunnel with an explicit empty private configuration and
without inherited `TUNNEL_*` settings. This prevents an existing named-tunnel
configuration from overriding the application's port or public Host. The
scratch file is removed on stop, crash and failed startup.

Cloudflare documents the temporary hostname and JSON/SSE constraints in its
[Quick Tunnel guide](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).
ScriptNeko uses JSON responses and stateless MCP HTTP; it does not depend on
SSE through this tunnel.
