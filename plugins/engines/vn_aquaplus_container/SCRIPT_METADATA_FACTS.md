# AQUAPLUS BIN: evidence before dialogue implementation

> Documentation review: 27 October 2026. This is a dated format-facts and
> qualification record. Earlier source pins, observations and test results
> retain their original dates and limits; this prose review neither repeats
> native-game checks nor grants rights over referenced code or assets.

Recorded on **23 October 2026**, following the [plan](../../../docs/development/game-plugin-rewrite/AQUAPLUS_DIALOGUE_PLAN.md). Primary author sources are pinned to `ce068288217e287da62d7e6a38300a56b290b238`: [CSTS.cs](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/AquaPlusEditor/CSTS.cs), [DBD.cs](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/AquaPlusEditor/DBD.cs), [README](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/README.md). The full pinned tree had no LICENSE, COPYING or NOTICE, and the inspected files had no notices. No implementation, library, binary or EXE rules were adopted. Private receipts retain URLs, full SHA values and sizes, not copies of the author's code.

`CSTS.cs` interprets numeric magic `0x43535453` in either byte order (physical `STSC`/`CSTS`). Its extraction scans instruction/text-boundary candidates; it does not prove a complete bytecode partition or argument typing. No automatic character substitution, table append or editor signature is accepted. Only four-byte magic/endianness recognition is admitted, not dialogue or instruction parsing.

`DBD.cs` provides neither magic nor an explicit record schema. The first dword is treated as a count, but string/pointer boundaries are heuristic. A count fitting the file length does not qualify DBD. Record boundaries, column types, text roles, references and controls lack an independent specification. Constant-length replacement does not repair misclassification of a field as dialogue.

Unknown BIN remains opaque. No compression, XOR, secret or access-control transformation was admitted. This neither identifies DRM nor certifies legality. See the [source/publication policy](../../../docs/development/game-plugin-rewrite/LEGAL_AND_SOURCES.md).

## First complete prefix census

Admitted outer SDAT indexes contained **929 non-font BIN records** (578/351), all in `DataBase2`. Each was read to at most 64 bytes, totaling 59,456 bytes. None had `STSC`, `CSTS` or `LZ77` magic. The first little-endian 32-bit value ranged from 1 to 585: a numeric observation, not DBD evidence. Record sizes ranged from 94 to 125,380 bytes. Full SHA/stat values for both `DataBase2.sdat` files remained identical; no strings were decoded and no names or prose were stored.

At that initial census, the original SDAT variant still rejected `Exi_UT2` in the first directory for colliding names. Its members were not read and validation was not bypassed. The later separate [ordinal transport](ORDINAL_FORMAT_FACTS.md) changes record identity, not dialogue qualification. Other admitted archives had no direct BIN records. The census cannot exclude scripts in other depots, missing files or unqualified nested formats. These directories had assets without the main EXE, so this was not qualification of complete games or all dialogue.

A safe diagnostic can report only length, recognized magic/endianness and a four-byte-prefix hash. This package copy documents the unregistered diagnostic, not a dialogue format. No dialogue format or editable units are registered.

## Implemented diagnostic subset

`plugins/engines/vn_aquaplus_container/script_metadata.py` provides an independent `ScriptEnvelopeProbe`, without dialogue parse/build or registration. It accepts explicit bounded spans, reads at most four bytes, restores the stream position and reports only magic candidates. It interprets no DBD count or other dwords. Invalid types, limits, short reads and cancellation fail explicitly, without a scanning fallback.

Nine original tests passed; together with 16 SDAT tests, the total was 25 passes. Ruff passed. Unchanged diagnostic code separately read all 929 records: 3,716 prefix bytes, zero qualified STSC/CSTS envelopes and zero string decodes. Full source hashes/stats stayed identical; the receipt pins both module SHA values. This second run was not dialogue import/export.

Further work requires proven DBD record boundaries/widths, column types, name/UI/dialogue distinctions and references/controls, or actual STSC scripts with instruction-grammar evidence. These facts do not justify heuristic editing. Private `sources.json`, `census.json` and `metadata-proof.json` in the plan's evidence directory contain no game assets, keys, fonts or exports.
