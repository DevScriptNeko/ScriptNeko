# Browser preferred sources

This directory accompanies the three unchanged browser distributions in
`static/`. It is release material, not an application download cache. Keep it
with the versioned Corresponding Source package. Normal startup makes no request
to GitHub or npm.

| Browser component | Preferred source | Build material included |
| --- | --- | --- |
| Socket.IO client 4.8.4 | Curated archive from official monorepo commit `11a6f561a757264c3231c3383c4cdbf37bcf52de` | Client/parser/Engine.IO/emitter editable sources, compiler configurations, Rollup configuration, postcompile script, root package lock and upstream notices |
| PapaParse 5.7.0 | Official commit `555c1c1b6175e7a043adf8694983776a1e6fdeeb` | `papaparse.js`, Grunt build configuration, package metadata, tests and MIT notice; upstream supplies no npm lockfile |
| js-sha256 1.0.0 | Official commit `9a54fb31d4594762987e1b5d175265f6bac921de` | Editable `src/*.mjs`, Rollup configuration, package lock, tests and MIT notice |

`manifest.json` pins every source archive and original npm distribution by
SHA-256 and size. npm archives also retain their registry SHA-512 integrity.
The published versions' npm `gitHead` values were checked against these commits.
PapaParse and js-sha256 archives are unmodified primary-upstream files.
The Socket.IO archive is a deterministic derivative of the pinned official
tarball. It omits 596 optional files from examples and test trees, including
sample photos and private-key/certificate fixtures, plus unrelated media.
The client, parser, Engine.IO, emitter, build scripts, lockfile and 13
upstream license files remain. `manifest.json` preserves the upstream URL,
hash, size, exact excluded paths and curated archive hash. The verifier's
explicit `--fetch-missing` can regenerate it after checking the original
upstream bytes. Component licenses remain in force. No ScriptNeko game,
project or user data is included.

## Verify without downloading

```sh
python tools/vendor_sources.py
node tools/vendor_assets.cjs --check
python -m unittest discover -s tests -p test_vendor_sources.py -v
```

The Python verifier checks complete archive bytes, safe in-memory tar reads,
source/build file hashes, package identity, and byte equality of shipped bundles
and notices against the pinned npm distributions. It does not execute upstream
scripts. To recover a missing archive explicitly, use
`python tools/vendor_sources.py --fetch-missing`. Downloaded bytes must still
match the existing manifest; this option cannot approve a new version.

## Rebuild or modify

Use a separate development directory and extract the relevant `*-source.tar.gz`
there. Use a maintained Node.js/npm toolchain; ScriptNeko currently pins Node
24 in its development metadata. Review upstream scripts before running them.
Build dependencies are development tools, not runtime downloads.

- **Socket.IO:** use a POSIX shell (Linux/WSL on Windows). In the monorepo root,
  run `npm ci --ignore-scripts`, then compile workspaces `engine.io-parser`,
  `socket.io-parser`, `engine.io-client` and `socket.io-client` with
  `npm run compile --workspace=<name>`, in that order. Run
  `npm run build --workspace=socket.io-client`; the browser product is
  `packages/socket.io-client/dist/socket.io.min.js`. The emitter's editable
  JavaScript is already present and needs no TypeScript compilation.
- **PapaParse:** run `npm install --ignore-scripts`, retain the resulting lock
  for a new maintained build, then `npm run build`. The product is
  `papaparse.min.js`. The upstream version did not publish a build lock; no claim
  of a byte-identical fresh build is made.
- **js-sha256:** run `npm ci --ignore-scripts`, then `npm run build`. The browser
  product is `build/sha256.min.js`.

ScriptNeko currently distributes the exact upstream npm build; it makes no local
patches to these libraries. An editable-source/build-material check is not a
claim that every upstream build is bit reproducible across toolchains. When
upgrading or locally modifying a library, review its source and notices, record
the new immutable commit/archive hashes, preserve the changed source and build
scripts, update the lock and manifest, then re-run functional and integrity tests.
