# Distant Memoraĵo

The English Steam Windows recipe 1.3 supports the exact installed edition of Steam App ID 1591490. The game files stay local.

- Translate 7,038 story and interface fields. The editor uses the source character names for 3,556 entries.
- Edit the 2,106 original WebP images through their PNG views. Keep the image dimensions. ScriptNeko writes lossless WebP when pixels change and copies untouched images exactly.
- Use the separate recipes for Japanese, Simplified Chinese and Traditional Chinese.

## Prepared English films

Edit the film locally before building the patch. In the patch creator, add the folder `scriptneko-distant` containing a `prepared` subfolder. Put each edited WebM under its original name.

| Filename | Film |
|---|---|
| `itsukano_op.webm` | Opening |
| `itsukano_edah.webm` | Ending |
| `itsukano_edan.webm` | Ending |
| `itsukano_edb.webm` | Ending |

Use the film captured from the exact English installation. Preserve the VP9 picture count, dimensions, clocks and keyframe flags. Keep the original audio packets and track metadata. Leave native picture groups with no changed frames intact.

The installer rebuilds the edited archives from the recipient’s matching game files and can restore the originals. The earlier single-frame routes still accept their original filenames directly under `scriptneko-distant`.
