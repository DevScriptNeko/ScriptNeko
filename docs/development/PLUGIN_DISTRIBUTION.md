# Plugin catalogs and ZIP installation

**Settings → Plugins → Add plugins** accepts a direct
HTTPS JSON-catalog URL or a local ZIP containing one plugin. Fetching a list
neither downloads nor executes packages. The user selects a plugin, downloads its package
for inspection, reviews its actual manifest and presses **Install disabled**.
Later activation uses the existing settings and administrator permissions.
There is no automatic activation, update or overwrite of existing plugins.

## Version 1 catalog

```json
{
  "schema_version": 1,
  "plugins": [
    {
      "id": "example_engine",
      "name": "Example engine",
      "version": "1.0.0",
      "description": "Codecs and game profiles for the example engine.",
      "url": "https://example.org/plugins/example_engine-1.0.0.zip",
      "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "size": 12345
    }
  ]
}
```

`size` is the exact ZIP byte count; `sha256` is the actual SHA-256 of the entire ZIP,
in lowercase. Replace the example values above.
All fields except `description` are required. Additional fields and duplicate IDs
are rejected. A catalog is limited to 1 MiB and 500 plugins. Each ID offers
one version. Plugin manifests remain **API 2**, following
the [SDK](PLUGIN_SDK.md); the catalog is not a new engine or game-profile format.

The URL must lead directly to file content. An ordinary GitHub repository
page is not a catalog. A JSON file from `raw.githubusercontent.com`
and ZIP packages available without redirects can be used. The mechanism neither clones repositories,
reads their HTML nor installs every package in the list.

## ZIP

The archive contains `plugin.json`, its declared entrypoint and assets, directly
in the ZIP root or one common directory. There must be exactly
one `plugin.json`. The manifest uses the same validator as local
plugins: API/SDK, namespace, capabilities, services, settings and declared files.
A package downloaded from a catalog must match its catalog identity and version.

Limits: 64 MiB ZIP, 256 MiB extracted data, 64 MiB per file,
4096 entries and 1 MiB manifest. Encrypted ZIPs, symlinks,
special file types, case-insensitive name collisions, absolute paths,
`..`, Windows separators, ADS and Windows device names are rejected. Supported
compression methods: STORE and DEFLATE. Multipart archives and ZIP64 indexes are unsupported.
Expansion, CRC integrity and the actual written byte count
are also checked.

Downloaded plugins go to `plugins` in this installation's data directory beside
`plugin_data`, not the bundled-plugin directory. The registry
reads both sources without allowing existing IDs to be replaced. Separate
data directories have separate installed packages; they transfer neither activation
nor code between profiles. This also works when the program directory is read-only.
Data-directory plugins require explicit activation even after configuration loss
or restoration; their `enabled_by_default` is not used as the default state.

A package first extracts into private staging outside the plugin-discovery
path. During installation the application writes explicit `enabled: false`
before atomically renaming the directory. This includes manifests with
`enabled_by_default: true`. Lazy format/codec declarations are available
immediately; plugin code is not imported. Python dependencies are not installed
automatically. Refresh the page after explicitly activating a plugin with an interface.

Previews and replayed-installation acknowledgements are account-bound and last
15 minutes in the current process. At most three package previews
and eight catalogs can be retained. Discarding a preview, expiry on a subsequent request,
and orderly application shutdown clean staging files. Restart invalidates
previews; after an uncertain response, inspect the installed-plugin list.
Name and version appear in the standard panel; the installer never replaces
an existing directory, even a damaged one.

## HTTP and security

All POSTs below require a current administrator session, CSRF and the
same origin. Query parameters are rejected.

| Endpoint | Body |
|---|---|
| `/api/v1/settings/plugin-repositories/preview` | JSON `{ "url": "https://…/catalog.json" }` |
| `/api/v1/settings/plugin-installations/preview` | Multipart with one `file` field (`.zip`) |
| `/api/v1/settings/plugin-installations/from-repository` | JSON `{ "catalog_id": "…", "plugin_id": "…" }` |
| `/api/v1/settings/plugin-installations` | JSON `{ "preview_id": "…" }` |
| `/api/v1/settings/plugin-installations/discard` | JSON `{ "preview_id": "…" }` |

A preview returns `preview_id`, SHA-256 and `plugin` declarations for display.
Installation returns `plugin_id`, `enabled: false`, `replayed` and `success: true`.
An identical retry using the same preview has a short-lived acknowledgement;
it does not extract or load again. JSON is limited to 8 KiB,
multipart to 65 MiB including overhead. Role/session are checked again after download
and under an identity-database reservation before publication.

Downloads allow HTTPS on port 443 without credentials or a fragment.
DNS must resolve exclusively to public addresses. The connection uses the checked
IP while TLS still verifies the original hostname, preventing DNS rebinding.
There are no environment proxies, redirects or HTTP compression. Transfer, headers,
TLS and reads have time limits; declared/actual size
and package hash are verified. No URL supplied by an installation client
replaces the catalog entry remembered server-side.

A hash protects integrity relative to the selected catalog; **it does not authenticate the author**.
Once activated, a plugin is trusted Python code with the application's permissions.
This is neither a sandbox nor a publisher-signature system. Preview displays declared
capabilities/services and dependencies; it does not ensure the code obeys those declarations.
Do not activate extensions from untrusted sources.

Installer-boundary tests: `tests/test_plugin_packages.py`.
