# MCP Quick Tunnel settings validation — 2026-10-13

Scope: the administrator's Quick Tunnel generator immediately below the global
MCP public-origin field. The feature reuses the existing plugin's host actions.
No real Cloudflare connection, public tunnel or paid API call was started.
The live user configuration was not changed by these checks.

## Results

- `node --test tests/test_mcp_tunnel_client.cjs`: **9/9 passed**. Active-plugin
  discrimination, canonical routes and empty payloads, single-flight start,
  reuse of running/pending tunnels, reconciliation after an unknown start,
  fresh origin selection, strict response/origin validation and permission loss.
- `python -m unittest test_mcp_tunnel_authority -v`: **3/3 passed**. Existing
  host actions require a current administrator/session and active plugin;
  conditional MCP saving rotates its OAuth epoch exactly once, retains replay
  identity and rejects stale revisions; origin policy rejects private hosts,
  credentials and paths.
- `node node_modules/@playwright/test/cli.js test --config
  tests/playwright.mcp-tunnel.config.cjs`: **7/7 passed**. Desktop 1280px dark
  and mobile 390px light, origin fill without automatic MCP activation/save,
  invisible unavailable plugin, revocation after generation, unknown start,
  wrong settings acknowledgement with exact-command retry, existing tunnel
  reuse and the generated `/mcp` endpoint after explicit save.
- Boundary TypeScript and Ruff for the new Python fixtures/tests: **passed**.
- Desktop/mobile screenshots were inspected: no overflow, readable controls,
  and layouts using the theme's existing surface/border/muted tokens.

The browser suite uses a separate temporary installation on port 20418. All
Quick Tunnel action endpoints are intercepted before the page opens. Results:
`.artifacts/mcp-tunnel-ui-results.json`; screenshots:
`.artifacts/mcp-tunnel-1280.png` and `.artifacts/mcp-tunnel-390.png`.

The first UI run identified two integration issues which were corrected before
the passing run: GlobalSettings GET has no `success` flag (PATCH receipts do),
and numeric segments in another module's new demo locale keys violated the
catalog's existing key grammar. An older security presentation fixture also
required a now-explicit translator role; this feature uses its own minimal
fixture instead of changing that unrelated test setup.

The separate runtime audit covers actual MCP SDK JSON transport, trusted
loopback TLS forwarding, Host/Origin rejection and Cloudflare child-process
configuration/environment isolation. A generated hostname is not an external
reachability test. The public tunnel and OAuth client must still be connected
by the administrator in the live installation.
