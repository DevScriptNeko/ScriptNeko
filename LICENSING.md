# ScriptNeko licensing

Original ScriptNeko application code and original documentation in this source
tree are licensed under **GNU GPL version 3 only**, SPDX `GPL-3.0-only`, except
where a file or component has an explicit different license. The complete terms
are in [LICENSE](LICENSE). This statement applies to material the ScriptNeko
contributors have the right to license; it does not establish the ownership of
unverified material.

Copyright belongs to the respective contributors. ScriptNeko is provided without
warranty, to the extent permitted by applicable law. See the GPL for the complete
terms. This policy does not add restrictions to the GPL.

## Boundaries

| Material | Terms |
| --- | --- |
| Original application, tools, tests and documentation without another notice | GPL-3.0-only |
| Independent game codecs, profiles and examples | Explicit component/file terms: new original packages use GPL-3.0-only; existing MIT components retain their notices. Mixed packages document GPL modules in their README and `GPL-3.0.md` alongside the original MIT `LICENSE`. |
| Vendored browser libraries and dependency distributions | Their original licenses and notices; see [third-party inventory](docs/THIRD_PARTY.md) |
| Inter font | SIL Open Font License 1.1, not GPL; retain `appearance/neko/Inter-LICENSE.txt` |
| First-party raster/vector assets listed in `docs/licenses/ASSETS.md` | Owner statements and derivative records dated 2026-10-23/26; GPL-3.0-only to the extent the owner holds licensable rights; no trademark grant or guarantee of copyright in AI output |
| Other artwork/assets without recorded provenance | Resolve origin and intended terms before including them; the GPL label is not proof of rights |
| Imported games, translations, project data, user attachments and private reference material | Not licensed by ScriptNeko and not part of its source release |

A component's permissive license does not make the whole application MIT.
Previously granted permissions are not revoked by adopting GPL for other files.
Do not erase third-party notices or apply the application license to another
author's work. Future first-party plugins should use GPL-3.0-only unless the
maintainer deliberately approves a documented exception. Whether a third-party
plugin forms a combined work depends on how it interacts with ScriptNeko; a
plugin manifest alone does not settle that question.

## What GPL means here

- Commercial use, commercial redistribution and paid support are allowed.
- When distributing a covered modified application, preserve notices and provide
  the applicable GPL permissions and complete Corresponding Source.
- Private changes do not automatically have to be published. GPL does not add
  AGPL's requirement to offer server modifications merely because users interact
  over a network. Browser code sent to clients is still distributed code.
- Names and logos are not a grant of trademark rights. Do not add a commercial
  ban or a hosting ban and describe the result as unmodified GPL.

If network copyleft is an intended requirement, evaluate AGPL-3.0 separately
before accepting outside contributions. Do not silently change this license.

## Distributing Windows, Linux and standalone patchers

For each released build, keep one versioned, immutable release inventory with:

1. The exact application source, local changes, build scripts, lockfiles,
   installation instructions and notices corresponding to the distributed build.
2. The source and notices required by the actual bundled dependencies, including
   native libraries; a Python wheel inventory alone is insufficient for DLLs.
3. A compliant way to obtain Corresponding Source. For an online binary download,
   offer equivalent access to its source and clear instructions next to the
   download. A generic homepage, a moving branch, or a source fingerprint alone
   does not provide the corresponding release source.
4. Any installation information required by GPL section 6 for a User Product.
   Determine this for the actual distribution; do not assume it never applies.

The same obligations apply when a generated patch ZIP redistributes ScriptNeko's
GPL patcher executable. A two-file ZIP may contain the installer and a README
which includes the licenses and exact source instructions, but that packaging
choice does not remove source-delivery duties. The game's patch payload and
user-supplied extras require their own rights assessment.

Source can travel with the binary on the same distribution medium; a public
website is not the only delivery method. The application source-bootstrap ZIP
contains its source/build material in the package itself, described by
`SOURCE.txt`. A standalone patcher can carry its exact source archive inside
the executable, with documented offline extraction through Info and CLI.
Check the actual archive and build receipt rather than assuming this paragraph
proves that an arbitrary binary contains complete source.

No public release source URL is established by this repository policy. Do not
invent one in generated notices. If a distributor removes the included sources
or ships a different binary, it must provide another compliant source channel
for that exact build. A source hash or homepage alone remains insufficient.

## Evidence and contributions

Run the [license inventory tool](tools/license_audit.py) for a dated file and
dependency ledger. Automated scanning identifies evidence and omissions; it does
not prove authorship or legal compliance. The [audit](docs/development/LICENSING_AUDIT_2026-10-23.md)
records the initial release blockers; the [later scoped review ledger](docs/licenses/OFFLINE_DEPENDENCY_REVIEW_2026-10-26.json)
records their resolutions for exact reviewed materials. See [CONTRIBUTING](CONTRIBUTING.md) for the
provenance requirements for new contributions.
