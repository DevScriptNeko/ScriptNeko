# ScriptNeko OCR for Windows x64

The recorder, translation editor and subtitle player share one executable. See [the user guide](../../docs/en/features/screen-ocr.md) for recording, translation and playback.

## Build from the repository or the source ZIP

Use a Windows machine with .NET Framework 4.8, Visual Studio 2022 Build Tools (MSBuild and Roslyn C#) and Windows SDK 10.0.22621.0. From the extracted root run in PowerShell

```powershell
.\tools\ocr-player\build.ps1 -OutDir .\out
```

Pass `-Csc` or `-Sdk` to select another Roslyn compiler or SDK version. Output is `out\ScriptNekoOCR.exe`. No Windows SDK components ship in the ZIP. Keep the entire optional `tessdata` folder next to the executable for Japanese Tesseract models. The recorder also works with Windows OCR alone.

From the full repository, `python tools/build_ocr_player.py` compiles the EXE, writes the matching source and recorder archives and updates the resource hashes. Check with `python tools/build_ocr_player.py --check`. The latter runs without a Windows SDK or WinRT.

## Verification

Run `SingleInstanceTest` to check a second launch from another process, restoring a minimized recorder, restarting after exit and keeping separate player folders independent. The test uses an isolated event name. The command-line reader used by Luna stays independent of the recorder.

Run `AreaTest` on a Windows desktop with a reader installed. It exercises switching session areas, a pending read, choice selection, focus loss, hover, pause, playback and invalidation on a synthetic board without capturing the desktop.

Run `CaptionTest` on the same desktop to check dragging during preview and editing, saved positions after a resolution change, the protected capture area, native window opacity, font and colour changes, and preserving an active selection. It uses temporary preferences and synthetic text. Set `SN_OCR_TEST_PREVIEW=1` for screenshots of the test controls.

Run `SurfaceTest` on a Windows desktop to exercise the sliding header, separate background and text opacity, caret placement on clear backgrounds and the temporary capture outline. The test only sends mouse messages to its own windows.

Build and run `QuickStartTest` to check the English and Polish first screen, reader selection, options, pause, patch isolation and the direct transition to recording. The test only uses synthetic fixtures. `SN_OCR_TEST_PREVIEW=1` saves renders of the test controls in the temporary directory.

Use `-Test InlineTest` to exercise the clickable Record preview and its editor on a Windows desktop with one reader installed. The test substitutes synthetic OCR results and checks stable reads, stale results during typing, source preservation, edit recovery, resuming, patch output and placement on different displays. Set `SN_OCR_TEST_PREVIEW=1` to render only the synthetic controls into the temporary directory.

Build and run `ChoiceReaderTest` to check the one-shot Luna bridge with a synthetic reader, `ScreenKeysTest` for v1 lookup keys and ambiguous spacing, and `PlaybackTest` for the settings, captions and in-memory history. Each uses the same `-Test` option described below.

The native Luna overlay requests `--list-readers` (UTF-8 engine, tab and language per line) and `--read-choice ENGINE LANGUAGE`. The latter always requires interactive selection. It returns a single UTF-8 result on stdout, without a newline. Exit codes are 0 for success, 2 for cancel, 3 for no text, 4 for no reader and 5 for unavailable or stale capture. No coordinates or text are passed on the command line.

Run the native editor test with `-Test DirectTest` and launch `DirectTest.exe` in a clean output folder with a supported OCR engine installed. The test uses synthetic input and checks automatic recording, editing, simultaneous arrival of new lines, recovery from a conflicting write, navigation, resuming and patch creation.

Compile tests by passing `-Test DialogueTest`, `-Test ScreenReaderTest` or `-Test TesseractReaderTest` to the build script. Launch the corresponding EXE from the output directory. The reader tests use synthetic text panels. Japanese model tests need the two files in `tessdata`. English reader tests return 77 if the required engine or model is absent. No game files are needed.

Use `-Test RegionsTest` for coordinate mapping and temporary storage. The Windows Forms test `-Test RegionPanelTest` needs a desktop and at least one OCR language. It checks the save and preview controls using its own windows. Run `-Test ResolutionTest` with Windows OCR en-US and the approved Tesseract Japanese pair to cover all 42 synthetic cases. The test prints any unavailable readers and returns 77 if none are installed. Each layout is drawn at its native resolution and also scaled from 1080p.

Run the optional WinForms check with `-Test DesktopFlowTest` and start `DesktopFlowTest.exe en-US`, `eng`, `jpn` or `jpn_vert` on an interactive test desktop. It renders a private synthetic board in memory and simulates focus. It exercises automatic capture and sends the manual shortcut messages to the test form with a simulated crop selection. Leave Ctrl+Alt+F6 and Ctrl+Alt+F7 available. Pass `--foreground` as a second argument only on a dedicated test desktop for a focus-gated screen capture of that same board in automatic mode.

Use `-Test LiveReaderTest` to check the private stream used by the desktop editor. `SessionTest` checks saved game setups and automatic area changes. `RecentLinesTest` covers navigation and opt-in comparison of similar lines. `ModelsTest` checks model integrity and installation in temporary storage. To exercise the optional Japanese filters with synthetic horizontal and vertical text, run `JapaneseTextTest` with Tesseract 5 and both Japanese models available.

## Optional Windows OCR engine setup

Choose **+ Add language** in the standalone recorder or the native overlay.
If Tesseract is missing, **Get installer** downloads the official
[5.5.3 Windows x64 release](https://github.com/tesseract-ocr/tesseract/releases/tag/5.5.3).
**From file** accepts the same installer offline. Both routes require exactly
26,573,224 bytes and SHA-256
`bee9e3434bd94fd65387d9be28cd467a41f61b1275383b55b0f59a1331270ae4`.
ScriptNeko asks before opening the verified file. Choose all users and the
default Program Files location. When setup exits, the picker checks again
for Tesseract. Use **Refresh** after a separate installation. The app does
not replace an existing reader. No dialogue or screenshots are sent.

Use `-Test SetupPanelTest` for the English and Polish controls and simulated
installer outcomes. `-Test TesseractSetupTest` exercises file verification.
Neither test starts the installer.

## Components and source

The executable, its source files and build instructions are distributed under GPL-3.0-only. See LICENSE. The icon is a derivative of the ScriptNeko logo. The source archive includes the SVGs, icon generation script and provenance. The two optional Japanese language models are distributed unmodified under Apache-2.0 with their own LICENSE and NOTICE from the recorder package. Source is [tessdata_fast at 8741641](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd). [Tesseract](https://github.com/tesseract-ocr/tesseract/tree/080da83cc51c4ef8b324a7e03146fe0bd7e0944b) is an optional system installation. Tested with v5.3.0.20221214. No Tesseract executable or native library is bundled.
