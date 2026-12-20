# Plain YOX archives and MUSICUS! scripts

The exact qualified sources are key-zero ADV+++ archives that use ordinary
zlib payloads and indexed allocation. The engine vendor distinguishes
compression from optional encryption in its developer tools. The codec
refuses nonzero keys and never handles encrypted variants. Rebuilding
preserves original payloads, index order, unknown timestamp fields and
alignment. Only changed members get appended and their index extents updated.
The [official ADV+++ documentation and download](https://www.yox-project.com/jp/adv_ppp/download.htm)
is a technical reference.

The independent script implementation uses historical compiler observations
from locally authored fixtures and validated native data boundaries.
The opcode map is limited to the exact qualified game edition. Translation
edits append to the CP932 string pool and repoint only the selected message.
The native instruction and branch positions remain stable. Direct voice-group
links use a bounded voice command and its indexed audio clip. Group labels are
native numeric identifiers. Character names for those identifiers are not
established. No upstream code, executable, or game resource is bundled.

The 1.2 provider also supports authored character aliases and fixed English voice and track UI labels. The original recipes remain compatible. Track labels are limited to 32 CP932 bytes and preserve their original numeric suffix.
