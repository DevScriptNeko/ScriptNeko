# Dependency evidence — 23 October 2026

**Historical development-environment inventory.** The rows preserve the exact
observations from 23 October, including packages that were subsequently removed
from production selection. They do not describe the current shipped runtime or
its release status. See the [production evidence](PRODUCTION_RUNTIME_2026-10-23.md)
and [review ledger](OFFLINE_DEPENDENCY_REVIEW_2026-10-26.json) for the later scope.

This is an installed-environment metadata inventory, not a blanket legal clearance.
`Selected` means the same name/version occurs in the current lockfile; it does not
mean every optional dependency is included in the base product. `Outside lock`
covers build tools and stale installed packages; they must not be copied wholesale
into an offline release. License texts and native files were read and hashed in
the private audit ledger. Linux/macOS artifacts need separate platform review.

At this checkpoint, `xlrd` included advertising-clause BSD and blocked that
combined GPL binary release; it was subsequently moved out of production selection.
`xlwt` has composite terms and is development-only;
old `fmod_toolkit` contains a proprietary FMOD DLL and is outside the corrected
lock selection. See the [audit](../development/LICENSING_AUDIT_2026-10-23.md).

## Python

| Distribution | Installed | Lock selection | Declared terms / qualification | Notice files | Native files |
| --- | --- | --- | --- | ---: | ---: |
| a2wsgi | 1.10.10 | Selected | Apache-2.0 | 1 | 0 |
| altgraph | 0.17.5 | Outside lock | MIT | 1 | 0 |
| annotated-types | 0.8.0 | Selected | MIT | 1 | 0 |
| anyio | 4.15.1 | Selected | MIT | 1 | 0 |
| archspec | 0.2.6 | Outside lock | Apache-2.0 OR MIT | 7 | 1 |
| astc-encoder-py | 0.1.12 | Outside lock | MIT License | 1 | 4 |
| attrs | 26.1.0 | Selected | MIT | 1 | 0 |
| bidict | 0.24.1 | Selected | MPL-2.0 | 1 | 0 |
| blinker | 1.9.0 | Selected | License :: OSI Approved :: MIT License | 1 | 0 |
| brotli | 1.2.0 | Outside lock | MIT | 1 | 1 |
| certifi | 2026.7.22 | Selected | MPL-2.0 | 1 | 0 |
| cffi | 2.1.1 | Selected | MIT-0 | 1 | 2 |
| charset-normalizer | 3.5.1 | Selected | MIT | 1 | 3 |
| click | 8.5.0 | Selected | BSD-3-Clause | 1 | 0 |
| cryptography | 50.0.2 | Selected | Apache-2.0 OR BSD-3-Clause | 3 | 1 |
| distro | 1.9.0 | Selected | Apache License, Version 2.0 | 1 | 1 |
| etcpak | 0.9.15 | Outside lock | MIT License | 1 | 4 |
| Flask | 3.1.3 | Selected | BSD-3-Clause | 1 | 1 |
| Flask-SocketIO | 5.6.1 | Selected | License :: OSI Approved :: MIT License | 1 | 0 |
| fmod_toolkit | 0.1.3 | Outside lock | MIT wrapper; proprietary FMOD DLL **not covered by MIT** | 1 | 1 |
| fsspec | 2026.9.0 | Outside lock | BSD-3-Clause | 1 | 0 |
| google-auth | 2.58.0 | Selected | Apache 2.0 | 1 | 0 |
| google-genai | 1.75.0 | Selected | Apache-2.0 | 1 | 0 |
| h11 | 0.16.0 | Selected | MIT | 1 | 0 |
| httpcore | 1.0.9 | Selected | BSD-3-Clause | 1 | 0 |
| httpcore2 | 2.13.1 | Selected | BSD-3-Clause | 1 | 0 |
| httpx | 0.28.1 | Selected | BSD-3-Clause | 1 | 1 |
| httpx2 | 2.13.1 | Selected | BSD-3-Clause | 1 | 1 |
| idna | 3.19 | Selected | BSD-3-Clause | 1 | 1 |
| itsdangerous | 2.2.0 | Selected | License :: OSI Approved :: BSD License | 1 | 0 |
| Jinja2 | 3.1.6 | Selected | License :: OSI Approved :: BSD License | 1 | 0 |
| jsonschema | 4.26.0 | Selected | MIT | 1 | 1 |
| jsonschema-specifications | 2025.9.1 | Selected | MIT | 1 | 0 |
| llvmlite | 0.50.0 | Selected | BSD-2-Clause AND Apache-2.0 WITH LLVM-exception | 2 | 2 |
| lz4 | 4.4.5 | Selected | License :: OSI Approved :: BSD License | 1 | 3 |
| MarkupSafe | 3.0.3 | Selected | BSD-3-Clause | 1 | 1 |
| mcp | 2.2.0 | Selected | MIT | 1 | 1 |
| mcp-types | 2.2.0 | Selected | MIT | 1 | 0 |
| numba | 0.68.0 | Selected | BSD | 2 | 14 |
| numpy | 2.5.4 | Selected | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 20 | 23 |
| olefile | 0.47 | Selected | BSD | 4 | 0 |
| opentelemetry-api | 1.45.1 | Selected | Apache-2.0 | 1 | 0 |
| packaging | 26.3 | Outside lock | Apache-2.0 OR BSD-2-Clause | 7 | 0 |
| pefile | 2024.8.26 | Outside lock | MIT | 1 | 0 |
| pillow | 12.3.0 | Selected | MIT-CMU | 1 | 8 |
| pyasn1 | 0.6.4 | Selected | BSD-2-Clause | 1 | 0 |
| pyasn1_modules | 0.4.2 | Selected | BSD | 1 | 0 |
| pycparser | 3.0 | Selected | BSD-3-Clause | 1 | 0 |
| pydantic | 2.13.5 | Selected | MIT | 1 | 0 |
| pydantic_core | 2.46.5 | Selected | MIT | 1 | 1 |
| pyfmodex | 0.7.2 | Outside lock | MIT | 1 | 0 |
| pyinstaller | 6.22.3 | Outside lock | GPLv2-or-later with a special exception which allows to use PyInstaller to build and distribute non-free programs (including commercial ones) | 1 | 10 |
| pyinstaller-hooks-contrib | 2026.9 | Outside lock | License :: OSI Approved :: Apache Software License; License :: OSI Approved :: GNU General Public License v2 (GPLv2) | 1 | 0 |
| PyJWT | 2.15.1 | Selected | MIT | 2 | 0 |
| python-engineio | 4.14.0 | Selected | MIT | 1 | 0 |
| python-multipart | 0.0.32 | Selected | Apache-2.0 | 1 | 0 |
| python-socketio | 5.16.4 | Selected | MIT | 1 | 0 |
| pywin32 | 312 | Selected | PSF | 15 | 59 |
| pywin32-ctypes | 0.2.3 | Outside lock | BSD-3-Clause | 1 | 0 |
| PyYAML | 6.0.3 | Selected | MIT | 1 | 1 |
| referencing | 0.37.0 | Selected | MIT | 1 | 0 |
| requests | 2.34.2 | Selected | Apache-2.0 | 2 | 0 |
| rpds-py | 2026.6.3 | Selected | MIT | 1 | 1 |
| ruff | 0.16.7 | Selected | MIT | 1 | 1 |
| scriptneko | 0.1.0.dev0 | Selected | Project policy GPL-3.0-only; installed editable metadata may be older | 0 | 0 |
| setuptools | 84.2.1 | Outside lock | MIT | 21 | 8 |
| simple-websocket | 1.1.0 | Selected | License :: OSI Approved :: MIT License | 1 | 0 |
| sniffio | 1.3.1 | Selected | MIT OR Apache-2.0 | 3 | 0 |
| sse-starlette | 3.5.0 | Selected | BSD-3-Clause | 2 | 0 |
| starlette | 1.7.0 | Selected | BSD-3-Clause | 1 | 0 |
| tenacity | 9.1.4 | Selected | Apache 2.0 | 1 | 0 |
| texture2ddecoder | 1.0.6 | Outside lock | MIT License | 1 | 1 |
| tinycss2 | 1.5.1 | Selected | License :: OSI Approved :: BSD License | 1 | 0 |
| tpk_ar | 0.2.4 | Outside lock | MIT License | 1 | 0 |
| truststore | 0.10.4 | Selected | MIT | 1 | 0 |
| typing_extensions | 4.16.0 | Selected | PSF-2.0 | 1 | 0 |
| typing-inspection | 0.4.4 | Selected | MIT | 1 | 0 |
| UnityPy | 1.25.4 | Outside lock | MIT License | 1 | 2 |
| urllib3 | 2.8.0 | Selected | MIT | 1 | 0 |
| uvicorn | 0.54.0 | Selected | BSD-3-Clause | 1 | 1 |
| waitress | 3.0.2 | Selected | ZPL 2.1 | 1 | 1 |
| webencodings | 0.6.1 | Selected | License :: OSI Approved :: BSD License | 1 | 0 |
| websockets | 16.1.1 | Selected | BSD-3-Clause | 1 | 2 |
| Werkzeug | 3.1.9 | Selected | BSD-3-Clause | 1 | 0 |
| wsproto | 1.3.2 | Selected | MIT | 1 | 0 |
| xlrd | 2.0.2 | Selected | BSD-3 plus advertising/acknowledgment terms; **GPL blocker** | 1 | 0 |
| xlwt | 1.3.0 | Selected | BSD-3 + advertising BSD + LGPL-2.1-or-later portions; dev only | 0 | 0 |

The table shows each installed name/version once. Locked packages not
present locally were not inspected: httpx2-jsfetch 1.0.

## JavaScript

Development packages are not automatically shipped. The three actual browser
distributions and their MIT notices are identified in [THIRD_PARTY](../THIRD_PARTY.md).

| Package | Installed | Lock evidence | Declared terms | Notice files |
| --- | --- | --- | --- | ---: |
| @playwright/test | 1.63.0 | Version present | Apache-2.0 | 2 |
| @socket.io/component-emitter | 3.1.2 | Version present | MIT | 1 |
| @typescript/typescript-win32-x64 | 7.0.2 | Version present | Apache-2.0 | 2 |
| acorn | 8.19.0 | Version present | MIT | 1 |
| debug | 4.4.3 | Version present | MIT | 1 |
| engine.io-client | 6.6.7 | Version present | MIT | 1 |
| engine.io-parser | 5.2.3 | Version present | MIT | 1 |
| js-sha256 | 0.11.1 | Outside lock | MIT | 1 |
| js-sha256 | 1.0.0 | Version present | MIT | 1 |
| ms | 2.1.3 | Version present | MIT | 1 |
| papaparse | 5.7.0 | Version present | MIT | 1 |
| playwright | 1.63.0 | Version present | Apache-2.0 | 2 |
| playwright-core | 1.63.0 | Version present | Apache-2.0 | 2 |
| socket.io-client | 4.8.4 | Version present | MIT | 1 |
| socket.io-parser | 4.2.7 | Version present | MIT | 1 |
| typescript | 7.0.2 | Version present | Apache-2.0 | 2 |
| vscode-jsonrpc | 9.0.0 | Outside lock | MIT | 1 |
| ws | 8.21.3 | Version present | MIT | 1 |
| xmlhttprequest-ssl | 2.1.2 | Version present | [{"type": "MIT", "url": "http://creativecommons.org/licenses/MIT/"}] | 1 |

Blank or short package metadata is not a missing license conclusion by itself.
Consult the original notice and exact subcomponents; do not infer compatibility
from a package name or generic `BSD` label.
