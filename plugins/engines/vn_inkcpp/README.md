# InkCPP version-zero dialogue

The two existing codecs keep their original identifiers and behavior.
The optional `vn_inkcpp:until-then-roster` codec accepts the plain Windows
Until Then scripts with the variant `inkcpp-2021-v0-until-then-roster-v1`.

## Actor identity

The codec resolves each alias in its own script header. Speaker IDs use
`ink://characters/<native ID>`. A separate localized character table can
supply display names. An option in a dialogue belongs to the player defined
in that header. Chat options have no asserted speaker. Direct bubble keys
must match both a stock roster ID and a literal pivot alias. Those keys
describe the intended bubble, without guaranteeing visibility in any scene.

## Editing scope

The editable text excludes command operands, unresolved fragments and
picture paths. Picture senders remain in the document state. Story files
with no qualified text are valid. Keep the existing profiles available
for broader workflows. The format preserves the original string pool,
adds translations to its end and repoints selected text operands. Reopening
verifies text and actor identity. No game code is executed.

## References

The [InkCPP command definitions](https://github.com/JBenda/inkcpp/blob/7d9eb08305ba2310c6b7f650dd270de88d6d4b8b/shared/private/command.h)
and [binary emitter](https://github.com/JBenda/inkcpp/blob/7d9eb08305ba2310c6b7f650dd270de88d6d4b8b/inkcpp_compiler/binary_emitter.cpp)
are MIT-licensed technical references. The implementation uses original
ScriptNeko code and stock ID checksums. The package includes no game files,
dialogue, character names, executable or decryption keys.

