# NumPy Linux GNU runtime sources

Keep this directory in the Corresponding Source archive offered alongside the
ScriptNeko binary download. These are release materials, not startup downloads.
The upstream components retain their own licenses; the ScriptNeko GPL label does
not replace them.

## Exact material

| Material | What it establishes |
| --- | --- |
| `gcc-8.5.0-28.el8_10.alma.1.src.rpm` | Official AlmaLinux source package named by the two matching binary RPMs; includes the full GCC source archive, 59 downstream patches and the RPM build/install spec |
| `gcc.spec` | Readable, unchanged copy of the spec inside that source RPM |
| `COPYING.LIB`, `COPYING3`, `COPYING.RUNTIME` | Unchanged license texts from that exact GCC source archive |
| `upstream-openblas-*.sh` | Unchanged build/repair scripts from the NumPy-pinned OpenBLAS packaging tag; BSD-2-Clause notice is included |
| `numpy-ci-requirements.txt` | NumPy 2.5.4's upstream pin to `scipy-openblas64==0.3.34.106.0` |
| `RPM-GPG-KEY-AlmaLinux` | Public signing keys fetched from the official AlmaLinux repository |
| `manifest.json` | URLs, complete file hashes, all 63 source-RPM payload entries, binary build IDs, executable-section hashes and scope limits |

The GCC source archive inside the RPM is `gcc-8.5.0-20210514.tar.xz`, SHA-256
`09718a9a8b3b55c13dc4e0de6f353ca6bfe9a23fcae5d7ba3991ffc055b10245`.
It contains the editable `libquadmath` and `libgfortran` sources, interface files,
configuration and build material. Keep the downstream patches and spec with it.

## Verified binary chain

1. The exact NumPy wheel in `uv.lock` was downloaded from PyPI and its SHA-256
   checked. Its three `numpy.libs` members equal the installed Linux files byte
   for byte.
2. NumPy's versioned build requirements pin the OpenBLAS packaging wheel. Its GNU
   library member hashes explain the second hash in NumPy's repaired filenames.
3. The original-library hash prefixes in those names match the official
   AlmaLinux binary RPM contents. Both GNU build IDs also match. Every executable
   ELF section is byte-identical; only dynamic-symbol/linking metadata differs.
4. Both binary RPMs name the included source RPM. Its spec and all source payload
   entries were inspected without executing upstream build scripts.
5. The RSA header signatures of all three RPMs verify with AlmaLinux OS 8 key
   `BC5EDDCADF502C077F1582882AE81E8ACED7258B`. The key was obtained through the
   official HTTPS repository; this is not independent Web-of-Trust certification.

| Linux library | GNU build ID | License |
| --- | --- | --- |
| `libquadmath-2284e583-a9307bba.so.0.0.0` | `c1c5f8d61f17e5579c4e85718845b74e4b94116c` | LGPL-2.1-or-later |
| `libgfortran-83c28eba-468e71e5.so.5.0.0` | `04dbe32dceb80654422140fb7641f732065999c8` | GPL-3.0-or-later WITH GCC-exception-3.1 |

## Verify and rebuild

Run `python tools/vendor/numpy-gnu-runtime/verify.py` to verify the capsule's file
hashes and every source-RPM payload entry. It uses only the Python standard
library, makes no network requests and never executes upstream code.

For a maintained rebuild, use a separate disposable AlmaLinux 8 x86-64 build
environment. Extract the source RPM into an isolated RPM build tree, preserve all
sources and patches, install the build dependencies declared in `gcc.spec`, then
build with that spec. Standard RPM tools support
`rpmbuild --rebuild gcc-8.5.0-28.el8_10.alma.1.src.rpm`; review the spec before
running it. Do not build inside the application or a game directory.

The source spec defines the actual downstream patch order, configuration,
compilation and installation steps. External compiler/build-tool versions are
not a fully locked environment here. A clean rebuild or bit-identical rebuild
was not performed. Wheel repair changes SONAME/RPATH and linked-library names;
the versioned upstream scripts describe that layer, but the exact auditwheel and
patchelf executable versions used by upstream have not been established.

## Distribution scope

- Distributing a separate GNU runtime object still requires the applicable
  source-delivery route. The GCC exception for eligible combined target code is
  not a blanket exemption for independently shipped runtime libraries. See the
  [GNU runtime exception FAQ](https://www.gnu.org/licenses/gcc-exception-3.1-faq.html.en)
  and [exception text](https://gcc.gnu.org/onlinedocs/libstdc++/manual/license.html).
- Preserve the LGPL notice and full license. LGPL 2.1 sections 4 and 6 describe
  source access and modification/relinking conditions. Offer this source capsule
  with equivalent access alongside the binary, and retain the application and
  linking/build sources needed for permitted modifications. See
  [LGPL 2.1](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html).
- The **Linux** GNU libraries above use the exact source package. The separate
  [Windows companion review](windows-README.md) identifies its exact Rtools
  payload and incorporated static code, preserves required notices and documents
  the GCC exception route for that combined DLL. These are different routes.
- A NumPy source tarball alone would omit these downstream GNU sources and
  patches. Generic GCC 8.5 sources alone would omit the identified Alma changes.
- No runtime bytes or requirements were changed during this review. The selected
  `game-assets` extra includes NumPy and Numba; Numba itself requires NumPy. Current
  application/plugin source does not directly import them, but silently removing
  a selected product extra is not a license-compliance fix.

This is exact technical provenance and build-material evidence. It is not a
blanket legal clearance, proof of bit reproducibility, or review of every other
component in the release.

## Primary acquisition URLs

- [Exact source RPM](https://repo.almalinux.org/vault/8.10/BaseOS/Source/Packages/gcc-8.5.0-28.el8_10.alma.1.src.rpm)
- [AlmaLinux signing keys](https://repo.almalinux.org/almalinux/RPM-GPG-KEY-AlmaLinux)
- [NumPy versioned build requirements](https://github.com/numpy/numpy/blob/v2.5.4/requirements/ci_requirements.txt)
- [OpenBLAS packaging source tag](https://github.com/MacPython/openblas-libs/tree/v0.3.34.106.0)

Binary RPM and PyPI wheel URLs and hashes are recorded in `manifest.json`.
