<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="illustrated/readme/banner-mobile.png" />
    <img src="illustrated/readme/banner.png" width="100%" alt="ScriptNeko — Game localization. Beautifully simple." />
  </picture>
</p>

<p align="center">
  <strong>Native game import · Dialogue in context · Patches for players</strong><br />
  Translate games from your Steam library or a local folder.
</p>

<p align="center">
  <a href="#get-started"><picture><source media="(min-width: 630px) and (max-width: 909px)" srcset="illustrated/readme/start.png" width="16%" /><img src="illustrated/readme/start.png" width="124" alt="Get started" /></picture></a>
  <a href="https://www.youtube.com/watch?v=ycCpbX0tPII"><picture><source media="(min-width: 630px) and (max-width: 909px)" srcset="illustrated/readme/demo.png" width="16%" /><img src="illustrated/readme/demo.png" width="124" alt="Watch demo on YouTube" /></picture></a>
  <a href="#find-your-game"><picture><source media="(min-width: 630px) and (max-width: 909px)" srcset="illustrated/readme/games.png" width="16%" /><img src="illustrated/readme/games.png" width="124" alt="Game list" /></picture></a>
  <a href="https://scriptneko.com/"><picture><source media="(min-width: 630px) and (max-width: 909px)" srcset="illustrated/readme/docs.png" width="16%" /><img src="illustrated/readme/docs.png" width="124" alt="Documentation" /></picture></a>
  <a href="https://discord.gg/YjjMU93gKR"><picture><source media="(min-width: 630px) and (max-width: 909px)" srcset="illustrated/readme/discord.png" width="16%" /><img src="illustrated/readme/discord.png" width="124" alt="Discord" /></picture></a>
  <a href="https://ko-fi.com/scriptneko"><picture><source media="(min-width: 630px) and (max-width: 909px)" srcset="illustrated/readme/support.png" width="16%" /><img src="illustrated/readme/support.png" width="124" alt="Support ScriptNeko on Ko-fi" /></picture></a>
</p>

<p align="center">
  <a href="illustrated/readme/editor-workspace.png"><img src="illustrated/readme/scene.png" width="100%" alt="Mira’s French dialogue and its English translation in the editor" /></a>
</p>

<p align="center">
  <a href="https://github.com/DevScriptNeko/ScriptNeko/releases/download/v1.1.0/ScriptNeko-1.1.0-Offline-x64.zip"><strong>Download · Windows &amp; Linux x64</strong></a> ·
  <a href="docs/licenses/OFFLINE_REVIEW_1.1.0.md#windows-runtime-terms">Windows terms</a> ·
  <a href="#features">Features</a> ·
  <a href="#gallery">Gallery</a> ·
  <a href="#find-your-game">Compatibility</a> ·
  <a href="#build-from-source">Build&nbsp;from&nbsp;source</a> ·
  <a href="#support-scriptneko">Support</a>
</p>

## <img src="illustrated/readme/i-tour.png" width="34" alt="" />Features

For a [supported edition](#find-your-game), ScriptNeko reads the game's own
scripts and archives, keeps the artwork alongside the dialogue and builds
a patch your players can install.

In *Moon Archive*, Mira asks you to meet her at the old lighthouse.
That name turns up again on a title card and in a cutscene. Here’s how a
team keeps all three in sync.

> Meet me at the old lighthouse when the last star falls.

[See ScriptNeko in action](https://www.youtube.com/watch?v=ycCpbX0tPII) or
[try the three-line demo](https://scriptneko.com/features/import-json.html) with the sample JSON file.

## <img src="illustrated/readme/i-photos.png" width="34" alt="" />Gallery

*Moon Archive* and *Harbor Lights* are demo projects. **Select any screenshot to see it at full size.**

### Choose a game from Steam or a folder

Pick an [installed game](docs/en/getting-started/first-project.md) or [open its folder](docs/en/getting-started/first-project.md#choose-a-game-folder).
Check which edition ScriptNeko recognizes, then choose the dialogue, artwork and videos you want to import.
The Steam library shown here uses demo data.

<p align="center">
  <a href="illustrated/readme/steam-library.png" title="Choose a game from Steam"><img src="illustrated/readme/gallery/steam-library-card.png" width="49%" alt="MUSICUS! selected in a demo Steam library of four games, with a verified file match" /></a>
  <a href="illustrated/screens/folder-recognized.png" title="Open a game folder"><img src="illustrated/readme/gallery/folder-recognized-card.png" width="49%" alt="Moon Archive recognized in a local folder with dialogue and artwork selected" /></a>
</p>

### Translate in context

Read the lines around Mira’s invitation. Check [translation memory](docs/en/features/dialogue-editor.md#reuse-a-translation) to see how you translated a similar phrase three chapters ago.
Mira is warm and direct. Link her lines to a [character profile](docs/en/features/terminology-and-context.md#characters) so the whole team can keep that tone.

<p align="center">
  <a href="illustrated/readme/editor-workspace.png" title="Translate in context"><img src="illustrated/readme/gallery/editor-workspace-card.png" width="49%" alt="Mira’s French dialogue beside the English translation and the chapter file list" /></a>
  <a href="illustrated/screens/character-form.png" title="Give each character a voice"><img src="illustrated/readme/gallery/character-form-card.png" width="49%" alt="Mira’s voice notes beside a list of speakers from the script" /></a>
</p>

### Localize the artwork and time the subtitles

Compare the title card with the original. For supported images, [preview the conversion](docs/en/features/graphics.md#check-a-replacement-in-game-format) to the game’s format before approving a version.
Time the lines against the video. [Export a separate track](docs/en/features/videos.md#save-and-export) in SRT or WebVTT, or use ASS to keep styling and keyframe animation.

<p align="center">
  <a href="illustrated/readme/artwork-review.png" title="Localize the artwork"><img src="illustrated/readme/gallery/artwork-review-card.png" width="49%" alt="The old lighthouse title card with two versions and artwork review controls" /></a>
  <a href="illustrated/screens/subtitle-style.png" title="Time the subtitles"><img src="illustrated/readme/gallery/subtitle-style-card.png" width="49%" alt="A lighthouse cutscene with the subtitle timeline, keyframes and text styling controls" /></a>
</p>

### Keep names consistent

Save *vieux phare* as “old lighthouse” in the [glossary](docs/en/features/terminology-and-context.md#glossary). The editor shows the agreed wording and a note when the term appears.
“The Beacon” or “the old lighthouse”? [Mention a teammate](docs/en/features/dialogue-editor.md#discuss-a-line-and-attach-a-screenshot) and leave the decision beside the line so the next reviewer can find it.

<p align="center">
  <a href="illustrated/screens/term-match.png" title="Keep names consistent"><img src="illustrated/readme/gallery/term-match-card.png" width="49%" alt="Glossary match for vieux phare with the English term old lighthouse and a usage note" /></a>
  <a href="illustrated/screens/line-discussion.png" title="Discuss the exact line"><img src="illustrated/readme/gallery/line-discussion-card.png" width="49%" alt="Grace and Jack confirming the wording of the title card in dialogue comments" /></a>
</p>

### Work as a team

[Share a line in chat](docs/en/features/collaboration.md#agree-on-a-line-with-a-teammate),
discuss a tricky phrase or [run a poll](docs/en/features/tasks.md#polls) when the team is split.
Turn a line or an image into a [task](docs/en/features/tasks.md) with an owner and a deadline. Reviewers can jump back to the original.
One of four files is complete. Open [project statistics](docs/en/features/statistics.md#check-progress-and-find-gaps) to see which speakers still have untranslated lines and which files need approval.

<p align="center">
  <a href="illustrated/screens/tasks-board.png" title="Assign the review"><img src="illustrated/readme/gallery/tasks-board-card.png" width="49%" alt="Task board with dialogue, terminology and subtitle checks at different stages" /></a>
  <a href="illustrated/screens/report-after.png" title="Find unfinished work"><img src="illustrated/readme/gallery/report-after-card.png" width="49%" alt="Project statistics with a breakdown by stage and one of four files complete" /></a>
</p>

### Share a game profile

A [profile ZIP](docs/en/administration/plugins.md) tells ScriptNeko how to read a specific edition.
Share the recipe without distributing game files. Your teammate can review the package before installing it and will need the matching engine plugin.

<p align="center">
  <a href="illustrated/screens/natsume.png" title="Share a game profile"><img src="illustrated/readme/gallery/natsume-card.png" width="49%" alt="A game profile showing its exact Steam edition, engine and profile download" /></a>
  <a href="illustrated/screens/plugin-check.png" title="Check a shared profile"><img src="illustrated/readme/gallery/plugin-check-card.png" width="49%" alt="Validated profile package with its declared capabilities and installation controls" /></a>
</p>

### Map a custom format and move a whole project

Have a script of your own? Point the [format editor](docs/en/features/formats-and-recipes.md#json) at the dialogue and speaker fields in a JSON sample. Preview the lines before importing the rest.
Take your work to another installation with a [project ZIP](docs/en/features/export-and-patch.md#portable-project-packages). It keeps the translations, artwork, comments, tasks and edit history together.

<p align="center">
  <a href="illustrated/readme/json-fields.png" title="Map a custom format"><img src="illustrated/readme/gallery/json-map-card.png" width="49%" alt="JSON sample, field mappings and a preview of the extracted lines" /></a>
  <a href="illustrated/screens/project-packages.png" title="Move a whole project"><img src="illustrated/readme/gallery/project-packages-card.png" width="49%" alt="Export and import controls for a portable ScriptNeko project" /></a>
</p>

### Optional automation

You can translate and review a whole project by hand. If you connect an AI
provider, start with a single line. Provider calls may cost money.
Did the draft leave out a place name? Ask the [project assistant](docs/en/features/ai-assistant.md#review-one-dialogue) to compare it with the original. Choose which suggestions to apply.
Run a [translation job](docs/en/features/translation.md#run-and-monitor) on selected files. Pause a chapter, check its batch history and compare what you sent with what came back.

<p align="center">
  <a href="illustrated/screens/assistant-editor.png" title="Ask for a second opinion"><img src="illustrated/readme/gallery/assistant-editor-card.png" width="49%" alt="Project assistant beside the dialogue editor with a request to check for missing details" /></a>
  <a href="illustrated/screens/translation-live.png" title="Translate in batches"><img src="illustrated/readme/gallery/translation-live-card.png" width="49%" alt="File queue showing progress for four chapters and the batch history for Starlight" /></a>
</p>

### Try an AI team or plan a full run

Simulate [translation and review](docs/en/features/ai-teams.md) with separate roles for proofreading and terminology. Live runs can save edits automatically.
The experimental [Madman](docs/en/features/madman.md) module can plan a translation all the way to a patch. Review its limits first. Current providers cannot guarantee a spending cap.

<p align="center">
  <a href="illustrated/screens/ai-teams-results.png" title="Try an AI team"><img src="illustrated/readme/gallery/ai-teams-results-card.png" width="49%" alt="Simulated AI team run with translation, proofreading, terminology and technical checks" /></a>
  <a href="illustrated/screens/madman-package.png" title="Plan a full run"><img src="illustrated/readme/gallery/madman-package-card.png" width="49%" alt="Madman demo showing completed stages from project preparation through patch creation" /></a>
</p>

### Review dialogue as you play

Search for *phare* across files and open the matches as a [review queue](docs/en/features/dialogue-editor.md#search-across-files).
On Windows, connect [LunaTranslator](docs/en/features/luna-and-overlay.md#connect-a-local-luna-installation) to follow the dialogue as you play. When a line matches your project, edit its translation in the [native overlay](docs/en/features/luna-and-overlay.md#edit-a-line-in-the-native-overlay) without leaving the scene. [Watch Mira’s scene in the trailer](https://www.youtube.com/watch?v=ycCpbX0tPII).

<p align="center">
  <a href="illustrated/screens/editor-match.png" title="Check every mention"><img src="illustrated/readme/gallery/editor-match-card.png" width="49%" alt="Search results for phare in the source and translation with an option to open a queue" /></a>
  <a href="illustrated/readme/luna-trailer.png" title="In-game translation · ScriptNeko trailer"><img src="illustrated/readme/gallery/luna-trailer-card.png" width="49%" alt="ScriptNeko trailer frame showing Mira outside an observatory, her Japanese dialogue below and the English translation in the overlay" /></a>
</p>

### Build a Windows patch for players

[Export rebuilt files](docs/en/features/export-and-patch.md#download-files) for your own tests or [build a patch](docs/en/features/export-and-patch.md#create-a-patch-for-players) with translated dialogue and approved artwork. Add your team credits and [preview the installer](illustrated/readme/patch-builder.png).
Players need the matching game edition and your patch. The [installer](docs/en/features/export-and-patch.md#install-a-player-patch) checks the originals and offers a backup so players can restore them later.

<p align="center">
  <a href="illustrated/screens/player-config.png" title="Build a Windows patch"><img src="illustrated/readme/gallery/player-config-card.png" width="49%" alt="Harbor Lights patch builder with the team name, a version number and the installer preview" /></a>
  <a href="illustrated/screens/player-install.png" title="Give players an installer"><img src="illustrated/readme/gallery/player-install-card.png" width="49%" alt="Harbor Lights demo installer with a game folder selected and the backup option enabled" /></a>
</p>

## <img src="illustrated/readme/i-library.png" width="34" alt="" />Find your game

[Browse 160 game editions](docs/en/getting-started/game-compatibility.md)
by title or Steam App ID. The guide lists **150 Verified** and **10 Partial**
entries. Check the exact edition and the columns for dialogue, graphics,
speakers and video. Some Partial entries cover artwork alone.

**Playing something else?** Try the [experimental folder scan](docs/en/features/game-detection.md).
It checks known formats and tests a sample edit before offering an import.
On Windows, you can also [select dialogue on screen](docs/en/features/screen-ocr.md)
or [capture it from LunaTranslator](docs/en/features/luna-and-overlay.md#record-directly-from-luna).
Click a line to translate it in place, then share subtitles with players
without changing their game files.

## <img src="illustrated/readme/i-console.png" width="34" alt="" />Get started

**[Download ScriptNeko for Windows and Linux x64](https://github.com/DevScriptNeko/ScriptNeko/releases/download/v1.1.0/ScriptNeko-1.1.0-Offline-x64.zip)** · [Release notes](https://github.com/DevScriptNeko/ScriptNeko/releases/tag/v1.1.0) · [Build from source](#build-from-source)

One ZIP includes the app, both runtimes and the editable source. You can set up
ScriptNeko and edit a local project without an internet connection. Allow about
2.4 GB for the extracted files. Back up your projects before switching builds.

**Windows 10 or 11 (x64)**

1. Right-click the ZIP, choose **Extract All** and open the extracted folder.
2. Double-click **ScriptNeko.exe**. Windows may show a warning because this release is unsigned.
3. Choose your interface language and create an administrator account in the browser. Keep ScriptNeko running while you work.

**Linux (x86-64, glibc 2.34 or newer)**

Extract the ZIP to a writable folder and run `sh Start.sh` there.
If your browser stays closed, open the local address printed in the terminal.

The setup page starts in English on a fresh browser profile. Choose another
language on the first screen. Online services such as VNDB require internet access.
The native overlay requires Windows. Review the [Windows component terms](docs/licenses/OFFLINE_REVIEW_1.1.0.md#windows-runtime-terms)
before using or redistributing those components.

- **Have a game installed?** [Translate your first scene](https://scriptneko.com/getting-started/first-translation.html) from Steam or a game folder.
- **Just exploring?** [Try three lines from Moon Archive](https://scriptneko.com/features/import-json.html) with the sample JSON file.
- **Working from a file or ZIP?** [Choose a format](docs/en/features/formats-and-recipes.md) for your scripts, documents or spreadsheets.

### Build from source

Use Python **3.14.8+** (below 3.15), Node.js **24**, uv **0.13.0** and
pnpm **11.19.0**. Run these commands from the repository root.

```sh
uv sync --locked --extra game-assets
pnpm install --frozen-lockfile
uv run --locked --extra game-assets python app.py
```

The application listens on the local machine by default and opens the setup
wizard on first launch. Project data lives outside the source directory. See
[CONTRIBUTING](CONTRIBUTING.md) for development checks and
[Operations](docs/OPERATIONS.md) for installation and recovery.
The `game-assets` extra supplies dependencies used by some native game
profiles. Some graphics formats need a separately built native helper on
Windows x64. The source checkout omits the binary. Linux support for those
formats remains unverified. See the
[affected editions](docs/en/getting-started/game-compatibility.md) and
[native helper provenance](plugins/engines/vn_unity_container/native/README.md).

## <img src="illustrated/readme/i-team.png" width="34" alt="" />License and community

ScriptNeko's original application code is **GPL-3.0-only**. Read
[LICENSE](LICENSE), [licensing scope](LICENSING.md), and
[third-party notices](THIRD_PARTY.md) before redistribution. Game files and
personal projects are not part of this repository.

For questions and updates, join the [ScriptNeko Discord](https://discord.gg/YjjMU93gKR).

## <img src="illustrated/readme/i-favorite.png" width="34" alt="" />Support ScriptNeko

If ScriptNeko helps you bring a story to another language, you can support its
continued development on Ko-fi.

<a href="https://ko-fi.com/scriptneko"><img src="illustrated/readme/ko-fi.png" width="221" alt="Support ScriptNeko on Ko-fi" /></a>
