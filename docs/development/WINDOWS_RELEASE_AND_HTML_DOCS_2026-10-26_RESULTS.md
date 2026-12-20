# Windows dependency closeout and HTML manual — results

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-10-26. Scope: the exact native runtime inputs named by the release
review, the shipped source/notice material and generated English documentation.
This follows [the work plan](WINDOWS_RELEASE_AND_HTML_DOCS_2026-10-26_PLAN.md).

## Status

The specifically identified native dependency provenance gates are closed for
the exact recorded Windows/Linux runtimes. The release ledger binds one hundred
materials and seven explicit closed decisions, with no open dependency gate.
Older candidate receipts remain historical evidence. Application and interface
acceptance are separately scoped below; neither is a universal legal guarantee.

## Windows findings

| Earlier gap | New evidence | Distribution consequence |
| --- | --- | --- |
| PyPI publication metadata had only been decoded | Official `pypi-attestations` 0.0.30 / Sigstore 4.5.1 verifier accepted the exact wheel after a production TUF refresh; wrong publisher and modified wheel were rejected | The wheel digest and publication identity are cryptographically checked. A Publish attestation is not a SLSA build attestation or a license grant. |
| Static GCC runtime version was unbound | The SHA-512-pinned official Rtools installer contains UCRT GCC/Fortran 10.3.0-9804; complete non-relocated code spans from multiple archive members match the bundled OpenBLAS DLL | This establishes incorporated runtime provenance beyond a filename or declared version. Compiler/source distribution and combined target-code exception are assessed separately. |
| winpthreads notices were historical candidates | The verified installer contains winpthreads 9.0.0.6214.acc9b9d9e-1; its actual notices and multiple object-code spans match the retained material and DLL | The missing MIT/BSD notice is supplied with an exact component binding. Mutable repository references in an installer recipe no longer replace inspection of the actual payload. |

The reviewed NumPy DLL is byte-identical to the official
`scipy_openblas64-0.3.34.106.0-py3-none-win_amd64.whl` member. The wheel SHA-256 is
`ea34bf76b8427ac2eca7a99334cbd8937a040303fa8364f9ed8e667d7c8e2c7d`; the DLL is
`ed4f167a5330424524f45258e7ca2c8d7f03c0cba1f30ee4985553ac1f88ecf8`.
Its verified publication certificate identifies repository
`MacPython/openblas-libs`, workflow `publish.yml` and commit
`78fc0eaf6de71d92fd98f74f7e5bfa356a2f83e3`.

## Applicable routes

The Windows OpenBLAS DLL combines independent BSD OpenBLAS/LAPACK code with
statically linked GCC runtime code bearing GCC Runtime Library Exception 3.1.
The recorded ordinary GCC build recipe and component evidence support the
exception's eligible combined-target-code route. This is an assessment of that
identified build, not an assertion about every compiler or DLL bearing a similar
name. It does not require pretending that every compiler byte was rebuilt.

The GNU project's [exception FAQ](https://www.gnu.org/licenses/gcc-exception-3.1-faq.html.en)
distinguishes eligible combinations from separately distributed runtime objects.
The [exception text](https://www.gnu.org/licenses/gcc-exception-3.1.en.html)
defines the relevant permissions. Required BSD/MIT and GCC notices are retained;
short NumPy package metadata never substitutes for component notices.

Linux separately ships `libgfortran` and `libquadmath`. The exact AlmaLinux GCC
source RPM, specification and downstream patches accompany that source-delivery
route. The Windows exception analysis does not waive Linux source obligations.
The Rtools installer and standalone compiler/static archives are audit inputs,
not extra binaries bundled into the product.

The [PyPI verification procedure](https://docs.pypi.org/attestations/consuming-attestations/)
explains the cryptographic publication check. Its subject, signer and time are
different evidence from the inspected toolchain payload and code-span binding.

## Release guard

The [machine-readable review](../licenses/OFFLINE_DEPENDENCY_REVIEW_2026-10-26.json) records exact runtime-manifest hashes,
required runtime files, package versions and included source/notice hashes.
The offline builder rejects missing or changed material and unreviewed runtime
replacement before publishing a ZIP. It records a scoped technical review,
not a fabricated legal-guarantee Boolean. New inner/outer package metadata carries
the same `release_review` and `legal_guarantee: false`; old candidate clearance
fields are not promoted. Legacy package verification reports an absent review
as unreviewed.

The guard binds all current package versions, 139 required Windows members and
123 Linux members, including the notice inventories. Direct reads of both sealed
runtime ZIPs passed. Logo derivation and the documentation renderer/branding
notices are also included in the one-hundred-material source ledger.

## Documentation

The English manual is the maintained source for installation, first-run setup,
offline password recovery, six palettes, fifty interface languages, Madman,
Linux/server operation and distribution. HTML is generated from that same
navigation and Markdown with local assets, search and light/dark styling.
Generated HTML is not maintained as a separate translation of the manual. The
renderer is separately pinned Mistune 3.4.0 under BSD-3-Clause, used only in an
isolated documentation build environment; application runtimes and locks are
unchanged. Supporting repository HTML/JavaScript is displayed as escaped source,
never executed. The site also carries its preferred editable handbook source.

## Windows launcher

The Windows GUI executable has seven actual icon-resource sizes derived from the
existing registered logo. A double-buffered Win32/GDI splash displays startup
milestones and waits for the owned child process's listener milestone and health
response. It does not invent percentage completion or perform the expensive full
package hash scan during ordinary startup.

The notification-area icon exposes Open and Exit. A private, opt-in inherited
stdin channel closes only the owned server. There is no new network shutdown
endpoint. Logs retain a finite event vocabulary and exit codes, never child
stdout, credentials, startup arguments or setup tokens. A validated local setup
URL can be held only in volatile state for reopening an unfinished wizard.

Windows CRT `exec` changes PID. The GUI-specific restart route therefore uses a
fixed marker plus reserved exit code, a fresh owned child/pipe and a bounded
three-restarts-per-minute supervisor. It resets readiness and the prior origin.
CLI/Linux preserve their existing execution route. Stop and child admission are
ordered together, including Stop during the restart transition.

Explicit diagnostic/reset commands preserve redirected handles or attach a
console. Reconstructed CHAR streams restore getpass's standard-stream identity;
the password is not passed in argv. Ordinary GUI startup creates no console.
`system/launcher/Start.ps1` is optional automation; daily Windows use needs only
the EXE. The source-checkout launcher remains a separate developer tool.

## Verification ledger

| Scope | Observed result and boundary |
| --- | --- |
| Sigstore publication check | Exact wheel accepted after production TUF refresh; wrong publisher and modified wheel rejected |
| GNU capsule consistency | Windows/Linux verifier passed; five negative evidence mutations rejected; 43 capsule files selected for source delivery |
| Release guard and package contracts | 35 focused tests on each OS; Windows skips two unavailable symlink cases, Linux skips PowerShell. Actual required source/runtime-member reads passed. |
| GUI launcher/control source | 22 launcher/private-control cases on Windows and Linux; Windows also passed 22 process-operation and six shutdown cases. Independent review reproduced and closed the PID-replacement and Stop-admission races. |
| Immutable GUI build | Format 2 source closure, GUI PE subsystem 2, seven icon resources and all seven source pins verified. No application dependency added. |
| HTML implementation checkpoint | Desktop/mobile light/dark, 320-pixel keyboard navigation, no-JavaScript navigation, offline file search/copy and inert source views passed nine Chromium cases; renderer security/determinism fixtures ran separately on both OS. The final regenerated source bundle has its own matching receipt. |

Private receipts are retained under `.artifacts/windows-release-closeout-20261026/`,
`.artifacts/offline-dependency-guard-20261026/`,
`.artifacts/docs-site-20261026/` and the launcher build directory. Release files
must carry fresh matching source/runtime manifests; checkpoint results are never
relabelled as a later artifact's acceptance.

An earlier native GUI checkpoint rendered the splash and started a disposable
server/default-browser setup page. Physical Escape stopped Computer Use before
final tray/restart and interactive no-echo recovery acceptance at this source
checkpoint. Source/build checks after the resulting fixes passed. A matching
artifact receipt must explicitly record any subsequently authorized native
replay; this report does not silently mark those actions passed. No private
game, user database, API key or paid model call is used as a fixture.

## Continuing responsibilities

The review does not grant rights to game assets, third-party trademarks or future
dependency replacements. Preserve original licenses, editable application/build
source and the reviewed source/notice capsule with distribution. Changes reopen
the affected review instead of inheriting approval from a different artifact.
No universal legality, ownership, native-speaker or platform guarantee is made.
