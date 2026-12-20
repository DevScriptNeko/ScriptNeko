# Linux and team servers

[Manual index](../README.md)

The web server and data model are shared with Windows. Local and team profiles
select capabilities in one application; you do not maintain a separate server
edition. For Linux, select an archive that contains both `Start.sh` and
`system/runtime/linux-x86_64/`. The Windows-only ZIP cannot start on Linux.

## Start the offline ZIP

Extract the complete package on an x86-64 Linux host with **glibc 2.34 or newer**.
Musl/Alpine and ARM are outside this bundled target. Its native Linux interpreter
and selected product libraries are included; no system Python, uv or startup
download is required.

1. Open a shell in the extracted folder as the service account. Make sure
   the account owns the private data directory and can write to it.
2. Run `sh Start.sh --runtime-info` to check the bundled libraries.
3. **Already have an administrator?** Skip to [Start the team profile](#start-the-team-profile). For a new installation, finish setup below before exposing the service.

## Browser setup on a headless server

The same browser setup wizard creates the first administrator and selects UI
language, display mode and palette. A public first visitor must never become
administrator merely because the database is empty.

For a fresh server, keep the team service stopped and forward its loopback port
through an authenticated SSH connection. **On your workstation**, replace the two placeholders and keep this connection open.

```sh
ssh -L 20134:127.0.0.1:20134 your-user@your-server
```

**On the server**, as the service account, open the extracted directory. Run the local profile with the selected data directory
and `--no-browser`. The offline distribution uses:

```sh
sh Start.sh --data-dir /var/lib/scriptneko --profile local --host 127.0.0.1 --port 20134 --no-browser
```

**On your workstation**, open the printed setup URL, including its one-time fragment, in your own browser
through the SSH tunnel. The capability is not put in HTTP access-log query strings.
Complete setup. In the server terminal stop the local process with **Ctrl+C**. Start the [team profile](#start-the-team-profile) once the local process has exited. Existing
installations do not reopen setup. A machine with no console/browser can use the
explicit local bootstrap tool; it never grants anonymous remote reset access.

To use that alternative on a stopped offline installation, run from the
package directory as the account that owns its data:

```sh
system/runtime/linux-x86_64/bin/python3 -I -B system/app/tools/bootstrap_admin.py \
  --data-dir /var/lib/scriptneko --username admin
```

It securely prompts for the new password twice and creates only the first
administrator. Then start the team service with the same data directory.

## Start the team profile

As the service account, use the same package root and data directory you used at setup. The example uses port 20134 throughout.

```sh
sh Start.sh --data-dir /var/lib/scriptneko --profile team --host 127.0.0.1 --port 20134 --no-browser
```

Use either this foreground command or the systemd service below. If you
use the service, stop the foreground process first.

## Local versus team

| Profile | Intended access |
| --- | --- |
| `local` | Direct loopback use, with authorized desktop/local-device operations |
| `team` | Remote collaboration; desktop execution and local-device entry points denied |

For continuous remote access, use the team profile even if the proxy
connects over loopback. A temporary [Quick Tunnel](../administration/users-and-sharing.md#share-a-project-link)
can publish a local server without changing its launch profile. Windows native overlays, native desktop dialogs, local installed-game
discovery and game launching are not Linux server features. The browser editor,
browser overlay and compatible provider/codec services use their normal server
contracts.

Run **one process** per data directory. The current Waitress deployment uses
Socket.IO HTTP long polling, not WebSocket upgrades. Do not add multiple WSGI
workers or put the SQLite data directory on a shared network filesystem.

## HTTPS and proxy

Keep the application on loopback behind a reverse proxy. Configure the stopped
installation's `config.json` in the selected data directory. Retain other
settings and configure secure session cookies and only the actual proxy networks:

- `SESSION_COOKIE_SECURE: true`
- `TRUSTED_PROXY_NETWORKS`: the exact trusted loopback/proxy ranges

For the supplied nginx example on the same host, merge the following fields
into the existing JSON. Replace the hostname before starting the service.

```json
{
  "SESSION_COOKIE_SECURE": true,
  "TRUSTED_HOSTS": ["scriptneko.example.com", "127.0.0.1", "localhost"],
  "TRUSTED_PROXY_NETWORKS": ["127.0.0.1/32"]
}
```

The proxy must preserve public Host, overwrite untrusted forwarding headers,
set `X-Forwarded-Proto` and `X-Forwarded-For`, and allow long requests/streams.
Disable buffering for event streams; use at least a 60-second timeout. Set
upload limits for the imports you intend to allow. Never trust all networks or
use a forwarded header as account identity.

Secure cookies require signing in through HTTPS. A proxy, Cloudflare link or
open port is not proof that login, MCP or streams work externally: test them
from the actual client network.

## Service supervision

After setup, adapt the supplied [systemd example](../../../tools/deployment/scriptneko.service)
to the actual paths and account. The offline package uses its own native
interpreter and the common offline entry point:

```ini
[Service]
User=scriptneko
WorkingDirectory=/opt/scriptneko/system/app
ExecStart=/opt/scriptneko/system/runtime/linux-x86_64/bin/python3 -I /opt/scriptneko/system/app/tools/offline_boot.py --data-dir /var/lib/scriptneko --profile team --host 127.0.0.1 --port 20134 --no-browser
UMask=0077
Restart=on-failure
```

Do not invoke the offline entry point with a system interpreter.

Keep application code, data and backups in separate locations. Stop the service
before [backup or update](backups-and-updates.md). A container, if you build one,
must preserve the same single-writer rule, data volume and licensing inventory.
No production container image is supplied.

## Database and filesystem protection

SQLite data is an ordinary unencrypted file, `translator.db`, in the selected
private data directory. Passwords are hashed; that does not encrypt the project
contents, API configuration or backups. Anyone who controls the server's root
account or the service account can read the files. Application login cannot
protect a machine after that level of compromise. Use host/disk or backup
encryption when that threat matters, and protect its keys separately.

Use a dedicated unprivileged account, an owner-only data directory and HTTPS.
New application data directories are created with POSIX mode 0700. Existing
permissions are not silently changed. The systemd example also sets UMask 0077
and StateDirectoryMode 0700; audit older data and backups explicitly.

Never point nginx/Apache `root` or `alias` at the data directory, backups or the
application checkout. Proxy requests to the application. Bootstrap rejects a
data directory inside the application's public static, theme or template trees.
Raw database/config paths are not download endpoints, even for an authenticated
user. Authorized administrator backup/export remains a separate operation.

After configuring the [proxy and trusted hosts](#https-and-proxy), test sign-in
and denied access from the actual external client network.

Ready-to-adapt examples:

- [systemd service](../../../tools/deployment/scriptneko.service): the offline
  Linux runtime, one process, private writable state and restricted filesystem.
- [nginx HTTPS proxy](../../../tools/deployment/nginx.conf.example): replace the
  hostname and certificate paths; there is no data-directory filesystem alias.

These files are templates, not an installed/publicly exposed service. A Linux
VPS/container must support a persistent Python process and local writable disk;
a PHP-only shared hosting account is not enough. Native Windows game launching,
overlays and Windows-only tools remain desktop capabilities.

The examples follow the upstream [Flask production guidance](https://flask.palletsprojects.com/en/stable/deploying/),
[proxy trust contract](https://flask.palletsprojects.com/en/stable/deploying/proxy_fix/)
and [systemd execution controls](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).
They reduce exposure; they are not a guarantee against all compromise.
