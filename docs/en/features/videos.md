# Videos and subtitles

[Manual index](../README.md) · [Module access](../administration/users-and-sharing.md)

**The result is a separate subtitle file.** The movie stays unchanged. ScriptNeko does not add subtitles to a game patch. Use a compatible player to check your export. This workspace uses no AI services.

## Try a short clip

1. Sign in, open **Videos → Open video** and choose a movie your browser can play. Pause where the first line starts.
2. Choose **Add subtitle** to time a line by hand, or **Import** to start from a subtitle file. Enter the translation and play the scene.
3. Choose **Save** for future edits. For a separate copy, finish every translation and select **SRT** for simple timing or **ASS** for a styled, animated track. Choose **Export**.
4. Open the same video in a compatible player. Load the downloaded subtitle file through the player’s subtitle menu. Play the first line and a later one to check timing. With ASS, also check motion and styling.

To resume an earlier session, [reconnect a video](#open-or-reconnect-a-video)
or select a saved track in the list. [Time and translate a scene](#time-and-translate-a-scene),
check [how the text looks](#style-and-preview-a-track), then
[save and export](#save-and-export). The game preview setup below is only
needed for specific installed formats.

## Add videos when creating a project

In [New project](../getting-started/first-project.md#choose-what-to-import),
choose a game or select your files. The wizard checks **Videos** automatically
when it finds supported movies. The number beside it counts verified files.
Keep **Dialogues** or **Graphics** selected too. After creation, open **Videos**
and choose a movie from the list.

| Source | Where the movie comes from |
| --- | --- |
| Installed game | An administrator can open standalone videos supplied by the native profile. On a direct local connection, matching Steam catalog movies also play from the installation. ScriptNeko verifies their size and SHA-256 digest without uploading them. |
| Manual files, folder or ZIP | The browser checks the video headers and saves selected standalone movies in IndexedDB for this account, installation and project. These separate movies stay on your device. |

For an installed game with clips your browser cannot play directly, check [local previews](#local-previews-for-older-games) or [Bink 2 previews](#bink-2-previews-on-windows).

## Open or reconnect a video

- **Open video** selects a local file, including one skipped during setup.
  The browser must be able to play the file directly.
- **Choose folder**, when available, checks a local folder for known movies.
  After a game update, you can open a changed, browser-compatible file manually
  as a different video. It cannot reconnect to the previous track.
- To continue an earlier edit, choose the saved track in the project list.
  You can edit without the video. Use **Reconnect video** for playback.
  ScriptNeko checks the file size and SHA-256 digest before connecting it.

## Time and translate a scene

1. Play the scene, pause at the first line and choose **Add subtitle**.
   A new line begins at the playhead and lasts up to 2.5 seconds, stopping
   earlier at the next line or the end of the video. If you are at the very
   end, move back before adding a line.
2. If you already have subtitles, use **Import** instead and open a UTF-8 SRT,
   WebVTT or ASS file. Import replaces the list after confirmation. Keep a
   copy of your previous work before replacing it.
3. Select a row to jump to it. For imported lines, **Source** is read-only.
   Enter your wording in **Translation**. While that field is blank, the
   player previews the source text.
4. Drag the playhead. Use the clock beside **Start** or **End** to copy its
   position, or enter an exact time such as `00:01:23.450`. Each line must
   end within the video. Overlapping lines are allowed.
5. To split a line, place the playhead inside it and position the text cursor
   between words. **Split at playhead** divides the translation at the cursor.
   With the cursor at an edge, both parts keep a copy for you to edit.
   Splitting an animated line sets both sides to the same pose at the cut.
   Smooth motion eases into and out of the new boundary.
6. To remove just one line, select it and click **Delete** below
   **Translation**. Choose **Save** to store the edited list in the project.

If a timing warning appears, make sure **Start** precedes **End** and the
end is within the video. Correct the highlighted time before saving.
Changing the start can move the selected row to a different place in the list.

## Style and preview a track

1. Open **Subtitle style** below **Animation**. Set **Font size** (16–96)
   and **Color**. Pick a contrasting **Outline** color and width (0–6).
   Choose **Top**, **Center** or **Bottom** and try **Bold** if needed.
   These settings apply to the whole track.
2. Use **Open fullscreen preview** on the picture. Play through a bright
   and a dark scene. Check that long lines fit and leave any in-game labels
   visible. Press **Esc** to return.
3. To move only one caption, select its row and use **Animation**.
   For a simple fade, choose **Preset → Fade in and out**, check it with
   **Play selection** and select ASS when exporting.

## Animate a subtitle

To make a caption follow a moving sign, select its row and pause the video. To practice on a still shot, position a caption near the water, then move it toward the lighthouse during the same line.

1. Move the slider in **Animation** to the start of the line. Drag the text
   onto the sign in the preview. A diamond marks the first keyframe.
2. Move the slider to a later point in the line and drag the text onto the
   sign again. Add a keyframe wherever the sign changes direction.
3. Choose **Linear** for constant speed between keyframes or **Smooth** to
   ease into and out of each one. Choose **Play selection** to check the line.
4. Click a diamond to edit that keyframe or drag it along the slider to
   change its time. Use **Previous** or **Next** to step between keyframes.
   The diamond button adds or removes a keyframe at the current time.
   **Undo** reverses animation edits for the selected line
   until you save or split it.

**X** and **Y** place the center of the text as percentages of the picture.
You can also change **Scale**, **Rotation** and **Opacity** at each keyframe.
Set **Layer** for the whole line to draw it above lines with lower numbers.
Keyframe times stay proportional when you change the line's duration.

For a quick effect, choose **Fade in and out**, **Slide in** or **Zoom in**
under **Preset**. Confirm to replace an existing animation. **Reset animation**
clears the selected line's keyframes.

## Save and export

Sign in to use **Videos**. Members with module access can read tracks.
Saving or deleting a track requires a dialogue editing role or administrator
access. You can save a partial translation as long as each row has source text
or a translation. The project stores one track per combination of file name,
size and SHA-256 digest, including its timing, style and keyframes. Use **Refresh**
beside the list to check for other edits. If a teammate saved first, copy your local text before
reloading the newer revision.

If a module setting changes while you edit subtitles, use **Refresh** in the
access notice. ScriptNeko checks your permission again and recovers your
unsaved track in the same tab, with its original revision. Reconnect local
video files if needed. If access to Videos was revoked, the draft is cleared.
If browser storage is full, download the unsaved subtitles as a JSON backup
before refreshing. This copy includes timing, both languages and keyframes.
Keep it for manual recovery. The subtitle file importer accepts SRT, WebVTT
and ASS files only.

Choose **Save** to keep both languages in the project. For a separate file,
translate every row, choose the format next to **Export**, then click
**Export**. Check the confirmation above the subtitle list and your browser's
downloads. Export uses the open track without saving it to the project.

| Select | What the file keeps |
| --- | --- |
| **SRT** | Translated text and timing in SubRip format. This is the initial selection. |
| **VTT** | Translated text and timing in WebVTT format for compatible players. |
| **ASS** | Text, timing, style and animation. Select this explicitly for a moving or fading caption. |

Reimporting an exported file puts its text in the source fields and leaves
translations blank. Reopen the saved project track to keep both languages.

ASS uses one track style and rounds playback times to 10 ms. ScriptNeko
splits complex motion into short events to approximate curves. When you
import an unchanged ScriptNeko ASS file, its motion comments let the editor
rebuild each animated line with its keyframes and original timing. Editing
events in another tool or stripping the comments can leave separate rows.
Other ASS styles, positions and effects are discarded on import. Keep the
saved project track for further editing.

### If export fails

- **Missing translation.** A blank translation can preview the source. Complete the target field for every row, including those that look correct in the preview.
- **Invalid SRT or VTT.** Remove empty lines inside a subtitle, including empty lines at the start or end. Consecutive lines of text are fine.
- **Missing animation.** Select **ASS** explicitly, export again and load the new file in a player with ASS support. In the example, the file for `night.webm` is `night.ass`.

### Remove a saved track

**Delete · Subtitles** below the style panel removes the entire saved
subtitle track for this video after confirmation. It leaves the movie
intact. Export a copy first if needed. To remove a single row, use the
smaller **Delete** button below the translation instead.

## Playback formats and optional decoders

### Local previews for older games

For supported Steam builds, ScriptNeko can preview MPG, WMV, Theora OGV
and selected MKV, USM and IVF archive entries. Packaged IVF previews use
the matching audio entry when specified by the profile. These formats
depend on the installed game and its verified clip list.

Install FFmpeg with libx264, AAC and support for the source format on the computer running ScriptNeko. Add its directory to PATH or set `SCRIPTNEKO_FFMPEG` to the absolute path of the executable. Restart ScriptNeko and select **Installed games → Videos** in the project wizard. Open the project as a local administrator on that computer.

The first playback creates a temporary MP4 preview, up to 960 pixels wide. Subsequent seeks reuse it. The original file stays untouched and its fingerprint identifies the subtitle track. This preview requires a verified installation and is unavailable through manual folder selection.

### Bink 2 previews on Windows

Selected Steam editions with KB2i and KB2j clips support **silent previews**
for timing subtitles. The original soundtrack and game files stay untouched.
The external decoder is optional. ScriptNeko skips these clips when it is
missing or does not match the approved build.

1. Download `mobipeg-windows-x86_64.zip` from the [MobiPEG 4.2.1 release](https://github.com/quatric/mobipeg/releases/tag/v4.2.1) and extract it to a permanent folder. The command-line package is enough.
2. Set `SCRIPTNEKO_TRUSTED_KB2J_DECODER` to the absolute path of its
   `ffmpeg.exe`. The required SHA-256 is
   `76f875b220251f06520a4597158a3cbe69f03d5f168406a12f6fe53cb3fd9513`.
3. Restart ScriptNeko. As a local administrator, select the installed Steam game and enable **Videos**.

Both KB2i and KB2j use the same setting. If a clip is missing, check that
the path still points to the extracted executable and that its hash matches.
A different FFmpeg build will be ignored. The first playback creates a
silent H.264 MP4 preview up to 960 pixels wide. Audio decoding is unreliable
for these clips, so use the preview to time subtitles against the picture.

The standard FFmpeg setting for other formats stays independent. The preview
does not encode a replacement BK2 file or embed subtitles into a game.

### Direct playback

The wizard recognizes standalone MP4, WebM, MKV and Theora OGV files by
extension and header. The browser also needs to support the video and audio
codecs. For selected Steam builds, the installed game option recognizes verified
clips stored in archives or under nonstandard file extensions. ScriptNeko
checks the file size and the exact clip digest before playback. The browser
receives only the clip or its preview. A different game build may have
different offsets, so a mismatched clip will be skipped. Manual folder
selection only scans standalone videos.

Use the same browser profile and site address to reopen local movies. Clearing
site data or running out of browser storage can make them unavailable. Keep
the originals. Other editors need their own copies for playback.

## Limits

The editor accepts up to 10,000 rows per track, 64 keyframes per row and
4,096 characters per text field. Videos must be under 100 hours. ASS imports
can be up to 8 MiB. SRT and WebVTT imports and project save requests are
limited to 4 MiB each, including the JSON structure on save. A project can hold
up to 1,000 tracks and 64 MiB of subtitle data. The same UTF-8 byte limits
apply to file export and import (8 MiB for ASS and 4 MiB for SRT or WebVTT).
Complex animation can expand one row into many ASS events.

The wizard’s standalone movie scan accepts up to 5,000 videos, with a limit of
16 GiB per video. When adding videos from a ZIP, the wizard checks for at most
5,000 entries, 63 MiB compressed and 512 MiB uncompressed. Available browser
storage may be lower.
