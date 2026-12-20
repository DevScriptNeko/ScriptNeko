# Standalone Windows patch installer

Offline runtime is shared across plugins' native exports. Recipients extract
the whole release ZIP/run ScriptNekoPatcher.exe, without Python, ScriptNeko server,
API key or codec plugin. ZIP contains exactly ScriptNekoPatcher.exe/README.txt;
manifest, banner, payload embed in EXE, README combines instructions/full notices.
Runtime streams container members without extracting patch data to temporary
storage. Shared game_patches/install.py owns installation/backup/recovery.

Runtime1.3 adds extras including EXEs/folder hierarchies. Manifest extras binds
relative destination, size, SHA-256, extras/NNNN.bin member. Files copy as data,
never execute. Runtime1.4 raises combined native/extra files to 8192; extras still
≤4096, total outputs≤16 GiB, manifest/native journal≤32 MiB. Reading runtime1.0–1.3
retains previous4096-file bound; extras require≥1.3. Path/case/file-directory
collisions/private .scriptneko* names rejected; still only 2 outer ZIP files.

Native journalv3 covers both groups as one recoverable operation. First install
records existing bytes or absence. Extra replacement always backs up, even with
general backup checkbox off. Restore reinstates originals/deletes newly added
files without overwriting later foreign edits. Empty created directories may remain.

Runtime 1.5.0 is the current shared patcher. Its Info panel offers **Save source**,
and `--extract-source OUTPUT.zip` saves the exact embedded preferred-source
archive. The application distribution also includes that patcher archive and its
notices. This is separate from `ScriptNeko-source.zip`, which contains the full
application/build source. Earlier runtime versions listed above describe supported
reader history, not the current build version.

## Building trusted runtime

Distribution maintainer builds on Windows x64 after all runtime sources stabilize,
never compiling plugin/project-user-supplied code.

```powershell
.\.venv\Scripts\python.exe -m pip install -r tools/game-patcher/requirements.txt
.\.venv\Scripts\python.exe tools/build_game_patcher.py
```

Outputs: static/runtime/game-patcher/ScriptNekoPatcher.exe,
THIRD_PARTY_LICENSES.txt, runtime.json and ScriptNekoPatcher-source.zip. Build uses --onefile --windowed --noupx
and separate temporary work directory. No installation config, project DB, game
files or keys enter binary. This is shared runtime, not a game-specific patch.
Generator places manifest, banner, deltas/verified index before unchanged PyInstaller
archive; archive cookie remains at file end. No per-project recompilation.

Receipt binds runtime/PyInstaller versions, platform, EXE/notice size/SHA-256 and
source fingerprint. Generator verifies it before embedding binary. Fingerprint
uses sorted SOURCE_FILES: UTF-8 relative path, NUL,32 raw SHA-256 bytes, newline.
Sources changing during build block publication; any source change requires rebuild.

Shared/composed EXEs are unsigned. Container requires trailing PyInstaller cookie;
appending an external overlay/certificate needs dedicated format support before
being offered as supported distribution. Receipt/hash always describe final bytes.

Notices come from actual Python LICENSE.txt, local PyInstaller COPYING.txt and
license.terms inside actual Tcl/Tk DLL ZIPFS. Preserve original text including
PyInstaller bootloader exception in whole release. Pinned OpenSSL/libffi/zlib-ng
texts come from tools/vendor/game-patcher-licenses; manifest records source URLs,
versions, hashes and dependency identification. Changed actual DLL/vendored notice
blocks build until metadata review. Refresh notices without changing verified EXE:

```powershell
.\.venv\Scripts\python.exe tools/build_game_patcher.py --refresh-notices
```

## Recipient window

1160×290 PNG banner displayed580×145, title, version, author, welcome/game-directory
selection. Info opens instructions/change log/credits; empty sections create no
tabs. Release palette independently controls accent, background, panels, inputs,
text, muted text, borders, primary-button text, progress. Backups default on. Install,
restore originals, recover interrupted operations available. Preparation/apply
can cancel; commit, rollback/recovery must finish.

Worker thread performs file work, never Tk calls; it queues messages for main UI
thread. Closing during work does not abruptly end process/rollback. README/UI
use project target language, not author's interface language. Full Polish/English
strings included; regional variants such as pl-PL use base language. Missing
language falls back to English. Author-supplied text remains as entered.

## Explicit QA CLI

Commands below test prepared fixtures. No parameter/destination comes from plugin
scripts. Game data changes only on explicit --apply/--restore/--recover with
--package/--game.

```powershell
.\ScriptNekoPatcher.exe --verify C:\Tests\Patch\ScriptNekoPatcher.exe --receipt C:\Tests\verify.json
.\ScriptNekoPatcher.exe --apply --package C:\Tests\Patch\ScriptNekoPatcher.exe --game C:\Tests\Game --backup --receipt C:\Tests\apply.json
.\ScriptNekoPatcher.exe --restore --package C:\Tests\Patch\ScriptNekoPatcher.exe --game C:\Tests\Game --receipt C:\Tests\restore.json
.\ScriptNekoPatcher.exe --recover --package C:\Tests\Patch\ScriptNekoPatcher.exe --game C:\Tests\Game --receipt C:\Tests\recover.json
```

--receipt must be new; contains ok/result or stable error code, no traceback/foreign
exception content. Windows windowed builds should not rely on stdout; automation
uses receipt/process exit code. CLI opens no window/makes no network requests.
