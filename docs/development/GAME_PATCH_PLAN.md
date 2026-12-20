# Create patch — implementation and design

Status: ZIP generator with standalone Windows x64 patcher implemented, without
changing plugin SDK.

## Implemented version 1

Create patch beside Apply translation opens name, version, team, colors, PNG/JPG
banner and release-text configuration. Dialogues always included; approved
graphics optional. Language comes from project. Private browser account/project
settings retain colors/prepared banner; storage exhaustion is reported and deleted
banners do not return after refresh. Compact preview mirrors native installer
structure and omits empty information sections.

Host builds ordinary verified native export through active plugin, then bounded
copy/literal/XOR differences with gzip against retained originals. Unchanged
files never enter payload. Dissimilar content may require entire changed file;
no promise of small patches for every encrypted/compressed archive. Delta v2
supports repeated XOR, so archive re-encryption after index change need not send
all content. Runtime1.1 also reads v1 payloads; plugin export contract unchanged.

ZIP has exactly ScriptNekoPatcher.exe/README.txt. Manifest, deltas, optional banner
are inside EXE. README combines instructions/full notices; custom text replaces
only instructional part, never appended licenses. Recipient needs no Python,
server, AI keys or codecs/plugins. EXE reads patch data directly from its container.
Existing NativeGameApplication checks hashes, prepares all files, journals/backups,
rolls back interruption, supports cancellation/restoration. Reinstall recognizes
matching output; updates need matching retained originals. Foreign modifications
block writes. Close running games first.

Wizard also accepts extra files/whole folders, preserving game-relative hierarchy.
Extras embed in EXE and join the same installation/recovery operation. Replacing
an existing extra always saves original. Restore deletes patch-added files and
restores replaced files. EXEs are copied as data, never run. Extras alone can
produce a release when native export is unchanged. Profile-declared automatic
add-file strategies remain a separate future contract.

Projects need ready native export/portable path plan. Ordinary nonnative TXT/JSON
retain existing downloads. Release creation is a separate durable operation
with SSE, cancel, resumable observation after reload. ZIP publishes only after
project-revision revalidation. Generation/preview opens no installed game.
[API](GAME_PATCH_RELEASE_API.md),[runtime build/operation](GAME_PATCH_RUNTIME.md).

## Responsibility split

Use existing native export/application plan in [GAME_APPLICATION](GAME_APPLICATION.md).
Plugins rebuild exact game formats, for example CST/HG3 inside INT. Host owns
package/installer presentation, version checks, backup, progress, recovery. No second
parser or engine-specific writer. Generic packaging requires a verified output
set/relative path map and originals; otherwise explicit unsupported, never guessed
formats. Plain TXT/JSON export does not imply a working game installer.

Current SDK remains compatible. Future optional profile declarations may select
replacement versus an engine-supported override archive. This is proposed, not
a current capability. Host must validate mapping, versions/all files either way.
Plugins gain neither custom executable installer HTML, shell scripts nor arbitrary
recipient-computer writes.

## Release configuration design

Original proposal placed a compact menu beside Apply translation and fuller
configuration/preview in a dialog. Its fields are patch name/version/team,
project target language, banner/accent/optional logo, welcome/instructions/change
log/credits/completion text, dialogue/graphics/explicitly supported other assets
and ZIP/standalone installer sharing one manifest/install engine. The implemented
browser-persistence behavior above supersedes proposals for project-stored settings.

Artwork validates/prepares sizes through normal image handling. Text stays plain
or strictly bounded formatting, no executed HTML/JS. Preview matches final structure.
Recipient backup defaults on; creation reports progress/cancel before publication.

## Package contract

Release manifest binds patch/version, game profile, pinned codec versions, language,
file set, sizes and original/output SHA-256. Paths relative, portable, collision-free.
Game EXE may help detection but never substitutes verification of modified files.

Binary differences should be explicit/versioned, streamed/resource-bounded; output
hash verified before replacement. Engine-specific add-file strategies require
explicit profile/update/removal semantics. Only necessary payload, manifest,
release materials/host installer code belong in package, not project DB, comments,
tasks, private notes, API keys or accounts. No live ScriptNeko server/provider plugin
needed by recipient. Installer comes from versioned host distribution; trusted
build/signing is a separate release step, not arbitrary plugin-generated code.

## Recipient installation sequence

1. Select game directory/read supported manifest version.
2. Check originals, disk space/prior patch.
3. Prepare complete outputs in private staging/check hashes.
4. Persist backup/recovery journal before first replacement.
5. Replace with progress/cancel; rollback changed files before reporting failure.
6. Record patch version/offer original restoration.

Existing application guarantees apply, not a single filesystem-wide transaction.
Reinstall recognizes matching output; updates require explicitly supported previous
versions. Foreign mods/mismatched files block rather than overwrite.

## Historical rollout and remaining extension

Original order: shared manifest/native-export ZIP, standalone Windows installer/
banner-text preview, then optional engine add-file strategies. First two are
implemented above; the latter remains future. Synthetic tests should cover wrong
game version, tampered payload, traversal, collisions, disk exhaustion, cancellation,
process interruption, reinstall, update/uninstall. UI tests must never replace
user-installed game files.
