# Sources for bundled browser libraries

The browser libraries retain their upstream MIT terms. ScriptNeko ships the
unchanged npm distributions, their complete original notices and hash-pinned
preferred-source/build archives. This resolves the browser part of audit L-06;
other native/runtime source obligations require their own evidence.

| Component | Immutable source | Original published distribution |
| --- | --- | --- |
| Socket.IO client 4.8.4 | [Official monorepo commit](https://github.com/socketio/socket.io/tree/11a6f561a757264c3231c3383c4cdbf37bcf52de) | [Versioned npm metadata](https://registry.npmjs.org/socket.io-client/4.8.4) |
| PapaParse 5.7.0 | [Official commit](https://github.com/mholt/PapaParse/tree/555c1c1b6175e7a043adf8694983776a1e6fdeeb) | [Versioned npm metadata](https://registry.npmjs.org/papaparse/5.7.0) |
| js-sha256 1.0.0 | [Official commit](https://github.com/emn178/js-sha256/tree/9a54fb31d4594762987e1b5d175265f6bac921de) | [Versioned npm metadata](https://registry.npmjs.org/js-sha256/1.0.0) |

The exact archives and [manifest](../../tools/vendor/browser-sources/manifest.json)
are in `tools/vendor/browser-sources/`. Read the
[verification and rebuild instructions](../../tools/vendor/browser-sources/README.md).
These archives must accompany the application's corresponding release source;
external URLs and hashes alone are not the chosen delivery mechanism.

The verifier does not claim byte-identical rebuilds where an upstream build
depends on unpinned tools. It verifies archive integrity, actual editable
sources/build configuration and the exact shipped bundle/notice against the
original npm archive. No network request occurs at normal startup or during the
default verification command.
