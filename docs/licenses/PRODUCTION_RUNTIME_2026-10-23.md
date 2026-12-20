# Production dependency evidence — 23 October 2026

**Historical environment evidence.** These counts describe the exact isolated
environments below. Later offline packaging is recorded separately in the
[26 October review ledger](OFFLINE_DEPENDENCY_REVIEW_2026-10-26.json); this report
does not certify a newer package merely because it uses the same dependencies.

Fresh isolated environments were installed from the same `uv.lock` with
`--locked --no-dev --all-extras` and CPython 3.14.8. The author's existing
development environment was not copied, synchronized or treated as a product.

| Actual environment | Production packages | Native package files hashed | Complete license/notice artifacts read |
| --- | --- | --- | --- |
| Windows x64 | 67 | 130 | 114 |
| Linux x64, Ubuntu under WSL | 66 | 75 | 99 |

Platform differences follow the lock's markers, including Windows-only pywin32.
The Linux environment really installed Linux wheels and ran its Linux
interpreter; its results are not inferred from Windows metadata. The scanner
includes versioned `.so` libraries as well as `.dll`, `.pyd` and `.so` files.

Both inventories found:

- No `xlrd`, `xlwt`, UnityPy, FMOD toolkit, pyfmodex, Ruff or PyInstaller in the
  production package set. Independent XLS is part of the application; foreign
  spreadsheet libraries are development-only test oracles.
- Every installed version matched the lock and every selected package had local
  notice evidence. The exact original notice bytes and native hashes were read.
- Interpreter PSF license evidence was present. The complete frozen patcher
  separately carries its own Python/Tcl/Tk/OpenSSL/libffi/zlib-ng notices.

Reproduce using the interpreter in a newly installed production environment:

```sh
python tools/audit_runtime.py .artifacts/production-runtime-new.json
```

The command rejects known forbidden/stale tools, missing artifacts and version
mismatches. It reads package metadata/files without importing package code and
writes private evidence below `.artifacts/` only.

Receipts for this run are under `.artifacts/gpl-release-remediation-20261023/`:
`windows-production-inventory.json` and `linux-production-inventory.json`.
They record versions, declared terms, complete notice hashes, native files,
interpreter notice hashes and the exact lock hash. The initial development-only
[dependency inventory](DEPENDENCY_INVENTORY_2026-10-23.md) is historical and
includes tools/stale packages intentionally absent from these environments.

This is actual environment/notice evidence, not a generic SPDX compatibility
certificate. Preserve composite native terms, exceptions and any applicable
source obligations. It is also not a finished offline product distribution:
re-audit the actual copied interpreter/native closure, include its notices and
applicable sources, and test the extracted Windows/Linux product before shipping
that future bundle.
