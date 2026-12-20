# DDLC poem word-list variant

This is a separate, bounded data adapter written for ScriptNeko; it does not
execute or distribute game code, game resources, fonts or original text. The
exact game profile pins the source archive fingerprint. A different edition
requires its own qualification.

- Independently observed layout: UTF-8, plain words with three integer scores,
  comma delimiters, blank lines and `#` comments. The exact corpus has 228
  candidate word labels. Export changes only the word span; all scores,
  comments, ordering, line endings and other archive members remain unchanged.
- Targets must be nonempty plain labels of at most 100 Unicode characters.
  Commas, newlines, formatting/interpolation delimiters, backslash and control
  characters are refused. The three scores are restricted to the observed
  values 1–3. Opaque or malformed rows fail closed.
- Local, inert inspection of the existing compiled script establishes that this
  file is read via `renpy.file`, then split into comma-separated fields. The
  locally supplied Ren'Py 6 engine's text display path converts byte strings
  from UTF-8. This does not establish font glyph availability or prove that the
  complete game workflow accepts every translated string. No game, loader or
  modified game was executed.
- Ren'Py documents [file access](https://www.renpy.org/doc/html/file_python.html)
  and [text control syntax](https://www.renpy.org/doc/html/text.html). The engine
  source used for format facts is distributed under the licenses documented by
  [Ren'Py](https://www.renpy.org/doc/html/license.html); no engine code is copied
  into this adapter. Team Salvato's [IP guidelines](https://teamsalvato.com/ip-guidelines)
  state that the guidelines do not grant a license to distribute its IP. The
  profile ships only field rules and source fingerprints, never game resources.

Full import/export and opaque-member preservation use the native workspace and
RPA codec. The host regenerates the replacement from the original document and
compares the result, so an altered score or comment cannot pass as a word edit.

The two separately selected external story notes are plain UTF-8 files, not
Ren'Py source or code. Inert inspection of the compiled script indicates they
are read as resources and written out as files; there was no game execution.
Their nonempty lines are separately editable without line-break or binary
control injection. Empty lines and all original line endings are retained, and
the host performs the same original-based canonical replacement check. File
viewer encoding and actual game behavior have not been tested.
