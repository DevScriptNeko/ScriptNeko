# Fatal Twelve — scenario dialogue subset

Enable `vn_renpy_container` 1.7.0 and this data profile separately. A later provider version is compatible only if it supplies the recipe's pinned `rpa3-py2` 1.0.0 and `rpyc-editable` 1.0.0 codecs with the specified variants. The profile matches only the exact SHA-256 of `game/scenario.rpa` listed in `profiles.json`; other builds must be qualified independently. Platform is Windows, distribution unverified.

The 29 explicit compiled scenario members expose 18,140 proven editable literals. Another 44 native units are opaque and excluded from editing. Empty and one equal rendering per member passed exact byte comparisons for all 29. All 29 also passed one host import and byte-identical no-op export. A separate one-member host test covered a synthetic text change, fresh import, unchanged other members and delta reconstruction. Other archives, graphics, source files, Python expressions, fonts, code, and runtime compatibility remain outside this profile.

No game asset or original dialogue is distributed. A separate pre-existing profile provides a graphics subset; these profiles are not automatically combined. No game was run as part of this qualification.
