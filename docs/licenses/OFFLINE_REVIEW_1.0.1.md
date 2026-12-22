# ScriptNeko 1.0.1 offline package for Windows and Linux x64

This package uses a single application tree, the source capsule and two locked
CPython 3.14.8 runtimes. Double-click `ScriptNeko.exe` on Windows. Use
`sh Start.sh` on x86-64 Linux with glibc 2.34 or later. A local browser is
needed for the web interface. Remote services still need a network connection.
Do not place game files, credentials, data directories or models in the package.

The source in this release includes the transfer fix at
`e5ed02c8f7d5cfed65dff3b57f5fa704f6497db7`. The source archive carries a
digest for each original file. The Windows launcher was rebuilt for 1.0.1
using the pinned tools. It is unsigned.

The [combined record](OFFLINE_DEPENDENCY_REVIEW_1.0.1.json) binds the two
runtimes. The [Windows record](WINDOWS_DEPENDENCY_REVIEW_1.0.1.json)
covers the Windows runtime separately for local builds. Previous records
remain available to verify earlier packages. This review covers technical
evidence only and grants no redistribution rights.

## Contents and provenance

The only change in both `pyproject.toml` and `uv.lock` since
`15121ea8bd81ce0653fb797989d7e60803ca8ab8` is ScriptNeko's version.
Both runtime exports exclude the application. We verified each of the
5,854 Windows files and 5,314 Linux files against the hashes from the
[RC1 review](OFFLINE_DEPENDENCY_REVIEW_1.0.0rc1.json) and compared all
package versions with the stable lock. In each RUNTIME.json, only
`lock_sha256` and `audit.lock_sha256` changed. The new records bind
the resulting manifest bytes. All dependency binaries, notices and
package inventories are unchanged.

* The production lock SHA-256 is `2e8e31ed7ecf0b6df7c375c6d0f3e2b86df68fd184049be4acbb112b9df31de4`.
  Both exports use the 20261009 interpreter builds identified in
  `tools/vendor/python-runtime`. The two inventories have 67 packages on Windows
  and 66 on Linux. Each package includes license material. Each runtime
  manifest binds every runtime file. The reviewed packages must match exactly.
* The [prior Windows review](WINDOWS_REVIEW_1.0.0rc1.md) identifies the same
  Windows runtime. The Linux runtime preserves all 123 required files of the
  earlier Linux inventory. The unused Linux Berkeley DB module stays excluded.
  See `tools/vendor/numpy-gnu-runtime/README.md` for platform-specific proof
  and source delivery. Keep all original notices, including Python, OpenSSL,
  Microsoft runtime components and bundled native libraries. See the
  [Windows runtime terms](#windows-runtime-terms) below.
* The additional Linux dependency is `siglus-ssu` 0.5.10. The Linux wheel
  SHA-256 is `6b488687b505448418b384a8ee9c833d715cac5cd8b165c1b46967158ce0bde2`.
  The Windows wheel SHA-256 is `e421113b3495af5a3001831bf5718c961dd9463a3ed51b4b8768c16fce510ce1`.
  Both are in the lock. The 46 original files in each wheel excluding the
  regenerated RECORD match the installed bytes, including the native extension,
  license and component list. The [native notices](SIGLUS_NATIVE_LICENSES.md)
  cover the 14 Rust components in both CycloneDX lists. Their source archives
  were verified against the SHA-256 values in the component lists before reading.
* See [asset inventory](assets.json) and the [owner declaration](ASSET_PUBLICATION_ATTESTATION.md)
  for artwork and limitations. Third-party games remain outside this package.

## Windows runtime terms

The Windows files include Microsoft Distributable Code, copyright Microsoft
Corporation. Before using or redistributing those components, agree to the
following terms for Microsoft code. They apply only to Microsoft components.
ScriptNeko's original source remains available under GPL-3.0-only.

* Use these libraries with the Windows application on Windows. Do not remove
  or change copyright, patent or trademark notices, imply Microsoft endorses
  your software, or use these components in malicious, deceptive or unlawful programs.
* Distribute the unmodified runtime files only as part of an application
  with substantial functionality. Preserve their original terms. Require your
  distributors and external end users to agree to protections at least as
  strong as those in the applicable Microsoft terms. Do not relicense Microsoft
  components under the project's open source license.
* Read the Microsoft Distributable Code section in `THIRD_PARTY_NOTICES.txt`,
  the [Visual Studio 2022 terms](https://visualstudio.microsoft.com/license-terms/vs2022-ga-community/),
  and the [Visual C++ redistribution list](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution#visual-c-runtime-files).
  Use the Linux runtime on Linux. It does not load the Windows components.

### Files checked

The Windows runtime includes VCRUNTIME140.dll and VCRUNTIME140_1.dll
14.44.35211.0. Both match the x64 Visual Studio 2022 Community release
redistributables byte for byte. The Windows launcher and the player patcher
use Windows 10 or later's system UCRT. The build rejects embedded copies of
ucrtbase.dll and api-ms-win-* libraries. The bundled VCRUNTIME files in
these executables match the same release redistributables.

The following Microsoft-signed MSVCP140.dll files retain their wheel-supplied
filenames. Their SHA-256 digests match the unmodified files in the exact
Windows x64 wheels pinned by `uv.lock`. Both DLLs also match the release
MSVCP140.dll in Microsoft's original x64 VC143 CRT packages under
VC/Redist/MSVC, for [Visual Studio 17.10.0](https://download.visualstudio.microsoft.com/download/pr/23e12d86-3443-42fb-ae40-a7530de1900d/919eed5505ea7e6c6338ecd74605f663a7d0ce78fbf1ab4f4b3bce602ff00a04/Microsoft.VC.14.40.17.10.CRT.Redist.X64.base.vsix)
and [Visual Studio 17.14.5](https://download.visualstudio.microsoft.com/download/pr/d2fa077f-a814-4fb2-b903-1fca7658d17e/674a04b9066a6534696fe289fc1e078274a16ae1d20dd9406af629177c2b8e2d/Microsoft.VC.14.44.17.14.CRT.Redist.X64.base.vsix), respectively.

| Wheel | DLL version | DLL SHA-256 |
| --- | --- | --- |
| NumPy 2.5.4 | 14.40.33810.0 | `a4c2229bdc2a2a630acdc095b4d86008e5c3e3bc7773174354f3da4f5beb9cde` |
| llvmlite 0.50.0 | 14.44.35208.0 | `8f141b4454fa78db34bc1f28c571b4da0e00cd2c43f7ad0e282f313036826aae` |

## Rebuilding

Use the supplied source archive in a clean directory. Build inputs may require
internet access or an existing cache. End users do not perform these steps.

1. For the Windows runtime follow the two-environment instructions in the
   Windows review above through the launcher build. Use uv 0.13.15 for the
   production dependencies. Run `tools/offline_runtime.py --windows-portable`
   with the production interpreter. Use the launcher interpreter with the pinned
   `tools/game-patcher/requirements.txt` and `tools/build_offline_launcher.py`.
   To rebuild the player patcher, run the launcher environment interpreter
   with `-B tools/build_game_patcher.py` from the source directory. Verify the
   rebuilt files against their new receipt. Skip the Windows-only ZIP step.
2. On Linux, use the matching x86-64 standalone interpreter and uv 0.13.0.
   Set UV_PROJECT_ENVIRONMENT to a clean location outside the source tree.
   Run `uv sync --locked --all-extras --no-dev --no-install-project --python /path/to/python3`.
   Run `"$UV_PROJECT_ENVIRONMENT/bin/python" -B tools/offline_runtime.py ../linux-runtime.zip`.
3. Place both exports and the launcher directory outside the source tree.
   Run `python -B tools/build_offline_release.py ../ScriptNeko-1.0.1-Offline-x64.zip --windows-runtime ../portable.zip --linux-runtime ../linux-runtime.zip --launcher ../launcher`.
   Use a new destination. A change to reviewed input bytes requires a new review.
4. Extract to a clean folder and run `python -B tools/offline_distribution.py /path/to/extracted --pristine`.
   Check the native entry points with `--verify-package` and `--runtime-info`.
   Confirm first launch, a local project edit and export without external access.
