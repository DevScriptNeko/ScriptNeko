# Windows OpenBLAS provenance and distribution route

The bounded Windows review is **complete for the exact DLL below**, using the
GCC Runtime Library Exception 3.1 combined Target Code route and preserved
component notices. This supersedes the earlier candidate-only findings. It does
not grant legal clearance to changed binaries or unrelated release components.

## Exact artifact

| Material | SHA-256 |
| --- | --- |
| `scipy_openblas64-0.3.34.106.0-py3-none-win_amd64.whl` | `ea34bf76b8427ac2eca7a99334cbd8937a040303fa8364f9ed8e667d7c8e2c7d` |
| NumPy's bundled OpenBLAS DLL | `ed4f167a5330424524f45258e7ca2c8d7f03c0cba1f30ee4985553ac1f88ecf8` |

The DLL is byte-identical to the original upstream wheel member. The independently
run official `pypi-attestations` verifier authenticated the wheel digest and
`MacPython/openblas-libs` publishing identity using refreshed production Sigstore
TUF trust. Wrong-publisher and modified-wheel negative tests both rejected.
`windows/attestation-verification.json` records the versions, identity, commit and
results; original public provenance and trust material are retained alongside it.

The publication certificate identifies commit
`78fc0eaf6de71d92fd98f74f7e5bfa356a2f83e3`. This is a **publication attestation**,
not a SLSA build attestation or proof that every build command executed.

## Exact Rtools payload and incorporated code

The unchanged upstream workflow selects Rtools `4.0.0.20220206` and `UCRT64`.
The official 174,215,072-byte installer was downloaded and verified against the
full SHA-512 pinned in that Chocolatey package:

```
e8fcf261b20a92ef05c6ce5c6fc7cd1cc40770ba2f27f717fb8c52e2f4164760c300355202b3e19c0bcac24513153c9fc1bd138595f84069e19126fc92f21ce5
```

Its data was extracted with `innoextract`; neither installer nor compiler was
executed. The actual payload's package records identify:

- GCC and Fortran `10.3.0-9804`;
- winpthreads `9.0.0.6214.acc9b9d9e-1`, source commit
  `acc9b9d9eb63a13d8122cbac4882eb5f4ee2f679`.

The supplied `rtools-*-desc/files/mtree.txt` preserve those installed records.
Their legacy mtree MD5 values were checked for consistency; artifact selection
is protected by the full installer SHA-512 and the new SHA-256 inventory, not by
MD5 authentication. Both winpthreads COPYING files are byte-identical to the
required notices already supplied in this capsule.

COFF analysis excluded linker relocation locations and matched complete
executable spans of at least 48 bytes in the reviewed DLL: **125 spans from eight
libgfortran objects**, and **79 spans from seven winpthreads objects**. The two
pthread static archive names are identical aliases and are counted once. This
binds incorporated static code to the inspected payload. The full offsets,
lengths and hashes are in `windows/rtools-exact-payload-review.json`.

The pinned GCC `PKGBUILD` matches version `10.3.0-9804` and identifies the official
GNU GCC 10.3.0 source archive, its hash and downstream patches. Its packaging
license is retained in `rtools-ucrt-LICENSE.txt`. The historical winpthreads
recipe's package release number differs from the installed release; its source
commit and notices agree, and the actual installed records take precedence.

## Selected license route

The runtime notice declares GPL-3.0-or-later WITH GCC-exception-3.1. The preserved
workflow and build script compile independent BSD OpenBLAS C and LAPACK Fortran
with GCC and ordinary build/link tools. They show no non-GPL tool processing GCC
intermediate representation. This supports the exception's Eligible Compilation
Process and Independent Module conditions for the **combined DLL**. The
assessment and limits are recorded in `windows/provenance-review.json`.

The build disables OpenMP and explicitly rejects `libquadmath.a` contributions
in its linker map; the exact DLL has no separate quadmath import. The Windows
package ships no separate GCC/Fortran/quadmath runtime library here. Preserve
`LICENSE_win32.txt`, `COPYING.RUNTIME`, the MIT/BSD winpthreads notices, the
source-specific rwlock copyright and the other component notices.

A complete bit-identical rebuild was not performed and is not a term imposed by
this selected exception route. This is not an assertion that every instruction
was mapped to source. Separately distributing the private Rtools installer or
GNU static libraries would create different source-delivery duties: **do not add
those binaries to the product**. Linux's separately shipped GNU libraries still
use the exact Linux source RPM; that is a separate route.

See the [exception text](https://www.gnu.org/licenses/gcc-exception-3.1.html) and
[GNU FAQ](https://www.gnu.org/licenses/gcc-exception-3.1-faq.html.en).

## Recheck

Run `python tools/vendor/numpy-gnu-runtime/verify.py` for the pinned offline
capsule and evidence consistency checks. It executes no upstream script and
uses no network. Primary acquisition URLs and hashes are in the manifests.

For an independent maintainer attestation replay, use a separate audit
environment with `pypi-attestations==0.0.30`, obtain the exact wheel from its
manifest URL and run:

```
python -m pypi_attestations verify pypi --repository https://github.com/MacPython/openblas-libs --provenance-file tools/vendor/numpy-gnu-runtime/windows/pypi-provenance.json scipy_openblas64-0.3.34.106.0-py3-none-win_amd64.whl
```

Allow the official verifier to refresh production TUF trust. These are audit
tools, not application dependencies. A changed wheel, DLL, toolchain, source
recipe or license requires review again; the release guard binds the accepted
artifact hashes rather than granting acceptance to all future NumPy versions.
