# Exact7.4.1.1270 compiled/source dependencies

`rpyc-source-pair`1.0.0 is Package API2. Pin
`{"variant":"rpyc-7.4.1.1270-source-pair-v1","compiled_file":"game/example.rpyc","source_file":"game/example.rpy"}`.
The source name must be the exact compiled name minus its final `c`. Both
physical files belong to one GamePackage and require independent edition SHA256
pins. The source member is opaque/read-only; only compiled may be replaced.

The pinned MIT author script.py at
cea83dd5cbdde2ee64c993f34900d8fa0d386cd9, load_appropriate_file680–768,
compares the16byte compiled trailer with UTF8 universal-newline source MD5.
CRLF and CR become LF; BOM and Unicode normalization are not removed. This is
the ordinary unlocked cache-selection checksum, not byte identity, provenance
or authentication. Full SHA256/lengths separately bind both physical files.
Mismatching source refuses. Neither forcing compilation nor a modified loader
is covered. No source script is parsed, evaluated, compiled or executed.

The existing explicit inert7.4.1 adapter validates the active slot and default
unlocked metadata. Replacement acceptance reconstructs only the baseline's
proven Unicode node IDs with that same adapter, then requires exact native
byte equality to its canonical writer. Empty/control-only fields may disappear
from the public Unit list; their inert Unicode nodes remain checked. Inactive
slot1, source digest, unknown instructions/metadata and opaque aliases must be
retained. A different RPYC with the same trailer is not an acceptable swap.

All reads/writes are bounded64KiB. Compiled files are<=64MiB and source files
<=16MiB. Inputs/outputs are exactly the required pair. Fresh immutable bytes and
SHA facts authorize payload extents; public snapshot/lookup caches do not.
The host owns stream lifetimes and distinct output files. One required-source
group prevents partial recipient selection and preserves both export names.

New pair code is original GPL-3.0-only, with full text in COPYING.md. Existing
MIT notices remain verbatim. Author sources are format/loading references only,
not redistributed implementation. No game resources, keys or executables are
included. Owned tests establish the provider; actual corpus, default-runtime
applicability, font rendering and exact game profiles need separate evidence.
