# Unity 2017 contextual text (experimental)

Independent, bounded parser for the explicit single-line `msgctxt` / `msgstr` subset observed in selected TextAssets. These records omit `msgid` and are **not a general GNU PO parser**; multiline entries and unknown syntax are rejected. Values containing suspected controls are omitted. Only the selected value is editable; context keys, comments and all other bytes remain intact. The Unity version, source and language must be pinned by a separate game profile. Game loader behavior and full localization are not established.

## Format references and implementation

- [Unity 2017.4 TextAsset documentation](https://docs.unity3d.com/2017.4/Documentation/ScriptReference/TextAsset.html) describes the text/byte asset API, not its serialized wire format.
- The [GNU gettext manual](https://www.gnu.org/software/gettext/manual/gettext.html) provides context for the similar directives. The observed syntax is narrower and lacks the normal `msgid`; no compatibility or loader equivalence is inferred.
- `textasset.py` is derived from the project's independent GPL-3.0-only WEE v17 TextAsset implementation, itself based on independent bounded wire observations. It has no upstream Unity code or game data. `tina_flat.py` and the format adapter are independently implemented; the adapter is adapted from the project's GPL-3.0-only WEE context wrapper. LICENSE contains GPL-3.0-only.

The profile's exact test evidence and limitations are recorded separately. No game assets, scripts, keys, external implementation or original text are shipped. Format and copyright status do not establish rights to redistribute game assets; no legal or runtime guarantee is made.
