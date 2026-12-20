# Licenses and source

[Manual index](../README.md)

Original ScriptNeko application code and documentation are **GPL-3.0-only**.
Read the complete [GNU GPL version 3](../../../LICENSE). ScriptNeko is provided
without warranty to the extent permitted by that license and applicable law.

## Included source

| What do you need? | Where to find it |
| --- | --- |
| Edit the guide or reuse its examples | In the application source, open `docs/en/` for the text and examples, and `illustrated/` for screenshots and captions. |
| Rebuild the application | Extract `system/app/ScriptNeko-source.zip` from the offline package. |
| Inspect the [player installer](../features/export-and-patch.md#install-a-player-patch) | Use [the source extraction command](#redistributing-an-application-or-patch) below to obtain `ScriptNekoPatcher-source.zip`. |
| Continue translating on another installation | Export a [portable project package](../features/export-and-patch.md#portable-project-packages). |

The offline package includes `ScriptNeko-source.zip` next to `app.py`, in
`system/app/`. Extract it to a fresh directory to access the complete editable
application source, tests, developer documentation, build instructions and
retained licensing evidence for this build. Keep this archive with the package
when redistributing it. The archive contains program source, not your projects
or private data.

The package root also includes `SOURCE.txt` and `THIRD_PARTY_NOTICES.txt`.
Component license and copyright notices remain with their runtime, browser
library, font or plugin. Keep those notices when copying or redistributing the
corresponding component.

## Component notices

These unchanged notice texts accompany the handbook:

- [a2wsgi](../../licenses/a2wsgi-1.10.10.md)
- [MCP SDK](../../licenses/mcp-2.2.0.md)
- [js-sha256](../../licenses/js-sha256-1.0.0.md)
- [Papa Parse](../../licenses/papaparse-5.7.0.md)
- [Socket.IO client](../../licenses/socket.io-client-4.8.4.md)

Dependencies and explicitly licensed independent plugins retain their own
terms. The application license does not grant rights to third-party artwork,
branding, imported games, translations or other user content. External services
keep their own terms of service.

## Redistributing an application or patch

Preserve the required notices and provide the complete Corresponding Source for
the covered software you distribute. The included archive describes this build;
keep matching source and notices if you modify or replace components. See the
complete [GPL terms](https://www.gnu.org/licenses/gpl-3.0.html).

The standalone patch installer carries its exact source/build ZIP. Use
**Information → Save patcher source** or run the following command from
the folder containing the installer. Choose a new output file. You do not
need the game or an internet connection.

```powershell
.\ScriptNekoPatcher.exe --extract-source ScriptNekoPatcher-source.zip
```

This saves the installer source, separate from the application source in
`system/app/ScriptNeko-source.zip`. Preserve that source when
redistributing the installer.

A format parser does not grant rights to a game's dialogue, artwork, fonts or
executable. Check the rights to any game assets and patch payload separately
before sharing them.
