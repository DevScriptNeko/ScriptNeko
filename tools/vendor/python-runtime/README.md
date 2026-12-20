# Python runtime source and notice evidence

These unmodified upstream build metadata and component license texts accompany
the exact CPython 3.14.8 / 20261009 runtime closure used by the offline builder.
Each platform manifest pins the official full-build download and native bindings.
Windows uses the exact full-build installation. Linux retains matching ELF build
IDs from the stripped install-only build; SHA-256 of every distributed file is
recorded by the runtime exporter. Python tests, base pip, development artifacts
and unused legacy terminal databases are not application dependencies.

The optional Linux `_dbm` extension (Sleepycat BerkeleyDB) is deliberately omitted.
ScriptNeko uses SQLite and does not import dbm/shelve. GNU readline/GDBM are not
linked: upstream uses BSD libedit and disables GDBM. Remaining interpreter-native
license terms are preserved here. The upstream full archives omitted the zstd
notice referenced by their metadata; the exact zstd 1.5.7 BSD notice was recovered
from its versioned official repository and its URL/hash are pinned.

Original sources:
- https://github.com/astral-sh/python-build-standalone/releases/tag/20261009
- https://github.com/astral-sh/python-build-standalone/blob/20261009/docs/distributions.rst
- https://github.com/facebook/zstd/blob/v1.5.7/LICENSE

These are technical provenance and notice facts, not a blanket legal certificate.
External dependencies preserve their separate terms in the bundled dist-info
metadata. In particular, Microsoft runtime redistributable terms must remain
part of the platform's distribution review; PSF/GPL labels do not relicense them.
