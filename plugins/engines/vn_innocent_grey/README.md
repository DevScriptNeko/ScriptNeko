# Innocent Grey IGA0 and FLOWERS scenes

GPL-3.0-only. This provider handles exact local IGA0 v2 archives and the witnessed
FLOWERS scenario dialect. Install a separate exact-edition game profile. No
game resources, original dialogue, keys or runtime executables are included.

IGA0 members use a fixed positional byte representation. The second
documented representation is selected solely by the literal `.s` filename
extension. Reads and writes use the same native representation. The provider
does not consult game executables, credentials, activation, entitlement,
signatures or a password source. Writes retain the literal header and names,
the complete old encoded payload, unchanged member order and relative offsets.
Changed bytes append to the payload with rebuilt bounded directory extents.
The transport is local only.

The scenario adapter validates instruction widths and branch destinations.
It presents CP932 literal dialogue, choices and backlog lines. An explicit
native name command followed by the verified dialogue-number and voice
sequence supplies the actor. Unknown names and branch entries stay unattributed.
Changed text remains within its native length field and keeps inline escapes.
The codec regenerates NUL alignment and retains the opaque tail suffix.
When text length changes, checked branch destinations and the witnessed
version-specific jump table are relocated. Every result is freshly parsed.

The public facts come from [GARbro ArcIGA.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Noesis/ArcIGA.cs)
(MIT) and [FlowerScript documentation and layout reference](https://github.com/shimamura-sakura/FlowerScript/tree/cfbe0a9cf361f197fe2e58ca0caa66010b58fa00)
(no explicit license identified). Only independently verified structural facts
informed the implementation. No upstream implementation or samples are bundled.
The observed fixed positional representation has no identified access-control
mechanism. Rights to publish game resources, modified copies or translations
remain with their respective rights holders and are separate from this code.

The qualification considered the [Polish Copyright Act](https://eli.gov.pl/eli/DU/2025/24/ogl),
the [EU Software Directive](https://eur-lex.europa.eu/eli/dir/2009/24/oj/eng)
and the [EU Information Society Directive](https://eur-lex.europa.eu/eli/dir/2001/29/oj/eng).
Only this exact transport and plain scene structure were qualified. Unrelated
variants and any credential-bound or access-control path remain outside scope.
